"""NLU 모듈 — 정규화, 조사, 어휘 탐색(긴 표현 우선), 복합 명령 분리, 슬롯 파싱 성공·거절.

상태: 검증됨 (전부 통과)
거절 케이스의 '켜져 있는 거 다 꺼줘' 는 P2 시나리오 — P1 파서가 잡으면 안 된다.
"""
import pytest

from router.nlu.compound import split_compound
from router.nlu.korean import josa
from router.nlu.lexicon import find_keys
from router.nlu.normalize import compact, normalize
from router.nlu.slot_parser import Mode, parse_slots


@pytest.mark.parametrize("raw, expected", [
    ("안방 불, 좀 꺼 줄래?!", "안방 불 좀 꺼 줄래?"),
    ("  침실   불  꺼줘. ", "침실 불 꺼줘"),
    ("TV 켜줘??", "tv 켜줘?"),
])
def test_normalize(raw, expected):
    assert normalize(raw) == expected


def test_compact():
    assert compact("침실 불 꺼 줘") == "침실불꺼줘"


@pytest.mark.parametrize("word, expected", [("침실 불", "침실 불을"), ("환풍기", "환풍기를"), ("TV", "TV를")])
def test_josa(word, expected):
    assert josa(word, "을", "를") == expected


def test_find_keys_prefers_longer_surface(lex):
    assert find_keys("불 꺼졌어", lex.actions) == ["turn_off"]
    assert find_keys("침실 전등 불", lex.kinds) == ["light"]
    assert find_keys("거실 불이랑 안방 불", lex.areas) == ["거실", "침실"]


@pytest.mark.parametrize("text, parts", [
    ("침실 불 꺼줘", ["침실 불 꺼줘"]),
    ("침실 불 끄고 환풍기 켜줘", ["침실 불 끄", "환풍기 켜줘"]),
    ("불 꺼줘 그리고 환풍기 켜줘", ["불 꺼줘", "환풍기 켜줘"]),
])
def test_split_compound(lex, text, parts):
    assert split_compound(text, lex) == parts


@pytest.mark.parametrize("text, mode, kind, area, action", [
    ("침실 불 꺼줘", Mode.CONTROL, "light", "침실", "turn_off"),
    ("안방 불 좀 꺼 줄래?", Mode.CONTROL, "light", "침실", "turn_off"),
    ("환풍기 켜줘", Mode.CONTROL, "fan", None, "turn_on"),
    ("침실 불 꺼졌어?", Mode.QUERY, "light", "침실", None),
    ("창문 열려 있어?", Mode.QUERY, "window", None, None),
    ("지금 몇 도야", Mode.QUERY, "temperature", None, None),
])
def test_parse_slots_ok(lex, text, mode, kind, area, action):
    p = parse_slots(text, lex)
    assert p.ok, p.reason
    assert (p.slots.mode, p.slots.kind, p.slots.area, p.slots.action) == (mode, kind, area, action)


@pytest.mark.parametrize("text, reason_part", [
    ("켜져 있는 거 다 꺼줘", "장치 종류 없음"),
    ("불 끄지 마", "부정"),
    ("침실 불 켜고 꺼줘", "동작 여러 개"),
    ("거실이랑 침실 불 꺼줘", "위치 여러 개"),
    ("불이랑 환풍기 꺼줘", "장치 종류 여러 개"),
    ("침실 불", "동작 없음"),
])
def test_parse_slots_rejects(lex, text, reason_part):
    p = parse_slots(text, lex)
    assert not p.ok
    assert reason_part in p.reason
