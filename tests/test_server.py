"""Router 서버 — /health, /conversation 이 Assistant 결과를 그대로 돌려주는지, 예외·잘못된 입력 처리.

상태: 검증됨 (전부 통과)
"""
from fastapi.testclient import TestClient

from router.bootstrap import build_assistant
from router.common.responder import MSG_ERROR
from router.server.app import create_app


def _client(assistant):
    return TestClient(create_app(assistant))


def test_health(ha):
    assert _client(build_assistant(ha=ha)).get("/health").json() == {"ok": True}


def test_conversation_runs_cascade_and_executes(ha):
    r = _client(build_assistant(ha=ha)).post("/conversation", json={"text": "침실 불 꺼줘", "conversation_id": "c1"})
    body = r.json()
    assert r.status_code == 200 and body["ok"] and body["path"] == "P1" and body["speech"] == "침실 불을 껐어요."
    assert ha.calls[0][:2] == ("light", "turn_off")


def test_rejected_request_still_returns_speech(ha):
    body = _client(build_assistant(ha=ha)).post("/conversation", json={"text": "아무 말"}).json()
    assert not body["ok"] and body["speech"] and body["error"].startswith("P1: ")


def test_exception_returns_fixed_message():
    class Boom:
        def handle(self, req):
            raise RuntimeError("버그")
    body = _client(Boom()).post("/conversation", json={"text": "침실 불 꺼줘"}).json()
    assert body == {"speech": MSG_ERROR, "continue_conversation": False, "ok": False, "path": None, "error": "RuntimeError: 버그"}


def test_empty_text_is_rejected(ha):
    assert _client(build_assistant(ha=ha)).post("/conversation", json={"text": ""}).status_code == 422
