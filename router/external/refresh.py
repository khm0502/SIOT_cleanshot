"""외부 정보 1회 갱신 — 1시간 타이머(systemd timer / cron)가 실행한다.

상태: 검증됨 — 실제 실행으로 data/external_cache.json 갱신 확인 (2026-11-06). 루빅파이 crontab 에 매시 5분으로 등록되어 있다
실행: python -m router.external.refresh   → data/external_cache.json 갱신, 주제별 요약 출력
타이머 등록 예 (crontab -e):  5 * * * * cd ~/SIOT_cleanshot && .venv/bin/python -m router.external.refresh
"""
from __future__ import annotations

from router.config import Settings
from router.core.clock import now
from router.external.factory import build_store


def main() -> None:
    for topic, fact in build_store(Settings.load()).refresh_all(now()).items():
        print(topic, "→", fact.summary if fact else "받기 실패")


if __name__ == "__main__":
    main()
