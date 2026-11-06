"""Router 서버 실행 — python -m router.server [--host 127.0.0.1 --port 8300]

상태: 검증됨 — 2026-11-06 루빅파이 (deploy/siot-router.service)
기본은 127.0.0.1 에만 연다: HA 컨테이너가 host 네트워크라 localhost 로 닿고, 집 밖·LAN 에는 열지 않는다(인증 없음).
"""
from __future__ import annotations

import argparse
import logging

import uvicorn

from router.bootstrap import build_assistant
from router.server.app import create_app


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8300)
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO)
    uvicorn.run(create_app(build_assistant()), host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
