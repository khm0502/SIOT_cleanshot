"""발화 텍스트 정규화 — 라우팅 전에 한 번만 적용.

상태: 검증됨 — tests/test_nlu.py
normalize: 기호 제거(물음표는 유지), 소문자, 공백 정리.  '안방 불, 좀 꺼 줄래?!' → '안방 불 좀 꺼 줄래?'
compact:   띄어쓰기 제거. STT 띄어쓰기가 불안정하므로 어휘 매칭은 이 형태로 한다.
"""
from __future__ import annotations

import re
import unicodedata

_KEEP = re.compile(r"[^0-9A-Za-z가-힣\s?]")
_SPACES = re.compile(r"\s+")


def normalize(text: str) -> str:
    t = unicodedata.normalize("NFC", text)
    t = _KEEP.sub(" ", t).lower()
    t = re.sub(r"\?+", "?", t)
    return _SPACES.sub(" ", t).strip()


def compact(text: str) -> str:
    return _SPACES.sub("", text)
