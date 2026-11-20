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
