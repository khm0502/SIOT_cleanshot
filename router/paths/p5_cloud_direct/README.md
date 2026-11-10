# router/paths/p5_cloud_direct — 집 밖 정보가 필요한 질문을 클라우드 LLM 으로 답하는 경로 (P5 CLOUD_DIRECT)

## 하는 일
"오늘 미세먼지 어때? 창문 열어놔도 돼?", "삼성전자 주가 올랐어?"처럼 집 안 장치만으로는 답할 수 없는 질문을 처리한다.
날씨·미세먼지처럼 자주 묻는 주제는 미리 받아 둔 API 사실(캐시)로 답하고(**API 모드**),
그 밖의 드문 질문은 웹 검색이 가능한 모델이 찾아서 출처와 함께 답한다(**웹 모드**).
두 모드 모두 클라우드로 보내도 되는 집 상태만 함께 보낸다. P5 는 장치를 제어하지 않는다.
전체 명세는 [Agent.md §6.13](../../../Agent.md), 외부 정보 캐시는 [router/external](../../external/README.md).

## 동작 원리
```
발화 ─▶ p5.topics: api_topics_in() ─┬─ 주제 있음 → API 모드: store.get(topics) → facts_text + home_text
                                    └─ 주제 없음 → 웹 모드:  home_text 만
     ─▶ p5.llm: llm(web).chat_json(build_messages(...), schema(web))
     ─▶ p5.gate: ExternalAnswer 파싱 → 규칙 → RouteOutput → 공통 검증기
```
1. **주제 분류** (`topics.api_topics_in`): 발화와 `config/external.yaml` 의 `api_topics` 표현을 모두 `compact()`(공백 제거) 한 뒤,
   표현이 발화에 부분 문자열로 들어 있는 주제를 고른다. 예: "내일 비 와?" → `["weather"]`, "오늘 미세먼지 어때?" → `["air_quality"]`,
   "삼성전자 주가 올랐어?" → `[]`. 결과가 빈 목록이면 `web = True` 다. trace note 는 `"web"` 또는 `"weather,air_quality"` 처럼 남는다.
   현재 표현 목록: weather = 날씨, 비 와, 비 오, 눈 와, 우산, 기온, 강수, 바람, 맑, 흐려 등 / air_quality = 미세먼지, 초미세먼지, 공기 질, 대기질, 황사, 환기해도.
2. **컨텍스트 만들기** (`context.py`, `CloudDirectPath._context`):
   - 집 상태 `home_text()`: `config/external.yaml` 의 `cloud_shareable_kinds` = `[light, fan, window, temperature, humidity]` 에 해당하는 장치만
     (`shareable_devices()` 가 조립 시점에 catalog 에서 골라 둠) `ContextStore.current_states()` 로 **현재 상태만** 읽어
     `- 거실 창문: 열림` 같은 줄로 적는다(`state_label` 로 한국어화, 값이 없으면 '알 수 없음'). 재실(presence) 센서와 상태 이력은 보내지 않는다 — 재실은 생활 패턴이기 때문이다.
   - 외부 사실 `facts_text()` (API 모드만): 맨 앞에 `현재 시각: 11월 6일 오후 8시 15분` (한국 시간 `ko_time(now())`), 그 아래 `[외부 정보]` 와 주제마다 한 줄.
     사실이 있으면 `- <ExternalFact.summary> (관측 <observed_at>, 출처 Open-Meteo)`, 받기에 실패해 `None` 이면 `- <topic>: 정보 없음 (받기 실패)`.
     `store.get()` 은 유효 기한(`valid_until`)이 지난 캐시를 그 자리에서 다시 받고, 실패하면 오래된 값 대신 `None` 을 준다.
   - API 모드는 `[외부 정보]` 블록 + 빈 줄 + `[집 상태 (현재)]` 블록 순서이고, 웹 모드에는 `[외부 정보]` 블록이 없다.
3. **LLM 선택** (`factory._llm_picker`): `pick(web)` 이 처음 불릴 때 모델을 만들어 `{False: 일반, True: 웹}` 딕셔너리에 캐시한다.
   - 일반: `OpenRouterLLM(openrouter_key, openrouter_model)`.
   - 웹: `OPENROUTER_WEB_MODEL` 이 있으면 그 모델, 없으면 일반 모델 + `extra={"plugins": [{"id": "web"}]}` (OpenRouter 웹 검색 플러그인).
