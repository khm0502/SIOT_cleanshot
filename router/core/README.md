# router/core/ — 경로 간 공통 기본 타입, 장치 카탈로그, 예외, 시간 기록, 요청 로그

## 하는 일
이 폴더는 Router의 모든 모듈이 같이 쓰는 가장 아래층 부품을 담는다.
요청·응답 타입과 경로 번호, 이 집에서 다룰 수 있는 장치 목록(카탈로그), 경로가 "처리 불가"를 알리는 예외, 단계별 소요 시간 기록, 요청마다 남기는 JSONL 로그, 한국 시간 기준 "지금"이 여기에 있다.
다른 router 하위 패키지에 의존하지 않는다(`types.py`는 타입 힌트용으로만 `Trace`·`RouteOutput`을 참조한다).

## 동작 원리
요청 하나가 이 폴더의 부품을 거치는 순서는 다음과 같다.

1. 서버나 CLI가 `Request(text, conversation_id, device_id)`를 만든다(불변 dataclass).
2. `Assistant`가 `Trace()`를 만들고, 각 단계를 `with trace.stage("이름") as rec:`로 감싼다.
   - 시작 시 `perf_counter()`를 재고, `finally`에서 경과 시간을 `rec.ms`에 넣은 뒤 `stages` 목록에 추가한다.
   - 안에서 예외가 나면 `rec.ok=False`, `rec.note=str(e)`(이미 note가 있으면 유지)로 적고 예외를 다시 던진다.
   - 기록은 **끝난 순서**로 추가되므로, `P1.run` 안의 `p1.parse` 같은 하위 단계가 `P1.run`보다 앞에 놓인다.
3. 경로는 장치를 `Catalog`에서만 찾는다. `Catalog.find(kind, area)`는 종류가 같고, 위치가 같거나 **위치가 `None`(집 전체 장치)** 인 장치를 돌려준다. 그래서 "집 온도"처럼 위치 없이 묻거나 어느 방으로 물어도 집 전체 장치가 후보가 된다.
4. 경로가 처리할 수 없으면 `PathRejected(reason)`를 던지고, `Assistant`는 이를 받아 다음 경로로 넘긴다.
5. 처리가 끝나면 `Response(speech, ok, path, continue_conversation, output, error, trace)`가 만들어진다.
6. `RequestLogger.write`가 한 줄 JSON을 `SIOT_LOG_DIR/requests-YYYY-MM-DD.jsonl`(한국 시간 날짜)에 덧붙인다.
   - `total_ms`는 상위 단계만 더한다. 정규식 `^p\d\.`(소문자 p+숫자+점)에 맞는 하위 단계는 이미 `P1.run` 같은 상위 단계에 포함돼 있으므로 뺀다.
   - 쓰기 중 `OSError`가 나면 조용히 무시해 요청 처리를 막지 않는다.
   - 이미지 같은 원본 데이터는 남기지 않는다.

## 파일
| 파일 | 역할 | 구현 방식 |
|---|---|---|
| `types.py` | `PathId`, `Request`, `Utterance`, `Response` | `PathId`는 `str` Enum(`"P1"`~`"P5"`: LOCAL_DIRECT, LOCAL_CONTEXT, LOCAL_LLM, CLOUD_PRIVACY, CLOUD_DIRECT). `Request`·`Utterance`는 frozen dataclass이고 `Utterance`는 원 요청과 정규화문(`text`)을 함께 든다. `Request.device_id`는 발화한 위성 기기로, P2 이후 방 추정에 쓰려고 둔 칸이다. `Response.trace`는 `repr=False`. |
| `catalog.py` | `Device`, `Catalog` (`config/devices.yaml`) | `Device(entity_id, name, kind, area)`; `domain`은 `entity_id`의 점 앞부분. 생성 시 `entity_id` 중복이면 `ValueError`. `get(entity_id)`는 dict 조회, `find(kind, area)`는 위 3번 규칙. 카탈로그에 없는 엔티티는 어떤 경로에서도 제어·조회하지 않는다. `kind`/`area` 값은 `config/lexicon_ko.yaml`의 kinds/areas 키와 같아야 한다. |
| `errors.py` | `PathRejected`, `HAError`, `CloudError` | `PathRejected`는 `reason` 속성을 가진다. `HAError`는 HA API 실패, `CloudError`는 클라우드 LLM·VLM 호출 실패 또는 키·모델 미설정. |
| `trace.py` | `Trace`, `StageRecord` | 위 2번. `names()`는 단계 이름 목록, `as_dict()`는 `{"stage","ms"(소수 둘째 자리),"ok","note"}` 목록. |
| `request_log.py` | `RequestLogger` | 위 6번. 한 줄에 `ts`(밀리초 ISO), `conversation_id`, `device_id`, `text`, `path`, `ok`, `error`(응답 오류가 없고 예외가 있으면 `"타입: 메시지"`), `speech`, `output`(`model_dump(exclude_defaults=True)`), `trace`, `total_ms`. |
| `clock.py` | `KST`, `now()`, `local(iso)`, `ko_time(t)` | 루빅파이 시스템 시계가 UTC여서 `datetime.now()`를 그대로 쓰면 오늘/내일·캐시 판단이 9시간 어긋난다. 그래서 `now()`는 `Asia/Seoul` 시각을 돌려준다. `local()`은 시간대 없는 ISO 문자열에 KST를 붙인다. `ko_time()`은 "11월 6일 오후 8시 15분" 형식(0시·12시는 12시로 표기)으로 P3·P5 LLM 컨텍스트에 쓴다. |

## 검증 상태
- `types.py`: 검증됨 — `tests/test_p1_local_direct.py`.
- `catalog.py`: 검증됨 — `tests/test_common.py`(`test_whole_home_device_matches_any_area` 포함), `tests/test_p1_local_direct.py`.
- `errors.py`: 검증됨 — `tests/test_p1_local_direct.py`, `tests/test_common.py`.
- `trace.py`: 검증됨 — `tests/test_p1_local_direct.py`(단계 이름·순서 확인).
- `request_log.py`: 검증됨 — `tests/test_request_log.py`(성공·거절 기록, 예외 기록 후 다시 던짐, 로그 실패가 요청을 막지 않음).
- `clock.py`: 검증됨 — `tests/test_p5_external.py`.
