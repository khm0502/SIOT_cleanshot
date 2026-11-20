"""P5 경로 조립 — 외부 정보 캐시, 공유 가능한 장치, 클라우드 LLM 을 묶는다.

상태: 검증됨 — tests/test_p5_cloud_direct.py
LLM 은 첫 호출 때 만든다 → 키·모델이 없어도 다른 경로는 정상, P5 만 'LLM 실패'로 거절된다.
웹 검색 모드(웹 플러그인)는 2026-11-10 뺐다 — 모든 요청이 일반 모델 하나를 쓴다.
테스트에서는 llm, get(외부 API), cache 를 주입한다.
"""
from __future__ import annotations

from pathlib import Path

from router.common.policy import Policy
from router.common.validator import Validator
from router.config import Settings
from router.context.store import ContextStore
from router.core.catalog import Catalog
from router.external.factory import CACHE, build_store, load_external_config
from router.external.providers.base import GetJson
from router.llm.base import LocalLLM
from router.llm.openrouter import OpenRouterLLM
from router.paths.p5_cloud_direct.context import shareable_devices
from router.paths.p5_cloud_direct.path import CloudDirectPath

def _llm_picker(settings: Settings, llm: LocalLLM | None):
    made: list[LocalLLM] = [llm] if llm else []

    def pick() -> LocalLLM:
        if not made:
            made.append(OpenRouterLLM(settings.openrouter_key, settings.openrouter_model,
                                      reasoning_effort=settings.openrouter_reasoning))
        return made[0]
    return pick


def build_p5(catalog: Catalog, policy: Policy, settings: Settings, home: ContextStore,
             llm: LocalLLM | None = None,
             get: GetJson | None = None, cache: Path = CACHE) -> CloudDirectPath:
    cfg = load_external_config()
    return CloudDirectPath(cfg["api_topics"], build_store(settings, get, cache), home,
                           shareable_devices(catalog, cfg["cloud_shareable_kinds"]),
                           _llm_picker(settings, llm), Validator(catalog, policy), catalog, policy, cfg)