4. **호출**: `build_messages(question, context, web)` → `[system(SYSTEM_API 또는 SYSTEM_WEB), user("<컨텍스트>\n\n[사용자 질문]\n<발화>")]`, 스키마는 `schema(web)`.
5. **게이트** (`gate.py`) → 통과하면 `RouteOutput(handoff=none, intent=answer, speech)`. trace `p5.gate` note 에 출처 URL 들(`; ` 로 연결), 없으면 `as_of` 를 남긴다.

## 프롬프트 (`prompt.py`, `PROMPT_VERSION = "p5-v2"`)
- 공통: 한국어 1~2문장을 `speech` 에. `[집 상태]` 는 지금 장치 상태이며, 집 관련 조언(창문을 닫을지 등)은 집 상태와 외부 정보를 함께 보고 판단한다. 전사문 오타 안내(`TRANSCRIPT_NOTE`, p5-v2 에서 추가).
- API 모드(`SYSTEM_API`): `[외부 정보]` 에 있는 사실만 근거로 답하고, '정보 없음' 항목은 모른다고 말하며, 수치를 지어내지 않는다. 출력 `{handoff, intent, speech, as_of}`.
- 웹 모드(`SYSTEM_WEB`): 웹 검색으로 찾고 근거 페이지를 `sources` 에 제목·URL 로 1개 이상 넣는다. 근거가 없으면 모른다고 말하고 `sources` 를 비운다(→ 게이트에서 탈락).
- `schema(web)`: `handoff` enum `["none"]`, `intent` enum `["answer"]`, `speech`, `as_of` 문자열이 필수이고, 웹 모드에는 `sources: [{title, url}]` 가 추가로 필수다. `additionalProperties: False`.

## 파일
| 파일 | 역할 | 구현 방식 |
|---|---|---|
| [topics.py](topics.py) | API 주제 분류 | `compact()` 후 부분 문자열 포함 검사, 순서는 설정 파일의 주제 순서 |
| [context.py](context.py) | 집 상태·외부 사실을 텍스트로 | `shareable_devices` (kind 필터), `home_text`, `facts_text` (관측 시각·출처 포함) |
| [prompt.py](prompt.py) | 두 모드 프롬프트·스키마 | `SYSTEM_API`/`SYSTEM_WEB`, `schema(web)` |
| [gate.py](gate.py) | 모델 원문 검사·변환 | `ExternalAnswer.model_validate_json` → 출처 규칙 → `RouteOutput` → `Validator.validate` |
| [path.py](path.py) | `CloudDirectPath.run()` | trace `p5.topics → p5.context → p5.llm → p5.gate` |
| [factory.py](factory.py) | 조립 | `load_external_config()`, `build_store()`, `_llm_picker()` (지연 생성). 테스트는 `llm`/`web_llm`/`get`/`cache` 를 주입 |

## 거절·실패 조건
모두 `PathRejected` 다.
- LLM 호출의 `CloudError` (키·모델 없음 포함) → `"클라우드 LLM 실패: ..."`.
- JSON·스키마 오류 (`ExternalAnswer`: 다른 필드 금지, `speech` 1~300자, `sources` 최대 8개) → `"P5 출력 형식 오류: ..."`.
- 웹 모드인데 `sources` 가 비었음 → `"웹 검색 답변에 출처 없음"` (근거 없는 답 방지).
- 어느 모드든 출처 URL 이 `http://` 또는 `https://` 로 시작하지 않음 → `"출처 URL 형식 오류"`.
- 공통 검증기 오류 → 오류 문장들을 `; ` 로 이어서 거절.
- 외부 API 받기 실패는 거절이 아니다. 해당 주제를 '정보 없음'으로 적고 모델에게 모른다고 말하게 한다.
- 집 좌표(`HOME_LAT/HOME_LON`)가 없으면 제공자가 없는 저장소가 만들어지고 `store.get()` 이 빈 딕셔너리를 돌려준다.
  이때 `[외부 정보]` 블록에는 주제 줄이 하나도 없다('정보 없음' 줄도 적히지 않음 — `factory.py` 독스트링의 "'정보 없음'으로 처리"와 실제 출력이 다르다).

## 검증 상태
- `tests/test_p5_cloud_direct.py` (가짜 LLM·가짜 Open-Meteo): 주제 분류, 게이트 거절 3종(출처 없음·ftp URL·빈 speech),
  API 모드에서 컨텍스트에 `PM10) 95.0㎍/㎥ 나쁨`, `- 창문: 열림` 이 들어가고 '재실'은 들어가지 않는지, 웹 모드에 `[외부 정보]` 가 없고 출처가 trace 에 남는지, LLM 미설정 시 거절을 확인한다.
- 실제 클라우드 모델의 답 품질은 모델 확정 후 측정한다(미검증).
