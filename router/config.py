"""설정 파일 위치와 실행 환경 값(.env).

상태: 검증됨 — tests/test_live_ha.py (실제 HA 토큰 로딩)
우선순위: 환경변수 > .env. 설정 파일 위치는 SIOT_ENV_FILE 로 바꿀 수 있다 (단위 테스트는 빈 파일을 보게 해서 실제 키·토큰을 읽지 않는다). HA_URL 기본값은 http://localhost:8123.
클라우드: OPENROUTER_API_KEY, OPENROUTER_MODEL(일반), OPENROUTER_WEB_MODEL(웹 검색용, 없으면 일반 모델 + 웹 플러그인),
         OPENROUTER_REASONING(추론 강도 low/medium/high, 없으면 모델 기본값).
요청 로그: SIOT_LOG_DIR (기본 data/logs). 경로 캐시: SIOT_CACHE_FILE (기본 data/route_cache.json).
집 위치: HOME_LAT, HOME_LON — HA 좌표를 소수 둘째 자리(약 1km)로 반올림한 값. 외부 날씨 API 에 정확한 좌표를 보내지 않는다.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
EVAL_DIR = ROOT / "eval"
ENV_FILE = ROOT / ".env"


def _read_env_file(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip("\"'")
    return out


def _float(v: str | None) -> float | None:
    return float(v) if v not in (None, "") else None


@dataclass(frozen=True)
class Settings:
    ha_url: str
    ha_token: str | None
    openrouter_key: str | None = None
    openrouter_model: str | None = None
    openrouter_web_model: str | None = None
    openrouter_reasoning: str | None = None
    home_lat: float | None = None
    home_lon: float | None = None
    log_dir: Path = ROOT / "data" / "logs"
    cache_file: Path = ROOT / "data" / "route_cache.json"

    @classmethod
    def load(cls, env_file: Path | None = None) -> "Settings":
        env_file = env_file or Path(os.environ.get("SIOT_ENV_FILE") or ENV_FILE)
        env = {**_read_env_file(env_file), **os.environ}
        return cls(ha_url=env.get("HA_URL", "http://localhost:8123"), ha_token=env.get("HA_TOKEN"),
                   openrouter_key=env.get("OPENROUTER_API_KEY"), openrouter_model=env.get("OPENROUTER_MODEL"),
                   openrouter_web_model=env.get("OPENROUTER_WEB_MODEL"),
                   openrouter_reasoning=env.get("OPENROUTER_REASONING") or None,
                   home_lat=_float(env.get("HOME_LAT")), home_lon=_float(env.get("HOME_LON")),
                   log_dir=Path(env.get("SIOT_LOG_DIR") or ROOT / "data" / "logs"),
                   cache_file=Path(env.get("SIOT_CACHE_FILE") or ROOT / "data" / "route_cache.json"))
