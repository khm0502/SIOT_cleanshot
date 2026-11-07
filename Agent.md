# SIOT Cleanshot — AI-assisted Home IoT

> 이 문서는 팀원과 코딩 에이전트가 같이 보는 **기준 문서**다.
> 설계 결정이 바뀌면 코드보다 이 문서를 먼저 고친다.
> 마지막 갱신: 2026-11-05

---
## 0. 코딩 스타일

- 각 코드 파일의 첫머리 주석 하나에 역할과 구현 상태(작업중 / 미검증: 코드는 완성했으나 검증 전 / 검증됨)를 정리한다. 코드 중간의 설명 주석은 최소화한다.

- 코드는 모듈 단위로 작성한다. 한 파일이 100줄을 크게 넘지 않도록 기능을 나누고, 데이터 파이프라인마다 필요한 모듈을 호출해 조합한다.


## 1. 목표

기존 홈 IoT는 정해진 명령어를 장치 동작에 1:1로 대응시키거나, 인터넷 검색 결과를 읽어 주는 수준에 머문다.
이 프로젝트는 **사용자 발화(명령어뿐 아니라 평문)에서 의도를 추론**해, 사용자가 원하는 데이터나 작업을 수행하는 홈 IoT를 만든다.

핵심 아이디어는 **비용이 낮은 경로부터 차례로 시도하는 캐스케이드**다.

```
LOCAL_DIRECT → LOCAL_CONTEXT → LOCAL_LLM → CLOUD (PRIVACY / DIRECT)
 규칙 파서       센서·장치 상태    로컬 SLM      클라우드 LLM / VLM
```

- 잘 되던 명령어 기반 작업은 그대로 빠르게 처리한다. AI 경로로 억지로 넘기지 않는다.
- 규칙만으로 처리할 수 없을 때만 다음 단계로 넘긴다.

---

## 2. 확정된 결정 (2026-11-05)

| # | 항목 | 결정 |
|---|---|---|
| 1 | 라우팅 방식 | **캐스케이드.** 각 단계가 "여기서 처리해도 되는 조건"을 검사해서 통과하면 처리하고, 아니면 다음 단계로 넘긴다. 별도의 경로 분류기는 두지 않는다. |
| 2 | MVP 범위 | **음성으로만 시작한다.** 센서 이벤트로 시작하는 능동 제안은 MVP 검증 후에 넣는다. |
| 3 | 검출 방식 | **KWS(웨이크워드)를 쓴다.** HA Assist 파이프라인 구조에 그대로 맞는다. |
| 4 | HA 연동 | HA Assist가 음성 입출력(마이크, STT, TTS)을 맡는다. 우리 로직은 **얇은 커스텀 대화 에이전트(`siot_agent`)를 거쳐 외부 Router 서비스**에서 실행한다. |
| 5 | LOCAL_DIRECT | **직접 구현한다.** HA의 `prefer_local_intents`는 끈다. 모든 요청이 우리 Router를 지나야 경로별 통계를 낼 수 있다. |
| 6 | 조회 명령 | LOCAL_DIRECT에 **조회 유형**("불 꺼졌어?")을 포함한다. |
| 7 | 부정 명령 | "불 끄지 마" 같은 부정 명령은 IoT 명령으로 다루지 않는다. 파서 대상에서 뺀다. |
| 8 | 복합 명령 | 파서에서 하위 명령으로 쪼갠다. **하나라도 파싱에 실패하면 전체를 다음 단계로** 넘긴다(all-or-nothing). |
| 9 | 모호한 컨텍스트 | "추워"처럼 후보가 여러 개면 **관련 장치 상태를 음성으로 보고하고 질문**한다(멀티턴). |
| 10 | LLM·클라우드 출력 | **JSON structured output**으로 받는다. 로컬 Python이 검증한 뒤 HA API로 호출한다. 모델이 HA를 직접 호출하지 않는다. |
| 11 | 개인정보 (MVP) | **얼굴 마스킹**, **택배 송장번호 마스킹**만 한다. |
| 12 | 개발 방식 | **경로별 대표 시나리오 1개씩** 정해서 P1→P5 순서로 하나씩 end-to-end 검증한다. 라우팅은 **이상적 라우터(OracleRouter)**로 대신하고, 실제 라우터(캐스케이드/학습형)는 경로 검증이 끝난 뒤 같은 인터페이스로 교체한다. |
| 13 | 경로 모듈 경계 | 경로는 발화 → `RouteOutput`까지만 만든다. 검증 → 실행 → 응답은 모든 경로가 공유하는 공통 꼬리(`router/app.py`)가 한다. 처리할 수 없으면 `PathRejected`를 던진다(캐스케이드에서 다음 경로로 넘기는 신호). |
| 14 | 규칙 승격 (P3-b) | 처음 보는 발화(예: "잘 거야")를 SLM이 동작 세트로 제안하고, 사용자 확인 후 P1 파서·매크로로 등록한다. 쓸수록 LLM 경로가 줄어드는 구조. P1~P5 검증 후 진행. |
| 15 | 없는 장치 | 시나리오에 필요한데 집에 없는 장치는 **HA 더미(조명 그룹·템플릿 엔티티 등)로 만들어 검증**한다. Router 정책은 바꾸지 않는다. 더미는 `config/devices.yaml`에 `[검증용 가상 장치]`로 표시한다. |
| 16 | 경로별 측정 | 경로를 하나 끝낼 때마다 `eval/bench/cases.py`에 측정 케이스를 추가하고 실제 HA로 레이턴시를 잰다(§9.3). |
| 17 | 클라우드 연결 | 클라우드 LLM·VLM은 **OpenRouter API**(OpenAI 호환)로 붙인다. **모델: `openai/gpt-6-luna`**(2026-11-06 선택), 추론 강도 `low`. 코드에 고정하지 않고 `.env`의 `OPENROUTER_MODEL`, `OPENROUTER_REASONING`으로만 정한다. 키는 `OPENROUTER_API_KEY`. 단위 테스트는 실제 키를 읽지 않는다. |
| 18 | P4 마스킹 검출기 | 실데이터 학습이 필요한 검출기(운송장 라벨, 얼굴, 개인정보 글자)는 **팀원이 `MASKING/` 아래에서** 만든다. 명세·합격 기준·연결 규격은 [`MASKING/SPEC.md`](MASKING/SPEC.md). 지금 `router/privacy/`의 검출기는 합성 이미지에서만 확인한 임시 기준선이다. |
| 19 | P5 외부 정보 | **자주 묻는 정보(날씨·미세먼지)는 API로 받아 캐시**하고, 1시간마다 타이머로 갱신하며 질문 시 캐시가 오래됐으면 그 자리에서 다시 받는다. **드문 정보는 웹 검색 가능한 모델**이 찾아서 답하고, 출처가 없으면 게이트에서 탈락시킨다. 둘 다 JSON(`ExternalAnswer`)으로 받는다. 클라우드로 보내는 집 정보는 장치 현재 상태만이고, 재실·이력은 보내지 않는다. |
| 20 | 요청 로그 | **모든 요청을 항상 로그로 남긴다**(성공·거절·예외 모두). 위치 `data/logs/requests-YYYY-MM-DD.jsonl`(`SIOT_LOG_DIR`). 디버깅의 기본 자료이며, 이미지 같은 원본은 남기지 않는다. |
| 21 | 평가 재현성 | P3 평가는 기준선 당시 장치 목록·정책 고정본(`eval/p3/catalog.yaml`, `policy.yaml`)을 쓴다. 집에 더미 장치가 늘어도 평가셋 정답과 기준선 비교가 바뀌지 않게 하기 위해서다. |

---

## 3. 실행 환경 (Rubik Pi, `~/home-iot`)

기존 HA 스택은 그대로 쓴다. **`~/home-iot` 아래 데이터(HA `.storage`, Zigbee/Matter 페어링)는 직접 수정하지 않는다.**

| 서비스 | 주소 | 비고 |
|---|---|---|
| Home Assistant | `http://localhost:8123` | REST / WebSocket API |
| faster-whisper (STT) | `tcp://localhost:10300` | Wyoming, `small` int8, ko |
| Piper (TTS) | `tcp://localhost:10200` | Wyoming, `ko_KR-kss-medium` |
| Mosquitto | `127.0.0.1:1883` | Zigbee2MQTT 브로커 |
| Zigbee2MQTT | `:8080` | 웹 UI |
| Matter server | `:5580` | |
| ESPHome | `:6052` | 위성(마이크/스피커) 기기 빌드 |

HA에서 해야 할 설정:
- Assist 파이프라인 "음성파이프라인"의 대화 에이전트를 `siot_agent`로 바꾼다.
- `prefer_local_intents`를 끈다.
- 웨이크워드 엔진을 추가한다(openWakeWord 컨테이너 또는 ESPHome microWakeWord).
- Router 전용 HA 장기 토큰을 발급한다. **토큰은 `.env`에만 저장하고 git에 올리지 않는다.**

모델 파일(`models/`, git 제외)은 아래처럼 받는다.
```bash
mkdir -p models
# P3 로컬 SLM (기준선) — sha256 6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e
curl -L -o models/qwen2.5-1.5b-instruct-q4_k_m.gguf https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/qwen2.5-1.5b-instruct-q4_k_m.gguf
# P4 얼굴 검출 (YuNet) — sha256 8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4
curl -L -o models/face_detection_yunet_2023mar.onnx https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx
```
`.env` 키: `HA_TOKEN`, `OPENROUTER_API_KEY`, `OPENROUTER_MODEL` (클라우드 모델은 미정)

---

## 4. 전체 흐름

전체 경로 플로우차트: [`docs/flowchart/siot_flow.vsdx`](docs/flowchart/siot_flow.vsdx)
- 미리보기: [`docs/flowchart/siot_flow.svg`](docs/flowchart/siot_flow.svg)
- 생성기: [`docs/flowchart/gen_flowchart.py`](docs/flowchart/gen_flowchart.py). 노드나 경로를 바꿀 때는 생성기를 고쳐서 다시 만든다.

