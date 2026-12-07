"""P5 게이트 — 모델 원문을 RouteOutput 으로 파싱하고, 실행해도 되는지(등록 장치·허용 서비스) 공통 게이트로 판정한다.

상태: 검증됨 — tests/test_p5_cloud_direct.py
P3 용으로 만든 router/common/llm_gate.py 를 그대로 쓴다: JSON 파싱 + 스키마 + handoff=none + 공통 검증기.
보류 동작 없는 clarify(뜻을 되묻기만 함)는 먼저 answer 로 바꾼다 (llm_gate.bare_question_to_answer).
탈락하면 PathRejected → "처리할 수 없어요" (P5 가 마지막 경로).
2026-12-07: handoff=vision 은 탈락 대신 HandoffTo(P4) — 카메라 단어 목록에 없는 질문("사진에 사람이 있어?")이 P5 로 와서
  모델이 카메라가 필요하다고 답하면 P4 로 넘긴다 (12/07 시험 2건 실패).
"""
from __future__ import annotations

from router.common.llm_gate import bare_question_to_answer, gate as llm_gate
from router.common.validator import Validator
from router.core.errors import HandoffTo, PathRejected
from router.core.types import PathId
from router.schemas import Handoff, RouteOutput


def gate(raw: str, validator: Validator) -> RouteOutput:
    res = llm_gate(bare_question_to_answer(raw), validator)
    if res.output is not None and res.output.handoff == Handoff.VISION:
        raise HandoffTo(PathId.P4, "P5 출력 handoff=vision → P4")
    if not res.passed:
        raise PathRejected("P5 출력 게이트 탈락: " + "; ".join(res.reasons))
    return res.output
