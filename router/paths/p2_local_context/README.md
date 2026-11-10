# router/paths/p2_local_context — P2 LOCAL_CONTEXT: 대상을 발화가 아니라 장치의 현재 상태로 고르는 경로

## 하는 일
P2는 P1이 거절한 발화 중 "켜져 있는 거 다 꺼줘", "불 꺼줘"(조명이 둘), "꺼줘"처럼 대상 장치가 이름으로 하나로 정해지지 않는 명령을 처리한다(Agent.md §5 대표 시나리오).
발화에서 동작·상태 조건·종류·위치·'전부' 여부를 읽고, 정책상 그 동작이 가능한 장치를 후보로 모은 다음, Home Assistant의 현재 상태로 걸러 대상을 정한다. 대상이 여럿인데 범위가 불분명하거나 대상을 아예 말하지 않았으면 실행하지 않고 확인 질문(`intent=clarify`)을 돌려준다. 모델은 쓰지 않으며 결과는 결정적이다.

## 동작 원리
`LocalContextPath.run`은 trace 단계 `p2.parse` → `p2.candidates` → `p2.context` → `p2.resolve` → `p2.plan` 순서로 돈다.

1. **해석** (`parse_context`, parser.py) → `ContextRequest(action, kind, area, state, all_, bare)`
   1. `negations` → `부정 표현`, `advice` → `조언·허락 질문`, `unsupported`+`time_questions` → `아직 지원하지 않는 값·예약·시간 표현`, `outside` → `집 밖 정보 질문` 순서로 거절 신호를 본다.
   2. `state = find_keys(text, state_filters)` — 0~1개(`"on"`: 켜져 있는/켜진…, `"off"`: 꺼져 있는/꺼진). 2개 이상이면 `상태 조건 여러 개`.
   3. `rest = strip_table(text, state_filters)` — 상태 조건 표현을 먼저 지운다. 지우지 않으면 "켜져 있는 거 꺼줘"에서 '켜'와 '꺼'가 둘 다 동작으로 잡힌다.
   4. `find_keys(rest, actions)`가 정확히 1개여야 한다(`동작 없음` / `동작 여러 개`). 종류·위치는 각각 0~1개이다(`장치 종류 여러 개`, `위치 여러 개`).
   5. `all_ = has_token(text, quantifiers)` — '다/전부/모두/싹/싹다'가 띄어쓰기 단위 낱말로 있을 때만 참이다.
   6. **대상 없는 명령(bare)** 판정: 상태 조건도 장치 종류도 없으면 `_only_fillers`를 본다. 남은 말에서 동작어·위치어를 지우고, 수량어와 `_BARE_FILLERS`(주세요, 줄래, 줘요, 버려, 그거, 그것, 이거, 이것, 저거, 저것, 줘, 좀, 요)를 긴 것부터 지운다. 남는 글자가 없으면(`'꺼줘'`, `'거실 꺼줘'`, `'그거 좀 꺼줄래?'`) `bare=True`로 받아들이고, 남으면(`'침실 부커습기 켜줘'`의 '부커습기') `대상을 고를 단서 없음 (…모르는 단어 있음)`으로 거절한다. 모르는 단어가 가리키는 장치를 엉뚱하게 묻지 않기 위해서이다. bare 기능은 2026-11-10 실제 음성 테스트에서 '꺼줘'가 클라우드로 새던 문제 때문에 추가되었다.
2. **후보** (`candidates`, resolver.py): 카탈로그 순서대로 `policy.service_for(d, action)`이 있고, 종류가 맞고(말했으면), 위치가 그 위치 또는 `None`(집 전체)인 장치를 모은다. 하나도 없으면 `동작 가능한 장치 없음`으로 거절한다.
3. **상태 조회** (`ContextStore.current_states`): 후보마다 HA 상태를 읽는다. 조회 실패나 `unavailable`/`unknown`은 `None`이 되어 자연히 선택에서 빠진다.
4. **선택** (`select`): 원하는 상태 `wanted_state = req.state or IMPLIED_STATE[action]`이다. `IMPLIED_STATE`는 `turn_off→"on"`, `turn_on→"off"`, `close_cover→"open"`, `open_cover→"closed"`이다. 냉난방기 상태(heat/cool/auto…)는 `labels.power`가 `"on"`으로 바꿔 조명과 같게 비교한다.
5. **모호 판정** (`ambiguous`): `bare`이면 **선택된 장치가 1개 이상이기만 해도** 참이다(한마디로 장치를 움직이지 않는다). 그 외에는 `len(chosen) > 1`이면서 상태 조건도 '전부'도 없을 때 참이다(Agent.md §6.5).
6. **출력** (`plan`, planner.py):
   - 선택 0개 → 실패가 아니라 `intent=answer`, speech `_NONE_TEXT`(예: `"켜져 있는 장치가 없어요."`).
   - 모호 → `intent=clarify`. `actions`에 보류 동작을 담고 `question()`으로 질문을 만든다. 형식은 `"<이름들(마지막 이름에 이/가)> <상태>. [모두 ]<끌까요|켤까요|닫을까요|열까요>?"`이며, '모두'는 대상이 2개 이상일 때만 붙는다.
   - 그 밖 → `intent=control`.
   clarify는 공통 꼬리가 실행하지 않고 보류 동작으로 저장한다. 사용자의 "응"/"아니" 답은 router/dialog/(보류 TTL 30초)가 처리한다.

