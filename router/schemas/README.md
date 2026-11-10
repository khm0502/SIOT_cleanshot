# router/schemas/ — 모든 경로가 내는 공통 출력 `RouteOutput` (pydantic 스키마)

## 하는 일
P1 규칙 경로든 P5 클라우드 LLM이든, 모든 경로의 결과는 `RouteOutput` 하나의 형식으로 나온다(Agent.md §7).
이 폴더는 그 형식과 하위 단위(`Action`, `Query`, `ServiceData`), 열거형(`Handoff`, `Intent`, `HvacMode`)을 pydantic 모델로 정의한다.
여기서는 **구조와 내부 일관성만** 검사한다. 엔티티가 실제로 이 집에 있는지, 정책상 허용되는지는 [common/validator.py](../common/README.md)가 본다.

## 동작 원리
`RouteOutput.model_validate_json(raw)`(LLM 경로) 또는 생성자 호출(규칙 경로) 시 pydantic이 아래 순서로 검사하고, 하나라도 어기면 `ValidationError`를 낸다.

1. **정의 밖 필드 금지**: 모든 모델이 `Strict`(`extra="forbid"`)를 상속한다. 모델이 지어낸 키(예: `"confidence"`)가 오면 바로 실패한다. `use_enum_values=True`라 열거형 필드에는 문자열 값이 저장된다.
2. **필드 단위 검사**:
   - `Action.service`, `Action.entity_id`, `Query.entity_id`는 정규식 `HA_ID = ^[a-z0-9_]+\.[a-z0-9_]+$`(소문자 `도메인.이름`)에 맞아야 한다.
   - `ServiceData`는 자유 dict가 아니라 허용 키 4개만 가진다: `brightness_pct` 0–100, `temperature` 5–40°C, `hvac_mode`(`off/heat/cool/auto/dry/fan_only`), `percentage` 0–100. 이 범위는 물리적 한계만 막고, 실제 허용 범위는 정책이 정한다.
   - `actions`·`queries`는 각각 최대 10개, `speech`는 최대 300자.
3. **Action 도메인 일치** (`Action._domain_matches`): 서비스 도메인(`light.turn_off`의 `light`)과 엔티티 도메인이 같아야 한다. 예외는 `GENERIC_DOMAINS = {"homeassistant"}`뿐이다.
4. **RouteOutput 일관성** (`RouteOutput._consistent`):
   - `handoff`가 `none`이 아니면(`vision`/`external`) `actions`·`queries`가 비어 있어야 한다. 다음 경로가 처음부터 판단하기 때문이다. 이 경우 intent별 검사는 하지 않는다.
   - `handoff=none`이면 `_REQUIRED` 표로 intent별 필수 필드를 본다(`True`=있어야 함, `False`=없어야 함, `None`=상관없음).

| intent | actions | queries | speech |
|---|---|---|---|
| `control` | 있어야 함 | 없어야 함 | 선택 |
| `query` | 없어야 함 | 있어야 함 | 선택 |
| `answer` | 없어야 함 | 상관없음 | 있어야 함(공백만은 안 됨) |
| `clarify` | 있어야 함(보류 동작) | 상관없음 | 있어야 함(질문) |

`answer`·`clarify`의 `queries`를 선택으로 둔 이유: 답의 근거로 본 장치를 적을 수 있게 하려는 것이다. P3 기준선에서 모델에게 요구하지 않은 제약 때문에 44문항 중 38개가 탈락해서 완화했다(`route_output.py` 독스트링).

`speech`를 비우면 Router가 템플릿으로 문장을 만든다([common/responder.py](../common/README.md)).

## 파일
| 파일 | 역할 | 구현 방식 |
|---|---|---|
| `base.py` | `Strict` 베이스, `HA_ID`, `GENERIC_DOMAINS`, 열거형 | `Strict = BaseModel(extra="forbid", use_enum_values=True)`. `Handoff`(none/vision/external), `Intent`(control/query/answer/clarify), `HvacMode`는 `str` Enum. |
| `action.py` | `ServiceData`, `Action`, `Query` | 위 2·3번. `ServiceData.to_ha()`는 `model_dump(exclude_none=True)`로 값이 있는 키만 HA 서비스 데이터로 낸다. `Query.attribute`가 `None`이면 state를, 아니면 그 attribute를 읽는다는 뜻이다. 새 장치 종류를 붙이면 `ServiceData`에 필드를 추가한다. |
| `route_output.py` | `RouteOutput` | 위 4번. 각 필드에 `description`을 달아 JSON Schema에도 설명이 들어간다. |
| `__init__.py` | 공개 이름 모음, `json_schema()` | `RouteOutput.model_json_schema()`를 돌려준다. |
| `__main__.py` | JSON Schema 출력 | `python -m router.schemas > docs/schemas/route_output.schema.json`. |

참고: LLM 디코딩을 강제할 때는 이 스키마를 그대로 쓰지 않고 [common/llm_schema.py](../common/README.md)가 만든 변형을 쓴다(llama.cpp 문법 변환이 `HA_ID` 정규식의 `\.`과 `speech` 최대 길이를 처리하지 못하기 때문).

## 검증 상태
- 전 파일: 검증됨 — `tests/test_schemas.py`(`test_valid`, `test_invalid`, `test_service_data_to_ha_drops_none`, `test_json_schema_is_closed`), `tests/test_schemas_queries.py`(answer·clarify가 queries를 가질 수 있음).
- `__main__.py`: `docs/schemas/route_output.schema.json` 생성에 사용.