```mermaid
flowchart TD
  U([사용자 발화]) --> KWS[KWS 웨이크워드] -->|감지| VAD[VAD] --> STT[STT faster-whisper] --> AG[siot_agent → Router]
  AG --> PEND{답변 대기 중인 대화?}
  PEND -->|예| REPLY{긍정/부정/기타}
  REPLY -->|긍정| VAL
  REPLY -->|부정| RESP
  REPLY -->|기타| NORM
  PEND -->|아니오| NORM[정규화] --> SPLIT[복합 명령 분리] --> D{전부 규칙 파싱?}
  D -->|예| DIRECT[LOCAL_DIRECT 제어/조회] --> VAL
  D -->|아니오| V{이미지 필요?}
  V -->|예| CP[CLOUD_PRIVACY 스냅샷→마스킹→VLM] --> VAL
  V -->|아니오| C{컨텍스트로 해석 가능?}
  C -->|예| CQ[Context Store 조회] --> CAND{후보/동작 확정?}
  CAND -->|확정| VAL
  CAND -->|여러 개| ASK[상태 보고 + 질문] --> RESP
  CAND -->|후보 없음| SLM
  C -->|아니오| SLM[LOCAL_LLM → JSON] --> G{SLM 출력 판정}
  G -->|통과| VAL
  G -->|이미지 필요| CP
  G -->|외부 정보/실패| CD[CLOUD_DIRECT → JSON] --> VAL
  VAL[공통 검증기] --> OK{검증 통과?}
  OK -->|아니오| ERR[오류 안내] --> RESP
  OK -->|예| RISK{위험 동작?}
  RISK -->|예| CONF[확인 질문] --> RESP
  RISK -->|아니오| EXEC[HA API 호출] --> RESP[응답 문장] --> TTS[Piper TTS] --> CONT{대화 계속?}
  CONT -->|예| VAD
  CONT -->|아니오| END([대기])
```

---

## 5. 경로 정의 · 대표 시나리오

경로 번호는 코드의 `PathId`와 같다. 시나리오 원본: [`eval/scenarios.yaml`](eval/scenarios.yaml)

| # | 경로 | 진입 조건 | 대표 시나리오 | 왜 이 경로인가 | 상태 |
|---|---|---|---|---|---|
| **P1** | LOCAL_DIRECT | 하위 명령 전부가 규칙 파서로 완전히 파싱되고, 장치 후보가 1개 | "침실 불 꺼줘" (+ "거실 불 꺼줘", 조회 "침실 불 꺼졌어?") | 동작·대상·위치가 발화에 다 있어 템플릿만으로 엔티티가 정해진다. AI가 필요 없다. | **검증됨** (가짜 HA + 실제 전구) |
| **P2** | LOCAL_CONTEXT | 대상이 이름이 아니라 현재 상태로 정해짐 | "켜져 있는 거 다 꺼줘" | 파서는 동작만 알고, 무엇을 끌지는 상태 조회로 **결정적으로** 확정된다. 추론이 필요 없다. | **검증됨** (가짜 HA + 실제 전구) |
| **P3** | LOCAL_LLM | 시간 표현·사건 해석이 필요한 평문, 외부 정보 불필요 | "나 아까 나갈 때 창문 닫고 나갔어?" | "나갈 때"를 재실 종료 사건으로 해석하고 창문 이력과 대조해야 한다(규칙으로 정의 불가). 재실 이력은 생활 패턴이라 **외부로 보내면 안 된다**. | 대기 |
| **P4** | CLOUD_PRIVACY | 이미지를 봐야 답할 수 있음 | "현관에 택배 왔어?" | 이미지에 배달원 얼굴·송장(이름·주소·전화)이 있어 마스킹 후에만 클라우드 VLM으로 보낸다. | **로컬 구간 검증됨** (합성 현관 이미지 + 가짜 VLM). 실제 VLM은 모델 확정 후 |
| **P5** | CLOUD_DIRECT | 집 밖 실시간 정보 필요, 함께 보내는 정보에 개인정보 없음 | "오늘 미세먼지 어때? 창문 열어놔도 돼?" | 미세먼지는 HA에 없다. 보내는 집 정보는 창문 열림 여부뿐이다. | **로컬 구간 검증됨** (실제 Open-Meteo + 가짜 LLM). 실제 LLM은 모델 확정 후 |

경로 구분 기준:
- P1 vs P2: 대상이 **발화**로 정해지는가, **상태**로 정해지는가
- P2 vs P3: 조회 결과로 **결정적으로** 정해지는가, **추론**이 필요한가
- P3 vs P5: 보내면 안 되는 데이터를 다루는가

**검증용 가상 장치**: 원룸이라 조명이 하나뿐이다. 그래서 HA 조명 그룹 헬퍼 `light.living_test_light`(이름 "거실 테스트 조명", 영역 거실, 멤버는 `light.bedroom_bulb` 하나)를 만들어 "거실 불"을 검증한다. Router 정책은 바꾸지 않고 HA 쪽에만 둔 트릭이다. 실제 거실 조명이 생기면 HA 도우미와 `config/devices.yaml` 항목을 삭제한다.

---

## 6. 단계별 명세

### 6.1 Detection — KWS
- 후보는 두 가지다.
  - 서버의 openWakeWord(Wyoming 컨테이너 추가)
  - ESPHome 위성의 microWakeWord(기기에서 직접 검출)
- 측정 항목:
  - 생활 소음(TV, 대화, 주방 소리) 환경에서 시간당 오탐 횟수
  - 실제 호출했을 때 미탐률
  - 마이크와의 거리별 인식률
- 마이크 하드웨어: ReSpeaker XVF3800 사용 여부를 확정해야 한다(§12).
- **결정 (2026-11-06): openWakeWord, 웨이크워드 "헤이 꼬붕".** 한국어 기본 모델이 없어 직접 학습 (서버 `~/workspace/projects/wakeword-ko`).
  - 데이터: Qwen3-TTS 음성복제(Zeroth 화자 200명)로 양성 6000·헷갈리는 말 3000(헤이 꼬북/꼬부기/고붕, 헤이 구글 등; "꼬봉"은 같은 말로 보고 제외) 합성 + 증강(잔향·전화대역·잡음·배경 대화), 음성 쪽은 우리 명령문 합성 7400, 한국어 말소리(Zeroth+FLEURS 약 58시간), openWakeWord ACAV100M 특징 2000시간(**CC-BY-NC-SA — 비상업 연구용, 상용화 시 교체**).
  - 모델: openWakeWord 임베딩 16프레임 위 작은 DNN(약 21만 파라미터, ONNX 0.86MB). 루빅파이 `data/kws/hey_kkobung.onnx` (git 제외).
  - **v2 결과 (검증 화자 20명 합성, 임계값 0.95)**: 재현율 **0.898**, 시간당 오탐 **0회** (한국어 연속 음성 약 2시간 + 일반 오디오 10.7시간). 임계값 0.5면 재현율 0.929 / 한국어 오탐 1.26회/시간.
  - 약점: 거의 같은 소리('헤이 고붕'·'헤이 코붕' 거의 다 반응, '헤이 꼬북'·'꼬부기' 절반 이상) — 일상에서 나올 일은 드묾. 실제 목소리 미검증.
  - **실제 목소리 실측 (2026-11-06, 루빅파이 CPU, 실시간처럼 80ms 조각 스트리밍, `python -m eval.kws.run`)**: 김현민 "헤이 꼬붕" 휴대폰 녹음 14개 → **재현율 14/14** (최고 점수 0.9997~1.0, 임계값 0.95 에서도 전부). 웨이크워드 없는 대본 녹음 8분(김현민 58 + 정동채 5파일) → **오탐 0회** (최고 점수 0.005). CPU 80ms 조각당 4.5ms (코어 하나의 약 6%). `eval/results/kws_hey-kkobung-v2_20261106.json`. 실행 환경 `.venv-kws` (openwakeword 0.6, `--no-deps` + onnxruntime·scikit-learn; tflite 불필요).
  - 한계: 화자 1명·조용한 방·14개. 다음: 정동채 등 다른 화자 녹음, 마이크 연결 시 wyoming-openwakeword 에 붙이고 생활 소음(TV 등) 오탐 측정. 임계값은 0.95 로 시작.

