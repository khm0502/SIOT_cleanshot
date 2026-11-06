"""복합 명령 분리 — '침실 불 끄고 환풍기 켜줘' → ['침실 불 끄', '환풍기 켜줘']

상태: 검증됨 — tests/test_nlu.py
문장 부호(? ! . 뒤 공백), 접속사(그리고, 다음에), '<동사 어간>고' 에서 자른다.
한 조각이라도 해석에 실패하면 경로 전체가 거절된다(Agent.md 결정 8) — '미세먼지 어때? 창문 열어놔도 돼?' 의 일부만 처리하지 않게. 어간·접속사 목록은 lexicon 의 compound 항목.
"""
from __future__ import annotations

import re

from router.nlu.lexicon import Lexicon

_SEP = "\x00"


def split_compound(text: str, lex: Lexicon) -> list[str]:
    t = re.sub(r"[?!.]\s+", _SEP, text)
    for c in lex.connectors:
        t = re.sub(rf"\s*{re.escape(c)}\s*", _SEP, t)
    stems = "|".join(map(re.escape, lex.verb_stems))
    t = re.sub(rf"({stems})고(\s+|$)", rf"\1{_SEP}", t)
    return [p.strip() for p in t.split(_SEP) if p.strip()]
