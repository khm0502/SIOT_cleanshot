# ha/ — HA 대화 에이전트를 SIOT Router 로 바꾸는 커스텀 컴포넌트 `siot_agent`

## 하는 일

Home Assistant(HA)의 Assist 음성 파이프라인은 STT → 대화 에이전트 → TTS 순서로 돈다. 이 폴더의 `custom_components/siot_agent` 는 그중 **대화 에이전트** 자리에 들어가는 HA 통합이다. HA 가 받아쓴 문장을 SIOT Router 서버(`POST /conversation`)로 넘기고, Router 가 돌려준 응답 문장을 HA 에 돌려준다. Agent.md §6.3 원칙대로 이 컴포넌트에는 판단 로직을 넣지 않고, 모든 판단은 Router 가 한다.

## 동작 원리

1. **등록** (`__init__.py`): HA 가 설정 항목(config entry)을 불러오면 `async_setup_entry` 가 HA 공용 aiohttp 세션과 설정된 Router 주소로 `RouterClient` 를 만들어 `hass.data["siot_agent"][entry_id]` 에 둔다. 그다음 `Platform.CONVERSATION` 플랫폼을 올린다.
2. **대화 엔티티** (`conversation.py`): `SiotAgentEntity` 는 `conversation.ConversationEntity` 를 상속한다. 엔티티 id 는 `conversation.siot_agent...` 형태가 되고, 지원 언어는 `["ko"]` 하나다. 파이프라인에서 이 엔티티를 대화 에이전트로 고르면 HA 의 기본 의도 처리 대신 이 엔티티의 `async_process` 가 불린다.
3. **한 번의 발화 처리** (`SiotAgentEntity.async_process`):
   - `conversation_id` 가 입력에 없으면 `ulid.ulid_now()` 로 새로 만든다. 이 ID 를 Router 에 보내고 결과에도 돌려주기 때문에, 다음 발화(확인 질문에 대한 답, Agent.md §6.5)가 같은 대화로 이어진다.
   - `RouterClient.converse(text, conversation_id, device_id, language)` 를 부른다. `device_id` 는 위성 기기에서 방을 추정하는 데 쓰라고 그대로 넘긴다.
   - 받은 문장을 `intent.IntentResponse.async_set_speech` 에 넣고, `ConversationResult(response, conversation_id, continue_conversation)` 로 돌려준다. `continue_conversation=True` 이면 HA(와 음성 단말)가 웨이크워드 없이 다시 듣는다.
4. **Router 호출** (`client.py`): 본문 `{"text", "conversation_id", "device_id", "language"}` 를 JSON 으로 `POST {url}/conversation` 한다. 시간 제한은 `TIMEOUT_S = 20` 초다. `const.py` docstring 에 따르면 클라우드 경로(P4 이미지 약 4초, P5 웹 약 6초)보다 넉넉하게 잡은 값이다. 응답 JSON 의 `speech`(필수)와 `continue_conversation`(없으면 False)을 꺼낸다.
5. **오류 처리**: 연결 실패(`aiohttp.ClientError`), 시간 초과, HTTP 오류 상태, `speech` 키 없음(`KeyError`), JSON 해석 실패(`ValueError`)는 모두 경고 로그를 남기고 고정 문구 `"지금은 스마트홈 서버에 연결할 수 없어요."`(`MSG_UNAVAILABLE`)와 `continue_conversation=False` 를 돌려준다.
6. **설정 화면** (`config_flow.py`): Router 주소 하나만 받는다(기본 `http://127.0.0.1:8300`). 입력한 주소에 `GET /health` 를 5초 제한으로 보내 200 이면 항목을 만들고, 아니면 `cannot_connect` 오류를 보여 준다. 이미 항목이 있으면 `single_instance_allowed` 로 중단한다(한 집에 하나).

## 파일

