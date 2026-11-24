# router/llm — LLM 백엔드 어댑터 (로컬 llama.cpp, 클라우드 OpenRouter, 테스트용 가짜)

## 하는 일
이 폴더는 모델 경로(P3·P4·P5)가 언어 모델을 부르는 방법을 한 가지 인터페이스로 감싼다. 모든 백엔드는 `chat_json(messages, schema) -> str` 하나만 제공한다. OpenAI 형식의 메시지 목록을 받아 모델이 낸 **원문 텍스트**를 돌려주고, `schema`(JSON 스키마)를 주면 그 모양으로 출력을 강제한다.
원문을 `RouteOutput`으로 파싱하고 실행 가능 여부를 판정하는 일은 여기서 하지 않는다. 그 일은 [router/common/llm_gate.py](../common/llm_gate.py)가 한다. 런타임 교체(llama.cpp CPU → Genie NPU → 가중치 편집 모델)는 이 인터페이스 뒤에서만 일어나도록 설계되어 있다.

## 동작 원리

### 공통 인터페이스 — `LocalLLM` (base.py)
`typing.Protocol`로 `name: str`과 `chat_json(messages: list[dict], schema: dict | None = None) -> str`만 정의한다. 상속이 필요 없으며, 이 두 속성만 있으면 어떤 객체든 경로에 꽂을 수 있다. 이름은 Local이지만 OpenRouter 백엔드도 같은 모양을 따른다.

### 1. llama.cpp 로컬 모델 — `LlamaCppLLM` (llama_cpp.py)
1. 생성 시 `llama_cpp.Llama`로 GGUF 파일을 연다. 기본값은 `n_ctx=4096`, `n_gpu_layers=0`(루빅파이 CPU; 5090 서버에서는 `-1`로 전부 GPU), `seed=0`, `max_tokens=384`이다. `llama_cpp` 임포트는 생성자 안에서 하므로, 이 클래스를 쓰지 않으면 라이브러리가 없어도 된다. `name`은 `"llama.cpp:<파일 이름>"`이다.
2. `chat_json`은 `create_chat_completion`을 `temperature=0.0`, `top_p=1.0`으로 부른다. 같은 입력이면 같은 출력이 나오는 결정적 디코딩이다(평가 재현성).
3. `schema`가 있으면 `response_format={"type": "json_object", "schema": schema}`를 넘긴다. llama-cpp-python은 이 JSON 스키마를 llama.cpp 문법(GBNF)으로 변환한다. 토큰을 하나씩 고를 때 문법상 다음에 올 수 없는 토큰을 후보에서 제외하므로, 출력은 스키마에 맞는 JSON이 된다. 예를 들어 `entity_id`가 enum이면 enum 문자열 중 하나만 쓸 수 있다. 이 변환·마스킹은 라이브러리 내부 동작이며 이 저장소 코드에는 없다. 스키마를 이 집의 enum으로 단순하게 만드는 이유는 [router/common/llm_schema.py](../common/llm_schema.py)에 적혀 있다(`RouteOutput` 원본 스키마의 정규식 `\.`은 변환이 안 되고, speech 최대 길이는 문법을 폭증시킨다).
4. 돌려주는 값은 `out["choices"][0]["message"]["content"] or ""`이다.

### 2. OpenRouter 클라우드 모델 — `OpenRouterLLM` (openrouter.py)
1. 생성 시 `api_key`와 `model`이 둘 다 있어야 한다. 없으면 `CloudError("OPENROUTER_API_KEY / OPENROUTER_MODEL 이 설정되지 않음 (.env)")`이다. 모델 이름은 설정값으로만 받아 코드가 특정 모델에 묶이지 않는다(Agent.md 결정 17: 현재 `openai/gpt-6-luna`, 추론 강도 low). URL은 `<base_url>/chat/completions`(기본 `https://openrouter.ai/api/v1`)이다.
2. `chat_json`은 OpenAI 호환 요청 본문을 만든다.
   ```json
   {"model": "<모델>", "messages": [...], "temperature": 0, "max_tokens": 1500,
    "usage": {"include": true},
    "response_format": {"type": "json_schema",
                        "json_schema": {"name": "route_output", "strict": true, "schema": {...}}},
    "reasoning": {"effort": "low"}}
   ```
   `response_format`은 schema가 있을 때만, `reasoning`은 `reasoning_effort`를 줬을 때만 들어간다. `extra`로 본문에 옵션을 더할 수 있다(예: P5 웹 모드 `{"plugins": [{"id": "web"}]}`). strict 구조화 출력의 지원 여부는 모델마다 다르다.
   `max_tokens` 기본값이 1500인 이유는, 이 값이 보이지 않는 추론 토큰까지 포함하기 때문이다. gpt-6-luna 검증에서 400으로 두었더니 JSON이 잘렸다(2026-11-06). 쓴 만큼만 과금된다.
