# router/paths/p3_local_llm — P3 LOCAL_LLM: 로컬 SLM이 집 컨텍스트를 보고 RouteOutput JSON을 만드는 경로 (운영에서는 꺼짐)

> **2026-11-10: 운영 경로에서 제외** (면담). 정확도(최고 14/44)와 Pi CPU 지연(약 41초)이 기준에 크게 못 미쳐, 처음 보는 입력은 P5(클라우드 LLM)+캐시가 맡는다. 이 폴더는 `eval/p3` 평가와 모델 비교용으로만 남는다.

## 하는 일
P3는 규칙으로 정의하기 어려운 질문("나 아까 나갈 때 창문 닫고 나갔어?", "잘 거야")을 집 안에서 처리하려는 경로이다. 재실 이력 같은 생활 패턴을 클라우드로 보내지 않기 위해 로컬 SLM을 쓴다.
현재 장치 목록·상태·이벤트 기록을 텍스트로 만들고, 시스템 지시문과 함께 로컬 LLM에 한 번 넣는다. 모델 출력은 JSON 스키마로 디코딩이 강제되며, 출력이 게이트를 통과할 때만 `RouteOutput`으로 인정된다.
**현재 [router/bootstrap.py](../../bootstrap.py)는 P3를 등록하지 않는다**(MVP는 SLM 끔, Agent.md §6.11). 캐스케이드(router/routing/cascade.py)는 P3가 `overrides`로 등록됐을 때만 시도한다. 모델 품질 평가는 [eval/p3](../../../eval/p3/)에서 한다.

## 동작 원리
`LocalLLMPath.run`은 trace 단계 `p3.context` → `p3.generate` → `p3.gate`로 돈다. 생성자에서 `Validator`와 `build_llm_schema(catalog, policy)` 스키마를 한 번 만들어 둔다.

```
발화 ─► event_select.select ─► EventFocus | None
HouseContext(now, states, events) ─► context_text.render ─► 컨텍스트 텍스트
SYSTEM + 컨텍스트 + [사용자 발화] ─► LocalLLM.chat_json(messages, schema) ─► 원문 JSON
원문 ─► common.llm_gate.gate ─► 통과: RouteOutput / 탈락: PathRejected("SLM 게이트 탈락: …")
```

1. **관련 기록 고르기** (`event_select.select`, 규칙, 1 ms 이내가 목표): SLM 호출 전에 질문에 필요한 장치를 정한다. 이유는 docstring에 적혀 있다. 집 전체 기록을 주면 1.5B 모델이 이웃한 줄의 시각을 엉뚱한 장치에 붙였고(eval d02: 환풍기를 끈 7:38 대신 바로 앞 습도 줄의 7:30을 답함), 모델이 스스로 되묻는 여러 번 호출은 호출마다 수 초가 늘기 때문이다. 규칙은 다음과 같다.
   - `named = find_keys(text, kinds)`, `areas = find_keys(text, areas)`, `cued` = `context_cues`의 표현이 compact 발화에 들어 있는 종류들이다(예: '나갈/외출/귀가…' → presence, '샤워/씻' → fan·humidity, '더워/추워' → temperature, '어두/잘게' → light).
   - 셋 다 비면 `None`을 돌려준다(고르지 않음 → 집 전체 최근 기록).
   - 장치마다 `in_area = 위치를 말하지 않았거나, 장치가 집 전체(None)이거나, 말한 위치에 있음`으로 정한다. **(종류가 named이고 in_area)** 또는 **종류가 cued**(위치로 좁히지 않음 — 재실 센서는 현관에 있다) 또는 **(종류 단서가 전혀 없고 in_area이며 위치가 있는 장치)**이면 고른다.
   - 결과는 `EventFocus(entity_ids: frozenset, names: tuple)`이고, names는 카탈로그 순서이다.
   - 예: `'나 아까 나갈 때 창문 닫고 나갔어?'` → `('창문', '현관 재실 센서')`, `'거실 불 켜놓고 나갔어?'` → `('거실 불', '현관 재실 센서')`, `'샤워하고 나서 습도 좀 떨어졌어?'` → `('환풍기', '실내 습도')`, `'지금 켜져 있는 거 뭐 있어?'` → `None`.
