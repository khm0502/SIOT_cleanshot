# router/context/ — 장치 현재 상태 조회(Context Store), 집 상황 스냅샷, 상태값 라벨

## 하는 일
경로가 "지금 집이 어떤 상태인가"를 알아야 할 때 쓰는 부품이다(Agent.md §8).
`ContextStore`는 HA에서 장치들의 현재 상태를 읽어 P2(켜진 것만 끄기)와 P5(공유 가능한 장치 상태)에 준다. `HouseContext`는 시각·상태·최근 이벤트를 묶은 스냅샷으로 P3 LLM 컨텍스트의 원재료다.
`labels.py`는 HA 상태값(`on`, `heat` …)을 장치 종류에 맞는 한국어 라벨로 바꾸거나, 냉난방 모드를 `on`으로 맞춰 준다.

## 동작 원리
**`ContextStore.current_states(devices)`** — 읽기 전용
1. HA 클라이언트에 `get_states`가 있으면 한 번에 읽는다(2026-12-01: P2·P5 문맥 준비 22·41ms → 약 8ms). 없거나 한 번에 읽기가 `HAError`로 실패하면 장치마다 `ha.get_state(entity_id).get("state")`를 부른다.
2. 장치별로 `HAError`가 나거나(하나씩 읽을 때) 결과에 없거나 값이 `unavailable`/`unknown`이면 `None`으로 둔다.
3. `{entity_id: state 또는 None}`을 돌려준다. 값이 `None`인 장치는 P2의 상태 조건("켜져 있는 것")에 맞지 않으므로 후보에서 자연히 빠진다.
- 이력(history) 조회는 아직 없다. 독스트링에 "P3에서 추가할 자리"로 적혀 있다.

**`HouseContext`** — 스냅샷 데이터 구조
1. `now`(datetime), `states: {entity_id: str|None}`, `events: [Event(time, entity_id, old, new)]`를 가진다.
2. `recent(max_events)`는 이벤트를 시간순으로 정렬해 마지막 `max_events`개만 돌려준다. LLM에 DB 전체를 주지 않고 카탈로그 장치와 최근 이벤트만 주려는 것이다.
3. `from_fixture(dict)`는 평가 픽스처(`eval/p3/fixtures.yaml` 형식: `now`, `states`, `events[].at/entity_id/from/to`)를 읽는다. 값은 모두 문자열로 바꾸고 `None`은 유지한다.
- 실제 서빙에서 HA 현재 상태 + history API로 이 스냅샷을 만드는 코드는 이 폴더에 없다(코드에서 확인하지 못함). 현재 P3는 운영에 등록되지 않았다.

**`labels.py`**
1. `state_label(kind, state)`: `None`이면 "알 수 없음". temperature·humidity는 단위를 붙인다(`23.5` → `23.5°C`, `45` → `45%`). 그 밖은 종류별 표로 바꾼다. on/off의 뜻이 종류마다 다르기 때문이다(window on=열림, presence on=사람 감지됨, heater heat=켜짐(난방), curtain closed=닫힘 등). 표에 없으면 원래 값을 그대로 쓴다.
2. `power(state)`: `heat`, `cool`, `heat_cool`, `auto`, `dry`, `fan_only` 중 하나면 `"on"`, 아니면 원래 값. 냉난방기도 조명·스위치처럼 "켜져 있는 거" 조건에 걸리게 하려는 것이다.

## 파일
| 파일 | 역할 | 구현 방식 |
|---|---|---|
| `store.py` | `ContextStore` | 위 첫 단락 1–3번. `HAClient`만 받는다. 사용처: `router/paths/p2_local_context/path.py`, `router/paths/p5_cloud_direct/`(bootstrap에서 각각 따로 만든다). |
| `house.py` | `HouseContext`, `Event` | 위 두 번째 단락. 사용처: `router/paths/p3_local_llm/path.py`, `context_text.py`, `eval/p3/`. |
| `labels.py` | `state_label`, `power` | 위 세 번째 단락. `state_label`은 P3 `context_text.py`와 P5 `context.py`가, `power`는 P2 `resolver.py`가 쓴다. |

## 검증 상태
- `store.py`: 검증됨 — `tests/test_p2_local_context.py`, `tests/test_live_ha.py`.
- `house.py`: 검증됨 — `tests/test_p3_local_llm.py`.
- `labels.py`: 검증됨 — `tests/test_p3_local_llm.py`; `power`는 `tests/test_p2_local_context.py`에서도 확인(`heat`·`cool` → `on`).
