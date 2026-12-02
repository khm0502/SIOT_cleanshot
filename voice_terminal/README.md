# voice_terminal/ — 마이크로 "헤이 꼬붕"을 듣고 HA 음성 파이프라인에 말을 보내는 음성 단말

> **2026-11-10 변경**: "느린 요청" 판정이 경로가 아니라 단계 기준으로 바뀌었다. `/status`의 `slow`는 `P4.run` 또는 P5의 `p5.llm`(클라우드 LLM 호출) 단계가 시작될 때 켜진다 (`Trace(on_start=…)` → `Assistant.on_stage_start`). 그래서 P5가 모델을 부르지 않고 바로 답하는 질문(뉴스·환율 등 "확인할 수 없어요")과 캐시 적중에는 "잠시만 기다려주세요"가 나오지 않는다.

## 하는 일

이 프로그램은 ReSpeaker XVF3800 마이크를 계속 듣다가 웨이크워드 "헤이 꼬붕"(v3 모델은 "헤이 꼬붕이"도 받음)을 감지하면 "네"라고 대답한다. 그 뒤에 사용자가 하는 말을 Home Assistant(HA)의 Assist 파이프라인(STT → `siot_agent` → Router → TTS)에 실시간으로 보내고, 돌아온 응답 음성을 스피커로 재생한다. Router 가 되묻기(`continue_conversation`)를 하면 웨이크워드 없이 같은 대화로 다시 듣는다. 녹음은 저장하지 않는다.

## 동작 원리

### 1. 마이크 입력 (`Terminal.mic`)
- `arecord -q -D plughw:0,0 -f S16_LE -r 16000 -c 2 -t raw` 를 하위 프로세스로 띄운다(상수 `RATE=16000`, `CH=2`).
- 표준출력에서 정확히 `CHUNK*CH*2` 바이트(1280 샘플 × 2채널 × 2바이트 = 5120바이트, 80 ms)씩 읽어 `(1280, 2)` 모양의 int16 배열로 바꾼 뒤 `asyncio.Queue(maxsize=400)` 에 넣는다. 큐가 가득 차면 가장 오래된 조각을 버린다(약 32초 분량).
- XVF3800 은 2채널로 열리는데, 어느 채널이 명령을 잘 받는지 아직 모르기 때문에 두 채널 모두 웨이크워드를 검사하고, 감지된 채널의 소리를 그대로 파이프라인에 보낸다(모듈 docstring).
- 마이크 작업이 끝나면(장치 끊김 등) 로그를 남기고 `os._exit(1)` 로 종료한다. systemd 로 띄우면 재시작된다.

### 2. 웨이크워드 감지 (`load_kws`, `Terminal.wait_wake`)
채널마다 openWakeWord `Model` 을 하나씩 만든다(`self.models = [load_kws() for _ in range(CH)]`). 모델은 세 ONNX 파일로 구성된다: `data/kws/melspectrogram.onnx`, `data/kws/embedding_model.onnx`, `data/kws/hey_kkobung.onnx`. 80 ms 조각마다 `m.predict(a[:, c])["hey_kkobung"]` 을 부르고, 점수가 `--thr`(기본 0.95)보다 크면 그 채널 번호를 돌려준다. 기다리기 시작할 때마다 `m.reset()` 으로 내부 버퍼를 비운다.

라이브러리 내부(`.venv-kws` 의 openwakeword 0.6, `openwakeword/utils.py` `AudioFeatures`, `openwakeword/model.py`)에서 한 조각은 다음 순서로 처리된다.

