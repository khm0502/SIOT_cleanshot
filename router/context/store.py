"""Context Store — 장치의 현재 상태를 HA 에서 읽어 온다 (Agent.md §8).

상태: 검증됨 — tests/test_p2_local_context.py, tests/test_live_ha.py
읽기 전용. 조회에 실패하거나 unavailable/unknown 인 장치는 None 으로 돌려준다 (후보에서 자연히 빠짐).
P3 에서 이력(history) 조회를 추가할 자리.
"""
from __future__ import annotations

from router.core.catalog import Device
from router.core.errors import HAError
from router.ha.client import HAClient

_UNKNOWN = {"unavailable", "unknown"}


class ContextStore:
    def __init__(self, ha: HAClient):
        self._ha = ha

    def _state(self, entity_id: str) -> str | None:
        try:
            s = self._ha.get_state(entity_id).get("state")
        except HAError:
            return None
        return self._clean(s)

    def current_states(self, devices: list[Device]) -> dict[str, str | None]:
        bulk = getattr(self._ha, "get_states", None)  # HTTP 클라이언트: 한 번에 읽기 (P2·P5 문맥, 2026-12-01)
        if bulk is not None:
            try:
                got = bulk([d.entity_id for d in devices])
            except HAError:
                got = None  # 한 번에 읽기 실패 → 하나씩 다시 (장치별 실패는 None)
            if got is not None:
                return {d.entity_id: self._clean((got.get(d.entity_id) or {}).get("state")) for d in devices}
        return {d.entity_id: self._state(d.entity_id) for d in devices}

    @staticmethod
    def _clean(s: str | None) -> str | None:
        return None if s in _UNKNOWN else s
