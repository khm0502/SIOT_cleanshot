"""P3 평가 결과(행 목록) → 집계: 통과율(전체·분할·범주), TP/FP/TN/FN, 실패 유형, 지연.

상태: 검증됨 — tests/test_p3_eval.py
실행: python -m eval.p3.summary eval/results/p3_<…>.jsonl   (표 출력)
"""
from __future__ import annotations

import json
import statistics as st
import sys
from collections import Counter, defaultdict
from pathlib import Path


def _rate(rows: list[dict]) -> dict:
    n = len(rows)
    return {"n": n, "pass": sum(r["passed"] for r in rows), "rate": round(sum(r["passed"] for r in rows) / n, 3) if n else None}


def aggregate(rows: list[dict]) -> dict:
    by_split, by_cat = defaultdict(list), defaultdict(list)
    for r in rows:
        by_split[r["split"]].append(r)
        by_cat[(r["split"], r["category"])].append(r)
    lat = sorted(r["latency_ms"] for r in rows)
    buckets = {s: dict(Counter(r["bucket"] for r in rs)) for s, rs in by_split.items()}
    gated = {s: [r for r in rs if r["bucket"] in ("TP", "FP")] for s, rs in by_split.items()}
    return {
        "overall": _rate(rows),
        "split": {s: _rate(rs) for s, rs in by_split.items()},
        "category": {f"{s}/{c}": _rate(rs) for (s, c), rs in sorted(by_cat.items())},
        "buckets": buckets,
        "precision_local": {s: round(sum(r["bucket"] == "TP" for r in g) / len(g), 3) if g else None
                            for s, g in gated.items()},
        "tags": dict(Counter(t for r in rows for t in r["tags"]).most_common()),
        "latency_ms": {"p50": round(st.median(lat), 1), "p95": round(lat[min(len(lat) - 1, round(0.95 * (len(lat) - 1)))], 1)},
    }


def print_table(agg: dict, meta: dict) -> None:
    print(json.dumps(meta, ensure_ascii=False))
    print(f"전체 {agg['overall']}  분할 {agg['split']}")
    for k, v in agg["category"].items():
        print(f"  {k:28s} {v['pass']:2d}/{v['n']:2d}")
    print("버킷", agg["buckets"], "로컬 실행 정밀도", agg["precision_local"])
    print("실패 유형", agg["tags"])
    print("지연", agg["latency_ms"])


if __name__ == "__main__":
    lines = Path(sys.argv[1]).read_text(encoding="utf-8").splitlines()
    meta, rows = json.loads(lines[0]), [json.loads(x) for x in lines[1:]]
    print_table(aggregate(rows), meta)
