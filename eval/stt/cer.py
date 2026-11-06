"""글자 오류율(CER) — 공백·기호를 빼고 글자 단위 편집 거리 / 정답 길이.

상태: 검증됨 — 2026-11-06 녹음 58개 받아쓰기·대조 (eval/results/stt_whisper-small_phone-quiet_20261106.json)
한국어는 띄어쓰기가 STT 마다 달라서 공백을 무시한다. 숫자 표기 차이("이십사"↔"24")는 오류로 센다(정규화 성능도 같이 보기 위해).
"""
from __future__ import annotations

import re

_DROP = re.compile(r"[\s.,?!~·'\"]")


def norm(text: str) -> str:
    return _DROP.sub("", text).lower()


def edit_distance(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def cer(reference: str, hypothesis: str) -> float:
    ref, hyp = norm(reference), norm(hypothesis)
    return edit_distance(ref, hyp) / max(1, len(ref))
