"""Router 서버 요청·응답 형식 — siot_agent(HA)와 주고받는 JSON (Agent.md §6.3).

상태: 검증됨 — tests/test_server.py
요청: text(받아 적은 발화), conversation_id, device_id(위성 기기 → 방 추정용), language.
응답: speech(읽어 줄 문장), continue_conversation(마이크를 다시 열지), 디버깅용 ok·path·error.
"""
from __future__ import annotations

from pydantic import BaseModel, Field


class ConversationIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    conversation_id: str | None = None
    device_id: str | None = None
    language: str = "ko"


class ConversationOut(BaseModel):
    speech: str
    continue_conversation: bool = False
    ok: bool
    path: str | None = None
    error: str | None = None
