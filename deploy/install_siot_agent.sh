#!/usr/bin/env bash
# siot_agent 를 HA config 의 custom_components 로 복사하고 HA 를 재시작한다 (~/home-iot 를 바꾸므로 사람 승인 후 실행).
# 상태: 검증됨 — 2026-11-06 루빅파이 HA 2026.9.4 에 설치
# 실행: bash deploy/install_siot_agent.sh   → 그다음 HA 설정 > 기기 및 서비스 > 통합 추가 'SIOT Agent' (주소 http://127.0.0.1:8300)
set -euo pipefail
SRC="$(cd "$(dirname "$0")/.." && pwd)/ha/custom_components/siot_agent"
DST="$HOME/home-iot/homeassistant/custom_components/siot_agent"
sudo mkdir -p "$(dirname "$DST")"
sudo rm -rf "$DST"
sudo cp -r "$SRC" "$DST"
sudo find "$DST" -name __pycache__ -prune -exec rm -rf {} +
sudo docker restart homeassistant
echo "설치됨: $DST — HA 재시작 중"
