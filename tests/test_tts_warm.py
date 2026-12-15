"""응답 음성 미리 합성의 문장 목록 — 실제 응답(Responder·고정 문구)과 글자가 같아야 HA TTS 캐시에 적중한다. HA 는 부르지 않는다."""
from router.common.executor import ActionResult, ExecutionReport
from router.common.policy import Policy
from router.common.responder import MSG_REJECTED, Responder
from router.common.safety import SENSITIVE_REPLY
from router.common.tts_warm import sentences
from router.config import CONFIG_DIR
from router.core.catalog import Catalog
from router.schemas import RouteOutput
from router.schemas.action import Action

CAT = Catalog.from_yaml(CONFIG_DIR / "devices.yaml")
POL = Policy.from_yaml(CONFIG_DIR / "policy.yaml")


def test_every_allowed_control_result_is_warmed():
    texts = set(sentences(CAT, POL))
    r = Responder(CAT)
    for d in CAT:
        for act in POL.allowed_actions.get(d.kind, ()):
            a = Action(service=f"{d.domain}.{act}", entity_id=d.entity_id)
            out = RouteOutput(handoff="none", intent="control", actions=[a])  # P1 처럼 speech 없이 실행 결과로 답할 때
            assert r.render(out, ExecutionReport(actions=[ActionResult(a)])) in texts


def test_fixed_replies_included_and_no_duplicates():
    texts = sentences(CAT, POL)
    assert len(texts) == len(set(texts))
    assert MSG_REJECTED in texts and SENSITIVE_REPLY in texts


def test_warmed_text_is_what_ha_receives():
    """서버는 speakable 을 거친 문장을 HA 에 준다 → 미리 합성도 그 글자로 (2026-12-01: 상담 안내의 '109'가 캐시에 안 맞았음)."""
    from router.common.speakable import speakable
    texts = sentences(CAT, POL)
    assert all(speakable(t) == t for t in texts)
    assert any("일공구" in t for t in texts)


def test_group_and_p2_phrases_warmed():
    """로그에서 자주 나온 P2 문장: 불 두 개를 한꺼번에 끄고 켠 결과, 되묻기, 대상 없음 안내, 캐시 정정."""
    from router.app import MSG_FORGOT
    texts = set(sentences(CAT, POL))
    lights = [d for d in CAT if d.kind == "light"]
    assert len(lights) >= 2
    r = Responder(CAT)
    acts = [Action(service="light.turn_off", entity_id=d.entity_id) for d in lights]
    out = RouteOutput(handoff="none", intent="control", actions=acts)
    assert r.render(out, ExecutionReport(actions=[ActionResult(a) for a in acts])) in texts
    assert any(t.endswith("모두 끌까요?") for t in texts) and any(t.endswith("모두 켤까요?") for t in texts)
    assert {"켜져 있는 장치가 없어요.", "꺼져 있는 장치가 없어요.", MSG_FORGOT} <= texts


def test_value_sentences_match_query_reply():
    from router.common.executor import QueryResult
    from router.common.speakable import speakable
    from router.common.tts_warm import value_sentences
    from router.schemas.action import Query
    temp = next(d for d in CAT if d.kind == "temperature")
    got = value_sentences(CAT, {temp.entity_id: {"state": "25.22"}})
    out = RouteOutput(handoff="none", intent="query", queries=[Query(entity_id=temp.entity_id)])
    want = speakable(Responder(CAT).render(out, ExecutionReport(queries=[QueryResult(Query(entity_id=temp.entity_id), state="25.22")])))
    assert got == [want] == ["실내 온도는 이십오 점 이 도예요."]


def test_wait_ready_retries_until_ha_is_up(monkeypatch):
    from router.common import tts_warm
    calls = []

    def fake(s, text):
        calls.append(text)
        if len(calls) < 3:
            raise ConnectionRefusedError(111, "Connection refused")

    monkeypatch.setattr(tts_warm, "_synthesize", fake)
    monkeypatch.setattr(tts_warm.time, "sleep", lambda _: None)
    assert tts_warm.wait_ready(None, "a", timeout=60, every=1) is True
    assert calls == ["a", "a", "a"]


def test_wait_ready_gives_up_after_timeout(monkeypatch):
    from router.common import tts_warm

    def fake(s, text):
        raise ConnectionRefusedError(111, "Connection refused")

    monkeypatch.setattr(tts_warm, "_synthesize", fake)
    monkeypatch.setattr(tts_warm.time, "sleep", lambda _: None)
    assert tts_warm.wait_ready(None, "a", timeout=0, every=1) is False
