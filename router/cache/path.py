"""캐시 경로 — 규칙 경로(P1·P2) 다음, 클라우드(P4·P5) 앞에서 캐시를 찾는다. 있으면 저장된 실행 계획을, 없으면 거절(→ 다음 경로).

상태: 검증됨 — tests/test_cache.py
캐시 적중은 클라우드를 부르지 않으므로 규칙 경로와 같은 수준(ms)으로 끝난다. 검증·실행·응답은 다른 경로와 같은 공통 꼬리를 거친다.
"""
from __future__ import annotations

from router.cache.store import RouteCache
from router.core.errors import PathRejected
from router.core.trace import Trace
from router.core.types import PathId, Utterance
from router.schemas import RouteOutput


class CachePath:
    path_id = PathId.CACHE

    def __init__(self, cache: RouteCache):
        self._cache = cache

    def run(self, utt: Utterance, trace: Trace) -> RouteOutput:
        with trace.stage("cache.lookup") as rec:
            out = self._cache.get(utt.text)
            rec.note = ("hit" + (f" (받아쓰기 변형 ← {self._cache.last_variant})" if self._cache.last_variant else "")) if out else "miss"
        if out is None:
            raise PathRejected("캐시에 없음")
        return out
