"""응답 음성 미리 합성 — 템플릿으로 정해지는 응답 문장(P1·P2·캐시 경로)을 HA TTS 에 한 번씩 합성시켜 HA 의 TTS 캐시에 넣어 둔다.

상태: 검증됨 — 2026-11-20 Rubik Pi (tests/test_tts_warm.py 는 문장 목록만 확인)
이유: HA 는 응답 음성을 재생할 때 합성한다. 새 문장은 첫 소리까지 0.61초, 같은 문장 두 번째부터는 HA 가 저장한 파일을 써서 0.08초 (2026-11-20 측정).
문장: 등록 장치 × 허용 동작의 제어 결과("거실 불을 켰어요."), 연결 끊김·실패, 켜짐/꺼짐 같은 상태 조회, 고정 문구(민감 주제 거부 등). 2026-11-20 기준 87개. Responder 를 그대로 불러 실제 응답과 글자가 같다.
숫자가 들어가는 조회("실내 온도는 23.5도예요."), 여러 장치를 묶은 문장, 클라우드가 만든 문장은 미리 만들 수 없다.
합성은 음성 파이프라인과 같은 경로(assist_pipeline/run, tts 단계만, 기본 파이프라인)로 요청하고 음성 URL 을 끝까지 받아야 HA 가 실제로 합성·저장한다.
Router 시작 때 백그라운드 스레드로 한 번 돈다(router/server/__main__.py). 이미 저장된 문장은 0.1초 안에 끝난다. 실패해도 Router 동작에는 영향 없음.
"""
from __future__ import annotations

import json
import logging
import threading
import time
import urllib.request

from router.common.executor import UNAVAILABLE, ActionResult, ExecutionReport, QueryResult
from router.common.policy import Policy
from router.common.responder import MSG_ERROR, MSG_INVALID, MSG_NO_PATH, MSG_REJECTED, Responder, _STATE_TEXT
from router.config import Settings
from router.core.catalog import Catalog
from router.schemas import RouteOutput
from router.schemas.action import Action, Query

log = logging.getLogger("siot.tts_warm")


def fixed() -> list[str]:
    """경로와 상관없이 글자가 정해진 문구 (민감 주제 거부·상담 안내·API 없는 외부 정보 포함)."""
    from router.app import MSG_RETRY
    from router.common.safety import HELP_REPLY, SENSITIVE_REPLY
    from router.external.factory import load_external_config
    return [MSG_REJECTED, MSG_INVALID, MSG_NO_PATH, MSG_ERROR, MSG_RETRY, "완료했어요.", SENSITIVE_REPLY, HELP_REPLY,
            load_external_config().get("unsupported_reply") or "그 정보는 지금 확인할 수 없어요."]


def sentences(catalog: Catalog, policy: Policy) -> list[str]:
    r = Responder(catalog)
    empty = RouteOutput(handoff="none", intent="answer", speech="-")
    say = lambda rep: r.render(empty.model_copy(update={"speech": None}), rep)
    out: list[str] = []
    for d in catalog:
        for act in sorted(policy.allowed_actions.get(d.kind, ())):
            a = Action(service=f"{d.domain}.{act}", entity_id=d.entity_id)
            out += [say(ExecutionReport(actions=[ActionResult(a)])), say(ExecutionReport(actions=[ActionResult(a, error="x")]))]
        if policy.allowed_actions.get(d.kind):
            a = Action(service=f"{d.domain}.{sorted(policy.allowed_actions[d.kind])[0]}", entity_id=d.entity_id)
            out.append(say(ExecutionReport(actions=[ActionResult(a, error=UNAVAILABLE)])))
        q = Query(entity_id=d.entity_id)
        for state in [*_STATE_TEXT.get(d.kind, {}), "unavailable"]:
            out.append(say(ExecutionReport(queries=[QueryResult(q, state=state)])))
    return list(dict.fromkeys(out + fixed()))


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


def start_background(catalog: Catalog, policy: Policy, s: Settings) -> threading.Thread:
    th = threading.Thread(target=warm, args=(s, sentences(catalog, policy)), name="tts-warm", daemon=True)
    th.start()
    return th
