"""P2 LOCAL_CONTEXT — 대상을 발화가 아니라 현재 상태로 확정하는 경로.

상태: 검증됨 — tests/test_p2_local_context.py, tests/test_live_ha.py
흐름: 발화 해석 → 동작 가능한 후보 → Context Store 상태 조회 → 상태로 선택 → RouteOutput
대표 시나리오: '켜져 있는 거 다 꺼줘' (Agent.md §5)
"""
from __future__ import annotations

from router.common.policy import Policy
from router.context.store import ContextStore
from router.core.catalog import Catalog
from router.core.errors import PathRejected
from router.core.trace import Trace
from router.core.types import PathId, Utterance
from router.nlu.lexicon import Lexicon
from router.paths.p2_local_context.parser import parse_context
from router.paths.p2_local_context.planner import plan
from router.paths.p2_local_context.resolver import ambiguous, candidates, select
from router.schemas import RouteOutput


class LocalContextPath:
    path_id = PathId.P2

    def __init__(self, lexicon: Lexicon, catalog: Catalog, policy: Policy, store: ContextStore):
        self._lex = lexicon
        self._catalog = catalog
        self._policy = policy
        self._store = store

    def run(self, utt: Utterance, trace: Trace) -> RouteOutput:
        with trace.stage("p2.parse"):
            req = parse_context(utt.text, self._lex)
        with trace.stage("p2.candidates"):
            devices = candidates(req, self._catalog, self._policy)
        with trace.stage("p2.context"):
            states = self._store.current_states(devices)
        with trace.stage("p2.resolve"):
            chosen = select(req, devices, states)
        if req.bare and req.area and not chosen:
            # 위치만 있고 장치가 없는 명령에 맞는 장치가 없으면 단정하지 않고 클라우드로 (2026-12-01 현장 시험:
            # '난방 좀 틀어줘'가 '안방 좀 틀어줘'로 받아써져 "꺼져 있는 장치가 없어요" 라고 답함)
            raise PathRejected("위치만 있는 명령에 맞는 장치 없음")
        with trace.stage("p2.plan"):
            return plan(req, chosen, self._policy, ask=ambiguous(req, chosen))
