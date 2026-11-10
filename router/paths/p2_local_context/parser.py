"""P2 발화 해석 — 동작 + 상태 조건 + (종류·위치) + '전부' 여부.

상태: 검증됨 — tests/test_p2_local_context.py, tests/test_live_ha.py
P1 과 달리 대상 장치가 발화에 없어도 된다. 대상을 고를 단서(상태 조건 또는 장치 종류)가 없으면 두 가지로 나뉜다.
- 동작어·위치·말끝·지시어 말고 남는 말이 없으면('꺼줘', '거실 꺼줘', '그거 좀 꺼줄래') 대상 없는 명령(bare) → 실행하지 않고 되묻는다.
- 남는 말이 있으면('침실 부커습기 켜줘' — 사전에 없는 단어) 무엇을 가리키는지 모르므로 거절한다(엉뚱한 장치를 묻지 않게).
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
    bare: bool = False  # 대상 단서 없이 동작만 말함 → 항상 되묻기 (2026-11-10 실제 음성 테스트의 '꺼줘')


# 대상 없는 명령에서 동작어·위치·수량어를 지운 뒤 남아도 되는 말 (말끝, 부탁, 지시어). 긴 것부터 지운다.
_BARE_FILLERS = ("주세요", "줄래", "줘요", "버려", "그거", "그것", "이거", "이것", "저거", "저것", "줘", "좀", "요")


def _only_fillers(text: str, lex: Lexicon) -> bool:
    rest = strip_table(text, lex.actions)
    rest = strip_table(rest, lex.areas)
    rest = "".join(rest.split())
    for w in sorted({*lex.quantifiers, *_BARE_FILLERS}, key=len, reverse=True):
        rest = rest.replace(w, "")
    return rest.strip("?!.,~ ") == ""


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
    bare = state is None and kind is None
    if bare and not _only_fillers(rest, lex):
        raise PathRejected("대상을 고를 단서 없음 (상태 조건·장치 종류 없고 모르는 단어 있음)")
    return ContextRequest(actions[0], kind, area, state, has_token(text, lex.quantifiers), bare)
