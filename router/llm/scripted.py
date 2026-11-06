"""정해진 답을 돌려주는 가짜 LLM — 테스트와 평가 파이프라인 점검용.

상태: 검증됨 — tests/test_p3_local_llm.py
replies: {발화에 포함된 문자열: 돌려줄 원문}. 맞는 키가 없으면 default.
calls 에 받은 messages 가 기록된다. content 가 [텍스트, 이미지] 목록이어도(VLM 형식) 텍스트 부분으로 찾는다.
"""
from __future__ import annotations


class ScriptedLLM:
    name = "scripted"

    def __init__(self, replies: dict[str, str], default: str = "{}"):
        self._replies = replies
        self._default = default
        self.calls: list[list[dict]] = []

    def chat_json(self, messages: list[dict], schema: dict | None = None) -> str:
        self.calls.append(messages)
        content = messages[-1]["content"]
        if isinstance(content, list):
            content = " ".join(part.get("text", "") for part in content if part.get("type") == "text")
        text = content.rsplit("[사용자 발화]", 1)[-1]
        return next((v for k, v in self._replies.items() if k in text), self._default)
