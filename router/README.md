# router/ — SIOT Router 본체 (발화 텍스트 → 경로 P1~P5 → 검증 → HA 실행 → 답변 문장)

> **2026-11-10 변경**: 경로 캐시 `router/cache/`(검증된 P5 결과 재사용)와 민감 주제 필터 `router/routing/sensitive.py`가 추가됐고, P3는 운영 캐스케이드에서 빠졌다. 처리 순서: 민감 주제 필터 → P1 → P2 → 캐시 → P4|P5. 자세한 흐름은 [루트 README §3](../README.md), 캐시는 [cache/README.md](cache/README.md).

## 하는 일
`router` 패키지는 HA 음성 파이프라인이 받아 적은 한국어 문장 하나를 받아, 다섯 처리 경로(P1~P5) 중 처리할 수 있는 경로를 찾아 공통 출력 `RouteOutput`을 만든다.
그 출력은 경로와 무관하게 같은 검증기·실행기·응답기를 지나 Home Assistant REST 호출과 답변 문장이 된다.
요청 하나의 전체 흐름(P1~P5 내부 단계 포함)은 저장소 루트 [README.md §3](../README.md#3-요청-하나가-p1p5로-처리되는-코드-흐름)에 자세히 있으므로, 여기서는 `Assistant._handle`의 동작 규칙과 하위 폴더 안내만 적는다.

## 동작 원리
`router/app.py`의 `Assistant.handle(request)`가 입구다. 실제 처리는 `_handle`이 하고, `handle`은 `try/finally`로 감싸서 성공·실패·예외 어느 경우든 `RequestLogger.write(request, res, exc)`를 부른다(예외는 기록 후 다시 던진다).

1. **Trace 생성**: 요청마다 `Trace()`를 하나 만들고, 이후 모든 단계를 `with trace.stage("이름"):`으로 감싸 소요 시간(ms)을 잰다.
2. **정규화** (`normalize`): `Utterance(request, normalize(request.text))`를 만든다. 원문은 `utt.request.text`, 정규화문은 `utt.text`에 함께 들고 다닌다.
3. **보류 동작 확인** (`followup`): `FollowUpHandler`가 있으면 `resolve(request, utt.text)`를 부른다.
   - 결과가 `cancelled`이면 `MSG_CANCELLED`("알겠어요, 그대로 둘게요.")를 `ok=True`로 바로 돌려준다.
   - 결과가 있으면(긍정·일부 선택) 라우팅을 건너뛰고 `_finish(fu.output, fu.path, ..., confirmed=True)`로 간다.
   - `None`이면(보류 동작 없음 또는 새 요청) 다음 단계로 간다.
4. **라우팅** (`route`): `self._router.route(utt)`가 돌려준 `PathId` 목록에서 `self._paths`(bootstrap에 등록된 경로)에 없는 것을 뺀다. 남은 것이 없으면 `MSG_NO_PATH`를 `ok=False`로 돌려준다.
5. **경로 캐스케이드** (`P1.run` 등): 후보를 앞에서부터 돌며 `on_path_start(path_id)` 알림 후 `paths[path_id].run(utt, trace)`를 부른다.
   - `RouteOutput`이 나오면 `break`하고 그 경로로 확정한다.
   - `PathRejected`가 나오면 `"P1: 사유"` 형태로 모아 두고 다음 후보로 간다. 다른 예외는 잡지 않는다.
   - 모두 거절되면(`for ... else`) `MSG_REJECTED`를 돌려주고, `error`에 거절 사유들을 `"; "`로 이어 붙이며 `path`는 마지막 후보로 둔다.
6. **공통 꼬리 `_finish`**:
   - `validate`: `Validator.validate(out)`가 오류를 내면 실행하지 않고 `MSG_INVALID`를 돌려준다.
   - 검증기가 `needs_confirm`(위험 서비스)이라고 했고 아직 확인받지 않았으면(`confirmed=False`), 출력을 `intent=clarify`, `speech=MSG_CONFIRM`으로 바꾼다.
   - `intent == clarify`이면 실행하지 않는다. `followup.ask(conversation_id, actions, path_id)`로 보류 동작을 저장하고, 질문 문장을 돌려준다. `continue_conversation`은 FollowUpHandler가 있고 `conversation_id`가 있을 때만 `True`다.
   - 그 밖에는 `execute`(Executor → HA) → `respond`(Responder → 문장) 순서로 진행한다. `ok`는 실행 보고(`report.ok`)를 따르고, 일부가 실패하면 `error="일부 실행 실패"`가 된다.

로그에 남는 단계 이름은 `normalize`, `followup`, `route`, `P1.run`…, `validate`, `execute`, `respond`이고, 경로 내부 하위 단계는 `p1.parse`처럼 소문자로 붙는다.

## 하위 폴더
| 폴더 | 하는 일 |
|---|---|
| [core/](core/README.md) | 기본 타입(`PathId`, `Request`, `Utterance`, `Response`), 장치 카탈로그, 예외, 단계 시간 기록, 요청 로그, 한국 시간 |
| [schemas/](schemas/README.md) | 모든 경로의 공통 출력 `RouteOutput`과 `Action`·`Query`·`ServiceData` (pydantic, 정의 밖 필드 금지) |
| [common/](common/README.md) | 경로 공통 꼬리: 정책, 검증기, 실행기, 응답기, LLM 출력 게이트, LLM 디코딩용 JSON 스키마, 전사문 안내 문구 |
| [routing/](routing/README.md) | 시도할 경로 순서를 정하는 라우터 (`CascadeRouter` 기본, `OracleRouter` 평가용) |
| [dialog/](dialog/README.md) | 확인 질문 뒤 보류 동작 저장(TTL 30초)과 "응/아니/침실만" 답 판정 |
| [server/](server/README.md) | FastAPI HTTP 서버 (`POST /conversation`, `GET /health`, `GET /status`) |
| [ha/](ha/README.md) | Home Assistant 접근 인터페이스 `HAClient`, REST 구현, 테스트용 메모리 구현 |
| [context/](context/README.md) | 장치 현재 상태 조회(`ContextStore`), 집 상황 스냅샷(`HouseContext`), 상태값 한국어 라벨 |
| [nlu/](nlu/README.md) | 정규화, 어휘 사전 탐색, 슬롯 파서, 복합 명령 분리, 조사, 자모 거리, STT 오인식 보정 |
| [paths/](paths/README.md) | 경로 인터페이스 `DataPath`, STT 보정 감싸개, 경로 P1~P5 구현 |
| [llm/](llm/README.md) | 로컬 LLM 인터페이스와 llama.cpp 구현, OpenRouter 클라우드 LLM/VLM, 테스트용 가짜 LLM |
| [privacy/](privacy/README.md) | P4 개인정보 마스킹 (얼굴·송장 검출, 무작위 노이즈 채우기, 원본 이미지 폐기) |
| [vision/](vision/README.md) | 카메라 스냅샷, 발화 위치로 카메라 선택, 이미지 크기 제한·인코딩 |
| [external/](external/README.md) | P5 외부 정보(날씨·미세먼지) 제공자, 1시간 캐시, 갱신 스크립트 |
| [stt/](stt/README.md) | Whisper 초기 프롬프트, Wyoming STT 클라이언트, NPU Whisper 서버 |

## 파일
| 파일 | 역할 | 구현 방식 |
|---|---|---|
| `app.py` | `Assistant`: 요청 하나의 전체 흐름 | 위 "동작 원리" 그대로. 경로별로 다른 것은 `run()` 하나이고 나머지는 `_finish`로 공통화했다. `on_path_start` 콜백 속성은 서버의 `/status`가 채운다. |
| `bootstrap.py` | `build_assistant(ha, router, vlm, overrides)`: 부품 조립 | `config/devices.yaml`·`lexicon_ko.yaml`·`policy.yaml`·`routing.yaml`과 `Settings.load()`를 읽는다. `ha`가 없으면 `.env` 토큰으로 `HttpHAClient`를 만든다. 경로는 P1·P2(각각 `SttFixingPath`로 감쌈), P4(`build_p4`), P5(`build_p5`)만 등록하고 P3는 등록하지 않는다(MVP는 SLM 끔, Agent.md §6.11). `overrides` dict로 경로를 통째로 바꿔 끼울 수 있다(`paths | overrides`). 요청 로그와 `FollowUpHandler(PendingStore(), ...)`는 항상 붙인다. |
| `config.py` | 설정 파일 위치(`ROOT`, `CONFIG_DIR`, `EVAL_DIR`)와 `Settings` | `.env`를 줄 단위로 읽어 `#` 주석과 `=` 없는 줄을 버리고 따옴표를 벗긴 뒤 `{**env파일, **os.environ}`으로 합친다(환경변수 우선). `SIOT_ENV_FILE`로 파일 위치를 바꾼다. 값: `HA_URL`(기본 `http://localhost:8123`), `HA_TOKEN`, `OPENROUTER_API_KEY`·`_MODEL`·`_WEB_MODEL`·`_REASONING`, `HOME_LAT`·`HOME_LON`(소수 둘째 자리로 반올림한 좌표), `SIOT_LOG_DIR`(기본 `data/logs`). |
| `cli.py` | 발화 하나를 처리해 JSON으로 출력 | `python -m router.cli "침실 불 꺼줘"`. `--dry-run`이면 카탈로그의 모든 장치를 `"off"`로 둔 `InMemoryHAClient`를 쓰고, 출력에 `ha_calls`(호출 기록)를 넣는다. 출력 필드: speech, ok, path, error, output, trace. |

## 검증 상태
- `app.py`: 검증됨 — `tests/test_p1_local_direct.py`, `tests/test_live_ha.py`, `tests/test_cascade.py`(거절 시 다음 경로 시도).
- `bootstrap.py`: 검증됨 — `tests/conftest.py`, `tests/test_live_ha.py`, `tests/test_p5_cloud_direct.py`(overrides).
- `config.py`: 검증됨 — `tests/test_live_ha.py`(실제 HA 토큰 로딩). 단위 테스트는 빈 설정 파일을 보게 해서 실제 키를 읽지 않는다.
- `cli.py`: 실제 HA로 수동 실행 확인(자동 테스트 없음).
