"""P3 모듈 — 상태 라벨, 컨텍스트 텍스트, 프롬프트, 게이트, 경로(가짜 LLM).

상태: 검증됨 (전부 통과)
"""
import json
from datetime import datetime

import pytest

from router.common.validator import Validator
from router.context.house import HouseContext
from router.context.labels import state_label
from router.core.errors import PathRejected
from router.core.trace import Trace
from router.core.types import Request, Utterance
from router.llm.scripted import ScriptedLLM
from router.core.clock import ko_time
from router.paths.p3_local_llm.context_text import render
from router.common.llm_gate import gate
from router.paths.p3_local_llm.path import LocalLLMPath
from router.paths.p3_local_llm.prompt import build_messages

FX = {"now": "2026-11-04T13:30:00",
      "states": {"light.bedroom_bulb": "off", "binary_sensor.living_window": "on", "sensor.temp_sensor_1_humidity": "55"},
      "events": [{"at": "2026-11-04T08:10:00", "entity_id": "binary_sensor.living_window", "from": "off", "to": "on"},
                 {"at": "2026-11-04T08:53:00", "entity_id": "binary_sensor.entry_presence", "from": "on", "to": "off"}]}


def test_state_labels():
    assert state_label("window", "on") == "열림"
    assert state_label("presence", "off") == "사람 없음"
    assert state_label("humidity", "55") == "55%"
    assert state_label("light", None) == "알 수 없음"


def test_ko_time():
    assert ko_time(datetime(2026, 11, 4, 8, 5)) == "11월 4일 오전 8시 5분"
    assert ko_time(datetime(2026, 11, 4, 0, 30)) == "11월 4일 오전 12시 30분"
    assert ko_time(datetime(2026, 11, 4, 20, 15)) == "11월 4일 오후 8시 15분"


def test_render_lists_devices_and_events(catalog, policy):
    text = render(HouseContext.from_fixture(FX), catalog, policy)
    assert "- light.bedroom_bulb | 침실 불 | 현재: 꺼짐 | 가능한 서비스: light.turn_off, light.turn_on" in text
    assert "binary_sensor.living_window | 창문 | 현재: 열림 | 가능한 서비스: 없음 (조회만 가능)" in text
    assert "- 11월 4일 오전 8시 53분 현관 재실 센서: 사람 감지됨 → 사람 없음" in text


def test_build_messages_puts_utterance_last():
    msgs = build_messages("컨텍스트", "창문 닫았어?")
    assert msgs[0]["role"] == "system" and msgs[-1]["content"].endswith("[사용자 발화]\n창문 닫았어?")


@pytest.mark.parametrize("raw, passed, reason_part", [
    ('{"handoff":"none","intent":"answer","speech":"열려 있어요."}', True, None),
    ('{"handoff":"vision","intent":"query"}', False, "handoff=vision"),
    ('{"handoff":"none","intent":"control","actions":[{"service":"light.turn_on","entity_id":"light.kitchen"}]}', False, "등록되지 않은"),
    ('창문은 열려 있어요', False, "JSON 파싱 실패"),
    ('{"handoff":"none","intent":"control"}', False, "스키마 위반"),
])
def test_gate(catalog, policy, raw, passed, reason_part):
    g = gate(raw, Validator(catalog, policy))
    assert g.passed == passed
    if reason_part:
        assert any(reason_part in r for r in g.reasons)


def _path(catalog, policy, reply):
    llm = ScriptedLLM({"창문": reply})
    return LocalLLMPath(llm, lambda: HouseContext.from_fixture(FX), catalog, policy), llm


def test_path_returns_gated_output(catalog, policy):
    reply = json.dumps({"handoff": "none", "intent": "answer", "speech": "아니요, 창문은 열려 있어요."}, ensure_ascii=False)
    path, llm = _path(catalog, policy, reply)
    trace = Trace()
    out = path.run(Utterance(Request("나 아까 나갈 때 창문 닫고 나갔어?"), ""), trace)
    assert out.speech.startswith("아니요")
    assert trace.names() == ["p3.context", "p3.generate", "p3.gate"]
    assert "현재 시각: 11월 4일 오후 1시 30분" in llm.calls[0][-1]["content"]


def test_path_rejects_on_gate_failure(catalog, policy):
    path, _ = _path(catalog, policy, "모르겠어요")
    with pytest.raises(PathRejected, match="게이트 탈락"):
        path.run(Utterance(Request("창문 닫았어?"), ""), Trace())


def test_llm_schema_limits_entities_to_catalog(catalog, policy):
    from router.common.llm_schema import build_llm_schema
    s = build_llm_schema(catalog, policy)
    action = s["properties"]["actions"]["items"]["properties"]
    assert "light.bedroom_bulb" in action["entity_id"]["enum"]
    assert "binary_sensor.living_window" not in action["entity_id"]["enum"]
    assert set(action["service"]["enum"]) == {"light.turn_on", "light.turn_off", "switch.turn_on", "switch.turn_off",
                                               "climate.turn_on", "climate.turn_off", "fan.turn_on", "fan.turn_off",
                                               "cover.open_cover", "cover.close_cover"}
    assert "pattern" not in str(s) and "maxLength" not in str(s)
