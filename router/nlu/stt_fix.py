"""STT 오인식 보정 (모듈 B) — 어휘 사전 단어와 자모 하나 차이로 잘못 받아 적힌 단어를 사전 단어로 바꾼다.

상태: 검증됨 — tests/test_stt_fix.py, eval/stt/rescore (녹음 58문장)
대상 어휘: 위치·장치 표현 중 두 글자 이상 (한 글자 '불'·'등'은 너무 흔해서 뺀다).
어절마다: 사전 단어가 이미 들어 있거나 다른 사전 표현(동작·수량어 '전부' 등)으로 시작하면 그대로 둔다. 아니면 어절 앞부분(사전 단어와 같은 글자 수)을 사전 단어와 비교해
  자모 거리 ≤ 1 (네 글자 이상은 ≤ 2) 인 단어가 딱 하나면 바꾼다. 예) '과실불' → '거실불', '짐실' → '침실', '지반' → '집안'
바꾸지 않는 낱말 (2026-11-30): 사전 단어와 자모 하나 차이지만 실제로 쓰는 다른 낱말 — '전기(장판)'→'전구', '난방'→'안방' 으로 바꿔
  "전기장판 켜줘" 에 "불을 켤까요?" 라고 되묻던 것 (코너케이스 점검). REAL_WORDS 에 둔다.
이 모듈은 후보만 만든다. 받아들일지는 경로가 정한다 — 원문이 거절되고 보정문이 통과할 때만 (router/paths/stt_fixing.py).
"""
from __future__ import annotations

from router.nlu.jamo import distance
from router.nlu.lexicon import Lexicon


REAL_WORDS = ("전기", "난방", "냉방")


class SttFixer:
    def __init__(self, vocab: list[str], keep: list[str] = ()):
        self._vocab = sorted({w for w in vocab if len(w) >= 2 and " " not in w})
        self._keep = tuple(sorted({w for w in keep if len(w) >= 2}))
        self._memo: dict[str, tuple[str, str] | None] = {}  # 어절 → 결과. P1·P2 가 같은 문장을 각각 보정해서 (2026-12-01)

    @classmethod
    def from_lexicon(cls, lex: Lexicon, extra: tuple[str, ...] = ("집안",)) -> "SttFixer":
        words = [s for t in (lex.areas, lex.kinds) for v in t.values() for s in v]
        keep = [s for t in (lex.actions, lex.state_filters) for v in t.values() for s in v]
        return cls(words + list(extra), keep + [*REAL_WORDS, *lex.quantifiers, *lex.query_markers, *lex.unsupported, *lex.advice, *lex.outside, *lex.time_questions])

    def _limit(self, word: str) -> int:
        return 1 if len(word) <= 3 else 2

    def _fix_token(self, tok: str) -> tuple[str, str] | None:
        if tok not in self._memo:
            if len(self._memo) > 5000:
                self._memo.clear()
            self._memo[tok] = self._fix_token_uncached(tok)
        return self._memo[tok]

    def _fix_token_uncached(self, tok: str) -> tuple[str, str] | None:
        if any(w in tok for w in self._vocab) or tok.startswith(self._keep):
            return None
        best: dict[str, int] = {}
        for w in self._vocab:
            head = tok[:len(w)]
            if len(head) == len(w) and (d := distance(head, w)) <= self._limit(w):
                best[w] = d
        if not best:
            return None
        low = min(best.values())
        hits = [w for w, d in best.items() if d == low]
        return (tok[:len(hits[0])], hits[0]) if len(hits) == 1 else None

    def fix(self, text: str) -> tuple[str, list[tuple[str, str]]]:
        toks, changes = text.split(), []
        for i, tok in enumerate(toks):
            if (hit := self._fix_token(tok)):
                toks[i] = hit[1] + tok[len(hit[0]):]
                changes.append(hit)
        return " ".join(toks), changes
