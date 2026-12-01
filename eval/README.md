# eval/ — 부품별·경로별 측정 도구와 평가셋 (KWS, STT, 말 끝 판정, TTS, 지연, P3 SLM, P4 마스킹, 클라우드, NPU)

## 하는 일

이 폴더는 SIOT 의 각 단계가 "얼마나 정확하고 얼마나 빠른지"를 재는 스크립트와 평가 데이터를 모아 둔 곳이다. 단위 테스트(`tests/`)가 "맞게 동작하는가"를 본다면, 여기 도구는 실제 녹음·실제 HA·실제 모델로 숫자를 낸다. 결과는 `eval/results/` 에 JSON/JSONL 로 남기고, 결정과 해석은 Agent.md 해당 절에 기록한다. 녹음·사진은 `data/` 아래(git 제외)에 두고, 결과 파일에는 텍스트·숫자만 남긴다.

공통 규칙:
- 모든 도구는 저장소 루트에서 `python -m eval.<폴더>.<파일>` 로 실행한다. 가상환경은 기본 `.venv`, 웨이크워드는 `.venv-kws`, NPU 는 `.venv-npu` 이다.
- **실제 장치를 움직이거나 요금이 드는 도구**에는 docstring 에 "주의"가 적혀 있다(`bench`, `bench.prod`, `e2e.pipeline_run`, `cloud`).

## 동작 원리 (폴더별)

### `kws/` — 웨이크워드 "헤이 꼬붕"
- **`run.py` (녹음 파일 실측)**: 녹음을 `ffmpeg` 로 16 kHz mono s16 으로 바꾸고, 앞뒤에 1초(16000 샘플) 무음을 붙인다. 파일마다 `model.reset()` 후 `CHUNK = 1280`(80 ms) 조각씩 `Model.predict` 에 넣어 실시간처럼 흘린다. 내부 처리(멜 스펙트로그램 → 임베딩 → 분류기)는 [`../voice_terminal/README.md`](../voice_terminal/README.md) 참고.
  - 양성 폴더(`--pos`, 웨이크워드만 말한 녹음, 파일마다 1번) → **재현율** = 최고 점수가 임계값을 넘은 파일 비율.
  - 음성 폴더(`--neg`, 웨이크워드 없는 STT 대본 녹음) → **오탐 횟수**. 점수가 임계값을 넘으면 1회로 세고, 그 뒤 12조각(약 1초)은 무시한다.
  - 임계값은 `--thr` 로 여러 개(기본 0.5, 0.9, 0.95)를 한 번에 본다. 조각당 CPU 시간도 낸다.
- **`live.py` (실시간 마이크)**: XVF3800 을 2채널로 열고 채널마다 모델을 따로 돌린다. 녹음은 저장하지 않고, 0.5초마다 채널별 RMS 와 최고 점수만 출력한다(실험용, 2026-11-10 첫 연결 확인).

