"""Router HTTP 앱 — POST /conversation 으로 받은 발화를 Assistant(캐스케이드 → 검증 → 실행 → 응답)에 넘긴다.

상태: 검증됨 — tests/test_server.py
Assistant 는 동기 코드(HA REST 호출)라 FastAPI 스레드풀에서 돈다. 집 하나에 요청이 겹칠 일이 드물고 장치 상태 경합을 피하려고 한 번에 하나씩 처리한다(lock).
처리 중 예외가 나도 HA 에는 고정 오류 문구를 돌려준다(요청 로그에는 예외가 남는다, router/app.py).
돌려주는 speech 는 읽어 줄 문장이라 숫자·단위를 한글로 바꾼다 (2026-11-28, router/common/speakable.py). 요청 로그에는 원래 문장이 남는다.
GET /health: 살아 있는지 (siot_agent 설정 화면의 연결 확인용).
GET /status: 지금 처리 중인 요청이 느린 단계(P4 전체, P5 의 클라우드 LLM 호출)에 들어갔는지. 음성 단말이 "잠시만 기다려주세요"를 말할지 정하는 데 쓴다.
  요청은 한 번에 하나씩 처리하므로 '지금 요청'이 하나뿐이다. seq 는 요청마다 1씩 늘어 단말이 자기 요청 이후의 상태인지 가린다.
POST /warm: 곧 요청이 온다는 신호 (2026-11-23). 음성 단말이 HA VAD 의 '말 시작'에서 보낸다.
  받으면 클라우드 접속을 백그라운드로 미리 연다 → 사용자가 말하고 받아쓰는 동안 접속이 끝나, P4·P5 호출에서 접속 시간이 빠진다.
"""
from __future__ import annotations

import logging
import threading
from typing import Callable

from fastapi import FastAPI

from router.app import Assistant
from router.llm import openrouter
from router.core.types import PathId
from router.common.responder import MSG_ERROR
from router.common.speakable import speakable
from router.core.types import Request
from router.server.schemas import ConversationIn, ConversationOut

log = logging.getLogger("siot.server")
SLOW_STAGES = {"P4.run", "p5.llm"}  # 수 초 걸리는 단계: P4 전체(카메라·마스킹·VLM), P5 의 LLM 호출. P5 가 LLM 없이 바로 답하면(답변 불가) 느리지 않다


def create_app(assistant: Assistant, warm: Callable[[], None] = openrouter.warm) -> FastAPI:
    app = FastAPI(title="SIOT Router")
    lock = threading.Lock()
    status = {"seq": 0, "busy": False, "slow": False, "path": None}

    def on_path_start(path_id: PathId) -> None:
        status["path"] = path_id.value

    def on_stage_start(name: str) -> None:
        if name in SLOW_STAGES:
            status["slow"] = True

    assistant.on_path_start = on_path_start
    assistant.on_stage_start = on_stage_start

    @app.get("/health")
    def health() -> dict:
        return {"ok": True}

    @app.post("/warm")
    def post_warm() -> dict:
        threading.Thread(target=warm, daemon=True, name="warm").start()
        return {"ok": True}

    @app.get("/status")
    def get_status() -> dict:
        return dict(status)

    @app.post("/conversation", response_model=ConversationOut)
    def conversation(body: ConversationIn) -> ConversationOut:
        req = Request(body.text, conversation_id=body.conversation_id, device_id=body.device_id)
        try:
            with lock:
                status.update(seq=status["seq"] + 1, busy=True, slow=False, path=None)
                try:
                    res = assistant.handle(req)
                finally:
                    status["busy"] = False
        except Exception as e:
            log.exception("요청 처리 실패: %s", body.text)
            return ConversationOut(speech=MSG_ERROR, ok=False, error=f"{type(e).__name__}: {e}")
        return ConversationOut(speech=speakable(res.speech), continue_conversation=res.continue_conversation, ok=res.ok,
                               path=res.path.value if res.path else None, error=res.error)

    return app
