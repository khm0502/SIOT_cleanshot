"""한국어 조사 처리 — josa('침실 불', '을', '를') → '침실 불을'

상태: 검증됨 — tests/test_nlu.py
마지막 글자가 한글이 아니면 받침 없음으로 처리한다.
"""
from __future__ import annotations

_HANGUL_START, _HANGUL_END = 0xAC00, 0xD7A3


def has_batchim(word: str) -> bool:
    if not word:
        return False
    code = ord(word[-1])
    return _HANGUL_START <= code <= _HANGUL_END and (code - _HANGUL_START) % 28 != 0


def josa(word: str, with_batchim: str, without_batchim: str) -> str:
    return word + (with_batchim if has_batchim(word) else without_batchim)
