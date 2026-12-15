"""클라우드 연결 끊김 판정 (router/llm/openrouter.unreachable, 2026-12-07) — 실제 네트워크·키를 쓰지 않는다."""
import errno
import socket

import pytest

from router.core.errors import CloudError, CloudUnreachable
from router.llm import openrouter
from router.llm.openrouter import unreachable


@pytest.mark.parametrize("e", [socket.gaierror(-3, "Temporary failure in name resolution"), ConnectionRefusedError(111, "refused"),
                               ConnectionResetError(104, "reset"), OSError(errno.ENETUNREACH, "Network is unreachable"),
                               OSError(errno.EHOSTUNREACH, "No route to host")])
def test_clear_disconnects(e):
    assert unreachable(e)


@pytest.mark.parametrize("e", [TimeoutError("timed out"), socket.timeout("timed out"), OSError(errno.EIO, "io")])
def test_timeouts_and_others_are_not_disconnects(e):
    assert not unreachable(e)


class _Pool:
    def __init__(self, exc):
        self.exc = exc

    def post(self, *a):
        raise self.exc


@pytest.mark.parametrize("exc, kind", [(socket.gaierror(-3, "dns"), CloudUnreachable), (TimeoutError("timed out"), CloudError)])
def test_post_raises_matching_error(monkeypatch, exc, kind):
    monkeypatch.setattr(openrouter, "pool", lambda url, timeout: _Pool(exc))
    with pytest.raises(CloudError) as ei:
        openrouter._keepalive_post(1.0)("https://example.invalid/api/v1/chat/completions", {}, {})
    assert type(ei.value) is kind
