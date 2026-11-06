"""장치 카탈로그 — Router 가 다루는 장치 목록 (config/devices.yaml).

상태: 검증됨 — tests/test_common.py, tests/test_p1_local_direct.py
카탈로그에 없는 엔티티는 어떤 경로에서도 제어·조회하지 않는다.
kind/area 값은 config/lexicon_ko.yaml 의 kinds/areas 키와 같아야 한다.
area=None 은 '집 전체' 장치 — 어느 위치로 물어도 해당한다 (2026-11-06: 원룸이라 '집 온도 몇 도야?'처럼 위치 없이 묻는 게 보통).
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml


@dataclass(frozen=True)
class Device:
    entity_id: str
    name: str
    kind: str
    area: str | None

    @property
    def domain(self) -> str:
        return self.entity_id.split(".", 1)[0]


class Catalog:
    def __init__(self, devices: list[Device]):
        ids = [d.entity_id for d in devices]
        if len(ids) != len(set(ids)):
            raise ValueError("devices.yaml 에 중복된 entity_id 가 있음")
        self._by_id = {d.entity_id: d for d in devices}

    @classmethod
    def from_yaml(cls, path: Path) -> "Catalog":
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        return cls([Device(**d) for d in raw["devices"]])

    def get(self, entity_id: str) -> Device | None:
        return self._by_id.get(entity_id)

    def find(self, kind: str, area: str | None = None) -> list[Device]:
        return [d for d in self._by_id.values() if d.kind == kind and (area is None or d.area in (area, None))]

    def __iter__(self):
        return iter(self._by_id.values())

    def __len__(self) -> int:
        return len(self._by_id)
