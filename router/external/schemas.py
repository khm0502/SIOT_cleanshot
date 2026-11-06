"""외부 정보 데이터 구조 — API 로 받은 사실(ExternalFact)과 클라우드 모델의 답(ExternalAnswer).

상태: 검증됨 — tests/test_p5_external.py, tests/test_p5_cloud_direct.py
ExternalFact: 날씨·미세먼지처럼 API 로 주기적으로 받는 사실 하나. 관측 시각(observed_at)과 유효 기한(valid_until)을 반드시 남긴다
              → 오래된 정보로 답하지 않기 위해.
Source:       출처 (API 이름/URL, 웹 페이지 제목/URL).
ExternalAnswer: P5 모델 출력. 웹 검색 모드에서는 sources 가 비면 게이트에서 탈락시킨다 (근거 없는 답 방지).
"""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1)
    url: str = Field(min_length=1)


class ExternalFact(BaseModel):
    model_config = ConfigDict(extra="forbid")
    topic: str
    summary: str = Field(description="사람이 읽는 한국어 요약 — LLM 컨텍스트에 그대로 들어간다")
    values: dict[str, float | int | str | None] = Field(default_factory=dict)
    source: Source
    observed_at: datetime
    fetched_at: datetime
    valid_until: datetime

    def is_fresh(self, now: datetime) -> bool:
        return now < self.valid_until


class ExternalAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    handoff: str = "none"
    intent: str = "answer"
    speech: str = Field(min_length=1, max_length=300)
    sources: list[Source] = Field(default_factory=list, max_length=8)
    as_of: str | None = Field(None, description="정보 기준 시각(모델이 아는 범위에서). 예: '2026-11-06 14:00'")
