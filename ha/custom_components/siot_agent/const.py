"""siot_agent 상수 — 도메인, Router 서버 주소 기본값, 시간 제한, 오류 문구.

상태: 검증됨 — 2026-11-06 HA 2026.9.4 (Agent.md §6.3)
시간 제한 20초: 클라우드 경로(P4 이미지 약 4초, P5 웹 약 6초)보다 넉넉하게. 넘으면 오류 문구로 답한다.
"""
DOMAIN = "siot_agent"
CONF_URL = "url"
DEFAULT_URL = "http://127.0.0.1:8300"
TIMEOUT_S = 20
MSG_UNAVAILABLE = "지금은 스마트홈 서버에 연결할 수 없어요."
