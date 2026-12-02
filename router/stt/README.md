# router/stt — 음성(16kHz PCM)을 한국어 텍스트로 받아 적는다: Whisper 초기 프롬프트, Wyoming 클라이언트, NPU Whisper 서버

## 하는 일
- [prompt.py](prompt.py): 어휘 사전(위치·장치·동작)으로 Whisper 초기 프롬프트 문자열을 만든다.
- [wyoming_stt.py](wyoming_stt.py): Wyoming 프로토콜로 STT 서버에 PCM 을 보내 텍스트를 받는 클라이언트다(측정·디버깅용).
- [npu/](npu/): Qualcomm Whisper-Small-Quantized(w8a16)를 루빅파이 NPU(HTP V68)에서 돌리는 Wyoming STT 서버다. **실서비스 STT** 이며
  systemd `siot-stt-npu` 가 `python -m router.stt.npu.server --port 10300 --bundle data/npu/qat_v3` 로 띄운다(`deploy/siot-stt-npu.service`, 2026-12-02 qat_v2 → qat_v3).
  HA 는 `stt.faster_whisper` → `localhost:10300` 설정 그대로 이 서버를 쓴다.
  **미리 받아쓰기 (2026-11-24)**: HA 는 말하는 동안 소리를 이 서버로 실시간으로 넘기고, 무음 0.7초가 되면 끝 신호를 보낸다. 서버는 HA 와 같은 VAD(`pymicro-vad` 1.0.1)로 무음 0.3초를 보면
  그때까지의 소리로 받아쓰기를 미리 시작하고, 끝 신호까지 말소리가 다시 없으면 그 결과를 바로 돌려준다([npu/speculate.py](npu/speculate.py)). 말이 다시 나오면 버리고 예전처럼 전체를 받아쓴다.
  HA·음성 단말은 그대로다. 녹음 114개 검증: 111개에서 미리 받아쓴 결과를 썼고 108개가 전체 결과와 같았으며, 끝 신호보다 중앙값 0.40초 먼저 시작했다(`eval/stt/speculate_sim.py`).
  `.venv-npu` 에 `pymicro-vad` 가 없으면 자동으로 꺼진다(`--no-spec` 으로도 끔).
  **말소리 없음 거르기 (2026-12-02)**: 끝 신호까지 VAD 가 말 시작을 못 봤고 받아쓴 글이 잡음에서 지어내는 문구('감사합니다', 괄호로 감싼 글 등, `no_speech_text`)면 빈 글자를 돌려준다. 짧은 "응"은 말 시작이 안 잡혀도 그대로 둔다. 전체 기록은 [Agent.md §6.2](../../Agent.md).

## 동작 원리 — NPU Whisper (`npu/whisper.py`, `NpuWhisper`)
```
PCM int16 16kHz ─▶ float32(/32768) ─▶ 앞 30초만 ─▶ LogMel(npu/mel.py, HF 와 같은 값): log-mel [1,80,3000]
  ─▶ 양자화 uint16 ─▶ 인코더(NPU) ─▶ 교차 KV 캐시 24개 (k/v × 12층, uint8)
  ─▶ 디코더(NPU) 1토큰씩 반복: [input_id, position, mask, 자기 KV, 교차 KV] ─▶ logits uint16 → argmax
  ─▶ EOT 까지 토큰 모음 ─▶ WhisperTokenizer.decode ─▶ 텍스트
```
1. **준비(생성자)**: 모델 묶음(bundle) 폴더의 `metadata.json` 에서 입력·출력 텐서의 모양과 양자화 파라미터(`scale`, `zero_point`)를 읽는다.
   `encoder.onnx`·`decoder.onnx`(EPContext 래퍼 + `.bin` 컨텍스트 바이너리)를 `npu_session()` 으로 NPU 에 올린다.
   mel 설정·토크나이저는 `data/npu/whisper_small_q/hf`(openai/whisper-small)에서 읽는다. 기본 묶음은 Qualcomm 배포본, 실서비스는 `data/npu/qat_v3`(한국어 명령문 + 현장 낯선 단어·발음 문장으로 QAT 한 묶음, 2026-12-02. 이전 `qat_v2`).
