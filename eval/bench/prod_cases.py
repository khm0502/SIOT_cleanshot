"""운영 구성 경로별 레이턴시 측정 케이스 (eval/bench/prod.py 가 쓴다).

상태: 검증됨 — 2026-11-07
turns: 회차마다 번갈아 쓰는 대화 목록. 대화 하나는 발화 목록(두 번째 발화부터 같은 conversation_id — 확인 질문 흐름).
setup: 회차 전 장치 상태 맞추기(측정 제외). cloud=True 면 반복 횟수를 --cloud-n 으로(요금).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from eval.bench.runner import wait_state

BULB = "light.bedroom_bulb"
GROUP = "light.living_test_light"


def bulb(state: str) -> Callable:
    def setup(ha):
        ha.call_service("light", f"turn_{state}", {"entity_id": BULB})
        wait_state(ha, BULB, state)
        wait_state(ha, GROUP, state)
    return setup


@dataclass
class Case:
    name: str
    path: str
    turns: list[list[str]]
    setup: Callable | None = None
    cloud: bool = False
    notes: str = ""


CASES = [
    Case("p1_control", "P1", [["침실 불 켜줘"], ["침실 불 꺼줘"]], notes="켜기/끄기 번갈아, 실제 전구"),
    Case("p1_query", "P1", [["침실 불 꺼졌어?"]]),
    Case("p2_turn_off_on", "P2", [["켜져 있는 거 다 꺼줘"]], setup=bulb("on"), notes="전구 + 거실 그룹(같은 전구) 끄기"),
    Case("p2_clarify", "P2", [["불 꺼줘", "응"]], setup=bulb("on"), notes="되묻기(continue_conversation) → '응' 으로 실행, 2턴"),
    Case("p4_parcel", "P4", [["현관에 택배 왔어?"]], cloud=True, notes="합성 현관 이미지(카메라 대용), 새 마스킹 + 실제 VLM"),
    Case("p5_api", "P5", [["오늘 미세먼지 어때? 창문 열어놔도 돼?"]], cloud=True, notes="API 모드(캐시 사실 + LLM)"),
    Case("p5_web", "P5", [["지금 강남역까지 차 많이 막혀?"]], cloud=True, notes="웹 모드(웹 검색 LLM)"),
]
