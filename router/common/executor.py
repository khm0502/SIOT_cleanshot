"""실행기 — 검증을 통과한 RouteOutput 을 HA 호출로 옮긴다.

상태: 검증됨 — tests/test_common.py, tests/test_live_ha.py
호출이 실패해도 멈추지 않고 결과(ActionResult/QueryResult)에 오류를 담아 돌려준다.
QueryResult.value: attribute 를 지정했으면 그 값, 아니면 state.
제어 전에 상태를 읽어 HA 가 'unavailable'(플러그 빠짐 등)이라고 하면 호출하지 않고 UNAVAILABLE 오류로 남긴다.
HA 는 연결 안 된 장치에도 서비스 호출을 받아 주기 때문에, 이 확인이 없으면 "켰어요"라고 거짓으로 답하게 된다.
동시 실행 (2026-11-23): 장치가 여럿이면 장치별 호출(상태 확인 → 서비스 호출)을 동시에 보낸다. 전에는 하나씩 차례로 불러
"켜져 있는 거 다 꺼줘"처럼 장치가 셋이면 HA 왕복이 여섯 번 줄을 섰다(운영 로그 실행 단계 p90 154 ms).
같은 장치에 대한 동작은 순서가 중요할 수 있어(켜기 → 밝기) 그 장치 안에서는 원래 순서대로 부른다. 결과 순서도 원래 순서 그대로다.
기본 밝기 (2026-11-30): 밝기를 말하지 않은 조명 켜기는 100% 로 켠다 (service_data).
이미 그 상태 (2026-12-02): 호출 전에 읽은 상태가 이미 목표 상태면 ActionResult.already 를 켠다 → 응답이 "거실 불은 이미 켜져 있어요."
  호출은 그대로 보낸다 — HA 가 아는 상태가 실제와 어긋났을 때(벽 스위치 등) 다시 말하면 동작해야 하고, 켜진 조명도 밝기는 100% 로 맞춘다.
  조명 켜기는 밝기까지 목표와 같을 때만 '이미'다 (어둡게 켜져 있던 불을 100% 로 올렸으면 '켰어요').
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Callable, TypeVar

from router.core.errors import HAError
from router.ha.client import HAClient
from router.schemas import Action, Query, RouteOutput

UNAVAILABLE = "연결 안 됨"
T, R = TypeVar("T"), TypeVar("R")


def _per_entity(items: list[T], run: Callable[[T], R]) -> list[R]:
    """entity_id 가 다른 항목은 동시에, 같은 항목은 차례로 실행한다. 결과는 입력 순서대로."""
    groups: dict[str, list[int]] = {}
    for i, it in enumerate(items):
        groups.setdefault(it.entity_id, []).append(i)
    if len(groups) <= 1:
        return [run(it) for it in items]
    out: list = [None] * len(items)

    def run_group(idx: list[int]) -> None:
        for i in idx:
            out[i] = run(items[i])
    with ThreadPoolExecutor(max_workers=min(8, len(groups))) as pool:
        list(pool.map(run_group, groups.values()))
    return out


@dataclass
class ActionResult:
    action: Action
    error: str | None = None
    already: bool = False  # 호출 전에 이미 목표 상태였음 (응답만 바뀐다, 호출은 했음)

    @property
    def ok(self) -> bool:
        return self.error is None


@dataclass
class QueryResult:
    query: Query
    state: str | None = None
    attributes: dict = field(default_factory=dict)
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None

    @property
    def value(self) -> str | None:
        if not self.query.attribute:
            return self.state
        v = self.attributes.get(self.query.attribute)
        return None if v is None else str(v)


@dataclass
class ExecutionReport:
    actions: list[ActionResult] = field(default_factory=list)
    queries: list[QueryResult] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return all(r.ok for r in [*self.actions, *self.queries])


DEFAULT_BRIGHTNESS = 100
_TARGET = {"turn_off": {"off"}, "open_cover": {"open"}, "close_cover": {"closed"}}
_NOT_ON = {"off", "unavailable", "unknown", None}


def service_data(a: Action) -> dict:
    """HA 에 넘길 값. 밝기를 말하지 않은 조명 켜기는 100% 로 켠다 —
    전구가 마지막 밝기를 기억해서, 낮춰 둔 적이 있으면 1% 로 켜졌다 (2026-11-28 현장 시험)."""
    data = a.data.to_ha()
    if a.entity_id.startswith("light.") and a.service.endswith(".turn_on") and "brightness_pct" not in data:
        data["brightness_pct"] = DEFAULT_BRIGHTNESS
    return data


def already_in_target(a: Action, st: dict) -> bool:
    """호출 전 상태 st 가 이미 이 동작의 목표 상태인지. 모르면 False."""
    service = a.service.split(".", 1)[1]
    state = st.get("state")
    if service == "turn_on":
        if state in _NOT_ON:  # 냉난방기는 켜지면 heat/cool 등 → off 가 아니면 켜진 것
            return False
        if a.entity_id.startswith("light."):
            want = service_data(a).get("brightness_pct")
            b = (st.get("attributes") or {}).get("brightness")
            if want is not None and b is not None and round(int(b) * 100 / 255) != int(want):
                return False
        return True
    return state in _TARGET.get(service, ())


class Executor:
    def __init__(self, ha: HAClient):
        self._ha = ha

    def _run_action(self, a: Action) -> ActionResult:
        domain, service = a.service.split(".", 1)
        already = False
        try:
            st = self._ha.get_state(a.entity_id) or {}
            if st.get("state") == "unavailable":
                return ActionResult(a, error=UNAVAILABLE)
            already = already_in_target(a, st)
        except HAError:
            pass  # 상태를 못 읽어도 호출은 해 본다 (호출이 실패하면 거기서 오류가 남는다)
        try:
            self._ha.call_service(domain, service, {"entity_id": a.entity_id, **service_data(a)})
            return ActionResult(a, already=already)
        except HAError as e:
            return ActionResult(a, error=str(e))

    def _run_query(self, q: Query) -> QueryResult:
        try:
            st = self._ha.get_state(q.entity_id)
            return QueryResult(q, st.get("state"), st.get("attributes") or {})
        except HAError as e:
            return QueryResult(q, error=str(e))

    def execute(self, out: RouteOutput) -> ExecutionReport:
        return ExecutionReport(_per_entity(list(out.actions), self._run_action),
                               _per_entity(list(out.queries), self._run_query))
