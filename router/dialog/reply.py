"""확인 질문에 대한 답 판정 — 긍정 / 부정 / 일부 선택("침실만") / 새 요청.

상태: 검증됨 — tests/test_dialog.py
순서: 부정 표현 → 일부 선택(보류 동작 중 위치·종류가 맞는 것만) → 동작 선택("열까요, 닫을까요?" 에 '닫아줘')
     → 긍정 표현 → 보류 동작과 같은 동사('꺼줘') → 새 요청.
부정을 먼저 본다('아니 괜찮아' 의 '괜찮아' 를 긍정으로 읽지 않게). 표현 목록은 config/lexicon_ko.yaml confirm_yes / confirm_no.
한 글자 표현(응·어·네·예·다)은 띄어쓰기 단위로만 인정한다('네' 가 '거실에서네' 같은 데서 잡히지 않게).
"""
from __future__ import annotations

from dataclasses import dataclass

from router.core.catalog import Catalog
from router.dialog.pending import Pending
from router.nlu.lexicon import Lexicon, contains_any, find_keys, has_token
from router.schemas import Action


@dataclass(frozen=True)
class Reply:
    kind: str
    actions: tuple[Action, ...] = ()


def _says(text: str, words: tuple[str, ...]) -> bool:
    short = tuple(w for w in words if len(w) == 1)
    bare = text.translate(str.maketrans("", "", "?!.,~"))
    return contains_any(text, tuple(w for w in words if len(w) > 1)) or has_token(bare, short)


def _subset(text: str, p: Pending, lex: Lexicon, catalog: Catalog) -> tuple[Action, ...]:
    areas, kinds = find_keys(text, lex.areas), find_keys(text, lex.kinds)
    if not (areas or kinds):
        return ()
    def match(a: Action) -> bool:
        d = catalog.get(a.entity_id)
        return bool(d) and (not areas or d.area in areas) and (not kinds or d.kind in kinds)
    picked = tuple(a for a in p.actions if match(a))
    return picked if 0 < len(picked) < len(p.actions) else ()


def _choose_verb(text: str, p: Pending, lex: Lexicon) -> tuple[Action, ...]:
    """보류 동작이 서로 다른 동작을 섞어 물었을 때("거실 커튼을 열까요, 닫을까요?") 답의 동사로 하나를 고른다."""
    if len({a.service.split(".", 1)[-1] for a in p.actions}) < 2:
        return ()
    verbs = set(find_keys(text, lex.actions))
    picked = tuple(a for a in p.actions if a.service.split(".", 1)[-1] in verbs)
    return picked if 0 < len(picked) < len(p.actions) else ()


def classify(text: str, p: Pending, lex: Lexicon, catalog: Catalog) -> Reply:
    if _says(text, lex.confirm_no):
        return Reply("no")
    if picked := _subset(text, p, lex, catalog):
        return Reply("yes", picked)
    if picked := _choose_verb(text, p, lex):
        return Reply("yes", picked)
    if _says(text, lex.confirm_yes) or (p.action and find_keys(text, lex.actions) == [p.action]):
        return Reply("yes", p.actions)
    return Reply("other")
