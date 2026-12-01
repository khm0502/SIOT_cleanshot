"""시각 기준 — Router 전체가 쓰는 '지금'은 한국 시간(Asia/Seoul)이다.

상태: 검증됨 — tests/test_p5_external.py
루빅파이 시스템 시계는 UTC 다 (2026-11-06 확인). datetime.now() 를 그대로 쓰면 오늘/내일과 캐시 유효 판단이 9시간 어긋난다.
외부 API 의 시각 문자열(시간대 없음, 현지 시각)은 local() 로 한국 시간을 붙인다.
ko_time: '11월 6일 오후 8시 15분' 같은 한국어 표기 (LLM 컨텍스트용, P3·P5 공용).
"""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")


def now() -> datetime:
    return datetime.now(KST)


def local(iso: str) -> datetime:
    t = datetime.fromisoformat(iso)
    return t if t.tzinfo else t.replace(tzinfo=KST)


def ko_time(t: datetime) -> str:
    ampm = "오전" if t.hour < 12 else "오후"
    return f"{t.month}월 {t.day}일 {ampm} {t.hour % 12 or 12}시 {t.minute}분"


def ko_datetime(t: datetime) -> str:
    """'2026년 11월 30일 월요일 오후 7시 35분' — 클라우드 모델이 날짜·요일을 지어내지 않게 (2026-11-30)."""
    ampm = "오전" if t.hour < 12 else "오후"
    return f"{t.year}년 {t.month}월 {t.day}일 {'월화수목금토일'[t.weekday()]}요일 {ampm} {t.hour % 12 or 12}시 {t.minute}분"
