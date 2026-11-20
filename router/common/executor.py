"""실행기 — 검증을 통과한 RouteOutput 을 HA 호출로 옮긴다.

상태: 검증됨 — tests/test_common.py, tests/test_live_ha.py
호출이 실패해도 멈추지 않고 결과(ActionResult/QueryResult)에 오류를 담아 돌려준다.
QueryResult.value: attribute 를 지정했으면 그 값, 아니면 state.
제어 전에 상태를 읽어 HA 가 'unavailable'(플러그 빠짐 등)이라고 하면 호출하지 않고 UNAVAILABLE 오류로 남긴다.
HA 는 연결 안 된 장치에도 서비스 호출을 받아 주기 때문에, 이 확인이 없으면 "켰어요"라고 거짓으로 답하게 된다.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from router.core.errors import HAError
from router.ha.client import HAClient
from router.schemas import Action, Query, RouteOutput

UNAVAILABLE = "연결 안 됨"


@dataclass
class ActionResult:
    action: Action
    error: str | None = None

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


class Executor:
    def __init__(self, ha: HAClient):
        self._ha = ha

    def _run_action(self, a: Action) -> ActionResult:
        domain, service = a.service.split(".", 1)
        try:
            if self._ha.get_state(a.entity_id).get("state") == "unavailable":
                return ActionResult(a, error=UNAVAILABLE)
        except HAError:
            pass  # 상태를 못 읽어도 호출은 해 본다 (호출이 실패하면 거기서 오류가 남는다)
        try:
            self._ha.call_service(domain, service, {"entity_id": a.entity_id, **a.data.to_ha()})
            return ActionResult(a)
        except HAError as e:
            return ActionResult(a, error=str(e))

    def _run_query(self, q: Query) -> QueryResult:
        try:
            st = self._ha.get_state(q.entity_id)
            return QueryResult(q, st.get("state"), st.get("attributes") or {})
        except HAError as e:
            return QueryResult(q, error=str(e))

    def execute(self, out: RouteOutput) -> ExecutionReport:
        return ExecutionReport([self._run_action(a) for a in out.actions],
                               [self._run_query(q) for q in out.queries])
