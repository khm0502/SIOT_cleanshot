"""클라우드 접속 재사용·미리 접속 (2026-11-23) — 가짜 접속으로 확인한다 (실제 네트워크·키 없음).

상태: 검증됨 (전부 통과)
"""
import http.client
import ssl

import pytest
from fastapi.testclient import TestClient

from router.bootstrap import build_assistant
from router.llm.openrouter import KeepAlive
from router.server.app import create_app


class FakeResp:
    def __init__(self, status=200, body=b"{}", close=False):
        self.status, self._body, self.will_close = status, body, close

    def read(self):
        return self._body


class FakeConn:
    def __init__(self, log, fail_first=False, error=None):
        self.log, self.fail_first, self.closed, self.sent = log, fail_first, False, 0
        self.error = error or http.client.RemoteDisconnected("서버가 닫음")

    def request(self, method, path, body=None, headers=None):
        self.sent += 1
        if self.fail_first and self.sent == 1:
            raise self.error

    def getresponse(self):
        return FakeResp()

    def close(self):
        self.closed = True


class FakePool(KeepAlive):
    def __init__(self, stale_first=False, error=None):
        super().__init__("example.invalid", 1.0)
        self.opened: list[FakeConn] = []
        self._stale_first, self._error = stale_first, error

    def _open(self):
        c = FakeConn(self.opened, fail_first=self._stale_first and not self.opened, error=self._error)
        self.opened.append(c)
        return c


def test_connection_is_reused_between_calls():
    p = FakePool()
    p.post("/x", {}, b"{}")
    assert not p.reused
    p.post("/x", {}, b"{}")
    assert p.reused and len(p.opened) == 1


def test_warm_opens_connection_before_first_call():
    p = FakePool()
    p.warm()
    assert len(p.opened) == 1
    p.post("/x", {}, b"{}")
    assert p.reused and len(p.opened) == 1
    p.warm()  # 이미 열려 있으면 새로 열지 않는다
    assert len(p.opened) == 1


def test_stale_connection_is_reopened_and_sent_once_more():
    p = FakePool(stale_first=True)
    p.warm()
    assert p.post("/x", {}, b"{}") == (200, b"{}")
    assert len(p.opened) == 2 and p.opened[0].closed


def test_stale_tls_eof_is_reopened():
    """2026-12-02 운영: 쉬던 접속에서 'EOF occurred in violation of protocol' (ssl.SSLEOFError) 로 P4 가 실패했다."""
    p = FakePool(stale_first=True, error=ssl.SSLEOFError(8, "EOF occurred in violation of protocol"))
    p.warm()
    assert p.post("/x", {}, b"{}") == (200, b"{}")
    assert len(p.opened) == 2 and p.opened[0].closed


def test_fresh_connection_failure_is_not_retried():
    class Broken(FakePool):
        def _open(self):
            c = super()._open()
            c.fail_first = True
            return c
    p = Broken()
    with pytest.raises(http.client.RemoteDisconnected):
        p.post("/x", {}, b"{}")
    assert len(p.opened) == 1


def test_warm_endpoint_calls_warm(ha):
    import threading
    called = threading.Event()
    c = TestClient(create_app(build_assistant(ha=ha), warm=called.set))
    assert c.post("/warm").json() == {"ok": True}
    assert called.wait(1.0)
