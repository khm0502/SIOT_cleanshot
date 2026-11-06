"""RouteOutput — answer·clarify 의 queries(근거 장치) 허용 (P3 기준선 채점 공정성 수정, 2026-11-06).

상태: 검증됨 (전부 통과)
"""
import json

from router.schemas import RouteOutput


def parse(obj: dict) -> RouteOutput:
    return RouteOutput.model_validate_json(json.dumps(obj, ensure_ascii=False))


def test_answer_and_clarify_may_cite_queried_entities():
    parse({"handoff": "none", "intent": "answer", "speech": "열려 있어요.",
           "queries": [{"entity_id": "binary_sensor.living_window"}]})
    parse({"handoff": "none", "intent": "clarify", "speech": "켤까요?",
           "actions": [{"service": "switch.turn_on", "entity_id": "switch.bath_fan"}],
           "queries": [{"entity_id": "sensor.temp_sensor_1_humidity"}]})
