"""P5 프롬프트 · 출력 스키마 — API 모드(받아 둔 사실로 답)와 웹 모드(웹 검색 가능한 모델이 찾아서 답).

상태: 검증됨 (형식) — tests/test_p5_cloud_direct.py. 모델 품질은 모델 확정 후
p5-v2: 음성 전사문 오타 안내(router/common/transcript.py) 추가.
두 모드 모두 ExternalAnswer 구조의 JSON 하나로 받는다. 웹 모드는 sources(제목·URL)를 반드시 채우게 한다.
PROMPT_VERSION 은 평가 결과에 함께 기록한다.
"""
from __future__ import annotations

from router.common.transcript import TRANSCRIPT_NOTE

PROMPT_VERSION = "p5-v2"

_COMMON = """너는 한국어 스마트홈 비서다. 답은 한국어 1~2문장으로 speech 에 쓴다.
[집 상태]는 지금 장치 상태다. 집과 관련된 조언(예: 창문을 닫을지)은 집 상태와 외부 정보를 함께 보고 판단한다.
""" + TRANSCRIPT_NOTE + " 되물을 때도 speech 에 쓴다."

SYSTEM_API = _COMMON + """
[외부 정보]에 있는 사실만 근거로 답한다. '정보 없음'인 항목은 모른다고 말한다. 수치를 지어내지 않는다.
JSON 하나만 출력한다: {"handoff": "none", "intent": "answer", "speech": "...", "as_of": "<외부 정보 관측 시각>"}"""

SYSTEM_WEB = _COMMON + """
웹 검색으로 최신 정보를 찾아 답한다. 찾은 근거 페이지를 sources 에 제목과 URL 로 1개 이상 넣는다.
근거를 찾지 못하면 모른다고 말하고 sources 는 비운다. 추측으로 답하지 않는다.
JSON 하나만 출력한다: {"handoff": "none", "intent": "answer", "speech": "...", "sources": [{"title": "...", "url": "..."}], "as_of": "..."}"""

_SOURCE = {"type": "object", "properties": {"title": {"type": "string"}, "url": {"type": "string"}},
           "required": ["title", "url"], "additionalProperties": False}


def schema(web: bool) -> dict:
    props = {"handoff": {"type": "string", "enum": ["none"]}, "intent": {"type": "string", "enum": ["answer"]},
             "speech": {"type": "string"}, "as_of": {"type": "string"}}
    if web:
        props["sources"] = {"type": "array", "items": _SOURCE}
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


def build_messages(question: str, context: str, web: bool) -> list[dict]:
    return [{"role": "system", "content": SYSTEM_WEB if web else SYSTEM_API},
            {"role": "user", "content": f"{context}\n\n[사용자 질문]\n{question}"}]
