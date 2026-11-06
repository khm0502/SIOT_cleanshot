"""LLM 출력 게이트 (P3 로컬 SLM · P4/P5 클라우드 공용) — 모델 원문을 RouteOutput 으로 파싱하고, 로컬에서 실행해도 되는지 판정한다 (Agent.md §6.11).

상태: 검증됨 — tests/test_p3_local_llm.py
통과 조건: JSON 파싱 + 스키마 통과 + handoff=none + 공통 검증기 통과(등록 장치·허용 서비스).
모델이 말하는 확신도는 쓰지 않는다. 평가(eval/p3)도 이 함수를 그대로 써서 TP/FP/TN/FN 을 낸다. 위치: P3 에서 공용(router/common)으로 이동 (2026-11-06).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from pydantic import ValidationError

from router.common.validator import Validator
from router.schemas import Handoff, RouteOutput


@dataclass
class GateResult:
    output: RouteOutput | None = None
    reasons: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return self.output is not None and not self.reasons


def _parse(raw: str) -> tuple[RouteOutput | None, str | None]:
    try:
        return RouteOutput.model_validate_json(raw.strip()), None
    except ValidationError as e:
        kind = "JSON 파싱 실패" if any(err["type"] == "json_invalid" for err in e.errors()) else "스키마 위반"
        return None, f"{kind}: {e.errors()[0]['msg']}"


def gate(raw: str, validator: Validator) -> GateResult:
    out, err = _parse(raw)
    if err:
        return GateResult(None, [err])
    res = GateResult(out)
    if out.handoff != Handoff.NONE:
        res.reasons.append(f"handoff={out.handoff}")
        return res
    res.reasons += validator.validate(out).errors
    return res
