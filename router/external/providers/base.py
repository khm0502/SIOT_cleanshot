"""외부 정보 제공자 인터페이스와 HTTP GET 도우미.

상태: 검증됨 — tests/test_p5_external.py (가짜 전송), 실제 Open-Meteo 호출 확인 (2026-11-06)
InfoProvider.fetch(now) → ExternalFact. 주제(topic) 하나를 맡는다 (weather, air_quality …).
기상청·에어코리아 같은 다른 제공자도 이 인터페이스로 만들어 router/external/factory.py 에서 바꿔 끼운다.
get_json: (url, params) → dict. 테스트에서는 가짜로 바꿔 끼운다.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from typing import Callable, Protocol

from router.core.errors import CloudError
from router.external.schemas import ExternalFact

GetJson = Callable[[str, dict], dict]


class InfoProvider(Protocol):
    topic: str

    def fetch(self, now: datetime) -> ExternalFact: ...


def http_get_json(timeout: float = 8.0) -> GetJson:
    def get(url: str, params: dict) -> dict:
        full = f"{url}?{urllib.parse.urlencode(params)}"
        try:
            with urllib.request.urlopen(urllib.request.Request(full, headers={"User-Agent": "siot-router"}),
                                        timeout=timeout) as r:
                return json.loads(r.read())
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            raise CloudError(f"외부 정보 API 실패 {url}: {e}") from e
    return get
