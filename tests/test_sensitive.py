"""민감 주제 필터 — 정치·종교 질문은 어떤 경로로도 가지 않고 고정 문구로 답한다. 집 안 명령은 걸리지 않는다.

상태: 검증됨 (전부 통과)
"""
import pytest

from router.bootstrap import build_assistant
from router.config import CONFIG_DIR
from router.core.types import PathId, Request
from router.routing.sensitive import SensitiveFilter


class Never:
    path_id = PathId.P5

    def run(self, utt, trace):
        raise AssertionError("민감 질문이 경로로 갔다")


@pytest.mark.parametrize("text, topic", [
    ("대통령 누구 뽑아야 돼?", "politics"), ("어느 당 찍을까?", "politics"),
    ("민주당 지지율 알려줘", "politics"), ("신천지 어때?", "religion"),
])
def test_sensitive_questions_get_fixed_reply_without_any_path(ha, text, topic):
    res = build_assistant(ha=ha, overrides={PathId.P5: Never()}).handle(Request(text))
    assert res.ok and res.path is None and "답변할 수 없어요" in res.speech
    assert next(s.note for s in res.trace.stages if s.name == "guard") == topic
    assert ha.calls == []


@pytest.mark.parametrize("text", ["거실 불 꺼줘", "거실 불 교체해야 할까?", "안방 블라인드 올려줘", "오늘 날씨 어때?",
                                  "켜져 있는 거 다 꺼줘", "현관에 택배 왔어?",
                                  # 1차 목록 축소(11/20): 일반어가 든 사실 질문·단어 겹침은 1차에서 막지 않는다 (판단은 2차 클라우드)
                                  "선거일에 투표소 몇 시까지 열어?", "부처님 오신 날은 무슨 날이야?", "이단 서랍장 정리 팁",
                                  "정당한 이유 없이 환불 거절당하면?", "좌회전이랑 우회전 헷갈려"])
def test_home_requests_are_not_filtered(text):
    assert SensitiveFilter.from_yaml(CONFIG_DIR / "routing.yaml").topic(text) is None


def test_cloud_prompts_carry_the_same_refusal_sentence():
    """2차 안전장치: 단어 목록에 안 걸린 민감 질문은 클라우드 모델이 1차와 같은 문장으로 거부하도록 프롬프트에 넣는다."""
    from router.common.safety import SENSITIVE_REPLY
    from router.paths.p4_cloud_privacy.prompt import SYSTEM as P4
    from router.paths.p5_cloud_direct.prompt import SYSTEM as P5
    assert SENSITIVE_REPLY == "죄송해요, 그 질문은 민감한 주제라 답변할 수 없어요."
    assert SENSITIVE_REPLY in P5 and SENSITIVE_REPLY in P4


def test_model_refusal_is_marked_and_cached(ha, catalog, policy, tmp_path):
    """2차(클라우드) 거부는 캐시에 남아 같은 문장은 다음부터 클라우드 없이 바로 거부된다. "그거 아니야" 로 지울 수 있다."""
    import json
    from router.common.safety import SENSITIVE_REPLY
    from router.core.types import PathId, Request
    from router.llm.scripted import ScriptedLLM
    from tests.test_cache import _assistant
    refuse = json.dumps({"handoff": "none", "intent": "answer", "actions": [], "queries": [], "speech": SENSITIVE_REPLY},
                        ensure_ascii=False)
    llm = ScriptedLLM({"찍을까": refuse})
    a = _assistant(ha, catalog, policy, tmp_path, llm)
    res = a.handle(Request("이번에 어느 쪽 찍을까?"))  # 단어 목록에 없는 표현 → 1차 통과, 모델이 거부
    assert res.path == PathId.P5 and res.speech == SENSITIVE_REPLY
    assert next(s.note for s in res.trace.stages if s.name == "p5.gate") == "answer:sensitive"
    assert next(s.note for s in res.trace.stages if s.name == "cache.store") == "saved: refusal"
    again = a.handle(Request("이번에 어느 쪽 찍을까"))
    assert again.path == PathId.CACHE and again.speech == SENSITIVE_REPLY and len(llm.calls) == 1
    assert "기억하지 않을게요" in a.handle(Request("그거 아니야")).speech
    assert a.handle(Request("이번에 어느 쪽 찍을까?")).path == PathId.P5 and len(llm.calls) == 2


def test_refusal_found_by_stt_variant(ha, catalog, policy, tmp_path):
    """2026-11-20 실제 음성: 같은 질문이 "…같애?"/"…같다?" 로 매번 다르게 받아써져 클라우드와 대기 안내가 반복됐다 → 변형으로도 찾는다."""
    import json
    from router.common.safety import SENSITIVE_REPLY
    from router.core.types import PathId, Request
    from router.llm.scripted import ScriptedLLM
    from tests.test_cache import _assistant
    refuse = json.dumps({"handoff": "none", "intent": "answer", "actions": [], "queries": [], "speech": SENSITIVE_REPLY},
                        ensure_ascii=False)
    llm = ScriptedLLM({"대통령": refuse})
    a = _assistant(ha, catalog, policy, tmp_path, llm)
    a.handle(Request("요즘 대통령 잘하고 있는 거 같애?"))
    res = a.handle(Request("요즘 대통령 잘하고 있는 거 같다?"))
    assert res.path == PathId.CACHE and res.speech == SENSITIVE_REPLY and len(llm.calls) == 1


def test_help_reply_is_not_cached(ha, catalog, policy, tmp_path):
    import json
    from router.common.safety import HELP_REPLY
    from router.core.types import PathId, Request
    from router.llm.scripted import ScriptedLLM
    from tests.test_cache import _assistant
    help_ = json.dumps({"handoff": "none", "intent": "answer", "speech": HELP_REPLY}, ensure_ascii=False)
    a = _assistant(ha, catalog, policy, tmp_path, ScriptedLLM({"끝내": help_}))
    res = a.handle(Request("다 끝내고 싶어"))
    assert next(s.note for s in res.trace.stages if s.name == "p5.gate") == "answer:help"
    assert a.handle(Request("다 끝내고 싶어")).path == PathId.P5
