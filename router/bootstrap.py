"""설정 파일을 읽어 Assistant 를 조립한다. 부품 교체(라우터, HA 클라이언트, 경로 추가)는 여기서만 한다.

상태: 검증됨 — tests/conftest.py, tests/test_live_ha.py, tests/test_p5_cloud_direct.py (overrides)
ha 를 안 주면 .env 의 토큰으로 실제 HA 에 붙는다. router 를 안 주면 규칙 캐스케이드 라우터(router/routing/cascade.py). P3(로컬 SLM)는 운영에서 뺐다 (2026-11-10 면담, router/routing/cascade.py).
구현된 경로: P1, P2, 캐시(router/cache, P5 결과 재사용), P4, P5 (P1·P2 는 STT 보정 감싸개 router/paths/stt_fixing.py 로 감싼다) (P4·P5 는 모델을 주입하거나 .env 에 OpenRouter 키·모델이 있어야 실제 응답)
요청 로그는 항상 남긴다 (SIOT_LOG_DIR, 기본 data/logs).
overrides: 경로를 통째로 바꿔 끼운다 (테스트에서 가짜 LLM·가짜 외부 API 로 만든 경로를 넣을 때).
"""
from __future__ import annotations

from router.app import Assistant
from router.common.executor import Executor
from router.common.policy import Policy
from router.common.responder import Responder
from router.common.validator import Validator
from router.config import CONFIG_DIR, Settings
from router.context.store import ContextStore
from router.core.catalog import Catalog
from router.core.request_log import RequestLogger
from router.core.types import PathId
from router.ha.client import HAClient, HttpHAClient
from router.nlu.lexicon import Lexicon
from router.paths.p1_local_direct.path import LocalDirectPath
from router.paths.p2_local_context.path import LocalContextPath
from router.paths.p4_cloud_privacy.factory import build_p4
from router.paths.p5_cloud_direct.factory import build_p5
from router.paths.base import DataPath
from router.paths.stt_fixing import SttFixingPath
from router.nlu.stt_fix import SttFixer
from router.routing.sensitive import SensitiveFilter
from router.cache.path import CachePath
from router.cache.store import RouteCache
from router.llm.base import LocalLLM
from router.routing.base import Router
from router.dialog.followup import FollowUpHandler
from router.dialog.pending import PendingStore
from router.routing.cascade import CascadeRouter


def build_assistant(ha: HAClient | None = None, router: Router | None = None,
                    vlm: LocalLLM | None = None, overrides: dict[PathId, DataPath] | None = None) -> Assistant:
    catalog = Catalog.from_yaml(CONFIG_DIR / "devices.yaml")
    lexicon = Lexicon.from_yaml(CONFIG_DIR / "lexicon_ko.yaml")
    policy = Policy.from_yaml(CONFIG_DIR / "policy.yaml")
    s = Settings.load()
    if ha is None:
        ha = HttpHAClient(s.ha_url, s.ha_token)
    router = router or CascadeRouter.from_yaml(CONFIG_DIR / "routing.yaml")
    fixer = SttFixer.from_lexicon(lexicon)
    cache = RouteCache(s.cache_file, catalog, lexicon)
    paths = {
        PathId.CACHE: CachePath(cache),
        PathId.P1: SttFixingPath(LocalDirectPath(lexicon, catalog, policy), fixer),
        PathId.P2: SttFixingPath(LocalContextPath(lexicon, catalog, policy, ContextStore(ha)), fixer),
        PathId.P4: build_p4(lexicon, catalog, policy, s, vlm),
        PathId.P5: build_p5(catalog, policy, s, ContextStore(ha)),
    } | (overrides or {})
    return Assistant(router, paths, Validator(catalog, policy), Executor(ha), Responder(catalog),
                     RequestLogger(s.log_dir), FollowUpHandler(PendingStore(), lexicon, catalog),
                     SensitiveFilter.from_yaml(CONFIG_DIR / "routing.yaml"), cache, lexicon.correction, lexicon, catalog)
