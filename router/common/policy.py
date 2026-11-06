"""실행 정책 (config/policy.yaml) — 장치 종류별 허용 동작, 확인이 필요한 위험 서비스.

상태: 검증됨 — tests/test_common.py
service_for: 장치+동작 → HA 서비스 이름 (도메인은 엔티티에서). 허용되지 않으면 None.
allows:      이미 만들어진 서비스가 그 장치에 허용되는지 (homeassistant.* 는 도메인 무관).
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

from router.core.catalog import Device


@dataclass(frozen=True)
class Policy:
    allowed_actions: dict[str, frozenset[str]]
    risky_services: frozenset[str]

    @classmethod
    def from_yaml(cls, path: Path) -> "Policy":
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        return cls(
            allowed_actions={k: frozenset(v) for k, v in (raw.get("allowed_actions") or {}).items()},
            risky_services=frozenset(raw.get("risky_services") or []),
        )

    def service_for(self, device: Device, action: str) -> str | None:
        if action not in self.allowed_actions.get(device.kind, ()):
            return None
        return f"{device.domain}.{action}"

    def allows(self, device: Device, service: str) -> bool:
        domain, _, action = service.partition(".")
        domain_ok = domain == "homeassistant" or domain == device.domain
        return domain_ok and action in self.allowed_actions.get(device.kind, ())

    def is_risky(self, service: str) -> bool:
        return service in self.risky_services
