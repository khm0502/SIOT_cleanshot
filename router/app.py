"""Assistant — 요청 하나를 처리하는 전체 흐름.

상태: 검증됨 — tests/test_p1_local_direct.py, tests/test_live_ha.py, tests/test_cascade.py (경로 이어 시도)
흐름: 정규화 → (보류 동작이 있으면 답 처리, router/dialog) → 민감 주제 필터(router/routing/sensitive.py, 걸리면 고정 문구) → 라우팅(시도할 경로 순서) → [경로별 처리: 거절되면 다음 경로] → 검증 → 실행 → 응답
P5(클라우드 LLM)가 만든 제어·조회가 실행까지 모두 성공하면 캐시에 저장한다(router/cache) — 같은 발화는 다음부터 캐시 경로가 처리한다.
캐시로 저장·처리한 직후 60초 안에 "그거 아니야" 같은 정정(lexicon correction)이 오면 그 항목을 지운다 (실행한 동작을 되돌리지는 않는다).
확인 질문(intent=clarify, 또는 검증기가 확인 필요라고 본 동작)은 실행하지 않고 보류 동작으로 저장한 뒤 질문을 돌려준다(continue_conversation).
경로가 HandoffTo 로 다른 경로를 지목하면(P5 handoff=vision → P4) 아직 시도하지 않은 그 경로를 이어서 시도한다.
경로별 처리만 경로마다 다르고 나머지는 공통. 모든 요청은 성공·실패·예외와 관계없이 요청 로그에 남는다(router/core/request_log.py). 경로 추가는 bootstrap 의 paths 에 DataPath 를 넣는다.
"""
from __future__ import annotations

from time import monotonic
from typing import Callable

from router.common.executor import Executor
from router.common.responder import MSG_CONFIRM, MSG_INVALID, MSG_NO_PATH, MSG_OFFLINE, MSG_REJECTED, Responder
from router.common.validator import Validator
from router.core.errors import CloudDown, HandoffTo, PathRejected
from router.core.request_log import RequestLogger
from router.core.trace import Trace
from router.core.types import PathId, Request, Response, Utterance
from router.dialog.followup import MSG_CANCELLED, FollowUpHandler
from router.nlu.normalize import compact, normalize
from router.paths.base import DataPath
from router.routing.base import Router
from router.routing.sensitive import SensitiveFilter
from router.cache.consistency import conflict
from router.core.catalog import Catalog
from router.cache.store import RouteCache
from router.nlu.lexicon import Lexicon, find_keys
from router.nlu.korean import josa
from router.schemas import Handoff, Intent, RouteOutput


CORRECTION_WINDOW_S = 60
MSG_FORGOT = "알겠어요. 방금 처리 방식은 기억하지 않을게요. 다시 말씀해 주세요."
MSG_RETRY = "알겠어요. 다시 말씀해 주세요."
_ASK_VERB = {"turn_on": "켤까요", "turn_off": "끌까요", "open_cover": "열까요", "close_cover": "닫을까요"}
_SELF_CORRECTION = "아니"  # 명령 뒤에 단독으로 오면 말하다 고친 것 ("거실 불 켜 아니 잘못 말했어")  # 정정했지만 지울 캐시가 없을 때 (앞 요청이 규칙 경로 등)