1. **원음 버퍼**: int16 샘플을 `raw_data_buffer`(최대 10초)에 쌓는다. 1280 샘플의 배수가 모일 때만 다음 단계를 진행한다(`_streaming_features`).
2. **멜 스펙트로그램**: 새 샘플에 앞쪽 480 샘플(`160*3`)을 겹쳐 `melspectrogram.onnx` 에 넣는다(입력 `[batch, samples]` float32). 출력은 10 ms(160 샘플) 간격의 프레임마다 멜 32칸이고, 라이브러리는 여기에 `x/10 + 2` 변환을 적용한다. docstring 에 따르면 이 변환은 Google `speech_embedding` 의 원래 TensorFlow 구현과 값을 맞추기 위한 것이다. 80 ms 조각 하나로 약 8프레임이 생기고, `melspectrogram_buffer`(최대 970프레임 ≈ 10초)에 이어 붙인다.
3. **임베딩**: 최근 76프레임(약 0.76초) 창 `[1, 76, 32, 1]` 을 `embedding_model.onnx`(Google speech embedding)에 넣으면 96차원 벡터(`[1,1,1,96]`)가 나온다. 창은 8프레임(80 ms)씩 밀리므로 80 ms마다 임베딩이 하나 생기고, `feature_buffer`(최대 120개 ≈ 10초)에 쌓인다.
4. **분류기**: 우리가 학습한 `hey_kkobung.onnx` 의 입력 모양은 `[batch, 16, 96]`, 출력은 `[batch, 1]` 이다(onnxruntime 으로 확인). 즉 최근 16개 임베딩(약 1.28초)을 받아 0–1 점수 하나를 낸다. `Model` 은 이 16을 ONNX 입력 모양에서 읽는다(`model_inputs`).
5. **초기 억제**: 리셋 직후 처음 5번의 예측은 0으로 둔다(`prediction_buffer` 길이 < 5). 따라서 기다리기 시작한 뒤 약 0.4초 동안은 감지되지 않는다.

Agent.md §6.1 에 따르면 분류기는 임베딩 16프레임 위의 작은 DNN(약 21만 파라미터, 0.86 MB)이고, 루빅파이 CPU 에서 80 ms 조각당 약 4.5 ms 가 걸린다.

### 3. "네" 대답 (`cached_voice`)
- 안내 음성 "네"(`ack_ne.pcm`)와 "잠시만 기다려주세요."(`wait.pcm`, 2026-11-24부터 `--wait-voice` 일 때만)는 `data/voice_terminal/` 에 16 kHz mono s16 PCM 으로 저장해 둔다(git 제외).
- 파일이 없을 때만 한 번 합성한다. `_tts_url` 이 `assist_pipeline/run` 을 `start_stage=tts, end_stage=tts` 로 실행해 실제 응답과 같은 목소리(piper)의 URL 을 받고, `ffmpeg` 로 16 kHz mono s16 으로 바꾼다. 그다음 절댓값 500 을 넘는 첫·끝 샘플 기준으로 앞 80, 뒤 320 샘플만 남기고 무음을 잘라 바로 들리게 한다. docstring 은 매번 합성하면 0.4초 이상 늦어지기 때문이라고 설명한다. 합성에 실패하면 880 Hz 알림음(`beep()`)을 쓴다.
- 재생은 `ffmpeg ... -f wav - | aplay -q -D plughw:0,0` 이다. 재생이 끝나면 `drain()` 으로 그동안 큐에 들어온 소리(웨이크워드 끝부분, 자기 알림음)를 버린다.

