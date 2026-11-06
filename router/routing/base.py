"""라우터 인터페이스 — 발화를 보고 데이터 경로를 정한다. 정하지 못하면 None.

상태: 인터페이스 (구현: router/routing/oracle.py)
"""
from __future__ import annotations

from typing import Protocol

from router.core.types import PathId, Utterance


class Router(Protocol):
    def route(self, utt: Utterance) -> PathId | None: ...
