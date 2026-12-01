"""읽어 줄 문장 다듬기 — 음성 합성(piper)이 숫자·단위를 이상하게 읽는 것을 막으려고, 소리로 내보낼 문장의 숫자를 한글로 바꾼다.

상태: 검증됨 — tests/test_speakable.py
배경 (2026-11-28 현장 마이크 시험): "실내 온도는 23.06도예요"를 "이십삼 영 육 도"처럼 읽었고, 날씨의 "9.7°C", "시속 19.7km"는 값이 들리지 않았다.
같은 문장을 HA 음성 합성으로 만들어 STT 로 다시 받아써 보니 소수점과 °C·km·%·㎍/㎥ 를 제대로 읽지 못했다 (단위만 한글로 바꿔도 소수는 깨짐).
바꾸는 것:
- 단위: °C·℃ → 도, km/h → 킬로미터, km → 킬로미터, ㎍/㎥·μg/m³ → 마이크로그램, mm → 밀리미터, % → 퍼센트
- 소수: 도·퍼센트(측정값)는 한 자리로 반올림해 '이십삼 점 일'처럼 읽는다 (23.06 → 이십삼 점 일). .0 은 버린다.
  그 밖의 소수는 자리를 모두 읽는다 (2026-11-30 생활 질문 점검: '1인치는 2.54센티미터'를 '이 점 오'로 읽어 값이 바뀜).
- 단위가 붙은 정수: 한자어 수로 읽는다 (24°C → 이십사 도, 0% → 영 퍼센트). 단위 없는 정수는 그대로 둔다
  ('3개'·'2시'처럼 고유어로 읽어야 하는 말이 있어서).
- 영하: '-3°C' → '영하 삼 도'. 범위: '3~10°C' → '삼 도에서 십 도'
2026-11-30 확장 (생활 질문 답변을 음성 합성 → STT 로 다시 받아써 확인: '300kcal'→'300개 끌려', '4,000mg'→'사천 mg', '6~7분'→'육 틀에 7분'):
- 단위 추가: kcal·mg·kg·mL·cm·m·㎡·g·L (영문 단위는 뒤에 다른 영문자가 없을 때만). 한글로 쓴 단위(킬로미터·퍼센트 등)도 단위로 본다
- 천 단위 쉼표를 뗀다 (4,000 → 4000). 단위 없는 범위도 물결표를 '에서'로 ('6~7분' → '6에서 7분')
- 상담·긴급 전화번호(109·112·119·1393·1577-0199)는 한 자리씩 ('109' → '일공구')
- 대문자 영문 약어(2~5자)는 알파벳 이름으로 ('ETF' → '이티에프', 'LG' → '엘지')
클라우드 프롬프트에도 같은 규칙을 둔다 (SPEECH_NOTE) — 모델이 처음부터 한글로 쓰게 하고, 여기서는 빠진 것을 한 번 더 고친다.
요청 로그·화면에는 원래 문장을 남기고, Router 가 HA 에 돌려주는 말(읽어 줄 문장)에만 적용한다 (router/server/app.py).
"""
from __future__ import annotations

import re

_DIGIT = "영일이삼사오육칠팔구"
_UNITS = [  # (정규식, 읽는 말) — 긴 것부터
    (r"(?:°C|℃|도씨|도(?![착시중움와]))", "도"),  # '23.1도' 의 도 — '도착·도시' 같은 낱말은 빼고
    (r"(?:km/h|㎞/h|킬로미터/시)", "킬로미터"),
    (r"(?:km|㎞)(?![A-Za-z])", "킬로미터"),
    (r"(?:㎍/㎥|μg/m³|ug/m3|㎍)", "마이크로그램"),
    (r"(?:kcal|㎉)(?![A-Za-z])", "킬로칼로리"),
    (r"(?:mg|㎎)(?![A-Za-z])", "밀리그램"),
    (r"(?:kg|㎏)(?![A-Za-z])", "킬로그램"),
    (r"(?:mL|ml|㎖)(?![A-Za-z])", "밀리리터"),
    (r"(?:cm|㎝)(?![A-Za-z])", "센티미터"),
    (r"(?:mm|㎜)(?![A-Za-z])", "밀리미터"),
    (r"(?:㎡|m²)", "제곱미터"),
    (r"m(?![A-Za-z²])", "미터"),
    (r"g(?![A-Za-z])", "그램"),
    (r"L(?![A-Za-z])", "리터"),
    (r"%", "퍼센트"),
] + [(w, w) for w in ("킬로칼로리", "킬로미터", "킬로그램", "밀리그램", "밀리리터", "밀리미터", "센티미터", "제곱미터",
                      "미터", "그램", "리터", "퍼센트")]  # 모델이 단위를 한글로 쓴 경우 ('300킬로칼로리' → '삼백 킬로칼로리')