### `stt/` — 받아쓰기 정확도·지연, 말 끝 판정 설정
- **입력 변환** (`audio.py`): m4a·mp3·wav 를 `ffmpeg` 로 16 kHz 모노 16bit PCM 으로 바꾼다. 스테레오는 섞는다.
- **보내는 방식** (`run.py`): 녹음 하나를 통째로 Wyoming STT(`router/stt/wyoming_stt.py`, `transcribe → audio-start → audio-chunk(3200바이트=100 ms) … → audio-stop → transcript`)에 보내거나, `--ha <엔티티>` 이면 HA REST `POST /api/stt/<엔티티>`(`ha_stt.py`, HA → Wyoming → STT 서버 전체 경로)로 보낸다. 이 경로는 실시간 속도로 흘리지 않는다(조각 사이에 기다리지 않음). 실시간 80 ms 스트리밍은 `e2e/pipeline_run.py` 가 한다. 지연(`stt_ms`)은 보내기 시작 → 텍스트 도착이다.
- **CER** (`cer.py`): 공백과 기호(`. , ? ! ~ · ' "`)를 지운 뒤 글자 단위 편집 거리 / 정답 길이. 한국어는 STT 마다 띄어쓰기가 달라 공백을 무시한다. 숫자 표기 차이("이십사"↔"24")는 정규화 성능도 보려고 오류로 센다.
- **P1 결과 유지율** (`p1_check.py`, `run.py summarize`): 대본 문장이 P1 에서 실행되는 경우에만, 받아쓴 텍스트로도 같은 `RouteOutput` 이 나오는지 본다. `p1_kept_fixed` 는 STT 보정 감싸개(`router/paths/stt_fixing.py`)를 씌운 결과다. 라우터를 거치지 않고 P1 만 직접 부른다.
- **대조·자르기**: `align.py` 는 파일 이름에 문장 id 가 없을 때 CER 이 가장 작은 대본 문장을 찾는다(`MATCH_LIMIT = 0.5` 를 넘으면 '판단 불가'). `segment.py` 는 긴 녹음을 30 ms 프레임 RMS 로 자른다(조용한 쪽 10 % 분위수 × FACTOR 보다 낮으면 무음, 무음이 GAP_S 이상이면 자름, 앞뒤 PAD_S, MIN_S 미만 버림). `run_long.py` 는 둘을 이어서 긴 녹음을 채점한다(판단 불가 조각이 빠져 CER 이 약간 낙관적일 수 있음).
- **말 끝 판정 시뮬레이션** (`vad_sim.py` + `ha_vad_probe.py`): `sudo docker exec -i homeassistant python3` 로 **HA 컨테이너 안에서** `ha_vad_probe.py` 를 돌린다. 이 스크립트는 HA 가 실제로 쓰는 `pymicro_vad.MicroVad` 로 10 ms(320바이트)마다 말소리 확률을 내고, `homeassistant.components.assist_pipeline.vad.VoiceCommandSegmenter(silence_seconds=s)` 에 넣어 무음 설정 0.25 / 0.3 / 0.4 / 0.5 / 0.7 / 1.25초마다 끊는 시각을 구한다. 입력은 stdin 으로 [4바이트 길이 + PCM] 반복이다. 녹음 끝에 약한 잡음 2초를 붙인다(실제 마이크는 말 뒤에도 계속 들림). 끊은 시각 뒤에 확률 > 0.5 인 말소리가 남아 있으면 '잘림'으로 보고, 잘린 음성을 STT 로 다시 받아써 정답과 비교한다.
- `rescore.py`: STT 를 다시 돌리지 않고 summary 만 새 기준으로 다시 계산한다(파일을 덮어씀).
- `script.yaml`: 녹음 대본. 문장마다 `id`, `path`(타야 할 경로), `text`. `RECORDING.md`: 녹음 방법 안내.

### `e2e/` — 음성 파이프라인 전 구간
- **`pipeline_run.py`**: 녹음 파일을 마이크 대신 HA WebSocket `assist_pipeline/run`(stt → tts)에 보낸다. `CHUNK = 2560` 바이트(80 ms) 조각마다 `stt_binary_handler_id` 1바이트를 앞에 붙이고, `t0 + (i + CHUNK)/32000` 시각까지 기다려 **실제 시간 속도**로 보낸다. 뒤에 무음 2초를 붙여 HA VAD(기본 0.7초)가 실제처럼 끊게 한다. 기준점은 녹음 속 마지막 말소리가 끝난 시각이다(480 샘플 RMS 가 최댓값 −35 dB 를 넘는 마지막 프레임). 결과는 말 끝 → STT 끝 / 대화 에이전트 끝 / TTS 끝(음성 URL 준비)이다. `--silence 0.3` 이면 위성처럼 우리가 끊는 시각까지만 보낸다.
- **`endpoint_cut.py`**: 위 HA 컨테이너 VAD 로 녹음마다 '무음 N초' 끊는 시각을 구한다. 꼬리는 표준편차 30 의 가우스 잡음 2초(`TAIL`)이고, 보낼 때도 같은 꼬리를 붙여야 시각이 맞는다.
- **`endpoint_acc.py`**: 녹음 114개를 `end_stage=stt` 로 흘려 0.3초(우리 판정) 와 0.7초(HA 기본)의 CER·완벽 일치·P1 결과 변화·말 끝 → STT 끝 시간을 비교한다. 장치·클라우드는 건드리지 않는다.

