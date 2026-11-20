"""P5 컨텍스트 — 클라우드로 보내도 되는 집 상태 + API 사실(관측 시각·출처 포함)을 텍스트로 만든다.

상태: 검증됨 — tests/test_p5_cloud_direct.py
보내는 집 정보: config/external.yaml 의 cloud_shareable_kinds 장치의 '현재 상태'만. 재실 센서·이력은 보내지 않는다.
장치 목록(device_list_text): 모든 장치의 ID·이름·가능한 서비스 — P5 가 장치를 제어할 수 있게 (상태는 넣지 않는다, 2026-11-10).
사실이 없거나(받기 실패) 오래됐으면 '정보 없음'이라고 적는다 → 모델이 지어내지 않게.
"""
from __future__ import annotations

from datetime import datetime

from router.context.labels import state_label
from router.common.policy import Policy
from router.core.catalog import Catalog, Device
from router.external.schemas import ExternalFact
from router.core.clock import ko_time


def shareable_devices(catalog: Catalog, kinds: list[str]) -> list[Device]:
    return [d for d in catalog if d.kind in kinds]


def home_text(devices: list[Device], states: dict[str, str | None]) -> str:
    lines = [f"- {d.name}: {state_label(d.kind, states.get(d.entity_id))}" for d in devices]
    return "[집 상태 (현재)]\n" + ("\n".join(lines) or "- 없음")


def facts_text(facts: dict[str, ExternalFact | None], now: datetime) -> str:
    lines = [f"현재 시각: {ko_time(now)}", "[외부 정보]"]
    for topic, f in facts.items():
        if f is None:
            lines.append(f"- {topic}: 정보 없음 (받기 실패)")
        else:
            lines.append(f"- {f.summary} (관측 {ko_time(f.observed_at)}, 출처 {f.source.title})")
    return "\n".join(lines)


def device_list_text(catalog: Catalog, policy: Policy) -> str:
    """장치 이름·ID·가능한 서비스 (상태는 넣지 않는다 — 상태는 공유 가능한 종류만 home_text 로)."""
    lines = []
    for d in catalog:
        acts = sorted(policy.allowed_actions.get(d.kind, ()))
        svc = ", ".join(f"{d.domain}.{a}" for a in acts) or "조회만 가능"
        lines.append(f"- {d.entity_id} | {d.name} | {svc}")
    return "[장치 목록]\n" + "\n".join(lines)
