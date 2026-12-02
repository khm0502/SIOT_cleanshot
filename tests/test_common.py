"""공통 꼬리 — 정책, 검증기, 실행기, 응답 생성기.

상태: 검증됨 (전부 통과)
"""
from router.common.executor import Executor
from router.common.responder import Responder
from router.common.validator import Validator
from router.schemas import RouteOutput


def out(**kw) -> RouteOutput:
    return RouteOutput.model_validate({"handoff": "none", **kw})


def test_policy_service_for(catalog, policy):
    assert policy.service_for(catalog.get("light.bedroom_bulb"), "turn_off") == "light.turn_off"
    assert policy.service_for(catalog.get("switch.bath_fan"), "turn_on") == "switch.turn_on"
    assert policy.service_for(catalog.get("binary_sensor.living_window"), "turn_off") is None


def test_validator_accepts_known_device(catalog, policy):
    r = Validator(catalog, policy).validate(
        out(intent="control", actions=[{"service": "light.turn_off", "entity_id": "light.bedroom_bulb"}]))
    assert r.ok and not r.needs_confirm


def test_validator_rejects_unknown_entity(catalog, policy):
    r = Validator(catalog, policy).validate(
        out(intent="control", actions=[{"service": "light.turn_off", "entity_id": "light.kitchen"}]))
    assert not r.ok and "등록되지 않은" in r.errors[0]


def test_validator_rejects_disallowed_action(catalog, policy):
    r = Validator(catalog, policy).validate(
        out(intent="control", actions=[{"service": "light.toggle", "entity_id": "light.bedroom_bulb"}]))
    assert not r.ok and "허용되지 않은" in r.errors[0]


def test_validator_rejects_handoff(catalog, policy):
    r = Validator(catalog, policy).validate(RouteOutput(handoff="external", intent="answer"))
    assert not r.ok


def test_executor_calls_service_and_reads_state(ha):
    rep = Executor(ha).execute(out(
        intent="control", actions=[{"service": "light.turn_off", "entity_id": "light.bedroom_bulb"}]))
    assert rep.ok
    assert ha.calls == [("light", "turn_off", {"entity_id": "light.bedroom_bulb"})]
    assert ha.states["light.bedroom_bulb"] == "off"


def test_light_turn_on_defaults_to_full_brightness(ha):
    Executor(ha).execute(out(intent="control", actions=[
        {"service": "light.turn_on", "entity_id": "light.bedroom_bulb"},
        {"service": "light.turn_on", "entity_id": "light.living_test_light", "data": {"brightness_pct": 30}}]))
    assert ("light", "turn_on", {"entity_id": "light.bedroom_bulb", "brightness_pct": 100}) in ha.calls
    assert ("light", "turn_on", {"entity_id": "light.living_test_light", "brightness_pct": 30}) in ha.calls


def test_executor_reports_ha_error(ha):
    rep = Executor(ha).execute(out(
        intent="control", actions=[{"service": "light.turn_off", "entity_id": "light.ghost"}]))
    assert not rep.ok and rep.actions[0].error


def test_responder_control_and_query(catalog, ha):
    o = out(intent="control", actions=[
        {"service": "light.turn_off", "entity_id": "light.bedroom_bulb"},
        {"service": "switch.turn_on", "entity_id": "switch.bath_fan"}])
    # 픽스처에서 환풍기는 이미 켜져 있다 → '이미' 문장 (2026-12-02)
    assert Responder(catalog).render(o, Executor(ha).execute(o)) == "침실 불을 껐어요. 환풍기는 이미 켜져 있어요."

    q = out(intent="query", queries=[{"entity_id": "binary_sensor.living_window"},
                                     {"entity_id": "sensor.temp_sensor_1_temperature"}])
    assert Responder(catalog).render(q, Executor(ha).execute(q)) == "창문은 열려 있어요. 실내 온도는 23.5도예요."


def test_responder_prefers_model_speech(catalog, ha):
    o = out(intent="answer", speech="미세먼지는 보통이에요.")
    assert Responder(catalog).render(o, Executor(ha).execute(o)) == "미세먼지는 보통이에요."


def test_whole_home_device_matches_any_area(catalog):
    temp = "sensor.temp_sensor_1_temperature"
    assert [d.entity_id for d in catalog.find("temperature")] == [temp]
    assert [d.entity_id for d in catalog.find("temperature", "침실")] == [temp]
    assert catalog.find("light", "주방") == []


def test_unavailable_device_is_not_called_and_says_so(ha):
    """HA 는 연결 안 된 장치에도 호출을 받아 준다 → 실행 전에 상태를 보고 '연결되어 있지 않아요' 라고 답한다 (11/11 시험 1-3)."""
    from router.bootstrap import build_assistant
    from router.core.types import Request
    ha.states["switch.bath_fan"] = "unavailable"
    res = build_assistant(ha=ha).handle(Request("환풍기 켜줘"))
    assert not res.ok and res.speech == "환풍기가 지금 연결되어 있지 않아요." and ha.calls == []


def test_executor_calls_devices_concurrently_and_keeps_order():
    """2026-11-23: 장치가 다르면 동시에 부른다. 같은 장치 안의 순서와 결과 순서는 그대로."""
    import threading
    import time as _t
    from router.common.executor import Executor
    from router.ha.memory import InMemoryHAClient
    from router.schemas import Action, RouteOutput

    class SlowHA(InMemoryHAClient):
        def __init__(self, states):
            super().__init__(states)
            self.lock = threading.Lock()

        def get_state(self, entity_id):
            _t.sleep(0.05)
            return super().get_state(entity_id)

        def call_service(self, domain, service, data):
            _t.sleep(0.05)
            with self.lock:
                super().call_service(domain, service, data)

    ents = ["light.a", "light.b", "light.c"]
    ha = SlowHA({e: "on" for e in ents})
    acts = [Action(service="light.turn_off", entity_id=e) for e in ents] + [Action(service="light.turn_on", entity_id="light.a")]
    t = _t.perf_counter()
    rep = Executor(ha).execute(RouteOutput(handoff="none", intent="control", actions=acts))
    took = _t.perf_counter() - t
    assert [r.action.entity_id for r in rep.actions] == ["light.a", "light.b", "light.c", "light.a"]
    assert all(r.ok for r in rep.actions)
    assert took < 0.35  # 차례로 부르면 8 × 0.05 = 0.4초, 동시에 부르면 light.a 두 번 = 0.2초
    a_calls = [c[1] for c in ha.calls if c[2]["entity_id"] == "light.a"]
    assert a_calls == ["turn_off", "turn_on"] and ha.states["light.a"] == "on"


def test_ko_datetime_has_year_and_weekday():
    from datetime import datetime
    from router.core.clock import ko_datetime
    assert ko_datetime(datetime(2026, 11, 30, 19, 5)) == "2026년 11월 30일 월요일 오후 7시 5분"