**추적 예시 1** — `'켜져 있는 거 다 꺼줘'`, 침실 불·거실 불이 켜져 있음:
```
parse      state='on' (켜져 있는), rest=' 거다꺼줘' → action='turn_off', kind=None, all_=True('다'), bare=False
candidates turn_off 가능한 장치 8개 (조명 2, 히터, 에어컨, 공기청정기, 제습기, 가습기, 환풍기)
select     상태 'on' 인 것 → [light.bedroom_bulb, light.living_test_light]
ambiguous  False (상태 조건 있음) → intent=control, actions 2개
응답       "침실 불을 껐어요. 거실 불을 껐어요."
```
**추적 예시 2** — `'꺼줘'` (bare):
```
parse      ContextRequest('turn_off', bare=True)
select     켜진 장치가 [침실 불, 거실 불]  → clarify "침실 불, 거실 불이 켜져 있어요. 모두 끌까요?"
           켜진 장치가 [환풍기] 하나뿐   → clarify "환풍기가 켜져 있어요. 끌까요?"   (그래도 실행하지 않음)
           켜진 장치 없음               → answer  "켜져 있는 장치가 없어요."
```
```json
{"handoff": "none", "intent": "clarify",
 "actions": [{"service": "light.turn_off", "entity_id": "light.bedroom_bulb"},
             {"service": "light.turn_off", "entity_id": "light.living_test_light"}],
 "speech": "침실 불, 거실 불이 켜져 있어요. 모두 끌까요?"}
```
`'불 꺼줘'`는 P1에서 `후보 여러 개`로 거절된 뒤 여기서 `kind='light'`로 읽힌다. 둘 다 켜져 있으면 위와 같은 질문을 하고, 하나만 켜져 있으면 그것만 바로 끈다.

P1과 마찬가지로 bootstrap은 P2를 `SttFixingPath`로 감싼다(보정 note는 `p2.stt_fix`).

## 파일
| 파일 | 역할 | 구현 방식 |
|---|---|---|
| [path.py](path.py) | `LocalContextPath` — 5단계 흐름 | 해석 → 후보 → `ContextStore` 상태 → 선택 → 계획 |
| [parser.py](parser.py) | `parse_context` → `ContextRequest` | 거절 신호 검사, 상태 조건 먼저 지우기(`strip_table`), 동작 1개, 종류·위치 0~1개, bare 판정(`_only_fillers`) |
| [resolver.py](resolver.py) | `candidates`, `wanted_state`, `select`, `ambiguous` | 정책·종류·위치 필터, `IMPLIED_STATE`, `labels.power`로 상태 비교 |
| [planner.py](planner.py) | `plan`, `question` | 0개 → answer, 모호 → clarify(보류 동작+질문, `josa`로 이/가), 나머지 → control |

## 거절·실패 조건
| 예 (tests/test_p2_local_context.py) | 사유 |
|---|---|
| `켜져 있는 거 끄지 마` | `부정 표현` |
| `켜져 있는 거 있어?` | `동작 없음` (조회는 P2 대상이 아님) |
| `침실 부커습기 켜줘` | `대상을 고를 단서 없음` |
| `켜진 거 꺼진 거` | `상태 조건 여러 개` |
| 조언·미지원·시간·집 밖 표현 | `조언·허락 질문` / `아직 지원하지 않는 값·예약·시간 표현` / `집 밖 정보 질문` |
| 동작이 허용된 장치가 없음 | `동작 가능한 장치 없음` |

대상 0개는 거절이 아니라 안내 답변이다. 그래서 `'켜진 거 꺼줘'`인데 다 꺼져 있으면 클라우드로 넘어가지 않고 P2가 답한다.

## 검증 상태
- [tests/test_p2_local_context.py](../../../tests/test_p2_local_context.py): `eval/scenarios.yaml`의 P2 시나리오·변형을 시나리오별 고정 상태(`given`)로 end-to-end 실행, `parse_context` 성공 9건·거절 4건, 후보가 제어 가능 장치 8개뿐인지, 모호 판정, `ContextStore`의 unavailable 처리, 냉난방 `power`, bare 명령 질문 2건과 "없어요" 답 1건.
- tests/test_live_ha.py: 실제 HA 확인(live 마커).
- 상태: docstring 기준 "검증됨".
