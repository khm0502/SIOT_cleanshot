"""보류 동작 저장소 — 확인 질문을 보낸 대화(conversation_id)별로 '응' 하면 실행할 동작을 잠시 들고 있는다.

상태: 검증됨 — tests/test_dialog.py
TTL 30초(가안, Agent.md §6.5): 지나면 없는 것으로 본다. 꺼내면(pop) 지운다 — 답이 무엇이든 한 번만 쓴다.
action: P2 처럼 동작 종류를 아는 경우 그 키('turn_off'), 모르면 None (사용자가 같은 동사로 답하면 긍정으로 본다).
save_text: 확인 뒤 캐시에 저장할 원래 발화 (2026-11-20). 규칙 사전에 없는 동사로 클라우드가 만든 제어만 해당 — 되묻기·장치 불일치 확인은 None.
메모리에만 둔다 (Router 재시작 시 사라짐 — 30초짜리라 문제없음).
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

from router.core.types import PathId
from router.schemas import Action

TTL_S = 30.0


@dataclass(frozen=True)
class Pending:
    actions: tuple[Action, ...]
    path: PathId | None
    action: str | None
    expires: float
    save_text: str | None = None
    question: str | None = None  # 동작 없이 질문만 한 경우 (2026-12-02): 그 질문과
    asked: str | None = None     # 질문을 부른 사용자 발화 — 대답과 묶어 P5 로 다시 보낸다 (router/dialog/followup.py)


class PendingStore:
    def __init__(self, ttl: float = TTL_S, clock: Callable[[], float] = time.monotonic):
        self._ttl, self._clock = ttl, clock
        self._items: dict[str, Pending] = {}

    def put(self, conv_id: str, actions: list[Action], path: PathId | None, action: str | None = None,
            save_text: str | None = None, question: str | None = None, asked: str | None = None) -> None:
        self._items[conv_id] = Pending(tuple(actions), path, action, self._clock() + self._ttl, save_text, question, asked)

    def pop(self, conv_id: str) -> Pending | None:
        p = self._items.pop(conv_id, None)
        return p if p and p.expires > self._clock() else None
