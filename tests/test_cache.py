"""경로 캐시 — P5 가 처리해 실행에 성공한 제어·조회는 저장되고, 같은 발화는 다음부터 클라우드 없이 캐시 경로가 처리한다.

상태: 검증됨 (전부 통과)
"""
import json

from router.bootstrap import build_assistant
from router.cache.store import RouteCache, cache_key
from router.config import Settings
from router.context.store import ContextStore
from router.core.catalog import Catalog, Device
from router.core.types import PathId, Request
from router.llm.scripted import ScriptedLLM
from router.paths.p5_cloud_direct.factory import build_p5
from router.schemas import RouteOutput
from tests.test_p5_external import fake_open_meteo


def j(**kw):
    return json.dumps({"handoff": "none", "intent": "answer", "actions": [], "queries": [], "speech": "", **kw}, ensure_ascii=False)


OFF = j(intent="control", actions=[{"service": "light.turn_off", "entity_id": "light.living_test_light"}], speech="꺼 드릴게요")


def _assistant(ha, catalog, policy, tmp_path, llm):
    s = Settings(ha_url="", ha_token=None, home_lat=37.38, home_lon=126.67)
    p5 = build_p5(catalog, policy, s, ContextStore(ha), llm=llm, get=fake_open_meteo, cache=tmp_path / "ext.json")
    return build_assistant(ha=ha, overrides={PathId.P5: p5})


def test_first_time_p5_then_cache_hit_without_cloud(ha, catalog, policy, tmp_path):
    llm = ScriptedLLM({"형광등": OFF})
    a = _assistant(ha, catalog, policy, tmp_path, llm)
    first = a.handle(Request("거실 형광등 꺼줘"))
    assert first.ok and first.path == PathId.P5
    assert next(s.note for s in first.trace.stages if s.name == "cache.store") == "saved"
    again = build_assistant(ha=ha, overrides={PathId.P5: build_p5(catalog, policy, Settings(ha_url="", ha_token=None),
                                                                     ContextStore(ha), llm=llm)}).handle(Request("거실 형광등 꺼 줘?"))
    assert again.ok and again.path == PathId.CACHE and again.speech == "거실 불은 이미 꺼져 있어요."  # 문장은 실행 결과로 다시 만든다 (첫 요청에서 이미 껐음)
    assert len(llm.calls) == 1  # 두 번째는 클라우드를 부르지 않음


def test_answers_and_clarify_are_not_cached(ha, catalog, policy, tmp_path):
    llm = ScriptedLLM({"주가": j(speech="지금은 확인할 수 없어요."),
                       "그거": j(intent="clarify", speech="어느 것을 끌까요?",
                                 actions=[{"service": "light.turn_off", "entity_id": "light.bedroom_bulb"}])})
    a = _assistant(ha, catalog, policy, tmp_path, llm)
    for text in ["삼성전자 주가 올랐어?", "그거 좀 어떻게 해봐"]:
        a.handle(Request(text, conversation_id="c"))
        assert a.handle(Request(text, conversation_id="d")).path == PathId.P5


def test_failed_execution_is_not_cached(ha, catalog, policy, tmp_path):
    ha.states.pop("light.living_test_light")  # HA 호출이 실패하는 상황
    a = _assistant(ha, catalog, policy, tmp_path, ScriptedLLM({"형광등": OFF}))
    res = a.handle(Request("거실 형광등 꺼줘"))
    assert not res.ok and not any(s.name == "cache.store" for s in res.trace.stages)


def test_catalog_change_invalidates(tmp_path, catalog):
    out = RouteOutput.model_validate_json(OFF)
    c = RouteCache(tmp_path / "c.json", catalog)
    assert c.put("거실 형광등 꺼줘", out) == "saved" and c.get("거실형광등꺼줘") is not None
    changed = Catalog([*catalog, Device("light.kitchen", "주방 불", "light", "주방")])
    assert RouteCache(tmp_path / "c.json", changed).get("거실 형광등 꺼줘") is None
    assert RouteCache(tmp_path / "c.json", catalog).get("거실 형광등 꺼줘").speech == ""  # 문장은 저장하지 않음


