"""운영 구성 경로별 레이턴시 — 텍스트를 HA 대화 API(siot_agent → 라우터 서비스 → 실제 클라우드 모델)로 보내 왕복 시간과 라우터 단계 시간을 잰다.

상태: 검증됨 — 2026-11-07 (Agent.md §9.3)
측정 범위: HA /api/conversation/process 요청 → 응답 문장 (STT·TTS 제외, 음성 전 구간은 eval/e2e/pipeline_run.py).
라우터 단계 시간은 라우터 서비스의 요청 로그(data/logs/requests-*.jsonl) 마지막 줄에서 읽는다 → 서비스가 떠 있어야 한다.
주의: 실제 장치를 움직이고(P1·P2), 클라우드 모델을 실제로 부른다(P4·P5, 요금 발생). P3 는 MVP 에서 등록 안 함(측정 대상 아님).
실행: .venv/bin/python -m eval.bench.prod [--only P4,P5] [-n 10] [--cloud-n 5]
"""
from __future__ import annotations

import argparse
import json
import time
from datetime import datetime
from time import perf_counter

from eval.bench.prod_cases import CASES
from router.config import EVAL_DIR, ROOT, Settings
from router.ha.client import HttpHAClient

AGENT = "conversation.siot_agent"
LOG_DIR = ROOT / "data" / "logs"


def last_log() -> dict:
    f = max(LOG_DIR.glob("requests-*.jsonl"), key=lambda p: p.stat().st_mtime)
    return json.loads(f.read_text(encoding="utf-8").splitlines()[-1])


def converse(ha: HttpHAClient, text: str, conv: str | None) -> tuple[float, dict, dict]:
    body = {"text": text, "language": "ko", "agent_id": AGENT} | ({"conversation_id": conv} if conv else {})
    t0 = perf_counter()
    r = ha._request("POST", "/api/conversation/process", body)
    wall = (perf_counter() - t0) * 1000
    time.sleep(0.05)
    return wall, r, last_log()


def run_case(ha: HttpHAClient, case, n: int) -> list[dict]:
    rows = []
    for i in range(n + 1):
        if case.setup:
            case.setup(ha)
        conv, turns = None, []
        for text in case.turns[i % len(case.turns)]:
            wall, r, log = converse(ha, text, conv)
            conv = r.get("conversation_id")
            if log.get("text") != text:
                raise RuntimeError(f"로그 불일치: {text} / {log.get('text')}")
            turns.append({"text": text, "wall": round(wall, 1), "router": log["total_ms"], "path": log["path"], "ok": log["ok"],
                          "speech": log["speech"], "stages": {s["stage"]: s["ms"] for s in log["trace"]}})
        if i:
            rows.append({"turns": turns})
        print(case.name, [(t["path"], t["wall"], t["speech"][:30]) for t in turns], flush=True)
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default=None)
    ap.add_argument("-n", type=int, default=10)
    ap.add_argument("--cloud-n", type=int, default=5)
    args = ap.parse_args()
    s = Settings.load()
    ha = HttpHAClient(s.ha_url, s.ha_token, timeout=40)
    only = set(args.only.split(",")) if args.only else None
    out = {"date": datetime.now().isoformat(timespec="seconds"), "agent": AGENT, "cases": {}}
    try:
        for c in CASES:
            if only and c.path not in only:
                continue
            out["cases"][c.name] = {"path": c.path, "notes": c.notes,
                                    "raw": run_case(ha, c, args.cloud_n if c.cloud else args.n)}
    finally:
        ha.call_service("light", "turn_off", {"entity_id": "light.bedroom_bulb"})
        path = EVAL_DIR / "results" / f"latency_prod_{datetime.now():%Y%m%d_%H%M}.json"
        path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
        print(path)


if __name__ == "__main__":
    main()
