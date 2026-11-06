"""라우터 인터페이스 — 발화를 보고 시도할 데이터 경로를 순서대로 돌려준다. 하나도 없으면 빈 목록.

상태: 인터페이스 (구현: router/routing/cascade.py 기본, router/routing/oracle.py 평가용)
Assistant 는 앞에서부터 실행하고, 경로가 거절(PathRejected)하면 다음 경로로 넘긴다. 등록되지 않은 경로는 건너뛴다.
"""
from __future__ import annotations

from typing import Protocol

from router.core.types import PathId, Utterance


class Router(Protocol):
    def route(self, utt: Utterance) -> list[PathId]: ...