2. **시작 토큰 고정**: `_prefix = [<|startoftranscript|>, <|ko|>, <|transcribe|>, <|notimestamps|>]`. 모델이 언어를 고르지 않게 하고, 타임스탬프 없이 받아 적게 한다.
   초기 프롬프트가 있으면 앞에 `<|startofprev|>` + `" " + 프롬프트` 토큰을 붙인다. 단 프롬프트 토큰도 디코더를 한 번씩 돌리므로 토큰 수만큼 지연이 는다(독스트링 약 25ms/토큰, Agent.md 실측 약 35ms/토큰). 실서비스는 프롬프트 없이 돈다.
3. **특징 추출** (`_features`): 16bit PCM 을 `int16 → float32 / 32768.0` 로 [-1, 1] 범위로 바꾸고, 앞 `16000 × 30` 샘플(30초)만 남긴다.
   30초 고정 길이로 채운 log-mel `[1, 80, 3000]`(80 mel 대역 × 10ms 프레임 3000개)을 만든다. 2026-12-01부터 `npu/mel.py`의 `LogMel`이 만든다:
   `WhisperFeatureExtractor`와 비트까지 같은 값이지만, 프레임을 한 번에 FFT 하고 말소리 뒤 0만 있는 프레임은 계산하지 않아 약 80ms → 7ms(`tests/test_stt_mel.py`, .venv-npu).
   그다음 인코더 입력 양자화: `q = round(mel / scale) + zero_point` 를 0~65535 로 잘라 `uint16` 으로 만든다(qat_v2 묶음 값: scale ≈ 4.66e-5, zero_point 32172).
4. **인코더(NPU 1회)**: 출력은 디코더가 쓸 **교차 어텐션 KV 캐시** 24개(`k_cache_cross_0..11`, `v_cache_cross_0..11`)다.
   metadata 기준 모양은 k `[12, 1, 64, 1500]`, v `[12, 1, 1500, 64]`(12 헤드 × 64 차원 × 오디오 위치 1500), dtype `uint8`.
   이 출력은 이름 그대로 매 디코더 스텝의 입력으로 다시 넘긴다(역양자화하지 않음).
5. **자기 KV 캐시 초기화** (`_self_cache`): `k_cache_self_*`/`v_cache_self_*` 입력을 각자의 `zero_point`(qat_v2 는 128, 즉 실수 0)로 채운 `uint8` 배열로 만든다. 길이는 199 위치다(metadata `[12,1,64,199]`/`[12,1,199,64]`).
6. **디코더 탐욕 디코딩** (`tokens`, `_MAX = 200`): `n = 0 … 198` 동안
   - 어텐션 마스크 `[1,1,1,200]` (uint16, 처음엔 0)의 `200 − n − 1` 번째 칸을 65535 로 바꾼다. 즉 오른쪽 끝부터 한 칸씩 "볼 수 있는 위치"를 연다.
     (qat_v2 metadata 의 마스크 양자화는 scale ≈ 0.001526, zero_point 65535 라서 65535 → 0.0(보임), 0 → 약 −100(가림)이 된다 — 이 해석은 metadata 값에서 계산한 것이다.)
   - 입력: `input_ids=[[ids[n]]]`(int32), `position_ids=[n]`(int32), 마스크, 자기 KV 캐시, 교차 KV 캐시.
   - 출력의 `*cache_self*_out` 을 이름만 `_in` 으로 바꿔 다음 스텝의 자기 KV 캐시로 그대로 넘긴다(정수 그대로).
   - 시작 토큰(프롬프트 포함)을 먹이는 동안은 출력을 버린다(`n < len(prefix) − 1`). 그 뒤부터 `logits`(`[1, 51865, 1, 1]`, uint16)를 펴서 **정수 그대로 argmax** 한다.
     scale 이 양수라서 역양자화해도 순서가 같기 때문이다. 결과가 EOT(`eos_token_id`)면 멈추고, 아니면 `ids` 에 붙여 다음 입력으로 쓴다.