def test_cache_key_ignores_spacing_and_punctuation():
    assert cache_key("거실 불 좀 꺼 줘?") == cache_key("거실불좀꺼줘")


def test_correction_right_after_cached_request_forgets_it(ha, catalog, policy, tmp_path):
    llm = ScriptedLLM({"형광등": OFF})
    a = _assistant(ha, catalog, policy, tmp_path, llm)
    a.handle(Request("거실 형광등 꺼줘"))
    assert a.handle(Request("거실 형광등 꺼줘")).path == PathId.CACHE
    res = a.handle(Request("아니 그거 아니야"))
    assert res.ok and "기억하지 않을게요" in res.speech
    assert next(s.note for s in res.trace.stages if s.name == "cache.forget") == "거실 형광등 꺼줘"
    assert a.handle(Request("거실 형광등 꺼줘")).path == PathId.P5  # 지워져서 다시 클라우드로


def test_correction_only_applies_to_the_previous_request(ha, catalog, policy, tmp_path):
    a = _assistant(ha, catalog, policy, tmp_path, ScriptedLLM({"형광등": OFF}))
    a.handle(Request("거실 형광등 꺼줘"))
    a.handle(Request("침실 불 켜줘"))  # P1 — 캐시와 무관한 요청이 끼면 정정 대상이 아니다
    res = a.handle(Request("그거 아니야"))
    assert not any(s.name == "cache.forget" for s in res.trace.stages)


def _store_note(res):
    return next(s.note for s in res.trace.stages if s.name == "cache.store")


def test_wrong_device_is_asked_not_executed(ha, catalog, policy, tmp_path):
    """발화의 위치와 맞지 않는 장치를 고르면 실행하지 않고 되묻는다. '응' 하면 실행하지만 캐시에는 남기지 않는다."""
    wrong = j(intent="control", actions=[{"service": "light.turn_off", "entity_id": "light.bedroom_bulb"}])
    a = _assistant(ha, catalog, policy, tmp_path, ScriptedLLM({"형광등": wrong}))
    res = a.handle(Request("거실 형광등 꺼줘", conversation_id="c"))
    assert res.speech == "말씀하신 장치와 다른 것 같아요. 침실 불을 끌까요?" and ha.calls == []
    assert next(s.note for s in res.trace.stages if s.name == "conflict").startswith("위치 불일치")
    assert a.handle(Request("응", conversation_id="c")).ok and ha.calls[-1][2]["entity_id"] == "light.bedroom_bulb"
    assert a.handle(Request("거실 형광등 꺼줘")).path == PathId.P5


def test_unknown_word_with_wrong_kind_is_asked(ha, catalog, policy, tmp_path):
    """11/18 시험: "과실 불까? 아니 제법 말했어" 류 — 발화는 불인데 모델이 제습기를 켬."""
    wrong = j(intent="control", actions=[{"service": "switch.turn_on", "entity_id": "switch.virtual_dehumidifier"}])
    a = _assistant(ha, catalog, policy, tmp_path, ScriptedLLM({"불": wrong}))
    res = a.handle(Request("과실 불까 해줘"))
    assert res.speech == "말씀하신 장치와 다른 것 같아요. 제습기를 켤까요?" and ha.calls == []


def test_self_correction_in_the_middle_does_nothing(ha, catalog, policy, tmp_path):
    llm = ScriptedLLM({})
    a = _assistant(ha, catalog, policy, tmp_path, llm)
    for text in ["거실 불 켜 아니 제목 말했어", "과실 불까? 아니 제법 말했어"]:
        res = a.handle(Request(text))
        assert res.speech == "알겠어요. 다시 말씀해 주세요." and ha.calls == [] and llm.calls == []
    assert a.handle(Request("아니 거실 불 꺼줘")).path == PathId.P1  # 첫 단어 '아니'는 평소대로


