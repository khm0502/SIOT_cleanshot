"""OpenRouter 클라우드 LLM/VLM — OpenAI 호환 chat completions API.

상태: 검증됨 (요청 형식·오류 처리, 가짜 전송) — tests/test_p4_cloud_privacy.py. 실제 호출은 모델·키 확정 후
모델은 설정값(OPENROUTER_MODEL)으로만 받는다 — 코드는 특정 모델에 묶이지 않는다.
schema 를 주면 response_format=json_schema(strict) 로 구조화 출력을 요청한다. 지원 여부는 모델마다 다르다.
이미지는 messages 의 content 에 {"type": "image_url", "image_url": {"url": data URL}} 로 넣는다.
post: (url, headers, body) → 응답 dict. 테스트에서 가짜 전송으로 바꿔 끼운다.
last_raw / last_usage: 마지막 응답 원문과 사용량(토큰·비용, usage.include) — 검증·로그용.
max_tokens 는 보이지 않는 추론 토큰까지 포함한다 — gpt-6-luna 검증에서 400 으로 두었더니 JSON 이 잘렸다 (2026-11-06). 쓴 만큼만 과금된다.
reasoning_effort: 추론 강도 (low / medium / high). 짧은 홈 비서 답에는 low.
extra: 요청 본문에 더할 옵션. 예) 웹 검색 플러그인 {"plugins": [{"id": "web"}]} (P5 웹 모드).
연결 재사용 (2026-11-23): 전에는 호출마다 서버와 새로 접속했다(약 0.1초). 이제 접속 하나를 열어 두고 P4·P5 가 같이 쓴다.
warm() 은 접속을 미리 열어 둔다 — 음성 단말이 '말 시작'을 알리면 Router 가 부른다(/warm). 사용자가 말하는 동안 접속이 끝난다.
열어 둔 접속을 서버가 이미 닫았으면 새로 접속해 한 번 다시 보낸다 (LLM 호출은 집 상태를 바꾸지 않아 다시 보내도 안전).
2026-11-23 측정: OpenRouter 는 90초 쉰 접속도 다시 받아 줬다.
"""
from __future__ import annotations

import http.client
import json
import errno
import logging
import socket
import ssl
import threading
import time
from typing import Callable
from urllib.parse import urlsplit

from router.core.errors import CloudError, CloudUnreachable

Post = Callable[[str, dict, dict], dict]
log = logging.getLogger("siot.openrouter")
_STALE = (http.client.RemoteDisconnected, http.client.CannotSendRequest, http.client.ResponseNotReady,
          BrokenPipeError, ConnectionResetError, ConnectionAbortedError,
          ssl.SSLEOFError)  # 2026-12-02: 오래 쉰 접속을 서버가 TLS 단에서 닫으면 이 오류 → 다시 접속 (E2E 측정 중 P4 1/3 실패로 발견)


class KeepAlive:
    """호스트 하나에 대한 HTTPS 접속 하나를 열어 두고 재사용한다. 요청은 한 번에 하나씩(잠금)."""

    def __init__(self, host: str, timeout: float):
        self._host, self._timeout = host, timeout
        self._conn: http.client.HTTPSConnection | None = None
        self._lock = threading.Lock()
        self.reused = False  # 마지막 요청이 열어 둔 접속을 썼는지 (측정·테스트용)

    def _open(self) -> http.client.HTTPSConnection:
        c = http.client.HTTPSConnection(self._host, timeout=self._timeout)
        c.connect()
        return c

    def warm(self) -> None:
        """접속이 없으면 미리 연다. 이미 요청 중이면(잠금) 아무것도 하지 않는다."""
        if not self._lock.acquire(blocking=False):
            return
        try:
            if self._conn is None:
                t = time.perf_counter()
                self._conn = self._open()
                log.info("OpenRouter 미리 접속 %.3fs", time.perf_counter() - t)
        except OSError as e:
            log.warning("OpenRouter 미리 접속 실패: %s", e)
        finally:
            self._lock.release()

    def post(self, path: str, headers: dict, data: bytes) -> tuple[int, bytes]:
        with self._lock:
            for attempt in (0, 1):
                self.reused = self._conn is not None
                if self._conn is None:
                    self._conn = self._open()
                try:
                    self._conn.request("POST", path, body=data, headers=headers)
                    r = self._conn.getresponse()
                    body = r.read()
                    if r.will_close:
                        self._close()
                    return r.status, body
                except _STALE:
                    self._close()
                    if attempt or not self.reused:  # 새 접속에서도 실패하면 진짜 오류
                        raise
                except BaseException:
                    self._close()
                    raise
        raise AssertionError("unreachable")

    def _close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None


