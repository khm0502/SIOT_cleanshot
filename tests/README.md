# tests/ — Router 단위·통합 테스트 (가짜 HA, 실제 config, 실제 키 없이)

> **2026-11-10 추가된 테스트**: `test_cache.py`(경로 캐시 저장·적중·무효화·정정), `test_sensitive.py`(민감 주제 거부, 집 안 명령은 통과), `test_p1_local_direct.py::test_cover_verb_stems`(열기·닫기 어간), P5 테스트 갱신(웹 모드 제거, 제어, API로 못 받는 질문, 주가). conftest 가 `SIOT_CACHE_FILE`도 임시 폴더로 돌린다. 전체 260개 통과.

## 하는 일

이 폴더의 pytest 테스트는 Router 의 각 부품(NLU, 경로 P1~P5, 공통 검증기·실행기, 대화 상태, 서버, 스키마, 로그)이 맞게 동작하는지 확인한다. 기본 실행은 실제 HA 장치를 움직이지 않고, 실제 HA 토큰·OpenRouter 키도 읽지 않으며, 유료 API 를 부르지 않는다. 실제 HA 를 쓰는 테스트는 `live` 표시를 붙여 따로 돌린다.

## 동작 원리

### 격리 (`conftest.py`)
- **실제 설정 파일을 그대로 쓴다.** `lex`, `catalog`, `policy` 픽스처(세션 범위)는 `config/lexicon_ko.yaml`, `config/devices.yaml`, `config/policy.yaml` 을 읽는다. 그래서 config 를 고치면 테스트가 바로 그 변경을 검사한다.
- **가짜 HA**: `ha` 픽스처는 `router/ha/memory.py` 의 `InMemoryHAClient` 다. 카탈로그의 모든 장치를 `"on"` 으로 두고, 온도 센서는 `"23.5"`, 습도 센서는 `"48"` 로 둔다. `light.living_test_light` 는 `light.bedroom_bulb` 를 멤버로 가진 그룹이다(실제 HA 와 같게). 그룹을 끄면 멤버도 꺼지고, `turn_on/turn_off/open_cover/close_cover` 호출은 상태를 `on/off/open/closed` 로 바꾸며, 모든 호출은 `calls` 에 기록된다.
- **조립**: `assistant` 픽스처는 `build_assistant(ha=ha)` 로 실제 운영과 같은 방식으로 Router 를 조립한다(P3 는 등록하지 않음, 테스트에서 `overrides` 로 가짜 LLM 경로를 넣을 수 있음).
- **환경 격리** (`_isolated_env`, 모든 테스트에 자동 적용):
  - `SIOT_LOG_DIR` 을 테스트마다 임시 폴더로 바꾼다. 실제 `data/logs` 에 요청 로그가 쌓이지 않는다.
  - `live` 가 아닌 테스트는 `SIOT_ENV_FILE` 을 존재하지 않는 임시 파일(`no.env`)로 가리켜 `.env` 를 읽지 않게 하고, 환경변수 `HA_TOKEN`, `OPENROUTER_API_KEY`, `OPENROUTER_MODEL`, `OPENROUTER_WEB_MODEL`, `OPENROUTER_REASONING` 을 지운다.
- **live 표시**: `pyproject.toml` 에 `markers = ["live: ..."]`, `addopts = "-m 'not live'"` 가 있어서 기본 `pytest` 는 live 테스트를 뺀다.

### 도우미 (`helpers.py`)
`unrelated(masked, original)` 는 마스킹한 영역이 원본과 무관한 노이즈인지 판정한다. 조건은 세 가지다: 픽셀의 80 % 넘게 원본과 20 이상 다르고, 밝기 상관계수 |r| < 0.2 이고, 밝기 표준편차가 25 보다 크다(값이 넓게 퍼짐).

## 파일