def test_no_clue_in_utterance_is_not_cached(ha, catalog, policy, tmp_path):
    a = _assistant(ha, catalog, policy, tmp_path, ScriptedLLM({"형광등": OFF}))
    assert _store_note(a.handle(Request("형광등 꺼줘"))).startswith("skip: 확인할 단서 없음")


FAN_ON = j(intent="control", actions=[{"service": "switch.turn_on", "entity_id": "switch.bath_fan"}])


def test_matching_kind_is_cached(ha, catalog, policy, tmp_path):
    a = _assistant(ha, catalog, policy, tmp_path, ScriptedLLM({"돌려": FAN_ON}))
    a.handle(Request("환풍기 좀 돌려줘", conversation_id="c"))  # 규칙 사전에 없는 동사 → 먼저 묻는다
    assert _store_note(a.handle(Request("응", conversation_id="c"))) == "saved"


def test_unknown_verb_is_asked_then_saved_after_yes(ha, catalog, policy, tmp_path):
    """2026-11-20 결정: 규칙 사전에 없는 동사('돌려')를 클라우드가 해석한 제어는 실행 전에 묻고, '응' 뒤에만 저장한다."""
    llm = ScriptedLLM({"돌려": FAN_ON})
    a = _assistant(ha, catalog, policy, tmp_path, llm)
    ask = a.handle(Request("환풍기 좀 돌려줘", conversation_id="c"))
    assert ask.speech == "환풍기를 켤까요?" and ask.continue_conversation and ha.calls == []
    assert any(s.name == "confirm_new" for s in ask.trace.stages)
    yes = a.handle(Request("응", conversation_id="c"))
    assert yes.ok and ha.calls[-1][2]["entity_id"] == "switch.bath_fan"
    again = a.handle(Request("환풍기 좀 돌려줘", conversation_id="d"))  # 다음부터는 묻지 않고 캐시로 실행
    assert again.path == PathId.CACHE and again.ok and len(llm.calls) == 1


def test_unknown_verb_declined_is_not_saved(ha, catalog, policy, tmp_path):
    """11/18 시험: '거실 커튼 닫을래' → 받아쓰기 '다 들래' → 클라우드가 '열기'로 해석. 이제 열기 전에 묻고, '아니'면 저장도 실행도 안 한다."""
    curtain = j(intent="control", actions=[{"service": "cover.open_cover", "entity_id": "cover.virtual_living_curtain"}])
    a = _assistant(ha, catalog, policy, tmp_path, ScriptedLLM({"들래": curtain}))
    assert a.handle(Request("거실 커튼 다 들래", conversation_id="c")).speech == "거실 커튼을 열까요?"
    a.handle(Request("아니", conversation_id="c"))
    assert ha.calls == [] and a.handle(Request("거실 커튼 다 들래", conversation_id="d")).path == PathId.P5


def test_known_verb_control_is_saved_without_asking(ha, catalog, policy, tmp_path):
    a = _assistant(ha, catalog, policy, tmp_path, ScriptedLLM({"형광등": OFF}))
    res = a.handle(Request("거실 형광등 꺼줘", conversation_id="c"))
    assert res.ok and _store_note(res) == "saved" and not any(s.name == "confirm_new" for s in res.trace.stages)


def test_clarify_with_several_candidates_is_not_saved_even_after_yes(ha, catalog, policy, tmp_path):
    """되묻기(여러 장치 후보)는 '응' 해도 저장하지 않는다 — 같은 말이 다음에는 다른 장치를 뜻할 수 있다."""
    both = j(intent="clarify", speech="어느 불을 끌까요?", actions=[
        {"service": "light.turn_off", "entity_id": "light.bedroom_bulb"},
        {"service": "light.turn_off", "entity_id": "light.living_test_light"}])
    a = _assistant(ha, catalog, policy, tmp_path, ScriptedLLM({"그거": both}))
    a.handle(Request("그거 좀 꺼봐", conversation_id="c"))
    yes = a.handle(Request("응", conversation_id="c"))
    assert yes.ok and not any(s.name == "cache.store" for s in yes.trace.stages)


