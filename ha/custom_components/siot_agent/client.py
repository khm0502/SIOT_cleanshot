"""Router 서버 클라이언트 — 발화를 POST /conversation 으로 보내고 (speech, continue_conversation) 을 받는다.

상태: 검증됨 — 2026-11-06 HA 2026.9.4 설치, conversation/process·음성 파이프라인 end-to-end (Agent.md §6.3)
로직을 넣지 않는다(Agent.md §6.3). 연결 실패·시간 초과·잘못된 응답은 모두 고정 오류 문구로 바꾼다.
"""
from __future__ import annotations

import asyncio
import logging

import aiohttp

from .const import MSG_UNAVAILABLE, TIMEOUT_S

_LOG = logging.getLogger(__name__)


class RouterClient:
    def __init__(self, session: aiohttp.ClientSession, url: str) -> None:
        self._session, self._url = session, url.rstrip("/")

    async def health(self) -> bool:
        try:
            async with self._session.get(f"{self._url}/health", timeout=aiohttp.ClientTimeout(total=5)) as r:
                return r.status == 200
        except (aiohttp.ClientError, asyncio.TimeoutError):
            return False

    async def converse(self, text: str, conversation_id: str | None, device_id: str | None, language: str) -> tuple[str, bool]:
        body = {"text": text, "conversation_id": conversation_id, "device_id": device_id, "language": language}
        try:
            async with self._session.post(f"{self._url}/conversation", json=body,
                                          timeout=aiohttp.ClientTimeout(total=TIMEOUT_S)) as r:
                r.raise_for_status()
                data = await r.json()
            return str(data["speech"]), bool(data.get("continue_conversation", False))
        except (aiohttp.ClientError, asyncio.TimeoutError, KeyError, ValueError) as e:
            _LOG.warning("Router 호출 실패: %s", e)
            return MSG_UNAVAILABLE, False