### 6.2 STT
- **실서비스 (2026-11-06 10:37 교체)**: NPU Whisper qat-v2 — systemd `siot-stt-npu` (`deploy/siot-stt-npu.service`, `router/stt/npu/server.py --port 10300 --bundle data/npu/qat_v2`). HA 설정(`stt.faster_whisper` → localhost:10300)은 그대로.
  - 이전 CPU 컨테이너 `whisper`(faster-whisper small int8, CPU 6스레드)는 **멈춰만 둠** (compose.yaml 미수정). 되돌리기: `sudo systemctl disable --now siot-stt-npu && sudo docker start whisper`. ⚠ `~/home-iot` 에서 `docker compose up -d` 하면 whisper 가 다시 :10300 을 잡으려다 충돌 — 그 전에 compose 정리 필요.
  - **HA 경유 실측 (HA REST STT → Wyoming → NPU, 58문장)**: CER 0.066 (완벽 41/58), **지연 p50 0.90초 / p95 1.16초** (최소 0.64, 최대 1.23; P1 문장 p50 0.89초). 이전 CPU 5.39초 대비 약 6배 빠름. HA 경유 오버헤드는 측정 오차 수준(직접 호출 p50 0.90초와 같음). 지연은 출력 글자 수에 비례(디코더 토큰당 약 35ms + 인코더 약 0.3초). `eval/results/stt_ha-npu-qat-v2_20261106_1039.json`, 도구 `python -m eval.stt.run --ha stt.faster_whisper`.
  - **다른 화자 검증 — 정동채 녹음 (2026-11-06, HA 경유, 학습에 안 쓴 화자)**: 5파일을 무음으로 잘라 57조각(`eval/stt/segment.py`, `python -m eval.stt.run_long`) → CER **0.065** (완벽 40/56), 지연 p50 0.89초 / p95 1.13초 — 김현민(0.066)과 같은 수준. `eval/results/stt_ha-npu-qat-v2-dongchae_20261106_1110.json`
    - 대조 오류 보정: '환풍기 켜줘 에어컨 켜줘'(두 문장이 한 조각, 둘 다 정확)와 'TV 꺼줘'→'티비 꺼줘'(히터 꺼줘로 잘못 대조)는 받아쓰기 오류가 아님. 보정하면 **P1 장치 명령 전부 정확** (요약의 p1_kept 16/17 의 실패 1건이 이 대조 오류).
    - 남은 오류 유형은 김현민과 같다: 숫자 표기(22도→이십 이 도), 드문 단어(식기세척기·정류장·로봇청소기·가전제품), 구어(건조한→곧두한).
  - **측정 기준 주의**: 위 STT 지연은 '음성 전체가 도착한 시점 → 텍스트'다(파일을 한 번에 보냄). 실제 파이프라인의 **말 끝 감지 대기(VAD 무음 대기, 미측정)** 가 빠져 있고, NPU 서버는 AudioStop 후에야 처리를 시작해 말하는 동안 미리 처리하지 않는다.
  - **말 끝 감지 대기 (2026-11-06 시뮬레이션, `python -m eval.stt.vad_sim`)**: HA 실제 VAD(MicroVad + VoiceCommandSegmenter)에 녹음 114개(김현민 58 + 정동채 56)를 넣어 설정별 비교. HA 선택지는 위성별 'Finished speaking detection' = relaxed 1.25 / **default 0.7 (현재)** / aggressive 0.25초.
    - 결과: **aggressive 0.25초에서도 단어 손실 0건** (잘림 표시 6건은 말 끝 숨소리·잔향 뒤에 끊긴 것 — 받아쓴 텍스트가 전체 음성과 같음). 말 끝→판정은 설정값 그대로(0.25 / 0.7초).
    - **결정 (2026-11-06, 수정): 무음 0.3초 (보수적으로)** — 체감 지연 약 0.4초 단축. 근거: 웨이크워드로 깨운 뒤 하는 짧은 명령이고, 망설임은 보통 '음…'(유성음 → VAD 가 말소리로 봄)이라 무음으로 세지 않으며, 말 시작 전 고민은 판정 대상이 아님(최대 15초 대기). 시뮬레이션 0.3초: 단어 손실 0/114.
      ⚠ HA 는 0.25 / 0.7 / 1.25 세 값만 고를 수 있다(`assist_satellite` 가 VadSensitivity 프리셋으로만 silence_seconds 를 정함, 코드 수정 없이는 0.3 불가). → **마이크 위성 프로그램 쪽에서 직접 말 끝을 판정**(같은 MicroVad, 0.3초)해 오디오 스트림을 끝내고, HA 쪽은 default 0.7 로 둬서 우리 판정이 먼저 걸리게 한다. 마이크 연결 때 구현.
    - 참고: HA 는 1초 이상 이어진 말소리가 있어야 무음 카운터를 초기화하므로, 짧게 끊어 말하면 쉼이 누적돼 더 빨리 끊긴다.
  - 체감 지연(추정, 말 끝 → 응답 문장): VAD 무음 대기(현재 0.7초, aggressive 면 0.25초) + STT 0.9초 + P1 0.04–0.25초 + TTS(미측정). STT+P1 만 약 1.0–1.2초. 실측은 실제 마이크로 HA 파이프라인 단계별 이벤트 시각을 보고 잰다(KWS 연결 때).
- 측정 도구: `router/stt/wyoming_stt.py`(Whisper 직접 호출), `eval/stt/`(대본·변환·CER·대조). 녹음은 `data/stt_audio/`(git 제외 — 목소리는 개인정보).
- **1차 측정 (2026-11-06, 휴대폰 녹음, 조용한 방, 화자 1명, 58문장)** — `eval/results/stt_whisper-small_phone-quiet_20261106.json`

  | 지표 | 값 |
  |---|---|
  | 글자 오류율(CER) | 평균 0.114, 중앙값 0.100. 완벽 25/58, 0.2 초과 14/58 |
  | **지연** | **p50 5.4초, p95 6.0초** (약 2.3초 음성 → 음성 길이의 2배). 가장 큰 문제 |
  | P1 결과 유지 | 18문장 중 11개만 받아쓰기 후에도 같은 결과. 7개는 장치·위치 단어 오인식으로 **거절**(잘못 실행된 경우는 없음) |

  - 자주 틀린 단어: 꺼줘→꺼져(반복), 거실→과실, 침실→진실, 환풍기→한풍기/황풍기, 제습기→재습기, 블라인드→블라인도, 집안 습도→지반속도, 현관→경관
  - 개선 후보: ① Whisper 초기 프롬프트에 장치 어휘 넣기 ② 자주 틀리는 표현을 어휘 사전 별칭으로 추가 ③ 모델 크기 비교(base/medium) ④ NPU 실행(정동채 `npu_whisper`)으로 지연 감소
- **초기 프롬프트 효과 (2026-11-06, 같은 58문장)** — `python -m eval.stt.run`, 원자료 `eval/results/stt_small-base_*`, `stt_small-prompt_*`, `stt_small-prompt-short_*`
  - 프롬프트는 어휘 사전(위치·장치·동작)으로 자동 생성한다(`router/stt/prompt.py`). 평가 대본 문장은 넣지 않는다.

  | 지표 | 기본 | 긴 프롬프트(401B) | 짧은 프롬프트(177B) |
  |---|---|---|---|
  | CER 평균 | 0.114 | **0.061** | 0.062 |
  | 완벽 / 0.2 초과 | 25 / 14 | **40 / 6** | 39 / 8 |
  | P1 결과 유지 | 11/18 | 16/18 | **17/18** |
  | 지연 p50 / p95 | 5.4 / – 초 | 6.2초 (+0.8) | **5.8 / 6.5초 (+0.4)** |

  - 짧은 프롬프트 = 위치 + 장치 대표 이름 + 습도 + 켜줘/꺼줘/열어줘/닫아줘 (`python -m router.stt.prompt short`). 긴 것과 6문장만 다르고 정확도는 같은 수준, 지연은 절반 → **짧은 프롬프트 채택**.
  - 고쳐진 것: 꺼져→꺼줘(8문장), 재습기→제습기, 한풍기→환풍기, 블라인도→블라인드, 지반속도→집안 습도, 경관→현관. 21문장 중 20개 개선, 1개 악화.
  - 남은 것: 거실→과실, 침실→짐실 (→ 텍스트 보정 모듈 B로). 부작용: 쉼표가 붙음(정규화로 무해), 지연 +0.8초(프롬프트 축소로 일부 회복 가능).
- **STT 보정 (2026-11-06)** — 짧은 프롬프트 + 아래 두 가지. 남은 오류 19문장 분류: 숫자 표기(채점상만 차이) / 연음·격음 그대로 적기(지반←집안) / 비슷한 모음·자음(과실←거실) / 프롬프트 밖 드문 단어(줄까←주가) / 단어 경계 사라짐(닫혀줘←다 켜줘)
  - **모듈 B** (`router/nlu/stt_fix.py` + `router/paths/stt_fixing.py`): 위치·장치 사전 단어와 자모 거리 1(네 글자 이상 2)인 어절 앞부분을 사전 단어로 바꾼다. 동작·수량어 등 다른 사전 표현으로 시작하는 어절은 건드리지 않는다('전부'→'전구' 방지). **P1·P2가 원문을 거절하고 보정문이 통과할 때만 채택**, 보정 내용은 trace `p1.stt_fix` note(요청 로그)에 남는다.
  - 결과(`python -m eval.stt.rescore`): P1 결과 유지 기본 11→16/18, 긴 프롬프트 16→18/18, **짧은 프롬프트 17→18/18**.
  - **모델 경로(P3·P4·P5)**: 사전 밖 단어는 모델이 문맥으로 읽게 프롬프트에 전사문 오타 안내를 넣었다(`router/common/transcript.py`, p3-v2·p4-v3·p5-v2). p3-v1 기준선은 다시 재야 한다(t01/t22 수정과 함께). 오타 문장에 대한 모델 실제 반응은 아직 안 쟀다.
