"""운영 구성 레이턴시 요약 — eval/bench/prod.py 원자료를 턴별 중앙값/p95 표로 바꾼다.

상태: 검증됨 — 2026-11-07
열: HA 왕복(요청 → 응답 문장), 라우터 합계, HA·siot_agent 몫(왕복 − 라우터), 라우터 안의 큰 단계(5ms 이상) 중앙값.
실행: .venv/bin/python -m eval.bench.prod_summary [원자료.json] (기본: 가장 최근 latency_prod_*)
"""
from __future__ import annotations

import sys
from pathlib import Path

import json
import numpy as np

from router.config import EVAL_DIR

BIG_MS = 5.0


def pct(v: list[float]) -> str:
    return f"{np.median(v):.0f} / {np.percentile(v, 95):.0f}"


def summarize(raw: dict) -> list[str]:
    lines = ["| 케이스 | 턴 | 발화 | n | HA 왕복 | 라우터 합계 | HA·에이전트 몫 | 라우터 큰 단계 (중앙값 ms) |", "|---|---|---|---|---|---|---|---|"]
    for name, c in raw["cases"].items():
        for k in range(len(c["raw"][0]["turns"])):
            ts = [r["turns"][k] for r in c["raw"]]
            stages = {}
            for t in ts:
                for s, ms in t["stages"].items():
                    stages.setdefault(s, []).append(ms)
            big = ", ".join(f"{s} {np.median(v):.0f}" for s, v in stages.items() if np.median(v) >= BIG_MS)
            lines.append(f"| {name} ({c['path']}) | {k + 1} | {ts[0]['text']} | {len(ts)} | {pct([t['wall'] for t in ts])} | "
                         f"{pct([t['router'] for t in ts])} | {pct([t['wall'] - t['router'] for t in ts])} | {big} |")
    return lines


def main() -> None:
    f = Path(sys.argv[1]) if len(sys.argv) > 1 else max((EVAL_DIR / "results").glob("latency_prod_*.json"))
    print(f.name)
    print("\n".join(summarize(json.loads(f.read_text(encoding="utf-8")))))


if __name__ == "__main__":
    main()
