# config/ — Router 가 읽는 설정 파일 (장치·어휘·정책·라우팅·카메라·외부 정보)

> **2026-11-10 추가된 설정**: `routing.yaml` — `sensitive_topics`, `sensitive_reply`(민감 주제 거부). `external.yaml` — `stocks`, `stock_words`, `stock_hints`(주가 API), `unsupported_external`, `unsupported_reply`(API로 못 받는 외부 정보는 고정 문구). `lexicon_ko.yaml` — `correction`(캐시 처리 직후 정정 표현), 열기·닫기 어간 추가(열자·열래·올리·올릴·닫자·닫을·내리·내릴). 환경변수 `SIOT_CACHE_FILE`(경로 캐시 파일, 기본 `data/route_cache.json`).

## 하는 일

이 폴더의 YAML 파일은 Router 의 "데이터" 부분이다. 어떤 장치를 다룰지, 한국어 발화에서 어떤 표현을 찾을지, 장치마다 어떤 동작을 허용할지, 마지막 단계를 P4 와 P5 중 어디로 보낼지, 어느 카메라를 쓸지, 클라우드에 무엇을 보내도 되는지를 코드 밖에서 정한다. 코드에는 이 값들을 하드코딩하지 않는다.

## 동작 원리

- Router 서버(`python -m router.server`)가 시작할 때 `router/bootstrap.py` 의 `build_assistant()` 가 `devices.yaml`, `lexicon_ko.yaml`, `policy.yaml`, `routing.yaml` 을 읽어 `Catalog`, `Lexicon`, `Policy`, `CascadeRouter` 를 만든다. `cameras.yaml` 은 `build_p4`(`router/paths/p4_cloud_privacy/factory.py`), `external.yaml` 은 `build_p5`·`router/external/factory.py` 가 읽는다. 시작할 때 한 번 읽으므로 파일을 고친 뒤에는 Router 를 다시 시작해야 반영된다(`siot-router` 서비스).
- **키 이름이 서로 맞아야 한다.** `devices.yaml` 의 `kind` 는 `lexicon_ko.yaml` 의 `kinds` 키, `area` 는 `areas` 키와 같아야 한다(`router/core/catalog.py` docstring). `policy.yaml` 의 `allowed_actions` 키도 같은 `kind` 이름이고, 동작 이름(`turn_on` 등)은 `lexicon_ko.yaml` 의 `actions` 키와 같다. `cameras.yaml` 의 위치 키도 `areas` 키와 같다. 이 일치를 시작할 때 자동으로 검사하는 코드는 찾지 못했다(코드에서 확인하지 못함). 키가 틀리면 그 장치가 발화로 잡히지 않는다.
- 표현 찾기 방식(`router/nlu/lexicon.py` `find_keys`): 띄어쓰기를 무시한 문자열(`compact`)에서 표현을 찾고, 겹치는 표현은 긴 쪽만 인정한다(예: '꺼졌어' 는 query, '꺼' 는 turn_off). 결과는 등장 순서대로 중복 없이 내부 이름을 돌려준다. `has_token` 은 띄어쓰기 단위로만 맞추는 방식으로, '다' 같은 한 글자 표현이 다른 단어 안에서 잡히지 않게 한다(`quantifiers`, `confirm_yes` 의 한 글자).

## 파일

