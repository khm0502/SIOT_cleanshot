"""경로 간에 주고받는 기본 타입: 경로 번호, 요청, 정규화된 발화, 응답.

상태: 검증됨 — tests/test_p1_local_direct.py
PathId: P1 LOCAL_DIRECT, P2 LOCAL_CONTEXT, P3 LOCAL_LLM, P4 CLOUD_PRIVACY, P5 CLOUD_DIRECT (Agent.md §5)
Request.device_id 는 발화한 위성 기기 — P2 이후 방 추정에 쓴다.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from router.core.trace import Trace
    from router.schemas import RouteOutput


class PathId(str, Enum):
    P1 = "P1"
    P2 = "P2"
    P3 = "P3"
    P4 = "P4"
    P5 = "P5"
    CACHE = "CACHE"  # 검증된 클라우드 결과 재사용 (router/cache)


@dataclass(frozen=True)
class Request:
    text: str
    conversation_id: str | None = None
    device_id: str | None = None


@dataclass(frozen=True)
class Utterance:
    request: Request
    text: str


@dataclass
class Response:
    speech: str
    ok: bool
    path: PathId | None = None
    continue_conversation: bool = False
    output: "RouteOutput | None" = None
    error: str | None = None
    trace: "Trace | None" = field(default=None, repr=False)