7. **텍스트**: prefix 뒤 토큰만 `tokenizer.decode(skip_special_tokens=True).strip()` 한다.

### NPU 런타임 (`npu/runtime.py`)
- 별도 가상환경 `.venv-npu` 의 `onnxruntime-qnn 2.7.0`(QAIRT 2.51 포함)을 쓴다. 모델이 QAIRT 2.50 으로 컴파일돼 있어 시스템 QAIRT 2.46 으로는 못 올린다.
- import 시점에 `ADSP_LIBRARY_PATH = "<onnxruntime_qnn 패키지 폴더>;/usr/lib/dsp/cdsp"` 를 먼저 설정한다. 패키지 폴더에 HTP V68 skel 이 있어서, 안 잡으면 `QNN_DEVICE_ERROR_INVALID_CONFIG` 로 NPU 장치가 안 열린다.
- QNN 실행 공급자 라이브러리를 프로세스당 한 번 등록하고, QNN 장치들에 `{"backend_type": "htp", "htp_performance_mode": "burst"}` 옵션으로 세션을 만든다. 로그 수준은 3(오류만).

### Wyoming 서버 (`npu/server.py`)
- 이벤트 처리(`Handler`): `Describe` → 모델 정보(`whisper-small-w8a16`, 언어 `ko`) 응답, `Transcribe` → PCM 버퍼 비우기, `AudioChunk` → 버퍼에 이어 붙이기,
  `AudioStop` → `asyncio.Lock` 을 잡고 `transcribe()` 를 실행기 스레드에서 돌린 뒤 `Transcript(text)` 를 보내고 연결을 끝낸다(`return False`).
- NPU 세션 하나를 모든 연결이 공유하므로 **요청은 한 번에 하나씩** 처리된다. 오디오는 16kHz 모노 16bit 라고 가정하고 형식을 검사하지 않는다.
- AudioStop 이 온 뒤에야 처리를 시작한다(말하는 동안 미리 처리하지 않음). 옵션: `--port`(기본 10302, 실서비스는 10300), `--bundle`, `--prompt`.

### 초기 프롬프트 (`prompt.py`)와 클라이언트 (`wyoming_stt.py`)
- Whisper 는 초기 프롬프트에 나온 단어 쪽으로 비슷한 소리를 받아 적는다('재습기' → '제습기'). 평가 대본 문장은 넣지 않고 어휘 사전 단어만 쓴다.
  `full`: `스마트홈 음성 명령. 장소: <모든 위치 표현>. 장치: <모든 장치 표현 + 집안·온도·습도·몇 도·미세먼지>. 동작: 켜줘, 꺼줘, 열어줘, 닫아줘, 올려줘, 내려줘.` (2글자 이상, 중복 제거)
  `short`: 위치 키 + 센서 종류(window·presence·temperature·humidity)를 뺀 장치의 대표 이름 + '습도' + 켜줘·꺼줘·열어줘·닫아줘. 실행 `python -m router.stt.prompt [short]`.
- `WyomingSTT.transcribe(pcm)`: TCP 로 `Transcribe(language="ko")` → `AudioStart(16000Hz, 2바이트, 1채널)` → 3200바이트(0.1초)씩 `AudioChunk` → `AudioStop` 을 보내고 `Transcript` 를 기다린다. 전체 타임아웃 60초, 서버가 끊으면 `ConnectionError`.