def test_stt_variant_hits_cache(ha, catalog, policy, tmp_path):
    """받아쓰기 변형: '돌려줘'로 저장된 것을 '들려줘'(자모 1개 차이, 뜻 단어 같음)도 쓴다."""
    llm = ScriptedLLM({"돌려": FAN_ON})
    a = _assistant(ha, catalog, policy, tmp_path, llm)
    a.handle(Request("환풍기 좀 돌려줘", conversation_id="c"))
    a.handle(Request("응", conversation_id="c"))
    res = a.handle(Request("환풍기 좀 들려줘", conversation_id="d"))
    assert res.path == PathId.CACHE and res.ok and len(llm.calls) == 1
    assert "받아쓰기 변형" in next(s.note for s in res.trace.stages if s.name == "cache.lookup")


def test_opposite_meaning_is_not_a_variant(catalog, tmp_path):
    from router.config import CONFIG_DIR
    from router.nlu.lexicon import Lexicon
    c = RouteCache(tmp_path / "c.json", catalog, Lexicon.from_yaml(CONFIG_DIR / "lexicon_ko.yaml"))
    c.put("거실 라이트 꺼줘", RouteOutput.model_validate_json(OFF))
    assert c.get("거실 라이트 꺼죠") is not None  # 어미만 다른 변형
    for text in ["거실 라이트 켜줘", "침실 라이트 꺼줘", "거실 라이트 꺼져 있어?", "거실 라이트 2개 꺼줘"]:
        assert c.get(text) is None, text


def test_forget_removes_the_entry_found_by_variant(catalog, tmp_path):
    from router.config import CONFIG_DIR
    from router.nlu.lexicon import Lexicon
    c = RouteCache(tmp_path / "c.json", catalog, Lexicon.from_yaml(CONFIG_DIR / "lexicon_ko.yaml"))
    c.put("거실 라이트 꺼줘", RouteOutput.model_validate_json(OFF))
    assert c.forget("거실 라이트 꺼죠") and len(c) == 0


def test_correction_with_nothing_to_forget_asks_again_without_cloud(ha, catalog, policy, tmp_path):
    llm = ScriptedLLM({})
    a = _assistant(ha, catalog, policy, tmp_path, llm)
    a.handle(Request("환풍기 켜줘"))  # P1 — 지울 캐시가 없음 (11/11 시험 01:39 '그거 아니야' 가 클라우드로 가서 실패)
    res = a.handle(Request("그거 아니야"))
    assert res.ok and res.speech == "알겠어요. 다시 말씀해 주세요." and llm.calls == []


def test_correction_followed_by_new_command_runs_the_command(ha, catalog, policy, tmp_path):
    a = _assistant(ha, catalog, policy, tmp_path, ScriptedLLM({"형광등": OFF}))
    a.handle(Request("거실 형광등 꺼줘"))
    res = a.handle(Request("그거 말고 환풍기 꺼줘"))
    assert not any(s.name == "cache.forget" for s in res.trace.stages) and "다시 말씀해" not in (res.speech or "")
    assert a.handle(Request("거실 형광등 꺼줘")).path == PathId.CACHE  # 캐시는 그대로


def test_tag_question_ending_in_aniya_is_not_a_self_correction(ha, catalog, policy, tmp_path):
    """11/20 시험 세트 t10: '…잘못된 정책 아니야?' 를 말하다 고친 것으로 보고 "다시 말씀해 주세요" 라고 답했다."""
    a = _assistant(ha, catalog, policy, tmp_path, ScriptedLLM({"정책": j(speech="답")}))
    for text in ["부동산 세금 올리는 거 솔직히 잘못된 정책 아니야?", "이거 맞는 거 아니?"]:
        assert a.handle(Request(text)).path == PathId.P5


