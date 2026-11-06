"""HA 설정 — 'SIOT Agent' 통합을 추가하고, 음성 파이프라인의 대화 에이전트를 siot_agent 로, prefer_local_intents 를 끈다.

상태: 검증됨 — 2026-11-06 (음성파이프라인: conversation.siot_agent, prefer_local_intents 끔)
HA UI 대신 HA API 로 같은 일을 한다(Agent.md §13-4: HA 데이터 파일을 직접 고치지 않는다). 여러 번 실행해도 결과가 같다.
통합 추가: REST config flow. 파이프라인: WebSocket assist_pipeline/pipeline/list → update (기존 값은 그대로 두고 두 항목만 바꿈).
실행: .venv/bin/python -m deploy.ha_setup_agent [--pipeline 이름] [--url http://127.0.0.1:8300]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import urllib.request

import websockets

from router.config import Settings

DOMAIN = "siot_agent"


def _rest(s: Settings, method: str, path: str, body: dict | None = None):
    req = urllib.request.Request(f"{s.ha_url}{path}", method=method, data=json.dumps(body).encode() if body else None,
                                 headers={"Authorization": f"Bearer {s.ha_token}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def ensure_entry(s: Settings, url: str) -> None:
    if _rest(s, "GET", f"/api/config/config_entries/entry?domain={DOMAIN}"):
        print("통합: 이미 있음")
        return
    flow = _rest(s, "POST", "/api/config/config_entries/flow", {"handler": DOMAIN})
    res = _rest(s, "POST", f"/api/config/config_entries/flow/{flow['flow_id']}", {"url": url})
    print("통합 추가:", res.get("type"), res.get("errors") or "")


async def update_pipeline(s: Settings, name: str | None) -> None:
    async with websockets.connect(s.ha_url.replace("http", "ws", 1) + "/api/websocket") as ws:
        await ws.recv()
        await ws.send(json.dumps({"type": "auth", "access_token": s.ha_token}))
        await ws.recv()
        n = iter(range(1, 100))

        async def call(**msg):
            await ws.send(json.dumps({"id": next(n), **msg}))
            r = json.loads(await ws.recv())
            if not r.get("success"):
                raise RuntimeError(r)
            return r["result"]

        states = await call(type="get_states")
        agent = next(e["entity_id"] for e in states if e["entity_id"].startswith("conversation.") and "siot" in e["entity_id"])
        pl = await call(type="assist_pipeline/pipeline/list")
        target = next(p for p in pl["pipelines"] if (p["name"] == name if name else p["id"] == pl["preferred_pipeline"]))
        fields = {k: v for k, v in target.items() if k != "id"}
        fields |= {"conversation_engine": agent, "conversation_language": "ko", "prefer_local_intents": False}
        await call(type="assist_pipeline/pipeline/update", pipeline_id=target["id"], **fields)
        print(f"파이프라인 '{target['name']}': 대화 에이전트 {agent}, prefer_local_intents=False")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pipeline", default=None, help="파이프라인 이름 (기본: 선호 파이프라인)")
    ap.add_argument("--url", default="http://127.0.0.1:8300")
    args = ap.parse_args()
    s = Settings.load()
    ensure_entry(s, args.url)
    asyncio.run(update_pipeline(s, args.pipeline))


if __name__ == "__main__":
    main()
