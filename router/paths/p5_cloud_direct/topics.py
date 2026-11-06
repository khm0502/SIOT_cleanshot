"""P5 주제 분류 — 발화가 API 로 받는 주제(날씨·미세먼지)인지, 웹 검색이 필요한 드문 질문인지 가른다.

상태: 검증됨 — tests/test_p5_cloud_direct.py
표현 목록은 config/external.yaml 의 api_topics. 띄어쓰기를 무시하고 찾는다.
API 주제가 하나도 없으면 웹 검색 모드 (빈 목록).
"""
from __future__ import annotations

from router.nlu.normalize import compact


def api_topics_in(text: str, api_topics: dict[str, list[str]]) -> list[str]:
    t = compact(text)
    return [topic for topic, words in api_topics.items() if any(compact(w) in t for w in words)]
