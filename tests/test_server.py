"""Router 서버 — /health, /status, /conversation 이 Assistant 결과를 그대로 돌려주는지, 예외·잘못된 입력 처리.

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


def test_status_marks_local_path_as_fast(ha):
    c = _client(build_assistant(ha=ha))
    assert c.get("/status").json() == {"seq": 0, "busy": False, "slow": False, "path": None}
    c.post("/conversation", json={"text": "침실 불 꺼줘"})
    assert c.get("/status").json() == {"seq": 1, "busy": False, "slow": False, "path": "P1"}


def test_status_marks_cloud_path_as_slow(ha):
    c = _client(build_assistant(ha=ha))
    c.post("/conversation", json={"text": "아무 말"})  # P1·P2 거절 → P5 (테스트에서는 클라우드 키가 없어 거절)
    st = c.get("/status").json()
    assert st["seq"] == 1 and st["slow"] and st["path"] == "P5"


def test_status_not_slow_when_p5_answers_without_cloud(ha):
    c = _client(build_assistant(ha=ha))
    c.post("/conversation", json={"text": "오늘 뉴스 알려줘"})  # API 로 못 받는 정보 → LLM 없이 바로 답변
    st = c.get("/status").json()
    assert st["path"] == "P5" and not st["slow"]
