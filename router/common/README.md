# router/common/ — 경로 공통 꼬리: 정책, 검증, 실행, 응답, LLM 출력 게이트

## 하는 일
어느 경로가 만든 `RouteOutput`이든 이 폴더의 부품을 똑같이 지난다. `Validator`가 "이 집에서 실행해도 되는가"를 보고, `Executor`가 HA 호출로 옮기고, `Responder`가 결과를 한국어 문장으로 만든다(Agent.md §6.14, §6.15).
또한 언어 모델을 쓰는 경로(P3·P4)가 모델 원문을 `RouteOutput`으로 바꾸고 통과 여부를 판정하는 `gate`, llama.cpp 디코딩을 강제하는 JSON 스키마, 모든 모델 프롬프트에 붙는 "전사문 안내" 문구도 여기에 있다.
**언어 모델은 HA를 직접 호출하지 않는다.** 실행은 이 폴더의 `Executor`만 한다.

## 동작 원리
`Assistant._finish`(router/app.py)에서의 순서다.

```
RouteOutput ─▶ Validator.validate ─▶ (오류 있음) 실행 안 함, MSG_INVALID
                     │ needs_confirm → clarify(MSG_CONFIRM)로 바꿔 되묻기
                     ▼
              Executor.execute ─▶ ExecutionReport ─▶ Responder.render ─▶ 답변 문장
```

1. **검증** (`Validator.validate`): 구조 검사는 RouteOutput 파싱에서 이미 끝났으므로 아래 네 가지만 본다.
   1. `handoff`가 `none`이 아니면 오류 하나를 넣고 즉시 끝낸다.
   2. 각 `Action`: `Catalog.get(entity_id)`가 없으면 "등록되지 않은 장치", 있으면 `Policy.allows(device, service)`가 거짓일 때 "허용되지 않은 동작".
   3. 각 `Action`의 서비스가 `risky_services`에 있으면 `needs_confirm=True`(OR로 누적).
   4. 각 `Query`: 카탈로그에 없으면 "등록되지 않은 장치".
   - 결과 `ValidationResult(errors, needs_confirm)`; `ok`는 오류가 없을 때 참이다.
2. **정책 판정** (`Policy`, `config/policy.yaml`):
   - `allows(device, service)`: 서비스를 `도메인.동작`으로 나눠, 도메인이 `homeassistant`이거나 장치 도메인과 같고, 동작이 `allowed_actions[device.kind]`에 있어야 참이다.
   - `service_for(device, action)`: 규칙 경로가 쓴다. 동작이 허용되면 `f"{device.domain}.{action}"`, 아니면 `None`.
   - 현재 설정: light/fan/heater/aircon/air_purifier/dehumidifier/humidifier는 `turn_on`·`turn_off`, curtain/blind는 `open_cover`·`close_cover`. window/presence/temperature/humidity는 조회만 가능하다. `risky_services`는 비어 있다.
3. **실행** (`Executor.execute`): `actions`를 장치(entity_id)별로 묶어 장치가 다르면 동시에, 같은 장치 안에서는 원래 순서대로(2026-11-23, 전에는 전부 차례로) `ha.call_service(domain, service, {"entity_id": ..., **data.to_ha()})`로 부르고, 이어서 `queries`를 같은 방식으로 `ha.get_state(entity_id)`로 읽는다. 결과 순서는 입력 순서 그대로다. `HAError`가 나도 멈추지 않고 해당 결과에 `error`를 담아 다음 항목을 계속한다. `ExecutionReport.ok`는 모든 결과가 성공일 때만 참이다.
   - **이미 그 상태 (2026-12-02)**: 제어 전에 읽은 상태(연결 끊김 확인용으로 이미 읽던 값)가 목표 상태와 같으면 `ActionResult.already`를 켠다(`already_in_target`: turn_on은 off·unknown이 아니면, turn_off는 off, open/close_cover는 open/closed). 조명 켜기는 밝기도 목표(기본 100%)와 같을 때만 '이미'다. **호출은 그대로 보낸다** — HA 상태가 실제와 어긋났을 때도 다시 말하면 동작해야 하기 때문이다.
