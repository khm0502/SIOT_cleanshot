"""메모리 안에서 흉내 내는 HA — 테스트와 `cli --dry-run` 용.

상태: 검증됨 — tests/ 전반에서 사용
states: {entity_id: state}, groups: {그룹 entity_id: [멤버]} — HA 조명 그룹처럼 그룹을 끄면 멤버도 꺼진다.
calls 에 호출 기록이 남는다.
"""
from __future__ import annotations

from router.core.errors import HAError

_SERVICE_STATE = {"turn_on": "on", "turn_off": "off", "open_cover": "open", "close_cover": "closed"}


class InMemoryHAClient:
    def __init__(self, states: dict[str, str] | None = None, groups: dict[str, list[str]] | None = None):
        self.states = dict(states or {})
        self.groups = dict(groups or {})
        self.calls: list[tuple[str, str, dict]] = []

    def get_state(self, entity_id: str) -> dict:
        if entity_id not in self.states:
            raise HAError(f"엔티티 없음: {entity_id}")
        return {"entity_id": entity_id, "state": self.states[entity_id], "attributes": {}}

    def get_states(self, entity_ids: list[str]) -> dict[str, dict]:
        """HttpHAClient.get_states 와 같은 꼴 (없는 엔티티는 빠짐). get_state 를 거쳐 하위 클래스가 붙인 속성도 같이 온다."""
        return {e: self.get_state(e) for e in entity_ids if e in self.states}

    def call_service(self, domain: str, service: str, data: dict) -> None:
        self.calls.append((domain, service, data))
        entity_id = data.get("entity_id")
        if entity_id not in self.states:
            raise HAError(f"엔티티 없음: {entity_id}")
        if service in _SERVICE_STATE:
            for e in [entity_id, *self.groups.get(entity_id, [])]:
                self.states[e] = _SERVICE_STATE[service]
