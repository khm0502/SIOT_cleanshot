"""RouteOutput — 모든 경로가 내는 공통 structured output (Agent.md §7).

상태: 검증됨 — tests/test_schemas.py
handoff 가 none 이 아니면 실행 내용을 담지 않는다 (다음 경로가 처음부터 판단).
intent 별 필수 필드: control=actions, query=queries, answer=speech, clarify=actions(보류 동작)+speech(질문).
answer·clarify 의 queries 는 선택 — 답의 근거로 본 장치 (P3 기준선에서 모델에게 요구하지 않은 제약으로 38/44 가 탈락해 완화).
엔티티 실재·허용 여부는 여기서 보지 않는다 → router/common/validator.py
"""
from pydantic import Field, model_validator

from router.schemas.action import Action, Query
from router.schemas.base import Handoff, Intent, Strict

_REQUIRED = {
    Intent.CONTROL: (True, False, False),
    Intent.QUERY: (False, True, False),
    Intent.ANSWER: (False, None, True),
    Intent.CLARIFY: (True, None, True),
}


class RouteOutput(Strict):
    handoff: Handoff = Field(description="none=이 출력으로 처리 완료, vision=이미지 분석 필요, external=외부 정보 필요/로컬 처리 불가")
    intent: Intent = Field(description="control=장치 제어, query=상태 조회, answer=장치와 무관한 답변, clarify=확인 질문")
    actions: list[Action] = Field(default_factory=list, max_length=10,
                                  description="실행할 서비스 호출. clarify 이면 사용자가 '응' 하면 실행할 보류 동작")
    queries: list[Query] = Field(default_factory=list, max_length=10, description="상태를 조회할 엔티티")
    speech: str = Field("", max_length=300, description="사용자에게 읽어 줄 문장. 비우면 Router 가 템플릿으로 만든다.")

    @model_validator(mode="after")
    def _consistent(self) -> "RouteOutput":
        if self.handoff != Handoff.NONE:
            if self.actions or self.queries:
                raise ValueError("handoff 가 none 이 아니면 actions/queries 는 비어 있어야 함")
            return self
        need_act, need_q, need_speech = _REQUIRED[Intent(self.intent)]
        if need_act != bool(self.actions):
            raise ValueError(f"intent={self.intent}: actions 는 {'있어야' if need_act else '없어야'} 함")
        if need_q is not None and need_q != bool(self.queries):
            raise ValueError(f"intent={self.intent}: queries 는 {'있어야' if need_q else '없어야'} 함")
        if need_speech and not self.speech.strip():
            raise ValueError(f"intent={self.intent}: speech 가 필요함")
        return self
