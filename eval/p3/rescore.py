"""저장된 P3 평가 결과의 원문을 현재 채점 기준으로 다시 채점한다 — 모델을 다시 돌리지 않는다.

상태: 검증됨 — 2026-11-06 기준선 재채점에 사용
채점 규칙·스키마·평가셋 기대값을 고친 뒤 같은 원문으로 비교할 때 쓴다. 결과는 <원본>.rescored.jsonl.
실행: python -m eval.p3.rescore eval/results/p3_<…>.jsonl
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from eval.p3.dataset import load, load_house
from eval.p3.score import score
from eval.p3.summary import aggregate, print_table
from router.common.validator import Validator


def rescore(rows: list[dict]) -> list[dict]:
    items = {it["id"]: it for it in load()[1]}
    v = Validator(*load_house())
    return [{**r, **score(items[r["id"]], r["raw"], v)} for r in rows]


if __name__ == "__main__":
    src = Path(sys.argv[1])
    lines = src.read_text(encoding="utf-8").splitlines()
    meta, rows = json.loads(lines[0]), rescore([json.loads(x) for x in lines[1:]])
    meta["rescored"] = True
    out = src.with_suffix(".rescored.jsonl")
    out.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in [meta, *rows]) + "\n", encoding="utf-8")
    print_table(aggregate(rows), meta)
    print(out)