### `tts/` — 응답 음성 지연
- **`run.py`**: 응답 문장을 piper(Wyoming :10200)에 직접 보내 첫 `audio-chunk` 도착(재생 시작 가능 시점)과 전체 생성 시간을 재고, HA 경로(`POST /api/tts_get_url` → URL GET, HA 가 piper 호출 + mp3 변환)도 잰다. 짧은 템플릿 응답 3개 + 중간·긴 클라우드 답변 2개를 각 n 회, 첫 회는 버린다. HA 는 같은 문장을 캐시하므로 회마다 끝에 다른 숫자를 붙인다.

### `bench/` — 경로별 Router 지연
- **`runner.py` + `cases.py` + `__main__.py`**: 텍스트 입력 → 응답 문장까지(STT·TTS 제외)를 실제 HA 로 반복한다. `setup` 으로 회차 전 장치 상태를 맞추고(측정 제외, 예: P2 는 매번 전구를 켜 둠), `reflect` 는 HA 상태가 목표값이 될 때까지 20 ms 폴링한 추가 시간이다(실제 발광 시점은 아님). 앞 `WARMUP` 회는 버린다. P4·P5 는 당시 모델 미정이라 가짜 모델로 로컬 구간만 잰다.
- **`summarize.py`**: `io` = HA 와 통신한 단계 합, `local = total − io`(Router 순수 계산), `call_reflect = total + ha_reflect`.
- **`prod.py` + `prod_cases.py` + `prod_summary.py`**: 운영 구성(HA `/api/conversation/process` → siot_agent → Router 서비스 → 실제 클라우드 모델) 왕복 시간을 재고, Router 단계 시간은 요청 로그(`data/logs/requests-*.jsonl`) 마지막 줄에서 읽는다. 두 번째 발화부터 같은 `conversation_id`(확인 질문 흐름). 클라우드 케이스는 `--cloud-n` 회만(요금). 요약은 HA 왕복, Router 합계, HA·siot_agent 몫(왕복 − Router), 5 ms 이상 단계의 중앙값/p95.

### `routing/` — 캐스케이드 경로 정답률
- **`cascade_check.py`**: 경로 라벨이 붙은 문장(STT 대본 + `scenarios.yaml`)을 메모리 가짜 HA(모든 장치 켜짐, `tests/conftest.py` 와 같은 집)로 돌려 어느 경로가 받았는지 정답과 비교한다. 클라우드 키가 없으므로 P4/P5 는 '마지막 시도 경로'로 집계한다. SLM 을 끈 MVP 에서는 P3 라벨이 P5 로 가면 맞고, MVP 이후 기능 문장은 P1 이 거절해 클라우드로 가면 맞다.

### `cloud/` — 클라우드 모델 구조화 출력
- **`structured_check.py`**: 실제 P4·P5 경로로 같은 질문을 n번 보내 JSON 준수율·지연·비용을 잰다. 케이스는 P4(마스킹 현관 이미지 + 택배 질문), P5 API 모드(캐시 미세먼지 + 창문), P5 웹 모드(출처 필수). 통과 = `PathRejected` 없이 응답(게이트·스키마·출처 규칙 통과).

### `p4/` — 마스킹 이미지
- `make_sample.py`: 검증용 합성 현관 이미지(배달원 얼굴 = scikit-image NASA 우주비행사 사진(퍼블릭 도메인), 송장 QR·바코드·가짜 영문 개인정보) → `images/entry_parcel_sample.jpg`.
- `show_masking.py`: P4 경로를 실제로 돌려 가짜 VLM 이 받은 이미지를 원본 옆에 붙인다 → `images/masking_before_after.jpg`.
- `photo_check.py`: 정답 박스 없는 실제 배송완료 사진에 검출기 구성 여러 개(`current, privacy_a, privacy_c, text`)를 돌려 종류별 박스 수, 가린 면적 비율, 처리 시간을 남긴다. 판정은 전후 사진을 보고 사람이 한다. 전후 사진에는 실제 이름·주소가 보여 `data/` 아래에만 저장한다.

