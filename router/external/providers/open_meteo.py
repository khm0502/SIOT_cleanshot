"""Open-Meteo 제공자 — 날씨(현재·내일), 미세먼지(현재·내일). 무료, 키 불필요.

상태: 검증됨 — tests/test_p5_external.py (가짜 응답), 실제 Open-Meteo 응답 파싱 확인 (2026-11-06)
좌표는 HOME_LAT/HOME_LON (약 1km 로 반올림된 값). 시간대 Asia/Seoul — API 시각은 router/core/clock.local 로 한국 시간을 붙인다.
'오늘 강수확률'은 지금 시각 이후만 본다 (지난 새벽 비가 섞여 100% 로 나왔던 문제, 2026-11-06).
미세먼지는 관측소 측정값이 아니라 CAMS 예측 모델 값이다 → 정확도가 필요하면 에어코리아 제공자로 바꾼다.
요약 문장은 LLM 컨텍스트에 그대로 들어간다.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from router.core.clock import local
from router.external.korean_terms import pm10_grade, pm25_grade, weather_text
from router.external.providers.base import GetJson
from router.external.schemas import ExternalFact, Source

WEATHER_URL = "https://api.open-meteo.com/v1/forecast"
AIR_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"


def _hours(data: dict, day: datetime, after: datetime | None = None) -> dict[str, list]:
    times = [local(t) for t in data["hourly"]["time"]]
    start = after.replace(minute=0, second=0, microsecond=0) if after else None
    idx = [i for i, t in enumerate(times) if t.date() == day.date() and (start is None or t >= start)]
    return {k: [v[i] for i in idx if v[i] is not None] for k, v in data["hourly"].items() if k != "time"}


class _Base:
    def __init__(self, lat: float, lon: float, get: GetJson, ttl_minutes: int = 60):
        self._lat, self._lon, self._get, self._ttl = lat, lon, get, ttl_minutes

    def _params(self, current: str, hourly: str) -> dict:
        return {"latitude": self._lat, "longitude": self._lon, "current": current, "hourly": hourly,
                "forecast_days": 2, "timezone": "Asia/Seoul"}

    def _fact(self, topic, summary, values, url, data, now) -> ExternalFact:
        return ExternalFact(topic=topic, summary=summary, values=values, source=Source(title="Open-Meteo", url=url),
                            observed_at=local(data["current"]["time"]), fetched_at=now,
                            valid_until=now + timedelta(minutes=self._ttl))


class WeatherProvider(_Base):
    topic = "weather"

    def fetch(self, now: datetime) -> ExternalFact:
        d = self._get(WEATHER_URL, self._params("temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m",
                                                "temperature_2m,precipitation_probability"))
        c, tm = d["current"], _hours(d, now + timedelta(days=1))
        rain_today = max(_hours(d, now, after=now)["precipitation_probability"] or [0])
        values = {"temp": c["temperature_2m"], "humidity": c["relative_humidity_2m"], "weather": weather_text(c["weather_code"]),
                  "wind": c["wind_speed_10m"], "rain_prob_today_max": rain_today,
                  "tomorrow_min": min(tm["temperature_2m"] or [None]), "tomorrow_max": max(tm["temperature_2m"] or [None]),
                  "rain_prob_tomorrow_max": max(tm["precipitation_probability"] or [0])}
        summary = (f"현재 바깥 기온 {values['temp']}°C, 습도 {values['humidity']}%, {values['weather']}, 바람 시속 {values['wind']}km. "
                   f"오늘 남은 시간 최고 강수확률 {rain_today}%. 내일 기온 {values['tomorrow_min']}~{values['tomorrow_max']}°C, "
                   f"최고 강수확률 {values['rain_prob_tomorrow_max']}%.")
        return self._fact(self.topic, summary, values, WEATHER_URL, d, now)


class AirQualityProvider(_Base):
    topic = "air_quality"

    def fetch(self, now: datetime) -> ExternalFact:
        d = self._get(AIR_URL, self._params("pm10,pm2_5", "pm10,pm2_5"))
        c, tm = d["current"], _hours(d, now + timedelta(days=1))
        pm10, pm25 = c["pm10"], c["pm2_5"]
        t10, t25 = max(tm["pm10"] or [None]), max(tm["pm2_5"] or [None])
        values = {"pm10": pm10, "pm25": pm25, "pm10_grade": pm10_grade(pm10), "pm25_grade": pm25_grade(pm25),
                  "tomorrow_pm10_max": t10, "tomorrow_pm25_max": t25}
        summary = (f"현재 미세먼지(PM10) {pm10}㎍/㎥ {pm10_grade(pm10)}, 초미세먼지(PM2.5) {pm25}㎍/㎥ {pm25_grade(pm25)}. "
                   f"내일 최고 PM10 {t10} {pm10_grade(t10)}, PM2.5 {t25} {pm25_grade(t25)}. (예측 모델 값, 환경부 등급 기준)")
        return self._fact(self.topic, summary, values, AIR_URL, d, now)
