# router/dialog/ — 확인 질문(clarify) 뒤의 보류 동작과 사용자 답 처리

## 하는 일
경로가 "침실 불, 거실 불이 켜져 있어요. 모두 끌까요?"처럼 되물으면(`intent=clarify`), 그 질문의 동작은 실행하지 않고 대화(`conversation_id`)별 **보류 동작**으로 30초 동안 저장한다(Agent.md §6.5).
다음 발화가 오면 `Assistant`가 라우팅 **전에** 이 폴더를 불러, 답이 긍정·부정·일부 선택·새 요청 중 무엇인지 판정한다.
긍정이면 보류 동작을 `control` 출력으로 바꿔 검증기부터 다시 통과시키고, 부정이면 취소 안내를 하고, 새 요청이면 보류 동작을 버리고 평소대로 처리한다.

## 동작 원리
**저장** (`FollowUpHandler.ask`, `Assistant._finish`가 clarify일 때 부름)
1. `conversation_id`가 없으면 아무것도 저장하지 않는다.
2. 보류 동작들의 서비스 뒷부분(`turn_off` 등)을 집합으로 모은다. 종류가 하나뿐이고 어휘 사전의 `actions` 키에 있으면 그 키를 `action`으로, 아니면 `None`으로 둔다.
3. `PendingStore.put`이 `Pending(actions 튜플, path, action, expires=monotonic()+30초)`를 대화 ID 키로 저장한다(같은 대화의 이전 값은 덮어씀).

**판정** (`FollowUpHandler.resolve` → `reply.classify`)
1. `PendingStore.pop(conversation_id)`: 꺼내는 순간 지운다. 만료됐으면 `None`. 답이 무엇이든 보류 동작은 한 번만 쓰인다.
2. `classify(text, pending, lexicon, catalog)`가 아래 순서로 본다. 먼저 맞는 것에서 멈춘다.
   1. **부정**: `confirm_no`(아니, 아냐, 됐어, 괜찮아, 취소, 그냥 둬, 놔둬, 하지 마, 하지마, 말고) → `no`.
      부정을 가장 먼저 보는 이유는 '아니 괜찮아'의 '괜찮아'를 긍정으로 읽지 않기 위해서다.
   2. **일부 선택**: 발화에서 위치(`find_keys(text, lex.areas)`)와 종류(`lex.kinds`)를 찾는다. 하나라도 있으면, 보류 동작 중 장치의 위치가 찾은 위치에 들고(위치를 말했을 때) 종류가 찾은 종류에 드는(종류를 말했을 때) 것만 고른다. 고른 개수가 **1개 이상이고 전체보다 적을 때만** `yes`(고른 것만)로 본다. 전부 또는 0개면 이 단계는 넘어간다.
   3. **긍정**: `confirm_yes`(응, 어, 네, 예, 다, 그래, 좋아, 해줘, 부탁해, 전부, 모두, 맞아, 오케이, 둘 다 …) → `yes`(전부).
   4. **같은 동사**: `pending.action`이 있고 발화에서 찾은 동작 키가 정확히 `[pending.action]`이면(예: "꺼줘") → `yes`(전부).
   5. 그 밖 → `other`(새 요청).
3. 표현 매칭 규칙 (`_says`):
   - 두 글자 이상 표현은 `contains_any`로 찾는다. 발화와 표현 모두 공백을 없앤(`compact`) 뒤 부분 문자열로 본다.
   - 한 글자 표현(응·어·네·예·다)은 `?!.,~`를 지운 뒤 **띄어쓰기 단위 토큰이 정확히 같을 때만** 인정한다(`has_token`). '거실에서네' 같은 데서 '네'가 잡히지 않게 하려는 것이다.
4. 결과 변환:
   - `no` → `FollowUp(None, path, cancelled=True)` → `Assistant`가 "알겠어요, 그대로 둘게요."(`MSG_CANCELLED`)로 답한다.
   - `yes` → `FollowUp(RouteOutput(handoff=none, intent=control, actions=고른 동작), path)` → `Assistant._finish(..., confirmed=True)`가 검증기를 다시 거친 뒤 실행한다. `confirmed=True`라 위험 동작 확인을 또 묻지 않는다.
   - `other` → `None` → 보류 동작은 이미 지워졌고, 이번 발화는 정규화 후 라우팅부터 평소대로 처리된다.

