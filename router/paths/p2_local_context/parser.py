"""P2 발화 해석 — 동작 + 상태 조건 + (종류·위치) + '전부' 여부.

상태: 검증됨 — tests/test_p2_local_context.py, tests/test_live_ha.py
P1 과 달리 대상 장치가 발화에 없어도 된다. 대신 대상을 고를 단서(상태 조건 또는 장치 종류)는 있어야 한다.
상태 조건 표현('켜져 있는')을 먼저 지워야 동작('꺼')을 하나로 찾을 수 있다.
"""
from __future__ import annotations

from dataclasses import dataclass

from router.core.errors import PathRejected
from router.nlu.lexicon import Lexicon, contains_any, find_keys, has_token, strip_table


@dataclass(frozen=True)
class ContextRequest:
    action: str
    kind: str | None = None
    area: str | None = None
    state: str | None = None
    all_: bool = False


def _one_or_none(keys: list[str], what: str) -> str | None:
    if len(keys) > 1:
        raise PathRejected(f"{what} 여러 개: {keys}")
    return keys[0] if keys else None


def parse_context(text: str, lex: Lexicon) -> ContextRequest:
    if contains_any(text, lex.negations):
        raise PathRejected("부정 표현")
    if contains_any(text, lex.advice):
        raise PathRejected("조언·허락 질문")
    if contains_any(text, [*lex.unsupported, *lex.time_questions]):
        raise PathRejected("아직 지원하지 않는 값·예약·시간 표현")
    if contains_any(text, lex.outside):
        raise PathRejected("집 밖 정보 질문")
    state = _one_or_none(find_keys(text, lex.state_filters), "상태 조건")
    rest = strip_table(text, lex.state_filters)
    actions = find_keys(rest, lex.actions)
    if len(actions) != 1:
        raise PathRejected("동작 없음" if not actions else f"동작 여러 개: {actions}")
    kind = _one_or_none(find_keys(rest, lex.kinds), "장치 종류")
    area = _one_or_none(find_keys(rest, lex.areas), "위치")
    if state is None and kind is None:
        raise PathRejected("대상을 고를 단서 없음 (상태 조건·장치 종류 모두 없음)")
    return ContextRequest(actions[0], kind, area, state, has_token(text, lex.quantifiers))