4. **응답** (`Responder.render`):
   - `out.speech`가 있고 제어가 모두 성공했으며 '이미 그 상태'인 것이 없으면(LLM·클라우드 경로) 그대로 쓴다.
   - 없으면 결과마다 템플릿 문장을 만들어 공백으로 잇는다. 아무것도 없으면 "완료했어요.".
   - 제어: 서비스 이름의 뒷부분을 `_DONE`(turn_on→켰어요, turn_off→껐어요, open_cover→열었어요, close_cover→닫았어요, 그 밖→실행했어요)으로 바꾸고 `josa(이름, "을", "를")`을 붙인다 → "침실 불을 껐어요." 실패면 "○○ 제어에 실패했어요." 이미 그 상태였으면 `josa(이름, "은", "는")` + "이미 켜져/꺼져/열려/닫혀 있어요." → "거실 불은 이미 켜져 있어요." (미리 합성 목록에도 들어 있다)
   - 조회: 실패했거나 값이 `None/unavailable/unknown`이면 "○○는 지금 상태를 확인할 수 없어요." temperature·humidity는 "{v}도예요"/"{v}%예요", 그 밖은 장치 종류별 `_STATE_TEXT`(예: window on→"열려 있어요"), 표에 없는 값은 "'값' 상태예요."
5. **LLM 출력 게이트** (`gate(raw, validator)`, P3·P4가 사용):
   1. `RouteOutput.model_validate_json(raw.strip())`. 실패하면 오류 종류가 `json_invalid`이면 "JSON 파싱 실패", 아니면 "스키마 위반"으로 사유를 붙인다.
   2. `handoff != none`이면 사유 `handoff=...`를 붙이고 끝낸다(출력은 들고 있음 — 호출한 경로가 다음 경로로 넘길 근거).
   3. 검증기 오류를 사유에 더한다.
   - `GateResult.passed`는 출력이 있고 사유가 없을 때만 참이다. 모델이 말하는 확신도는 쓰지 않는다. 평가(eval/p3)도 이 함수를 그대로 써서 TP/FP/TN/FN을 낸다.
   - P5는 자기 게이트(`router/paths/p5_cloud_direct/gate.py`)를 쓴다.

