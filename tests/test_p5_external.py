"""P5 외부 정보 — 시계(한국 시간), 한국어 표현, Open-Meteo 파싱(가짜 응답), 캐시 갱신·만료·실패 처리.

상태: 검증됨 (전부 통과)
"""
from datetime import datetime, timedelta

from router.core.clock import KST, ko_time, local
from router.core.errors import CloudError
from router.external.korean_terms import pm10_grade, pm25_grade, weather_text
from router.external.providers.open_meteo import AIR_URL, AirQualityProvider, WeatherProvider
from router.external.store import ExternalInfoStore

NOW = datetime(2026, 11, 6, 13, 30, tzinfo=KST)


YAHOO_005930 = {"chart": {"result": [{"meta": {"currency": "KRW", "symbol": "005930.KS", "regularMarketPrice": 198900.0,
                                               "regularMarketChangePercent": 4.739, "regularMarketTime": 1794292219}}]}}


def fake_open_meteo(url: str, params: dict) -> dict:
    if "finance.yahoo.com" in url:
        return YAHOO_005930
    hours = [(datetime(2026, 11, 6) + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M") for h in range(48)]
    if url == AIR_URL:
        return {"current": {"time": "2026-11-06T13:00", "pm10": 95.0, "pm2_5": 40.0},
                "hourly": {"time": hours, "pm10": [50.0] * 24 + [20.0] * 24, "pm2_5": [20.0] * 24 + [10.0] * 24}}
    rain = [100] * 6 + [10] * 18 + [0] * 24
    return {"current": {"time": "2026-11-06T13:15", "temperature_2m": 7.8, "relative_humidity_2m": 42,
                        "weather_code": 0, "wind_speed_10m": 12.0},
            "hourly": {"time": hours, "temperature_2m": [5.0] * 24 + [1.0] * 12 + [8.0] * 12, "precipitation_probability": rain}}


def test_clock_and_terms():
    assert local("2026-11-06T13:15").utcoffset() == timedelta(hours=9)
    assert ko_time(NOW) == "11월 6일 오후 1시 30분"
    assert (pm10_grade(30), pm10_grade(81), pm25_grade(16), pm25_grade(80)) == ("좋음", "나쁨", "보통", "매우나쁨")
    assert weather_text(0) == "맑음" and weather_text(63) == "비"


def test_weather_provider_uses_remaining_hours_and_tomorrow():
    f = WeatherProvider(37.38, 126.67, fake_open_meteo).fetch(NOW)
    assert f.values["rain_prob_today_max"] == 10
    assert (f.values["tomorrow_min"], f.values["tomorrow_max"]) == (1.0, 8.0)
    assert "오늘 남은 시간 최고 강수확률 10%" in f.summary
    assert f.observed_at == datetime(2026, 11, 6, 13, 15, tzinfo=KST) and f.valid_until == NOW + timedelta(minutes=60)


def test_air_provider_grades():
    f = AirQualityProvider(37.38, 126.67, fake_open_meteo).fetch(NOW)
    assert f.values["pm10_grade"] == "나쁨" and f.values["pm25_grade"] == "나쁨"
    assert "PM10) 95.0㎍/㎥ 나쁨" in f.summary


class Counting:
    def __init__(self, fail=False):
        self.calls, self.fail = 0, fail

    def __call__(self, url, params):
        self.calls += 1
        if self.fail:
            raise CloudError("down")
        return fake_open_meteo(url, params)


def test_store_uses_cache_until_expiry_then_refetches(tmp_path):
    get = Counting()
    store = ExternalInfoStore([AirQualityProvider(37.38, 126.67, get)], tmp_path / "c.json")
    store.get(["air_quality"], NOW)
    store.get(["air_quality"], NOW + timedelta(minutes=30))
    assert get.calls == 1
    store.get(["air_quality"], NOW + timedelta(minutes=61))
    assert get.calls == 2


def test_store_failure_drops_stale_value(tmp_path):
    path = tmp_path / "c.json"
    ExternalInfoStore([AirQualityProvider(37.38, 126.67, Counting())], path).get(["air_quality"], NOW)
    failing = ExternalInfoStore([AirQualityProvider(37.38, 126.67, Counting(fail=True))], path)
    assert failing.get(["air_quality"], NOW + timedelta(hours=2)) == {"air_quality": None}
    assert failing.get(["weather"], NOW) == {}


def test_stock_provider_parses_price_and_change():
    from router.external.providers.stock import StockProvider
    now = datetime(2026, 11, 10, 20, 0, tzinfo=local("2026-11-10T20:00").tzinfo)
    f = StockProvider("삼성전자", "005930.KS", fake_open_meteo).fetch(now)
    assert f.topic == "stock:005930.KS" and f.values["price"] == 198900.0 and f.values["change_pct"] == 4.74
    assert f.summary.startswith("삼성전자 주가 198,900원, 전일 대비 +4.74%") and "비공식" in f.source.title
    assert f.is_fresh(now) and not f.is_fresh(now + timedelta(minutes=11))
