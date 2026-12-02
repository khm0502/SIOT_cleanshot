# SIOT — AI-assisted Home IoT (Rubik Pi)

Rubik Pi(QCS6490) 한 대에서 도는 한국어 음성 비서입니다.
사용자가 "헤이 꼬붕"이라고 부른 뒤 말하면, 받아 적은 문장을 **Router**가 규칙 경로(P1·P2), 캐시, 클라우드 경로(P4·P5) 중 하나로 처리합니다.

> **2026-11-10 방향 전환 (면담)**: 로컬 SLM(P3)은 운영에서 뺐습니다. 처음 보는 입력은 클라우드 LLM(P5)이 처리하고, 검증·실행에 성공한 제어·조회는 캐시에 저장해 같은 발화는 다음부터 클라우드 없이 처리합니다. 웹 검색은 뺐고(주가 등은 API), 정치·종교 같은 민감 질문은 라우터에서 바로 거부합니다. 자세한 결정은 [Agent.md §10.5](Agent.md).
처리 결과는 Home Assistant(HA)를 통해 장치를 움직이거나 답변 음성으로 돌아옵니다.

- 설계·결정·측정 기록 전체: [Agent.md](Agent.md)
- P4 마스킹 검출기 명세·결과: [MASKING/SPEC.md](MASKING/SPEC.md), [MASKING/결과보고.md](MASKING/결과보고.md)
- 폴더마다 `README.md`가 있고, 그 폴더의 파일이 무엇을 어떻게 구현했는지 적혀 있습니다.

---

## 1. 전체 구성

```
마이크 ─▶ voice_terminal ─▶ HA 음성 파이프라인 ─────────────────────────────▶ 스피커
          (웨이크워드)        ├ STT: NPU Whisper (router/stt/npu, :10300)        ▲
                              ├ 대화 에이전트: siot_agent (ha/) ──HTTP──▶ Router │
                              └ TTS: piper ◀─────────── 답변 문장 ───────────────┘
                                                                    │
                                              Router (router/, 127.0.0.1:8300)
                                              ├ 민감 주제 필터 (정치·종교 → 고정 문구)
                                              ├ P1 규칙 · P2 상태 · 캐시(검증된 P5 결과)
                                              ├ P4 카메라+마스킹+클라우드 VLM
                                              ├ P5 클라우드 LLM(처음 보는 입력: 제어·조회·날씨·주가)
                                              └ 공통: 검증 → HA REST로 실행 → 답변
```

- **HA는 음성 입출력과 장치 연결만** 맡습니다. 발화를 해석하는 일은 전부 Router가 합니다.
- **언어 모델은 HA를 직접 호출하지 않습니다.** 모든 경로의 출력은 같은 형식(`RouteOutput`)으로 나오고, 공통 검증기를 통과해야만 실행됩니다.

## 2. 폴더 안내

| 폴더 | 하는 일 |
|---|---|
| [router/](router/README.md) | Router 본체. 요청 처리 흐름, 경로 P1·P2·P4·P5와 캐시, 검증·실행·응답, HTTP 서버 |
| [voice_terminal/](voice_terminal/README.md) | 마이크로 웨이크워드를 듣고 HA 음성 파이프라인에 소리를 보내는 음성 단말 |
| [ha/](ha/README.md) | HA 대화 에이전트를 Router로 바꾸는 커스텀 통합 `siot_agent` |
| [config/](config/README.md) | 장치 목록, 어휘 사전, 실행 정책, 라우팅·카메라·외부 정보 설정 (YAML) |
| [eval/](eval/README.md) | 측정·평가 스크립트 (STT, 웨이크워드, 지연, P3 SLM, P4 마스킹, 라우팅) |
| [tests/](tests/README.md) | 단위 테스트 (가짜 HA·가짜 모델, 실제 키 없이 실행) |
| [deploy/](deploy/README.md) | systemd 서비스 파일, HA 설치·설정 스크립트 |
| [docs/](docs/README.md) | 전체 순서도(Visio), `RouteOutput` JSON 스키마 |
| [MASKING/](MASKING/README.md) | P4용 개인정보(운송장·얼굴·글자) 검출기의 학습·평가 (팀원 작업 폴더) |

