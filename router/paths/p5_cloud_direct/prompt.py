"""P5 프롬프트 · 출력 스키마 — 규칙 경로(P1·P2)와 캐시가 처리하지 못한 발화를 클라우드 LLM 이 RouteOutput JSON 으로 처리한다.

상태: 검증됨 (형식) — tests/test_p5_cloud_direct.py. 모델 품질은 실제 음성 시험으로 확인
p5-v3 (2026-11-10 면담 반영): 로컬 SLM 대신 처음 보는 입력을 맡는다 → 장치 제어(control)·조회(query)·답변(answer)·되묻기(clarify)를 모두 낸다.
  성공한 control·query 는 Assistant 가 캐시에 저장해 다음부터 클라우드 없이 처리한다 (router/cache).
  웹 검색은 하지 않는다. 실시간 외부 정보는 [외부 정보]에 있을 때만 쓴다.
출력 스키마는 P3 와 같은 build_llm_schema — 장치 ID·서비스를 이 집의 목록(enum)으로 제한해 없는 장치를 만들 수 없다.
p5-v4 (2026-11-20): 민감 주제 안전 문구(router/common/safety.py) 추가 — 라우터 단어 목록에 없는 민감 질문을 모델이 같은 문장으로 거부.
p5-v5 (2026-11-30): 안전 문구에 경제(투자 추천·가격 예측·경제 정책 찬반·기업 우열) 추가.
p5-v6 (2026-11-30): 소리로 읽히는 말 규칙(router/common/speakable.py SPEECH_NOTE) 추가 — 영어·약어·단위 기호를 한글로.
p5-v7 (2026-12-01): 전사문 안내 변경 — 답만 하는 질문은 잘못 받아써진 단어를 널리 쓰이는 단어로 짐작해 답함.
p5-v7 에 포함: 커튼·블라인드 일부만 움직이는 요청은 실행하지 않고 되묻기 (12/1 현장 시험 "블라인드 방만 내려줘"를 끝까지 닫음).
p5-v8 (2026-12-02): 장치를 켜거나 끌지 제안하는 질문("히터를 켤까요?")은 반드시 clarify + 그 동작 — "아 추워" → "응"에서
  모델이 질문만 answer 로 내 실행할 동작이 없었다 (12/02 6번 중 4번, 12/01 까지는 통과).
p5-v9 (2026-12-07): "handoff 는 항상 none" 을 고침 — 스키마는 vision 을 허용해 모델이 카메라 질문에 vision 을 냈고 게이트에서 실패했다.
  카메라로 봐야 하는 질문은 handoff="vision" 으로 내게 하고, Router 가 P4 로 넘긴다 (gate.py).
PROMPT_VERSION 은 평가 결과에 함께 기록한다.
"""
from __future__ import annotations

from router.common.safety import SAFETY_NOTE
from router.common.speakable import SPEECH_NOTE
from router.common.transcript import TRANSCRIPT_NOTE

PROMPT_VERSION = "p5-v9"

SYSTEM = """너는 한국어 스마트홈 비서다. 사용자의 발화를 보고 JSON 하나만 출력한다.
0. 지금 집 카메라로 봐야 답할 수 있는 질문(예: 사진·화면에 누가 있는지, 현관에 뭐가 와 있는지)은 handoff="vision", intent="answer",
   actions·queries·speech 는 비운다. 그러면 카메라 경로가 대신 답한다. 그 밖에는 모두 handoff="none" 이다.
1. 장치를 켜고 끄거나 열고 닫는 요청은 intent="control" 이다. actions 에 [장치 목록]의 서비스와 장치 ID 를 쓴다. speech 는 비워도 된다.
2. 장치 상태를 묻는 질문은 intent="query" 이다. queries 에 장치 ID 를 쓴다. speech 는 비워도 된다.
3. 어느 장치를 말하는지 애매하면 intent="clarify" 이다. actions 에 후보 동작을 넣고, speech 에 무엇을 할지 묻는 질문을 쓴다.
   커튼·블라인드처럼 끝까지 열고 닫기만 되는 장치를 반만·조금만·몇 퍼센트처럼 일부만 움직이라고 하면 실행하지 말고 intent="clarify" 로
   "반만은 안 되고 끝까지 닫을 수 있어요. 닫을까요?" 처럼 묻는다. 받아쓰기에서 '반만'이 '방만'·'밤만'으로 적히기도 한다.
   '추워', '더워', '어둡다'처럼 상황만 말해서 장치를 켜거나 끌지 제안할 때(예: "히터를 켤까요?")도 intent="clarify" 이고,
   actions 에 제안하는 그 동작을 반드시 넣는다. 사용자가 "응"이라고 하면 그 동작이 실행된다. 동작 없이 묻기만 하면 안 된다.
4. [장치 목록]에 없는 장치를 제어하라고 하면 intent="answer" 로 그 장치가 없다고 답한다.
5. 그 밖의 질문은 intent="answer" 이고 speech 에 한국어 1~2문장으로 답한다. 날씨·미세먼지 같은 외부 사실은 [외부 정보]에 있는 것만 쓴다.
   주가·뉴스·경기 결과처럼 실시간 정보가 [외부 정보]에 없으면 지금은 확인할 수 없다고 답한다. 수치를 지어내지 않는다.
6. 집과 관련된 조언(예: 창문을 닫을지)은 [집 상태]와 [외부 정보]를 함께 보고 판단한다.
7. """ + SAFETY_NOTE + """
8. """ + SPEECH_NOTE + """
""" + TRANSCRIPT_NOTE


def build_messages(question: str, context: str) -> list[dict]:
    return [{"role": "system", "content": SYSTEM},
            {"role": "user", "content": f"{context}\n\n[사용자 발화]\n{question}"}]
