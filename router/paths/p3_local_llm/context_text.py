"""HouseContext → LLM 에 넣을 컨텍스트 텍스트 (장치 표 + 현재 상태 + 이벤트 기록).

상태: 검증됨 — tests/test_p3_local_llm.py
장치마다 entity_id, 이름, 현재 상태, 쓸 수 있는 서비스를 적는다. 모델이 목록 밖의 entity_id 를 지어내지 않게 하려는 것.
시각은 '11월 6일 오전 8시 55분' 같은 한국어 표기로 준다 (응답에 그대로 옮겨 쓰기 쉽게).
기록은 focus(event_select.select 결과)가 있으면 질문과 관련된 장치의 것만 넣고, 머리말에 어떤 장치만 골랐는지 적는다
(모델이 '다른 장치는 기록이 없다'고 오해하지 않게). focus 가 없으면 집 전체 최근 기록.
"""
from __future__ import annotations

from router.common.policy import Policy
from router.context.house import HouseContext
from router.context.labels import state_label
from router.core.catalog import Catalog
from router.core.clock import ko_time
from router.paths.p3_local_llm.event_select import EventFocus

MAX_EVENTS = 40


def _services(device, policy: Policy) -> str:
    acts = sorted(policy.allowed_actions.get(device.kind, ()))
    return ", ".join(f"{device.domain}.{a}" for a in acts) or "없음 (조회만 가능)"


def render(ctx: HouseContext, catalog: Catalog, policy: Policy, focus: EventFocus | None = None) -> str:
    lines = [f"현재 시각: {ko_time(ctx.now)}", "", "[장치 목록]"]
    for d in catalog:
        lines.append(f"- {d.entity_id} | {d.name} | 현재: {state_label(d.kind, ctx.states.get(d.entity_id))}"
                     f" | 가능한 서비스: {_services(d, policy)}")
    if focus is None:
        lines += ["", "[최근 기록] (오래된 순)"]
        events = ctx.recent(MAX_EVENTS)
    else:
        lines += ["", f"[최근 기록] (오래된 순, 질문과 관련된 장치만: {', '.join(focus.names) or '없음'})"]
        events = [e for e in ctx.recent(len(ctx.events)) if e.entity_id in focus.entity_ids][-MAX_EVENTS:]
    for e in events:
        d = catalog.get(e.entity_id)
        if d:
            lines.append(f"- {ko_time(e.time)} {d.name}: {state_label(d.kind, e.old)} → {state_label(d.kind, e.new)}")
    if not events:
        lines.append("- 기록 없음")
    return "\n".join(lines)