| 파일 | 역할 | 구현 방식 |
|---|---|---|
| [`custom_components/siot_agent/__init__.py`](custom_components/siot_agent/__init__.py) | 통합 등록·해제 | `RouterClient` 생성 후 conversation 플랫폼 전달 |
| [`custom_components/siot_agent/conversation.py`](custom_components/siot_agent/conversation.py) | 대화 에이전트 엔티티 | `ConversationEntity.async_process`, ULID 로 conversation_id 생성 |
| [`custom_components/siot_agent/client.py`](custom_components/siot_agent/client.py) | Router HTTP 클라이언트 | aiohttp, `/conversation`(20초), `/health`(5초), 예외 → 고정 문구 |
| [`custom_components/siot_agent/config_flow.py`](custom_components/siot_agent/config_flow.py) | 설정 화면 | voluptuous 스키마 `url`, `/health` 확인, 단일 인스턴스 |
| [`custom_components/siot_agent/const.py`](custom_components/siot_agent/const.py) | 상수 | `DOMAIN`, `DEFAULT_URL`, `TIMEOUT_S=20`, `MSG_UNAVAILABLE` |
| [`custom_components/siot_agent/manifest.json`](custom_components/siot_agent/manifest.json) | HA 통합 정보 | `config_flow: true`, `dependencies: ["conversation"]`, 버전 0.1.0, 추가 패키지 없음 |
| `custom_components/siot_agent/strings.json`, `translations/{en,ko}.json` | 설정 화면 문구 | HA 번역 파일 |

## 실행 방법 (설치)

1. 컴포넌트 복사 + HA 재시작 ([`../deploy/install_siot_agent.sh`](../deploy/install_siot_agent.sh), `~/home-iot` 를 바꾸므로 사람 승인 후 실행):
   ```bash
   bash deploy/install_siot_agent.sh
   ```
   이 스크립트는 `ha/custom_components/siot_agent` 를 `~/home-iot/homeassistant/custom_components/siot_agent` 로 지우고 다시 복사한 뒤 `__pycache__` 를 지우고 `sudo docker restart homeassistant` 를 실행한다.
2. 통합 추가와 파이프라인 설정 ([`../deploy/ha_setup_agent.py`](../deploy/ha_setup_agent.py)):
   ```bash
   .venv/bin/python -m deploy.ha_setup_agent [--pipeline 이름] [--url http://127.0.0.1:8300]
   ```
   이 스크립트는 HA UI 대신 HA API 를 쓴다. REST config flow 로 'SIOT Agent' 항목을 만들고(이미 있으면 건너뜀), WebSocket `assist_pipeline/pipeline/list` 로 고른 파이프라인(기본은 선호 파이프라인)의 기존 값을 그대로 두고 `conversation_engine`(이름에 siot 가 든 conversation 엔티티), `conversation_language="ko"`, `prefer_local_intents=False` 만 바꿔 `assist_pipeline/pipeline/update` 한다. 여러 번 실행해도 결과가 같다.
   - 수동으로 하려면 HA 설정 > 기기 및 서비스 > 통합 추가 'SIOT Agent' 를 고른다.
   - `prefer_local_intents` 를 끄는 이유(Agent.md §2 결정 5): 모든 요청이 우리 Router 를 지나야 경로별 통계를 낼 수 있기 때문이다. P1(LOCAL_DIRECT)도 HA 내장 의도 대신 Router 가 직접 구현한다.

## 검증 상태

- 모든 파일 docstring 기준 **검증됨 (2026-11-06)**: 루빅파이 HA 2026.9.4 에 설치, `conversation/process` 와 음성 파이프라인 end-to-end 동작 확인(Agent.md §6.3).
- `continue_conversation` 으로 다시 듣는 흐름은 2026-11-10 음성 단말 실측에서 확인됐다("불 꺼줘" → "모두 끌까요?" → "꺼줘" 실행, [`../voice_terminal/README.md`](../voice_terminal/README.md)).
- 이 폴더 전용 단위 테스트는 없다(`tests/` 에 siot_agent 를 참조하는 파일이 없다). 검증은 실제 HA 설치로 했다.
- Router 서버는 systemd `siot-router` 로 상시 실행된다(Agent.md §11).
