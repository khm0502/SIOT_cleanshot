"""외부 정보 저장소 조립 — 설정(config/external.yaml)과 집 위치(HOME_LAT/LON)로 제공자를 만든다.

상태: 검증됨 — tests/test_p5_cloud_direct.py
제공자 교체(Open-Meteo → 기상청·에어코리아)는 여기서만 한다.
집 위치가 없으면 제공자 없이 만든다 → API 주제는 '정보 없음'으로 처리된다.
"""
from __future__ import annotations

from pathlib import Path

import yaml

from router.config import CONFIG_DIR, ROOT, Settings
from router.external.providers.base import GetJson, http_get_json
from router.external.providers.open_meteo import AirQualityProvider, WeatherProvider
from router.external.store import ExternalInfoStore

CACHE = ROOT / "data" / "external_cache.json"


def load_external_config() -> dict:
    return yaml.safe_load((CONFIG_DIR / "external.yaml").read_text(encoding="utf-8"))


def build_store(settings: Settings, get: GetJson | None = None, cache: Path = CACHE) -> ExternalInfoStore:
    ttl = load_external_config()["refresh_minutes"]
    if settings.home_lat is None or settings.home_lon is None:
        return ExternalInfoStore([], cache)
    get = get or http_get_json()
    lat, lon = settings.home_lat, settings.home_lon
    return ExternalInfoStore([WeatherProvider(lat, lon, get, ttl), AirQualityProvider(lat, lon, get, ttl)], cache)
