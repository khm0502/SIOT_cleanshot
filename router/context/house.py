"""집 상황 스냅샷 — 현재 시각, 장치 현재 상태, 최근 이벤트 기록. P3 LLM 에 주는 컨텍스트의 원재료.

상태: 검증됨 — tests/test_p3_local_llm.py
실제 서빙에서는 HA(현재 상태 + history API)로, 평가에서는 eval/p3/fixtures.yaml 로 만든다.
LLM 에 DB 전체를 주지 않는다: 카탈로그 장치만, 최근 이벤트만 (max_events).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class Event:
    time: datetime
    entity_id: str
    old: str
    new: str


@dataclass
class HouseContext:
    now: datetime
    states: dict[str, str | None]
    events: list[Event] = field(default_factory=list)

    def recent(self, max_events: int) -> list[Event]:
        return sorted(self.events, key=lambda e: e.time)[-max_events:]

    @classmethod
    def from_fixture(cls, fx: dict) -> "HouseContext":
        events = [Event(datetime.fromisoformat(e["at"]), e["entity_id"], str(e["from"]), str(e["to"]))
                  for e in fx.get("events") or []]
        states = {k: (None if v is None else str(v)) for k, v in fx["states"].items()}
        return cls(datetime.fromisoformat(fx["now"]), states, events)
