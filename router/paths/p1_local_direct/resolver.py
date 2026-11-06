"""P1 대상 확정 — 슬롯(종류+위치)으로 장치가 정확히 하나로 정해져야 한다.

상태: 검증됨 — tests/test_p1_local_direct.py
후보 0개 또는 여러 개면 P1 이 아니다 → PathRejected (캐스케이드에서는 P2 로).
"""
from __future__ import annotations

from router.core.catalog import Catalog, Device
from router.core.errors import PathRejected
from router.nlu.slot_parser import Slots


def resolve_unique(slots: Slots, catalog: Catalog) -> Device:
    candidates = catalog.find(slots.kind, slots.area)
    if not candidates:
        where = f"{slots.area} " if slots.area else ""
        raise PathRejected(f"해당 장치 없음: {where}{slots.kind}")
    if len(candidates) > 1:
        raise PathRejected(f"후보 여러 개 ({', '.join(d.name for d in candidates)}) — 위치가 필요함")
    return candidates[0]
