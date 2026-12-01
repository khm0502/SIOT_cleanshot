# router/external — 날씨·미세먼지 같은 외부 정보를 API 로 받아 1시간 캐시해 두고, P5 에 사실로 건넨다

> **2026-11-10 변경**: 주가 제공자 `providers/stock.py`(`StockProvider`, Yahoo Finance chart API — 키 불필요, **비공식**) 추가. 종목은 `config/external.yaml stocks`(이름 → 종목 코드), 주제 이름은 `stock:<코드>`, 유효 기한 10분. 주가 제공자는 집 위치와 무관하게 만든다(`factory.build_store`). 웹 검색을 뺀 대신 자주 묻는 정보만 API로 받는다. 테스트: `tests/test_p5_external.py::test_stock_provider_parses_price_and_change`.

## 하는 일
P5 경로([router/paths/p5_cloud_direct](../paths/p5_cloud_direct/README.md))의 **API 모드**가 쓰는 외부 정보 저장소다.
주제(topic)마다 제공자(provider)가 외부 API 를 불러 한국어 요약이 붙은 `ExternalFact` 를 만들고,
저장소가 그것을 `data/external_cache.json` 에 유효 기한과 함께 저장한다. 질문이 오면 신선한 캐시를 돌려주고, 기한이 지났으면 그 자리에서 다시 받는다.
지금 제공자는 Open-Meteo(무료, 키 불필요) 하나이고, 주제는 `weather` 와 `air_quality` 두 가지다.
하위 폴더 [providers/](providers/) 도 이 문서에서 함께 설명한다.

## 동작 원리
```
config/external.yaml(refresh_minutes=60) + .env(HOME_LAT/HOME_LON)
      │ factory.build_store()
      ▼
ExternalInfoStore([WeatherProvider, AirQualityProvider], data/external_cache.json)
      ├─ get(topics, now)   ← P5 질문 시: 기한 지난 주제만 다시 받음
      └─ refresh_all(now)   ← 매시 5분 cron: python -m router.external.refresh (강제로 모두 다시 받음)
```
1. **조립** (`factory.build_store`): `config/external.yaml` 의 `refresh_minutes`(60)를 TTL 로 쓴다.
   `settings.home_lat/home_lon` 이 없으면 제공자 없이 저장소를 만든다(→ 어떤 주제도 받지 않음).
   있으면 `http_get_json()`(또는 테스트가 주입한 가짜 `get`)으로 `WeatherProvider`·`AirQualityProvider` 를 만든다. 제공자 교체(기상청·에어코리아)는 이 파일에서만 한다.
2. **좌표**: 코드는 `HOME_LAT/HOME_LON` 값을 그대로 보낸다. 반올림은 코드가 하지 않고, HA 좌표를 소수 둘째 자리(약 1km)로 반올림한 값을 `.env` 에 넣어 두는 방식이다(`router/config.py` 독스트링, Agent.md §6.13). 정확한 좌표를 외부로 보내지 않기 위해서다.
3. **API 호출** (`providers/base.http_get_json`): `url?urlencode(params)` 로 GET 하고(User-Agent `siot-router`, 타임아웃 8초) JSON 을 파싱한다.
   공통 파라미터(`open_meteo._Base._params`): `latitude`, `longitude`, `current`, `hourly`, `forecast_days=2`, `timezone="Asia/Seoul"`.
4. **시간대 처리**: Open-Meteo 는 `timezone=Asia/Seoul` 로 시간대 표시 없는 현지 시각 문자열을 준다. `router/core/clock.local()` 이 여기에 KST 를 붙인다.
   루빅파이 시스템 시계가 UTC 라서, `now()` 도 항상 `datetime.now(Asia/Seoul)` 을 쓴다(UTC 그대로면 오늘/내일·캐시 판단이 9시간 어긋남).
   `_hours(data, day, after)` 는 `hourly.time` 을 KST 로 바꾼 뒤 날짜가 `day` 와 같고(`after` 가 있으면 그 시각의 정시 이후인) 인덱스만 골라, 각 hourly 변수에서 `None` 을 뺀 목록을 만든다.
5. **날씨** (`WeatherProvider`, `https://api.open-meteo.com/v1/forecast`):
   - `current = temperature_2m, relative_humidity_2m, weather_code, wind_speed_10m`, `hourly = temperature_2m, precipitation_probability`.
   - 오늘 강수확률은 **지금 시각 이후** 시간만의 최댓값이다(지난 새벽 비가 섞여 100% 로 나왔던 문제, 2026-11-06). 내일은 내일 날짜 시간들의 기온 최소·최대, 강수확률 최대.
   - `values`: `temp, humidity, weather(한국어), wind, rain_prob_today_max, tomorrow_min, tomorrow_max, rain_prob_tomorrow_max`.
   - 요약 형식(숫자는 예시, 2026-11-30 바람은 'km/h' 대신 '시속 …km' — 모델이 한글로 옮기며 '초속'으로 잘못 씀): `현재 바깥 기온 12.3°C, 습도 60%, 흐림, 바람 시속 8km. 오늘 남은 시간 최고 강수확률 30%. 내일 기온 8~15°C, 최고 강수확률 20%.`
6. **미세먼지** (`AirQualityProvider`, `https://air-quality-api.open-meteo.com/v1/air-quality`):
   - `current = pm10,pm2_5`, `hourly = pm10,pm2_5`. 내일 최댓값을 함께 낸다. 값은 관측소가 아니라 **CAMS 예측 모델 값**이다.
   - 요약 예: `현재 미세먼지(PM10) 95.0㎍/㎥ 나쁨, 초미세먼지(PM2.5) ... (예측 모델 값, 환경부 등급 기준)`.