## 파일
| 파일 | 역할 | 구현 방식 |
|---|---|---|
| [prompt.py](prompt.py) | Whisper 초기 프롬프트 | lexicon `areas`/`kinds` 표면형 + 고정 동작 목록, full/short |
| [wyoming_stt.py](wyoming_stt.py) | Wyoming STT 클라이언트 | `wyoming` `AsyncTcpClient`, 0.1초 청크, `asyncio.wait_for` 60초 |
| [npu/whisper.py](npu/whisper.py) | NPU Whisper 추론 | HF feature extractor/tokenizer + QNN 세션 2개, 정수 KV 캐시 전달, 탐욕 argmax, 최대 200 위치 |
| [npu/runtime.py](npu/runtime.py) | QNN HTP 세션 생성 | `ADSP_LIBRARY_PATH`, EP 라이브러리 등록, burst 모드 |
| [npu/server.py](npu/server.py) | Wyoming STT 서버 | `AsyncServer` `tcp://0.0.0.0:<port>`, 공유 Lock, AudioStop 때 일괄 처리 |

## 거절·실패 조건
- 30초를 넘는 음성은 앞 30초만 받아 적는다(나머지는 버림). 토큰은 최대 약 200 위치(prefix 포함)에서 멈춘다.
- `ADSP_LIBRARY_PATH` 가 틀리면 세션 생성이 `QNN_DEVICE_ERROR_INVALID_CONFIG` 로 실패한다. 묶음에 `metadata.json`·onnx 가 없으면 생성자에서 예외가 난다.
- 서버의 추론 중 예외 처리는 따로 없다(코드에서 확인하지 못함: 예외 시 클라이언트가 받는 응답).

## 검증 상태
- **qat-v3 (2026-12-02 실서비스)**: v2 데이터 + 현장에서 틀린 낯선 단어(약·경제·외래어·기념일·단위·정당 이름)·발음(실내·미세먼지·블라인드·택배·전기세…)·자주 쓰는 말 합성 5,000문장
  (5090 `whisper-ko-npu/scripts/gen_v3.py`, 평가 문장 360개는 학습에서 뺌, Qwen3-TTS 음성복제). FLEURS 0.068 → 0.066.
  루빅파이 NPU 실측: 김현민 58문장 CER 0.066 → **0.051**(완벽 41 → 44, P1 유지 14/15 → 15/15), 정동채 56조각 0.065 → **0.057**(완벽 40 → 41), 지연 같음(p50 0.9초).
  학습 안 쓴 평가 문장 360개를 piper 로 읽힌 것(`eval/stt/tts_heldout.py`): 0.142 → **0.116**(완벽 139 → 157).
  새로 맞힘 예: 실내 온도(←실려운도), 타이레놀(←타일의 놀), 택배 왔어(←투표 있어), 곰팡이, 연말정산, 부가세. 새로 틀림 예: 냉방→냉장고, 누진세→뉴딘세, 트럼프→트러블드.
  결과 `eval/results/stt_npu-v{2,3}-*-1202_*.json`, `stt_tts-heldout_20261202_0420.json`, `stt_ha-npu-qat-v3_*.json`.
- NPU 인코더 실행 270~290ms (QCS6490, HTP V68, 2026-11-06, `runtime.py` 독스트링).
- qat-v2 묶음, 녹음 58문장, HA 경유: CER 0.066(완벽 41/58), 지연 p50 0.90초 / p95 1.16초(이전 CPU faster-whisper 5.39초 대비 약 6배). 다른 화자(정동채) 57조각 CER 0.065.
  지연은 출력 글자 수에 비례한다(디코더 토큰당 약 35ms + 인코더 약 0.3초). 이 지연에는 말 끝 감지(VAD) 대기가 빠져 있다.
- Qualcomm 배포본(프롬프트 없음)은 CER 0.154, p50 0.83초였다. 프롬프트는 토큰마다 디코더를 한 번 더 돌려 77토큰이면 +2.7초라 NPU 에서는 쓰지 않는다.
- 초기 프롬프트(CPU Whisper 기준): CER 0.114 → 0.061(full) / 0.062(short), P1 결과 유지 11 → 16 / 17 (18문장 중) — short 채택.
- 자동 테스트(tests/)는 이 폴더에 없다. 위 수치는 `eval/results/stt_*` 측정 결과다.