- **CPU Whisper 는 지연 때문에 못 쓴다 → NPU 로 간다 (2026-11-06 결정)**. 현재 HA whisper(:10300)는 `Systran/faster-whisper-small`(rev 536b066) int8, CTranslate2 4.8.2 = **CPU 전용**(NPU 미사용), 6스레드(큰 코어 4 + 작은 코어 섞임) → p50 5.4초. 초기 프롬프트·모듈 B 같은 보정 방식은 NPU 모델에도 그대로 쓴다.
  - **경로 A — Qualcomm 사전 컴파일**: AI Hub `Whisper-Small-Quantized`(openai/whisper-small 다국어, w8a16, QCS6490 context binary, v0.66.0). 공개 수치 인코더 235ms + 디코더 24ms/토큰 → 짧은 명령 약 0.7초 예상. 언어는 하드코딩 아님 — 디코딩 시작 토큰에 `<|ko|>` 를 직접 넣는다.
    - QAIRT 2.50 으로 컴파일돼 있어 시스템 QAIRT 2.46(apt 최신 2.49)으로는 로드 실패("newer context binary on old SDK", 확인함). QCS6490 파일은 2.50 릴리스부터만 있음.
    - 시스템은 그대로 두고 QAIRT 2.50 런타임 파일 5개만 `data/npu/qairt/` 에 받음(git 제외). 스모크 테스트 `eval/npu/smoke.sh` — 외부 실행 파일이라 사용자 허용 후 실행.
    - 위험: 양자화 보정 데이터가 영어 위주일 가능성 → 한국어 정확도는 녹음 58문장으로 반드시 잰다.
  - **경로 A 결과 (2026-11-06, 같은 58문장)** — `router/stt/npu/`(.venv-npu, onnxruntime-qnn 2.7.0 = QAIRT 2.51), Wyoming 서버 `python -m router.stt.npu.server --port 10302`

    | 구성 | CER | 완벽 | P1 유지 (보정 후) | 지연 p50 / p95 |
    |---|---|---|---|---|
    | CPU faster-whisper small, 프롬프트 없음 | 0.114 | 25 | 11 (16)/18 | 5.39 / 6.09초 |
    | CPU + 짧은 프롬프트(77토큰) | 0.062 | 39 | 17 (18)/18 | 5.83 / 6.49초 |
    | **NPU w8a16, 프롬프트 없음** | 0.154 | 20 | 9 (13)/18 | **0.83 / 1.00초** |
    | NPU + 미니 프롬프트("침실, 거실, 켜줘, 꺼줘." 15토큰) | 0.123 | 25 | 11 (14)/18 | 1.35 / 1.56초 |

    - 지연은 6.5배 줄었지만 양자화로 정확도가 떨어짐: 꺼줘→꺼죠, 침실→팀실·진질, 거실→거짓·과질, 히터→기타. 프롬프트는 토큰마다 디코더를 한 번 더 돌려 약 35ms/토큰 → 77토큰 프롬프트는 +2.7초라 못 씀.
    - 디코더 한 스텝마다 교차 KV 캐시(약 27MB)를 다시 넘기는 부담이 있음 → IOBinding 등으로 줄이면 토큰당 시간이 줄 수 있음(미확인).
  - **경로 B 진행 (2026-11-06, 서버 프로젝트 `~/workspace/projects/whisper-ko-npu`)**
    - 컴파일 경로 확보: AIMET 내보내기 → QAIRT 2.50 x86(시스템 설치 없이 third_party) → V68 컨텍스트 바이너리 → `eval/npu/make_bundle.py` 로 래퍼 양자화값 교체. Qualcomm 기본 보정값으로 직접 컴파일한 묶음이 배포본과 같은 결과(CER 0.154, 0.82초) → 경로 검증됨.
    - 진단(58문장): float whisper-small 0.134 / Qualcomm 양자화 시뮬레이션 0.130 / NPU 실측 0.154. **양자화 자체 손실은 시뮬레이션상 거의 없고, 천장은 float 모델**. 실측과 시뮬레이션 차이(0.024)는 칩 연산 차이로 보임(입력 범위 잘림 아님).
    - qat-v1 (Zeroth+FLEURS 약 25k문장, 가중치 int8 QAT, 3에폭 26분): FLEURS 검증 CER 0.0815→0.0670 이지만 **58문장은 0.134→0.141 로 악화**. 드문 단어(주가·뉴스·환풍기)는 좋아졌으나 명령형 어미가 깨짐(닫아줘→다다줘, 틀어줘→틀어죠) — 낭독체 뉴스 데이터에 명령형 구어가 거의 없음. 한국어 보정 양자화 시뮬레이션 0.140 (양자화 손실 없음).
    - qat-v2 (qat-v1 데이터 + TTS 합성 명령문 ×3 + 증강, 56분): 사전 어휘로 명령형 구어 8000문장 생성(평가 대본 문장 제외) → Qwen3-TTS-1.7B(Apache-2.0) Zeroth 화자 200명 음성복제 → whisper-large-v3 로 통째 틀어진 합성만 제거(7140/7400 유지). FLEURS 검증 0.068(유지), **58문장 fp 0.041 / 시뮬레이션 0.041 / 루빅파이 NPU 실측 0.066 (완벽 41/58, p50 0.90s, P1 유지 17/18 → 보정 후 18/18)** — `eval/results/stt_npu-qat-v2_20261106_1027.json`. 번들 `data/npu/qat_v2`.
    - 컴파일 주의: 새로 보정하면 AIMET 이 MatMul 두 입력을 모두 16비트로 잡는데 V68 은 16x16 MatMul 불가("expected >= 73"). Qualcomm 배포본처럼 MatMul 두 번째 입력·KV 캐시를 int8 대칭으로 내려야 한다(서버 `src/whisper_ko_npu/v68.py`). 내려도 시뮬레이션 CER 변화 없음.
    - 남은 오류: 시뮬레이션↔실기기 차이(0.041→0.066, 기본 모델도 0.130→0.154로 같은 경향), 숫자·외래어 표기(22도→22°C, TV→티비 — 의미는 같음), 드문 단어(식기세척기·정류장·뉴스).
    - 다음 후보: 다른 화자 녹음으로 일반화 확인(합성 어휘가 우리 사전과 같음), KsponSpeech 구어(AI Hub 신청 필요), 시뮬레이션↔실기기 차이 원인 분석.
  - **경로 B — 한국어 기준 직접 양자화 (5090 서버)**: whisper-small 인코더·디코더 ONNX → 한국어 공개 음성(예: Zeroth-Korean, FLEURS ko — 우리 녹음은 평가용이라 보정에 안 씀)으로 보정(calibration) → QAIRT x86 도구로 V68 context binary 생성. AI Hub 계정 없이 로컬로 가능. 한국어 미세조정 체크포인트를 바탕으로 쓰는 것도 후보. A 결과(정확도 하락)로 **착수 필요** — 오류가 양자화 노이즈 형태라 한국어 보정 데이터가 가장 직접적인 해결책.
  - 한계: 화자 1명, 같은 녹음. → 2026-11-06 정동채 녹음으로 확인 (아래 실서비스 항목, CER 0.065).
- **라우터 설계 메모**: P1은 조회 표현만 있으면 붙잡는다. s58 "오늘 미세먼지 어때? 창문 열어놔도 돼?"는 P1이 창문 상태 조회로, s60 "오늘 낮 최고 기온 몇 도까지 올라가?"는 실내 온도 조회로 처리할 수 있다(원래는 P5). 캐스케이드 라우터를 만들 때 P1이 발화의 다른 내용(외부 정보 단어 등)을 무시하지 않도록 해야 한다.

### 6.3 `siot_agent` (HA 커스텀 컴포넌트)
- **로직을 넣지 않는다.** 텍스트를 Router로 전달하고, 받은 응답을 HA로 돌려주는 역할만 한다(100줄 내외).
- Router에 보내는 값: `text`, `conversation_id`, `device_id`(위성 기기 → 방 추정에 사용), `language`.
- Router에서 받는 값: `speech`(응답 문장), `continue_conversation`(마이크를 다시 열지 여부).
- Router 응답이 없거나 타임아웃이면 고정 오류 문구를 반환한다.

### 6.4 Router 서비스
- FastAPI 컨테이너로 만들고, `~/home-iot/compose.yaml`에 서비스로 추가한다.
- HA 없이도 텍스트 입력으로 전체 캐스케이드를 실행할 수 있어야 한다. 테스트와 평가에 필요하다.

- **음성 end-to-end 실측 (2026-11-06, `python -m eval.e2e.pipeline_run`)** — 김현민 녹음 7개를 HA 음성파이프라인에 실시간 속도로 흘림(마이크 대신). 말 끝 기준(초):

  | 문장 (경로) | 말 끝 감지(VAD 0.7 기본) | STT 끝 | 응답 문장 준비 |
|---|---|---|---|
  | 침실 불 꺼줘 / 켜줘 (P1, 실제 전구) | 0.74–0.78 | 1.52–1.57 | **1.78–1.82** |
  | 창문 열려 있어? / 거실 온도 / 습도 (P1 조회) | 0.47–0.58 | 1.34–1.43 | **1.35–1.46** |
  | 미세먼지 어때? 창문 열어놔도 돼? (P5 API) | 0.91 | 2.06 | 4.21 |
  | 내일 출근할 때 비 와? (P5) | 0.57 | 1.37 | 5.59 |

  - HA 의 tts-end 는 음성 URL 만 주고 실제 합성은 재생할 때 하므로, 첫 소리까지는 위 값 + TTS 약 0.4–0.7초(§6.15). → **P1 명령: 말 끝 → 첫 소리 약 1.8–2.5초**, 말 끝 감지를 0.3초로 줄이면(위성 연결 후) 약 0.4초 단축.
  - P5 는 클라우드 LLM 이 2–4초로 대부분. 7문장 모두 STT 정확, 경로 정답.

### 6.5 대화 상태 (pending)
- 질문형 응답(§6.9, §6.14)을 보내면 `conversation_id`별로 **보류 동작**을 저장한다. TTL은 가안으로 30초다.
- 다음 발화가 오면 먼저 보류 동작이 있는지 확인한다.
  - **긍정**("응", "켜줘", "그래") → 보류 동작을 검증기로 보낸다.
  - **부정**("아니", "됐어") → 취소 안내를 한다.
  - **기타** → 새 발화로 보고 정규화부터 처리한다.

- **구현 (2026-11-06)** — `router/dialog/` (pending: 대화별 보류 동작 TTL 30초 / reply: 답 판정 / followup: 실행·취소·새 요청), Assistant 가 라우팅 전에 확인.
  - 답 판정 순서: 부정(아니·됐어·괜찮아…) → 일부 선택("거실만" — 보류 동작 중 위치·종류가 맞는 것만) → 긍정(응·그래·네…, 한 글자는 띄어쓰기 단위) → 같은 동사("꺼줘") → 그 밖은 새 요청(보류 동작 버림). 표현은 `config/lexicon_ko.yaml` confirm_yes/no.
  - 긍정이면 보류 동작을 검증기에 다시 통과시킨 뒤 실행. HA 에는 `continue_conversation=true` 로 마이크를 다시 열게 한다(대화 ID 가 있을 때).
  - **미검증 (마이크 연결 때 확인)**: 질문 뒤 마이크 자동 재개. Router·siot_agent 는 `continue_conversation=true` 를 HA 에 넘기는 것까지 확인(API). 실제로 다시 듣는지는 위성 쪽 동작 — 우리 위성 프로그램은 TTS 재생이 끝나면 웨이크워드 없이 STT 단계부터 같은 conversation_id 로 파이프라인을 다시 시작해야 한다(말 끝 0.3초 동일). 무응답이면 STT 무음으로 턴 종료, 보류 동작은 30초 뒤 만료.
  - **수정**: 이전에는 clarify 출력의 보류 동작을 실행기가 그대로 실행했다(intent 를 보지 않음). 이제 clarify 는 어떤 경로에서 와도 실행하지 않는다. 검증기가 '확인 필요'로 본 동작도 같은 흐름으로 묻는다.

### 6.6 정규화
- 숫자 표기를 통일한다("이십삼 도" → `23`). — **미구현** (값을 받는 명령이 생길 때 추가)
- 띄어쓰기를 정리한다.
- **별칭 사전**을 적용한다("거실 큰 불" → `light.living_room_main`).
- 별칭은 `config/lexicon_ko.yaml`(어휘 → 내부 이름)과 `config/devices.yaml`(장치 이름·위치)로 관리한다. HA 엔티티와 대조하는 검사 스크립트는 장치가 늘어날 때 추가한다 (미구현).

### 6.7 복합 명령 분리
- 연결어미와 접속사(`-고`, `그리고`, `다음에`)를 기준으로 하위 명령을 나눈다.
- 대상만 나열된 경우(`A이랑/하고 B ~해줘`)는 동사 하나를 대상마다 적용한다.
- 하위 명령 중 하나라도 LOCAL_DIRECT 파싱에 실패하면, **원문 전체**를 다음 단계로 넘긴다.
- 먼저 해야 할 일: 대표 복합 발화 30개 정도로 분리 규칙이 성립하는지 확인한다.

