"""공통 검증기 — 모든 경로의 RouteOutput 이 실행 전에 지나간다 (Agent.md §6.14).

상태: 검증됨 — tests/test_common.py
구조 검사는 RouteOutput 파싱에서 끝났다. 여기서는 '이 집에서 실행해도 되는가'만 본다:
handoff 가 none 인가 / 카탈로그에 있는 장치인가 / 정책상 허용된 서비스인가 / 확인이 필요한 위험 서비스인가.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from router.common.policy import Policy
from router.core.catalog import Catalog
from router.schemas import Handoff, RouteOutput


@dataclass
class ValidationResult:
    errors: list[str] = field(default_factory=list)
    needs_confirm: bool = False

    @property
    def ok(self) -> bool:
        return not self.errors


class Validator:
    def __init__(self, catalog: Catalog, policy: Policy):
        self._catalog = catalog
        self._policy = policy

    def validate(self, out: RouteOutput) -> ValidationResult:
        res = ValidationResult()
        if out.handoff != Handoff.NONE:
            res.errors.append(f"다음 경로로 넘겨야 하는 출력 (handoff={out.handoff})")
            return res
        for a in out.actions:
            device = self._catalog.get(a.entity_id)
            if device is None:
                res.errors.append(f"등록되지 않은 장치: {a.entity_id}")
            elif not self._policy.allows(device, a.service):
                res.errors.append(f"허용되지 않은 동작: {a.service} → {a.entity_id}")
            res.needs_confirm |= self._policy.is_risky(a.service)
        for q in out.queries:
            if self._catalog.get(q.entity_id) is None:
                res.errors.append(f"등록되지 않은 장치: {q.entity_id}")
        return res
