"""P5 주제 분류 — 발화가 API 로 받는 주제(날씨·미세먼지·등록 종목 주가)인지, API 로 못 받는 외부 정보 질문인지 가른다.

상태: 검증됨 — tests/test_p5_cloud_direct.py
표현 목록은 config/external.yaml (api_topics, stocks, stock_words, stock_hints, unsupported_external). 띄어쓰기를 무시하고 찾는다.
웹 검색은 하지 않는다(2026-11-10). API 주제가 없고 unsupported_external 이나 주가 표현(종목 미등록)이 있으면 unsupported —
P5 는 클라우드 모델을 부르지 않고 고정 문구로 답한다.
단, judgement_words(사도 돼·오를까 같은 판단·예측 표현, 2026-11-30)가 있으면 unsupported 로 보지 않고 모델에 넘겨 민감 주제로 거부하게 한다.
"""
from __future__ import annotations

from router.nlu.normalize import compact


_PARTICLES = ("의", "는", "은", "이", "가", "도", "를", "을", "랑", "하고")


def _has(t: str, words) -> bool:
    return any(compact(w) in t for w in words or ())


def api_topics_in(text: str, api_topics: dict[str, list[str]]) -> list[str]:
    t = compact(text)
    return [topic for topic, words in api_topics.items() if _has(t, words)]


def stock_topics_in(text: str, cfg: dict) -> list[str]:
    t = compact(text)
    if not _has(t, [*(cfg.get("stock_words") or []), *(cfg.get("stock_hints") or [])]):
        return []
    tails = {"", *_PARTICLES, *(compact(w) for w in cfg.get("stock_words") or [])}
    found = []
    for tok in text.lower().split():
        for name, sym in (cfg.get("stocks") or {}).items():
            n = compact(name).lower()
            if tok.startswith(n) and tok[len(n):].rstrip("?!.,~") in tails:  # '카카오페이' 는 '카카오'가 아니다
                found.append(f"stock:{sym}")
    return list(dict.fromkeys(found))


def unsupported(text: str, cfg: dict) -> bool:
    t = compact(text)
    if _has(t, cfg.get("judgement_words")):
        return False
    return _has(t, cfg.get("unsupported_external")) or _has(t, cfg.get("stock_words"))
