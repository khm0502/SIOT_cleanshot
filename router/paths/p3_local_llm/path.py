"""P3 LOCAL_LLM — 로컬 SLM 이 집 컨텍스트를 보고 RouteOutput 을 만드는 경로.

상태: 검증됨 (가짜 LLM) — tests/test_p3_local_llm.py. 실제 모델 품질은 eval/p3 기준선 참조
흐름: 집 상황 스냅샷 → 관련 기록 고르기(규칙, event_select) → 컨텍스트 텍스트 → 프롬프트 → SLM(JSON 강제) → 게이트
게이트 탈락(형식 오류, 없는 장치, handoff)은 PathRejected — 캐스케이드에서는 클라우드 경로로.
"""
from __future__ import annotations

from typing import Callable

from router.common.policy import Policy
from router.common.validator import Validator
from router.context.house import HouseContext
from router.core.catalog import Catalog
from router.core.errors import PathRejected
from router.core.trace import Trace
from router.core.types import PathId, Utterance
from router.llm.base import LocalLLM
from router.nlu.lexicon import Lexicon
from router.paths.p3_local_llm.context_text import render
from router.paths.p3_local_llm.event_select import select
from router.common.llm_gate import gate
from router.common.llm_schema import build_llm_schema
from router.paths.p3_local_llm.prompt import build_messages
from router.schemas import RouteOutput


class LocalLLMPath:
    path_id = PathId.P3

    def __init__(self, llm: LocalLLM, house: Callable[[], HouseContext], catalog: Catalog, policy: Policy,
                 lexicon: Lexicon | None = None):
        self._llm = llm
        self._house = house
        self._catalog = catalog
        self._policy = policy
        self._lexicon = lexicon  # 없으면 기록을 고르지 않음 (집 전체 최근 기록)
        self._validator = Validator(catalog, policy)
        self._schema = build_llm_schema(catalog, policy)

    def run(self, utt: Utterance, trace: Trace) -> RouteOutput:
        with trace.stage("p3.context"):
            focus = select(utt.request.text, self._lexicon, self._catalog) if self._lexicon else None
            ctx_text = render(self._house(), self._catalog, self._policy, focus)
        with trace.stage("p3.generate"):
            raw = self._llm.chat_json(build_messages(ctx_text, utt.request.text), self._schema)
        with trace.stage("p3.gate"):
            result = gate(raw, self._validator)
        if not result.passed:
            raise PathRejected("SLM 게이트 탈락: " + "; ".join(result.reasons))
        return result.output
