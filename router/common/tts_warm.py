"""응답 음성 미리 합성 — 템플릿으로 정해지는 응답 문장(P1·P2·캐시 경로)을 HA TTS 에 한 번씩 합성시켜 HA 의 TTS 캐시에 넣어 둔다.

상태: 검증됨 — 2026-11-20 Rubik Pi (tests/test_tts_warm.py 는 문장 목록만 확인)
이유: HA 는 응답 음성을 재생할 때 합성한다. 새 문장은 첫 소리까지 0.61초, 같은 문장 두 번째부터는 HA 가 저장한 파일을 써서 0.08초 (2026-11-20 측정).
문장: 등록 장치 × 허용 동작의 제어 결과("거실 불을 켰어요."), 연결 끊김·실패, 켜짐/꺼짐 같은 상태 조회, 고정 문구(민감 주제 거부 등). 2026-11-20 기준 87개. Responder 를 그대로 불러 실제 응답과 글자가 같다.
숫자가 들어가는 조회("실내 온도는 23.5도예요."), 여러 장치를 묶은 문장, 클라우드가 만든 문장은 미리 만들 수 없다.
합성은 음성 파이프라인과 같은 경로(assist_pipeline/run, tts 단계만, 기본 파이프라인)로 요청하고 음성 URL 을 끝까지 받아야 HA 가 실제로 합성·저장한다.
Router 시작 때 백그라운드 스레드로 한 번 돈다(router/server/__main__.py). 재부팅 직후엔 HA·piper 가 뜰 때까지 최대 5분 기다린다(wait_ready, 2026-12-07). 이미 저장된 문장은 0.1초 안에 끝난다. 실패해도 Router 동작에는 영향 없음.
"""
from __future__ import annotations

import json
import logging
import threading
import time
import urllib.request

from router.common.executor import UNAVAILABLE, ActionResult, ExecutionReport, QueryResult
from router.common.policy import Policy
from router.common.responder import MSG_ERROR, MSG_INVALID, MSG_NO_PATH, MSG_OFFLINE, MSG_REJECTED, Responder, _STATE_TEXT, _VALUE_TEXT
from router.common.speakable import speakable
from router.config import Settings
from router.core.catalog import Catalog
from router.schemas import RouteOutput
from router.schemas.action import Action, Query

log = logging.getLogger("siot.tts_warm")


def fixed() -> list[str]:
    """경로와 상관없이 글자가 정해진 문구 (민감 주제 거부·상담 안내·API 없는 외부 정보 포함)."""
    from router.app import MSG_FORGOT, MSG_RETRY
    from router.common.responder import MSG_CONFIRM
    from router.common.safety import HELP_REPLY, SENSITIVE_REPLY
    from router.dialog.followup import MSG_CANCELLED
    from router.external.factory import load_external_config
    from router.paths.p2_local_context.planner import _NONE_TEXT
    return [MSG_REJECTED, MSG_OFFLINE, MSG_INVALID, MSG_NO_PATH, MSG_ERROR, MSG_RETRY, "완료했어요.", SENSITIVE_REPLY, HELP_REPLY,
            load_external_config().get("unsupported_reply") or "그 정보는 지금 확인할 수 없어요.",
            MSG_FORGOT, MSG_CANCELLED, MSG_CONFIRM, *_NONE_TEXT.values()]  # 2026-12-01 추가: 로그에서 자주 나온 P2·캐시·되묻기 문구


def sentences(catalog: Catalog, policy: Policy) -> list[str]:
    r = Responder(catalog)
    empty = RouteOutput(handoff="none", intent="answer", speech="-")
    say = lambda rep: r.render(empty.model_copy(update={"speech": None}), rep)
    out: list[str] = []
    for d in catalog:
        for act in sorted(policy.allowed_actions.get(d.kind, ())):
            a = Action(service=f"{d.domain}.{act}", entity_id=d.entity_id)
            out += [say(ExecutionReport(actions=[ActionResult(a)])), say(ExecutionReport(actions=[ActionResult(a, error="x")])),
                    say(ExecutionReport(actions=[ActionResult(a, already=True)]))]  # '이미 켜져 있어요' (2026-12-02)
        if policy.allowed_actions.get(d.kind):
            a = Action(service=f"{d.domain}.{sorted(policy.allowed_actions[d.kind])[0]}", entity_id=d.entity_id)
            out.append(say(ExecutionReport(actions=[ActionResult(a, error=UNAVAILABLE)])))
        q = Query(entity_id=d.entity_id)
        for state in [*_STATE_TEXT.get(d.kind, {}), "unavailable"]:
            out.append(say(ExecutionReport(queries=[QueryResult(q, state=state)])))
    out += group_sentences(catalog, policy, say)
    # HA 가 받는 글자는 speakable 을 거친 문장이다 (router/server/app.py) — 그 글자로 합성해야 캐시에 적중한다
    return list(dict.fromkeys(speakable(t) for t in out + fixed()))


def group_sentences(catalog: Catalog, policy: Policy, say) -> list[str]:
    """같은 종류 장치를 한꺼번에 다루는 P2 문장 (2026-12-01): '불 다 꺼줘'의 결과와 '불 켜줘'의 되묻기.
    11/20~12/1 로그에서 '침실 불을 껐어요. 거실 불을 껐어요.'(47회), '침실 불, 거실 불이 켜져 있어요. 모두 끌까요?'(20회)가
    미리 합성되지 않아 매번 새로 합성했다. 장치 순서는 P2 와 같은 장치 목록 순서."""
    from router.paths.p2_local_context.parser import ContextRequest
    from router.paths.p2_local_context.planner import question
    out: list[str] = []
    kinds: dict[str, list] = {}
    for d in catalog:
        kinds.setdefault(d.kind, []).append(d)
    for kind, devs in kinds.items():
        if len(devs) < 2:
            continue
        for act in sorted(policy.allowed_actions.get(kind, ())):
            acts = [Action(service=f"{d.domain}.{act}", entity_id=d.entity_id) for d in devs]
            out.append(say(ExecutionReport(actions=[ActionResult(a) for a in acts])))
            try:
                out.append(question(ContextRequest(action=act, kind=kind), devs))
            except KeyError:  # P2 가 묻지 않는 동작
                pass
    return out