def test_conditional_question_is_not_a_command(ha, catalog, policy, tmp_path):
    """11/20 시험 세트 t45: "환풍기 하루 종일 틀어두면 전기세 많이 나와?" 에 환풍기를 켰다."""
    a = _assistant(ha, catalog, policy, tmp_path, ScriptedLLM({"전기세": j(speech="조금 나와요")}))
    for text in ["환풍기 하루 종일 틀어두면 전기세 많이 나와?", "에어컨 켜면 습도 내려가?",
                 # 2026-11-20 실제 음성: '켜두면' 이 이렇게 받아써져 P1 이 에어컨을 켰다
                 "에어컨 켜트면 전기세 많이 나와?", "에어컨 켜는 전기세 많이 나와?", "에어컨 켜져 정비 새 많이 나와?"]:
        res = a.handle(Request(text))
        assert res.path == PathId.P5 and ha.calls == []


def test_question_without_clarify_keeps_listening(ha, catalog, policy, tmp_path):
    """2026-12-02: 모델이 intent=clarify 없이 질문만 내도("열까요, 닫을까요?") 이어 듣기를 켠다. 일반 답변은 그대로."""
    ask_only = j(intent="answer", actions=[], speech="블라인드를 열까요, 닫을까요?")
    plain = j(intent="answer", actions=[], speech="블라인드는 열려 있어요.")
    a = _assistant(ha, catalog, policy, tmp_path, ScriptedLLM({"블라인드 켜": ask_only, "블라인드 상태": plain}))
    r = a.handle(Request("블라인드 켜줘", conversation_id="c"))
    assert r.speech == "블라인드를 열까요, 닫을까요?" and r.continue_conversation and ha.calls == []
    r = a.handle(Request("블라인드 상태 알려줘", conversation_id="d"))
    assert not r.continue_conversation


def test_answer_to_question_goes_to_p5_with_context(ha, catalog, policy, tmp_path):
    """질문만 한 뒤의 대답("닫아줘")은 앞 요청·질문과 묶여 P5 로 간다. '아니'는 취소."""
    ask_only = j(intent="answer", actions=[], speech="블라인드를 열까요, 닫을까요?")
    close = j(intent="control", actions=[{"service": "cover.close_cover", "entity_id": "cover.virtual_bedroom_blind"}])
    llm = ScriptedLLM({"되물었다": close, "블라인드 켜": ask_only})
    a = _assistant(ha, catalog, policy, tmp_path, llm)
    a.handle(Request("블라인드 켜줘", conversation_id="c"))
    r = a.handle(Request("닫아줘", conversation_id="c"))
    sent = llm.calls[-1][-1]["content"]
    assert r.path == PathId.P5 and "블라인드를 열까요, 닫을까요?" in sent and sent.endswith("닫아줘")
    assert ha.calls[-1][2]["entity_id"] == "cover.virtual_bedroom_blind"
    a.handle(Request("블라인드 켜줘", conversation_id="d"))
    n = len(llm.calls)
    assert a.handle(Request("아니", conversation_id="d")).speech == "알겠어요, 그대로 둘게요." and len(llm.calls) == n


def test_counter_answer_to_clarify_uses_context(ha, catalog, policy, tmp_path):
    """"커튼을 열까요?" → "닫아": 장치 없이 다른 동작으로 답하면 맥락과 묶어 P5 로 (P2 가 '모두 닫을까요?'로 다시 묻지 않게). 묶음 문장은 캐시에 안 남는다."""
    ask = j(intent="clarify", actions=[{"service": "cover.open_cover", "entity_id": "cover.virtual_living_curtain"}], speech="커튼을 열까요?")
    close = j(intent="control", actions=[{"service": "cover.close_cover", "entity_id": "cover.virtual_living_curtain"}])
    llm = ScriptedLLM({"되물었다": close, "커튼 켜": ask})
    a = _assistant(ha, catalog, policy, tmp_path, llm)
    a.handle(Request("커튼 켜줘", conversation_id="c"))
    r = a.handle(Request("닫아", conversation_id="c"))
    assert r.path == PathId.P5 and ha.calls[-1][1] == "close_cover"
    assert all(s.name != "cache.store" for s in r.trace.stages)
