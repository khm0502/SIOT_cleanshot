"""민감 주제 필터 — 정치·종교 같은 질문은 라우터 단계에서 바로 고정 문구로 답하고, 어떤 경로(특히 클라우드)로도 보내지 않는다.

상태: 검증됨 — tests/test_sensitive.py
왜: 2026-11-10 면담 — 민감 정보 요청은 모델 답변 품질과 상관없이 시스템이 답하지 않는 것이 맞다.
방법: config/routing.yaml 의 sensitive_topics 표현을 띄어쓰기 없이(compact) 찾는다. 걸리면 주제 이름을 돌려준다.
     Assistant 가 보류 동작 처리 뒤, 라우팅 전에 부른다 (요청 로그 trace 'guard' 단계에 주제가 남는다).
"""
from __future__ import annotations

from pathlib import Path

import yaml

from router.nlu.normalize import compact


class SensitiveFilter:
    def __init__(self, topics: dict[str, list[str]], reply: str):
        self._topics = {k: [compact(w) for w in ws] for k, ws in topics.items()}
        self.reply = reply

    @classmethod
    def from_yaml(cls, path: Path) -> "SensitiveFilter":
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        return cls(raw.get("sensitive_topics") or {}, raw.get("sensitive_reply") or "그 질문에는 답변할 수 없어요.")

    def topic(self, text: str) -> str | None:
        t = compact(text)
        return next((k for k, ws in self._topics.items() if any(w in t for w in ws)), None)
