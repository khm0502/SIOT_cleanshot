# router/paths/p1_local_direct — P1 LOCAL_DIRECT: 규칙 파서만으로 장치를 정확히 하나씩 정해 제어·조회하는 경로

## 하는 일
P1은 캐스케이드(P1 → P2 → (P3) → P4|P5)의 첫 단계이다. 발화에 장치 종류와(필요하면) 위치가 들어 있어서 규칙만으로 대상 장치가 **정확히 하나**로 정해지는 명령("침실 불 꺼줘", "창문 열려 있어?")을 모델 없이 처리한다.
결과는 공통 출력 `RouteOutput`이며, 검증·실행·응답은 공통 꼬리(router/app.py)가 맡는다. 조금이라도 확실하지 않으면 `PathRejected`를 던져 다음 경로(P2)로 넘긴다.

## 동작 원리
`LocalDirectPath.run`은 trace 단계 `p1.split` → `p1.parse` → `p1.plan` 순서로 돈다. 입력 `Utterance.text`는 이미 `normalize`된 문자열이다.

1. **분리** (`p1.split`): `split_compound(text, lexicon)`이 발화를 하위 명령 목록(`list[str]`)으로 자른다. 규칙은 [../../nlu/README.md](../../nlu/README.md) §3을 참고한다.
2. **조각별 해석** (`p1.parse`, `_command`): 조각마다 다음을 한다.
   - `parse_slots(part, lexicon)`로 `Slots(mode, kind, area, action)`을 얻는다. 실패하면 `PathRejected("'<조각>': <사유>")`이다.
   - `resolve_unique(slots, catalog)`(resolver.py)는 `catalog.find(kind, area)`로 후보를 찾는다. `find`는 종류가 같고, 위치를 말하지 않았거나 장치 위치가 그 위치 또는 `None`(집 전체 장치)인 것을 고른다. 후보가 0개면 `해당 장치 없음: <위치> <종류>`, 2개 이상이면 `후보 여러 개 (<이름들>) — 위치가 필요함`으로 거절한다.
   - 결과는 `Command = tuple[Slots, Device]`이다.
3. **출력 생성** (`p1.plan`, planner.py `plan`):
   - 모든 조각의 모드가 같아야 한다. 섞이면 `제어와 조회가 섞인 복합 명령`으로 거절한다.
   - 전부 QUERY면 `RouteOutput(handoff="none", intent="query", queries=[Query(entity_id)…])`를 만든다.
   - 전부 CONTROL이면 조각마다 `policy.service_for(device, action)`을 부른다. 이 함수는 [config/policy.yaml](../../../config/policy.yaml)의 `allowed_actions[kind]`에 동작이 있으면 `"<엔티티 도메인>.<동작>"`(예: `switch.turn_on`)을 만들고, 없으면 `None`이다. `None`이면 `<장치 이름>에 허용되지 않은 동작: <동작>`으로 거절한다.

조각 하나라도 실패하면 리스트 컴프리헨션 도중 예외가 나므로 일부만 실행되는 일은 없다(all-or-nothing, Agent.md 결정 8).

**추적 예시** — `'침실 불 끄고 환풍기 켜줘'` ([config/devices.yaml](../../../config/devices.yaml) 기준):
```
split_compound  → ['침실 불 끄', '환풍기 켜줘']
'침실 불 끄'    → Slots(CONTROL, light, 침실, turn_off)
                → catalog.find('light','침실') = [light.bedroom_bulb]   (거실 불은 area=거실이라 제외)
'환풍기 켜줘'   → Slots(CONTROL, fan, None, turn_on)
                → catalog.find('fan', None)   = [switch.bath_fan]       (area=null, 집 전체)
plan            → service_for: light.turn_off / switch.turn_on
```
```json
{"handoff": "none", "intent": "control",
 "actions": [{"service": "light.turn_off", "entity_id": "light.bedroom_bulb"},
             {"service": "switch.turn_on", "entity_id": "switch.bath_fan"}]}
```
그 뒤 공통 꼬리가 검증 → HA 호출 → 응답 문장(예: 단일 명령 `'침실 불 꺼줘'` → `"침실 불을 껐어요."`, 조회 `'침실 불 꺼졌어?'` → `"침실 불은 꺼져 있어요."`)을 만든다.

**STT 보정 감싸개**: [router/bootstrap.py](../../bootstrap.py)는 P1을 `SttFixingPath(LocalDirectPath(...), SttFixer)`로 감싸 등록한다. 원문이 거절되면 모듈 B 보정문(`'과실불 꺼줘'` → `'거실불 꺼줘'`)으로 한 번 더 돌리고, 통과할 때만 채택한다. trace에는 `p1.stt_fix` 단계(note `과실→거실`)가 남는다.

## 파일
| 파일 | 역할 | 구현 방식 |
|---|---|---|
| [path.py](path.py) | `LocalDirectPath` — 분리 → 파싱+확정 → 계획 | trace 단계 3개, 실패는 `PathRejected` |
| [resolver.py](resolver.py) | `resolve_unique` — 슬롯으로 장치 1개 확정 | `Catalog.find(kind, area)`, 0개·여러 개면 거절 |
| [planner.py](planner.py) | `plan` — `(Slots, Device)` 목록 → `RouteOutput` | 모드 단일성 검사, `Policy.service_for`로 서비스 이름 생성 |

## 거절·실패 조건
아래 사유는 모두 `PathRejected`이며 캐스케이드에서는 다음 경로로 넘어간다. 슬롯 파서 단계의 사유(부정·조언·집 밖·시간·미지원·종류/위치/동작 개수)는 [../../nlu/README.md](../../nlu/README.md) §4의 표와 같다.

| 예 (tests/test_p1_local_direct.py) | 사유 |
|---|---|
| `불 꺼줘` | `후보 여러 개` (침실 불·거실 불) → P2가 상태로 고르거나 되묻는다 |
| `주방 불 꺼줘` | `해당 장치 없음` |
| `창문 닫아줘` | `허용되지 않은 동작` (window는 조회 전용) |
| `아침 일곱 시에 안방 커튼 열어줘`, `공기청정기 강풍으로 틀어줘`, `에어컨 이십사 도로 맞춰줘`, `삼십 분 뒤에 에어컨 꺼줘` | `지원하지 않는 값·예약` |
| `침실 불 끄고 창문 열려 있어?` | `섞인` (제어+조회) |
| `침실 불 끄고 켜져 있는 거 꺼줘` | `장치 종류 없음` (뒷조각) |

또 `거실 불 꺼도 돼?`, `오늘 미세먼지 어때? 창문 열어놔도 돼?`, `환풍기 켜진 지 얼마나 됐어?`, `오늘 낮 최고 기온 몇 도까지 올라가?` 등은 P1·P2 어느 쪽에서도 처리되지 않고 HA 호출도 없어야 한다(`test_local_paths_do_not_take_advice_partial_or_unsupported`).

## 검증 상태
- [tests/test_p1_local_direct.py](../../../tests/test_p1_local_direct.py): `eval/scenarios.yaml`의 P1 시나리오와 변형을 가짜 HA로 end-to-end 실행해 경로·intent·actions·queries·trace 단계 이름을 확인한다. 거절 9건, 모델 경로로 넘어가야 할 발화 8건도 확인한다.
- [tests/test_stt_fix.py](../../../tests/test_stt_fix.py): STT 감싸개(보정 채택 / 원래 사유 유지).
- tests/test_live_ha.py: 실제 전구로 확인(실기기 테스트, live 마커).
- 상태: docstring 기준 "검증됨".
