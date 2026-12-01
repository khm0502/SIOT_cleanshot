"""코너케이스·생활 질문 점검 (2026-11-30) — 실제로 말할 법한 문장을 실제 Router 코드에 넣어 본다.

장치는 메모리 HA(실제 집 상태를 본뜬 값, 속성 포함)라 실제 집은 바뀌지 않는다. 캐시·요청 로그는 임시 폴더. 클라우드 키는 .env (유료 호출).
문항 형식 (yaml cases):
  id, turns: [문장, ...] (같은 Assistant 로 이어서 말함, 이어 듣기·되묻기·정정 확인용), given: {entity_id: state} (기본 상태 덮어쓰기)
  calls: 기대하는 HA 호출 ["light.turn_on light.bedroom_bulb", ...] — 순서 무시, 모든 턴 합계. 빈 목록이면 아무것도 실행하면 안 됨. 없으면 판정 안 함
  has / not: 마지막 응답에 있어야 할 / 없어야 할 말 (하나라도)
판정이 없는 문항은 '?' 로 두고 응답을 눈으로 본다.
실행: python -m eval.corner.run eval/corner/devices.yaml   → eval/results/corner_<세트>_<시각>.json
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

import yaml

TMP = Path(tempfile.mkdtemp(prefix="siot_corner_"))
os.environ["SIOT_CACHE_FILE"] = str(TMP / "cache.json")
os.environ["SIOT_LOG_DIR"] = str(TMP / "logs")

from router.bootstrap import build_assistant  # noqa: E402
from router.common.speakable import speakable  # noqa: E402  (HA 에 돌려주는 말과 같게)
from router.config import ROOT  # noqa: E402
from router.core.types import Request  # noqa: E402
from router.ha.memory import InMemoryHAClient  # noqa: E402

# 11/30 실제 HA 상태를 본뜸
STATES = {
    "light.bedroom_bulb": "off", "light.living_test_light": "off",
    "climate.virtual_heater": "off", "climate.virtual_aircon": "off",
    "cover.virtual_living_curtain": "open", "cover.virtual_bedroom_blind": "open",
    "fan.virtual_air_purifier": "off", "switch.virtual_dehumidifier": "off", "switch.virtual_humidifier": "off",
    "switch.bath_fan": "unavailable", "binary_sensor.living_window": "off", "binary_sensor.entry_presence": "on",
    "sensor.temp_sensor_1_temperature": "24.84", "sensor.temp_sensor_1_humidity": "48.04",
}
ATTRS = {
    "climate.virtual_heater": {"hvac_modes": ["heat", "off"], "current_temperature": 24.8, "temperature": 22.0},
    "climate.virtual_aircon": {"hvac_modes": ["cool", "off"], "current_temperature": 24.8, "temperature": 24.0},
    "sensor.temp_sensor_1_temperature": {"unit_of_measurement": "°C"},
    "sensor.temp_sensor_1_humidity": {"unit_of_measurement": "%"},
}


class HA(InMemoryHAClient):
    def get_state(self, entity_id: str) -> dict:
        st = super().get_state(entity_id)
        st["attributes"] = dict(ATTRS.get(entity_id, {}))
        return st


def main() -> None:
    src = Path(sys.argv[1])
    cases = yaml.safe_load(src.read_text(encoding="utf-8"))["cases"]
    rows = []
    for c in cases:
        ha = HA(STATES | (c.get("given") or {}))
        a = build_assistant(ha=ha)
        turns = c.get("turns") or [c["text"]]
        log = []
        for t in turns:
            t0 = time.perf_counter()
            res = a.handle(Request(t, conversation_id=f"corner-{c['id']}"))  # 이어 듣기는 같은 대화 ID 로 이어진다
            log.append({"text": t, "speech": speakable(res.speech or ""), "path": res.path.value if res.path else None,
                        "ms": round((time.perf_counter() - t0) * 1000), "error": res.error})
        calls = sorted(f"{d}.{s} {data.get('entity_id', '')}" + (f" {data['brightness_pct']}%" if "brightness_pct" in data else "")
                       for d, s, data in ha.calls)
        last = log[-1]["speech"] or ""
        checks = []
        if "calls" in c:
            want = sorted(c["calls"])
            checks.append([x.rsplit(" ", 1)[0] if x.endswith("%") else x for x in calls] == want)
        if c.get("has"):
            checks.append(any(w in last for w in c["has"]))
        if c.get("not"):
            checks.append(not any(w in last for w in c["not"]))
        ok = all(checks) if checks else None
        rows.append({**c, "ok": ok, "calls_got": calls, "log": log})
        mark = "?" if ok is None else "✓" if ok else "✗"
        print(f"{mark} {c['id']} " + " / ".join(f"{l['text']} → [{l['path']} {l['ms']}ms] {l['speech']}" for l in log)
              + (f"  호출={calls}" if calls else ""), flush=True)
    summary = {"total": len(rows), "pass": sum(r["ok"] is True for r in rows),
               "fail": [r["id"] for r in rows if r["ok"] is False], "review": [r["id"] for r in rows if r["ok"] is None]}
    out = ROOT / "eval" / "results" / f"corner_{src.stem}_{datetime.now():%Y%m%d_%H%M}.json"
    out.write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False), "→", out.relative_to(ROOT), file=sys.stderr)


if __name__ == "__main__":
    main()