### 4. HA 파이프라인으로 말 보내기 (`Terminal.converse`)
1. `ws://<HA>/api/websocket` 에 접속해 `auth`(HA 토큰)를 보낸다.
2. `{"type": "assist_pipeline/run", "start_stage": "stt", "end_stage": "tts", "input": {"sample_rate": 16000}}` 을 보낸다. `--pipeline` 이 있으면 `pipeline`, 이어 듣기이면 `conversation_id` 를 넣는다.
3. `run-start` 이벤트의 `runner_data.stt_binary_handler_id`(1바이트 번호)를 받는다.
4. `send()` 작업이 큐에서 80 ms 조각을 꺼내 **감지된 채널만** 골라 `bytes([handler]) + PCM` 형태의 바이너리 프레임으로 보낸다. 끝낼 때는 `bytes([handler])` 한 바이트만 보내 스트림 끝을 알린다. `MAX_LISTEN=12.0` 초가 지나면 HA VAD 가 말 끝을 못 잡아도 끊는다.
5. 말 끝은 HA 파이프라인의 VAD(기본 무음 0.7초)가 판정한다. Agent.md 는 0.3초로 줄이기로 결정했지만, 이 프로그램은 자체 0.3초 판정을 아직 넣지 않았다(docstring).
6. 받는 이벤트:
   - `stt-vad-end`, `stt-end`: 소리 보내기를 멈춘다. `stt-end` 에서 받아쓴 문장을 로그에 남기고 느린 경로 감시를 시작한다.
   - `intent-end`: `intent_output` 에서 `conversation_id`, `continue_conversation`, 응답 문장(`response.speech.plain.speech`)을 꺼낸다.
   - `tts-end`: 응답 음성 URL 을 재생한다. 대기 안내가 재생 중이면 끝난 뒤 재생한다.
   - `error`: 경고를 남기고 이어 듣기를 끈다. `run-end`: 끝낸다.

### 5. 느린 경로 대기 안내 (`router_status`, `watch_slow`)
- HA 가 `stt-vad-start`(말 시작)를 보내면 Router `POST /warm` 을 보낸다(2026-11-23). Router 가 그동안 클라우드 접속을 미리 열어, 클라우드 경로에서 접속 시간이 빠진다.
- 시작할 때 Router `http://127.0.0.1:8300/status` 의 `seq` 를 기억해 둔다(0.5초 타임아웃).
- `stt-end` 뒤에 0.1초마다 `/status` 를 다시 보고, `seq` 가 늘었고 `slow` 가 참이면 대기 소리를 재생한다. 2026-11-24부터 대기 소리는 "잠시만 기다려주세요" 대신 작은 맥박음(0.8초마다 '똥', `wait_pulse()`)을 응답이 올 때까지 반복한다(매번 같은 문장을 듣는 게 거슬린다는 의견). 응답(`tts-end`)이 오면 끊고, 오류로 끝나도 반드시 멈춘다. 2026-11-28 현장 시험에서 대기 소리가 멈춘 뒤 1초쯤 조용했다(끊은 다음에야 응답 음성을 받으러 가서 HA 가 그때 합성) → 이제 응답 음성을 먼저 받아 첫 소리가 준비되면 끊고 바로 이어 재생한다(`play_when_ready`, 스피커 실측: 새 문장 0.95초 동안 대기 소리 유지, 끊고 이어지기까지 0.07초). 구간 줄에 `첫소리` 를 남긴다. 예전 음성은 `--wait-voice` 로 되돌린다. `router/server/app.py` 의 `SLOW_PATHS` 는 P3·P4·P5 이다. `intent-end` 가 오면 감시를 멈춘다.

### 6. 이어 듣기 (`Terminal.run`)
- 웨이크워드 한 번에 최대 3턴까지 대화한다. `continue_conversation` 이 참이면 660 Hz 알림음(`beep(660)`, 0.15초)을 울리고, 웨이크워드 없이 같은 `conversation_id` 로 `converse` 를 다시 부른다.
- 턴마다 `drain()` 으로 재생 중 들어온 소리를 버린다.