3. 이미지(VLM, P4)는 메시지 content를 목록으로 만들어 `{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,..."}}`로 넣는다. data URL은 router/vision/image.py가 마스킹된 JPEG를 base64로 인코딩해 만든다.
4. 헤더는 `Authorization: Bearer <키>`, `Content-Type: application/json`, `X-Title: SIOT`이다. 전송 함수 `post(url, headers, body) -> dict`는 기본이 접속을 열어 두고 재사용하는 `KeepAlive`(`http.client`, `timeout` 기본 30초)이며 테스트에서 가짜 전송으로 바꿔 끼운다. P4·P5 가 같은 접속 하나를 쓰고, 서버가 쉬던 접속을 닫았으면 새로 접속해 한 번 다시 보낸다. `warm()` 은 접속을 미리 연다 — Router `POST /warm`(음성 단말이 말 시작에서 보냄)이 부른다 (2026-11-23, 접속 약 0.11초가 말하는 동안 끝남). HTTP 오류는 `CloudError("OpenRouter HTTP <코드>: <본문 앞 200바이트>")`, 연결 실패·타임아웃은 `CloudError("OpenRouter 연결 실패: …")`이다.
5. 응답에서 `usage`(토큰 수·비용, `usage.include`로 요청)를 `last_usage`에, `choices[0].message.content`를 `last_raw`에 저장한 뒤 원문을 돌려준다. `choices`가 없는 응답이면 `CloudError("OpenRouter 응답 형식 오류: …")`이다. `last_raw`/`last_usage`는 eval/cloud/structured_check.py가 검증·기록에 쓴다.
6. 사용처는 P4(router/paths/p4_cloud_privacy/factory.py)와 P5(router/paths/p5_cloud_direct/factory.py)이다. P5는 `CloudError`를 `PathRejected("클라우드 LLM 실패: …")`로 바꾼다.

### 3. 가짜 모델 — `ScriptedLLM` (scripted.py)
테스트와 평가 파이프라인 점검용이다. `replies = {발화에 포함된 문자열: 돌려줄 원문}`을 받는다.
1. 받은 messages를 `calls`에 기록한다(테스트가 프롬프트 내용을 검사할 수 있게).
2. 마지막 메시지 content를 꺼낸다. content가 `[텍스트, 이미지]` 목록(VLM 형식)이면 `type == "text"` 부분만 이어 붙인다.
3. `"[사용자 발화]"` 뒤쪽만 잘라 그 안에 키가 들어 있는 첫 항목의 값을 돌려주고, 없으면 `default`(기본 `"{}"`)를 돌려준다. 컨텍스트(장치 목록)에 든 단어에 잘못 반응하지 않도록 발화 부분만 본다.
4. `schema`는 받기만 하고 무시한다.

예: `ScriptedLLM({"창문": '{"handoff":"none","intent":"answer","speech":"열려 있어요."}'})`에 `[사용자 발화]\n창문 닫았어?`가 오면 그 JSON을 돌려준다.

## 파일
| 파일 | 역할 | 구현 방식 |
|---|---|---|
| [base.py](base.py) | `LocalLLM` 인터페이스 | `typing.Protocol` (`name`, `chat_json`) |
| [llama_cpp.py](llama_cpp.py) | 로컬 GGUF 모델 | llama-cpp-python `create_chat_completion`, 온도 0, `response_format` json_object+schema → 문법 강제 |
| [openrouter.py](openrouter.py) | 클라우드 LLM/VLM | OpenAI 호환 POST, `json_schema` strict, data URL 이미지, usage 기록, 오류는 `CloudError` |
| [scripted.py](scripted.py) | 가짜 모델 | 발화 부분 문자열 → 미리 정한 원문, 호출 기록 |

## 검증 상태
- `LlamaCppLLM`: docstring에 따르면 루빅파이(CPU)와 5090 서버(CPU)에서 P3 기준선을 실행해 확인했다(eval/p3/run.py, 결과는 [eval/p3/BASELINE.md](../../eval/p3/BASELINE.md)). 단위 테스트는 없다(큰 모델을 불러야 하므로).
- `OpenRouterLLM`: [tests/test_p4_cloud_privacy.py](../../tests/test_p4_cloud_privacy.py)의 `test_openrouter_request_format`(URL, Bearer 헤더, model·messages 전달, `strict: true`)과 `test_openrouter_errors`(키 없음, 응답 형식 오류)를 가짜 전송으로 확인한다. 실제 호출 검증은 eval/cloud/structured_check.py가 한다.
- `ScriptedLLM`: tests/test_p3_local_llm.py, tests/test_p4_cloud_privacy.py, tests/test_p5_cloud_direct.py, tests/test_cascade.py, tests/test_p3_eval.py에서 쓰인다.
- 단위 테스트는 실제 키를 읽지 않는다(tests/conftest.py `_isolated_env`가 OpenRouter 환경 변수를 지운다).
