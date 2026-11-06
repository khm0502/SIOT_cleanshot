"""P2 출력 생성 — 선택된 장치에 동작을 적용하는 RouteOutput. 대상이 없으면 그 사실을 답한다.

상태: 검증됨 — tests/test_p2_local_context.py, tests/test_live_ha.py
대상 0개는 실패가 아니다 ('켜져 있는 거 꺼줘' 인데 다 꺼져 있음) → intent=answer 로 안내.
"""
from __future__ import annotations

from router.common.policy import Policy
from router.core.catalog import Device
from router.paths.p2_local_context.parser import ContextRequest
from router.paths.p2_local_context.resolver import wanted_state
from router.schemas import Action, Handoff, Intent, RouteOutput

_NONE_TEXT = {"on": "켜져 있는 장치가 없어요.", "off": "꺼져 있는 장치가 없어요.",
              "open": "열려 있는 장치가 없어요.", "closed": "닫혀 있는 장치가 없어요."}


def plan(req: ContextRequest, chosen: list[Device], policy: Policy) -> RouteOutput:
    if not chosen:
        return RouteOutput(handoff=Handoff.NONE, intent=Intent.ANSWER, speech=_NONE_TEXT[wanted_state(req)])
    actions = [Action(service=policy.service_for(d, req.action), entity_id=d.entity_id) for d in chosen]
    return RouteOutput(handoff=Handoff.NONE, intent=Intent.CONTROL, actions=actions)