def _synthesize(s: Settings, text: str) -> None:
    from websockets.sync.client import connect
    with connect(s.ha_url.replace("http", "ws", 1) + "/api/websocket") as ws:
        ws.recv()
        ws.send(json.dumps({"type": "auth", "access_token": s.ha_token}))
        ws.recv()
        ws.send(json.dumps({"id": 1, "type": "assist_pipeline/run", "start_stage": "tts", "end_stage": "tts", "input": {"text": text}}))
        while True:
            ev = json.loads(ws.recv(timeout=30))
            if ev.get("type") == "event" and ev["event"]["type"] == "tts-end":
                url = ev["event"]["data"]["tts_output"]["url"]
                break
            if ev.get("type") == "event" and ev["event"]["type"] in ("error", "run-end"):
                raise RuntimeError(ev["event"].get("data"))
    with urllib.request.urlopen(url if url.startswith("http") else s.ha_url + url, timeout=60) as resp:
        resp.read()  # 끝까지 받아야 합성·저장이 끝난다


def warm(s: Settings, texts: list[str]) -> dict:
    t0, new, failed = time.monotonic(), 0, 0
    for text in texts:
        t = time.monotonic()
        try:
            _synthesize(s, text)
        except Exception as e:  # HA 가 꺼져 있거나 TTS 오류여도 Router 는 계속 돈다
            failed += 1
            log.warning("미리 합성 실패 '%s': %r", text, e)
            continue
        new += time.monotonic() - t > 0.3  # 0.3초 넘게 걸리면 새로 합성한 것 (저장된 문장은 0.1초 안)
    res = {"문장": len(texts), "새로 합성": new, "실패": failed, "초": round(time.monotonic() - t0, 1)}
    log.info("응답 음성 미리 합성: %s", res)
    return res


def wait_ready(s: Settings, text: str, timeout: float = 300.0, every: float = 5.0) -> bool:
    """HA·piper 가 뜰 때까지 기다린다 (2026-12-07). 재부팅하면 Router 가 HA·piper 컨테이너보다 먼저 떠서
    미리 합성이 전부 ConnectionRefused 로 실패했다(118건). 첫 문장 합성이 될 때까지 every 초마다 다시 해 본다."""
    end = time.monotonic() + timeout
    while True:
        try:
            _synthesize(s, text)
            return True
        except Exception as e:
            if time.monotonic() + every > end:
                log.warning("HA·TTS 가 %.0f초 안에 준비되지 않음 — 그냥 진행: %r", timeout, e)
                return False
            time.sleep(every)


def _warm_when_ready(s: Settings, texts: list[str]) -> dict:
    if texts:
        wait_ready(s, texts[0])
    return warm(s, texts)


def start_background(catalog: Catalog, policy: Policy, s: Settings) -> threading.Thread:
    th = threading.Thread(target=_warm_when_ready, args=(s, sentences(catalog, policy)), name="tts-warm", daemon=True)
    th.start()
    return th


def value_sentences(catalog: Catalog, states: dict[str, dict]) -> list[str]:
    """지금 센서 값으로 만든 조회 응답 ('실내 온도는 이십오 점 이 도예요.') — 값이 바뀌어 미리 만들 수 없는 문장."""
    r = Responder(catalog)
    empty = RouteOutput(handoff="none", intent="answer", speech="-").model_copy(update={"speech": None})  # sentences() 와 같은 방식
    out = []
    for d in catalog:
        st = states.get(d.entity_id)
        if d.kind in _VALUE_TEXT and st:
            q = QueryResult(Query(entity_id=d.entity_id), state=st.get("state"))
            out.append(speakable(r.render(empty, ExecutionReport(queries=[q]))))
    return out


def watch_values(catalog: Catalog, s: Settings, interval: float = 20.0, stop: threading.Event | None = None) -> None:
    """센서 값 조회 응답을 값이 바뀔 때마다 미리 합성한다 (2026-12-01).
    '지금 실내 온도 몇 도야?'(데모 4번)는 숫자가 들어가 시작 때 미리 만들 수 없어 매번 새로 합성했다(첫 소리 약 0.6초 → 저장된 문장 0.08초).
    20초마다 온도·습도를 읽어(한 번에 읽기 약 3ms) 처음 보는 문장만 합성한다. 값은 몇 분에 한 번 바뀌어 합성(약 0.4초)도 그만큼만 한다."""
    from router.ha.client import HttpHAClient
    ha, done = HttpHAClient(s.ha_url, s.ha_token), set()
    ids = [d.entity_id for d in catalog if d.kind in _VALUE_TEXT]
    stop = stop or threading.Event()
    while not stop.is_set():
        try:
            for text in value_sentences(catalog, ha.get_states(ids)):
                if text not in done:
                    _synthesize(s, text)
                    done.add(text)
            if len(done) > 2000:
                done.clear()
        except Exception as e:  # HA 가 잠시 꺼져 있어도 다음 주기에 다시
            log.debug("센서 응답 미리 합성 건너뜀: %r", e)
        stop.wait(interval)


def start_value_watch(catalog: Catalog, s: Settings) -> threading.Thread:
    th = threading.Thread(target=watch_values, args=(catalog, s), name="tts-values", daemon=True)
    th.start()
    return th
