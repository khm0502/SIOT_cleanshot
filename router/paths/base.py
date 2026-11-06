"""데이터 경로 인터페이스.

상태: 인터페이스 (구현: P1 router/paths/p1_local_direct/)
각 경로는 발화 → RouteOutput 까지만 책임진다. 검증·실행·응답은 공통 꼬리(router/app.py).
처리할 수 없으면 PathRejected 를 던진다.
"""
from __future__ import annotations

from typing import Protocol

from router.core.trace import Trace
from router.core.types import PathId, Utterance
from router.schemas import RouteOutput


class DataPath(Protocol):
    path_id: PathId

    def run(self, utt: Utterance, trace: Trace) -> RouteOutput: ...
