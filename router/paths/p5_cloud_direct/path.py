"""P5 CLOUD_DIRECT — 규칙 경로와 캐시가 처리하지 못한 발화를 클라우드 LLM 이 처리하는 경로 (장치 제어 포함).

상태: 검증됨 (가짜 LLM) — tests/test_p5_cloud_direct.py, tests/test_cache.py
흐름: 주제 분류 → (API 로 못 받는 외부 정보면 고정 문구로 끝) → (날씨·미세먼지·주가면) 캐시된 외부 사실 → 장치 목록 + 공유 가능한 집 상태 → LLM(JSON 스키마) → 게이트
2026-11-10 면담 반영: 로컬 SLM(P3) 대신 처음 보는 입력은 모두 여기로 온다. 성공한 제어·조회는 Assistant 가 캐시에 저장한다.
클라우드로 보내는 것: 장치 이름·ID·가능한 서비스, cloud_shareable_kinds 장치의 현재 상태. 재실 센서 상태와 기록은 보내지 않는다.
웹 검색 모드는 뺐다 (웹 검색 결과의 근거·품질을 통제하기 어려움).
"""
from __future__ import annotations

from typing import Callable

from router.common.validator import Validator
from router.context.store import ContextStore
from router.core.catalog import Device
from router.core.clock import ko_datetime, now
from router.core.errors import CloudDown, CloudError, CloudUnreachable, PathRejected
from router.core.trace import Trace
from router.core.types import PathId, Utterance
from router.external.store import ExternalInfoStore
from router.llm.base import LocalLLM
from router.paths.p5_cloud_direct.context import device_list_text, facts_text, home_text
from router.common.llm_schema import build_llm_schema
from router.common.policy import Policy
from router.core.catalog import Catalog
from router.common.safety import safety_tag
from router.paths.p5_cloud_direct.gate import gate
from router.llm.openrouter import usage_note
from router.paths.p5_cloud_direct.prompt import build_messages
from router.paths.p5_cloud_direct.topics import api_topics_in, stock_topics_in, unsupported
from router.schemas import Handoff, Intent
from router.schemas import RouteOutput


class CloudDirectPath:
    path_id = PathId.P5

    def __init__(self, api_topics: dict[str, list[str]], store: ExternalInfoStore, home: ContextStore,
                 devices: list[Device], llm: Callable[[], LocalLLM], validator: Validator,
                 catalog: Catalog, policy: Policy, ext_cfg: dict | None = None):
        self._api_topics, self._store, self._home, self._devices = api_topics, store, home, devices
        self._llm, self._validator = llm, validator
        self._device_list = device_list_text(catalog, policy)
        self._schema = build_llm_schema(catalog, policy)
        self._cfg = ext_cfg or {}

    def _context(self, topics: list[str]) -> str:
        # 지금 날짜·시각은 늘 넣는다 (2026-11-30 생활 질문 점검: "오늘 무슨 요일이야?"에 '2026년 8월 21일 금요일'이라고 지어냄)
        parts = [f"[지금] {ko_datetime(now())}", self._device_list, home_text(self._devices, self._home.current_states(self._devices))]
        if topics:
            parts.insert(1, facts_text(self._store.get(topics, now()), now()))
        return "\n\n".join(parts)

    def run(self, utt: Utterance, trace: Trace) -> RouteOutput:
        with trace.stage("p5.topics") as rec:
            text = utt.request.text
            topics = api_topics_in(text, self._api_topics) + stock_topics_in(text, self._cfg)
            if not topics and unsupported(text, self._cfg):
                rec.note = "unsupported"
                return RouteOutput(handoff=Handoff.NONE, intent=Intent.ANSWER,
                                   speech=self._cfg.get("unsupported_reply") or "그 정보는 지금 확인할 수 없어요.")
            rec.note = ",".join(topics) or "general"
        with trace.stage("p5.context"):
            context = self._context(topics)
        with trace.stage("p5.llm") as rec:
            try:
                llm = self._llm()
                raw = llm.chat_json(build_messages(utt.request.text, context), self._schema)
            except CloudUnreachable as e:
                raise CloudDown(f"클라우드 LLM 연결 끊김: {e}") from e
            except CloudError as e:
                raise PathRejected(f"클라우드 LLM 실패: {e}") from e
            rec.note = usage_note(llm)
        with trace.stage("p5.gate") as rec:
            out = gate(raw, self._validator)
            rec.note = out.intent + safety_tag(out.speech)  # 2차 민감 주제 거부(:sensitive)·상담 안내(:help) 표시
        return out
