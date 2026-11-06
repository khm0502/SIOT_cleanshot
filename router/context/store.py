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
        return None if s in _UNKNOWN else s

    def current_states(self, devices: list[Device]) -> dict[str, str | None]:
        return {d.entity_id: self._state(d.entity_id) for d in devices}