2. **컨텍스트 텍스트** (`context_text.render`): 줄 단위 텍스트를 만든다.
   - `현재 시각: 11월 4일 오후 1시 30분` (`ko_time`, 응답에 그대로 옮겨 쓰기 쉽게 한국어 표기).
   - `[장치 목록]`: **모든** 장치를 `- <entity_id> | <이름> | 현재: <state_label> | 가능한 서비스: <domain.action, …>` 형식으로 적는다. 동작이 없으면 `없음 (조회만 가능)`이다. 예: `- light.bedroom_bulb | 침실 불 | 현재: 꺼짐 | 가능한 서비스: light.turn_off, light.turn_on`. 장치 목록은 고르지 않는다. 제어 대상과 '없는 장치' 판단에 필요하기 때문이다.
   - `[최근 기록] (오래된 순)`: focus가 없으면 집 전체 최근 `MAX_EVENTS = 40`개, 있으면 focus 장치의 기록만 최근 40개이다. 이때 머리말에 `(오래된 순, 질문과 관련된 장치만: 환풍기)`처럼 고른 장치를 적어, 모델이 '다른 장치는 기록이 없다'고 오해하지 않게 한다. 각 줄은 `- 11월 4일 오전 7시 38분 환풍기: 켜짐 → 꺼짐`이다. 기록이 없으면 `- 기록 없음`이다. 상태 라벨은 종류마다 다르다(창문 on=열림, 재실 off=사람 없음, 습도 `55%`).
3. **프롬프트** (`prompt.build_messages`): `[{"role":"system", SYSTEM}, {"role":"user", "<컨텍스트>\n\n[사용자 발화]\n<발화>"}]`. `PROMPT_VERSION = "p3-v2"`이다. SYSTEM은 출력 필드(handoff/intent/actions/queries/speech)와 규칙 8개를 준다.
   1. 카메라 영상이 필요하면 `handoff="vision"`, `intent="query"`, actions·queries 비움.
   2. 인터넷 실시간 정보(날씨 예보, 미세먼지, 주가, 뉴스, 검색)가 필요하면 `handoff="external"`, `intent="answer"`.
   3. 그 외에는 `handoff="none"`.
   4. 과거·현재 상태 질문은 `intent="answer"`로 기록과 현재 상태를 근거로 답하고, 시각은 기록에 적힌 그대로 쓴다.
   5. 직접 명령하지 않았지만 조작이 필요한 상황("잘 거야")은 바로 실행하지 않고 `intent="clarify"`로 제안 actions를 담아 묻는다.
   6. 요청한 장치가 목록에 없으면 `intent="answer"`, actions 비우고 없다고 알린다. 없는 entity_id를 만들지 않는다.
   7. 기록에 없는 사실을 지어내지 않는다.
   8. 음성 전사문 오타 안내(`TRANSCRIPT_NOTE`, 예: '과실'→'거실')와 "확실하지 않으면 되묻고, 되물을 때는 `intent="clarify"`". (p3-v2에서 추가)
   규칙은 eval/p3/GUIDE.md의 라벨링 기준과 같아야 한다. 모델에게 요구하지 않은 것을 채점하지 않기 위해서이다.
4. **생성 + JSON 스키마 강제** ([router/common/llm_schema.py](../../common/llm_schema.py) `build_llm_schema`): `RouteOutput`의 pydantic 스키마를 그대로 쓰면 llama.cpp 문법 변환이 실패한다(정규식 `\.` 미지원, speech 최대 길이 때문에 문법이 폭증). 그래서 같은 모양의 단순한 스키마를 따로 만든다.
   - `handoff`·`intent`는 문자열 enum이다.
   - `actions[].entity_id`는 **제어 가능한 장치의 entity_id enum**(현재 10개; 창문·센서 제외)이고, `actions[].service`는 이 집에서 가능한 `"<domain>.<action>"` enum이다(`climate/cover/fan/light/switch` × 허용 동작, 10개).
   - `queries[].entity_id`는 카탈로그 전체 entity_id enum이다.
   - 모든 필드가 `required`이고 `additionalProperties: false`이다. 그래서 모델이 speech를 빼먹거나 키를 지어낼 수 없다. `pattern`·`maxLength`는 넣지 않는다.
   llama.cpp는 이 스키마를 문법(grammar)으로 바꿔, 토큰을 고를 때마다 문법상 올 수 없는 토큰을 제외한다(라이브러리 동작, [../../llm/README.md](../../llm/README.md) 참고). 그 결과 모델은 **목록에 없는 entity_id나 service를 문자 그대로 생성할 수 없다**. 다만 enum이 entity와 service를 따로 제한하므로 `switch.turn_on` + `light.bedroom_bulb` 같은 조합은 문법상 가능하다. 이런 출력은 게이트에서 `Action`의 도메인 일치 검사(스키마 위반)와 정책 검사로 걸린다.
