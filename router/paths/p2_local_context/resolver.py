"""P2 대상 선택 — 후보 장치를 현재 상태로 거른다.

상태: 검증됨 — tests/test_p2_local_context.py, tests/test_live_ha.py
candidates: 정책상 그 동작이 가능한 장치 중 종류·위치가 맞는 것 (위치가 빈 장치는 집 전체 — P1 과 같은 규칙).
select:     원하는 상태 = 발화의 상태 조건, 없으면 동작에서 유추 (끄기 → 켜져 있는 것, 켜기 → 꺼져 있는 것).
            냉난방기 상태(heat/cool)는 labels.power 로 on 취급한다.
ambiguous:  여러 개가 남았는데 '전부'·상태 조건 둘 다 없으면('불 꺼줘') → 확인 질문 (planner, Agent.md §6.5).
            대상 없는 명령('꺼줘')은 후보가 하나여도 확인 질문 — 한마디로 장치를 움직이지 않는다.
"""
from __future__ import annotations

from router.common.policy import Policy
from router.context.labels import power
from router.core.catalog import Catalog, Device
from router.core.errors import PathRejected
from router.paths.p2_local_context.parser import ContextRequest

IMPLIED_STATE = {"turn_off": "on", "turn_on": "off", "close_cover": "open", "open_cover": "closed"}


def candidates(req: ContextRequest, catalog: Catalog, policy: Policy) -> list[Device]:
    found = [d for d in catalog
             if policy.service_for(d, req.action)
             and (req.kind is None or d.kind == req.kind)
             and (req.area is None or d.area in (req.area, None))]
    if not found:
        raise PathRejected("동작 가능한 장치 없음")
    return found


def wanted_state(req: ContextRequest) -> str:
    return req.state or IMPLIED_STATE[req.action]


def select(req: ContextRequest, devices: list[Device], states: dict[str, str | None]) -> list[Device]:
    return [d for d in devices if power(states.get(d.entity_id)) == wanted_state(req)]


def ambiguous(req: ContextRequest, chosen: list[Device]) -> bool:
    if req.bare:
        return bool(chosen)
    return len(chosen) > 1 and not (req.state or req.all_)
