"""Whisper 초기 프롬프트 생성 — 어휘 사전(위치·장치·동작)으로 만든다.

상태: 검증됨 — 2026-11-06 small-base vs small-prompt 비교 (eval/results/stt_small-*)
Whisper 는 초기 프롬프트에 나온 단어 쪽으로 비슷한 소리를 받아 적는다 ('재습기' → '제습기').
평가 대본 문장을 그대로 넣지 않는다 (점수가 부풀려진다). 어휘 사전의 단어만 쓰므로 장치를 추가하면 프롬프트도 따라 바뀐다.
실행: python -m router.stt.prompt   → 컨테이너 --initial-prompt 에 넣을 문자열 출력
"""
from __future__ import annotations

from router.config import CONFIG_DIR
from router.nlu.lexicon import Lexicon

_VERBS = ["켜줘", "꺼줘", "열어줘", "닫아줘", "올려줘", "내려줘"]
_EXTRA = ["집안", "온도", "습도", "몇 도", "미세먼지"]


def _words(table: dict[str, tuple[str, ...]]) -> list[str]:
    seen: list[str] = []
    for surfaces in table.values():
        seen += [s for s in surfaces if len(s) >= 2 and s not in seen]
    return seen


def build_prompt(lex: Lexicon) -> str:
    places = ", ".join(_words(lex.areas))
    devices = ", ".join(_words(lex.kinds) + [w for w in _EXTRA if w not in _words(lex.kinds)])
    return f"스마트홈 음성 명령. 장소: {places}. 장치: {devices}. 동작: {', '.join(_VERBS)}."


if __name__ == "__main__":
    print(build_prompt(Lexicon.from_yaml(CONFIG_DIR / "lexicon_ko.yaml")))
