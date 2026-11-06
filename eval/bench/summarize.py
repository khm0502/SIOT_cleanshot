"""측정 원자료 → 단계별 통계 + 로컬 계산 / HA I/O 분리.

상태: 검증됨 — P1, P2 원자료 요약에 사용
io = HA 와 통신하는 단계 합 (execute, p2.context …). local = total − io (Router 의 순수 계산 시간).
call_reflect = total + ha_reflect (명령 → HA 상태 반영). 텍스트가 여러 개인 케이스는 텍스트별로도 집계한다.
실행: .venv/bin/python -m eval.bench.summarize [원자료.json]
"""
from __future__ import annotations

import json
import statistics as st
import sys
from pathlib import Path

from router.config import EVAL_DIR

IO_STAGES = ("execute", "p2.context", "p4.vlm", "p5.context", "p5.llm")
SKIP = {"text"}


def _s(v: list[float]) -> dict:
    v = sorted(v)
    return {"p50": round(st.median(v), 2), "p95": round(v[min(len(v) - 1, round(0.95 * (len(v) - 1)))], 2),
            "min": round(v[0], 2), "max": round(v[-1], 2), "n": len(v)}


def _group(rows: list[dict]) -> dict:
    keys = [k for k in rows[0] if k not in SKIP]
    out = {k: _s([r[k] for r in rows]) for k in keys}
    io = [sum(r.get(k, 0.0) for k in IO_STAGES) for r in rows]
    out["io"] = _s(io)
    out["local"] = _s([r["total"] - x for r, x in zip(rows, io)])
    if "ha_reflect" in rows[0]:
        out["call_reflect"] = _s([r["total"] + r["ha_reflect"] for r in rows])
    return out


def summarize(raw: dict) -> dict:
    out = {k: raw[k] for k in ("date", "path", "n", "build_ms")} | {"cases": {}}
    for name, c in raw["cases"].items():
        rows = c["raw"]
        entry = {"notes": c.get("notes", ""), "all": _group(rows)}
        texts = sorted({r["text"] for r in rows})
        if len(texts) > 1:
            entry |= {t: _group([r for r in rows if r["text"] == t]) for t in texts}
        out["cases"][name] = entry
    return out


def main() -> None:
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else max((EVAL_DIR / "results").glob("latency_*.json"))
    dst = src.with_name(src.name.replace("latency_", "summary_"))
    dst.write_text(json.dumps(summarize(json.loads(src.read_text())), ensure_ascii=False, indent=1))
    print(dst)


if __name__ == "__main__":
    main()
