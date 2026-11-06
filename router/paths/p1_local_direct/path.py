"""P1 LOCAL_DIRECT — 규칙 파서만으로 처리하는 경로.

상태: 검증됨 — tests/test_p1_local_direct.py (가짜 HA), tests/test_live_ha.py (실제 전구)
흐름: 복합 명령 분리 → 하위 명령별 슬롯 파싱 → 장치 확정 → RouteOutput
하위 명령 중 하나라도 실패하면 전체 거절 (all-or-nothing, Agent.md 결정 8).
"""
from __future__ import annotations

from router.common.policy import Policy
from router.core.catalog import Catalog
from router.core.errors import PathRejected
from router.core.trace import Trace
from router.core.types import PathId, Utterance
from router.nlu.compound import split_compound
from router.nlu.lexicon import Lexicon
from router.nlu.slot_parser import parse_slots
from router.paths.p1_local_direct.planner import Command, plan
from router.paths.p1_local_direct.resolver import resolve_unique
from router.schemas import RouteOutput


class LocalDirectPath:
    path_id = PathId.P1

    def __init__(self, lexicon: Lexicon, catalog: Catalog, policy: Policy):
        self._lex = lexicon
        self._catalog = catalog
        self._policy = policy

    def _command(self, part: str) -> Command:
        parsed = parse_slots(part, self._lex)
        if not parsed.ok:
            raise PathRejected(f"'{part}': {parsed.reason}")
        return parsed.slots, resolve_unique(parsed.slots, self._catalog)

    def run(self, utt: Utterance, trace: Trace) -> RouteOutput:
        with trace.stage("p1.split"):
            parts = split_compound(utt.text, self._lex)
        with trace.stage("p1.parse"):
            commands = [self._command(p) for p in parts]
        with trace.stage("p1.plan"):
            return plan(commands, self._policy)
