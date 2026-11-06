"""실제 HA 로 P1·P2 검증 — 실제 전구가 켜졌다 꺼진다. 거실 테스트 조명은 같은 전구의 HA 그룹.

상태: 검증됨 (2026-11-05 실제 HA P1 3건 + P2 2건 통과)
P2 는 켜져 있는 장치를 모두 끈다. 다른 장치가 켜져 있으면 그것도 꺼진다 (환풍기 플러그는 측정 당시 unavailable).
실행: .venv/bin/python -m pytest -m live   (기본 pytest 에서는 제외)
"""
import time

import pytest

from router.bootstrap import build_assistant
from router.config import Settings
from router.core.types import PathId, Request
from router.ha.client import HttpHAClient

pytestmark = pytest.mark.live

BULB = "light.bedroom_bulb"
GROUP = "light.living_test_light"


@pytest.fixture(scope="module")
def ha():
    s = Settings.load()
    if not s.ha_token:
        pytest.skip("HA_TOKEN 없음")
    return HttpHAClient(s.ha_url, s.ha_token)


def _wait_state(ha, entity_id, expected, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if ha.get_state(entity_id)["state"] == expected:
            return True
        time.sleep(0.3)
    return False


@pytest.mark.parametrize("text, target", [
    ("침실 불 꺼줘", BULB),
    ("거실 불 꺼줘", "light.living_test_light"),
])
def test_p1_live_turn_off(ha, text, target):
    ha.call_service("light", "turn_on", {"entity_id": BULB})
    assert _wait_state(ha, BULB, "on")

    res = build_assistant(ha=ha).handle(Request(text))

    assert res.ok, res.error
    assert res.path == PathId.P1
    assert res.output.actions[0].entity_id == target
    assert _wait_state(ha, BULB, "off"), "실제 전구가 꺼지지 않음"


def test_p1_live_query(ha):
    ha.call_service("light", "turn_off", {"entity_id": BULB})
    assert _wait_state(ha, BULB, "off")
    res = build_assistant(ha=ha).handle(Request("침실 불 꺼졌어?"))
    assert res.ok and res.speech == "침실 불은 꺼져 있어요."


def test_p2_live_turn_off_whatever_is_on(ha):
    ha.call_service("light", "turn_on", {"entity_id": BULB})
    assert _wait_state(ha, BULB, "on") and _wait_state(ha, GROUP, "on")

    res = build_assistant(ha=ha).handle(Request("켜져 있는 거 다 꺼줘"))

    assert res.ok, res.error
    assert res.path == PathId.P2
    assert {a.entity_id for a in res.output.actions} >= {BULB, GROUP}
    assert _wait_state(ha, BULB, "off"), "실제 전구가 꺼지지 않음"


def test_p2_live_nothing_on(ha):
    assert _wait_state(ha, BULB, "off") and _wait_state(ha, GROUP, "off")
    res = build_assistant(ha=ha).handle(Request("켜져 있는 거 다 꺼줘"))
    assert res.ok and res.output.intent == "answer" and not res.output.actions
