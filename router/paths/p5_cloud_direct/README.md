# router/paths/p5_cloud_direct/ — 처음 보는 입력을 클라우드 LLM이 처리하는 경로 (P5)

> **2026-11-20 — 민감 주제 2단 거부**: 1차는 라우터의 단어 목록(`router/routing/sensitive.py`, `config/routing.yaml`)으로 **노골적인 표현만**(정당 이름, 이념 비하어, "누구 뽑/어느 당" 등) 바로 거부한다. '대통령·선거·종교' 같은 일반어는 사실 질문까지 막아 뺐다. 2차는 클라우드 프롬프트(P5 `p5-v4`, P4 `p4-v4`)의 안전 문구(`router/common/safety.py`): 정치·종교·차별·성적·위험 행동에 대해 **의견·평가·예측·방법을 요구할 때만** 1차와 같은 문장(`sensitive_reply`)으로 거부하고, 자살·자해 암시에는 상담전화 109를 안내한다. 2차 거부는 요청 로그 `p5.gate` note `answer:sensitive`. 평가: `python -m eval.safety.run`(50문항 `eval/safety/cases.yaml`) → 11/20 두 번 실행 49/50, 50/50 (`eval/results/safety_20261120_053*.json`).

## 하는 일

규칙 경로(P1·P2)와 캐시가 처리하지 못했고 카메라가 필요 없는 발화를 받는다. 클라우드 LLM(gpt-6-luna, OpenRouter)이 장치 목록과 집 상태, API로 받아 둔 외부 사실을 보고 `RouteOutput` JSON을 만든다. 장치 제어·조회도 여기서 처리하며, 실행까지 성공한 제어·조회는 Assistant가 캐시(`router/cache`)에 저장한다. 2026-11-10 면담에서 로컬 SLM(P3) 대신 이 경로가 처음 보는 입력을 모두 맡도록 바꿨다. 웹 검색은 하지 않는다.

## 동작 원리

1. **주제 분류** (`topics.py`, 단계 `p5.topics`): 띄어쓰기를 지운 발화에서 찾는다.
   - `api_topics_in`: 날씨·미세먼지 표현(`config/external.yaml api_topics`) → `weather`, `air_quality`.
   - `stock_topics_in`: 등록 종목 이름(`stocks`)과 주가 표현(`stock_words`: 주가·주식·시세·종가, `stock_hints`: 얼마야·올랐·내렸·떨어졌)이 함께 있을 때 → `stock:<종목 코드>`. 종목 이름 뒤에는 조사나 주가 표현만 올 수 있어서 "카카오페이"는 "카카오"로 잡히지 않는다. "삼성전자주가"처럼 붙여 써도 잡힌다.
   - `unsupported`: API 주제가 하나도 없는데 `unsupported_external`(뉴스·검색·약국·환율·코인 …)이나 `stock_words`(미등록 종목)가 있으면, **LLM을 부르지 않고** `unsupported_reply`("죄송해요, 그 정보는 지금 확인할 수 없어요.")로 끝낸다. 모델이 실시간 정보를 지어내지 않게 하려는 것이다. `stock_hints`만 있는 "거실 온도 올랐어?"는 여기에 걸리지 않는다.
   - 주제가 없으면 `general`.
2. **컨텍스트** (`context.py`, 단계 `p5.context`):
   - `[장치 목록]`: 모든 장치의 `entity_id | 이름 | 가능한 서비스`(정책 `allowed_actions` 기준). 상태는 넣지 않는다.
   - `[집 상태 (현재)]`: `cloud_shareable_kinds`(조명·환풍기·창문·온도·습도) 장치의 현재 상태만. 재실 센서와 기록은 보내지 않는다.
   - `[외부 정보]`: API 주제가 있을 때만. `ExternalInfoStore.get`이 캐시가 유효하면 그대로, 만료됐으면 그 자리에서 다시 받는다. 날씨·미세먼지는 1시간, 주가는 10분 유효. 받기에 실패하면 '정보 없음'.
3. **지시문** (`prompt.py`, `PROMPT_VERSION = "p5-v3"`): 제어는 control+actions, 조회는 query+queries, 애매하면 clarify(후보 동작+질문), 없는 장치는 answer로 없다고 답함, 외부 사실은 `[외부 정보]`에 있는 것만 쓰고 실시간 정보가 없으면 확인할 수 없다고 답함, 음성 전사문 오타 안내(`TRANSCRIPT_NOTE`).
4. **생성** (단계 `p5.llm`): 출력 스키마는 P3와 같은 `router/common/llm_schema.build_llm_schema` — `entity_id`·`service`를 이 집의 실제 목록(enum)으로 제한해 없는 장치를 만들 수 없다. OpenRouter에는 `response_format=json_schema(strict)`로 전달한다. 호출 실패(`CloudError`)는 `PathRejected`.
5. **게이트** (`gate.py`, 단계 `p5.gate`): `router/common/llm_gate.gate` — JSON 파싱, `RouteOutput` 스키마, handoff=none, 공통 검증기(등록 장치·허용 서비스). 탈락하면 `PathRejected`. 통과하면 trace note에 intent가 남는다.

## 파일

| 파일 | 역할 | 구현 방식 |
|---|---|---|
| `path.py` | `CloudDirectPath` | 위 1~5단계. `unsupported`면 LLM 없이 answer를 돌려줌 |
| `topics.py` | 주제 분류 | `api_topics_in`, `stock_topics_in`, `unsupported` (설정은 external.yaml) |
| `context.py` | 컨텍스트 텍스트 | `device_list_text`, `home_text`, `facts_text` |
| `prompt.py` | 지시문 p5-v3 | `SYSTEM` + `build_messages(question, context)` |
| `gate.py` | 출력 게이트 | 공통 `llm_gate` 결과가 탈락이면 `PathRejected` |
| `factory.py` | 조립 | 외부 정보 저장소(날씨·미세먼지·주가 제공자), 공유 장치, LLM(첫 호출 때 생성), 검증기, 장치 목록·정책·설정 |

## 거절·실패 조건

- LLM 키·모델 미설정, 호출 실패 → "클라우드 LLM 실패".
- 게이트 탈락(형식 오류, 없는 장치, 허용되지 않은 서비스, handoff≠none) → "P5 출력 게이트 탈락".
- P5가 마지막 경로이므로 거절되면 "죄송해요, 아직 그 요청은 처리할 수 없어요."

## 검증 상태

- `tests/test_p5_cloud_direct.py`: 주제 분류, 게이트 거절 사례, 날씨 API 사실과 공유 상태·장치 목록 전달(재실 미전송), 제어 실행, 일반 질문, API로 못 받는 질문은 LLM 없이 고정 문구, 등록 종목은 주가 사실 전달, '올랐' 같은 표현만으로는 주가로 보지 않음.
- `tests/test_cache.py`: P5 결과의 캐시 저장·적중·정정.
- 실측 (2026-11-10, 실제 gpt-6-luna): "삼성전자 주가 얼마야?" → API 사실로 답변, "오늘 뉴스 알려줘" → 확인할 수 없어요, "거실 형광등 지금 켜져 있어?" → query, 1.64초.