`data/`(녹음, 로그, NPU 모델 묶음, 캐시)와 `models/`(GGUF 등 큰 모델 파일)는 git에 올리지 않습니다.

---

## 3. 요청 하나가 P1~P5로 처리되는 코드 흐름

### 3.1 입구: 소리에서 `Assistant.handle`까지

| 순서 | 위치 | 하는 일 |
|:-:|---|---|
| 1 | `voice_terminal/__main__.py` `Terminal.wait_wake` | 마이크 80 ms 조각마다 웨이크워드 점수를 계산하고, 0.95를 넘으면 감지합니다. |
| 2 | `Terminal.converse` | "네"를 재생하고, 감지한 채널의 소리를 HA WebSocket `assist_pipeline/run`(stt→tts)으로 보냅니다. |
| 3 | HA 음성 파이프라인 | 무음 0.7초로 말 끝을 판정하고, NPU Whisper로 받아 적은 뒤 대화 에이전트 `siot_agent`를 부릅니다. |
| 4 | `ha/custom_components/siot_agent/conversation.py` | 받아 적은 문장을 `POST http://127.0.0.1:8300/conversation`으로 Router에 넘깁니다. |
| 5 | `router/server/app.py` `conversation()` | 잠금(lock)을 잡아 요청을 한 번에 하나씩 처리하고, `/status`의 `seq`를 올린 뒤 `Assistant.handle`을 부릅니다. |

### 3.2 `Assistant._handle` (router/app.py)

```mermaid
flowchart TD
    A[normalize<br/>기호·공백 정리] --> B{보류 동작이 있나?<br/>router/dialog}
    B -- "응/아니/일부 선택" --> F[_finish]
    B -- 없음 또는 새 요청 --> G{민감 주제?<br/>정정 표현?}
    G -- 민감 --> X3[답변할 수 없어요]
    G -- "그거 아니야" --> X4[방금 쓴 캐시 항목 삭제]
    G -- 아님 --> C[CascadeRouter.route<br/>P1 → P2 → 캐시 → P4 또는 P5]
    C --> D["for 경로 in 목록:<br/>paths[경로].run()"]
    D -- PathRejected --> D
    D -- RouteOutput --> F
    D -- 모두 거절 --> X[처리할 수 없어요]
    F --> V[Validator.validate]
    V -- 실패 --> X2[실행하지 않음]
    V -- clarify --> Q[보류 동작 저장 + 질문<br/>continue_conversation]
    V -- 통과 --> E[Executor: HA REST 호출] --> K{P5 + control/query<br/>+ 실행 성공?}
    K -- 예 --> S[캐시에 저장] --> R[Responder: 답변 문장]
    K -- 아니오 --> R
```

1. **정규화**: `router/nlu/normalize.py`가 기호와 공백을 정리합니다. 물음표는 남깁니다.
2. **이어지는 답 처리**: 직전에 "모두 끌까요?"처럼 되물었다면, `router/dialog/followup.py`가 이번 발화를 긍정·부정·일부 선택·새 요청 중 하나로 판정합니다. 긍정이면 경로를 거치지 않고 보류해 둔 동작을 바로 `_finish`로 보냅니다.
3. **정정과 민감 주제** (라우팅 전):
   - 바로 앞 요청을 캐시로 처리했고 60초 안에 "그거 아니야", "틀렸어" 같은 정정 표현(`config/lexicon_ko.yaml correction`)이 오면, 그 캐시 항목을 지우고 "방금 처리 방식은 기억하지 않을게요"라고 답합니다.
   - `router/routing/sensitive.py`가 정치·종교 표현(`config/routing.yaml sensitive_topics`)을 찾으면, 어떤 경로로도 보내지 않고 고정 문구로 답합니다.
