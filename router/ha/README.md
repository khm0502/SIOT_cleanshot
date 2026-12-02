# router/ha/ — Home Assistant 접근 인터페이스, REST 구현, 테스트용 메모리 HA

## 하는 일
Router가 HA에 하는 일은 두 가지뿐이다: 엔티티 상태 읽기(`get_state`, 여러 개는 `get_states`)와 서비스 호출(`call_service`).
실행기(`router/common/executor.py`)와 상태 조회(`router/context/store.py`)는 `HAClient` 프로토콜에만 의존하므로, 운영에서는 HTTP 구현을, 테스트와 `cli --dry-run`에서는 메모리 구현을 끼운다.
어느 구현이든 실패는 전부 `HAError`(router/core/errors.py)로 바꿔 던지고, 호출하는 쪽은 그 예외 하나만 처리한다.

## 동작 원리
**`HttpHAClient`** (운영, `bootstrap.py`가 `.env`의 `HA_URL`·`HA_TOKEN`으로 만든다)
1. 생성 시 토큰이 없으면 `ValueError("HA_TOKEN 이 없음")`. 기본 주소 끝의 `/`를 떼고, 타임아웃 기본값은 5.0초다.
2. 요청마다 `urllib.request.Request`를 만든다. 헤더는 `Authorization: Bearer <토큰>`, `Content-Type: application/json`이고, 본문이 있으면 JSON으로 인코딩한다. 외부 HTTP 라이브러리는 쓰지 않는다.
3. 호출:
   - `get_state(entity_id)` → `GET /api/states/<entity_id>` → HA가 준 JSON dict(`state`, `attributes` 등)를 그대로 돌려준다.
   - `get_states(entity_ids)` → `GET /api/states` 한 번 → `{entity_id: 상태 dict}`(HA에 없는 엔티티는 빠짐). 2026-12-01 추가: 장치 14개를 하나씩 읽으면 40~54ms, 한 번에 2~4ms.
   - `call_service(domain, service, data)` → `POST /api/services/<domain>/<service>`, 본문은 `{"entity_id": ..., 서비스 데이터...}`.
4. 실패 변환: `HTTPError` → `HAError("GET /api/states/x → HTTP 404")`, `URLError`·`TimeoutError` → `HAError("... → 원인")`. 응답 본문이 비었으면 `None`.

**`InMemoryHAClient`** (테스트·드라이런)
1. 상태는 `states: {entity_id: state문자열}`, 그룹은 `groups: {그룹 entity_id: [멤버...]}`로 받는다.
2. `get_state`는 없는 엔티티면 `HAError`, 있으면 `{"entity_id", "state", "attributes": {}}`를 돌려준다. `get_states`는 `get_state`를 엔티티마다 불러 같은 꼴로 모은다(없는 엔티티는 빠짐).
3. `call_service`는 먼저 `calls`에 `(domain, service, data)`를 기록한 뒤, 없는 엔티티면 `HAError`. 서비스가 `_SERVICE_STATE`(turn_on→on, turn_off→off, open_cover→open, close_cover→closed)에 있으면 대상과 그 그룹 멤버 전부의 상태를 바꾼다. HA 조명 그룹처럼 그룹을 끄면 멤버도 꺼지는 동작을 흉내 낸 것이다. 표에 없는 서비스는 상태를 바꾸지 않는다.

## 파일
| 파일 | 역할 | 구현 방식 |
|---|---|---|
| `client.py` | `HAClient` 프로토콜, `HttpHAClient` | 위 "HttpHAClient" 1–4번. REST만 쓰며 WebSocket은 쓰지 않는다. |
| `memory.py` | `InMemoryHAClient` | 위 "InMemoryHAClient" 1–3번. `calls` 목록으로 테스트가 어떤 서비스가 불렸는지 확인한다. |

## 검증 상태
- `client.py`: 검증됨 — `tests/test_live_ha.py`(실제 HA에서 상태 조회·서비스 호출, `-m live`로만 실행).
- `memory.py`: 검증됨 — `tests/` 전반에서 사용.
