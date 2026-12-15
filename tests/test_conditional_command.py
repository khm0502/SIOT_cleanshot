"""조건 명령 '…(꺼져|켜져) 있으면 …해줘' (2026-12-08 현장: '환풍기 꺼져 있으면 켜줘' 를 P1 이 상태 조회로만 답하고 켜지 않았다).
조건은 P2 의 상태 조건과 같다: 조건에 맞는 장치만 동작하고, 없으면 그 사실을 답한다."""
from router.bootstrap import build_assistant
from router.core.types import PathId, Request


def _calls(ha):
    return [(c[0], c[1]) if isinstance(c, tuple) else c for c in ha.calls]


def test_off_then_turn_on_runs_when_condition_holds(ha):
    ha.states["switch.bath_fan"] = "off"
    res = build_assistant(ha=ha).handle(Request("환풍기 꺼져 있으면 켜줘"))
    assert res.ok and res.path == PathId.P2, (res.path, res.speech)
    assert "switch.bath_fan" in str(ha.calls) and "turn_on" in str(ha.calls), ha.calls


def test_condition_not_met_does_nothing(ha):
    ha.states["switch.bath_fan"] = "on"
    res = build_assistant(ha=ha).handle(Request("환풍기 꺼져 있으면 켜줘"))
    assert res.ok and res.path == PathId.P2, (res.path, res.speech)
    assert ha.calls == [], ha.calls


def test_on_then_turn_off(ha):
    res = build_assistant(ha=ha).handle(Request("환풍기 켜져있으면 꺼줘"))
    assert res.ok and res.path == PathId.P2, (res.path, res.speech)
    assert "turn_off" in str(ha.calls), ha.calls


def test_plain_state_question_is_still_a_query(ha):
    res = build_assistant(ha=ha).handle(Request("환풍기 꺼져 있어?"))
    assert res.path == PathId.P1 and ha.calls == []
