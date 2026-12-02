"""확인 질문 뒤 이어지는 발화 처리 — 보류 동작이 있으면 답에 따라 실행할 RouteOutput / 취소 / 새 요청으로 가른다.

상태: 검증됨 — tests/test_dialog.py
Assistant 가 라우팅 전에 부른다. 보류 동작은 꺼내는 순간 지운다 → '새 요청'이면 보류 동작은 버려지고 평소대로 처리.
긍정(또는 일부 선택)이면 보류 동작을 control 로 바꿔 돌려준다 — 실행 전에 검증기를 다시 거친다(Assistant).
"""
from __future__ import annotations

from dataclasses import dataclass

from router.core.catalog import Catalog
from router.core.types import PathId, Request
from router.dialog.pending import PendingStore
from router.dialog.reply import classify
from router.nlu.lexicon import Lexicon, find_keys
from router.schemas import Action, Handoff, Intent, RouteOutput

MSG_CANCELLED = "알겠어요, 그대로 둘게요."


@dataclass(frozen=True)
class FollowUp:
    output: RouteOutput | None
    path: PathId | None
    context: str | None = None  # 질문만 했던 경우: 앞 요청·질문·대답을 묶은 문장 → Assistant 가 P5 로 보낸다
    cancelled: bool = False
    save_text: str | None = None  # 긍정이면 이 발화로 캐시에 저장 (모르는 동사 확인, router/app.py)


class FollowUpHandler:
    def __init__(self, store: PendingStore, lex: Lexicon, catalog: Catalog):
        self.store, self._lex, self._catalog = store, lex, catalog

    def ask(self, conv_id: str | None, actions: list[Action], path: PathId, save_text: str | None = None,
            question: str | None = None, asked: str | None = None) -> None:
        if conv_id:
            verbs = {a.service.split(".", 1)[-1] for a in actions}
            action = verbs.pop() if len(verbs) == 1 and next(iter(verbs)) in self._lex.actions else None
            self.store.put(conv_id, actions, path, action, save_text, question, asked)

    def ask_question(self, conv_id: str | None, asked: str, question: str, path: PathId | None) -> None:
        """동작 없이 질문만 한 답("블라인드를 열까요, 닫을까요?", 2026-12-02). Router 는 대화 이력을 두지 않으므로
        다음 대답("닫아줘")만으로는 무엇을 닫을지 모른다 → 질문과 그 앞 발화를 들고 있다가 대답과 묶는다."""
        if conv_id:
            self.store.put(conv_id, [], path, question=question, asked=asked)

    def resolve(self, req: Request, text: str) -> FollowUp | None:
        p = self.store.pop(req.conversation_id) if req.conversation_id else None
        if p is None:
            return None
        r = classify(text, p, self._lex, self._catalog)
        if r.kind == "no":
            return FollowUp(None, p.path, cancelled=True)
        if p.question and not p.actions:  # 질문만 했던 경우: 긍정·다른 말 모두 맥락과 묶어 P5 로
            return self._with_context(p, req)
        if r.kind == "yes":
            whole = len(r.actions) == len(p.actions)  # 보류 동작 중 일부만 고른 답이면 저장하지 않는다
            return FollowUp(RouteOutput(handoff=Handoff.NONE, intent=Intent.CONTROL, actions=list(r.actions)), p.path,
                            save_text=p.save_text if whole else None)
        if p.question and not find_keys(text, self._lex.kinds):
            # "커튼을 열까요?" → "닫아": 장치 없이 다른 동작으로 답하면 새 요청 "닫아"로는 무엇을 닫을지 몰라 다시 물었다 (12/02 r1)
            return self._with_context(p, req)
        return None  # 장치를 직접 말한 대답("아니 거실 불 꺼줘")은 새 요청

    @staticmethod
    def _with_context(p, req: Request) -> FollowUp:
        return FollowUp(None, p.path, context=f"(앞에서 사용자가 \"{p.asked}\"라고 말했고, 비서가 \"{p.question}\"라고 되물었다. "
                                              f"아래는 그 질문에 대한 사용자의 대답이다.)\n{req.text}")
