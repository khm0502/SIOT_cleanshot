"""어휘 사전 (config/lexicon_ko.yaml) 과 표현 탐색.

상태: 검증됨 — tests/test_nlu.py, tests/test_p2_local_context.py
find_keys:   띄어쓰기 무시, 겹치는 표현은 긴 쪽만 인정, 등장 순서대로 중복 없이 내부 이름을 돌려준다.
             예) kinds 에서 '침실 전등 불' → ['light']
strip_table: 표 안의 표현을 지운 compact 텍스트 — '켜져 있는 거 꺼줘' 에서 상태 조건을 지워야 동작('꺼')만 남는다.
has_token:   띄어쓰기 단위 일치 — '다' 처럼 짧은 표현이 다른 단어 안에서 잡히지 않게.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from router.nlu.normalize import compact

Table = dict[str, tuple[str, ...]]


@dataclass(frozen=True)
class Lexicon:
    areas: Table
    kinds: Table
    actions: Table
    query_markers: tuple[str, ...]
    negations: tuple[str, ...]
    connectors: tuple[str, ...]
    verb_stems: tuple[str, ...]
    state_filters: Table
    quantifiers: tuple[str, ...]
    unsupported: tuple[str, ...] = ()
    advice: tuple[str, ...] = ()
    outside: tuple[str, ...] = ()
    time_questions: tuple[str, ...] = ()
    confirm_yes: tuple[str, ...] = ()
    confirm_no: tuple[str, ...] = ()
    context_cues: Table = field(default_factory=dict)
    correction: tuple[str, ...] = ()
    stt_aliases: Table = field(default_factory=dict)  # 원래 단어 → 받아쓰기가 틀리는 모양 (P4 질문에만 적용)

    @classmethod
    def from_yaml(cls, path: Path) -> "Lexicon":
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        table = lambda d: {k: tuple(v) for k, v in d.items()}
        return cls(
            areas=table(raw["areas"]),
            kinds=table(raw["kinds"]),
            actions=table(raw["actions"]),
            query_markers=tuple(raw["query_markers"]),
            negations=tuple(raw["negations"]),
            connectors=tuple(raw["compound"]["connectors"]),
            verb_stems=tuple(raw["compound"]["verb_stems"]),
            state_filters=table(raw["state_filters"]),
            quantifiers=tuple(raw["quantifiers"]),
            unsupported=tuple(raw.get("unsupported") or ()),
            advice=tuple(raw.get("advice") or ()),
            outside=tuple(raw.get("outside") or ()),
            time_questions=tuple(raw.get("time_questions") or ()),
            confirm_yes=tuple(raw.get("confirm_yes") or ()),
            confirm_no=tuple(raw.get("confirm_no") or ()),
            context_cues=table(raw.get("context_cues") or {}),
            correction=tuple(raw.get("correction") or ()),
            stt_aliases=table(raw.get("stt_aliases") or {}),
        )


def _hits(text: str, table: Table) -> list[tuple[int, int, str]]:
    out = []
    for key, surfaces in table.items():
        for s in map(compact, surfaces):
            i = text.find(s)
            while i != -1:
                out.append((i, i + len(s), key))
                i = text.find(s, i + 1)
    return out


def find_keys(text: str, table: Table) -> list[str]:
    taken: list[tuple[int, int, str]] = []
    for h in sorted(_hits(compact(text), table), key=lambda h: (h[0] - h[1], h[0])):
        if all(h[1] <= o[0] or h[0] >= o[1] for o in taken):
            taken.append(h)
    keys: list[str] = []
    for _, _, key in sorted(taken):
        if key not in keys:
            keys.append(key)
    return keys


def contains_any(text: str, surfaces: tuple[str, ...]) -> bool:
    t = compact(text)
    return any(compact(s) in t for s in surfaces)


def strip_table(text: str, table: Table) -> str:
    t = compact(text)
    for s in sorted((compact(s) for v in table.values() for s in v), key=len, reverse=True):
        t = t.replace(s, " ")
    return t


def has_token(text: str, words: tuple[str, ...]) -> bool:
    return any(tok in words for tok in text.split())