4. **라우팅**: `router/routing/cascade.py`의 `CascadeRouter.route`가 시도할 순서를 돌려줍니다 (휴리스틱).
   - 항상 `[P1, P2, 캐시]`를 먼저 넣습니다.
   - 마지막에는 발화에 이미지 표현(`config/routing.yaml`의 `vision_words`: 보여, 누구, 택배, 왔어, 카메라 …)이 있으면 **P4**, 없으면 **P5**를 붙입니다.
   - P3(로컬 SLM)는 2026-11-10부터 목록에 넣지 않습니다.
5. **경로 시도**: 목록 앞에서부터 `run(utt, trace)`를 부릅니다. 경로가 스스로 처리할 수 없다고 판단하면 `PathRejected`를 던지고, 다음 경로로 넘어갑니다. 모든 경로가 거절하면 "처리할 수 없어요"로 답합니다.
6. **공통 꼬리 `_finish`**: 어느 경로가 만들었든 같은 단계를 거칩니다.
   - 검증: 등록된 장치인지, 정책상 허용된 서비스인지 확인합니다.
   - 되묻기: `intent=clarify`이면 실행하지 않고 보류 동작으로 저장한 뒤 질문을 돌려줍니다.
   - 실행·응답: HA REST로 실행하고, 결과로 답변 문장을 만듭니다.
   - 캐시 저장: P5가 만든 control·query가 실행까지 모두 성공하면 [router/cache](router/cache/README.md)에 저장합니다.
7. **요청 로그**: 성공·실패·예외와 관계없이 모든 요청을 `data/logs/requests-YYYY-MM-DD.jsonl`에 한 줄씩 남깁니다.

### 3.3 경로별 내부 흐름

모든 경로는 `run(utt, trace) -> RouteOutput` 하나만 구현합니다 (`router/paths/base.py`). 괄호 안은 요청 로그에 남는 단계 이름입니다.

#### P1 LOCAL_DIRECT — 발화만으로 장치 하나가 정해지는 명령 (`router/paths/p1_local_direct/`)

```
split_compound (p1.split)  "침실 불 끄고 환풍기 켜줘" → ["침실 불 끄", "환풍기 켜줘"]
 → parse_slots (p1.parse)  조각마다 (조회/제어, 장치 종류, 위치, 동작)
 → resolve_unique          종류+위치로 장치가 정확히 1개여야 함
 → plan (p1.plan)          RouteOutput(control 또는 query)
```
- **거절 조건**: 장치 종류가 없거나 여러 개, 동작이 없음, 부정 표현("끄지 마"), 미지원 값·예약("50%로", "7시에"), 후보 장치가 0개이거나 2개 이상.
- 조각 하나라도 실패하면 **전체를 거절**합니다(일부만 실행하지 않음).
- 예: "거실 불 꺼줘", "창문 열려 있어?", "침실 불 끄고 환풍기 켜줘"

#### P2 LOCAL_CONTEXT — 대상을 현재 상태로 정하는 명령 (`router/paths/p2_local_context/`)

```
parse_context (p2.parse)        동작 + 상태 조건("켜져 있는") + 종류·위치 + "전부" 여부
 → candidates (p2.candidates)    그 동작이 허용된 장치 중 종류·위치가 맞는 것
 → ContextStore (p2.context)     HA에서 후보들의 현재 상태 조회
 → select (p2.resolve)           끄기면 켜진 것, 켜기면 꺼진 것만 남김
 → plan (p2.plan)                실행 / 대상 없음 안내 / 되묻기(clarify)
```
- **되묻는 경우**: 여러 개가 남았는데 "전부"도 상태 조건도 없을 때("불 꺼줘")예요. 대상을 말하지 않은 명령("꺼줘", "그거 좀 꺼줄래")은 남은 장치가 하나여도 되묻습니다.
- **거절 조건**: 동작이 없거나 여러 개, 사전에 없는 단어가 남아 대상을 알 수 없음, 조언 질문("꺼도 돼?"), 집 밖 정보(날씨 등).
- 예: "켜져 있는 거 다 꺼줘", "꺼줘" → "침실 불, 거실 불이 켜져 있어요. 모두 끌까요?"