### 7. 말소리 없음 (2026-12-02)
- 웨이크워드 뒤 **첫 턴**에서 `MAX_LISTEN`(12초) 동안 HA 가 말 시작(`stt-vad-start`)을 한 번도 보내지 않으면, 스트림 끝을 보내지 않고 접속을 닫아 받아쓰기를 하지 않는다. 대신 "음성이 감지되지 않았어요."(`data/voice_terminal/no_speech.pcm`, 처음 한 번 합성)를 재생한다.
- 이유: 그대로 보내면 Whisper 가 12초 잡음을 '감사합니다'·'박준영 박준영…'처럼 지어내 "천만에요" 등으로 답했다(12/02 실사용 2회).
- 되묻기 뒤 턴은 그대로 받아쓴다. 짧은 "응"은 HA 말 시작 기준(0.3초)을 못 넘는 일이 잦기 때문이다(12/01 3회). 이때 STT 가 빈 글자를 돌려주면(아래 STT 쪽 거르기) HA 의 `stt-no-text-recognized` 오류를 받아 같은 안내를 재생한다.
- 되묻기 뒤 턴만 4초 마감 (`FOLLOW_LISTEN`, 12/02): 4초 안에 HA 가 말 시작을 못 잡으면 그때까지 들어온 소리를 바로 받아쓰게 보낸다. 짧은 "응"이 최대 길이 12초를 다 기다리던 것이 약 4.6초로 줄었다. 말 시작이 잡힌 긴 대답은 그대로 HA 말 끝까지 듣는다. 4초 시점에 마지막 0.24초 중 한 조각이라도 크면(말을 막 시작했을 수 있음) 1.5초 더 기다려 HA 가 말 시작을 잡게 한다 (3.84·3.99초에 시작한 긴 대답도 끝까지 받아씀). 웨이크워드 첫 턴은 바뀌지 않는다. (소리 크기로 단말이 직접 판정하는 방법도 시험했으나 짧은 "응"과 잡음 튐이 구분되지 않아 접었다.)

### 로그
`data/logs/voice_terminal.log`(git 제외, `Settings.log_dir`)와 표준출력에 감지 점수·채널, 받아쓴 문장, 응답, 느린 경로 이름만 남긴다.

## 파일

| 파일 | 역할 | 구현 방식 |
|---|---|---|
| [`__main__.py`](__main__.py) | 음성 단말 전체 | asyncio. `arecord`/`aplay`/`ffmpeg` 하위 프로세스, `openwakeword.model.Model`, `websockets` 로 HA WebSocket API, `urllib` 로 Router `/status`·`/warm` |
| [`__init__.py`](__init__.py) | 패키지 표시 | 빈 파일 |

필요한 데이터(모두 git 제외): `data/kws/{hey_kkobung,melspectrogram,embedding_model}.onnx`, `data/voice_terminal/{ack_ne,wait}.pcm`(없으면 처음 실행할 때 만든다). HA 주소·토큰은 `router.config.Settings`(`.env`)에서 읽는다.

## 실행 방법

```bash
# 가상환경 .venv-kws (openwakeword 0.6 + onnxruntime)
.venv-kws/bin/python -m voice_terminal [--thr 0.95] [--device plughw:0,0] [--out plughw:0,0] [--pipeline <HA 파이프라인 id>]
```

- 현재는 tmux 세션(`voice`)에서 띄워 쓰고 있다.
- systemd 유닛 [`../deploy/siot-voice-terminal.service`](../deploy/siot-voice-terminal.service) 가 있지만 아직 설치하지 않았다. 설치 방법은 그 파일 머리 주석에 있다. 마이크는 두 프로세스가 동시에 열 수 없으므로 tmux 로 띄운 것을 먼저 꺼야 한다.
- Router(`siot-router`)와 HA 가 먼저 떠 있어야 한다.

## 검증 상태

- **실제 목소리로 검증됨 (2026-11-10)**: 17회 대화에서 웨이크워드 17/17 감지(점수 0.953–1.000), STT 정확 16/17. 되묻기 흐름도 확인했다: "불 꺼줘" → "모두 끌까요?" → (웨이크워드 없이) "꺼줘" → 실행.
- 아직 하지 않은 것: 자체 말 끝 0.3초 판정, 두 채널 중 어느 쪽이 나은지 비교, TV·대화 소음 오탐 측정과 임계값(0.95 vs 0.99) 결정(Agent.md §6.1), systemd 설치.
