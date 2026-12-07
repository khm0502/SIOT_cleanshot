"""Router 서버 실행 — python -m router.server [--host 127.0.0.1 --port 8300]

상태: 검증됨 — 2026-11-06 루빅파이 (deploy/siot-router.service)
시작할 때 응답 음성 미리 합성을 백그라운드로 한 번 돌린다 (2026-11-20, router/common/tts_warm.py).
기본은 127.0.0.1 에만 연다: HA 컨테이너가 host 네트워크라 localhost 로 닿고, 집 밖·LAN 에는 열지 않는다(인증 없음).
마스킹 화면(클라우드로 보낸 마스킹본만, 읽기 전용)은 별도 포트로 연다: --preview-port 8301, 0 이면 끔 (router/privacy/preview.py).
"""
from __future__ import annotations

import argparse
import logging

import uvicorn

from router.bootstrap import build_assistant
from router.common.policy import Policy
from router.common.tts_warm import start_background, start_value_watch
from router.config import CONFIG_DIR, Settings
from router.core.catalog import Catalog
from router.privacy import preview
from router.server.app import create_app


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8300)
    ap.add_argument("--preview-port", type=int, default=8301)
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO)
    # 템플릿 응답 문장을 HA TTS 캐시에 미리 넣어 둔다 (첫 소리 0.61 → 0.08초, router/common/tts_warm.py)
    catalog, settings = Catalog.from_yaml(CONFIG_DIR / "devices.yaml"), Settings.load()
    start_background(catalog, Policy.from_yaml(CONFIG_DIR / "policy.yaml"), settings)
    start_value_watch(catalog, settings)  # 온도·습도 조회 응답은 값이 바뀔 때마다 (2026-12-01)
    if args.preview_port:
        preview.serve("0.0.0.0", args.preview_port)
    uvicorn.run(create_app(build_assistant()), host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
