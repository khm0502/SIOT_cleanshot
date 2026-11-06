"""캐스케이드 라우터 점검 — 경로 라벨이 붙은 문장(STT 대본 + 시나리오)을 넣어 어느 경로가 받았는지 정답과 비교한다.

상태: 검증됨 — 2026-11-06 (Agent.md §11)
HA 는 메모리 가짜(모든 장치 켜짐 — tests/conftest.py 와 같은 집), 클라우드는 부르지 않는다(키 없음 → P4/P5 는 '마지막 시도 경로'로 집계).
정답 변환: SLM 을 끈 MVP 에서는 P3 라벨이 P5 로 가야 맞다. 대본의 MVP 이후 기능 문장(§11.1)은 P1 이 거절해 클라우드로 가는 것이 맞다.
실행: python -m eval.routing.cascade_check
"""
from __future__ import annotations

import os
from collections import Counter

import yaml

from router.config import EVAL_DIR

os.environ.setdefault("SIOT_ENV_FILE", "/dev/null")

from router.bootstrap import build_assistant  # noqa: E402
from router.core.types import Request  # noqa: E402
from router.config import CONFIG_DIR  # noqa: E402
from router.core.catalog import Catalog  # noqa: E402
from router.ha.memory import InMemoryHAClient  # noqa: E402


def make_house() -> InMemoryHAClient:
    states = {d.entity_id: "on" for d in Catalog.from_yaml(CONFIG_DIR / "devices.yaml")}
    states |= {"sensor.temp_sensor_1_temperature": "23.5", "sensor.temp_sensor_1_humidity": "48"}
    return InMemoryHAClient(states, groups={"light.living_test_light": ["light.bedroom_bulb"]})


def main() -> None:
    sents = yaml.safe_load((EVAL_DIR / "stt" / "script.yaml").read_text(encoding="utf-8"))["sentences"]
    a = build_assistant(ha=make_house())
    table, wrong = Counter(), []
    for s in sents:
        res = a.handle(Request(s["text"]))
        got = res.path.value if res.path else "-"
        want = "P5" if s["path"] == "P3" else s["path"]
        table[(want, got)] += 1
        if got != want:
            wrong.append((s["id"], s["path"], got, s["text"], (res.error or "")[:80]))
    print("정답→결과:", dict(sorted(table.items())))
    print(f"일치 {sum(v for (w, g), v in table.items() if w == g)}/{len(sents)}")
    for w in wrong:
        print("  ", *w)


if __name__ == "__main__":
    main()