## 파일
| 파일 | 역할 | 구현 방식 |
|---|---|---|
| `policy.py` | `Policy`: 종류별 허용 동작, 위험 서비스 | YAML을 `dict[kind, frozenset]`과 `frozenset`으로 읽는다. 위 2번. `is_risky(service)`는 집합 포함 여부. |
| `validator.py` | `Validator`, `ValidationResult` | 위 1번. 카탈로그와 정책만 본다. |
| `executor.py` | `Executor`, `ActionResult`, `QueryResult`, `ExecutionReport` | 위 3번. `QueryResult.value`는 `attribute`가 지정됐으면 그 값을 문자열로, 아니면 `state`. |
| `responder.py` | `Responder`, 고정 문구 `MSG_*` | 위 4번. `MSG_REJECTED`(모든 경로 거절), `MSG_INVALID`(검증 실패), `MSG_NO_PATH`(후보 없음), `MSG_ERROR`(서버 예외), `MSG_CONFIRM`(위험 동작 확인). 장치 이름은 카탈로그의 `name`, 없으면 entity_id. |
| `tts_warm.py` | `sentences`, `warm`, `start_background` | 템플릿 응답 문장(장치 × 동작 결과, 연결 끊김, 상태 조회, 고정 문구, 같은 종류 장치를 한꺼번에 다룬 P2 문장, 98개)을 Router 시작 때 HA TTS 로 한 번씩 합성해 HA TTS 캐시에 넣는다. HA 가 받는 글자(speakable 거친 문장)로 합성한다. 첫 소리 0.61 → 0.08초 (2026-11-20). 온도·습도 조회 응답은 20초마다 값을 보고 처음 보는 문장만 합성한다(`start_value_watch`, 2026-12-01). |
| `llm_gate.py` | `gate`, `GateResult` | 위 5번. P3에서 공용으로 옮겼다(2026-11-06). |
| `llm_schema.py` | `build_llm_schema(catalog, policy)` | llama.cpp가 RouteOutput 스키마를 문법으로 바꾸지 못해서(정규식 `\.` 미지원, `speech` 최대 길이로 문법 폭증) 따로 만든다. `service`는 카탈로그 장치 × 허용 동작으로 만든 `도메인.동작` enum, `actions[].entity_id`는 허용 동작이 있는 장치만, `queries[].entity_id`는 전 장치 enum이다 → 없는 장치를 생성할 수 없다. 모든 필드를 required로 둬 `speech`를 빠뜨리지 않게 한다. 파싱 후에는 RouteOutput 검증을 그대로 거친다. 현재 P3만 쓴다. |
| `transcript.py` | `TRANSCRIPT_NOTE` 문구 | "발화는 음성 전사문이라 소리가 비슷한 단어로 적히거나('과실'→'거실') 띄어쓰기가 틀릴 수 있으니 문맥에 맞게 읽고, 확실하지 않으면 되묻는다"는 안내. P3·P4·P5 프롬프트가 같은 문구를 쓴다. 규칙 경로는 사전 단어만 보정하고(STT 보정 모듈), 사전 밖 단어는 모델이 문맥으로 바로잡게 하는 분담이다(Agent.md §6.2). |

## 검증 상태
- `policy.py`, `validator.py`, `executor.py`: 검증됨 — `tests/test_common.py`(허용·미등록·비허용·handoff 거부, HA 오류 보고). `executor.py`는 `tests/test_live_ha.py`에서 실제 HA로도 확인.
- `responder.py`: 검증됨 — `tests/test_common.py`, `tests/test_p1_local_direct.py`.
- `tts_warm.py`: 검증됨 — 2026-11-20 Rubik Pi (87문장 중 새로 합성 70, 실패 0, 48초; 이후 첫 소리 0.08~0.11초). `tests/test_tts_warm.py`는 문장 목록이 실제 응답과 같은지만 본다.
- `llm_gate.py`: 검증됨 — `tests/test_p3_local_llm.py`.
- `llm_schema.py`: 검증됨 — `tests/test_p3_local_llm.py`, 루빅파이 llama.cpp 실행 확인.
- `transcript.py`: 검증됨(형식) — `tests/test_stt_fix.py`(세 프롬프트에 포함됐는지).
- 참고: Agent.md §6.14는 값 범위(예: 온도 18–30) 검사를 적고 있으나, 현재 `Validator`에는 값 범위 검사가 없다. 값은 `ServiceData`의 물리적 한계(온도 5–40 등)로만 막힌다.

## 읽어 줄 문장 다듬기 (`speakable.py`, 2026-11-28)
음성 합성(piper)이 소수점과 °C·km·%·㎍/㎥ 를 제대로 읽지 못해(현장 시험: 23.06 → "이십삼 영 육", 날씨 기온·바람 값이 안 들림) Router 가 HA 에 돌려주는 말에서만 숫자를 한글로 바꾼다. 소수는 한 자리로 반올림(23.06 → 이십삼 점 일 도), 단위가 붙은 정수는 한자어 수(0% → 영 퍼센트), 단위 없는 정수('3개', '2시')는 그대로다. 요청 로그에는 원래 문장이 남는다. 음성 합성 → STT 로 다시 받아써 확인: 기온·바람·온도·습도 문장이 숫자 그대로 돌아왔다.
