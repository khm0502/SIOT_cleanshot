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
from router.nlu.lexicon import Lexicon
from router.schemas import Action, Handoff, Intent, RouteOutput

MSG_CANCELLED = "알겠어요, 그대로 둘게요."


@dataclass(frozen=True)
class FollowUp:
    output: RouteOutput | None
    path: PathId | None
    cancelled: bool = False
    save_text: str | None = None  # 긍정이면 이 발화로 캐시에 저장 (모르는 동사 확인, router/app.py)


class FollowUpHandler:
    def __init__(self, store: PendingStore, lex: Lexicon, catalog: Catalog):
        self.store, self._lex, self._catalog = store, lex, catalog

    def ask(self, conv_id: str | None, actions: list[Action], path: PathId, save_text: str | None = None) -> None:
        if conv_id:
            verbs = {a.service.split(".", 1)[-1] for a in actions}
            action = verbs.pop() if len(verbs) == 1 and next(iter(verbs)) in self._lex.actions else None
            self.store.put(conv_id, actions, path, action, save_text)

    def resolve(self, req: Request, text: str) -> FollowUp | None:
        p = self.store.pop(req.conversation_id) if req.conversation_id else None
        if p is None:
            return None
        r = classify(text, p, self._lex, self._catalog)
        if r.kind == "no":
            return FollowUp(None, p.path, cancelled=True)
        if r.kind == "yes":
            whole = len(r.actions) == len(p.actions)  # 보류 동작 중 일부만 고른 답이면 저장하지 않는다
            return FollowUp(RouteOutput(handoff=Handoff.NONE, intent=Intent.CONTROL, actions=list(r.actions)), p.path,
                            save_text=p.save_text if whole else None)
        return None