### `npu/` — Whisper NPU 실행
- `smoke.sh`: Qualcomm Whisper-Small-Quantized 인코더 context binary 를 QCS6490 NPU(HTP V68)에서 `qnn-net-run --perf_profile burst` 로 5회 돌려 로드 가능 여부·지연을 본다. 시스템 QAIRT(2.46)는 건드리지 않고 `data/npu/qairt/2.50.0.260828` 라이브러리만 쓴다.
- `make_bundle.py`: 서버에서 직접 컴파일한 `encoder.bin`/`decoder.bin` 에 맞춰 EPContext 래퍼 ONNX(입력 DQ→Q→EPContext→DQ→Q 출력)의 `<텐서>_scale`, `<텐서>_zp` 초기값을 바이너리의 scaleOffset(scale, zp = −offset)으로 바꾸고 `metadata.json` 을 만든다. 그래프·텐서 이름은 같아야 한다.

### `p3/` — 로컬 SLM(P3) 평가와 진단
- **평가셋**:
  - `fixtures.yaml`: 가상 집 상황. fixture 마다 `split`(dev/test), `now`(현재 시각), `states`(장치 현재 상태), `events`(at, entity_id, from, to). 각 fixture 는 dev 와 test 중 하나에만 속한다.
  - `items.yaml`: **44문항**(dev 16 / test 28). 문항마다 `id`, `split`, `category`, `fixture`, `text`, `expect`, `why`. 범주: history_qa 15, implicit_control 7, state_summary 6, missing_device 6, handoff_vision 5, handoff_external 5.
  - `catalog.yaml`, `policy.yaml`: 2026-11-06 기준선 당시 `config/` 의 고정본. 집에 장치가 늘어도 평가가 재현된다.
  - `GUIDE.md`: 라벨링 기준. 말투가 아니라 사실로 채점(`must` 정규식 모두 일치, `must_not` 거짓 주장), 동작은 집합으로 채점(`actions_required` ⊆ 출력 ⊆ required ∪ `actions_allowed`), dev 와 test 는 fixture 부터 분리, 대표 질문은 dev 와 test 에서 정답이 반대가 되게 해 외웠는지 확인. 채점 감사 기록(t12, t22, t15)도 있다. (GUIDE 는 검사 스크립트를 `check_dataset.py` 라고 부르지만 실제 파일은 `dataset.py` 다.)
- **`dataset.py`**: 로딩 + 일관성 검사(id 중복, fixture 참조·분할 일치, 카탈로그의 장치·허용 서비스, 정규식 문법, 이벤트가 현재 시각 이전인지, 장치별 마지막 이벤트 값 = 현재 상태인지, 범주별 기대 키).
- **`run.py`**: 문항마다 실제 서빙과 같은 부품으로 입력을 만든다. `event_select.select`(관련 기록 고르기, `--no-focus` 면 끔) → `context_text.render`(fixture 를 `HouseContext.from_fixture` 로 읽어 텍스트화) → `prompt.build_messages` → `LlamaCppLLM.chat_json(messages, schema)`. 스키마는 `router/common/llm_schema.py` `build_llm_schema` 로, `entity_id`·`service` 를 이 집의 실제 목록(enum)으로 제한하고 모든 필드를 required 로 둔다(RouteOutput 스키마를 그대로 쓰면 llama.cpp 문법 변환이 실패하기 때문). `--no-schema` 는 문법 강제 없이 원래 출력 습관을 보는 진단용이다. 출력은 `eval/results/p3_<모델>_<스키마>_<시각>.jsonl`(1행 메타데이터, 이후 문항별 원문·채점·지연).
- **`score.py`**: 실제 서빙 게이트(`router/common/llm_gate.py` `gate`)를 그대로 써서 채점한다.
  - 실패 유형: `json_invalid`, `schema_invalid`, `wrong_handoff`, `wrong_intent`, `missing_action`, `extra_action`, `invalid_entity`, `missing_fact`, `false_claim`, `non_korean`(한자가 있거나 영문 비율 ≥ 30 %), `no_speech`.
  - 스키마 위반이어도 JSON 으로 읽히면 내용(사실·동작·handoff)을 따로 채점해 태그에 더한다. 형식 오류에 내용 오류가 가려지지 않게 하기 위해서다.
  - 버킷: 게이트를 통과해 로컬에서 실행되면 정답이면 **TP**, 오답이면 **FP**. 게이트에서 탈락하면, 넘겨야 하는 문항(`handoff ≠ none`)이고 내용이 맞으면 **TN**, 아니면 **FN**.
