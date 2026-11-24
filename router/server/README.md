# router/server/ — Router HTTP 서버 (HA `siot_agent`가 발화를 보내고 답변 문장을 받는 입구)

> **2026-11-10 변경**: "느린 요청" 판정이 경로가 아니라 단계 기준으로 바뀌었다. `/status`의 `slow`는 `P4.run` 또는 P5의 `p5.llm`(클라우드 LLM 호출) 단계가 시작될 때 켜진다 (`Trace(on_start=…)` → `Assistant.on_stage_start`). 그래서 P5가 모델을 부르지 않고 바로 답하는 질문(뉴스·환율 등 "확인할 수 없어요")과 캐시 적중에는 "잠시만 기다려주세요"가 나오지 않는다.

## 하는 일
HA 커스텀 대화 에이전트 `siot_agent`가 받아 적은 문장을 `POST /conversation`으로 보내면, 이 서버가 `Assistant.handle`에 넘기고 답변 문장을 JSON으로 돌려준다(Agent.md §6.3, §6.4).
그 밖에 연결 확인용 `GET /health`, 클라우드 접속을 미리 여는 `POST /warm`(2026-11-23, 음성 단말이 HA VAD 의 말 시작에서 보냄)과, 지금 요청이 느린 경로(P3·P4·P5)에 들어갔는지 알려 주는 `GET /status`가 있다. 음성 단말은 `/status`를 보고 "잠시만 기다려주세요"를 먼저 말할지 정한다.
기본으로 `127.0.0.1:8300`에만 열린다. 인증이 없으므로 집 밖·LAN에 열지 않고, HA 컨테이너가 host 네트워크라 localhost로 닿는다.

## 동작 원리
`create_app(assistant)`가 FastAPI 앱을 만들고, 앱 안에 `threading.Lock()` 하나와 상태 dict `status = {"seq": 0, "busy": False, "slow": False, "path": None}`를 둔다.

1. **경로 시작 알림 연결**: `assistant.on_path_start`에 함수를 꽂는다. `Assistant`가 경로를 시작할 때마다 `status["path"]`를 그 경로 값으로 바꾸고, 경로가 `SLOW_PATHS = {P3, P4, P5}`에 들면 `status["slow"]`를 `True`로 만든다. 한 번 `True`가 되면 그 요청 안에서는 다시 `False`가 되지 않는다(OR 누적).
2. **`POST /conversation`**:
   1. 본문을 `ConversationIn`으로 검증한다. `text`는 1–500자여야 하며, 빈 문자열이면 FastAPI가 422로 거절한다.
   2. `Request(text, conversation_id, device_id)`를 만든다(`language`는 받지만 Request에 넣지 않는다).
   3. 잠금을 잡는다 → 요청을 **한 번에 하나씩** 처리한다. `Assistant`가 동기 코드(HA REST 호출)라 FastAPI 스레드풀에서 돌고, 집 하나에 요청이 겹칠 일이 드물며 장치 상태 경합을 피하려는 선택이다.
   4. 잠금 안에서 `status`를 `seq+1, busy=True, slow=False, path=None`으로 초기화하고 `assistant.handle(req)`를 부른다. 끝나면(예외여도) `busy=False`.
   5. 예외가 나면 `log.exception`으로 남기고 `ConversationOut(speech=MSG_ERROR("죄송해요, 처리 중에 문제가 생겼어요."), ok=False, error="타입: 메시지")`를 HTTP 200으로 돌려준다. 예외 자체는 `Assistant.handle`이 이미 요청 로그에 남겼다.
   6. 정상이면 `speech`, `continue_conversation`, `ok`, `path`(문자열 또는 null), `error`를 돌려준다. 경로가 모두 거절한 경우도 거절 문장과 `ok=false`로 정상 응답한다.
3. **`GET /status`**: `status` dict의 복사본을 돌려준다. 요청은 한 번에 하나라 "지금 요청"도 하나뿐이다. 단말은 `seq`가 자기 요청을 보낸 뒤의 값인지 보고 자기 요청의 상태인지 가린다.
4. **`GET /health`**: `{"ok": true}`.

```
siot_agent ──POST /conversation {text, conversation_id, device_id, language}──▶ lock ─▶ Assistant.handle
            ◀── {speech, continue_conversation, ok, path, error} ──────────────────────┘
voice_terminal ──GET /status──▶ {seq, busy, slow, path}   (slow=true면 대기 안내 재생)
```

## 파일
| 파일 | 역할 | 구현 방식 |
|---|---|---|
| `app.py` | `create_app(assistant)`, `SLOW_PATHS` | 위 1–4번. 상태는 클로저 안의 dict이고 별도 저장소는 없다. |
| `schemas.py` | `ConversationIn`, `ConversationOut` | pydantic. 요청: `text`(1–500자), `conversation_id`, `device_id`(위성 기기 → 방 추정용), `language`(기본 `"ko"`). 응답: `speech`, `continue_conversation`(기본 false, 마이크를 다시 열지), 디버깅용 `ok`·`path`·`error`. |
| `__main__.py` | 서버 실행 | `python -m router.server [--host 127.0.0.1 --port 8300]`. `build_assistant()`로 조립한 뒤 `uvicorn.run(create_app(...))`. 운영은 `deploy/siot-router.service`. |
| `__init__.py` | 패키지 설명 | 코드 없음. |

## 검증 상태
- `app.py`, `schemas.py`: 검증됨 — `tests/test_server.py` 7개(health, 캐스케이드 후 실행, 거절돼도 문장 반환, 예외 시 고정 문구, 빈 text 거절, 로컬 경로는 slow=false, 클라우드 경로는 slow=true).
- `__main__.py`: 검증됨 — 2026-11-06 루빅파이(`deploy/siot-router.service`).
