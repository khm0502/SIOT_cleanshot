"""LLM 디코딩 강제용 JSON 스키마 — RouteOutput 과 같은 모양이지만 문법 변환이 되는 형태로 만든다.

상태: 검증됨 — tests/test_p3_local_llm.py, 루빅파이 llama.cpp 실행 확인
RouteOutput 스키마를 그대로 쓰면 llama.cpp 문법 변환이 실패한다 (정규식 '\\.' 미지원, speech 최대 길이로 문법 폭증).
그래서 entity_id·service 를 이 집의 실제 목록(enum)으로 제한한다 → 없는 장치를 생성할 수 없다.
모든 필드를 required 로 둬서 모델이 speech 를 빼먹지 않게 한다. 파싱 후에는 RouteOutput 검증을 그대로 거친다.
"""
from __future__ import annotations

from router.common.policy import Policy
from router.core.catalog import Catalog


def build_llm_schema(catalog: Catalog, policy: Policy) -> dict:
    entities = [d.entity_id for d in catalog]
    services = sorted({f"{d.domain}.{a}" for d in catalog for a in policy.allowed_actions.get(d.kind, ())})
    controllable = [d.entity_id for d in catalog if policy.allowed_actions.get(d.kind)]
    action = {"type": "object", "properties": {"service": {"enum": services}, "entity_id": {"enum": controllable}},
              "required": ["service", "entity_id"], "additionalProperties": False}
    query = {"type": "object", "properties": {"entity_id": {"enum": entities}},
             "required": ["entity_id"], "additionalProperties": False}
    return {
        "type": "object",
        "properties": {
            "handoff": {"enum": ["none", "vision", "external"]},
            "intent": {"enum": ["control", "query", "answer", "clarify"]},
            "actions": {"type": "array", "items": action},
            "queries": {"type": "array", "items": query},
            "speech": {"type": "string"},
        },
        "required": ["handoff", "intent", "actions", "queries", "speech"],
        "additionalProperties": False,
    }
