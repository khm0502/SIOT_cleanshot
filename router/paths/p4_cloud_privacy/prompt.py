"""P4 프롬프트 · 출력 스키마 — 마스킹된 카메라 이미지 + 질문 → 클라우드 VLM.

상태: 검증됨 (형식) — tests/test_p4_cloud_privacy.py. 모델 품질은 모델 확정 후 측정
p4-v3: 음성 전사문 오타 안내(router/common/transcript.py) 추가.
VLM 에는 마스킹된 이미지만 간다. 노이즈로 채운 사각형이 일부러 가린 영역임을 알려, 물체로 착각하거나 신원·송장 내용을 추측하지 않게 한다.
출력은 handoff=none, intent=answer, speech 만 받는다 (P4 는 장치를 제어하지 않는다).
p4-v4 (2026-11-20): 민감 주제 안전 문구(router/common/safety.py) 추가.
p4-v5 (2026-11-30): 안전 문구에 경제(투자 추천·가격 예측·경제 정책 찬반·기업 우열) 추가.
p4-v6 (2026-11-30): 소리로 읽히는 말 규칙(router/common/speakable.py SPEECH_NOTE) 추가 — 영어·약어·단위 기호를 한글로.
p4-v7 (2026-12-01): 전사문 안내 변경 — 답만 하는 질문은 잘못 받아써진 단어를 널리 쓰이는 단어로 짐작해 답함.
PROMPT_VERSION 은 평가 결과에 함께 기록한다.
"""
from __future__ import annotations

from router.common.safety import SAFETY_NOTE
from router.common.speakable import SPEECH_NOTE
from router.common.transcript import TRANSCRIPT_NOTE

PROMPT_VERSION = "p4-v7"

SYSTEM = """너는 한국어 스마트홈 비서다. 집 카메라의 스냅샷 한 장을 보고 사용자의 질문에 답한다.
- 이미지에서 알록달록한 노이즈(TV 지직거림 같은 무늬)로 채워진 사각형은 개인정보 보호를 위해 일부러 가린 영역(사람 얼굴, 택배 송장)이다. 실제 물체나 무늬가 아니다. 가려진 내용을 추측하거나 언급하지 않는다.
- 이미지에서 보이는 것만 근거로 답한다. 보이지 않거나 확실하지 않으면 그렇다고 말한다.
- 사람이 있는지는 말해도 되지만, 누구인지·나이·성별 같은 신원 정보는 말하지 않는다.
- """ + SAFETY_NOTE + """
- """ + TRANSCRIPT_NOTE + """ 되물을 때도 speech 에 쓴다.
- 답은 한국어 1~2문장으로 speech 에 쓴다.
- """ + SPEECH_NOTE + """
- JSON 하나만 출력한다: {"handoff": "none", "intent": "answer", "speech": "..."}"""

SCHEMA = {
    "type": "object",
    "properties": {
        "handoff": {"type": "string", "enum": ["none"]},
        "intent": {"type": "string", "enum": ["answer"]},
        "speech": {"type": "string"},
    },
    "required": ["handoff", "intent", "speech"],
    "additionalProperties": False,
}


def build_messages(question: str, camera_name: str, image_url: str, masked: dict[str, int]) -> list[dict]:
    hidden = ", ".join(f"{ {'face': '얼굴', 'label': '송장'}.get(k, k)} {v}곳" for k, v in masked.items()) or "없음"
    text = f"[카메라] {camera_name}\n[가린 영역] {hidden}\n[사용자 질문] {question}"
    return [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": [{"type": "text", "text": text}, {"type": "image_url", "image_url": {"url": image_url}}]},
    ]
