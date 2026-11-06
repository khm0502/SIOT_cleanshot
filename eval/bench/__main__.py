"""경로별 레이턴시 측정 실행 — python -m eval.bench --path P2 [-n 30]

상태: 검증됨 — P2, P4, P5 측정에 사용
원자료: eval/results/latency_<경로>_<시각>.json → 요약: python -m eval.bench.summarize
측정이 끝나면 전구를 끈 상태로 돌려 둔다. P4·P5 는 모델 미정이라 가짜 모델로 로컬 구간만 잰다.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from time import perf_counter

from eval.bench.cases import BULB, CASES
from eval.bench.runner import run_case
from router.bootstrap import build_assistant
from router.config import EVAL_DIR, Settings
from router.ha.client import HttpHAClient
from router.llm.scripted import ScriptedLLM
from router.common.policy import Policy
from router.config import CONFIG_DIR
from router.context.store import ContextStore
from router.core.catalog import Catalog
from router.core.types import PathId
from router.paths.p5_cloud_direct.factory import build_p5

ap = argparse.ArgumentParser()
ap.add_argument("--path", required=True, choices=sorted(CASES))
ap.add_argument("-n", type=int, default=30)
args = ap.parse_args()

s = Settings.load()
ha = HttpHAClient(s.ha_url, s.ha_token)
t0 = perf_counter()
fake = ScriptedLLM({}, default='{"handoff":"none","intent":"answer","speech":"측정용","as_of":"-"}')
overrides = {PathId.P5: build_p5(Catalog.from_yaml(CONFIG_DIR / "devices.yaml"), Policy.from_yaml(CONFIG_DIR / "policy.yaml"),
                                 s, ContextStore(ha), llm=fake, web_llm=fake)} if args.path == "P5" else None
assistant = build_assistant(ha=ha, vlm=fake if args.path == "P4" else None, overrides=overrides)
result = {"date": datetime.now().isoformat(timespec="seconds"), "path": args.path, "n": args.n,
          "build_ms": round((perf_counter() - t0) * 1000, 1), "cases": {}}
try:
    for case in CASES[args.path]:
        result["cases"][case.name] = {"texts": case.texts, "notes": case.notes,
                                      "raw": run_case(assistant, ha, case, args.n)}
finally:
    ha.call_service("light", "turn_off", {"entity_id": BULB})

out = EVAL_DIR / "results" / f"latency_{args.path}_{datetime.now():%Y%m%d_%H%M}.json"
out.write_text(json.dumps(result, ensure_ascii=False, indent=1))
print(out)
