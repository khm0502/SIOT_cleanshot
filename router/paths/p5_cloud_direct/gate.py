"""P5 게이트 — 모델 원문을 RouteOutput 으로 파싱하고, 실행해도 되는지(등록 장치·허용 서비스) 공통 게이트로 판정한다.

상태: 검증됨 — tests/test_p5_cloud_direct.py
P3 용으로 만든 router/common/llm_gate.py 를 그대로 쓴다: JSON 파싱 + 스키마 + handoff=none + 공통 검증기.
보류 동작 없는 clarify(뜻을 되묻기만 함)는 먼저 answer 로 바꾼다 (llm_gate.bare_question_to_answer).
탈락하면 PathRejected → "처리할 수 없어요" (P5 가 마지막 경로).
"""
from __future__ import annotations

from router.common.llm_gate import bare_question_to_answer, gate as llm_gate
from router.common.validator import Validator
from router.core.errors import PathRejected
from router.schemas import RouteOutput


def gate(raw: str, validator: Validator) -> RouteOutput:
    res = llm_gate(bare_question_to_answer(raw), validator)
    if not res.passed:
        raise PathRejected("P5 출력 게이트 탈락: " + "; ".join(res.reasons))
    return res.output
