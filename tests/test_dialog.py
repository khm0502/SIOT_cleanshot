"""확인 질문 흐름 — P2 모호한 명령 → 질문(실행 안 함) → 응/아니/일부 선택/새 요청/시간 초과, clarify 는 절대 바로 실행하지 않음.

상태: 검증됨 (전부 통과)
"""
import pytest

from router.bootstrap import build_assistant
from router.core.types import PathId, Request
from router.dialog.pending import PendingStore
from router.dialog.reply import classify
from router.schemas import Action

AMBIG = "불 꺼줘"


@pytest.fixture
def a(ha):
    return build_assistant(ha=ha)


def _ask(a, conv="c1"):
    res = a.handle(Request(AMBIG, conversation_id=conv))
    assert res.ok and res.path == PathId.P2 and res.continue_conversation
    assert res.speech == "침실 불, 거실 불이 켜져 있어요. 모두 끌까요?"
    return res


def test_ambiguous_asks_and_does_not_execute(a, ha):
    _ask(a)
    assert ha.calls == []


@pytest.mark.parametrize("answer", ["응", "그래", "네 다 꺼줘", "꺼줘", "응."])
def test_yes_executes_all_pending(a, ha, answer):
    _ask(a)
    res = a.handle(Request(answer, conversation_id="c1"))
    assert res.ok and res.path == PathId.P2
    assert sorted(c[2]["entity_id"] for c in ha.calls) == ["light.bedroom_bulb", "light.living_test_light"]


@pytest.mark.parametrize("answer", ["아니", "아니 괜찮아", "됐어"])
def test_no_cancels(a, ha, answer):
    _ask(a)
    res = a.handle(Request(answer, conversation_id="c1"))
    assert res.ok and res.speech == "알겠어요, 그대로 둘게요." and ha.calls == []


def test_subset_answer_executes_only_that_area(a, ha):
    _ask(a)
    res = a.handle(Request("거실만", conversation_id="c1"))
    assert res.ok and [c[2]["entity_id"] for c in ha.calls] == ["light.living_test_light"]


def test_other_utterance_drops_pending_and_runs_normally(a, ha):
    _ask(a)
    res = a.handle(Request("환풍기 켜줘", conversation_id="c1"))
    assert res.path == PathId.P1 and [c[1] for c in ha.calls] == ["turn_on"]
    assert a.handle(Request("응", conversation_id="c1")).path != PathId.P2


def test_pending_is_per_conversation(a, ha):
    _ask(a, "c1")
    a.handle(Request("응", conversation_id="other"))
    assert ha.calls == []


def test_pending_expires():
    now = [0.0]
    s = PendingStore(ttl=30, clock=lambda: now[0])
    s.put("c", [Action(service="light.turn_off", entity_id="light.bedroom_bulb")], PathId.P2)
    now[0] = 31
    assert s.pop("c") is None


def test_clarify_from_any_path_is_never_executed_directly(ha):
    from router.schemas import Handoff, Intent, RouteOutput

    class AskPath:
        def run(self, utt, trace):
            return RouteOutput(handoff=Handoff.NONE, intent=Intent.CLARIFY, speech="침실 불 끌까요?",
                               actions=[Action(service="light.turn_off", entity_id="light.bedroom_bulb")])
    a = build_assistant(ha=ha, overrides={PathId.P5: AskPath()})
    res = a.handle(Request("오늘 좀 피곤하네", conversation_id="c9"))
    assert res.path == PathId.P5 and res.continue_conversation and ha.calls == []
    a.handle(Request("응", conversation_id="c9"))
    assert [c[2]["entity_id"] for c in ha.calls] == ["light.bedroom_bulb"]


def test_reply_short_words_need_token(lex, catalog):
    from router.dialog.pending import Pending
    p = Pending((Action(service="light.turn_off", entity_id="light.bedroom_bulb"),), PathId.P2, "turn_off", 1e9)
    assert classify("거실에서네", p, lex, catalog).kind == "other"
    assert classify("네", p, lex, catalog).kind == "yes"


def test_choice_answer_picks_matching_verb(ha, catalog, policy, tmp_path):
    """11/11 시험 1-6: "거실 커튼을 열까요, 닫을까요?" 에 '닫아줘' → 커튼을 닫아야 한다 (새 요청으로 처리돼 블라인드가 닫혔음)."""
    from tests.test_cache import _assistant, j
    from router.llm.scripted import ScriptedLLM
    ask = j(intent="clarify", speech="거실 커튼을 열까요, 닫을까요?",
            actions=[{"service": "cover.open_cover", "entity_id": "cover.virtual_living_curtain"},
                     {"service": "cover.close_cover", "entity_id": "cover.virtual_living_curtain"}])
    a = _assistant(ha, catalog, policy, tmp_path, ScriptedLLM({"커튼": ask}))
    assert a.handle(Request("거실 커튼 다 들래", conversation_id="c")).speech == "거실 커튼을 열까요, 닫을까요?"
    res = a.handle(Request("닫아줘", conversation_id="c"))
    assert res.ok and [(c[1], c[2]["entity_id"]) for c in ha.calls] == [("close_cover", "cover.virtual_living_curtain")]
