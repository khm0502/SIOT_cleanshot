"""캐시 저장 전 의미 확인 — 모델이 고른 장치가 발화에 나온 위치·장치 종류와 맞는지 규칙으로 본다.

상태: 검증됨 — tests/test_cache.py
왜: 검증기는 '등록된 장치·허용된 동작'만 본다. "거실 형광등 꺼줘"에 모델이 침실 불을 골라도 검증·실행은 성공하므로,
    그대로 저장하면 틀린 계획이 계속 쓰인다. 저장하기 전에 발화의 단서와 대조해, 맞지 않거나 단서가 없으면 저장하지 않는다
    (실행은 이미 끝났고, 저장만 하지 않는다 — 다음에 같은 말이 오면 다시 클라우드가 판단).
규칙 (어휘 사전 config/lexicon_ko.yaml 의 areas·kinds, 띄어쓰기 무시·긴 표현 우선 = router/nlu/lexicon.find_keys):
- 발화에 위치가 있으면 모든 대상 장치의 위치가 그 위치이거나 집 전체(area 없음)여야 한다.
- 발화에 장치 종류가 있으면 모든 대상 장치의 종류가 그 안에 있어야 한다.
- 위치·종류 단서가 하나도 없으면 확인할 수 없으므로 저장하지 않는다.
"""
from __future__ import annotations

from router.core.catalog import Catalog
from router.nlu.lexicon import Lexicon, find_keys
from router.schemas import RouteOutput

NO_CLUE = "확인할 단서 없음"


def mismatch(text: str, out: RouteOutput, lex: Lexicon, catalog: Catalog) -> str | None:
    """맞으면 None, 아니면 저장하지 않는 이유."""
    areas, kinds = set(find_keys(text, lex.areas)), set(find_keys(text, lex.kinds))
    if not areas and not kinds:
        return NO_CLUE + " (발화에 사전의 위치·장치 표현이 없음)"
    for eid in [a.entity_id for a in out.actions] + [q.entity_id for q in out.queries]:
        d = catalog.get(eid)
        if d is None:
            return f"등록되지 않은 장치 {eid}"
        if areas and d.area is not None and d.area not in areas:
            return f"위치 불일치: 발화 {sorted(areas)}, 장치 {d.name}({d.area})"
        if kinds and d.kind not in kinds:
            return f"종류 불일치: 발화 {sorted(kinds)}, 장치 {d.name}({d.kind})"
    return None


def conflict(text: str, out: RouteOutput, lex: Lexicon, catalog: Catalog) -> str | None:
    """발화의 위치·종류와 **맞지 않는** 장치를 골랐을 때만 이유를 준다 (단서가 없는 것은 충돌이 아님).
    Assistant 가 P5 제어를 실행하기 전에 쓴다 — 충돌하면 실행하지 않고 되묻는다
    (11/18 시험: "과실 불까? 아니 제법 말했어" → 모델이 제습기를 켬)."""
    why = mismatch(text, out, lex, catalog)
    return None if why is None or why.startswith(NO_CLUE) else why
