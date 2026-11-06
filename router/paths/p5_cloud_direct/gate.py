"""P5 게이트 — 모델 원문을 ExternalAnswer 로 파싱하고 규칙을 확인한 뒤 RouteOutput 으로 바꾼다.

상태: 검증됨 — tests/test_p5_cloud_direct.py
규칙: JSON·스키마 통과, 웹 모드는 sources 1개 이상이고 URL 이 http(s) 로 시작.
RouteOutput(handoff=none, intent=answer, speech) 으로 바꿔 공통 검증기를 거친다 (P5 는 장치를 제어하지 않는다).
"""
from __future__ import annotations

from pydantic import ValidationError

from router.common.validator import Validator
from router.core.errors import PathRejected
from router.external.schemas import ExternalAnswer
from router.schemas import Handoff, Intent, RouteOutput


def gate(raw: str, web: bool, validator: Validator) -> tuple[RouteOutput, ExternalAnswer]:
    try:
        ans = ExternalAnswer.model_validate_json(raw.strip())
    except ValidationError as e:
        raise PathRejected(f"P5 출력 형식 오류: {e.errors()[0]['msg']}") from e
    if web and not ans.sources:
        raise PathRejected("웹 검색 답변에 출처 없음")
    if any(not s.url.startswith(("http://", "https://")) for s in ans.sources):
        raise PathRejected("출처 URL 형식 오류")
    out = RouteOutput(handoff=Handoff.NONE, intent=Intent.ANSWER, speech=ans.speech)
    errors = validator.validate(out).errors
    if errors:
        raise PathRejected("; ".join(errors))
    return out, ans
