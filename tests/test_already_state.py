"""이미 그 상태인 장치 (2026-12-02) — 호출은 그대로 하고 응답만 '이미 켜져 있어요'로 바꾼다. 메모리 HA 만 쓴다."""
from router.common.executor import Executor, already_in_target
from router.common.responder import Responder
from router.schemas import RouteOutput
from router.schemas.action import Action


def out(**kw):
    return RouteOutput(handoff="none", **kw)


def test_target_state_rules():
    on = Action(service="switch.turn_on", entity_id="switch.bath_fan")
    assert already_in_target(on, {"state": "on"}) and not already_in_target(on, {"state": "off"})
    heat = Action(service="climate.turn_on", entity_id="climate.virtual_heater")
    assert already_in_target(heat, {"state": "heat"}) and not already_in_target(heat, {"state": "off"})
    close = Action(service="cover.close_cover", entity_id="cover.virtual_bedroom_blind")
    assert already_in_target(close, {"state": "closed"}) and not already_in_target(close, {"state": "open"})
    assert not already_in_target(on, {"state": "unknown"}) and not already_in_target(on, {})


def test_dim_light_turned_on_is_not_already():
    """어둡게 켜진 불은 100% 로 올리므로 '켰어요' — 이미 100% 면 '이미'."""
    a = Action(service="light.turn_on", entity_id="light.bedroom_bulb")
    assert not already_in_target(a, {"state": "on", "attributes": {"brightness": 77}})
    assert already_in_target(a, {"state": "on", "attributes": {"brightness": 255}})
    assert already_in_target(a, {"state": "on", "attributes": {}})


def test_call_is_still_sent_and_reply_says_already(catalog, ha):
    o = out(intent="control", actions=[{"service": "switch.turn_on", "entity_id": "switch.bath_fan"}])
    calls = len(ha.calls)
    rep = Executor(ha).execute(o)
    assert len(ha.calls) == calls + 1 and rep.actions[0].already  # 호출은 보냄
    assert Responder(catalog).render(o, rep) == "환풍기는 이미 켜져 있어요."


def test_model_speech_replaced_when_already(catalog, ha):
    o = out(intent="control", speech="환풍기를 켰어요.", actions=[{"service": "switch.turn_on", "entity_id": "switch.bath_fan"}])
    assert Responder(catalog).render(o, Executor(ha).execute(o)) == "환풍기는 이미 켜져 있어요."
