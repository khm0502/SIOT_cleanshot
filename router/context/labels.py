"""HA 상태값 → 사람이 읽는 한국어 라벨 (LLM 컨텍스트용).

상태: 검증됨 — tests/test_p3_local_llm.py
on/off 의 뜻이 장치 종류마다 다르다 (창문 on=열림, 재실 on=감지됨). 숫자 센서는 단위를 붙인다.
power: 냉난방기 상태(heat/cool/auto…)를 'on' 으로 바꾼다 → '켜져 있는 거' 같은 상태 조건에서 조명·스위치와 같게 다룬다.
"""
from __future__ import annotations

_ON_OFF = {"on": "켜짐", "off": "꺼짐"}
_TEXT = {
    "light": _ON_OFF,
    "fan": _ON_OFF,
    "window": {"on": "열림", "off": "닫힘"},
    "presence": {"on": "사람 감지됨", "off": "사람 없음"},
    "heater": {"heat": "켜짐(난방)", "off": "꺼짐"},
    "aircon": {"cool": "켜짐(냉방)", "off": "꺼짐"},
    "curtain": {"open": "열림", "closed": "닫힘"},
    "blind": {"open": "열림", "closed": "닫힘"},
    "air_purifier": _ON_OFF,
    "dehumidifier": _ON_OFF,
    "humidifier": _ON_OFF,
}
_CLIMATE_ON = {"heat", "cool", "heat_cool", "auto", "dry", "fan_only"}
_UNIT = {"temperature": "°C", "humidity": "%"}


def state_label(kind: str, state: str | None) -> str:
    if state is None:
        return "알 수 없음"
    if kind in _UNIT:
        return f"{state}{_UNIT[kind]}"
    return _TEXT.get(kind, {}).get(state, state)


def power(state: str | None) -> str | None:
    if state in _CLIMATE_ON:
        return "on"
    return state
