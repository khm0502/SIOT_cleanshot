"""P2 LOCAL_CONTEXT — eval/scenarios.yaml 의 P2 시나리오 end-to-end(가짜 HA, given 상태) + 모듈 단위 테스트.

상태: 검증됨 (전부 통과)
P2 결과는 현재 상태에 따라 달라지므로 시나리오마다 given 으로 장치 상태를 고정한다.
"""
import pytest
import yaml

from router.bootstrap import build_assistant
from router.config import EVAL_DIR
from router.context.store import ContextStore
from router.core.errors import PathRejected
from router.core.types import PathId, Request
from router.ha.memory import InMemoryHAClient
from router.paths.p2_local_context.parser import ContextRequest, parse_context
from router.paths.p2_local_context.resolver import ambiguous, candidates, select

GROUPS = {"light.living_test_light": ["light.bedroom_bulb"]}


def _p2_cases():
    raw = yaml.safe_load((EVAL_DIR / "scenarios.yaml").read_text(encoding="utf-8"))
    s = next(s for s in raw["scenarios"] if s["id"] == "P2")
    yield pytest.param(s["text"], s["given"], s["expect"], id=s["text"])
    for v in s["variants"]:
        expect = {"intent": v.get("intent", "control"), "actions": v.get("actions", []), "speech": v.get("speech")}
        yield pytest.param(v["text"], v["given"], expect, id=v.get("id", v["text"]))


def _house(catalog, given: dict) -> InMemoryHAClient:
    states = {d.entity_id: "off" for d in catalog} | given
    return InMemoryHAClient(states, groups=GROUPS)


@pytest.mark.parametrize("text, given, expect", list(_p2_cases()))
def test_p2_scenarios_end_to_end(catalog, text, given, expect):
    res = build_assistant(ha=_house(catalog, given)).handle(Request(text))
    assert res.ok, res.error
    assert res.path == PathId.P2
    got = res.output.model_dump(exclude_defaults=True)
    assert got["intent"] == expect["intent"]
    assert got.get("actions", []) == expect.get("actions", [])
    if expect.get("speech"):
        assert res.speech == expect["speech"]
    for stage in ["p2.parse", "p2.candidates", "p2.context", "p2.resolve", "p2.plan", "P2.run", "execute"]:
        assert stage in res.trace.names()


def test_p2_main_scenario_turns_off_and_speaks(catalog):
    ha = _house(catalog, {"light.bedroom_bulb": "on", "light.living_test_light": "on"})
    res = build_assistant(ha=ha).handle(Request("켜져 있는 거 다 꺼줘"))
    assert ha.states["light.bedroom_bulb"] == "off"
    assert res.speech == "침실 불을 껐어요. 거실 불을 껐어요."


@pytest.mark.parametrize("text, expected", [
    ("켜져 있는 거 다 꺼줘", ContextRequest("turn_off", None, None, "on", True)),
    ("켜진 거 꺼줘", ContextRequest("turn_off", None, None, "on", False)),
    ("꺼져 있는 불 다 켜줘", ContextRequest("turn_on", "light", None, "off", True)),
    ("불 꺼줘", ContextRequest("turn_off", "light", None, None, False)),
    ("바다 보이는 켜진 거 꺼줘", ContextRequest("turn_off", None, None, "on", False)),
])
def test_parse_context(lex, text, expected):
    assert parse_context(text, lex) == expected


@pytest.mark.parametrize("text, reason_part", [
    ("켜져 있는 거 끄지 마", "부정"),
    ("켜져 있는 거 있어?", "동작 없음"),
    ("다 꺼줘", "단서 없음"),
    ("켜진 거 꺼진 거", "상태 조건 여러 개"),
])
def test_parse_context_rejects(lex, text, reason_part):
    with pytest.raises(PathRejected) as e:
        parse_context(text, lex)
    assert reason_part in e.value.reason


def test_candidates_only_controllable_devices(catalog, policy):
    ids = {d.entity_id for d in candidates(ContextRequest("turn_off", state="on"), catalog, policy)}
    assert ids == {"light.bedroom_bulb", "light.living_test_light", "switch.bath_fan",
                   "climate.virtual_heater", "climate.virtual_aircon", "fan.virtual_air_purifier",
                   "switch.virtual_dehumidifier", "switch.virtual_humidifier"}


def test_select_needs_confirmation_when_ambiguous(catalog, policy):
    req = ContextRequest("turn_off", kind="light")
    devices = candidates(req, catalog, policy)
    both = select(req, devices, {"light.bedroom_bulb": "on", "light.living_test_light": "on"})
    assert ambiguous(req, both)
    one = select(req, devices, {"light.bedroom_bulb": "on"})
    assert [d.entity_id for d in one] == ["light.bedroom_bulb"] and not ambiguous(req, one)


def test_context_store_hides_unavailable_and_errors(catalog):
    store = ContextStore(InMemoryHAClient({"light.bedroom_bulb": "on", "switch.bath_fan": "unavailable"}))
    devs = [catalog.get("light.bedroom_bulb"), catalog.get("switch.bath_fan"), catalog.get("light.living_test_light")]
    assert store.current_states(devs) == {"light.bedroom_bulb": "on", "switch.bath_fan": None,
                                          "light.living_test_light": None}


def test_climate_power_state():
    from router.context.labels import power
    assert (power("heat"), power("cool"), power("off"), power("on")) == ("on", "on", "off", "on")
