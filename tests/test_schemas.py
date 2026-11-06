"""RouteOutput 스키마 — 통과해야 할 출력 / 탈락해야 할 출력.

상태: 검증됨 (전부 통과)
"""
import json

import pytest
from pydantic import ValidationError

from router.schemas import RouteOutput, json_schema


def parse(obj: dict) -> RouteOutput:
    return RouteOutput.model_validate_json(json.dumps(obj, ensure_ascii=False))


VALID = {
    "control_multi": {
        "handoff": "none", "intent": "control",
        "actions": [
            {"service": "light.turn_off", "entity_id": "light.living_room_main"},
            {"service": "climate.set_temperature", "entity_id": "climate.living_room",
             "data": {"temperature": 24, "hvac_mode": "cool"}},
        ],
    },
    "query": {
        "handoff": "none", "intent": "query",
        "queries": [{"entity_id": "light.bedroom_main"}],
    },
    "clarify": {
        "handoff": "none", "intent": "clarify",
        "actions": [{"service": "climate.set_hvac_mode", "entity_id": "climate.living_room",
                     "data": {"hvac_mode": "heat"}}],
        "speech": "현재 거실은 22도이고 히터는 꺼져 있어요. 켤까요?",
    },
    "answer": {
        "handoff": "none", "intent": "answer", "speech": "오늘 삼성전자는 1.2% 올랐어요.",
    },
    "handoff_vision": {"handoff": "vision", "intent": "query"},
    "generic_domain": {
        "handoff": "none", "intent": "control",
        "actions": [{"service": "homeassistant.turn_off", "entity_id": "switch.desk_plug"}],
    },
}


@pytest.mark.parametrize("name", VALID)
def test_valid(name):
    out = parse(VALID[name])
    assert out.handoff == VALID[name]["handoff"]


def test_service_data_to_ha_drops_none():
    out = parse(VALID["control_multi"])
    assert out.actions[0].data.to_ha() == {}
    assert out.actions[1].data.to_ha() == {"temperature": 24, "hvac_mode": "cool"}


INVALID = {
    "unknown_top_key": {"handoff": "none", "intent": "answer", "speech": "x", "confidence": 0.9},
    "unknown_data_key": {"handoff": "none", "intent": "control",
                         "actions": [{"service": "light.turn_on", "entity_id": "light.a",
                                      "data": {"rgb": [1, 2, 3]}}]},
    "bad_entity_format": {"handoff": "none", "intent": "control",
                          "actions": [{"service": "light.turn_on", "entity_id": "거실 불"}]},
    "domain_mismatch": {"handoff": "none", "intent": "control",
                        "actions": [{"service": "light.turn_on", "entity_id": "climate.living_room"}]},
    "brightness_range": {"handoff": "none", "intent": "control",
                         "actions": [{"service": "light.turn_on", "entity_id": "light.a",
                                      "data": {"brightness_pct": 150}}]},
    "bad_hvac_mode": {"handoff": "none", "intent": "control",
                      "actions": [{"service": "climate.set_hvac_mode", "entity_id": "climate.a",
                                   "data": {"hvac_mode": "warm"}}]},
    "control_without_actions": {"handoff": "none", "intent": "control"},
    "query_with_actions": {"handoff": "none", "intent": "query",
                           "queries": [{"entity_id": "light.a"}],
                           "actions": [{"service": "light.turn_on", "entity_id": "light.a"}]},
    "clarify_without_speech": {"handoff": "none", "intent": "clarify",
                               "actions": [{"service": "light.turn_on", "entity_id": "light.a"}]},
    "answer_empty_speech": {"handoff": "none", "intent": "answer", "speech": "  "},
    "handoff_with_actions": {"handoff": "external", "intent": "control",
                             "actions": [{"service": "light.turn_on", "entity_id": "light.a"}]},
    "bad_handoff": {"handoff": "cloud", "intent": "answer", "speech": "x"},
}


@pytest.mark.parametrize("name", INVALID)
def test_invalid(name):
    with pytest.raises(ValidationError):
        parse(INVALID[name])


def test_json_schema_is_closed():
    s = json_schema()
    assert s["additionalProperties"] is False
    assert set(s["required"]) == {"handoff", "intent"}

