"""Assistant — 요청 하나를 처리하는 전체 흐름.

상태: 검증됨 — tests/test_p1_local_direct.py, tests/test_live_ha.py, tests/test_cascade.py (경로 이어 시도)
흐름: 정규화 → (보류 동작이 있으면 답 처리, router/dialog) → 라우팅(시도할 경로 순서) → [경로별 처리: 거절되면 다음 경로] → 검증 → 실행 → 응답
확인 질문(intent=clarify, 또는 검증기가 확인 필요라고 본 동작)은 실행하지 않고 보류 동작으로 저장한 뒤 질문을 돌려준다(continue_conversation).
경로별 처리만 경로마다 다르고 나머지는 공통. 모든 요청은 성공·실패·예외와 관계없이 요청 로그에 남는다(router/core/request_log.py). 경로 추가는 bootstrap 의 paths 에 DataPath 를 넣는다.
"""
from __future__ import annotations

from typing import Callable

from router.common.executor import Executor
from router.common.responder import MSG_CONFIRM, MSG_INVALID, MSG_NO_PATH, MSG_REJECTED, Responder
from router.common.validator import Validator
from router.core.errors import PathRejected
from router.core.request_log import RequestLogger
from router.core.trace import Trace
from router.core.types import PathId, Request, Response, Utterance
from router.dialog.followup import MSG_CANCELLED, FollowUpHandler
from router.nlu.normalize import normalize
from router.paths.base import DataPath
from router.routing.base import Router
from router.schemas import Handoff, Intent, RouteOutput


class Assistant:
    def __init__(self, router: Router, paths: dict[PathId, DataPath], validator: Validator,
                 executor: Executor, responder: Responder, logger: RequestLogger | None = None,
                 followup: FollowUpHandler | None = None):
        self._logger = logger
        self._router = router
        self._paths = paths
        self._validator = validator
        self._executor = executor
        self._responder = responder
        self._followup = followup
        self.on_path_start: Callable[[PathId], None] | None = None  # 경로를 시작할 때 알림 (서버의 /status, 음성 단말의 대기 안내용)

    def handle(self, request: Request) -> Response:
        res, exc = None, None
        try:
            res = self._handle(request)
            return res
        except Exception as e:
            exc = e
            raise
        finally:
            if self._logger:
                self._logger.write(request, res, exc)

    def _handle(self, request: Request) -> Response:
        trace = Trace()
        with trace.stage("normalize"):
            utt = Utterance(request, normalize(request.text))
        if self._followup:
            with trace.stage("followup"):
                fu = self._followup.resolve(request, utt.text)
            if fu and fu.cancelled:
                return Response(MSG_CANCELLED, ok=True, path=fu.path, trace=trace)
            if fu:
                return self._finish(fu.output, fu.path, request, trace, confirmed=True)

        with trace.stage("route"):
            candidates = [p for p in self._router.route(utt) if p in self._paths]
        if not candidates:
            return Response(MSG_NO_PATH, ok=False, error="경로를 정하지 못함", trace=trace)

        rejected: list[str] = []
        for path_id in candidates:
            if self.on_path_start:
                self.on_path_start(path_id)
            try:
                with trace.stage(f"{path_id.value}.run"):
                    out = self._paths[path_id].run(utt, trace)
                break
            except PathRejected as e:
                rejected.append(f"{path_id.value}: {e.reason}")
        else:
            return Response(MSG_REJECTED, ok=False, path=candidates[-1], error="; ".join(rejected), trace=trace)
        return self._finish(out, path_id, request, trace)

    def _finish(self, out: RouteOutput, path_id: PathId | None, request: Request, trace: Trace,
                confirmed: bool = False) -> Response:
        with trace.stage("validate"):
            check = self._validator.validate(out)
        if not check.ok:
            return Response(MSG_INVALID, ok=False, path=path_id, output=out,
                            error="; ".join(check.errors), trace=trace)
        if check.needs_confirm and not confirmed and out.intent != Intent.CLARIFY:
            out = RouteOutput(handoff=Handoff.NONE, intent=Intent.CLARIFY, actions=out.actions, speech=MSG_CONFIRM)
        if out.intent == Intent.CLARIFY:
            if self._followup:
                self._followup.ask(request.conversation_id, out.actions, path_id)
            return Response(out.speech, ok=True, path=path_id, output=out, trace=trace,
                            continue_conversation=bool(self._followup and request.conversation_id))

        with trace.stage("execute"):
            report = self._executor.execute(out)
        with trace.stage("respond"):
            speech = self._responder.render(out, report)
        return Response(speech, ok=report.ok, path=path_id, output=out, trace=trace,
                        error=None if report.ok else "일부 실행 실패")
