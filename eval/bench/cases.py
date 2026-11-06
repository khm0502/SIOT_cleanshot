"""경로별 측정 케이스 — 경로를 하나 끝낼 때마다 여기에 케이스를 추가한다.

상태: 검증됨 — P1, P2, P4·P5(로컬 구간) 케이스 실측 완료
P1: 켜기/끄기를 번갈아 실제 상태가 바뀌게 한다.
P2: '켜져 있는 거 다 꺼줘' — 매 회차 전에 전구를 켜 둔다(측정 제외). '다 꺼진 상태' 케이스도 따로 잰다.
P4: VLM 이 정해지기 전이라 로컬 구간만 (__main__ 이 가짜 VLM 을 넣는다).
P5: 클라우드 LLM 이 정해지기 전이라 로컬 구간만 (가짜 LLM, 외부 정보는 캐시 사용).
"""
from __future__ import annotations

from eval.bench.runner import Case, wait_state

BULB = "light.bedroom_bulb"
GROUP = "light.living_test_light"


def _bulb_target(text: str) -> tuple[str, str]:
    return BULB, "on" if "켜" in text and "켜져" not in text and "켜진" not in text else "off"


def _set_bulb(state: str):
    def setup(ha, _text):
        ha.call_service("light", f"turn_{state}", {"entity_id": BULB})
        wait_state(ha, BULB, state)
        wait_state(ha, GROUP, state)
    return setup


CASES: dict[str, list[Case]] = {
    "P1": [
        Case("control_bedroom", ["침실 불 켜줘", "침실 불 꺼줘"], reflect=_bulb_target),
        Case("control_living_group", ["거실 불 켜줘", "거실 불 꺼줘"], reflect=_bulb_target),
        Case("query_bedroom", ["침실 불 꺼졌어?"]),
    ],
    "P2": [
        Case("turn_off_whatever_is_on", ["켜져 있는 거 다 꺼줘"], setup=_set_bulb("on"), reflect=_bulb_target,
             notes="전구 + 거실 그룹(같은 전구) 2개 끄기. 환풍기 플러그는 unavailable 이라 후보에서 제외"),
        Case("nothing_on", ["켜져 있는 거 다 꺼줘"], setup=_set_bulb("off"),
             notes="대상 0개 → '켜져 있는 장치가 없어요.' (HA 서비스 호출 없음)"),
    ],
    "P5": [
        Case("api_mode_air", ["오늘 미세먼지 어때? 창문 열어놔도 돼?"],
             notes="클라우드 LLM 미정 — 가짜 LLM. 주제 분류 + 캐시(1시간 갱신) 사실 + 실제 HA 장치 상태 읽기만 측정"),
    ],
    "P4": [
        Case("parcel_local_stages", ["현관에 택배 왔어?"],
             notes="VLM 미정 — 가짜 VLM(즉시 응답)으로 카메라·마스킹·인코딩 로컬 구간만 측정. 이미지 1280x720 → 1024"),
    ],
}