### 6.8 LOCAL_DIRECT (P1) — 검증됨
- `hassil` 대신 **어휘 사전 + 슬롯 파서**로 구현했다(`config/lexicon_ko.yaml`, `router/nlu/`). 한국어는 조사가 붙고 STT 띄어쓰기가 불안정해서, 띄어쓰기를 무시하고 표현을 찾는 쪽이 단순하고 설명하기도 쉽다.
- 슬롯 판단 순서: 부정 표현이면 거절 → 장치 종류 정확히 1개 → 위치 0~1개 → 조회 표현이면 조회 → 아니면 동작 정확히 1개.
  - 물음표만으로 조회라고 보지 않는다("꺼 줄래?"는 요청이다).
- 장치 확정: 종류(+위치)로 카탈로그(`config/devices.yaml`)를 찾아 **후보가 정확히 1개**여야 한다. 0개나 여러 개면 거절한다.
- 동작 → 서비스: `config/policy.yaml`에서 장치 종류별로 허용된 동작만 쓴다(예: 창문은 조회만 가능).
- 실측(실제 HA): P1 경로 처리 **0.8ms**, HA 서비스 호출 **51ms**.

### 6.9 LOCAL_CONTEXT (P2) — 검증됨
- 흐름: 발화 해석 → 동작 가능한 후보 → Context Store 상태 조회 → 상태로 선택 → `RouteOutput`
  (`router/paths/p2_local_context/`: parser · resolver · planner · path, 상태 조회는 `router/context/store.py`)
- **발화 해석**: 동작 1개는 반드시 있어야 한다.
  - 대상을 고를 단서(상태 조건 "켜져 있는/꺼진" 또는 장치 종류) 중 하나 이상이 있어야 한다.
  - "다/전부/모두"는 띄어쓰기 단위로만 인정한다("바다"의 '다'는 무시).
  - 상태 조건 표현을 먼저 지운 뒤 동작을 찾는다. 안 그러면 "켜져 있는 거 꺼줘"에서 '켜'와 '꺼'가 둘 다 잡힌다.
- **후보**: 정책상 그 동작이 가능한 장치(조명·환풍기) 중에서 종류·위치가 맞는 것.
- **선택**: 원하는 상태는 발화에 있는 상태 조건을 쓰고, 없으면 동작에서 유추한다(끄기 → 켜져 있는 것).
  - unavailable/unknown 장치는 자동으로 빠진다.
- **결과 처리**:
  - 대상 0개 → "켜져 있는 장치가 없어요."(`intent=answer`)
  - 1개 → 실행
  - 여러 개 + "전부"나 상태 조건이 있음 → 모두 실행
  - 여러 개 + 단서 없음("불 꺼줘", 조명 2개 모두 켜짐) → **확인 질문**(`intent=clarify`): "침실 불, 거실 불이 켜져 있어요. 모두 끌까요?" (§6.5)
- 상황 키워드("추워" → 난방)는 해당 장치(냉난방)가 없어서 아직 넣지 않았다.
- 실측(실제 HA, 1회): 상태 조회(`p2.context`, 장치 3개를 순차 GET) 42ms, 나머지 1ms 미만. 장치가 늘면 `/api/states` 일괄 조회로 바꾼다.

### 6.10 이미지 필요 판정 (규칙)
- 카메라나 시각 정보 키워드로 판정한다("보여", "누구", "택배", "밖에", "현관").
- 해당하면 바로 CLOUD_PRIVACY로 보낸다. SLM도 `handoff: vision` 판정을 낼 수 있다.

### 6.11 LOCAL_LLM (SLM) — 사용 여부 미결
- 입력: 발화, Context 요약(해당 방의 엔티티 목록과 상태), 허용 서비스 목록, JSON 스키마.
- 출력: §7 `RouteOutput` JSON. `handoff` 필드에 `none`(로컬 처리) / `vision` / `external` 중 하나를 넣는다.
- 게이트 조건(전부 만족해야 로컬에서 실행):
  - JSON 스키마를 통과한다.
  - 엔티티와 서비스가 실제로 존재한다.
  - 필수 슬롯이 모두 채워졌다.
  - `handoff == none`이다.

  모델이 스스로 말하는 확신도는 쓰지 않는다. logprob이나 반복 생성 일치도는 평가셋이 생긴 뒤에 검토한다.
- 런타임 후보: llama.cpp(CPU), Qualcomm Genie(NPU).
- **설정 플래그 `SLM_ENABLED`**: 끄면 이 단계를 건너뛰고 CLOUD_DIRECT로 간다.
- 채택 여부는 §9.2 평가 결과로 정한다. 로컬 SLM 경로를 시도하는 것 자체가 면담에서 논의한 연구 포인트다. 그래서 채택하지 않더라도 측정 결과를 근거로 남긴다.

### 6.12 CLOUD_PRIVACY (P4) — 로컬 구간 검증됨
처리 순서(고정): ① 스냅샷 → ② **축소(긴 변 1024)** → ③ 검출(얼굴·송장) → ④ 노이즈로 교체 → ⑤ **마스킹본만** JPEG → ⑥ OpenRouter VLM → 게이트
- 축소를 검출보다 먼저 하는 이유는 **지연 시간**이다(2026-11-06 결정). 대가로 멀리 있는 작은 얼굴·송장을 놓칠 위험이 있어서, 검출기 평가에서 크기별 검출률을 따로 본다(`MASKING/SPEC.md` §2, §6).
(`router/paths/p4_cloud_privacy/`, `router/privacy/`, `router/vision/`, `router/llm/openrouter.py`)

- **카메라**: `config/cameras.yaml`에서 위치별로 정한다.
  - 지금은 실제 카메라가 없어서 합성 현관 이미지(`eval/p4/images/entry_parcel_sample.jpg`)를 카메라처럼 쓴다(결정 15).
  - HA 카메라(`camera_proxy` API)용 코드는 있지만 미검증이다.
- **검출기 (2026-11-07 교체, 정동채 `MASKING/` — 결과·수치는 [`MASKING/결과보고.md`](MASKING/결과보고.md))**: `factory.build_detectors()`
  - **운송장**: YOLO11n 운송장 검출기(`MASKING/detectors/label.py`, 공개 147장 + 한국식 합성 1,300장 학습). 점수 0.25, 여유 15%. 공개 22장 34/35, 집 현관 한국 운송장 6/7.
  - **얼굴**: YuNet 원래 크기(`MASKING/detectors/face.py`), 점수 0.3, 박스 2.2배. WIDER 가까운 얼굴 95.2%.
  - **바코드·QR 라벨**(아래, 기존): 안전망으로 같이 돌린다(22ms).
  - **글자 검출기는 안 붙임**: 큰 글씨도 82%만 덮고, 현관 사진 화면의 29%까지 가려 택배 가시성을 해친다. 통합 모델(A·B·C)은 한국 운송장을 1~4/7만 찾아서 안 씀.
  - 모델 파일은 `MASKING/models/`(git 제외, zip 으로 받음). 없으면 검출 단계에서 예외 → 이미지 안 보냄(tests/test_p4_masking.py).
  - 루빅파이 지연(합성 현관 1024x576, n=10 중앙값): 운송장 113ms + 얼굴 43ms + 바코드 22ms = **마스킹 합계 208ms**(목표 0.2초 살짝 넘음, VLM 3.7초에 비하면 작음).
  - **실제 한국 택배 사진 12장 육안 점검 (2026-11-07, `python -m eval.p4.photo_check`, 사진·전후는 `data/p4_photos/` git 제외)**:
    가까이 크게 찍힌 운송장(사진당 1~3개)은 모두 가림. 택배가 쌓인 보관실·선반 사진에서 중간 거리 운송장은 절반 가까이 놓침.
    잘못 가림도 있음(우체국 표지판, 한 장은 화면 절반을 덮는 큰 박스). 상자 하나만 찍힌 사진은 운송장 박스(여유 15%)가 상자 앞면 대부분을 덮음.
    앱 캡처(검은 여백·배너)는 왼쪽 가장자리 전체를 운송장으로 잡음 → 캡처는 사진 부분만 잘라서 평가함. 통합 모델 A·C는 같은 사진에서 더 적게 찾음.
    2×2 조각 확대 검출을 시험: 놓친 작은 운송장이 일부 잡히지만 마스킹 0.7초, 큰 오검출은 그대로 → 채택 안 함. 이 사진들을 운송장 학습 데이터로 넣는 것을 정동채에게 제안할 것.
  - **SPEC §6 합격 기준은 아직 미달**(얼굴 99%·누출 사진 1% 등) — 실제 현관·한국 택배 사진 평가가 남음. 합성 샘플에서 운송장 박스가 상자 앞면 대부분을 덮었다 → 실제 사진에서 택배 가시성 확인 필요.
- **(기존) 송장 바코드 방식**: QR(ArUco 기반 검출기)과 1D 바코드를 찾은 뒤, **그 코드를 품은 라벨 스티커 전체**를 가린다.
  - 라벨 경계는 코드 흰 칸의 밝기(= 라벨 종이 색)를 기준으로 찾는다.
  - 경계를 못 찾으면 코드 주변을 3배로 넓혀서 가린다(덜 가리는 것보다 더 가리는 쪽).
- **가리는 방식**: 원본과 무관한 **무작위 블록 노이즈(4px)로 교체**한다(2026-11-06 결정). 원본 위에 노이즈를 더하거나 흐림·모자이크를 쓰면 일부 복원될 수 있어서 쓰지 않는다. VLM 프롬프트(p4-v2)에 노이즈 사각형은 일부러 가린 영역이라고 알린다.
- **실패 처리**:
  - 마스킹 단계에서 오류가 나거나 얼굴 모델 파일이 없으면 **이미지를 보내지 않고 거절**한다.
  - OpenRouter 키·모델이 없으면 P4만 거절되고, 다른 경로는 정상 동작한다.
- **구현 중 바로잡은 것 (마스킹 결과를 육안으로 확인해서 찾음)**:
  1. 코드 기준 대칭 확장 → 이름·전화번호가 노출됐다.
  2. 고정 밝기 기준 → 벽까지 잡혔다.
  3. 주변 영역 Otsu → 상자 전체가 가려져 "택배가 있는지"를 볼 수 없었다.
  4. 지금 방식: 라벨 종이 밝기 기준.
- **한계**: 바코드 방식은 합성 이미지에서만 확인한 기준선이고, 학습 검출기도 공개 사진 평가뿐이다. 실제 현관 사진 평가가 남음(결정 18, `MASKING/SPEC.md`).
- 원본 이미지는 저장하지 않는다(메모리에서만 처리). 보관 정책은 §12에 남아 있다.

