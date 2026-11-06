"""STT 결과가 P1 처리 결과를 바꾸는지 — 텍스트 하나를 P1 경로에 넣어 RouteOutput(또는 거절 사유)을 돌려준다.

상태: 검증됨 — 2026-11-06 small-base vs small-prompt 비교 (eval/results/stt_small-*)
fix=True 면 STT 보정 감싸개(router/paths/stt_fixing.py)를 씌운 P1 — 실제 bootstrap 과 같은 구성.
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
from router.nlu.stt_fix import SttFixer
from router.paths.p1_local_direct.path import LocalDirectPath
from router.paths.stt_fixing import SttFixingPath


@lru_cache(maxsize=2)
def _path(fix: bool):
    lex = Lexicon.from_yaml(CONFIG_DIR / "lexicon_ko.yaml")
    p1 = LocalDirectPath(lex, Catalog.from_yaml(CONFIG_DIR / "devices.yaml"), Policy.from_yaml(CONFIG_DIR / "policy.yaml"))
    return SttFixingPath(p1, SttFixer.from_lexicon(lex)) if fix else p1


def p1_result(text: str, fix: bool = False) -> dict | str:
    try:
        return _path(fix).run(Utterance(Request(text), normalize(text)), Trace()).model_dump(exclude_defaults=True)
    except PathRejected as e:
        return "거절: " + e.reason