_ROUNDED = ("도", "퍼센트")  # 센서·날씨 측정값 — 소수 한 자리로 반올림해 읽는다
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
    if frac is not None and unit in _ROUNDED:
        v = round(float(f"{whole}.{frac}"), 1)
        i, f = int(v), round((v - int(v)) * 10)
        text = sino(i) + (f" 점 {_DIGIT[f]}" if f else "")
    elif frac is not None:  # 그 밖의 소수는 자리를 모두 읽는다 (2.54 → 이 점 오사)
        text = sino(int(whole)) + (" 점 " + "".join(_DIGIT[int(d)] for d in frac) if int(frac) else "")
    else:
        text = sino(int(whole))
    if m.group("neg"):
        text = ("영하 " if unit == "도" else "마이너스 ") + text
    tail = m.group(0)[len(m.group(0).rstrip()):]  # 뒤 공백 유지
    return text + (f" {unit}" if unit else "") + tail


_RANGE = re.compile(r"(-?\d+(?:\.\d+)?)\s*~\s*(-?\d+(?:\.\d+)?)\s*(" + "|".join(p for p, _ in _UNITS) + ")")


_THOUSANDS = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")
_BARE_RANGE = re.compile(r"(\d)\s*~\s*(?=-?\d)")
_LETTER = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ",
                   ["에이", "비", "씨", "디", "이", "에프", "지", "에이치", "아이", "제이", "케이", "엘", "엠", "엔", "오", "피",
                    "큐", "알", "에스", "티", "유", "브이", "더블유", "엑스", "와이", "제트"]))
_ACRONYM = re.compile(r"(?<![A-Za-z])[A-Z]{2,5}(?![A-Za-z])")


_PHONE = re.compile(r"(?<![\d.])(109|112|119|1393|1577-0199)(?![\d.])")  # 상담·긴급 번호는 한 자리씩 ('109' → 일공구, 백구 아님)


def _digits(m: re.Match) -> str:
    return "".join("공" if c == "0" else _DIGIT[int(c)] if c.isdigit() else " " for c in m.group(0))


def speakable(text: str) -> str:
    text = _PHONE.sub(_digits, text)
    text = _THOUSANDS.sub("", text)                 # '4,000mg' → '4000mg'
    text = _RANGE.sub(r"\1\3에서 \2\3", text)      # '3~10°C' → '3°C에서 10°C'
    text = _BARE_RANGE.sub(r"\1에서 ", text)          # '6~7분' → '6에서 7분' (물결표를 '틀'처럼 읽음)
    text = _NUM.sub(_read, text)
    return _ACRONYM.sub(lambda m: "".join(_LETTER[c] for c in m.group(0)), text)  # 'ETF' → '이티에프'



# 클라우드 모델 프롬프트에 붙이는 문구 (P4·P5) — speech 는 음성 합성으로 읽힌다
SPEECH_NOTE = ("speech 는 스피커에서 음성 합성으로 읽힌다. 영어 단어·약어와 단위 기호를 쓰지 말고 한글로 쓴다 "
               "(예: mg → 밀리그램, kcal → 킬로칼로리, km/h → 시속 … 킬로미터, ETF → 이티에프, Thank you → 땡큐). "
               "범위는 물결표 대신 '6분에서 7분'처럼 쓰고, 괄호·특수기호·목록 표시는 쓰지 않는다. "
               "숫자는 아라비아 숫자 그대로 둔다(한글로 풀어 쓰지 않는다). 위에서 정해 준 문장(거부·상담 안내)은 한 글자도 바꾸지 않는다.")
