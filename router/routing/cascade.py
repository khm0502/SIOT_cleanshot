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
ARRIVED = compact("왔어")  # routing.yaml weather_words 설명 참고


class CascadeRouter:
    def __init__(self, vision_words: list[str], weather_words: list[str] | None = None):
        self._vision = [compact(w) for w in vision_words]
        self._weather = list(weather_words or [])

    @classmethod
    def from_yaml(cls, path: Path) -> "CascadeRouter":
        cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
        return cls(cfg["vision_words"], cfg.get("weather_words"))

    def needs_image(self, text: str) -> bool:
        t = compact(text)
        hits = [w for w in self._vision if w in t]
        if hits == [ARRIVED] and self._about_weather(text):
            return False  # "오늘 비 왔어?" → 날씨 조회 (P5). 카메라 단어가 '왔어' 하나뿐일 때만
        return bool(hits)

    def _about_weather(self, text: str) -> bool:
        """낱말 첫머리가 날씨 표현인가 ('비가', '비왔어' 는 예, '티비' 는 아니오)."""
        return any(tok.startswith(w) for tok in text.split() for w in self._weather)

    def route(self, utt: Utterance) -> list[PathId]:
        return LOCAL + [PathId.P4 if self.needs_image(utt.request.text) else PathId.P5]
