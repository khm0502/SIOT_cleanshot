"""P1 출력 생성 — 확정된 (슬롯, 장치) 목록을 RouteOutput 으로 만든다.

상태: 검증됨 — tests/test_p1_local_direct.py
제어·조회가 섞인 복합 명령, 정책상 허용되지 않은 동작은 PathRejected.
"""
from __future__ import annotations

from router.common.policy import Policy
from router.core.catalog import Device
from router.core.errors import PathRejected
from router.nlu.slot_parser import Mode, Slots
from router.schemas import Action, Handoff, Intent, Query, RouteOutput

Command = tuple[Slots, Device]


def _action(slots: Slots, device: Device, policy: Policy) -> Action:
    service = policy.service_for(device, slots.action)
    if service is None:
        raise PathRejected(f"{device.name}에 허용되지 않은 동작: {slots.action}")
    return Action(service=service, entity_id=device.entity_id)


def plan(commands: list[Command], policy: Policy) -> RouteOutput:
    modes = {s.mode for s, _ in commands}
    if len(modes) != 1:
        raise PathRejected("제어와 조회가 섞인 복합 명령")
    if modes == {Mode.QUERY}:
        return RouteOutput(handoff=Handoff.NONE, intent=Intent.QUERY,
                           queries=[Query(entity_id=d.entity_id) for _, d in commands])
    return RouteOutput(handoff=Handoff.NONE, intent=Intent.CONTROL,
                       actions=[_action(s, d, policy) for s, d in commands])
