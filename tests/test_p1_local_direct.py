"""P1 LOCAL_DIRECT — eval/scenarios.yaml 의 P1 시나리오 end-to-end(가짜 HA) + P1 이 거절해야 하는 발화.

상태: 검증됨 (전부 통과)
시나리오를 추가하면 테스트가 자동으로 늘어난다. 거절 케이스는 캐스케이드에서 P2 이후로 넘어갈 발화다.
"""
import pytest
import yaml

from router.config import EVAL_DIR
from router.core.errors import PathRejected
from router.core.trace import Trace
from router.core.types import PathId, Request, Utterance
from router.nlu.normalize import normalize
from router.nlu.slot_parser import parse_slots
from router.paths.p1_local_direct.path import LocalDirectPath


def _p1_cases():
    raw = yaml.safe_load((EVAL_DIR / "scenarios.yaml").read_text(encoding="utf-8"))
    for s in raw["scenarios"]:
        if s["path"] != "P1":
            continue
        yield pytest.param(s["text"], s["expect"], id=s["text"])
        for v in s.get("variants") or []:
            expect = {"intent": s["expect"]["intent"], "actions": v.get("actions", []), "queries": v.get("queries", [])}
            yield pytest.param(v["text"], expect, id=v["text"])


@pytest.mark.parametrize("text, expect", list(_p1_cases()))
def test_p1_scenarios_end_to_end(assistant, text, expect):
    res = assistant.handle(Request(text))
    assert res.ok, res.error
    assert res.path == PathId.P1
    got = res.output.model_dump(exclude_defaults=True)
    assert got["intent"] == expect["intent"]
    assert got.get("actions", []) == expect.get("actions", [])
    assert got.get("queries", []) == expect.get("queries", [])
    names = res.trace.names()
    for stage in ["normalize", "route", "p1.split", "p1.parse", "p1.plan", "P1.run", "validate", "execute", "respond"]:
        assert stage in names


def test_p1_main_scenario_moves_device_and_speaks(assistant, ha):
    res = assistant.handle(Request("침실 불 꺼줘"))
    assert ha.states["light.bedroom_bulb"] == "off"
    assert res.speech == "침실 불을 껐어요."


def test_p1_virtual_living_light_turns_off_real_bulb(assistant, ha):
    assistant.handle(Request("거실 불 꺼줘"))
    assert ha.calls == [("light", "turn_off", {"entity_id": "light.living_test_light"})]
    assert ha.states["light.bedroom_bulb"] == "off"


def test_p1_query_speech(assistant, ha):
    ha.states["light.bedroom_bulb"] = "off"
    assert assistant.handle(Request("침실 불 꺼졌어?")).speech == "침실 불은 꺼져 있어요."


@pytest.mark.parametrize("text, reason_part", [
    ("불 꺼줘", "후보 여러 개"),
    ("주방 불 꺼줘", "해당 장치 없음"),
    ("창문 닫아줘", "허용되지 않은 동작"),
    ("아침 일곱 시에 안방 커튼 열어줘", "지원하지 않는 값·예약"),
    ("공기청정기 강풍으로 틀어줘", "지원하지 않는 값·예약"),
    ("에어컨 이십사 도로 맞춰줘", "지원하지 않는 값·예약"),
    ("삼십 분 뒤에 에어컨 꺼줘", "지원하지 않는 값·예약"),
    ("침실 불 끄고 창문 열려 있어?", "섞인"),
    ("침실 불 끄고 켜져 있는 거 꺼줘", "장치 종류 없음"),
    ("블라인드 반만 내려줘", "지원하지 않는 값·예약"),  # 2026-11-30 코너케이스: 끝까지 닫았음
    ("적정 실내 습도가 몇 퍼센트야?", ""),               # 2026-11-30: 지금 측정값으로 답했음 → 클라우드가 답함
    ("아기 방 온도는 몇 도가 좋아?", ""),
])
def test_p1_rejects(lex, catalog, policy, text, reason_part):
    path = LocalDirectPath(lex, catalog, policy)
    with pytest.raises(PathRejected) as e:
        path.run(Utterance(Request(text), normalize(text)), Trace())
    assert reason_part in e.value.reason


def test_unhandled_falls_through_and_reports_each_rejection(assistant):
    res = assistant.handle(Request("아무 말"))
    assert not res.ok and res.error.startswith("P1: ") and "P5: 클라우드 LLM 실패" in res.error


@pytest.mark.parametrize("text", ["거실 불 꺼도 돼?", "에어컨 켜는 게 좋을까?", "침실 불 켜야 할까?", "오늘 미세먼지 어때? 창문 열어놔도 돼?",
                                  "삼십 분 뒤에 에어컨 꺼줘", "공기청정기 강풍으로 틀어줘", "오늘 낮 최고 기온 몇 도까지 올라가?",
                                  "환풍기 켜진 지 얼마나 됐어?"])
def test_local_paths_do_not_take_advice_partial_or_unsupported(assistant, ha, text):
    res = assistant.handle(Request(text))
    assert res.path not in (PathId.P1, PathId.P2) and not ha.calls


@pytest.mark.parametrize("text, service", [
    ("안방 블라인드 올리자", "cover.open_cover"), ("안방 블라인드 올릴래", "cover.open_cover"),
    ("거실 커튼 열자", "cover.open_cover"), ("거실 커튼 닫자", "cover.close_cover"),
    ("거실 커튼 닫을래", "cover.close_cover"), ("안방 블라인드 내리자", "cover.close_cover"),
])
def test_cover_verb_stems(assistant, ha, text, service):
    res = assistant.handle(Request(text))
    assert res.ok and res.path == PathId.P1 and ".".join(ha.calls[-1][:2]) == service


def test_cover_question_form_is_still_advice(lex):
    assert parse_slots(normalize("안방 블라인드 올릴까?"), lex).reason == "조언·허락 질문"


def test_heating_word_means_heater(assistant, ha):
    """2026-11-30 코너케이스: '난방'이 '안방'으로 보정돼 '침실 불을 켤까요?' 라고 물었다."""
    ha.states["climate.virtual_heater"] = "off"
    assert assistant.handle(Request("난방 좀 틀어줘")).speech == "히터를 켰어요."
