"""외부 정보 저장소 조립 — 설정(config/external.yaml)과 집 위치(HOME_LAT/LON)로 제공자를 만든다.

상태: 검증됨 — tests/test_p5_cloud_direct.py
제공자 교체(Open-Meteo → 기상청·에어코리아)는 여기서만 한다.
집 위치가 없으면 날씨·미세먼지 제공자를 만들지 않는다. 주가 제공자(config/external.yaml stocks)는 위치와 무관하게 만든다 (2026-11-10).
"""
from __future__ import annotations

from pathlib import Path

import yaml

from router.config import CONFIG_DIR, ROOT, Settings
from router.external.providers.base import GetJson, http_get_json
from router.external.providers.open_meteo import AirQualityProvider, WeatherProvider
from router.external.providers.stock import StockProvider
from router.external.store import ExternalInfoStore

CACHE = ROOT / "data" / "external_cache.json"


def load_external_config() -> dict:
    return yaml.safe_load((CONFIG_DIR / "external.yaml").read_text(encoding="utf-8"))


def build_store(settings: Settings, get: GetJson | None = None, cache: Path = CACHE) -> ExternalInfoStore:
    cfg = load_external_config()
    ttl = cfg["refresh_minutes"]
    get = get or http_get_json()
    providers = []
    if settings.home_lat is not None and settings.home_lon is not None:
        lat, lon = settings.home_lat, settings.home_lon
        providers += [WeatherProvider(lat, lon, get, ttl), AirQualityProvider(lat, lon, get, ttl)]
    names: dict[str, str] = {}
    for name, sym in (cfg.get("stocks") or {}).items():
        names.setdefault(sym, name)  # 같은 종목의 별칭은 첫 이름으로 표시
    providers += [StockProvider(name, sym, get) for sym, name in names.items()]
    return ExternalInfoStore(providers, cache)
