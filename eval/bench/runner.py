"""경로 공용 레이턴시 측정기 — 측정 케이스를 실제 HA 로 반복 실행해 회차별 단계 시간을 모은다.

상태: 검증됨 — P1(2026-11-05 18:34), P2 측정에 사용
setup: 회차 전 장치 상태를 맞추는 함수 (측정 시간에 포함 안 함). 예) P2 는 매번 전구를 켜 둔다.
reflect: 회차 후 HA 상태가 목표값이 될 때까지의 추가 시간 (20ms 폴링). 실제 발광 시점은 아님.
앞 WARMUP 회는 버린다. 측정 범위는 텍스트 입력 → 응답 문장 (STT·TTS 제외).
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from time import perf_counter
from typing import Callable

from router.app import Assistant
from router.core.types import Request
from router.ha.client import HAClient

WARMUP = 3


@dataclass
class Case:
    name: str
    texts: list[str]
    setup: Callable[[HAClient, str], None] | None = None
    reflect: Callable[[str], tuple[str, str]] | None = None
    notes: str = field(default="")


def wait_state(ha: HAClient, entity_id: str, expected: str, timeout: float = 3.0) -> float:
    t0 = perf_counter()
    while perf_counter() - t0 < timeout and ha.get_state(entity_id)["state"] != expected:
        time.sleep(0.02)
    return (perf_counter() - t0) * 1000


def run_case(assistant: Assistant, ha: HAClient, case: Case, n: int) -> list[dict]:
    rows = []
    for i in range(n + WARMUP):
        text = case.texts[i % len(case.texts)]
        if case.setup:
            case.setup(ha, text)
        t0 = perf_counter()
        res = assistant.handle(Request(text))
        total = (perf_counter() - t0) * 1000
        if not res.ok:
            raise RuntimeError(f"{case.name} '{text}': {res.error}")
        row = {s["stage"]: s["ms"] for s in res.trace.as_dict()} | {"total": total, "text": text}
        if case.reflect:
            row["ha_reflect"] = wait_state(ha, *case.reflect(text))
        if i >= WARMUP:
            rows.append(row)
    return rows