**STT 보정 감싸개** (`router/paths/stt_fixing.py`): P1·P2는 `SttFixingPath`로 감싸져 있습니다. 원문이 거절되면, 사전 단어와 자모 한두 개 차이인 단어를 고친 문장("과실 불" → "거실 불")으로 **한 번 더** 시도합니다. 보정문도 거절되면 원문의 거절 사유를 그대로 냅니다.

#### 캐시 — 검증된 P5 결과 재사용 (`router/cache/`)

```
cache_key                    띄어쓰기·기호를 지운 문장 ("거실 형광등 꺼 줘?" == "거실형광등꺼줘")
 → RouteCache.get (cache.lookup)  키가 있고 장치 목록 지문이 같으면 저장된 실행 계획(actions/queries)
```
- 없으면 거절 → P4 또는 P5. 답변 문장은 저장하지 않고 실행 결과로 다시 만듭니다.
- 실측: 같은 조회 질문이 첫 번째 P5 1.64초 → 두 번째 캐시 0.03초 (2026-11-10).

#### P3 LOCAL_LLM — 로컬 SLM이 집 상황을 보고 판단 (`router/paths/p3_local_llm/`, **2026-11-10 운영에서 제외, 평가용**)

```
house()                                     현재 상태 + 최근 기록 스냅샷
 → event_select.select (p3.context)          발화에 나온 장치·사건과 관련된 기록만 고름 (규칙, 1 ms 미만)
 → context_text.render                       장치 목록 + 가능한 서비스 + 상태 + 기록 텍스트
 → prompt.build_messages                     판단 규칙 + 집 상황 + 발화
 → LocalLLM.chat_json (p3.generate)          JSON 스키마로 출력 형식을 강제해 생성 (llama.cpp)
 → llm_gate.gate (p3.gate)                   JSON·스키마·handoff=none·검증기 통과해야 함
```
- 모델이 `handoff=vision/external`을 내거나 게이트에서 탈락하면 `PathRejected`로 처리되고, P4/P5로 넘어갑니다.
- 평가 44문항에서 정답률이 낮고(가장 나은 EXAONE 4.0 1.2B도 14/44) Pi CPU 지연도 약 41초라, 면담 후 운영 경로에서 뺐습니다. 평가와 모델 비교는 [eval/README.md](eval/README.md)의 P3 항목에 있습니다.

#### P4 CLOUD_PRIVACY — 카메라가 필요한 질문 (`router/paths/p4_cloud_privacy/`)

```
camera_select (p4.camera)   발화의 위치로 카메라 선택 → 스냅샷 1장
 → RawImageHold             원본은 메모리에서만, 요청이 끝나면 0으로 덮어 폐기
 → limit_size → masker (p4.mask)   긴 변 1024로 축소 → 운송장·얼굴 검출 → 무작위 노이즈로 교체
 → to_data_url (p4.encode)  마스킹본만 JPEG로 인코딩
 → VLM.chat_json (p4.vlm)   OpenRouter 클라우드 VLM
 → gate (p4.gate)           answer만 허용 (P4는 장치를 제어하지 않음)
```
- **마스킹이 실패하면 이미지를 보내지 않고 거절합니다** (fail-closed). 검출기 모델 파일이 없을 때도 마찬가지입니다.
- 예: "현관에 택배 왔어?"

#### P5 CLOUD_DIRECT — 처음 보는 입력을 클라우드 LLM이 처리 (`router/paths/p5_cloud_direct/`)

