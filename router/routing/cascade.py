"""휴리스틱 캐스케이드 라우터 — 모든 발화를 P1 → P2 → 캐시 → (P4 | P5) 순서로 시도하게 한다.

상태: 검증됨 — tests/test_cascade.py
P1·P2 는 스스로 처리 가능 여부를 판정해 못 하면 거절한다 → 다음 단계.
캐시(router/cache): P5 가 처리해 실행에 성공한 제어·조회를 저장해 둔 것. 같은 발화면 클라우드 없이 처리한다 (2026-11-10 면담).
P3(로컬 SLM)는 2026-11-10 면담 결정으로 운영 경로에서 뺐다 (정확도·지연 모두 기준 미달, eval/p3). 코드는 평가용으로만 남는다.
마지막 단계: 이미지 필요 표현(config/routing.yaml vision_words)이 있으면 P4, 없으면 P5. 둘은 서로 대신하지 않는다
(카메라가 필요한 질문을 P5 가 보지도 않고 답하면 안 되고, P5 질문에 카메라 사진을 보낼 이유가 없다).
학습형(임베딩+MLP) 라우터 대신 휴리스틱을 유지한다 (2026-11-10 면담).
"""
from __future__ import annotations

from pathlib import Path

import yaml

from router.core.types import PathId, Utterance
from router.nlu.normalize import compact

LOCAL = [PathId.P1, PathId.P2, PathId.CACHE]


class CascadeRouter:
    def __init__(self, vision_words: list[str]):
        self._vision = [compact(w) for w in vision_words]

    @classmethod
    def from_yaml(cls, path: Path) -> "CascadeRouter":
        return cls(yaml.safe_load(path.read_text(encoding="utf-8"))["vision_words"])

    def needs_image(self, text: str) -> bool:
        t = compact(text)
        return any(w in t for w in self._vision)

    def route(self, utt: Utterance) -> list[PathId]:
        return LOCAL + [PathId.P4 if self.needs_image(utt.request.text) else PathId.P5]
