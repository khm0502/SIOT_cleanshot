"""로컬 LLM 인터페이스 — P3 는 이 프로토콜에만 의존한다.

상태: 인터페이스 (구현: router/llm/llama_cpp.py, 테스트용 router/llm/scripted.py)
chat_json: messages 를 받아 모델이 낸 원문 텍스트를 돌려준다. schema 를 주면 그 JSON 스키마로 디코딩을 강제한다.
런타임 교체(llama.cpp CPU → Genie NPU → 가중치 편집 모델)는 이 인터페이스 뒤에서만 일어난다.
"""
from __future__ import annotations

from typing import Protocol


class LocalLLM(Protocol):
    name: str

    def chat_json(self, messages: list[dict], schema: dict | None = None) -> str: ...