7. **사실 만들기** (`_Base._fact`): `source = Source(title="Open-Meteo", url=<API URL>)`, `observed_at = local(current.time)`, `fetched_at = now`, `valid_until = now + TTL(60분)`.
8. **캐시** (`store.ExternalInfoStore.refresh`): 파일 전체를 읽어 주제마다
   - 캐시가 있고 `now < valid_until` 이며 강제 갱신이 아니면 캐시를 쓴다.
   - 아니면 제공자 `fetch(now)` 를 부른다. 성공하면 캐시를 바꾸고, `CloudError`·`KeyError`·`ValueError` 가 나면 **그 주제를 캐시에서 지우고 `None`** 을 돌려준다(오래된 값을 쓰지 않음 → P5 컨텍스트에 '정보 없음').
   - 끝나면 파일을 다시 쓴다(`model_dump(mode="json")`, UTF-8). 이 파일은 Router 와 cron 이 함께 쓴다.
   - `get()` 은 제공자가 있는 주제만 넘기므로, 제공자가 없는 주제는 결과 딕셔너리에서 빠진다.

## 데이터 구조 (`schemas.py`, 모두 pydantic, `extra="forbid"`)
- `Source`: `title`, `url` (둘 다 1자 이상).
- `ExternalFact`: `topic`, `summary`(LLM 컨텍스트에 그대로 들어가는 한국어 요약), `values`(수치·문자열 딕셔너리), `source`,
  `observed_at`, `fetched_at`, `valid_until`. `is_fresh(now)` = `now < valid_until`. 관측 시각과 유효 기한은 오래된 정보로 답하지 않으려고 반드시 남긴다.
- `ExternalAnswer`(P5 모델 출력): `handoff="none"`, `intent="answer"`, `speech`(1~300자), `sources`(최대 8개), `as_of`(모델이 말하는 기준 시각, 선택).

## 한국어 표현 (`korean_terms.py`)
- 미세먼지 등급(환경부 기준, ㎍/㎥, 값 이하이면 그 등급): PM10 `≤30 좋음 / ≤80 보통 / ≤150 나쁨 / 그 위 매우나쁨`,
  PM2.5 `≤15 좋음 / ≤35 보통 / ≤75 나쁨 / 그 위 매우나쁨`. 값이 `None` 이면 등급도 `None`.
- 날씨(WMO `weather_code`): 0 맑음, 1 대체로 맑음, 2 구름 조금, 3 흐림, 45·48 안개, 51·53·55·56·57 이슬비, 61·63·65·66·67 비,
  71·73·75·77 눈, 80·81·82 소나기, 85·86 눈 소나기, 95·96·99 뇌우. 표에 없으면 `코드 N`, `None` 이면 `알 수 없음`.

## 파일
| 파일 | 역할 | 구현 방식 |
|---|---|---|
| [schemas.py](schemas.py) | `Source`, `ExternalFact`, `ExternalAnswer` | pydantic, 다른 필드 금지 |
| [store.py](store.py) | 주제별 캐시·만료 시 재수신 | JSON 파일, `valid_until` 비교, 실패 시 주제 제거 |
| [factory.py](factory.py) | 저장소 조립 | `external.yaml` TTL, 좌표 없으면 제공자 없음, `CACHE = data/external_cache.json` |
| [refresh.py](refresh.py) | 1회 강제 갱신 (cron 용) | `build_store(Settings.load()).refresh_all(now())`, 주제별 요약 또는 "받기 실패" 출력 |
| [korean_terms.py](korean_terms.py) | 수치 → 한국어 | 등급 표 `(상한, 이름)`, WMO 코드 표 |
| [providers/base.py](providers/base.py) | `InfoProvider` 프로토콜, `http_get_json` | urllib GET, 8초, 오류 → `CloudError` |
| [providers/open_meteo.py](providers/open_meteo.py) | 날씨·미세먼지 제공자 | 위 5~7 단계 |

## 거절·실패 조건
- 네트워크 오류·타임아웃·JSON 파싱 오류 → `http_get_json` 이 `CloudError` 로 바꾼다. 응답 필드가 빠지면 `KeyError`, 형식이 틀리면 `ValueError`(pydantic 검증 오류 포함).
  세 경우 모두 저장소가 잡아 그 주제를 `None` 으로 만든다. 예외가 P5 로 올라가지 않는다.
- 캐시 파일이 없으면 빈 캐시로 시작한다. (캐시 파일 자체가 깨졌을 때의 처리는 따로 없다 — `_load` 의 JSON·검증 오류는 잡지 않는다.)

## 검증 상태
- `tests/test_p5_external.py`: KST 시각·등급·WMO 표현, 날씨 제공자가 남은 시간·내일만 보는지, 미세먼지 등급,
  캐시가 30분 뒤엔 재사용되고 61분 뒤엔 다시 받는지, 받기 실패 시 오래된 값을 버리고 `None` 인지 확인한다.
- 실제 Open-Meteo 호출·파싱과 `refresh` 실행으로 캐시 파일 갱신 확인(2026-11-06). Agent.md §6.13 에 따르면 루빅파이 crontab 에 매시 5분 등록되어 있다(로그 `data/logs/external_refresh.log`). `refresh.py` 독스트링에는 "타이머 등록은 아직"이라고 되어 있어 문서끼리 다르다.
