"""P3 평가 실행 — 평가셋 문항을 실제 P3 프롬프트·컨텍스트 모듈로 모델에 넣고 채점해 저장한다.

상태: 검증됨 (scripted 백엔드) — tests/test_p3_eval.py. llama.cpp 백엔드는 5090 서버 기준선 측정에 사용
실행: python -m eval.p3.run --model models/qwen2.5-1.5b-instruct-q4_k_m.gguf [--gpu-layers -1] [--split dev] [--no-schema]
출력: eval/results/p3_<모델>_<스키마>_<시각>.jsonl — 1행 메타데이터, 이후 문항별 (원문, 채점, 지연)
--no-schema: JSON 문법 강제 없이 돌려 모델의 원래 출력 습관을 본다 (진단용).
"""
from __future__ import annotations

import argparse
import json
import platform
from datetime import datetime
from pathlib import Path
from time import perf_counter

from eval.p3.dataset import load, load_house
from eval.p3.score import score
from eval.p3.summary import aggregate, print_table
from router.common.validator import Validator
from router.config import CONFIG_DIR, EVAL_DIR
from router.context.house import HouseContext
from router.nlu.lexicon import Lexicon
from router.paths.p3_local_llm.context_text import render
from router.paths.p3_local_llm.event_select import select
from router.common.llm_schema import build_llm_schema
from router.paths.p3_local_llm.prompt import PROMPT_VERSION, build_messages


def evaluate(llm, items: list[dict], fixtures: dict, use_schema: bool, focus: bool = True) -> list[dict]:
    catalog, policy = load_house()
    lex = Lexicon.from_yaml(CONFIG_DIR / "lexicon_ko.yaml")
    validator, rows = Validator(catalog, policy), []
    schema = build_llm_schema(catalog, policy) if use_schema else None
    for it in items:
        f = select(it["text"], lex, catalog) if focus else None
        ctx = render(HouseContext.from_fixture(fixtures[it["fixture"]]), catalog, policy, f)
        t0 = perf_counter()
        raw = llm.chat_json(build_messages(ctx, it["text"]), schema)
        ms = (perf_counter() - t0) * 1000
        rows.append({**score(it, raw, validator), "split": it["split"], "category": it["category"],
                     "text": it["text"], "raw": raw, "latency_ms": round(ms, 1)})
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--gpu-layers", type=int, default=0)
    ap.add_argument("--split", choices=["dev", "test", "all"], default="all")
    ap.add_argument("--no-schema", action="store_true")
    ap.add_argument("--no-focus", action="store_true", help="기록을 고르지 않고 집 전체 최근 기록을 넣는다 (2026-11-10 이전 방식)")
    args = ap.parse_args()

    from router.llm.llama_cpp import LlamaCppLLM
    llm = LlamaCppLLM(Path(args.model), n_gpu_layers=args.gpu_layers)
    fixtures, items = load()
    items = [it for it in items if args.split in ("all", it["split"])]
    rows = evaluate(llm, items, fixtures, use_schema=not args.no_schema, focus=not args.no_focus)

    mode = "free" if args.no_schema else "schema"
    meta = {"model": llm.name, "prompt": PROMPT_VERSION, "mode": mode, "split": args.split, "focus": not args.no_focus,
            "host": platform.node(), "date": datetime.now().isoformat(timespec="seconds")}
    out = EVAL_DIR / "results" / f"p3_{Path(args.model).stem}_{mode}_{datetime.now():%Y%m%d_%H%M}.jsonl"
    out.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in [meta, *rows]) + "\n", encoding="utf-8")
    print_table(aggregate(rows), meta)
    print(out)


if __name__ == "__main__":
    main()
