"""음성 파이프라인 end-to-end — 녹음을 HA Assist 파이프라인(STT → 대화 에이전트 → TTS)에 실시간 속도로 흘려 단계별 시각을 잰다.

상태: 검증됨 — 2026-11-06 김현민 녹음 7문장 (Agent.md §6.4)
마이크 대신 녹음 파일을 WebSocket(assist_pipeline/run, stt 부터 tts 까지)으로 보낸다. 80ms 조각을 실제 시간에 맞춰 보내고 뒤에 무음 2초를 붙여
HA 의 말 끝 감지(VAD, 파이프라인 기본 0.7초)가 실제처럼 동작하게 한다. 시간 기준점 = 녹음 속 마지막 말소리가 끝난 시각(파일 길이 − 끝 무음).
--silence 0.3: 위성 프로그램 흉내 — HA 실제 VAD(MicroVad, eval/e2e/endpoint_cut.py)로 무음 0.3초 지점을 구해 거기까지만 보내고 스트림을 끝낸다(약한 잡음 꼬리).
결과: 말 끝 → STT 끝 / 대화 에이전트 끝 / TTS 끝(음성 URL 준비). 재생·위성 전송 지연은 포함하지 않는다.
--fetch (2026-12-02): TTS URL 을 바로 받아 첫 바이트(=첫 소리 준비, HA 는 URL 을 받을 때 합성)와 끝까지의 시각도 잰다 (first-audio, audio-end).
  11/07 기록의 tts-end 는 URL 준비 시각이라 실제 합성 시간이 빠져 있었다.
주의: 대화 에이전트가 실제로 장치를 움직인다 (P1 명령은 실행됨).
실행: .venv/bin/python -m eval.e2e.pipeline_run <m4a>... [--pipeline 음성파이프라인]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import time
import urllib.request
from pathlib import Path

import numpy as np
import websockets

from eval.e2e.endpoint_cut import TAIL, endpoint_cuts
from eval.stt.audio import to_pcm16k
from router.config import Settings

CHUNK = 2560


def speech_end_s(pcm: bytes) -> float:
    a = np.frombuffer(pcm, np.int16).astype(np.float32)
    n = len(a) // 480
    rms = np.sqrt((a[: n * 480].reshape(n, 480) ** 2).mean(1))
    loud = np.flatnonzero(rms > rms.max() * 10 ** (-35 / 20))
    return (loud[-1] + 1) * 480 / 16000 if len(loud) else len(a) / 16000


def fetch(url: str, t0: float, marks: dict) -> None:
    """TTS 음성을 받아 첫 바이트·끝 시각을 marks 에 넣는다 (음성 단말이 재생하려고 받는 것과 같다)."""
    with urllib.request.urlopen(url, timeout=30) as r:
        r.read(1)
        marks["first-audio"] = time.perf_counter() - t0
        while r.read(65536):
            pass
    marks["audio-end"] = time.perf_counter() - t0


async def run(s: Settings, pcm: bytes, pipeline: str | None, cut: float | None = None, end_stage: str = "tts", tail: bytes | None = None,
              get_audio: bool = False) -> dict:
    async with websockets.connect(s.ha_url.replace("http", "ws", 1) + "/api/websocket", max_size=None) as ws:
        await ws.recv()
        await ws.send(json.dumps({"type": "auth", "access_token": s.ha_token}))
        await ws.recv()
        msg = {"id": 1, "type": "assist_pipeline/run", "start_stage": "stt", "end_stage": end_stage, "input": {"sample_rate": 16000}}
        await ws.send(json.dumps(msg | ({"pipeline": pipeline} if pipeline else {})))
        handler, marks, out = None, {}, {}
        while handler is None:
            ev = json.loads(await ws.recv())
            if ev.get("type") == "event" and ev["event"]["type"] == "run-start":
                handler = ev["event"]["data"]["runner_data"]["stt_binary_handler_id"]
        audio = pcm + (bytes(2 * 16000 * 2) if tail is None else tail)
        if cut is not None:  # 위성처럼 우리가 말 끝을 판정해 스트림을 끝냄 (HA VAD 0.7 보다 먼저)
            audio = audio[: int(cut * 16000) * 2]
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
            elif et == "tts-end" and get_audio and (data.get("tts_output") or {}).get("url"):
                u = data["tts_output"]["url"]
                await asyncio.to_thread(fetch, u if u.startswith("http") else s.ha_url + u, t0, marks)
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
    ap.add_argument("--silence", type=float, default=None, help="위성 말 끝 판정 무음 초 (없으면 HA VAD 0.7)")
    ap.add_argument("--fetch", action="store_true", help="TTS 음성을 받아 첫 소리·끝 시각도 잰다")
    args = ap.parse_args()
    s = Settings.load()
    for f in args.files:
        pcm = to_pcm16k(Path(f))
        end = speech_end_s(pcm)
        cut = endpoint_cuts([pcm], args.silence)[0] if args.silence else None
        r = asyncio.run(run(s, pcm, args.pipeline, cut, tail=TAIL if args.silence else None, get_audio=args.fetch))
        m = {k: round(v - end, 2) for k, v in r["marks"].items() if k in ("stt-vad-end", "stt-end", "intent-end", "tts-end", "first-audio", "audio-end")}
        print(json.dumps({"file": Path(f).name, "text": r.get("text"), "speech": r.get("speech"), "말끝기준_초": m,
                          "cut": round(cut - end, 2) if cut else None, "error": r.get("error")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
