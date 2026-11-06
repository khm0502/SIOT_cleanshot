"""P5 경로 조립 — 외부 정보 캐시, 공유 가능한 장치, 클라우드 LLM(일반·웹 검색)을 묶는다.

상태: 검증됨 — tests/test_p5_cloud_direct.py
LLM 은 첫 호출 때 만든다 → 키·모델이 없어도 다른 경로는 정상, P5 만 'LLM 실패'로 거절된다.
웹 모드 모델: OPENROUTER_WEB_MODEL 이 있으면 그 모델, 없으면 일반 모델 + OpenRouter 웹 검색 플러그인.
테스트에서는 llm/web_llm, get(외부 API), cache 를 주입한다.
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

WEB_PLUGIN = {"plugins": [{"id": "web"}]}


def _llm_picker(settings: Settings, llm: LocalLLM | None, web_llm: LocalLLM | None):
    cache: dict[bool, LocalLLM] = {k: v for k, v in ((False, llm), (True, web_llm)) if v}

    def pick(web: bool) -> LocalLLM:
        if web not in cache:
            if web:
                model = settings.openrouter_web_model or settings.openrouter_model
                extra = None if settings.openrouter_web_model else WEB_PLUGIN
                cache[web] = OpenRouterLLM(settings.openrouter_key, model, extra=extra,
                                           reasoning_effort=settings.openrouter_reasoning)
            else:
                cache[web] = OpenRouterLLM(settings.openrouter_key, settings.openrouter_model,
                                           reasoning_effort=settings.openrouter_reasoning)
        return cache[web]
    return pick


def build_p5(catalog: Catalog, policy: Policy, settings: Settings, home: ContextStore,
             llm: LocalLLM | None = None, web_llm: LocalLLM | None = None,
             get: GetJson | None = None, cache: Path = CACHE) -> CloudDirectPath:
    cfg = load_external_config()
    return CloudDirectPath(cfg["api_topics"], build_store(settings, get, cache), home,
                           shareable_devices(catalog, cfg["cloud_shareable_kinds"]),
                           _llm_picker(settings, llm, web_llm), Validator(catalog, policy))