### 6.13 CLOUD_DIRECT (P5) — 로컬 구간 검증됨
흐름: 주제 분류 → (API 모드) 캐시된 사실 / (웹 모드) 사실 없음 → 공유 가능한 집 상태 → 클라우드 LLM → 게이트
(`router/paths/p5_cloud_direct/`, `router/external/`, 설정 `config/external.yaml`)

| 모드 | 언제 | 정보 출처 | 모델 |
|---|---|---|---|
| **API 모드** | 날씨·미세먼지 표현이 있을 때 (`api_topics`) | 1시간 갱신 캐시 `data/external_cache.json` | `OPENROUTER_MODEL` (웹 검색 안 함) |
| **웹 모드** | 그 외 드문 질문 (주가, 뉴스, 검색) | 모델이 웹에서 찾음 | `OPENROUTER_WEB_MODEL`, 없으면 일반 모델 + OpenRouter 웹 플러그인 |

- **외부 정보 데이터 구조** (`router/external/schemas.py`):
  - `ExternalFact`: 주제, 한국어 요약, 수치, 출처, **관측 시각**, 받은 시각, 유효 기한
  - `ExternalAnswer`: 답변 문장, **출처 목록**, 기준 시각. 웹 모드는 출처가 0개면 탈락한다.
- **제공자**: 지금은 Open-Meteo(무료, 키 불필요)를 쓴다. 미세먼지는 관측소 값이 아니라 CAMS 예측값이다. 기상청·에어코리아로 바꾸려면 서비스 키를 받아 `router/external/factory.py`에서 교체한다.
- **집 위치**: HA 좌표를 소수 둘째 자리(약 1km)로 반올림해 `.env`의 `HOME_LAT`/`HOME_LON`에 둔다. 정확한 좌표는 외부로 보내지 않는다.
- **갱신**: 루빅파이 crontab에 등록됨(2026-11-06) — 매시 5분 `python -m router.external.refresh`, 결과는 `data/logs/external_refresh.log`. 질문할 때 캐시가 만료돼 있으면 그 자리에서 다시 받고, 받기에 실패하면 오래된 값 대신 "정보 없음"으로 알린다.
- **보내는 집 정보**: `cloud_shareable_kinds`(조명, 환풍기, 창문, 온습도)의 현재 상태만 보낸다. 재실 센서와 이력은 보내지 않는다.
- **시각**: 루빅파이 시스템 시계는 UTC라서, Router 전체가 `router/core/clock.py`의 한국 시간을 쓴다. UTC를 그대로 쓰면 오늘/내일과 캐시 판단이 9시간 어긋난다(2026-11-06 발견).

### 6.14 공통 검증기 · 실행기
- **모든 경로의 출력이 여기를 지난다.**
- 검사 항목:
  - JSON 스키마
  - 허용 서비스 목록(`config/allowlist.yaml`)
  - 엔티티 존재 여부
  - 값 범위(예: 온도 18–30)
- **위험 동작**(도어락 열기, 가스 밸브, 히터처럼 화재 위험이 있는 장치)은 경로와 상관없이 확인 질문을 거친다.
- 실행은 HA REST/WebSocket API로 한다(`call_service`, `get_states`).
- 실행에 실패하면 오류 안내를 한다.

### 6.15 응답
- **TTS 지연 (2026-11-06, piper `ko_KR-kss-medium`, 루빅파이 CPU, `python -m eval.tts.run`, n=5 p50)** — `eval/results/tts_piper-kss_20261106_1234.json`

  | 문장 | 음성 길이 | piper 직접: 첫 소리 / 전체 | HA TTS API 경유(mp3 포함) |
|---|---|---|---|
  | 템플릿 짧은 응답 (10~14자, 예: "침실 불을 껐어요.") | 1.7–2.3초 | 0.41–0.50 / 0.42–0.51초 | **0.72–0.87초** |
  | 클라우드 답변 중간 (41자, 2문장) | 5.3초 | 0.68 / 1.23초 | 1.59초 |
  | 클라우드 답변 김 (73자, 3문장) | 10.5초 | 0.90 / 2.37초 | 2.70초 |

  - piper 는 문장 단위로 내보내서 긴 답변도 첫 소리는 1초 안. HA API 경유는 전체 생성 + mp3 변환을 기다려 +0.3초. 실제 음성 비서(위성)에서 HA 가 문장 단위 스트리밍을 하는지는 위성 연결 후 확인.
  - **P1 음성 명령 체감 지연 추정 (말 끝 → 첫 응답 소리)**: 말 끝 감지 0.3 + STT 0.9 + P1 0.04–0.25 + TTS 0.4–0.7 ≈ **약 1.7–2.2초** (위성 전송·재생 지연 제외, 미측정).
- 응답 문장은 템플릿으로 만든다. 클라우드나 SLM 경로는 `speech` 필드를 그대로 쓴다.
- `continue_conversation=true`면 HA가 마이크를 다시 연다(질문형 응답일 때).

---

## 7. 공통 출력 스키마 — `RouteOutput`

모든 경로(DIRECT/CONTEXT/LLM/CLOUD)는 같은 구조를 만든다.
- 정의: [`router/schemas/`](router/schemas/) (pydantic — base · action · route_output)
- 테스트: [`tests/test_schemas.py`](tests/test_schemas.py)
- 모델 프롬프트와 structured output 설정에는 JSON Schema 파일 [`docs/schemas/route_output.schema.json`](docs/schemas/route_output.schema.json)을 쓴다.
- 스키마를 바꾸면 아래 명령으로 JSON Schema를 다시 만든다.
  `python -m router.schemas > docs/schemas/route_output.schema.json`

```json
{
  "handoff": "none",
  "intent": "control",
  "actions": [
    {"service": "light.turn_off", "entity_id": "light.living_room_main"},
    {"service": "climate.set_temperature", "entity_id": "climate.living_room",
     "data": {"temperature": 24, "hvac_mode": "cool"}}
  ],
  "queries": [],
  "speech": ""
}
```

| 필드 | 값 | 의미 |
|---|---|---|
| `handoff` | `none` / `vision` / `external` | `none`이면 이 출력으로 처리를 끝내고 검증기로 보낸다. `vision`이면 CLOUD_PRIVACY, `external`이면 CLOUD_DIRECT로 넘긴다. |
| `intent` | `control` / `query` / `answer` / `clarify` | 제어 / 상태 조회 / 장치와 무관한 답변 / 확인 질문 |
| `actions[]` | `service`, `entity_id`, `data` | HA 서비스 호출. `clarify`일 때는 사용자가 "응"이라고 하면 실행할 **보류 동작**이다. |
| `queries[]` | `entity_id`, `attribute?` | 상태 조회 대상. `attribute`가 없으면 state를 조회한다. |
| `speech` | 문자열 (≤300자) | 사용자에게 읽어 줄 문장. 비어 있으면 Router가 템플릿으로 만든다. |

`data`는 자유 dict가 아니다. 정의된 키만 쓸 수 있다.
- `brightness_pct`
- `temperature`
- `hvac_mode`
- `percentage`

새 장치 종류를 붙일 때는 `ServiceData`에 필드를 추가한다.

**스키마에서 하는 구조 검사**(이 검사를 통과하지 못하면 SLM 게이트에서 탈락한다):
- 정의되지 않은 키를 쓰면 실패한다. 모델이 지어낸 키는 바로 걸러진다.
- HA ID 형식(`domain.object_id`)을 검사한다.
- 서비스 도메인과 엔티티 도메인이 같아야 한다(`homeassistant.*`는 예외).
- 값이 범위 안에 있어야 한다.
- `intent`에 따라 필요한 필드가 다르다.

| intent | actions | queries | speech |
|---|---|---|---|
| control | 필요 | 없어야 함 | 선택 |
| query | 없어야 함 | 필요 | 선택 |
| answer | 없어야 함 | 없어야 함 | 필요 |
| clarify | 필요 (보류 동작) | 없어야 함 | 필요 (질문) |

`handoff`가 `none`이 아니면 `actions`와 `queries`는 비어 있어야 한다.

엔티티가 실제로 존재하는지, 허용된 서비스인지는 스키마가 아니라 **공통 검증기**(§6.14)에서 확인한다.

---

## 8. Context Store

| 종류 | 출처 |
|---|---|
| 현재 상태 | HA `get_states` |
| 공간·기기 구조 | HA area / device / entity 레지스트리 |
| 과거 이력 | HA recorder / history API |
| 대화 상태(보류 동작) | Router 자체 저장소 (§6.5) |
| 별칭 사전, 상황 키워드 | `config/*.yaml` |

센서와 장치 상태는 HA가 자동으로 기록한다. Router는 이 기록을 **읽기만** 한다.

---

## 9. 로깅 · 평가

### 9.1 요청 로그 (모든 요청) — 구현됨
`router/core/request_log.py`가 요청마다 JSON 한 줄을 남긴다. 위치는 `data/logs/requests-YYYY-MM-DD.jsonl`(한국 시간 기준 날짜)이다.
- 시각, 대화 ID, 기기 ID, 원문
- 경로, 성공 여부, 오류(예외면 예외 종류와 메시지), 응답 문장
- RouteOutput(실행한 action·조회)
- 단계별 시간(trace)과 상위 단계 합계(`total_ms`)

성공·거절·예외 모두 남긴다. 예외는 로그를 남긴 뒤 다시 던진다. 로그 쓰기에 실패해도 요청 처리는 막지 않는다. 테스트는 임시 폴더에 쓴다.

### 9.2 평가셋 · 지표
- `eval/utterances.jsonl`: 발화마다 기대 경로와 기대 action을 라벨로 단다.
- 전체 지표:
  - 경로 정확도
  - 로컬 처리 비율
  - 경로별 지연 p50/p95
- **SLM 판정 기준** (Positive = 게이트를 통과해 로컬에서 실행):

| | SLM 답이 정답 | SLM 답이 오답 |
|---|---|---|
| **게이트 통과** | TP | **FP — 잘못된 기기 제어 (가장 치명적)** |
| **게이트 탈락** | FN — 불필요한 클라우드 비용·지연 | TN — 올바르게 클라우드로 넘김 |

- 핵심 지표: **precision**(로컬 실행 신뢰도), coverage(게이트 통과율), 지연 p95.
- 채택 기준(가안): precision ≥ 0.95이고, p95 지연이 CLOUD_DIRECT보다 짧다. 이 기준을 못 넘으면 `SLM_ENABLED=false`로 둔다.

