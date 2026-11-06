"""P5 CLOUD_DIRECT — 집 밖 정보가 필요한 질문을 클라우드 LLM 으로 답하는 경로.

상태: 검증됨 (가짜 LLM) — tests/test_p5_cloud_direct.py. 실제 모델은 확정 후
흐름: 주제 분류 → (API 모드) 캐시된 사실 꺼내기 / (웹 모드) 사실 없이 → 공유 가능한 집 상태 추가 → LLM → 게이트
API 모드: 날씨·미세먼지처럼 자주 묻는 정보. 1시간 갱신 캐시(router/external/store.py)를 쓰고 웹 검색은 하지 않는다.
웹 모드: 드문 질문. 웹 검색 가능한 모델이 찾아서 답하고 출처를 남긴다.
출처·모드는 trace 의 p5.gate 기록(note)에 남긴다.
"""
from __future__ import annotations

from typing import Callable

from router.common.validator import Validator
from router.context.store import ContextStore
from router.core.catalog import Device
from router.core.clock import now
from router.core.errors import CloudError, PathRejected
from router.core.trace import Trace
from router.core.types import PathId, Utterance
from router.external.store import ExternalInfoStore
from router.llm.base import LocalLLM
from router.paths.p5_cloud_direct.context import facts_text, home_text
from router.paths.p5_cloud_direct.gate import gate
from router.paths.p5_cloud_direct.prompt import build_messages, schema
from router.paths.p5_cloud_direct.topics import api_topics_in
from router.schemas import RouteOutput


class CloudDirectPath:
    path_id = PathId.P5

    def __init__(self, api_topics: dict[str, list[str]], store: ExternalInfoStore, home: ContextStore,
                 devices: list[Device], llm: Callable[[bool], LocalLLM], validator: Validator):
        self._api_topics, self._store, self._home, self._devices = api_topics, store, home, devices
        self._llm, self._validator = llm, validator

    def _context(self, topics: list[str]) -> str:
        parts = [home_text(self._devices, self._home.current_states(self._devices))]
        if topics:
            parts.insert(0, facts_text(self._store.get(topics, now()), now()))
        return "\n\n".join(parts)

    def run(self, utt: Utterance, trace: Trace) -> RouteOutput:
        with trace.stage("p5.topics") as rec:
            topics = api_topics_in(utt.request.text, self._api_topics)
            web = not topics
            rec.note = "web" if web else ",".join(topics)
        with trace.stage("p5.context"):
            context = self._context(topics)
        with trace.stage("p5.llm"):
            try:
                raw = self._llm(web).chat_json(build_messages(utt.request.text, context, web), schema(web))
            except CloudError as e:
                raise PathRejected(f"클라우드 LLM 실패: {e}") from e
        with trace.stage("p5.gate") as rec:
            out, ans = gate(raw, web, self._validator)
            rec.note = "; ".join(s.url for s in ans.sources) or (ans.as_of or "")
        return out
