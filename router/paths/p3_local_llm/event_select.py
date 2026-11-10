"""P3 컨텍스트에 넣을 기록 고르기 — SLM 을 부르기 전에 사전 조회로 '이 질문에 필요한 장치'를 정한다.

상태: 검증됨 — tests/test_p3_local_llm.py
왜: 집 전체의 최근 기록을 그대로 주면 1.5B 모델이 이웃한 줄의 시각을 엉뚱한 장치에 붙인다
    (eval d02: 환풍기를 끈 7:38 대신 바로 앞 습도 줄의 7:30 을 답함).
    SLM 이 필요한 정보를 스스로 되묻게(에이전트식 여러 번 호출) 하면 호출마다 수 초씩 늘어나므로,
    고르는 일은 규칙으로 1 ms 안에 끝내고 SLM 은 한 번만 부른다.
규칙:
- 장치 종류: 발화에 나온 장치 이름(kinds) — 위치가 함께 나오면 그 위치(+집 전체 장치)로 좁힌다.
- 사건 표현: '나갈 때' → 재실, '샤워' → 환풍기·습도 (lexicon context_cues). 위치로 좁히지 않는다
  ('거실 불 켜놓고 나갔어?' 의 재실 센서는 현관에 있다).
- 종류 단서 없이 위치만 있으면 그 위치의 장치 전부.
- 아무 단서도 없으면 고르지 않는다(None) → 지금처럼 최근 기록 전체.
장치 목록·현재 상태는 고르지 않고 항상 전부 준다 (제어할 장치와 '없는 장치' 판단에 필요).
"""
from __future__ import annotations

from dataclasses import dataclass

from router.core.catalog import Catalog
from router.nlu.lexicon import Lexicon, find_keys
from router.nlu.normalize import compact


@dataclass(frozen=True)
class EventFocus:
    entity_ids: frozenset[str]
    names: tuple[str, ...]  # 컨텍스트 머리말에 적을 장치 이름 (카탈로그 순서)


def select(text: str, lex: Lexicon, catalog: Catalog) -> EventFocus | None:
    named = set(find_keys(text, lex.kinds))
    areas = set(find_keys(text, lex.areas))
    c = compact(text)
    cued = {k for k, surfaces in lex.context_cues.items() if any(compact(s) in c for s in surfaces)}
    if not (named or cued or areas):
        return None
    picked = []
    for d in catalog:
        in_area = not areas or d.area is None or d.area in areas
        if (d.kind in named and in_area) or d.kind in cued or (not named and not cued and in_area and d.area is not None):
            picked.append(d)
    return EventFocus(frozenset(d.entity_id for d in picked), tuple(d.name for d in picked))