```
topics (p5.topics)          날씨·미세먼지 표현, 등록 종목+주가 표현이면 API 주제
                            API로 못 받는 외부 정보(뉴스·검색·환율·미등록 종목 …)면 모델을 부르지 않고 "확인할 수 없어요"로 끝
 → context (p5.context)      [장치 목록: ID·이름·가능한 서비스] + [공유 가능한 장치의 현재 상태] + [API 사실: 관측 시각·출처]
 → LLM.chat_json (p5.llm)    gpt-6-luna, 장치 ID·서비스를 이 집의 목록(enum)으로 제한한 JSON 스키마
 → gate (p5.gate)            JSON·스키마·handoff=none·공통 검증기 (router/common/llm_gate.py)
```
- control(제어)·query(조회)·answer(답변)·clarify(되묻기)를 모두 냅니다. 성공한 control·query는 캐시에 저장됩니다.
- 웹 검색은 하지 않습니다. 주가는 Yahoo Finance(비공식 API, 10분 캐시), 날씨·미세먼지는 Open-Meteo(1시간 캐시)로 받습니다.
- 재실 센서 상태와 기록은 클라우드로 보내지 않습니다. 상태는 `config/external.yaml`의 `cloud_shareable_kinds` 장치만 보냅니다.
- 예: "거실 형광등 꺼줘"(사전에 없는 말 → control → 캐시 저장), "오늘 날씨 어때?", "삼성전자 주가 얼마야?", "오늘 뉴스 알려줘"(→ 확인할 수 없어요)

### 3.4 발화별로 실제로 거치는 경로 (현재 운영 구성)

| 발화 | 거치는 순서 | 결과 |
|---|---|---|
| 거실 불 꺼줘 | P1 처리 | 거실 불 끔 |
| 켜져 있는 거 다 꺼줘 | P1 거절(장치 종류 없음) → P2 처리 | 켜진 장치 모두 끔 |
| 꺼줘 | P1 거절 → P2 되묻기 | "…가 켜져 있어요. 모두 끌까요?" → 다음 발화를 `dialog`가 처리 |
| 과실 불 꺼줘 (STT 오류) | P1 원문 거절 → 보정문 "거실 불 꺼줘"로 P1 처리 | 거실 불 끔 |
| 현관에 택배 왔어? | P1·P2 거절 → 이미지 표현 있음 → P4 | 마스킹한 사진으로 VLM 답변 |
| 오늘 날씨 어때? | P1·P2 거절 → 이미지 표현 없음 → P5(API 모드) | 캐시된 날씨로 답변 |
| 샤워하려고 | P1·P2 거절 → 캐시 없음 → P5 | 클라우드가 답변 (answer라 캐시에 저장 안 함) |
| 거실 형광등 꺼줘 (처음) | P1·P2 거절("형광등" 모름) → 캐시 없음 → P5 control | 거실 불 끔 → **캐시에 저장** |
| 거실 형광등 꺼줘 (두 번째) | P1·P2 거절 → **캐시 적중** | 클라우드 없이 거실 불 끔 |
| 그거 아니야 (캐시 처리 직후) | 정정 표현 | 방금 쓴 캐시 항목 삭제 |
| 대통령 선거 누가 이길까? | 민감 주제 필터 | "그 질문은 민감한 주제라 답변할 수 없어요" |
| 오늘 뉴스 알려줘 | P1·P2 거절 → P5(API로 못 받는 외부 정보) | 모델을 부르지 않고 "확인할 수 없어요" |

### 3.5 느린 경로 안내

`Assistant.on_path_start`가 경로를 시작할 때마다 서버의 `/status`에 기록합니다.
음성 단말은 이 값을 보고 P4·P5에 들어간 요청이면 "잠시만 기다려주세요"를 먼저 재생합니다. 캐시 적중은 빠른 경로라 안내하지 않습니다.

---

## 4. 실행

| 무엇 | 명령 | 가상환경 |
|---|---|---|
| Router 서버 | `python -m router.server --port 8300` (`deploy/siot-router.service`) | `.venv` |
| NPU STT 서버 | `python -m router.stt.npu.server --port 10300 --bundle data/npu/qat_v3` | `.venv-npu` |
| 음성 단말 | `python -m voice_terminal --thr 0.95` | `.venv-kws` |
| 발화 하나 시험 | `python -m router.cli --dry-run "침실 불 꺼줘"` | `.venv` |
| 단위 테스트 | `python -m pytest -q` (실제 HA 테스트는 `-m live`) | `.venv` |

비밀값(HA 토큰, OpenRouter 키)은 `.env`에 두며 git에 올리지 않습니다. 단위 테스트는 빈 설정 파일을 보게 되어 있어 실제 키를 읽지 않습니다.
