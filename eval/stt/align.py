"""녹음 파일 ↔ 대본 문장 대조 — 파일마다 받아 적은 텍스트와 가장 가까운(CER 최소) 대본 문장을 찾는다.

상태: 검증됨 — 2026-11-06 녹음 58개 받아쓰기·대조 (eval/results/stt_whisper-small_phone-quiet_20261106.json)
파일 이름에 문장 id 가 없을 때(휴대폰 녹음 '녹음 (12).m4a') 어느 문장인지 찾고, 빠진 문장·중복 녹음을 보고한다.
match_cer 가 MATCH_LIMIT 보다 크면 '판단 불가'로 둔다 (STT 오류가 심하거나 대본에 없는 말).
"""
from __future__ import annotations

import re
from pathlib import Path

from eval.stt.cer import cer

MATCH_LIMIT = 0.5


def phone_order(path: Path) -> int:
    m = re.search(r"\((\d+)\)", path.stem)
    return int(m.group(1)) if m else 1


def best_match(hypothesis: str, sentences: list[dict]) -> tuple[dict | None, float]:
    scored = sorted(((cer(s["text"], hypothesis), s) for s in sentences), key=lambda x: x[0])
    score, s = scored[0]
    return (s if score <= MATCH_LIMIT else None), round(score, 3)


def report(rows: list[dict], sentences: list[dict]) -> dict:
    matched = [r["match_id"] for r in rows if r["match_id"]]
    return {"missing": [s["id"] for s in sentences if s["id"] not in matched],
            "duplicated": sorted({m for m in matched if matched.count(m) > 1}),
            "unmatched_files": [r["file"] for r in rows if not r["match_id"]]}