---

### 9.3 경로별 레이턴시 기록 (실제 HA, 중앙값 / p95, ms)

측정 도구: `python -m eval.bench --path P1|P2 [-n 30]` → `python -m eval.bench.summarize`. 원자료와 요약은 `eval/results/`에 있다.
- **로컬 계산**: Router의 순수 계산 시간(HA 통신 제외)
- **HA I/O**: 상태 조회 + 서비스 호출
- **응답까지**: 텍스트 입력 → 응답 문장
- STT·TTS는 포함하지 않는다. STT 지연은 §6.2 (NPU qat-v2, HA 경유 p50 0.90초 / p95 1.16초).

| 경로 | 케이스 | 로컬 계산 | HA I/O | 응답까지 | 명령 → HA 상태 반영 | 측정 |
|---|---|---|---|---|---|---|
| P1 | 침실 불 켜기 | 1.4 / 2.6 | 250 / 329 | 253 / 331 | 1012 / 1030 | 11-05 18:34, n=15 |
| P1 | 침실 불 끄기 | 1.1 / 2.7 | 38 / 46 | 40 / 47 | 998 / 1017 | 〃 |
| P1 | 조회 "침실 불 꺼졌어?" | 0.7 / 0.8 | 4 / 8 | 5 / 9 | — | 11-05 18:34, n=30 |
| P2 | "켜져 있는 거 다 꺼줘" (2개 끄기) — **별개 장치 가정 추정** | 1.8 | 16.7 + 38.4 + 44.3 | **약 101** (p95 상한 약 146) | 약 1000 | 실측값 조합 (아래 설명) |
| P2 | 〃 — 실측 (더미 그룹 = 같은 전구) | 1.8 / 3.9 | 478 / 515 | 479 / 517 | 997 / 1024 | 11-05 18:47, n=30 |
| P2 | 같은 발화, 켜진 장치 없음 | 1.2 / 1.8 | 16 / 23 | 17 / 24 | — | 〃 |
| P4 | "현관에 택배 왔어?" — **로컬 구간만** (VLM 미정, 가짜 VLM) | 97 / 107 (마스킹 94, 인코딩 2.5) | VLM 미측정 | 97 + VLM | — | 11-06 03:20, n=30, 루빅파이 CPU |
| P5 | "오늘 미세먼지 어때? 창문 열어놔도 돼?" — **로컬 구간만** (LLM 미정, 캐시 적중) | 0.3 / 0.7 | 18.6 / 24.7 (HA 장치 상태 5개 + 캐시 읽기) | 19 + LLM | — | 11-06, n=30, 루빅파이 CPU |
| P4 | 클라우드 VLM 호출만 (`gpt-6-luna`, 추론 low) | — | 3636 / 4526 | 약 3.7초 | — | 11-06, n=5, 호출당 약 $0.00016 |
| P5 | API 모드 LLM 호출만 (`gpt-6-luna`, 추론 low) | — | 1901 / 1932 | 약 1.9초 | — | 11-06, n=5, 호출당 약 $0.00009 |
| P5 | 웹 모드 LLM 호출만 (웹 플러그인, 추론 low) | — | 5645 / 5710 | 약 5.7초 | — | 11-06, n=5, 호출당 약 $0.021 |

해석:
- 로컬 계산은 모든 경로에서 2ms 안팎이다. 지연은 HA·장치 쪽에서 생긴다.
- HA 호출은 켜기(약 250ms)가 끄기(약 40ms)보다 느리다. HA는 두 경우 모두 Matter 명령 1개만 보내므로, 차이는 전구의 응답 시간이다(추정).
- 명령 → 상태 반영은 항상 약 1초다. Matter 상태 보고 지연이며, 음성 응답은 이를 기다리지 않는다.
- **P2 보고용 수치는 '별개 장치 가정 추정치'(약 101ms)를 쓴다.** 계산: 로컬 계산 1.8 + 상태 조회 16.7(P2 실측) + 전구 단독 끄기 38.4 + 그룹 단독 끄기 44.3(P1 실측). p95 상한 146ms는 p95끼리 더한 보수적인 값이다. 서로 다른 장치가 서로의 응답 시간에 영향을 주지 않는다는 전제이며, 장비가 1개라 검증하지 못했다. 실행기가 명령을 동시에 보내도록 바꾸면 약 63ms까지 줄일 수 있다(미구현).
- **P2의 HA 호출 실측 478ms는 더미의 부작용이다.** 거실 그룹의 멤버가 같은 실제 전구라서, 전구를 끈 직후 그룹 끄기 명령이 같은 장치로 다시 가면 약 450ms가 걸린다(별도 5회 확인: 445–466ms). 그룹을 단독으로 끌 때는 44ms다. 실제 장치 2개라면 약 40ms × 2로 예상한다.
- P2 상태 조회(`p2.context`)는 장치 3개를 순차 조회해서 17ms다.

## 10. 디렉터리 구조

```
SIOT_cleanshot/
├── Agent.md
├── config/                    devices.yaml(장치) · lexicon_ko.yaml(어휘) · policy.yaml(허용 동작·위험 서비스)
├── eval/scenarios.yaml        경로별 대표 시나리오 = 이상적 라우터의 정답 + P1 테스트 입력
├── docs/                      flowchart/ (.vsdx·.svg·생성기), schemas/ (RouteOutput JSON Schema)
├── router/
│   ├── app.py                 Assistant: 정규화 → 라우팅 → [경로] → 검증 → 실행 → 응답
│   ├── bootstrap.py           부품 조립 — 경로 추가·라우터 교체는 여기서만
│   ├── cli.py                 python -m router.cli [--dry-run] "발화"
│   ├── config.py              설정 경로, .env
│   ├── core/                  types(PathId·Request·Response) · errors · trace · catalog
│   ├── schemas/               RouteOutput (공통 structured output)
│   ├── nlu/                   normalize · korean(조사) · lexicon · compound · slot_parser   ← 경로 간 공유
│   ├── common/                policy · validator · executor · responder                  ← 공통 꼬리
│   ├── ha/                    client(HAClient 프로토콜 + REST) · memory(가짜 HA)
│   ├── context/               store(장치 현재 상태 조회)                                  ← P2·P3 공유
│   ├── routing/               base(Router 프로토콜) · oracle(이상적 라우터)
│   └── paths/
│       ├── base.py            DataPath 프로토콜
│       ├── p1_local_direct/   path · resolver · planner
│       ├── p2_local_context/  path · parser · resolver · planner
│       ├── p3_local_llm/      path · context_text · prompt (SLM 은 Astra 편집 결과 대기)
│       ├── p4_cloud_privacy/  path · prompt · factory
│       └── p5_cloud_direct/   path · topics · context · prompt · gate · factory
│   (공용 추가) router/external/ (schemas · korean_terms · store · refresh · factory · providers/open_meteo), router/core/clock (한국 시간)
│   (공용 추가) router/common/llm_gate · llm_schema, router/llm/ (base · llama_cpp · openrouter · scripted),
│               router/privacy/ (boxes · detectors · label_region · masker), router/vision/ (image · camera · camera_select)
└── tests/                     단위 + 시나리오 (pytest), 실제 HA (pytest -m live)
```

새 경로를 추가하는 순서:
1. `router/paths/pN_xxx/`에 경로 전용 모듈을 만든다.
2. `DataPath`를 구현한다.
3. `bootstrap.py`의 `paths`에 등록한다.
4. `eval/scenarios.yaml`에 `expect`를 채운다.
5. 테스트를 붙인다.

---

## 11. 구현 순서 · 진행 상황

| 단계 | 내용 | 상태 |
|---|---|---|
| P1 | 공통 기반(core, schemas, nlu, common, ha, routing) + LOCAL_DIRECT | **검증됨** — 단위 67개, 실제 HA 3개 |
| P2 | context/store + LOCAL_CONTEXT (parser · resolver · planner) | **검증됨** — 단위 86개(전체), 실제 HA 5개(P1+P2) |
| P3 | llm_local, prompt_builder, slm_gate, HA 이력(history) 조회 | 다음 |
| P4 | vision(카메라·이미지) + privacy(얼굴·송장 마스킹) + OpenRouter VLM 클라이언트 + 경로 | **파이프라인 검증됨**(가짜 VLM, 합성 이미지). 검출기는 2026-11-07 정동채 학습 검출기(운송장 YOLO11n + YuNet 2.2배 + 바코드 안전망)로 교체, 실제 현관 사진 평가는 남음(§6.12). 실제 VLM은 모델 확정 후 |
| P5 | external(API 캐시·Open-Meteo) + 주제 분류 + 공유 컨텍스트 + 게이트(출처 필수) + 경로 | **로컬 구간 검증됨**, 1시간 갱신 타이머 등록됨. 실제 LLM은 모델 확정 후 |
| P3-b | 규칙 승격 | P1~P5 이후 |
| 확인 질문 | 보류 동작 저장 + 긍정/부정/일부 선택 판정 (§6.5, `router/dialog/`) — P2 '불 꺼줘' 모호 케이스, 모든 경로의 clarify, 검증기 확인 필요 동작 | **검증됨**(2026-11-06) — tests/test_dialog.py, HA 경유 멀티턴(질문 → '응' 실행 / '아니' 취소) |
| 라우터 | **규칙 캐스케이드** (`router/routing/cascade.py`, 기본) — P1 → P2 → (P3: 등록 시) → 이미지 표현이면 P4, 아니면 P5. 거절되면 다음 경로, 거절 사유는 경로별로 모두 남김. 학습형은 요청 로그로 정답 데이터가 쌓인 뒤 비교 | **검증됨**(2026-11-06) — tests/test_cascade.py, 실제 HA 5개. STT 대본 58문장 점검 `python -m eval.routing.cascade_check`: 41/58 이 정답 경로, 나머지 17개는 전부 MVP 이후 기능(§11.1) 문장이 클라우드(P5)로 가는 것 — 로컬이 잘못 실행하는 경우 0 |
| HA 연결 | `siot_agent`(`ha/custom_components/siot_agent`, HA 설치는 `deploy/install_siot_agent.sh`) + Router 서버(FastAPI `router/server`, 127.0.0.1:8300) + HA 설정(`deploy/ha_setup_agent.py`: 음성파이프라인 대화 에이전트 = `conversation.siot_agent`, prefer_local_intents 끔) | **검증됨**(2026-11-06) — 글자 입력(conversation/process)·음성 파이프라인(녹음 → STT → siot_agent → TTS) end-to-end, 실제 전구 제어. Router 서버는 systemd `siot-router` 로 상시 실행 (재부팅 시 자동 시작) |
| 측정 | KWS 오탐/미탐, STT 양자화별 지연·정확도, SLM 평가(§9.2) | 병행 |
| compose 정리 | `~/home-iot/compose.yaml` 의 CPU whisper 를 profile `cpu-stt` 로 빼서 기본 `docker compose up` 에서 안 뜸 (NPU STT 와 :10300 충돌 방지) | **완료**(2026-11-06) |
| 더미 장치 | 가상 히터·에어컨(HA Generic Thermostat + 템플릿 스위치 + input_boolean, 영역 거실) → P1 "에어컨 켜줘", P2 상태 조건 검증 | **완료**(2026-11-06, 실제 HA 확인) |
| 요청 로그 | 모든 요청 JSONL 기록 (§9.1) | **완료** |
| 저장소 | 로컬 git 저장소(`main`) 생성·초기 커밋 | 원격 저장소 생성·푸시는 토큰 대기 |