5. **게이트** ([router/common/llm_gate.py](../../common/llm_gate.py) `gate`, P3·P4·P5 공용):
   1. `RouteOutput.model_validate_json(raw.strip())` — 실패하면 오류 종류가 `json_invalid`이면 `JSON 파싱 실패: …`, 아니면 `스키마 위반: …`이다. intent별 필수 필드(control=actions, query=queries, answer=speech, clarify=actions+speech), 미정의 키 금지, 서비스·엔티티 도메인 일치가 여기서 검사된다.
   2. `handoff != none`이면 `handoff=vision` 같은 사유로 탈락한다(캐스케이드에서 다음 경로로).
   3. `Validator.validate` — 카탈로그에 없는 장치(`등록되지 않은 장치: …`), 정책에 없는 서비스(`허용되지 않은 동작: …`).
   모델이 스스로 말하는 확신도는 쓰지 않는다. 사유가 하나라도 있으면 `PathRejected("SLM 게이트 탈락: <사유들>")`이다.

## 파일
| 파일 | 역할 | 구현 방식 |
|---|---|---|
| [path.py](path.py) | `LocalLLMPath` — 3단계 흐름 | `LocalLLM` 프로토콜에만 의존, lexicon이 없으면 기록을 고르지 않음 |
| [event_select.py](event_select.py) | 질문과 관련된 장치 고르기 | `find_keys(kinds/areas)` + `context_cues` 부분 문자열, 위치 필터 규칙 |
| [context_text.py](context_text.py) | `HouseContext` → 컨텍스트 텍스트 | 장치 표(전부) + 한국어 시각 + 기록(최대 40, focus 시 해당 장치만) |
| [prompt.py](prompt.py) | 시스템 지시문과 messages | `SYSTEM`(규칙 8개), `PROMPT_VERSION="p3-v2"` |
| ../../common/llm_schema.py | 디코딩 강제용 JSON 스키마 | entity_id·service를 이 집 목록 enum으로 제한, 전부 required |
| ../../common/llm_gate.py | 출력 판정 | pydantic 파싱 → handoff 검사 → 공통 검증기 |

## 거절·실패 조건
- 게이트 탈락: `JSON 파싱 실패`(예: 모델이 `창문은 열려 있어요`라는 문장을 냄), `스키마 위반`(예: `intent=control`인데 actions 없음), `handoff=vision`/`handoff=external`, `등록되지 않은 장치`(예: `light.kitchen`), `허용되지 않은 동작`. 모두 `PathRejected`이며 캐스케이드에서는 P4/P5로 넘어간다.
- LLM 호출 자체에서 난 예외는 이 경로가 `PathRejected`로 바꾸지 않는다. router/app.py는 `PathRejected`만 잡아 다음 경로로 넘기므로, 다른 예외는 요청 전체의 오류로 전파된다(P5는 `CloudError`를 `PathRejected`로 바꾸지만 P3에는 그런 처리가 없다).

## 검증 상태
- [tests/test_p3_local_llm.py](../../../tests/test_p3_local_llm.py): 상태 라벨, `ko_time`, 컨텍스트 줄 형식, 관련 장치 고르기 6건·고르지 않음 3건, focus 시 무관 기록 제거(d02 상황 재현), 메시지 순서, 게이트 5건, 가짜 LLM(`ScriptedLLM`)으로 경로 통과·탈락, 스키마 enum 내용(`pattern`·`maxLength` 없음).
- 모델 품질: [eval/p3/BASELINE.md](../../../eval/p3/BASELINE.md) — Qwen2.5-1.5B-Instruct GGUF Q4_K_M, llama.cpp CPU, 온도 0, 프롬프트 **p3-v1**, 44문항에서 JSON 문법 강제 시 **3/44 (6.8%)** 통과, 지연 p50 1.8s / p95 8.2s(서버 CPU), 강제 없이는 0/44. 루빅파이 CPU 참고값은 문항당 5~10초, 첫 호출 72초. 프롬프트 p3-v2 기준선은 문서에 아직 없다. 참고로 eval/results의 2026-11-10 p3-v2 원자료 두 개에서 통과 행을 세면 focus 사용 9/44, focus 없음 6/44이다(정리된 기준선 문서가 아니라 원자료에서 센 값).
- 상태: 경로는 "검증됨 (가짜 LLM)". 운영에는 등록되지 않았다. Agent.md §6.11에 적힌 `SLM_ENABLED` 설정 플래그는 코드에서 찾지 못했다. 현재는 bootstrap에 등록하지 않는 방식으로 꺼져 있다.