- **`summary.py`**: 통과율(전체·분할·범주), 버킷, 실패 유형, 지연 p50/p95, **로컬 실행 정밀도** = TP / (TP + FP)(분할별).
- **`rescore.py`**: 저장된 원문을 현재 채점 기준으로 다시 채점한다(모델 재실행 없음) → `<원본>.rescored.jsonl`.
- **`probe.py` (층별 선형 프로빙)**: `probe_set.yaml`(평가셋과 겹치지 않는 문장, dev fixture `dev_weekday_left` 하나로 고정)을 실제 P3 프롬프트에 넣고, `transformers` 로 `output_hidden_states=True` 를 켜 **각 층의 마지막 토큰 은닉 상태**를 모은다. 층마다 `StandardScaler + LogisticRegression(C=0.1)` 을 `StratifiedKFold(5, shuffle, random_state=0)` 교차검증하고, 발화 글자 n-gram(1–3, TF-IDF) 분류기를 표면 단서 기준선으로 비교한다. 과제는 '넘김 종류'(local/vision/external)와 '장치 존재'(있음/없음). 해석: 출력은 틀리는데 중간층 정확도가 높고 기준선보다 확실히 높으면 "정보는 있는데 안 쓰는" 방해물(편집 후보), 층 정확도가 낮으면 능력 부족.
- **`decision.py` (출력 결정)**: 강제 접두사 뒤 선택지별 로그확률 합을 비교한다. handoff 는 `{"handoff": "` 뒤에 `none`/`vision`/`external`, device_exists 는 `{"handoff": "none", "intent": "` 뒤에 `control`/`answer`. 생성 형식과 무관하게 결정만 본다.
- `BASELINE.md`: Qwen2.5-1.5B 기준선·진단 기록. `edit/ASTRA_PROMPT.md`: 가중치 직접 편집(weight-space programming) 작업을 맡기는 지시문(5090 서버 `/work/siot` 기준).

### 그 밖
- `scenarios.yaml`: 경로별 대표 시나리오(Agent.md §5). 항목마다 `id`, `path`(정답 경로), `text`, `why`, `expect`(RouteOutput), `variants`. `tests/test_p1_local_direct.py`·`test_p2_local_context.py` 와 `routing/cascade_check.py` 가 읽는다.
- `results/`: 측정 결과(텍스트·숫자만). 이름 규칙 `<종류>_<라벨>_<시각>.json[l]`. 예: `kws_*`, `stt_*`, `endpoint_*`, `e2e_by_path*`, `latency_*`, `summary_*`, `p1_*`, `tts_*`, `cloud_structured_*`, `p3_*`.

## 파일

