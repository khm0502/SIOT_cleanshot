"""P3 평가셋 로딩 + 일관성 검사.

상태: 검증됨 — python -m eval.p3.dataset (검사 통과 시 범주·분할 집계 출력)
load_house: 장치 목록·정책은 config/ 가 아니라 eval/p3/catalog.yaml·policy.yaml 고정본 (2026-11-06 기준선 당시). 집에 장치가 늘어도 평가가 재현된다.
검사: id 중복, fixture 참조·분할 일치, 카탈로그에 있는 장치·허용 서비스, 정규식 문법,
      이벤트가 현재 시각 이전인지, 장치별 마지막 이벤트 값 = 현재 상태인지, 범주별 기대 키.
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import datetime
from pathlib import Path

import yaml

from router.common.policy import Policy
from router.core.catalog import Catalog

DIR = Path(__file__).resolve().parent
CATEGORIES = {"history_qa", "state_summary", "implicit_control", "handoff_vision", "handoff_external", "missing_device"}


def load_house() -> tuple[Catalog, Policy]:
    return Catalog.from_yaml(DIR / "catalog.yaml"), Policy.from_yaml(DIR / "policy.yaml")


def load() -> tuple[dict, list[dict]]:
    fx = yaml.safe_load((DIR / "fixtures.yaml").read_text(encoding="utf-8"))["fixtures"]
    items = yaml.safe_load((DIR / "items.yaml").read_text(encoding="utf-8"))["items"]
    return fx, items


def _check_fixture(name: str, f: dict, catalog: Catalog) -> list[str]:
    errs, now, last = [], datetime.fromisoformat(f["now"]), {}
    errs += [f"{name}: 카탈로그에 없는 장치 {e}" for e in f["states"] if catalog.get(e) is None]
    for ev in sorted(f.get("events") or [], key=lambda e: e["at"]):
        if datetime.fromisoformat(ev["at"]) > now:
            errs.append(f"{name}: 미래 이벤트 {ev['at']}")
        last[ev["entity_id"]] = str(ev["to"])
    errs += [f"{name}: {e} 마지막 이벤트 {v} ≠ 현재 {f['states'].get(e)}" for e, v in last.items()
             if str(f["states"].get(e)) != v]
    return errs


def _check_item(it: dict, fx: dict, catalog: Catalog, policy: Policy) -> list[str]:
    errs, ex, iid = [], it["expect"], it["id"]
    if it["category"] not in CATEGORIES:
        errs.append(f"{iid}: 모르는 범주 {it['category']}")
    if it["fixture"] not in fx or fx[it["fixture"]]["split"] != it["split"]:
        errs.append(f"{iid}: fixture 없음 또는 분할 불일치")
    for a in ex.get("actions_required", []) + ex.get("actions_allowed", []):
        d = catalog.get(a["entity_id"])
        if d is None or not policy.allows(d, a["service"]):
            errs.append(f"{iid}: 허용되지 않은 동작 {a}")
    for pat in ex.get("must", []) + ex.get("must_not", []):
        try:
            re.compile(pat)
        except re.error as e:
            errs.append(f"{iid}: 정규식 오류 {pat}: {e}")
    if it["category"].startswith("handoff") != (ex.get("handoff") != "none"):
        errs.append(f"{iid}: 범주와 handoff 불일치")
    return errs


def validate() -> list[str]:
    fx, items = load()
    catalog, policy = load_house()
    errs = [e for n, f in fx.items() for e in _check_fixture(n, f, catalog)]
    errs += [f"id 중복: {i}" for i, c in Counter(it["id"] for it in items).items() if c > 1]
    return errs + [e for it in items for e in _check_item(it, fx, catalog, policy)]


if __name__ == "__main__":
    problems = validate()
    print("\n".join(problems) or "검사 통과")
    _, items = load()
    print(Counter((it["split"], it["category"]) for it in items))
    raise SystemExit(1 if problems else 0)
