# router/paths/ — 데이터 경로 P1~P5: 공통 인터페이스, 거절(PathRejected) 계약, STT 보정 감싸개

> **2026-11-10 변경**: 캐시 경로 `router/cache/path.py`(`CachePath`, `PathId.CACHE`)도 같은 `DataPath` 인터페이스를 따른다 — 적중하면 저장된 RouteOutput, 아니면 `PathRejected`. P3는 운영 캐스케이드에서 빠졌고, P5는 이제 장치 제어까지 낸다([p5 README](p5_cloud_direct/README.md)).

## 하는 일
경로는 정규화된 발화 하나를 받아 공통 출력 `RouteOutput`을 만드는 데까지만 책임진다. 검증·실행·응답은 공통 꼬리(`router/app.py`의 `_finish`)가 한다.
경로가 스스로 처리할 수 없다고 판단하면 `PathRejected(reason)`를 던지고, `Assistant`가 다음 경로로 넘긴다.
이 폴더 최상위에는 인터페이스(`base.py`)와 규칙 경로 P1·P2를 감싸는 STT 보정 감싸개(`stt_fixing.py`)가 있고, 각 경로 구현은 하위 폴더에 있다.

## 동작 원리
**인터페이스** (`DataPath`, `base.py`)
- `path_id: PathId` 속성과 `run(utt: Utterance, trace: Trace) -> RouteOutput` 메서드 하나뿐인 `Protocol`이다.
- `utt.text`는 정규화문, `utt.request`는 원 요청(`conversation_id`, `device_id` 포함)이다.
- 경로 내부 단계는 `trace.stage("p1.parse")`처럼 **소문자 p+숫자** 이름으로 기록한다. 요청 로그의 `total_ms` 계산에서 이 이름은 상위 단계(`P1.run`)에 포함된 것으로 보고 뺀다.
- 경로 추가는 `router/bootstrap.py`의 `paths` dict에 넣으면 된다.

**거절 계약** (`PathRejected`, `router/core/errors.py`)
1. 경로는 처리할 수 없으면 반드시 `PathRejected(사유)`를 던진다. 다른 예외(버그, HA 오류 등)는 캐스케이드가 잡지 않고 위로 올라간다.
2. `Assistant`는 후보 순서대로 `run`을 부르고, `PathRejected`면 `"P1: 사유"`를 모아 두고 다음 후보로 간다. 첫 `RouteOutput`이 나오면 멈춘다.
3. 모든 후보가 거절하면 "죄송해요, 아직 그 요청은 처리할 수 없어요."를 돌려주고, 사유들을 `"; "`로 이어 `error`에 남긴다.
4. 경로가 일부만 처리하고 넘기는 일은 없다. 넘길 때는 `RouteOutput`을 내지 않고 거절한다(P1은 복합 명령 조각 하나라도 실패하면 전체를 거절한다).
5. "확인이 필요하다"는 거절이 아니다. 경로는 `intent=clarify` 출력을 내고, 공통 꼬리가 보류 동작으로 저장한다([dialog](../dialog/README.md)).

**STT 보정 감싸개** (`SttFixingPath(inner, fixer)`, `stt_fixing.py`)
`bootstrap.py`가 P1·P2를 이것으로 감싼다. `path_id`는 안쪽 경로의 것을 그대로 쓴다.
1. 원문으로 `inner.run(utt, trace)`를 먼저 부른다. 통과하면 그대로 돌려주고 보정은 하지 않는다.
2. `PathRejected`(이하 `first`)가 나면 `fixer.fix(utt.text)`로 `(보정문, [(원래 단어, 바꾼 단어), ...])`를 얻는다. 바뀐 것이 없으면 `first`를 그대로 다시 던진다.
3. 바뀐 것이 있으면 `trace.stage("p1.stt_fix")`(경로 번호 소문자) 안에서 단계 note에 `"과실→거실"` 형식으로 바꾼 내용을 적고, `Utterance(원 request, 보정문)`으로 안쪽 경로를 **한 번 더** 부른다.
4. 보정문이 통과하면 그 출력을 돌려준다. 보정문도 거절되면 보정문의 사유가 아니라 **원문의 거절 사유**(`first`)를 던진다(`raise first from None`).
- 보정 후보를 만드는 규칙(어휘 사전 단어와 자모 거리 ≤ 1, 네 글자 이상은 ≤ 2인 단어가 딱 하나일 때 교체)은 `router/nlu/stt_fix.py`에 있다([nlu](../nlu/README.md)). 이 감싸개는 "원문이 거절되고 보정문이 같은 경로를 통과할 때만" 받아들이는 결정만 한다.
- 모델 경로(P3·P4·P5)는 감싸지 않는다. 대신 프롬프트에 전사문 안내(`router/common/transcript.py`)를 붙여 모델이 문맥으로 바로잡게 한다.

```
utt ─▶ inner.run(원문) ─ 통과 ─▶ RouteOutput
            │ PathRejected(first)
            ▼
       fixer.fix(원문) ─ 바뀐 것 없음 ─▶ raise first
            │ 보정문
            ▼
  [p1.stt_fix] inner.run(보정문) ─ 통과 ─▶ RouteOutput
            │ PathRejected
            ▼
        raise first (원문 사유)
```

## 경로 구현
| 경로 | 폴더 | 한 줄 설명 | 운영 등록 |
|---|---|---|---|
| P1 LOCAL_DIRECT | [p1_local_direct/](p1_local_direct/README.md) | 발화만으로 장치 하나가 정해지는 명령·조회 (규칙) | 등록, STT 보정 감싸개 적용 |
| P2 LOCAL_CONTEXT | [p2_local_context/](p2_local_context/README.md) | 현재 상태로 대상을 정하는 명령("켜져 있는 거 다 꺼줘"), 되묻기 | 등록, STT 보정 감싸개 적용 |
| P3 LOCAL_LLM | [p3_local_llm/](p3_local_llm/README.md) | 로컬 SLM이 집 상황을 보고 판단 | 등록 안 함 (MVP는 SLM 끔) |
| P4 CLOUD_PRIVACY | [p4_cloud_privacy/](p4_cloud_privacy/README.md) | 카메라 스냅샷을 마스킹한 뒤 클라우드 VLM이 답변 | 등록 (`build_p4`) |
| P5 CLOUD_DIRECT | [p5_cloud_direct/](p5_cloud_direct/README.md) | 날씨·검색 등 집 밖 정보를 클라우드 LLM이 답변 | 등록 (`build_p5`) |

## 파일
| 파일 | 역할 | 구현 방식 |
|---|---|---|
| `base.py` | `DataPath` 프로토콜 | `path_id`와 `run(utt, trace) -> RouteOutput`. 처리할 수 없으면 `PathRejected`. |
| `stt_fixing.py` | `SttFixingPath` | 위 "STT 보정 감싸개" 1–4번. 원문 우선, 보정은 한 번만, 실패 시 원문 사유 유지. |

## 검증 상태
- `base.py`: 인터페이스.
- `stt_fixing.py`: 검증됨 — `tests/test_stt_fix.py`(`test_wrapper_accepts_fix_only_when_original_rejected`: 보정 시 `p1.stt_fix` 단계 note가 `"과실→거실"`, 원문이 통과하면 `p1.stt_fix` 단계가 없음; `test_wrapper_keeps_original_reason_when_fix_also_fails`).
- 거절 시 다음 경로로 넘어가는 동작: `tests/test_cascade.py`.
- 경로별 검증 상태는 각 경로 폴더의 README를 본다.
