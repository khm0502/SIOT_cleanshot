"""외부 정보 수치 → 한국어 표현 (날씨 코드, 미세먼지 등급).

상태: 검증됨 — tests/test_p5_external.py
미세먼지 등급은 환경부 기준(㎍/㎥): PM10 좋음 0~30 / 보통 31~80 / 나쁨 81~150 / 매우나쁨 151~,
PM2.5 좋음 0~15 / 보통 16~35 / 나쁨 36~75 / 매우나쁨 76~.
날씨 코드는 WMO 코드 (Open-Meteo weather_code).
"""
from __future__ import annotations

_PM10 = [(30, "좋음"), (80, "보통"), (150, "나쁨")]
_PM25 = [(15, "좋음"), (35, "보통"), (75, "나쁨")]
_WMO = [((0,), "맑음"), ((1,), "대체로 맑음"), ((2,), "구름 조금"), ((3,), "흐림"), ((45, 48), "안개"),
        ((51, 53, 55, 56, 57), "이슬비"), ((61, 63, 65, 66, 67), "비"), ((71, 73, 75, 77), "눈"),
        ((80, 81, 82), "소나기"), ((85, 86), "눈 소나기"), ((95, 96, 99), "뇌우")]


def _grade(v: float | None, table) -> str | None:
    if v is None:
        return None
    return next((g for limit, g in table if v <= limit), "매우나쁨")


def pm10_grade(v: float | None) -> str | None:
    return _grade(v, _PM10)


def pm25_grade(v: float | None) -> str | None:
    return _grade(v, _PM25)


def weather_text(code: int | None) -> str:
    if code is None:
        return "알 수 없음"
    return next((t for codes, t in _WMO if int(code) in codes), f"코드 {code}")
