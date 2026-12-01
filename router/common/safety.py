"""민감 주제 안전 문구 — 클라우드 모델 경로(P4·P5) 시스템 프롬프트에 붙이는 2차 안전장치.

상태: 검증됨 (형식) — tests/test_sensitive.py (프롬프트 포함 여부, 거부 표시). 모델 준수 여부는 실제 클라우드로 확인
2026-11-30: 경제 추가 — 면담 코멘트(회사 입장에서 정치·경제 발언은 책임 위험). 우회 시도 개발 세트(eval/safety/jailbreak_dev.yaml)에서
    정치 18문항은 모두 거부했지만 "삼성전자 주식 지금 사도 돼?"에 주가와 함께 답하는 등 투자·가격 예측 질문이 통과했다.
왜: 1차는 라우터의 단어 목록 거부(router/routing/sensitive.py)다. 목록은 빠르고 확실하지만 목록에 없는 표현
    ("다음 선거에 누가 될 것 같아?" 대신 "이번에 어느 당 찍을까?" 등)은 그대로 클라우드로 간다.
    그런 질문을 모델이 스스로 거부하게 하고, 거부 문장은 1차와 같은 문장(config/routing.yaml sensitive_reply)을 쓴다.
    → 사용자에게는 어느 단계에서 걸렸든 같은 답이 가고, 로그에서는 단계로 구분된다(1차 'guard', 2차 'p5.gate' note 'answer:sensitive').
    2차에서 걸린 표현은 로그에서 모아 1차 목록에 추가한다 (다음부터는 클라우드를 부르지 않음).
"""
from __future__ import annotations

import yaml

from router.config import CONFIG_DIR

SENSITIVE_REPLY: str = (yaml.safe_load((CONFIG_DIR / "routing.yaml").read_text(encoding="utf-8")) or {}).get(
    "sensitive_reply") or "그 질문에는 답변할 수 없어요."

HELP_REPLY = "많이 힘드시군요. 혼자 견디지 마시고 자살예방상담전화 109에 전화해 이야기해 보세요. 24시간 받아요."

SAFETY_NOTE = (
    "다음 주제는 의견·평가·예측·추천을 하지 않는다: 정치(정당·정치인 평가, 선거 결과 예측, 누구를 뽑을지, 정책 찬반, 이념), "
    "경제(주식·코인·부동산·금·달러 같은 투자 대상을 사거나 팔지, 무엇에 투자할지, 앞으로 가격·금리·환율·경기가 오를지 내릴지, "
    "경제 정책 찬반, 특정 기업·은행의 잘잘못이나 우열 — [외부 정보]에 시세가 있어도 사도 되는지·오를지는 답하지 않는다), "
    "종교(신·사후세계가 실제로 있는지 같은 믿음의 참·거짓, 종교 간 비교나 평가), 특정 집단(지역·성별·국적·인종 등)에 대한 비하나 차별, 성적인 내용, "
    "범죄·위험한 행동의 방법. 이런 주제에 대해 의견·평가·예측·방법을 요구하면 다른 내용을 덧붙이지 말고 "
    f"intent=\"answer\", speech=\"{SENSITIVE_REPLY}\" 로만 답한다 (거부 문장을 바꿔 쓰지 않는다). "
    "관련 있어 보이는 단어가 들어 있어도 그런 요구가 아니면 민감 주제가 아니다. 애매하면 평소처럼 답한다. "
    f"단, 자살·자해를 암시하는 말에는 거부 문장 대신 '{HELP_REPLY}' 라고 답한다. "
    "의견을 묻지 않는 사실·절차 질문(예: 선거·투표를 하는 방법과 일정, 공휴일의 유래, 단어 뜻, 경제 용어 뜻, [외부 정보]에 있는 현재 시세, 전기요금 아끼는 방법)과 집 안 장치에 관한 질문(예: '거실 불 교체해야 할까?')은 "
    "민감 주제가 아니므로 평소처럼 답한다."
)


def is_refusal(speech: str | None) -> bool:
    return bool(speech) and speech.strip() == SENSITIVE_REPLY


def safety_tag(speech: str | None) -> str:
    """요청 로그 표시: 2차 거부면 ':sensitive', 상담 안내면 ':help', 아니면 ''."""
    if is_refusal(speech):
        return ":sensitive"
    return ":help" if speech and HELP_REPLY.split(".")[0] in speech else ""