class Assistant:
    def __init__(self, router: Router, paths: dict[PathId, DataPath], validator: Validator,
                 executor: Executor, responder: Responder, logger: RequestLogger | None = None,
                 followup: FollowUpHandler | None = None, guard: SensitiveFilter | None = None,
                 cache: RouteCache | None = None, correction: tuple[str, ...] = (),
                 lexicon: Lexicon | None = None, catalog: Catalog | None = None):
        self._logger = logger
        self._router = router
        self._paths = paths
        self._validator = validator
        self._executor = executor
        self._responder = responder
        self._followup = followup
        self._guard = guard
        self._cache = cache
        self._correction = [compact(w) for w in correction]
        self._last_cached: tuple[str, float] | None = None  # (캐시 키로 쓴 발화, 시각)
        self._catalog = catalog  # P5 제어 실행 전 장치 충돌 확인용
        self._lex = lexicon  # 정정 표현 뒤에 새 명령이 붙었는지 볼 때 ('그거 말고 침실 불 꺼줘')
        self.on_path_start: Callable[[PathId], None] | None = None
        self.on_stage_start: Callable[[str], None] | None = None  # 단계 시작 알림 (서버 /status 의 느린 단계 판정)  # 경로를 시작할 때 알림 (서버의 /status, 음성 단말의 대기 안내용)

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
        trace = Trace(on_start=self.on_stage_start)
        with trace.stage("normalize"):
            utt = Utterance(request, normalize(request.text))
        fu = None
        if self._followup:
            with trace.stage("followup"):
                fu = self._followup.resolve(request, utt.text)
            if fu and fu.cancelled:
                return Response(MSG_CANCELLED, ok=True, path=fu.path, trace=trace)
            if fu and fu.context:  # 질문만 했던 경우: 대답을 앞 요청·질문과 묶어 P5 로
                request = Request(fu.context, conversation_id=request.conversation_id, device_id=request.device_id)
                utt = Utterance(request, normalize(fu.context))
            elif fu:
                return self._finish(fu.output, fu.path, request, trace, confirmed=True, text=fu.save_text)

        correction = self._correction_kind(utt.text) if self._cache is not None else None
        if correction == "forget":
            with trace.stage("cache.forget") as rec:
                rec.note = self._last_cached[0]
                self._cache.forget(self._last_cached[0])
                self._last_cached = None
            return Response(MSG_FORGOT, ok=True, path=PathId.CACHE, trace=trace)
        self._last_cached = None  # 정정은 바로 앞 요청에만 적용한다
        if correction == "retry" or self._self_corrected(utt.text):
            return Response(MSG_RETRY, ok=True, trace=trace)
        if self._guard:
            with trace.stage("guard") as rec:
                rec.note = self._guard.topic(utt.text) or ""
            if rec.note:
                return Response(self._guard.reply, ok=True, trace=trace)

        with trace.stage("route"):
            candidates = [p for p in self._router.route(utt) if p in self._paths]
            if fu and fu.context and PathId.P5 in self._paths:
                candidates = [PathId.P5]
        if not candidates:
            return Response(MSG_NO_PATH, ok=False, error="경로를 정하지 못함", trace=trace)

        rejected: list[str] = []
        tried: list[PathId] = []
        offline = False  # 클라우드 경로가 연결 끊김으로 실패했는지 → 모두 실패하면 '인터넷 연결 불안정' 안내
        for path_id in candidates:  # HandoffTo 가 뒤에 경로를 더할 수 있다
            tried.append(path_id)
            if self.on_path_start:
                self.on_path_start(path_id)
            try:
                with trace.stage(f"{path_id.value}.run"):
                    out = self._paths[path_id].run(utt, trace)
                break
            except PathRejected as e:
                rejected.append(f"{path_id.value}: {e.reason}")
                offline = offline or isinstance(e, CloudDown)
                if isinstance(e, HandoffTo) and e.path in self._paths and e.path not in tried and e.path not in candidates:
                    candidates.append(e.path)
        else:
            return Response(MSG_OFFLINE if offline else MSG_REJECTED, ok=False, path=tried[-1], error="; ".join(rejected), trace=trace)
        return self._finish(out, path_id, request, trace, text=None if fu and fu.context else utt.text)  # 맥락 묶음 문장은 캐시에 저장하지 않는다

    def _self_corrected(self, text: str) -> bool:
        """말하다 고친 발화면 아무것도 실행하지 않는다: 첫 단어가 아닌 자리에 단독 '아니'가 있고, 그 앞에 장치·동작 단어가 있을 때.
        '아니야?'(…잘못된 정책 아니야? — 11/20 시험 세트 t10 오탐)·'아니면'·'아닌지'는 다른 단어라 걸리지 않고,
        첫 단어 '아니'("아니 거실 불 켜줘")와 앞에 장치 단어가 없는 '…맞는 거 아니?'도 평소대로 처리한다."""
        words = text.translate(str.maketrans("", "", "?!.,~")).split()
        for k, w in enumerate(words[1:], 1):
            if w == _SELF_CORRECTION:
                before = " ".join(words[:k])
                return bool(self._lex and (find_keys(before, self._lex.actions) or find_keys(before, self._lex.kinds)))
        return False

    def _correction_kind(self, text: str) -> str | None:
        """정정 발화면 'forget'(1분 안의 캐시 처리를 지움) / 'retry'(지울 것 없음, 다시 말해 달라고 함), 아니면 None."""
        t = compact(text)
        hits = [w for w in self._correction if w in t]
        if not hits:
            return None
        rest = t
        for w in hits:
            rest = rest.replace(w, "")
        if self._lex and find_keys(rest, self._lex.actions):
            return None  # 정정 뒤에 새 명령이 붙음 → 평소대로 처리
        if self._last_cached and monotonic() - self._last_cached[1] <= CORRECTION_WINDOW_S:
            return "forget"
        return "retry"

    def _ask_sentence(self, out: RouteOutput, lead: str = "말씀하신 장치와 다른 것 같아요. ") -> str:
        parts = []
        for a in out.actions:
            d = self._catalog.get(a.entity_id)
            verb = _ASK_VERB.get(a.service.split(".", 1)[-1], "실행할까요")
            parts.append(f"{josa(d.name if d else a.entity_id, '을', '를')} {verb}")
        return lead + ", ".join(parts) + "?"

    def _finish(self, out: RouteOutput, path_id: PathId | None, request: Request, trace: Trace,
                confirmed: bool = False, text: str | None = None) -> Response:
        with trace.stage("validate"):
            check = self._validator.validate(out)
        if not check.ok:
            return Response(MSG_INVALID, ok=False, path=path_id, output=out,
                            error="; ".join(check.errors), trace=trace)
        if check.needs_confirm and not confirmed and out.intent != Intent.CLARIFY:
            out = RouteOutput(handoff=Handoff.NONE, intent=Intent.CLARIFY, actions=out.actions, speech=MSG_CONFIRM)
        if (path_id == PathId.P5 and out.intent == Intent.CONTROL and not confirmed and text and self._lex and self._catalog
                and (why := conflict(text, out, self._lex, self._catalog))):
            with trace.stage("conflict") as rec:
                rec.note = why
            out = RouteOutput(handoff=Handoff.NONE, intent=Intent.CLARIFY, actions=out.actions,
                              speech=self._ask_sentence(out))
        save_text = None
        if (path_id == PathId.P5 and out.intent == Intent.CONTROL and not confirmed and text and self._lex
                and self._cache is not None and not find_keys(text, self._lex.actions)):
            # 규칙 사전에 없는 동사("다 들래", "불려줘")를 클라우드가 해석한 제어: 받아쓰기 오류일 수 있어 실행 전에 묻고,
            # "응" 하면 실행한 뒤 이 발화로 캐시에 저장한다 (2026-11-20 결정). 다음부터 같은 문장은 캐시로 바로 실행.
            with trace.stage("confirm_new") as rec:
                rec.note = "규칙 사전에 없는 동사"
            out = RouteOutput(handoff=Handoff.NONE, intent=Intent.CLARIFY, actions=out.actions,
                              speech=self._ask_sentence(out, lead=""))
            save_text = text
        if out.intent == Intent.CLARIFY:
            if self._followup:
                self._followup.ask(request.conversation_id, out.actions, path_id, save_text,
                                   question=out.speech, asked=request.text)
            return Response(out.speech, ok=True, path=path_id, output=out, trace=trace,
                            continue_conversation=bool(self._followup and request.conversation_id))

        with trace.stage("execute"):
            report = self._executor.execute(out)
        if self._cache is not None and path_id == PathId.P5 and text and report.ok:
            with trace.stage("cache.store") as rec:
                rec.note = self._cache.put(text, out)
            if rec.note.startswith("saved"):
                self._last_cached = (text, monotonic())
        if path_id == PathId.CACHE and text:
            self._last_cached = (text, monotonic())
        with trace.stage("respond"):
            speech = self._responder.render(out, report)
        # 동작 없이 질문으로 끝난 답("블라인드를 열까요, 닫을까요?")은 이어 듣는다 (2026-12-02): 모델이 intent=clarify 를 빠뜨리면
        # (3회 중 1회) 이어 듣기가 꺼져, 사용자가 바로 대답해도 단말이 듣지 않았다. clarify 는 동작이 있어야 하므로 intent 는 그대로 두고
        # 같은 대화(conversation_id)로 다음 말을 받는다 — 대답은 대화 맥락과 함께 보통 요청처럼 처리된다.
        ask_back = bool(self._followup and request.conversation_id and not out.actions
                        and (speech or "").rstrip().endswith("?"))
        if ask_back:
            self._followup.ask_question(request.conversation_id, request.text, speech, path_id)
        return Response(speech, ok=report.ok, path=path_id, output=out, trace=trace, continue_conversation=ask_back,
                        error=None if report.ok else "일부 실행 실패")
