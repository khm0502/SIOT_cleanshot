"""STT 결과가 P1 처리 결과를 바꾸는지 — 텍스트 하나를 P1 경로에 넣어 RouteOutput(또는 거절 사유)을 돌려준다.

상태: 검증됨 — 2026-11-06 small-base vs small-prompt 비교 (eval/results/stt_small-*)
라우터를 거치지 않고 P1 경로만 직접 부른다 (이상적 라우터는 대본 문장만 알아서 받아쓴 텍스트를 라우팅하지 못한다).
"""
from __future__ import annotations

from functools import lru_cache

from router.common.policy import Policy
from router.config import CONFIG_DIR
from router.core.catalog import Catalog
from router.core.errors import PathRejected
from router.core.trace import Trace
from router.core.types import Request, Utterance
from router.nlu.lexicon import Lexicon
from router.nlu.normalize import normalize
from router.paths.p1_local_direct.path import LocalDirectPath


@lru_cache(maxsize=1)
def _path() -> LocalDirectPath:
    return LocalDirectPath(Lexicon.from_yaml(CONFIG_DIR / "lexicon_ko.yaml"),
                           Catalog.from_yaml(CONFIG_DIR / "devices.yaml"), Policy.from_yaml(CONFIG_DIR / "policy.yaml"))


def p1_result(text: str) -> dict | str:
    try:
        return _path().run(Utterance(Request(text), normalize(text)), Trace()).model_dump(exclude_defaults=True)
    except PathRejected as e:
        return "거절: " + e.reason
