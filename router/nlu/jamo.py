"""한글 자모 분해와 자모 단위 편집 거리 — STT 오인식 보정(router/nlu/stt_fix.py)용.

상태: 검증됨 — tests/test_stt_fix.py
'과실' → ㄱㅘㅅㅣㄹ, '거실' → ㄱㅓㅅㅣㄹ : 거리 1. 겹모음(ㅘ)·겹받침은 자모 하나로 센다.
'지반'(ㅈㅣㅂㅏㄴ) ↔ '집안'(ㅈㅣㅂㅇㅏㄴ) 처럼 연음으로 생기는 차이도 거리 1 (초성 ㅇ 은 자모로 센다).
"""
from __future__ import annotations

_CHO = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
_JUNG = "ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ"
_JONG = ["", *"ㄱㄲㄳㄴㄵㄶㄷㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅄㅅㅆㅇㅈㅊㅋㅌㅍㅎ"]


def decompose(text: str) -> str:
    out = []
    for ch in text:
        code = ord(ch) - 0xAC00
        if 0 <= code < 11172:
            out += [_CHO[code // 588], _JUNG[code % 588 // 28], _JONG[code % 28]]
        else:
            out.append(ch)
    return "".join(out)


def distance(a: str, b: str) -> int:
    x, y = decompose(a), decompose(b)
    prev = list(range(len(y) + 1))
    for i, cx in enumerate(x, 1):
        cur = [i]
        for j, cy in enumerate(y, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (cx != cy)))
        prev = cur
    return prev[-1]
