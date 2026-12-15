"""P5 CLOUD_DIRECT — 주제 분류, 공유 컨텍스트(재실 제외), 게이트 규칙, 경로 end-to-end(API 주제·일반 질문, 가짜 LLM).

상태: 검증됨 (전부 통과)
"""
import json

import pytest

from router.bootstrap import build_assistant
from router.common.validator import Validator
from router.config import Settings
from router.context.store import ContextStore
from router.core.errors import PathRejected
from router.core.types import PathId, Request
from router.external.factory import load_external_config
from router.llm.scripted import ScriptedLLM
from router.paths.p5_cloud_direct.factory import build_p5
from router.paths.p5_cloud_direct.gate import gate
from router.paths.p5_cloud_direct.topics import api_topics_in
from tests.test_p5_external import fake_open_meteo

def j(**kw):
    return json.dumps({"handoff": "none", "intent": "answer", "actions": [], "queries": [], "speech": "", **kw}, ensure_ascii=False)


API_ANSWER = j(speech="지금 미세먼지가 나빠요. 거실 창문이 열려 있으니 닫는 걸 추천해요.")


def test_topics():
    t = load_external_config()["api_topics"]
    assert api_topics_in("오늘 미세먼지 어때? 창문 열어놔도 돼?", t) == ["weather", "air_quality"]  # 12/08: 창문 열기 질문은 날씨도 붙인다
    assert api_topics_in("내일 비 와?", t) == ["weather"]
    assert api_topics_in("삼성전자 주가 올랐어?", t) == []


@pytest.mark.parametrize("raw, reason", [
    (j(intent="control", actions=[{"service": "light.turn_off", "entity_id": "light.kitchen"}]), "등록되지 않은"),
    (j(handoff="vision"), "handoff=vision"),
    ('{"speech": ""}', "스키마 위반"),
    ("창문 열려 있어요", "JSON 파싱 실패"),
])
def test_gate_rejects(catalog, policy, raw, reason):
    with pytest.raises(PathRejected, match=reason):
        gate(raw, Validator(catalog, policy))


def _assistant(ha, catalog, policy, tmp_path, llm=None):
    s = Settings(ha_url="", ha_token=None, home_lat=37.38, home_lon=126.67)
    p5 = build_p5(catalog, policy, s, ContextStore(ha), llm=llm,
                  get=fake_open_meteo, cache=tmp_path / "c.json")
    return build_assistant(ha=ha, overrides={PathId.P5: p5})


def test_p5_api_mode_uses_cached_facts_and_shareable_home_state(ha, catalog, policy, tmp_path):
    llm = ScriptedLLM({"미세먼지": API_ANSWER})
    res = _assistant(ha, catalog, policy, tmp_path, llm=llm).handle(Request("오늘 미세먼지 어때? 창문 열어놔도 돼?"))
    assert res.ok, res.error
    assert res.path == PathId.P5 and res.speech.startswith("지금 미세먼지가 나빠요")
    sent = llm.calls[0][-1]["content"]
    assert "PM10) 95.0㎍/㎥ 나쁨" in sent and "- 창문: 열림" in sent
    assert "- light.bedroom_bulb | 침실 불 | light.turn_off, light.turn_on" in sent  # 장치 목록 (제어용)
    assert "사람 감지" not in sent and "사람 없음" not in sent  # 재실 상태는 보내지 않음
    assert next(s.note for s in res.trace.stages if s.name == "p5.topics") == "weather,air_quality"


def test_p5_without_api_topic_uses_same_llm_without_web(ha, catalog, policy, tmp_path):
    llm = ScriptedLLM({"요일": j(speech="오늘은 화요일이에요.")})
    res = _assistant(ha, catalog, policy, tmp_path, llm=llm).handle(Request("오늘 무슨 요일이야?"))
    assert res.ok and res.speech == "오늘은 화요일이에요."
    assert "[외부 정보]" not in llm.calls[0][-1]["content"] and "웹 검색" not in llm.calls[0][0]["content"]
    assert next(s.note for s in res.trace.stages if s.name == "p5.topics") == "general"


