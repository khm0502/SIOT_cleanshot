"""요청 하나의 단계별 소요 시간 기록 (Agent.md §9.1).

상태: 검증됨 — tests/test_p1_local_direct.py (단계 이름·순서 확인)
사용: with trace.stage("p1.parse"): ...  — 예외가 나면 ok=False 로 기록하고 다시 던진다.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from time import perf_counter
from typing import Iterator


@dataclass
class StageRecord:
    name: str
    ms: float = 0.0
    ok: bool = True
    note: str = ""


class Trace:
    def __init__(self) -> None:
        self.stages: list[StageRecord] = []

    @contextmanager
    def stage(self, name: str) -> Iterator[StageRecord]:
        rec = StageRecord(name)
        t0 = perf_counter()
        try:
            yield rec
        except Exception as e:
            rec.ok, rec.note = False, rec.note or str(e)
            raise
        finally:
            rec.ms = (perf_counter() - t0) * 1000
            self.stages.append(rec)

    def names(self) -> list[str]:
        return [s.name for s in self.stages]

    def as_dict(self) -> list[dict]:
        return [{"stage": s.name, "ms": round(s.ms, 2), "ok": s.ok, "note": s.note} for s in self.stages]
