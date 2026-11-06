"""Router HTTP 앱 — POST /conversation 으로 받은 발화를 Assistant(캐스케이드 → 검증 → 실행 → 응답)에 넘긴다.

상태: 검증됨 — tests/test_server.py
Assistant 는 동기 코드(HA REST 호출)라 FastAPI 스레드풀에서 돈다. 집 하나에 요청이 겹칠 일이 드물고 장치 상태 경합을 피하려고 한 번에 하나씩 처리한다(lock).
처리 중 예외가 나도 HA 에는 고정 오류 문구를 돌려준다(요청 로그에는 예외가 남는다, router/app.py).
GET /health: 살아 있는지 (siot_agent 설정 화면의 연결 확인용).
"""
from __future__ import annotations

import logging
import threading

from fastapi import FastAPI

from router.app import Assistant
from router.common.responder import MSG_ERROR
from router.core.types import Request
from router.server.schemas import ConversationIn, ConversationOut

log = logging.getLogger("siot.server")


def create_app(assistant: Assistant) -> FastAPI:
    app = FastAPI(title="SIOT Router")
    lock = threading.Lock()

    @app.get("/health")
    def health() -> dict:
        return {"ok": True}

    @app.post("/conversation", response_model=ConversationOut)
    def conversation(body: ConversationIn) -> ConversationOut:
        req = Request(body.text, conversation_id=body.conversation_id, device_id=body.device_id)
        try:
            with lock:
                res = assistant.handle(req)
        except Exception as e:
            log.exception("요청 처리 실패: %s", body.text)
            return ConversationOut(speech=MSG_ERROR, ok=False, error=f"{type(e).__name__}: {e}")
        return ConversationOut(speech=res.speech, continue_conversation=res.continue_conversation, ok=res.ok,
                               path=res.path.value if res.path else None, error=res.error)

    return app