_pools: dict[str, KeepAlive] = {}
_pools_lock = threading.Lock()


def pool(url: str, timeout: float = 30.0) -> KeepAlive:
    host = urlsplit(url).netloc
    with _pools_lock:
        if host not in _pools:
            _pools[host] = KeepAlive(host, timeout)
        return _pools[host]


def warm(base_url: str = "https://openrouter.ai/api/v1") -> None:
    """클라우드 접속을 미리 연다 (Router /warm). 실패해도 조용히 넘어간다 — 실제 호출 때 다시 접속한다."""
    pool(base_url).warm()


_NET_DOWN = {errno.ENETUNREACH, errno.EHOSTUNREACH, errno.ENETDOWN, errno.EHOSTDOWN}


def unreachable(e: BaseException) -> bool:
    """클라우드에 닿지 못했음이 분명한 오류인지 (2026-12-07). 응답 대기시간 초과(TimeoutError)는 끊김이 아니라 느린 것이므로 False.
    DNS 실패(gaierror), 연결 거부·끊김(ConnectionError: 재접속까지 실패한 RemoteDisconnected 포함), 네트워크 없음(ENETUNREACH 등)."""
    if isinstance(e, TimeoutError):
        return False
    if isinstance(e, (socket.gaierror, ConnectionError)):
        return True
    return isinstance(e, OSError) and e.errno in _NET_DOWN


def _keepalive_post(timeout: float) -> Post:
    def post(url: str, headers: dict, body: dict) -> dict:
        parts = urlsplit(url)
        try:
            status, raw = pool(url, timeout).post(parts.path, headers, json.dumps(body).encode())
        except (OSError, http.client.HTTPException) as e:
            if unreachable(e):
                raise CloudUnreachable(f"OpenRouter 연결 끊김: {e!r}") from e
            raise CloudError(f"OpenRouter 연결 실패: {e!r}") from e
        if status >= 400:
            raise CloudError(f"OpenRouter HTTP {status}: {raw[:200]!r}")
        return json.loads(raw)
    return post


def usage_note(llm: object) -> str:
    """요청 로그용 사용량 요약 (2026-11-20 추가: 운영 지연이 추론 토큰 때문인지 보려고). 사용량이 없으면 빈 문자열."""
    u = getattr(llm, "last_usage", None) or {}
    if not u:
        return ""
    r = (u.get("completion_tokens_details") or {}).get("reasoning_tokens")
    c = (u.get("prompt_tokens_details") or {}).get("cached_tokens")
    return f"출력 {u.get('completion_tokens')} (추론 {r}) · 입력 {u.get('prompt_tokens')} (캐시 {c})"


class OpenRouterLLM:
    def __init__(self, api_key: str | None, model: str | None, base_url: str = "https://openrouter.ai/api/v1",
                 timeout: float = 30.0, max_tokens: int = 1500, post: Post | None = None, extra: dict | None = None,
                 reasoning_effort: str | None = None):
        if not api_key or not model:
            raise CloudError("OPENROUTER_API_KEY / OPENROUTER_MODEL 이 설정되지 않음 (.env)")
        self.name = f"openrouter:{model}"
        self._key, self._model, self._url = api_key, model, base_url.rstrip("/") + "/chat/completions"
        self._max_tokens = max_tokens
        self._post = post or _keepalive_post(timeout)
        self._extra = extra or {}
        if reasoning_effort:
            self._extra = {**self._extra, "reasoning": {"effort": reasoning_effort}}
        self.last_raw: str | None = None
        self.last_usage: dict | None = None

    def chat_json(self, messages: list[dict], schema: dict | None = None) -> str:
        body = {"model": self._model, "messages": messages, "temperature": 0, "max_tokens": self._max_tokens,
                "usage": {"include": True}, **self._extra}
        if schema:
            body["response_format"] = {"type": "json_schema",
                                       "json_schema": {"name": "route_output", "strict": True, "schema": schema}}
        headers = {"Authorization": f"Bearer {self._key}", "Content-Type": "application/json", "X-Title": "SIOT"}
        resp = self._post(self._url, headers, body)
        self.last_usage = resp.get("usage")
        try:
            self.last_raw = resp["choices"][0]["message"]["content"] or ""
            return self.last_raw
        except (KeyError, IndexError, TypeError) as e:
            raise CloudError(f"OpenRouter 응답 형식 오류: {str(resp)[:200]}") from e