clarify는 어떤 경로에서 왔든 실행기로 직접 가지 않는다. 예전에는 clarify 출력의 보류 동작을 실행기가 그대로 실행하던 버그가 있었고, 지금은 `Assistant`가 막는다(Agent.md §6.5 "수정").

## 파일
| 파일 | 역할 | 구현 방식 |
|---|---|---|
| `pending.py` | `PendingStore`, `Pending`, `TTL_S = 30.0` | 프로세스 메모리 dict. 시계는 기본 `time.monotonic`이고 테스트에서 주입할 수 있다. Router가 재시작하면 사라지지만 30초짜리라 문제없다고 본다. TTL 30초는 가안이다. |
| `reply.py` | `classify`, `Reply(kind, actions)` | 위 "판정" 2–3번. 표현 목록은 `config/lexicon_ko.yaml`의 `confirm_yes`/`confirm_no`. |
| `followup.py` | `FollowUpHandler`, `FollowUp`, `MSG_CANCELLED` | 위 "저장"과 "판정" 1·4번. |
| `__init__.py` | 패키지 설명 | 코드 없음. |

## 검증 상태
- 전 파일: 검증됨 — `tests/test_dialog.py` 9개(모호하면 묻고 실행하지 않음, 긍정이면 전부 실행, 부정이면 취소, "침실만"이면 그 위치만, 다른 발화면 보류 동작 버리고 평소 처리, 대화별 분리, 만료, 어느 경로의 clarify도 직접 실행 안 됨, 한 글자 표현은 토큰 단위).
- 질문 뒤 마이크 자동 재개는 2026-11-10 실제 목소리로 확인했다("불 꺼줘" → "모두 끌까요?" → 웨이크워드 없이 "꺼줘" → 실행). Router는 `continue_conversation=true`를 HA에 넘긴다.

## 질문 맥락 잇기 (2026-12-02)

Router 는 대화 이력을 두지 않는다. 그래서 되물은 뒤의 대답("닫아")만으로는 무엇을 할지 모르는 경우가 있었다. 두 경우에 질문과 그 앞 사용자 발화를 함께 보류해 두고, 대답과 묶어 P5 로 보낸다.

- **동작 없이 질문만 한 답**("블라인드를 열까요, 닫을까요?"): 모델이 `intent=clarify` 를 빠뜨리면(3회 중 1회) 이어 듣기가 꺼져 단말이 대답을 듣지 않았다. 이제 동작이 없고 "?"로 끝나는 답이면 이어 듣기를 켜고(`router/app.py` `ask_back`) 질문을 보류한다(`FollowUpHandler.ask_question`). 다음 대답이 부정이면 취소하고, 그 밖의 대답은 모두 맥락과 묶어 P5 로 보낸다.
- **동작이 있는 되묻기에 장치 없이 다른 동작으로 답함**("커튼을 열까요?" → "닫아"): 전에는 새 요청 "닫아"로 처리돼 P2 가 "모두 닫을까요?"로 다시 물었다. 이제 긍정·부정·일부 선택이 아니고 장치 단어도 없으면 맥락과 묶어 P5 로 보낸다. 장치를 말한 대답("아니 거실 불 꺼줘")은 지금처럼 새 요청이다.
- 묶은 문장: `(앞에서 사용자가 "…"라고 말했고, 비서가 "…"라고 되물었다. 아래는 그 질문에 대한 사용자의 대답이다.)` + 줄바꿈 + 대답. 민감 질문 거르기(guard)는 그대로 거치고, 캐시에는 저장하지 않는다.
- 검증: tests/test_cache.py (`test_question_without_clarify_keeps_listening`, `test_answer_to_question_goes_to_p5_with_context`, `test_counter_answer_to_clarify_uses_context`), eval/corner/devices.yaml d57–d59, 실제 클라우드 8문항 중 7개 통과·1개 눈으로 확인 (eval/results/corner_qfollow_20261202_0808.json).