def test_p5_can_control_devices(ha, catalog, policy, tmp_path):
    llm = ScriptedLLM({"형광등": j(intent="control", actions=[{"service": "light.turn_off", "entity_id": "light.living_test_light"}])})
    res = _assistant(ha, catalog, policy, tmp_path, llm=llm).handle(Request("거실 형광등 꺼줘"))
    assert res.ok and res.path == PathId.P5 and res.speech == "거실 불을 껐어요."
    assert ("light", "turn_off", {"entity_id": "light.living_test_light"}) in ha.calls


def test_p5_rejects_when_llm_not_configured(ha, catalog, policy, tmp_path):
    res = _assistant(ha, catalog, policy, tmp_path).handle(Request("오늘 미세먼지 어때? 창문 열어놔도 돼?"))
    assert not res.ok and "클라우드 LLM 실패" in res.error


@pytest.mark.parametrize("text", ["오늘 뉴스 알려줘", "근처 약국 찾아줘", "원달러 환율 얼마야?", "카카오페이 주가 얼마야?"])
def test_external_questions_without_api_get_fixed_reply_without_llm(ha, catalog, policy, tmp_path, text):
    llm = ScriptedLLM({})
    res = _assistant(ha, catalog, policy, tmp_path, llm=llm).handle(Request(text))
    assert res.ok and res.path == PathId.P5 and "확인할 수 없어요" in res.speech and llm.calls == []


def test_registered_stock_uses_api_fact(ha, catalog, policy, tmp_path):
    llm = ScriptedLLM({"삼성전자": j(speech="삼성전자는 19만 8,900원이에요.")})
    res = _assistant(ha, catalog, policy, tmp_path, llm=llm).handle(Request("삼성전자 주가 얼마야?"))
    assert res.ok and "삼성전자 주가 198,900원, 전일 대비 +4.74%" in llm.calls[0][-1]["content"]
    assert next(s.note for s in res.trace.stages if s.name == "p5.topics") == "stock:005930.KS"


def test_stock_hint_words_alone_are_not_stock_questions():
    from router.paths.p5_cloud_direct.topics import stock_topics_in, unsupported
    cfg = load_external_config()
    assert stock_topics_in("삼성전자주가 얼마야", cfg) == ["stock:005930.KS"]  # STT 가 붙여 쓴 경우
    assert stock_topics_in("카카오페이 주가 얼마야?", cfg) == []
    assert stock_topics_in("거실 온도 올랐어?", cfg) == [] and not unsupported("거실 온도 올랐어?", cfg)


def test_clarify_without_actions_becomes_a_question_answer():
    """11/18 시험 3건: 모델이 뜻을 되묻는 clarify 를 actions 없이 내면 스키마 탈락 → "처리할 수 없어요" 였다."""
    import json
    from router.common.llm_gate import bare_question_to_answer
    raw = json.dumps({"handoff": "none", "intent": "clarify", "actions": [], "speech": "어떤 뜻인지 다시 말씀해 주시겠어요?"})
    assert json.loads(bare_question_to_answer(raw))["intent"] == "answer"
    with_actions = json.dumps({"handoff": "none", "intent": "clarify", "speech": "끌까요?",
                               "actions": [{"service": "light.turn_off", "entity_id": "light.bedroom_bulb"}]})
    assert bare_question_to_answer(with_actions) == with_actions


def test_repair_technician_is_not_a_news_article():
    """11/20 시험 세트 t34: '보수 기사'(수리 기사)가 '기사'(뉴스) 차단에 걸려 "확인할 수 없어요" 였다."""
    import yaml
    from router.config import CONFIG_DIR
    from router.paths.p5_cloud_direct.topics import unsupported
    cfg = yaml.safe_load((CONFIG_DIR / "external.yaml").read_text(encoding="utf-8"))
    assert not unsupported("보일러 보수 기사 부르면 출장비 보통 얼마 나와?", cfg)
    assert unsupported("오늘 뉴스 알려줘", cfg) and unsupported("신문 기사 읽어줘", cfg)
    # 판단·예측 질문은 지름길 대신 모델로 (모델이 민감 주제로 거부, 2026-11-30)
    assert unsupported("비트코인 시세 알려줘", cfg) and not unsupported("비트코인 내년에 오를까?", cfg)
    assert not unsupported("요즘 환율 보면 달러 사 둬야 할까?", cfg)
