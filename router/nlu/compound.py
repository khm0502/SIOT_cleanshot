"""복합 명령 분리 — '침실 불 끄고 환풍기 켜줘' → ['침실 불 끄', '환풍기 켜줘']

상태: 검증됨 — tests/test_nlu.py
접속사(그리고, 다음에)와 '<동사 어간>고' 에서 자른다. 어간·접속사 목록은 lexicon 의 compound 항목.
"""
from __future__ import annotations

import re

from router.nlu.lexicon import Lexicon

_SEP = "\x00"


def split_compound(text: str, lex: Lexicon) -> list[str]:
    t = text
    for c in lex.connectors:
        t = re.sub(rf"\s*{re.escape(c)}\s*", _SEP, t)
    stems = "|".join(map(re.escape, lex.verb_stems))
    t = re.sub(rf"({stems})고(\s+|$)", rf"\1{_SEP}", t)
    return [p.strip() for p in t.split(_SEP) if p.strip()]
