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
    ("꺼줘", ContextRequest("turn_off", bare=True)),
    ("다 꺼줘", ContextRequest("turn_off", all_=True, bare=True)),
    ("거실 꺼줘", ContextRequest("turn_off", area="거실", bare=True)),
    ("그거 좀 꺼줄래?", ContextRequest("turn_off", bare=True)),
])
def test_parse_context(lex, text, expected):
    assert parse_context(text, lex) == expected


@pytest.mark.parametrize("text, reason_part", [
    ("켜져 있는 거 끄지 마", "부정"),
    ("켜져 있는 거 있어?", "동작 없음"),
    ("침실 부커습기 켜줘", "단서 없음"),  # 사전에 없는 단어가 남음 → 엉뚱한 장치를 묻지 않는다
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


@pytest.mark.parametrize("given, speech", [
    ({"light.bedroom_bulb": "on", "light.living_test_light": "on"}, "침실 불, 거실 불이 켜져 있어요. 모두 끌까요?"),
    ({"switch.bath_fan": "on"}, "환풍기가 켜져 있어요. 끌까요?"),
])
def test_bare_command_asks_instead_of_executing(catalog, given, speech):
    """'꺼줘' 처럼 대상이 없으면 후보가 하나여도 실행하지 않고 되묻는다 (2026-11-10 실제 음성 테스트에서 클라우드로 새던 발화)."""
    ha = _house(catalog, given)
    res = build_assistant(ha=ha).handle(Request("꺼줘"))
    assert res.path == PathId.P2 and res.output.intent == "clarify" and res.speech == speech
    assert ha.calls == []


def test_bare_command_with_nothing_on_answers(catalog):
    res = build_assistant(ha=_house(catalog, {})).handle(Request("꺼줘"))
    assert res.path == PathId.P2 and res.speech == "켜져 있는 장치가 없어요."


def test_area_only_command_with_no_matching_device_goes_to_cloud(lex, catalog, policy):
    """2026-12-01 현장 시험: '난방 좀 틀어줘'가 '안방 좀 틀어줘'로 받아써져 "꺼져 있는 장치가 없어요" 라고 단정했다."""
    import pytest
    from router.core.errors import PathRejected
    from router.core.trace import Trace
    from router.core.types import Request, Utterance
    from router.context.store import ContextStore
    from router.ha.memory import InMemoryHAClient
    from router.paths.p2_local_context.path import LocalContextPath
    ha = InMemoryHAClient({"light.bedroom_bulb": "on", "cover.virtual_bedroom_blind": "open"})
    path = LocalContextPath(lex, catalog, policy, ContextStore(ha))
    with pytest.raises(PathRejected):
        path.run(Utterance(Request("안방 좀 틀어줘"), "안방 좀 틀어줘"), Trace())


def test_context_store_reads_states_in_one_call_and_falls_back():
    """HTTP 클라이언트처럼 get_states 가 있으면 한 번에 읽고(2026-12-01), 실패하면 하나씩 다시 읽는다. unavailable 은 None."""
    from router.context.store import ContextStore
    from router.core.catalog import Device
    from router.core.errors import HAError
    from router.ha.memory import InMemoryHAClient

    devs = [Device("light.a", "a", "light", "거실"), Device("light.b", "b", "light", "침실"), Device("light.c", "c", "light", "침실")]

    class Bulk(InMemoryHAClient):
        bulk_calls = 0
        fail = False

        def get_states(self, ids):
            Bulk.bulk_calls += 1
            if self.fail:
                raise HAError("x")
            return {i: {"state": self.states[i]} for i in ids if i in self.states}

        def get_state(self, entity_id):
            if not self.fail:
                raise AssertionError("하나씩 읽으면 안 됨")
            return super().get_state(entity_id)

    ha = Bulk({"light.a": "on", "light.b": "unavailable"})
    assert ContextStore(ha).current_states(devs) == {"light.a": "on", "light.b": None, "light.c": None}
    assert Bulk.bulk_calls == 1
    ha.fail = True
    assert ContextStore(ha).current_states(devs) == {"light.a": "on", "light.b": None, "light.c": None}