| 파일 | 역할 | 읽는 코드 | 주요 키 |
|---|---|---|---|
| [`devices.yaml`](devices.yaml) | Router 가 다루는 장치 목록. 여기 없는 엔티티는 어떤 경로에서도 제어·조회하지 않는다. | `router/core/catalog.py` `Catalog.from_yaml` | `devices[]`: `entity_id`(HA 엔티티, 중복이면 `ValueError`), `name`(응답에 쓰는 한국어 이름), `kind`, `area`(`null` = 집 전체 장치, 어느 위치로 물어도 해당) |
| [`lexicon_ko.yaml`](lexicon_ko.yaml) | 한국어 어휘 사전. 왼쪽 키 = 내부 이름, 오른쪽 = 발화에서 찾을 표현. | `router/nlu/lexicon.py` `Lexicon.from_yaml`, STT 보정 `SttFixer.from_lexicon`, STT 프롬프트 `router/stt/prompt.py`, 카메라 위치 `router/vision/camera_select.py` | 아래 표 |
| [`policy.yaml`](policy.yaml) | 실행 정책. 공통 검증기가 쓴다. | `router/common/policy.py` `Policy` | `allowed_actions`(종류별 허용 동작, 없는 동작은 어떤 경로에서 나와도 실행 안 함. window·presence·temperature·humidity 는 조회만), `risky_services`(실행 전 확인이 필요한 서비스, 지금은 비어 있음) |
| [`routing.yaml`](routing.yaml) | 규칙 캐스케이드의 마지막 단계 판정 | `router/routing/cascade.py` `CascadeRouter` | `vision_words`: 띄어쓰기 무시하고 하나라도 있으면 P4(카메라 + 마스킹 + VLM), 없으면 P5. '밖에' 는 날씨 질문과 겹쳐서 뺐다. |
| [`cameras.yaml`](cameras.yaml) | 위치별 카메라 | `router/vision/camera_select.py` `load_cameras` | `default`(위치가 없거나 그 위치 카메라가 없을 때), `cameras.<area>`: `source: file`(이미지 파일을 카메라처럼, 지금은 `eval/p4/images/entry_parcel_sample.jpg`) 또는 `source: ha`(`entity_id` 의 HA 카메라). 다른 값이면 `ValueError` |
| [`external.yaml`](external.yaml) | P5 외부 정보 | `router/external/factory.py`, `router/paths/p5_cloud_direct/{factory,topics,context}.py` | `api_topics`(weather·air_quality 를 알아보는 표현, 여기 없는 질문은 웹 검색 모델로), `refresh_minutes: 60`(캐시 유효 시간이자 갱신 주기), `cloud_shareable_kinds`(클라우드에 현재 상태만 보내도 되는 종류. presence 는 생활 패턴이라 제외) |

### `lexicon_ko.yaml` 의 각 키

| 키 | 의미 |
|---|---|
| `areas`, `kinds` | 위치·장치 종류 표현 |
| `context_cues` | P3 기록 고르기(`router/paths/p3_local_llm/event_select.py`): 장치 이름 없이 사건으로 묻는 표현 → 관련 종류. 한 표현이 여러 종류를 가리켜도 된다. |
| `actions` | 제어 동작 → HA 서비스 이름(도메인은 엔티티에서 가져옴) |
| `query_markers` | 있으면 제어가 아니라 상태 조회 |
| `state_filters` | 대상을 현재 상태로 고르는 표현(P2). 키는 HA state `"on"`/`"off"` |
| `quantifiers` | '전부' 표현, 띄어쓰기 단위 일치 |
| `unsupported`, `time_questions`, `outside`, `advice`, `negations` | 있으면 P1·P2 가 실행하지 않고 거절하는 표현(값·예약 명령, 경과 시간 질문, 집 밖 정보, 조언 질문, 부정 명령) |
| `compound` | 복합 명령 분리(`router/nlu/compound.py`): `connectors`, `verb_stems`('<어간>고' 에서 자름) |
| `confirm_yes`, `confirm_no` | 확인 질문에 대한 답(`router/dialog/reply.py`). 부정을 먼저 본다. |

## 장치 추가 방법

1. HA 에 엔티티가 있는지 확인한다(예: `light.kitchen`).
2. 종류가 새것이면 `lexicon_ko.yaml` 의 `kinds` 에 키와 표현을 추가한다. 위치가 새것이면 `areas` 에도 추가한다.
3. `policy.yaml` 의 `allowed_actions` 에 그 종류의 허용 동작을 적는다(조회 전용이면 적지 않는다).
4. `devices.yaml` 에 `entity_id`, `name`, `kind`, `area` 를 추가한다.
5. 클라우드(P5)에 상태를 보내도 되는 종류라면 `external.yaml` 의 `cloud_shareable_kinds` 에 추가한다.
6. `pytest` 를 돌리고 Router 를 재시작한다.

## 검증 상태

- 각 설정을 읽는 코드는 docstring 기준 검증됨: `catalog.py`·`policy.py` → `tests/test_common.py`, `lexicon.py` → `tests/test_nlu.py`, `cascade.py` → `tests/test_cascade.py`, `camera_select.py` → `tests/test_p4_cloud_privacy.py`.
- `devices.yaml` 의 `light.living_test_light`, `climate.virtual_*`, `cover.virtual_*`, `fan.virtual_air_purifier`, `switch.virtual_*` 는 검증용 가상 장치다(HA 도우미). 실제 장치가 생기면 지운다고 주석에 적혀 있다.
- `cameras.yaml` 은 실제 카메라가 없어 이미지 파일을 쓰고 있다(Agent.md 결정 15).
