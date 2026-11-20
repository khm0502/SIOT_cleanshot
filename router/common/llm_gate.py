"""LLM 출력 게이트 (P3 로컬 SLM · P4/P5 클라우드 공용) — 모델 원문을 RouteOutput 으로 파싱하고, 로컬에서 실행해도 되는지 판정한다 (Agent.md §6.11).

상태: 검증됨 — tests/test_p3_local_llm.py
통과 조건: JSON 파싱 + 스키마 통과 + handoff=none + 공통 검증기 통과(등록 장치·허용 서비스).
모델이 말하는 확신도는 쓰지 않는다. 평가(eval/p3)도 이 함수를 그대로 써서 TP/FP/TN/FN 을 낸다. 위치: P3 에서 공용(router/common)으로 이동 (2026-11-06).
"""
from __future__ import annotations

import json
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


def bare_question_to_answer(raw: str) -> str:
    """보류 동작 없는 clarify("어떤 뜻인지 다시 말씀해 주세요")는 되묻는 답(answer)으로 바꾼다.
    clarify 는 '응' 하면 실행할 동작이 있어야 하는데, 모델은 뜻을 모를 때도 clarify 를 고른다.
    그대로 두면 스키마에서 떨어져 "처리할 수 없어요"가 된다 (11/18 음성 시험 3건).
    P5 게이트만 쓴다 — P3 평가(eval/p3)는 이것을 형식 오류로 세는 기준을 유지한다."""
    try:
        d = json.loads(raw)
    except ValueError:
        return raw
    if isinstance(d, dict) and d.get("intent") == "clarify" and not d.get("actions") and d.get("speech"):
        d["intent"] = "answer"
        return json.dumps(d, ensure_ascii=False)
    return raw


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
