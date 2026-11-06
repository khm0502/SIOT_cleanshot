"""Home Assistant 접근 인터페이스와 REST 구현.

상태: 검증됨 — tests/test_live_ha.py (실제 HA 에서 상태 조회·서비스 호출)
경로·실행기는 HAClient 프로토콜에만 의존한다. 테스트·드라이런은 router/ha/memory.py.
실패는 전부 HAError 로 바꿔 던진다.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Protocol

from router.core.errors import HAError


class HAClient(Protocol):
    def get_state(self, entity_id: str) -> dict: ...

    def call_service(self, domain: str, service: str, data: dict) -> None: ...


class HttpHAClient:
    def __init__(self, base_url: str, token: str | None, timeout: float = 5.0):
        if not token:
            raise ValueError("HA_TOKEN 이 없음 (.env 확인)")
        self._base = base_url.rstrip("/")
        self._token = token
        self._timeout = timeout

    def _request(self, method: str, path: str, body: dict | None = None):
        req = urllib.request.Request(
            self._base + path,
            method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Authorization": f"Bearer {self._token}", "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as r:
                raw = r.read()
        except urllib.error.HTTPError as e:
            raise HAError(f"{method} {path} → HTTP {e.code}") from e
        except (urllib.error.URLError, TimeoutError) as e:
            raise HAError(f"{method} {path} → {e}") from e
        return json.loads(raw) if raw else None

    def get_state(self, entity_id: str) -> dict:
        return self._request("GET", f"/api/states/{entity_id}")

    def call_service(self, domain: str, service: str, data: dict) -> None:
        self._request("POST", f"/api/services/{domain}/{service}", data)
