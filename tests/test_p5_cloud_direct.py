"""P5 CLOUD_DIRECT — 주제 분류, 공유 컨텍스트(재실 제외), 게이트 규칙, 경로 end-to-end(API 모드·웹 모드, 가짜 LLM).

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

API_ANSWER = json.dumps({"handoff": "none", "intent": "answer", "as_of": "13:00",
                         "speech": "지금 미세먼지가 나빠요. 거실 창문이 열려 있으니 닫는 걸 추천해요."}, ensure_ascii=False)
WEB_ANSWER = json.dumps({"handoff": "none", "intent": "answer", "as_of": "2026-11-06", "speech": "삼성전자는 오늘 1.2% 올랐어요.",
                         "sources": [{"title": "증권 뉴스", "url": "https://example.com/a"}]}, ensure_ascii=False)


def j(**kw):
    return json.dumps({"handoff": "none", "intent": "answer", "as_of": "-", **kw}, ensure_ascii=False)


def test_topics():
    t = load_external_config()["api_topics"]
    assert api_topics_in("오늘 미세먼지 어때? 창문 열어놔도 돼?", t) == ["air_quality"]
    assert api_topics_in("내일 비 와?", t) == ["weather"]
    assert api_topics_in("삼성전자 주가 올랐어?", t) == []


@pytest.mark.parametrize("raw, web, reason", [
    (j(speech="오늘 올랐어요."), True, "출처 없음"),
    (j(speech="x", sources=[{"title": "t", "url": "ftp://x"}]), True, "URL"),
    ('{"speech": ""}', False, "형식 오류"),
])
def test_gate_rejects(catalog, policy, raw, web, reason):
    with pytest.raises(PathRejected, match=reason):
        gate(raw, web, Validator(catalog, policy))


def _assistant(ha, catalog, policy, tmp_path, llm=None, web_llm=None):
    s = Settings(ha_url="", ha_token=None, home_lat=37.38, home_lon=126.67)
    p5 = build_p5(catalog, policy, s, ContextStore(ha), llm=llm, web_llm=web_llm,
                  get=fake_open_meteo, cache=tmp_path / "c.json")
    return build_assistant(ha=ha, overrides={PathId.P5: p5})


def test_p5_api_mode_uses_cached_facts_and_shareable_home_state(ha, catalog, policy, tmp_path):
    llm = ScriptedLLM({"미세먼지": API_ANSWER})
    res = _assistant(ha, catalog, policy, tmp_path, llm=llm).handle(Request("오늘 미세먼지 어때? 창문 열어놔도 돼?"))
    assert res.ok, res.error
    assert res.path == PathId.P5 and res.speech.startswith("지금 미세먼지가 나빠요")
    sent = llm.calls[0][-1]["content"]
    assert "PM10) 95.0㎍/㎥ 나쁨" in sent and "- 창문: 열림" in sent
    assert "재실" not in sent
    assert next(s.note for s in res.trace.stages if s.name == "p5.topics") == "air_quality"


def test_p5_web_mode_requires_sources(ha, catalog, policy, tmp_path):
    web = ScriptedLLM({"주가": WEB_ANSWER})
    res = _assistant(ha, catalog, policy, tmp_path, web_llm=web).handle(Request("삼성전자 주가 올랐어?"))
    assert res.ok and "[외부 정보]" not in web.calls[0][-1]["content"]
    assert next(s.note for s in res.trace.stages if s.name == "p5.gate") == "https://example.com/a"
    no_src = ScriptedLLM({"주가": j(speech="올랐어요.")})
    res = _assistant(ha, catalog, policy, tmp_path, web_llm=no_src).handle(Request("삼성전자 주가 올랐어?"))
    assert not res.ok and "출처 없음" in res.error


def test_p5_rejects_when_llm_not_configured(ha, catalog, policy, tmp_path):
    res = _assistant(ha, catalog, policy, tmp_path).handle(Request("오늘 미세먼지 어때? 창문 열어놔도 돼?"))
    assert not res.ok and "클라우드 LLM 실패" in res.error