| 파일 | 확인하는 것 |
|---|---|
| [`test_nlu.py`](test_nlu.py) | 정규화, 조사, 어휘 탐색(긴 표현 우선), 복합 명령 분리, 슬롯 파싱 성공·거절('켜져 있는 거 다 꺼줘' 는 P1 이 잡으면 안 됨) |
| [`test_stt_fix.py`](test_stt_fix.py) | STT 보정: 자모 거리, 어휘 후보 생성, 감싸개(원문 거절 + 보정문 통과일 때만 채택). 예: 과실불→거실, 짐실→침실 |
| [`test_p1_local_direct.py`](test_p1_local_direct.py) | `eval/scenarios.yaml` 의 P1 시나리오 end-to-end(가짜 HA) + P1 이 거절해야 하는 발화. 시나리오를 추가하면 테스트가 자동으로 늘어남 |
| [`test_p2_local_context.py`](test_p2_local_context.py) | P2 시나리오 end-to-end(시나리오마다 `given` 으로 장치 상태 고정) + 모듈 단위 |
| [`test_p3_local_llm.py`](test_p3_local_llm.py) | P3 상태 라벨, 컨텍스트 텍스트, 프롬프트, 게이트, 경로(가짜 LLM) |
| [`test_p3_eval.py`](test_p3_eval.py) | P3 평가 도구: 평가셋 일관성, 채점 규칙, 실행·집계. 정답을 아는 가짜 LLM 으로 채점기를 먼저 검증 |
| [`test_p4_privacy.py`](test_p4_privacy.py) | 이미지 처리, 영역 확장, 얼굴·송장 마스킹, 카메라 선택. 마스킹 뒤 재검출 없음 + 송장 전체가 노이즈 + 택배 상자는 보임 |
| [`test_p4_masking.py`](test_p4_masking.py) | factory 가 `MASKING/detectors` 검출기를 쓰는지, 모델이 없으면 막히는지, 샘플을 실제로 가리는지(모델 파일이 없으면 실제 검출 검사는 건너뜀) |
| [`test_p4_cloud_privacy.py`](test_p4_cloud_privacy.py) | OpenRouter 요청 형식·오류, P4 end-to-end(가짜 VLM), 마스킹 실패·VLM 미설정 시 거절. VLM 으로 나가는 이미지에 얼굴·코드가 없고 송장이 전부 가려졌는지 |
| [`test_p5_cloud_direct.py`](test_p5_cloud_direct.py) | 주제 분류, 공유 컨텍스트(재실 제외), 게이트 규칙, end-to-end(API 모드·웹 모드, 가짜 LLM) |
| [`test_p5_external.py`](test_p5_external.py) | 한국 시간 시계, 한국어 표현, Open-Meteo 파싱(가짜 응답), 캐시 갱신·만료·실패 처리 |
| [`test_cascade.py`](test_cascade.py) | 캐스케이드 시도 순서, 거절 시 다음 경로, 이미지 판정, 마지막 단계 P4/P5 분리 |
| [`test_common.py`](test_common.py) | 공통 꼬리: 정책, 검증기, 실행기, 응답 생성기 |
| [`test_dialog.py`](test_dialog.py) | 확인 질문 흐름: 모호한 명령 → 질문(실행 안 함) → 응/아니/일부 선택/새 요청/시간 초과. clarify 는 절대 바로 실행하지 않음 |
| [`test_server.py`](test_server.py) | `/health`, `/status`(로컬 경로는 빠름, 클라우드 경로는 느림으로 표시), `/conversation`, 예외 시 고정 문구, 빈 문장 거절 |
| [`test_request_log.py`](test_request_log.py) | 성공·거절·예외가 모두 JSONL 한 줄씩 남는지, 로그 쓰기 실패가 요청을 막지 않는지 |
| [`test_schemas.py`](test_schemas.py) | `RouteOutput` 통과·탈락 출력, JSON Schema 가 닫혀 있는지(`additionalProperties: false`, 필수 `handoff`·`intent`) |
| [`test_schemas_queries.py`](test_schemas_queries.py) | answer·clarify 출력의 `queries`(근거 장치) 허용 (P3 채점 공정성 수정, 2026-11-06) |
| [`test_live_ha.py`](test_live_ha.py) | **live**: 실제 HA 로 P1 끄기·조회, P2 '켜져 있는 것 끄기'·'켜진 것 없음'. 실제 전구가 켜졌다 꺼진다. P2 는 켜져 있는 다른 장치도 끈다 |
| `conftest.py`, `helpers.py` | 위 "동작 원리" 참고 |

`MASKING/tests/` 는 팀원 폴더의 별도 테스트다(`testpaths = ["tests"]` 라서 기본 pytest 에 포함되지 않음). [`../MASKING/README.md`](../MASKING/README.md) 참고.

## 실행 방법

```bash
.venv/bin/python -m pytest              # 기본: live 제외 (2026-11-10 기준 227개 수집, 5개 제외)
.venv/bin/python -m pytest -m live      # 실제 HA 장치를 움직임 — 집에 사람이 있을 때만
.venv/bin/python -m pytest tests/test_nlu.py -q
```

## 검증 상태

- 각 파일 docstring 기준 모두 "검증됨 (전부 통과)". `test_live_ha.py` 는 2026-11-05 실제 HA 에서 P1 3건 + P2 2건 통과.
- `test_p4_masking.py` 의 실제 검출 검사는 `MASKING/models` 의 ONNX 파일(git 제외)이 있을 때만 돈다(2026-11-07 루빅파이에서 확인).
- 이 README 를 쓸 때 테스트를 다시 돌려 통과 여부를 확인하지는 않았다(수집만 확인).
