"""음성 파이프라인 end-to-end — 녹음을 HA Assist 파이프라인(STT → 대화 에이전트 → TTS)에 실시간 속도로 흘려 단계별 시각을 잰다.

상태: 검증됨 — 2026-11-06 김현민 녹음 7문장 (Agent.md §6.4)
마이크 대신 녹음 파일을 WebSocket(assist_pipeline/run, stt 부터 tts 까지)으로 보낸다. 80ms 조각을 실제 시간에 맞춰 보내고 뒤에 무음 2초를 붙여
HA 의 말 끝 감지(VAD, 파이프라인 기본 0.7초)가 실제처럼 동작하게 한다. 시간 기준점 = 녹음 속 마지막 말소리가 끝난 시각(파일 길이 − 끝 무음).
결과: 말 끝 → STT 끝 / 대화 에이전트 끝 / TTS 끝(음성 URL 준비). 재생·위성 전송 지연은 포함하지 않는다.
주의: 대화 에이전트가 실제로 장치를 움직인다 (P1 명령은 실행됨).
실행: .venv/bin/python -m eval.e2e.pipeline_run <m4a>... [--pipeline 음성파이프라인]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import time
from pathlib import Path

import numpy as np
import websockets

from eval.stt.audio import to_pcm16k
from router.config import Settings

CHUNK = 2560


def speech_end_s(pcm: bytes) -> float:
    a = np.frombuffer(pcm, np.int16).astype(np.float32)
    n = len(a) // 480
    rms = np.sqrt((a[: n * 480].reshape(n, 480) ** 2).mean(1))
    loud = np.flatnonzero(rms > rms.max() * 10 ** (-35 / 20))
    return (loud[-1] + 1) * 480 / 16000 if len(loud) else len(a) / 16000


async def run(s: Settings, pcm: bytes, pipeline: str | None) -> dict:
    async with websockets.connect(s.ha_url.replace("http", "ws", 1) + "/api/websocket", max_size=None) as ws:
        await ws.recv()
        await ws.send(json.dumps({"type": "auth", "access_token": s.ha_token}))
        await ws.recv()
        msg = {"id": 1, "type": "assist_pipeline/run", "start_stage": "stt", "end_stage": "tts", "input": {"sample_rate": 16000}}
        await ws.send(json.dumps(msg | ({"pipeline": pipeline} if pipeline else {})))
        handler, marks, out = None, {}, {}
        while handler is None:
            ev = json.loads(await ws.recv())
            if ev.get("type") == "event" and ev["event"]["type"] == "run-start":
                handler = ev["event"]["data"]["runner_data"]["stt_binary_handler_id"]
        audio = pcm + bytes(2 * 16000 * 2)
        t0 = time.perf_counter()

        async def send():
            for i in range(0, len(audio), CHUNK):
                await ws.send(bytes([handler]) + audio[i: i + CHUNK])
                await asyncio.sleep(max(0, t0 + (i + CHUNK) / 32000 - time.perf_counter()))
            await ws.send(bytes([handler]))

        sender = asyncio.create_task(send())
        while True:
            ev = json.loads(await ws.recv())
            if ev.get("type") != "event":
                continue
            et, data = ev["event"]["type"], ev["event"].get("data") or {}
            marks[et] = time.perf_counter() - t0
            if et == "stt-end":
                out["text"] = data["stt_output"]["text"]
            elif et == "intent-end":
                out["speech"] = data["intent_output"]["response"]["speech"]["plain"]["speech"]
            elif et in ("run-end", "error"):
                out["error"] = data if et == "error" else None
                break
        sender.cancel()
        return {"marks": marks, **out}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+")
    ap.add_argument("--pipeline", default=None)
    args = ap.parse_args()
    s = Settings.load()
    for f in args.files:
        pcm = to_pcm16k(Path(f))
        end = speech_end_s(pcm)
        r = asyncio.run(run(s, pcm, args.pipeline))
        m = {k: round(v - end, 2) for k, v in r["marks"].items() if k in ("stt-vad-end", "stt-end", "intent-end", "tts-end")}
        print(json.dumps({"file": Path(f).name, "text": r.get("text"), "speech": r.get("speech"), "말끝기준_초": m,
                          "error": r.get("error")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