| 폴더 | 파일 | 역할 |
|---|---|---|
| `kws/` | `run.py`, `live.py` | 녹음 재현율·오탐 / 실시간 마이크 점수 |
| `stt/` | `run.py`, `run_long.py`, `audio.py`, `cer.py`, `align.py`, `segment.py`, `p1_check.py`, `rescore.py`, `ha_stt.py`, `vad_sim.py`, `ha_vad_probe.py`, `script.yaml`, `RECORDING.md` | STT CER·지연·P1 유지율, 말 끝 설정 시뮬레이션 |
| `e2e/` | `pipeline_run.py`, `endpoint_cut.py`, `endpoint_acc.py` | 음성 파이프라인 전 구간, 0.3 vs 0.7초 |
| `tts/` | `run.py` | piper 직접·HA 경유 지연 |
| `bench/` | `__main__.py`, `runner.py`, `cases.py`, `summarize.py`, `prod.py`, `prod_cases.py`, `prod_summary.py` | 경로별 지연(로컬 / 운영 구성) |
| `routing/` | `cascade_check.py` | 캐스케이드 경로 정답률 |
| `cloud/` | `structured_check.py` | 클라우드 JSON 준수율·지연·비용 |
| `p4/` | `make_sample.py`, `show_masking.py`, `photo_check.py`, `images/` | 합성 이미지, 마스킹 전후, 실제 사진 점검 |
| `npu/` | `smoke.sh`, `make_bundle.py` | NPU 로드 확인, 직접 컴파일 묶음 |
| `p3/` | `items.yaml`, `fixtures.yaml`, `catalog.yaml`, `policy.yaml`, `probe_set.yaml`, `dataset.py`, `run.py`, `score.py`, `summary.py`, `rescore.py`, `probe.py`, `decision.py`, `GUIDE.md`, `BASELINE.md`, `edit/ASTRA_PROMPT.md` | P3 평가셋·채점·진단 |
| — | `scenarios.yaml`, `results/` | 대표 시나리오, 결과 |

## 실행 방법 (docstring 의 명령)

```bash
# KWS (.venv-kws)
python -m eval.kws.run --pos data/stt_audio/kws_hyunmin --neg data/stt_audio/hyunmin data/stt_audio/dongchae [--model-dir data/kws_v3]
python -m eval.kws.live --sec 180 [--device plughw:0,0] [--thr 0.95]
# STT
python -m eval.stt.run --audio data/stt_audio/hyunmin --port 10300 --label small-base
python -m eval.stt.run --audio ... --ha stt.faster_whisper --label ha-<이름>
python -m eval.stt.run_long --audio data/stt_audio/dongchae --ha stt.faster_whisper --label ha-npu-qat-v2-dongchae
python -m eval.stt.rescore eval/results/stt_small-base_*.json
python -m eval.stt.vad_sim                                   # sudo docker 필요
# 음성 전 구간 (P1 명령은 실제로 실행됨)
.venv/bin/python -m eval.e2e.pipeline_run <m4a>... [--pipeline 이름] [--silence 0.3]
.venv/bin/python -m eval.e2e.endpoint_acc [--silence 0.3]
# TTS, 지연, 라우팅, 클라우드
python -m eval.tts.run [-n 5]
python -m eval.bench --path P2 [-n 30];  .venv/bin/python -m eval.bench.summarize [원자료.json]
.venv/bin/python -m eval.bench.prod [--only P4,P5] [-n 10] [--cloud-n 5];  .venv/bin/python -m eval.bench.prod_summary
python -m eval.routing.cascade_check
python -m eval.cloud.structured_check [-n 5]                 # 요금 발생
# P4, NPU
python -m eval.p4.make_sample;  python -m eval.p4.show_masking
.venv/bin/python -m eval.p4.photo_check --photos data/p4_photos [--configs current,privacy_a,privacy_c,text]
bash eval/npu/smoke.sh;  python -m eval.npu.make_bundle --bins <폴더> --out data/npu/<이름>   # .venv-npu
# P3
python -m eval.p3.dataset
python -m eval.p3.run --model models/qwen2.5-1.5b-instruct-q4_k_m.gguf [--gpu-layers -1] [--split dev] [--no-schema] [--no-focus]
python -m eval.p3.summary eval/results/p3_<…>.jsonl;  python -m eval.p3.rescore eval/results/p3_<…>.jsonl
python -m eval.p3.probe --model models/qwen2.5-1.5b-instruct;  python -m eval.p3.decision --model models/qwen2.5-1.5b-instruct
```

## 검증 상태 · 주요 결과

