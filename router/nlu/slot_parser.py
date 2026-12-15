"""단일 명령 슬롯 파서 — 발화 하나에서 (모드, 장치 종류, 위치, 동작)을 뽑는다.

상태: 검증됨 — tests/test_nlu.py
판단 순서: 부정 표현 → 장치 종류 정확히 1개 → 위치 0~1개 → 조회 표현이면 QUERY
         → (제어일 때만) 미지원 값·예약 표현이면 거절 ('몇 퍼센트야?' 같은 조회는 막지 않는다) → 동작 정확히 1개.
물음표만으로 조회라고 보지 않는다 ('꺼 줄래?' 는 요청).
장치 하나로 확정하는 일은 하지 않는다 → 경로별 resolver.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from router.nlu.lexicon import Lexicon, contains_any, find_keys, strip_table


class Mode(str, Enum):
    CONTROL = "control"
    QUERY = "query"


@dataclass(frozen=True)
class Slots:
    mode: Mode
    kind: str
    area: str | None = None
    action: str | None = None


@dataclass(frozen=True)
class SlotParse:
    slots: Slots | None
    reason: str = ""

    @property
    def ok(self) -> bool:
        return self.slots is not None


def _fail(reason: str) -> SlotParse:
    return SlotParse(None, reason)


def parse_slots(text: str, lex: Lexicon) -> SlotParse:
    if contains_any(text, lex.negations):
        return _fail("부정 표현")
    if contains_any(text, lex.advice):
        return _fail("조언·허락 질문")
    if contains_any(text, lex.outside):
        return _fail("집 밖 정보 질문")
    kinds = find_keys(text, lex.kinds)
    if len(kinds) != 1:
        return _fail("장치 종류 없음" if not kinds else f"장치 종류 여러 개: {kinds}")

    areas = find_keys(text, lex.areas)
    if len(areas) > 1:
        return _fail(f"위치 여러 개: {areas}")
    area = areas[0] if areas else None

    if contains_any(text, lex.time_questions):
        return _fail("시간 질문")
    if find_keys(text, lex.state_filters) and find_keys(strip_table(text, lex.state_filters), lex.actions):
        # '환풍기 꺼져 있으면 켜줘'·'켜져 있는 불 꺼줘': 상태 조건 + 동작 → 지금 상태를 보는 P2 가 처리 (12/08 현장: P1 이 조회로만 답함)
        return _fail("상태 조건 명령")
    if contains_any(text, lex.query_markers):
        return SlotParse(Slots(Mode.QUERY, kinds[0], area))
    if contains_any(text, lex.unsupported):
        return _fail("아직 지원하지 않는 값·예약 표현")

    actions = find_keys(text, lex.actions)
    if len(actions) != 1:
        return _fail("동작 없음" if not actions else f"동작 여러 개: {actions}")
    return SlotParse(Slots(Mode.CONTROL, kinds[0], area, actions[0]))
