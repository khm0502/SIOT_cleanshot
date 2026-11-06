"""클라우드 모델 구조화 출력 검증 — 실제 P4·P5 경로로 같은 질문을 n번 보내 JSON 준수율·지연·비용을 잰다.

상태: 검증됨 — 2026-11-06 gpt-6-luna 실행 (eval/results/cloud_structured_*)
케이스: P4(마스킹 현관 이미지 + 택배 질문), P5 API 모드(캐시된 미세먼지 + 창문), P5 웹 모드(웹 플러그인, 출처 필수)
통과 = 경로가 PathRejected 없이 응답(게이트·스키마·출처 규칙 통과). 원문·사용량·지연을 행마다 남긴다.
실행: python -m eval.cloud.structured_check [-n 5]   → eval/results/cloud_structured_<모델>_<시각>.jsonl
"""
from __future__ import annotations

import argparse
import json
import statistics as st
from datetime import datetime

from router.bootstrap import build_assistant
from router.common.policy import Policy
from router.config import CONFIG_DIR, EVAL_DIR, Settings
from router.context.store import ContextStore
from router.core.catalog import Catalog
from router.core.types import PathId, Request
from router.ha.memory import InMemoryHAClient
from router.llm.openrouter import OpenRouterLLM
from router.paths.p5_cloud_direct.factory import WEB_PLUGIN, build_p5

CASES = [("P4_parcel", "현관에 택배 왔어?", "p4.vlm"),
         ("P5_api_air", "오늘 미세먼지 어때? 창문 열어놔도 돼?", "p5.llm"),
         ("P5_web_stock", "삼성전자 주가 올랐어?", "p5.llm")]


def _assistant(s: Settings, llm: OpenRouterLLM, web: OpenRouterLLM):
    catalog = Catalog.from_yaml(CONFIG_DIR / "devices.yaml")
    ha = InMemoryHAClient({d.entity_id: "off" for d in catalog} | {"binary_sensor.living_window": "on"})
    p5 = build_p5(catalog, Policy.from_yaml(CONFIG_DIR / "policy.yaml"), s, ContextStore(ha), llm=llm, web_llm=web)
    return build_assistant(ha=ha, vlm=llm, overrides={PathId.P5: p5})


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("-n", type=int, default=5)
    n = ap.parse_args().n
    s = Settings.load()
    effort = s.openrouter_reasoning
    llm = OpenRouterLLM(s.openrouter_key, s.openrouter_model, timeout=60, reasoning_effort=effort)
    web = OpenRouterLLM(s.openrouter_key, s.openrouter_web_model or s.openrouter_model, timeout=60,
                        extra=None if s.openrouter_web_model else WEB_PLUGIN, reasoning_effort=effort)
    assistant, rows = _assistant(s, llm, web), []
    for name, text, stage in CASES:
        model = web if name.endswith("web_stock") else llm
        for i in range(n):
            res = assistant.handle(Request(text, conversation_id=f"check-{name}-{i}"))
            ms = next((x.ms for x in res.trace.stages if x.name == stage), None)
            rows.append({"case": name, "ok": res.ok, "error": res.error, "speech": res.speech, "latency_ms": ms,
                         "raw": model.last_raw, "usage": model.last_usage})
            print(f"{name} #{i}: {'OK ' if res.ok else 'FAIL'} {ms and round(ms)}ms | {res.error or res.speech}")
    out = EVAL_DIR / "results" / f"cloud_structured_{s.openrouter_model.replace('/', '_')}_{effort or 'default'}_{datetime.now():%Y%m%d_%H%M}.jsonl"
    out.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    for name, _, _ in CASES:
        rs = [r for r in rows if r["case"] == name]
        lat = sorted(r["latency_ms"] for r in rs if r["latency_ms"])
        cost = [r["usage"].get("cost", 0) for r in rs if r["usage"]]
        print(f"== {name}: 통과 {sum(r['ok'] for r in rs)}/{len(rs)}, 지연 p50 {lat and round(st.median(lat))}ms "
              f"최대 {lat and round(lat[-1])}ms, 평균 비용 ${cost and round(st.fmean(cost), 6)}")
    print(out)


if __name__ == "__main__":
    main()