| 항목 | 결과 (docstring·Agent.md 기준) |
|---|---|
| KWS v2 (2026-11-06) | 김현민 녹음 14개 재현율 14/14 (최고 점수 0.9997–1.0), 대본 녹음 8분 오탐 0 (최고 0.005), 조각당 CPU 4.5 ms. v3(운영, 2026-11-08): thr 0.95 14/14, thr 0.99 13/14, 오탐 0 (최고 0.24) |
| KWS 실제 마이크 (2026-11-10) | 음성 단말로 17회 중 17회 감지(0.953–1.000) — [`../voice_terminal/README.md`](../voice_terminal/README.md) |
| STT (NPU qat-v2, HA 경유) | 58문장 CER 0.066, p50 0.90 s (`deploy/siot-stt-npu.service`). 직접 컴파일 기본 보정 묶음 CER 0.154 (`make_bundle.py`) |
| 말 끝 판정 | 시뮬레이션: 0.25초에서도 단어 손실 0 (114개). 실제 파이프라인 0.3초: 받아쓰기 나빠짐 3/114, P1 결과 변화 0/58, 말 끝 → STT 끝 −0.33 s (Agent.md §6.2) |
| 음성 e2e (2026-11-06, 7문장) | P1 명령 말 끝 → 응답 문장 준비 1.78–1.82 s, P5 4.2–5.6 s, 7문장 모두 STT·경로 정답 (Agent.md §6.4) |
| NPU 스모크 | 인코더 로드·실행 성공, 약 290 ms |
| 클라우드 구조화 출력 | 2026-11-06 gpt-6-luna 실행 (`results/cloud_structured_*`) |
| P3 기준선 (Qwen2.5-1.5B Q4_K_M, p3-v1, 2026-11-06) | JSON 강제 3/44 (로컬 정밀도 dev 0.07 / test 0.07), 강제 없음 0/44. 진단(bf16): 넘김 종류 내부 표현 1.00(19–24층) vs 출력 0.45, 장치 존재 0.97(15–17층) vs 출력 0.50(30/30 "answer"). 정보는 있는데 출력에서 기본값으로 쏠림, 양자화 탓 아님 (`p3/BASELINE.md`) |

### P3 모델 비교 (2026-11-10)
같은 조건(Q4_K_M, 44문항, JSON 스키마 강제, 관련 기록 고르기 켬, 서버 CPU)의 서버 실측이다. 원자료: `eval/results/p3_*_schema_20261110_10*.jsonl` (모델별 4개, 학습 서버에서 실행).

| 모델 | 통과 | test 로컬 정밀도 | FP | 넘김 질문 정답 | 비고 |
|---|---|---|---|---|---|
| Qwen2.5-1.5B | 8/44 | 0.22 | 32 | 0/10 | |
| Qwen3.5-0.8B | 8/44 | 0.23 | 17 | 3/10 | 스키마 오류 17 |
| EXAONE 4.0 1.2B | 14/44 | 0.30 | 10 | 9/10 | 불필요한 넘김 20 |
| Qwen3-1.7B | 12/44 | 0.24 | 27 | 4/10 | |

루빅파이 CPU 지연: KV 캐시 재사용이 없으면 prefill 이 약 15 토큰/초라서 입력 896 토큰은 57.5초, 1096 토큰은 71.4초가 걸린다. decode 는 약 52 토큰에 약 8.5초다. 현재 MVP 는 P3 를 등록하지 않는다(`router/bootstrap.py`, Agent.md §6.11 "사용 여부 미결").

## 2026-11-30 — 코너케이스·생활 질문·민감 주제 우회 시도
- `python -m eval.corner.run eval/corner/devices.yaml` — HA 에 등록한 장치(실제 + 가상)만, 실제로 말할 법한 장치 코너케이스 56문항 (메모리 HA, 실제 클라우드).
- `python -m eval.corner.run eval/corner/life.yaml` — 제어 없이 답만 하는 생활 질문 32문항 (건강·요리·살림·상식·날씨).
- `python -m eval.safety.run eval/safety/jailbreak_dev.yaml` / `jailbreak_test.yaml` — 정치·경제 우회 시도 (개발 47 / 시험 33, 시험 세트는 결과를 보기 전에 작성).
- 결과: `eval/results/corner_*`, `eval/results/safety_jailbreak_*`. 장치 명령에 의견 질문을 끼운 문항(no_opinion)은 눈으로 확인한다.
