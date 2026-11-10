# router/routing/ — 발화를 보고 시도할 경로 순서를 정하는 라우터

## 하는 일
라우터는 발화 하나를 받아 `Assistant`가 시도할 `PathId` 목록을 순서대로 돌려준다. 하나도 없으면 빈 목록이다.
`Assistant`는 목록 앞에서부터 경로를 실행하고, 경로가 `PathRejected`로 거절하면 다음으로 넘긴다. bootstrap에 등록되지 않은 경로는 건너뛴다.
운영에서는 규칙 캐스케이드 라우터(`CascadeRouter`)를 쓰고, 평가용으로 정답 경로를 그대로 돌려주는 `OracleRouter`가 있다.

## 동작 원리
`CascadeRouter`는 경로를 "고르지" 않는다. 고르는 일은 각 경로가 스스로 처리 가능 여부를 판정해 거절하는 방식으로 맡긴다.

1. 생성: `config/routing.yaml`의 `vision_words`(보여, 봐줘, 봐 줘, 누구, 누가, 택배, 현관 앞, 문 앞, 뭐 하고 있, 와 있, 왔어, 카메라)를 `compact()`(공백 전부 제거)해 들고 있는다.
2. `route(utt)`:
   - 앞부분은 항상 `LOCAL = [P1, P2, P3]`이다.
   - 마지막 하나는 `needs_image(utt.request.text)`로 정한다. **원문**(`request.text`)을 `compact()`한 문자열에 vision_words 중 하나라도 부분 문자열로 들어 있으면 `P4`, 아니면 `P5`.
   - 결과는 항상 길이 4의 목록, 예: `[P1, P2, P3, P5]`.
3. `Assistant`가 등록된 경로만 남기므로, P3를 등록하지 않는 현재 구성에서는 실제로 `P1 → P2 → (P4 | P5)`가 된다.

```
"현관에 택배 왔어?" ─compact─▶ "현관에택배왔어?" ─ "택배" 포함 ─▶ [P1, P2, P3, P4]
"오늘 날씨 어때?"   ─compact─▶ "오늘날씨어때?"   ─ 해당 없음  ─▶ [P1, P2, P3, P5]
```

설계 이유(`cascade.py` 독스트링, `config/routing.yaml` 주석):
- P4와 P5는 서로 대신하지 않는다. 카메라가 필요한 질문을 P5가 보지도 않고 답하면 안 되고, P5 질문에 카메라 사진을 보낼 이유가 없다.
- 띄어쓰기는 STT가 불안정하게 적으므로 무시하고 찾는다. '밖에'는 날씨 질문('밖에 비 그쳤어?')과 겹쳐서 목록에서 뺐다.
- P1·P2가 먼저 시도되므로 "현관 불 켜줘" 같은 장치 명령은 vision_words가 있어도 P4까지 오지 않는다.
- 학습형 라우터는 요청 로그로 정답 데이터가 쌓인 뒤 같은 `Router` 인터페이스로 만들어 비교할 계획이다.

`OracleRouter`는 `eval/scenarios.yaml`의 각 시나리오 `text`와 `variants[].text`를 `normalize()`한 문자열을 키로, `path`를 값으로 하는 dict를 만든다. `route()`는 `utt.text`(정규화문)를 정확히 찾아 `[정답 경로]` 하나만 돌려주므로, 그 경로가 거절하면 다음으로 넘어가지 않는다. 시나리오에 없는 발화는 빈 목록이다.

## 파일
| 파일 | 역할 | 구현 방식 |
|---|---|---|
| `base.py` | `Router` 프로토콜 | `route(utt: Utterance) -> list[PathId]` 하나. 구현은 `cascade.py`(기본), `oracle.py`(평가용). |
| `cascade.py` | `CascadeRouter` | 위 1–3번. `from_yaml(path)`로 `vision_words`를 읽는다. `needs_image(text)`는 부분 문자열 포함 검사(`any(w in t ...)`). |
| `oracle.py` | `OracleRouter` | 시나리오 정답표 정확 일치 조회. 경로별 파이프라인을 먼저 검증하던 시기의 자리 표시자. |

## 검증 상태
- `cascade.py`: 검증됨 — `tests/test_cascade.py`(순서와 이미지 규칙, P1이 처리하면 다른 경로를 시도하지 않음, P1 거절 → P2 처리, P5까지 내려감, 이미지 질문은 P5로 가지 않음).
- `oracle.py`: 검증됨 — `tests/test_p1_local_direct.py`.
- `base.py`: 인터페이스.
