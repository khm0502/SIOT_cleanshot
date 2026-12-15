# deploy/ — 루빅파이에 SIOT 를 상시 실행하는 systemd 유닛과 HA 설치 스크립트

## 하는 일

이 폴더에는 루빅파이(`/home/ubuntu/SIOT_cleanshot`)에서 SIOT 부품을 서비스로 띄우는 systemd 유닛 파일 3개와, HA 에 `siot_agent` 를 설치·설정하는 스크립트 2개가 있다. 각 파일 머리 주석에 설치·로그·되돌리기 명령이 적혀 있고, 아래 내용은 그 주석을 옮긴 것이다.

## 동작 원리

부품 연결 순서는 다음과 같다.

```
마이크 → siot-voice-terminal ──WebSocket──▶ HA Assist 파이프라인
                                              ├─ STT: Wyoming :10300 ← siot-stt-npu (NPU Whisper)
                                              ├─ 대화 에이전트: siot_agent ──HTTP──▶ siot-router (127.0.0.1:8300)
                                              └─ TTS: piper
```

- 세 유닛 모두 `User=ubuntu`, `WorkingDirectory=/home/ubuntu/SIOT_cleanshot`, `RestartSec=5` 이다. 가상환경이 서로 다르다. Router 는 `.venv`, NPU STT 는 `.venv-npu`, 음성 단말은 `.venv-kws`(openwakeword 0.6 + onnxruntime) 를 쓴다.
- `siot-router` 는 127.0.0.1 에만 연다. HA 컨테이너가 host 네트워크라 localhost 로 닿고, 인증이 없어서 LAN·집 밖에는 열지 않는다(`router/server/__main__.py` docstring).
- `siot-stt-npu` 는 HA 의 CPU Whisper 컨테이너와 **같은 Wyoming 프로토콜, 같은 포트(:10300)** 로 NPU Whisper 를 내놓는다. 그래서 HA 설정을 바꾸지 않고 컨테이너만 멈추고 이 서비스를 켜면 교체된다. 요청은 NPU 세션 하나를 공유해 하나씩 차례로 처리하고, 오디오는 16 kHz 모노 16bit 로 가정한다(`router/stt/npu/server.py` docstring).
- `siot-voice-terminal` 은 `After=... siot-router.service siot-stt-npu.service` 로 두 서비스 뒤에 뜨고, 마이크가 끊기면 프로그램이 스스로 종료하므로 `Restart=always` 로 다시 띄운다.

## 파일

| 파일 | 역할 | 구현 방식 |
|---|---|---|
| [`siot-router.service`](siot-router.service) | Router 서버 상시 실행 | `.venv/bin/python -m router.server --port 8300`, `Restart=on-failure`, `After=network-online.target` |
| [`siot-stt-npu.service`](siot-stt-npu.service) | NPU Whisper STT (Wyoming :10300) | `.venv-npu/bin/python -m router.stt.npu.server --port 10300 --bundle data/npu/qat_v2`, `Restart=on-failure` |
| [`siot-voice-terminal.service`](siot-voice-terminal.service) | 음성 단말 (웨이크워드 → HA 파이프라인) | `.venv-kws/bin/python -m voice_terminal --thr 0.95`, `Restart=always`, `After=network-online.target sound.target siot-router.service siot-stt-npu.service` |
| [`install_siot_agent.sh`](install_siot_agent.sh) | `siot_agent` 를 HA 에 복사하고 HA 재시작 | `ha/custom_components/siot_agent` → `~/home-iot/homeassistant/custom_components/siot_agent` (기존 폴더 삭제 후 복사, `__pycache__` 제거), `sudo docker restart homeassistant` |
| [`ha_setup_agent.py`](ha_setup_agent.py) | HA 에 'SIOT Agent' 통합 추가 + 파이프라인 설정 | REST config flow 로 항목 생성(있으면 건너뜀), WebSocket `assist_pipeline/pipeline/list` → `update` 로 `conversation_engine`=siot 대화 엔티티, `conversation_language="ko"`, `prefer_local_intents=False` 만 바꿈. 여러 번 실행해도 결과가 같다. |
| `__init__.py` | `python -m deploy.ha_setup_agent` 로 실행하기 위한 패키지 표시 | 빈 파일 |

## 실행 방법

### Router (`siot-router`)
```bash
sudo cp deploy/siot-router.service /etc/systemd/system/ && sudo systemctl daemon-reload && sudo systemctl enable --now siot-router
journalctl -u siot-router -f          # 로그 (요청 로그는 data/logs/requests-*.jsonl)
sudo systemctl restart siot-router    # 코드·config 를 바꾸면
```

### NPU STT (`siot-stt-npu`)
```bash
sudo cp deploy/siot-stt-npu.service /etc/systemd/system/ && sudo systemctl daemon-reload && sudo systemctl enable --now siot-stt-npu
# 되돌리기 (CPU whisper 컨테이너로)
sudo systemctl disable --now siot-stt-npu && sudo docker start whisper
```

### 음성 단말 (`siot-voice-terminal`)
```bash
sudo cp deploy/siot-voice-terminal.service /etc/systemd/system/ && sudo systemctl daemon-reload && sudo systemctl enable --now siot-voice-terminal
journalctl -u siot-voice-terminal -f  # data/logs/voice_terminal.log 에도 남음
sudo systemctl disable --now siot-voice-terminal   # 끄기
```
주의: 손으로(tmux 등) 띄운 음성 단말이 있으면 먼저 끈다. 마이크는 두 프로세스가 동시에 열 수 없다.

### HA 연결 (`siot_agent`)
```bash
bash deploy/install_siot_agent.sh       # ~/home-iot 를 바꾸므로 사람 승인 후 실행
.venv/bin/python -m deploy.ha_setup_agent [--pipeline 이름] [--url http://127.0.0.1:8300]
```
스크립트 대신 HA 설정 > 기기 및 서비스 > 통합 추가 'SIOT Agent'(주소 `http://127.0.0.1:8300`)로 해도 된다. 자세한 동작은 [`../ha/README.md`](../ha/README.md).

## 검증 상태

| 항목 | 상태 (파일 주석 기준) |
|---|---|
| `siot-router` | 검증됨 — 2026-11-06 systemd 등록, HA siot_agent 경유 응답 확인 |
| `siot-stt-npu` | 검증됨 — 2026-11-06 실서비스 교체, HA 경유 58문장 CER 0.066 · p50 0.90 s |
| `install_siot_agent.sh`, `ha_setup_agent.py` | 검증됨 — 2026-11-06 루빅파이 HA 2026.9.4 |
| `siot-voice-terminal` | 검증됨 — 2026-11-10 실제 목소리 17회([`../voice_terminal/README.md`](../voice_terminal/README.md)). 2026-12-07 systemd 등록(재부팅 뒤 자동 실행 안 되던 문제), 마이크·스피커를 카드 이름(`CARD=Array`)으로 연다. |

세 유닛 모두 2026-12-07 부터 `Restart=always`, `StartLimitIntervalSec=0` 이다(부팅 직후 NPU·HA·마이크가 늦게 준비돼도 계속 다시 시도). Router 는 `cam-server`·`docker` 뒤에 뜨고, 응답 음성 미리 합성은 HA·piper 가 뜰 때까지 최대 5분 기다린다.