---

**캐스케이드 도입 때 찾은 로컬 경로 오작동 (2026-11-06 수정)** — 이상적 라우터는 정해진 문장만 보내서 드러나지 않았다. 모두 '거절 → 클라우드'로 바꿨다 (`config/lexicon_ko.yaml`, 회귀 테스트 tests/test_p1_local_direct.py):
- 조언·허락 질문을 명령으로 실행: "거실 불 꺼도 돼?", "에어컨 켜는 게 좋을까?" → `advice` 목록
- 문장 일부만 처리: "오늘 미세먼지 어때? 창문 열어놔도 돼?" 를 창문 상태로 답함 → 문장 부호에서 나눠 한 조각이라도 실패하면 거절(결정 8)
- **P2 가 P1 이 거절한 예약·모드 명령을 실행**: "삼십 분 뒤에 에어컨 꺼줘" 를 지금 끔, "강풍으로 틀어줘" 를 그냥 켬 → P2 도 `unsupported` 확인
- 집 밖 정보를 실내 값으로 답함: "오늘 최고 기온 몇 도" → 실내 온도 → `outside` 목록
- 시간 질문: "환풍기 켜진 지 얼마나 됐어?" 를 환풍기 **켜기**로 실행 → `time_questions` 목록
- 이미지 표현에서 '밖에' 제외 ("밖에 비 그쳤어?" 가 카메라 경로로 감)

### 11.1 MVP 이후 기능 목록 (2026-11-06 결정: 지금은 최소 검증이 목표, MVP 검증 후 하나씩)
STT 대본(`eval/stt/script.yaml`)의 `path` 라벨은 이 기능들이 생긴 뒤의 **목표 경로**다. 지금 시스템으로는 아래 문장들을 처리하지 못한다.

| 기능 | 해당 문장 (STT 대본 id) | 지금 동작 |
|---|---|---|
| 값 명령 (온도·밝기 설정) | s12 "이십사 도로", s13 "22도로", s14 "밝기 50퍼센트" | P1이 **거절**(미지원 표현) |
| 모드 지정 | s10 "강풍으로" | P1이 거절 |
| 예약·타이머 | s15 "삼십 분 뒤에", s16 "아침 일곱 시에" | P1이 거절. 예약 실행 모듈 필요 |
| 상대값 제어 | s29 "더 밝게", s30 "조금만 더 낮춰" | 거절. 현재 값 + 값 명령 필요 |
| P2 조회형 | s26 "안 닫힌 창문 있어?", s27 "켜져 있는 가전 뭐 있어?" | P2는 지금 제어만 한다 |
| P2 경과 시간 | s32 "환풍기 켜진 지 얼마나 됐어?" | HA `last_changed`로 결정적으로 답할 수 있음 |
| 말한 사람 위치 | s28 "**여기** 불 켜줘" | 방별 마이크(위성)와 위치 추정 필요 |
| 최근 동작 기억 | s31 "**방금 켠 거** 꺼줘" | 요청 로그를 이용한 대화 기억 필요 |
| 상황 표현 → 확인 질문 | s33 "추워", s34 "덥다", s35 "꿉꿉", s36 "건조" | 확인 질문 흐름(§6.5) 필요. 더미 냉난방·제습기·가습기는 준비됨 |
| 창문 개폐 | s18 "창문 열어줘" | 창문은 센서뿐이라 실행 불가 |
| 위치 기반 외부 정보 | s63 "집 앞 정류장 버스" | **집 위치를 클라우드에 보내야 해서** P5 원칙과 충돌. 정류장 ID를 설정에 두고 공공 버스 API를 직접 부르는 식으로 따로 설계 |

**P1 안전장치**: 값·모드·예약 표현이 있으면 P1은 그 부분을 무시하고 실행하지 않고 **거절**한다(`config/lexicon_ko.yaml`의 `unsupported`). 무시하면 "아침 7시에 커튼 열어줘"를 지금 열어버린다. 기능을 만들면 해당 표현을 목록에서 뺀다.

**더미 장치 (2026-11-06 추가)**: 거실 커튼·안방 블라인드(cover, 열기/닫기), 공기청정기(fan), 제습기·가습기(switch). 모두 HA 템플릿 도우미 + 가상 상태 스위치(`input_boolean`)로 만들었다. TV·로봇청소기·식기세척기는 "없는 장치 예외" 문장용이라 일부러 만들지 않는다.

## 12. 미결 사항

- [ ] 마이크/스피커 하드웨어와 위성 구성(방별 위성이 있는지 → 화자 위치 추정). 현재 루빅파이에 USB 마이크(ReSpeaker XVF3800) 연결됨 — 자체 음성 처리 기능 때문에 USB로 음성이 잘 안 들어오는 문제가 있었음. 대안: 폰(HA 앱)으로 말하기
- [ ] KWS 엔진 선택(openWakeWord vs microWakeWord)과 웨이크워드 단어
- [ ] SLM 모델과 런타임 후보, 채택 여부(§9.2)
- [x] 클라우드 모델: `openai/gpt-6-luna` 선택 (2026-11-06). 구조화 출력 검증 결과는 아래. 후보 3개(기록) (2026-11-06 OpenRouter 모델 목록 기준, 셋 다 이미지 입력·JSON 구조화 출력 지원):
  | 후보 | 입력 / 출력 가격 (100만 토큰당) | 컨텍스트 |
  |---|---|---|
  | `anthropic/claude-haiku-5.5` | $0.10 / $0.50 | 1M |
  | `openai/gpt-6-luna` | $0.10 / $0.50 | 1.05M |
  | `google/gemini-3.1-flash-lite` | $0.25 / $1.50 | 1M |
  - 셋 다 OpenRouter 메타데이터상 자체 웹 검색 옵션은 없어서, P5 웹 모드는 OpenRouter 웹 플러그인(추가 요금)으로 한다.
  - 결정 방법: 키를 받으면 P4(마스킹 이미지)·P5(API·웹) 대표 질문 10~20개를 세 모델에 똑같이 보내서 한국어 답변 품질, JSON 준수, 지연, 비용을 비교한다.
- [x] 클라우드 비용 상한 — **2026-11-06: 두지 않음(신경 쓰지 않는다)**
- **gpt-6-luna 구조화 출력 검증** (`python -m eval.cloud.structured_check`, 원자료 `eval/results/cloud_structured_*`, 케이스당 5회):

  | 설정 | P4 택배(이미지) | P5 API 모드 | P5 웹 모드 |
  |---|---|---|---|
  | 기본 추론 + 출력 한도 400 | 5/5 통과, p50 4.0초 | 5/5, p50 3.2초 | **4/5** — 1건 JSON 잘림 |
  | **추론 low + 출력 한도 1500** | 5/5, p50 3.6초 | 5/5, p50 1.9초 | 5/5, p50 5.6초 |

  - JSON 잘림 원인: 추론형 모델이라 보이지 않는 추론 토큰도 출력 한도를 차지한다(78자 답에 생성 토큰 227개). 한도를 1500으로 올렸다(쓴 만큼만 과금).
  - `temperature`는 이 모델이 지원하지 않아 무시된다 → 같은 입력에도 답이 달라질 수 있다.
  - **내용은 아직 검증 안 됨**: 같은 합성 현관 이미지에 "택배 없음"이라고 답한 경우가 기본 1/5, low 2/5. 웹 모드는 출처는 늘 붙지만 회차마다 수치가 달랐다(주가·시각). 내용 품질은 실제 이미지(팀원 마스킹)와 P5 평가셋으로 따로 재야 한다.
- [~] 위험 동작 목록 확정 — **2026-11-06: 일단 보류(MVP 에서 다루지 않음)**
- [x] 마스킹하기 전 원본 이미지의 보관 정책 — **2026-11-06 결정: 그 이미지를 바탕으로 한 답변이 정상적으로 끝나면 원본을 폐기한다** — **구현됨**: 원본은 처음부터 디스크·로그에 쓰지 않고 메모리에서만 다루며, 요청이 끝나면(답변 성공·실패 모두) 원본 버퍼와 파생 배열을 0 으로 덮어 폐기 (`router/privacy/retention.py`, tests/test_p4_cloud_privacy.py)
- [ ] 능동 제안(센서 트리거) — MVP 이후

---

## 13. 작업 규칙 (사람·에이전트 공통)

이번 재작성은 검증되지 않은 코드가 쌓여서 시작했다. 같은 일이 반복되지 않도록 다음을 지킨다.

1. **검증 없이 머지하지 않는다.** 새 모듈에는 테스트가 있어야 하고, 리뷰어가 직접 실행해 본 뒤 머지한다.
2. **성능 수치에는 측정 스크립트와 원자료를 함께 남긴다**(`eval/`). 근거 없는 숫자는 문서에 쓰지 않는다.
3. **이 문서와 다른 구조를 만들려면 문서를 먼저 고치고 합의한다.**
4. `~/home-iot`의 HA·Zigbee·Matter 데이터를 직접 수정하지 않는다. 설정은 HA UI나 API로 바꾼다.
5. 토큰과 API 키는 `.env`에만 둔다(`.gitignore`). 파일에 평문으로 남기지 않는다.
6. 코딩 에이전트가 만든 코드도 작성자 본인이 이해하고 설명할 수 있어야 커밋한다.
