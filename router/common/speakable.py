"""읽어 줄 문장 다듬기 — 음성 합성(piper)이 숫자·단위를 이상하게 읽는 것을 막으려고, 소리로 내보낼 문장의 숫자를 한글로 바꾼다.

상태: 검증됨 — tests/test_speakable.py
배경 (2026-11-28 현장 마이크 시험): "실내 온도는 23.06도예요"를 "이십삼 영 육 도"처럼 읽었고, 날씨의 "9.7°C", "시속 19.7km"는 값이 들리지 않았다.
같은 문장을 HA 음성 합성으로 만들어 STT 로 다시 받아써 보니 소수점과 °C·km·%·㎍/㎥ 를 제대로 읽지 못했다 (단위만 한글로 바꿔도 소수는 깨짐).
바꾸는 것:
- 단위: °C·℃ → 도, km/h → 킬로미터, km → 킬로미터, ㎍/㎥·μg/m³ → 마이크로그램, mm → 밀리미터, % → 퍼센트
- 소수: 한 자리로 반올림해 '이십삼 점 일'처럼 읽는다 (23.06 → 이십삼 점 일). .0 은 버린다.
- 단위가 붙은 정수: 한자어 수로 읽는다 (24°C → 이십사 도, 0% → 영 퍼센트). 단위 없는 정수는 그대로 둔다
  ('3개'·'2시'처럼 고유어로 읽어야 하는 말이 있어서).
- 영하: '-3°C' → '영하 삼 도'. 범위: '3~10°C' → '삼 도에서 십 도'
요청 로그·화면에는 원래 문장을 남기고, Router 가 HA 에 돌려주는 말(읽어 줄 문장)에만 적용한다 (router/server/app.py).
"""
from __future__ import annotations

import re

_DIGIT = "영일이삼사오육칠팔구"
_UNITS = [  # (정규식, 읽는 말) — 긴 것부터
    (r"(?:°C|℃|도씨|도(?![착시중움와]))", "도"),  # '23.1도' 의 도 — '도착·도시' 같은 낱말은 빼고
    (r"(?:km/h|㎞/h|킬로미터/시)", "킬로미터"),
    (r"(?:km|㎞)", "킬로미터"),
    (r"(?:㎍/㎥|μg/m³|ug/m3|㎍)", "마이크로그램"),
    (r"mm", "밀리미터"),
    (r"%", "퍼센트"),
]
_UNIT_RE = "|".join(f"(?P<u{i}>{p})" for i, (p, _) in enumerate(_UNITS))
_NUM = re.compile(r"(?P<neg>(?<![\d.])-)?(?P<int>\d+)(?:\.(?P<frac>\d+))?\s*(?:" + _UNIT_RE + r")?")


def sino(n: int) -> str:
    """정수를 한자어 수로 (0 ~ 99,999,999)."""
    if n == 0:
        return "영"
    out = []
    for big, word in ((10 ** 4, "만"), (1, "")):
        part, n = divmod(n, big) if big > 1 else (n, 0)
        if not part:
            continue
        s = ""
        for unit, name in ((1000, "천"), (100, "백"), (10, "십"), (1, "")):
            d, part = divmod(part, unit)
            if d:
                s += ("" if d == 1 and name else _DIGIT[d]) + name
        out.append(('' if s == '일' and word else s) + word)  # 10000 → 만 (일만 아님)
    return "".join(out)


def _read(m: re.Match) -> str:
    unit = next((_UNITS[i][1] for i in range(len(_UNITS)) if m.group(f"u{i}")), None)
    whole, frac = m.group("int"), m.group("frac")
    if frac is None and unit is None:
        return m.group(0)  # 단위 없는 정수는 그대로
    if frac is not None:
        v = round(float(f"{whole}.{frac}"), 1)
        i, f = int(v), round((v - int(v)) * 10)
        text = sino(i) + (f" 점 {_DIGIT[f]}" if f else "")
    else:
        text = sino(int(whole))
    if m.group("neg"):
        text = ("영하 " if unit == "도" else "마이너스 ") + text
    tail = m.group(0)[len(m.group(0).rstrip()):]  # 뒤 공백 유지
    return text + (f" {unit}" if unit else "") + tail


_RANGE = re.compile(r"(-?\d+(?:\.\d+)?)\s*~\s*(-?\d+(?:\.\d+)?)\s*(" + "|".join(p for p, _ in _UNITS) + ")")


def speakable(text: str) -> str:
    text = _RANGE.sub(r"\1\3에서 \2\3", text)  # '3~10°C' → '3°C에서 10°C'
    return _NUM.sub(_read, text)
