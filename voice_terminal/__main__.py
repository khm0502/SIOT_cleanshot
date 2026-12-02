"""음성 단말 — 마이크(XVF3800)로 웨이크워드를 듣고, 감지되면 이어지는 말을 HA Assist 파이프라인(STT → siot_agent → TTS)에 실시간으로 보낸다.

상태: 검증됨 — 2026-11-10 실제 목소리 17회(웨이크워드 17/17 감지, 받아쓰기 16/17, 되묻기 후 이어 듣기 확인). 부품 검증은 Agent.md §6.1(KWS), §6.4(파이프라인).
흐름: 마이크 80ms 조각 → openWakeWord(채널마다) → 감지 → "네"(미리 합성해 둔 소리) → WebSocket assist_pipeline/run(stt→tts)로 감지한 채널 소리 전송
      → HA VAD(파이프라인 기본 0.7초)가 말 끝을 판정 → 응답 음성 재생 → (되묻기면 웨이크워드 없이 같은 대화로 다시 듣기) → 대기.
Router 가 느린 경로(P3·P4·P5)에 들어가면(/status) 응답을 기다리는 동안 대기 소리를 재생하고, 응답이 오면 끊고 바로 응답을 재생한다.
대기 소리 (2026-11-24): 매번 "잠시만 기다려주세요"를 듣는 게 거슬린다는 의견이 있어, 작은 맥박음(0.8초마다 '똥')을 응답이 올 때까지 반복한다.
  클라우드가 4~7초 걸려도 멈춘 게 아니라는 걸 알 수 있다. 예전 음성 안내는 data/voice_terminal/wait.pcm 에 남아 있다(--wait-voice 로 되돌림).
HA VAD 가 말 시작을 알리면 Router 에 /warm 을 보내 클라우드 접속을 미리 열게 한다 (2026-11-23, 말하는 동안 접속이 끝남).
말 끝 0.3초 자체 판정은 아직 넣지 않았다(HA VAD 사용). 실제 목소리로 동작을 먼저 확인한 뒤 붙인다.
XVF3800 은 2채널로 열리는데 어느 채널이 명령을 잘 받는지 아직 모른다 → 두 채널 모두 웨이크워드를 보고, 감지된 채널을 보낸다.
녹음은 저장하지 않는다. 로그(data/logs/voice_terminal.log, git 제외)에 감지 점수·채널·받아쓴 문장·응답과 구간별 시각(턴마다 '구간' 한 줄)만 남긴다.
구간 줄 (2026-11-20 추가): 기준점(웨이크워드 감지, 이어 듣기면 턴 시작)부터의 초 — 네끝(알림 재생 끝) · 연결(HA 파이프라인 시작) · 말시작(HA VAD 가 말 시작으로 판정)
· 말끝(HA VAD 무음 판정) · 받아씀(STT 끝) · 응답(대화 에이전트 끝) · 음성URL(TTS 단계 끝) · 첫소리(응답 음성 첫 소리 준비, 11-28 추가) · 재생끝(응답 재생 끝). 분석: eval/e2e/terminal_marks.py
실행 (.venv-kws): python -m voice_terminal [--thr 0.95] [--device plughw:0,0] [--out plughw:0,0]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import signal
import subprocess
import urllib.request
import time
from pathlib import Path

import numpy as np
import websockets
from openwakeword.model import Model

from router.config import ROOT, Settings

RATE, CH, CHUNK = 16000, 2, 1280  # 80 ms
MAX_LISTEN = 12.0  # 명령 최대 길이(초). HA VAD 가 말 끝을 못 잡아도 여기서 끊는다.
FOLLOW_LISTEN = 4.0  # 되묻기 뒤 턴: 이때까지 HA 가 말 시작을 못 잡으면 들어온 소리를 그대로 받아쓰게 보낸다 (2026-12-02)
FOLLOW_GRACE = 1.5   # 그 시점에 소리가 크면(말하는 중일 수 있음) HA 가 말 시작을 판정하도록 이만큼 더 기다린다
KWS = ROOT / "data" / "kws"
log = logging.getLogger("voice_terminal")


def load_kws() -> Model:
    return Model(wakeword_models=[str(KWS / "hey_kkobung.onnx")], inference_framework="onnx",
                 melspec_model_path=str(KWS / "melspectrogram.onnx"), embedding_model_path=str(KWS / "embedding_model.onnx"))


def beep(freq: float = 880, sec: float = 0.15) -> bytes:
    t = np.arange(int(RATE * sec)) / RATE
    return (np.sin(2 * np.pi * freq * t) * 8000 * np.minimum(1, (sec - t) * 40)).astype(np.int16).tobytes()


VOICE_DIR = ROOT / "data" / "voice_terminal"  # 미리 합성해 둔 안내 음성 (16 kHz mono s16, git 제외)
ACK_TEXT, WAIT_TEXT = "네", "잠시만 기다려주세요."
NO_SPEECH_TEXT = "음성이 감지되지 않았어요."  # 2026-12-02: 웨이크워드 뒤 말이 없으면 (STT 가 빈 글자 → HA 'stt-no-text-recognized')
WAIT_PULSE_MAX = 40.0  # 대기 소리 최대 길이(초). 응답·오류가 오면 그 전에 끊는다 (클라우드 시간 제한 30초보다 길게)


def wait_pulse(period: float = 0.8, sec: float = WAIT_PULSE_MAX, freq: float = 523.3) -> bytes:
    """대기 소리: 작은 '똥'(도, 0.35초, 빠르게 사라짐)을 period 초마다 반복한 PCM (16 kHz mono s16)."""
    t = np.arange(int(RATE * 0.35)) / RATE
    env = np.exp(-10 * t) * np.minimum(1, t * 200)
    one = 0.22 * env * (np.sin(2 * np.pi * freq * t) + 0.25 * np.sin(4 * np.pi * freq * t) + 0.08 * np.sin(6 * np.pi * freq * t))
    out = np.zeros(int(RATE * sec))
    for k in range(int(sec / period)):
        i = int(k * period * RATE)
        out[i:i + len(one)] += one[:len(out) - i]
    return (np.clip(out, -1, 1) * 32767 * 0.8).astype(np.int16).tobytes()
ROUTER = "http://127.0.0.1:8300"


async def _tts_url(s: Settings, text: str) -> str:
    """음성 파이프라인의 TTS 단계만 실행해 음성 URL 을 받는다 (실제 응답과 같은 목소리·설정)."""
    async with websockets.connect(s.ha_url.replace("http", "ws", 1) + "/api/websocket") as ws:
        await ws.recv()
        await ws.send(json.dumps({"type": "auth", "access_token": s.ha_token}))
        await ws.recv()
        await ws.send(json.dumps({"id": 1, "type": "assist_pipeline/run", "start_stage": "tts", "end_stage": "tts",
                                  "input": {"text": text}}))
        while True:
            ev = json.loads(await ws.recv())
            if ev.get("type") == "event" and ev["event"]["type"] == "tts-end":
                url = ev["event"]["data"]["tts_output"]["url"]
                return url if url.startswith("http") else s.ha_url + url
            if ev.get("type") == "event" and ev["event"]["type"] in ("error", "run-end"):
                raise RuntimeError(ev["event"].get("data"))


def cached_voice(s: Settings, text: str, name: str) -> bytes:
    """안내 음성. 처음 한 번만 HA TTS(piper)로 합성해 파일로 두고 이후 재사용한다(매번 합성하면 0.4초 이상 늦어짐). 실패하면 알림음."""
    path = VOICE_DIR / f"{name}.pcm"
    if path.exists():
        return path.read_bytes()
    try:
        url = asyncio.run(_tts_url(s, text))
        pcm = subprocess.run(["ffmpeg", "-v", "quiet", "-i", url, "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-"],
                             capture_output=True, check=True).stdout
        a = np.frombuffer(pcm, np.int16)
        loud = np.flatnonzero(np.abs(a) > 500)  # 앞뒤 무음을 잘라 바로 들리게
        a = a[max(0, loud[0] - 80): loud[-1] + 320] if len(loud) else a
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(a.tobytes())
        log.info("안내 음성 '%s' 합성해 저장 (%.2fs)", text, len(a) / RATE)
        return a.tobytes()
    except Exception:
        log.exception("안내 음성 '%s' 합성 실패 — 알림음 사용", text)
        return beep()


async def _group_gone(pgid: int, timeout: float = 1.0) -> None:
    """프로세스 그룹(ffmpeg·aplay)이 모두 끝날 때까지 기다린다."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            os.killpg(pgid, 0)
        except (ProcessLookupError, PermissionError):
            return
        await asyncio.sleep(0.02)


def router_warm() -> None:
    """곧 요청이 간다고 Router 에 알린다 → Router 가 클라우드 접속을 미리 연다. 실패해도 무시."""
    try:
        urllib.request.urlopen(urllib.request.Request(ROUTER + "/warm", method="POST"), timeout=0.5).read()
    except Exception:
        pass


def router_status() -> dict | None:
    try:
        return json.loads(urllib.request.urlopen(ROUTER + "/status", timeout=0.5).read())
    except Exception:
        return None


class Terminal:
    def __init__(self, s: Settings, device: str, out: str, thr: float, pipeline: str | None, wait_voice: bool = False):
        self.s, self.device, self.out, self.thr, self.pipeline = s, device, out, thr, pipeline
        self.models = [load_kws() for _ in range(CH)]
        self.q: asyncio.Queue[np.ndarray] = asyncio.Queue(maxsize=400)
        self.ack = cached_voice(s, ACK_TEXT, "ack_ne")
        self.wait = cached_voice(s, WAIT_TEXT, "wait") if wait_voice else wait_pulse()
        self.no_speech = cached_voice(s, NO_SPEECH_TEXT, "no_speech")

    async def mic(self) -> None:
        proc = await asyncio.create_subprocess_exec("arecord", "-q", "-D", self.device, "-f", "S16_LE", "-r", str(RATE),
                                                    "-c", str(CH), "-t", "raw", stdout=asyncio.subprocess.PIPE)
        n = CHUNK * CH * 2
        while True:
            buf = await proc.stdout.readexactly(n)
            if self.q.full():
                self.q.get_nowait()
            self.q.put_nowait(np.frombuffer(buf, np.int16).reshape(-1, CH))

    def drain(self) -> None:
        while not self.q.empty():
            self.q.get_nowait()

    async def play(self, pcm: bytes | None = None, url: str | None = None) -> None:
        # PCM(알림 '네'·대기 소리·삐 소리)은 aplay 로 바로 재생한다 (2026-12-01). 전에는 셸 → ffmpeg(wav 로 감싸기) → aplay 를
        # 거쳐 매번 0.08~0.3초가 더 들었다 (무음 0.32초 재생: 0.46~0.69초 → 0.38초). 응답 재생(play_when_ready)과 같은 방식.
        if pcm:
            argv = ["aplay", "-q", "-D", self.out, "-t", "raw", "-f", "S16_LE", "-r", str(RATE), "-c", "1"]
            spawn = lambda: asyncio.create_subprocess_exec(*argv, stdin=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
                                                           start_new_session=True)
        else:
            cmd = f"ffmpeg -v quiet -i {url} -f wav - 2>/dev/null | aplay -q -D {self.out}"
            spawn = lambda: asyncio.create_subprocess_shell(cmd, start_new_session=True)
        for attempt in range(3):
            p = await spawn()
            try:
                await p.communicate(pcm)
            except asyncio.CancelledError:  # 재생 중단(대기 안내를 응답이 오면 끊을 때): ffmpeg·aplay 를 함께 멈춘다
                try:
                    os.killpg(p.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                await p.wait()
                await _group_gone(p.pid)  # 셸만 끝나고 aplay 가 아직 장치를 잡고 있으면 다음 재생이 'Device busy' 로 실패한다
                raise
            if p.returncode == 0:
                return
            # 2026-11-20 실험: 대기 안내를 끊은 직후 응답 재생이 'audio open error: Device or resource busy' 로 0.1초 만에 실패 → 잠깐 뒤 다시
            log.warning("재생 실패(코드 %s) — %d번째 다시 시도", p.returncode, attempt + 1)
            await asyncio.sleep(0.15)

    async def play_when_ready(self, url: str, before) -> float | None:
        """응답 음성을 먼저 받아 풀기 시작하고, 첫 소리가 준비되면 before()(대기 소리 끊기)를 부른 뒤 바로 이어 재생한다.
        2026-11-28 현장 시험: 대기 소리를 먼저 끊고 응답 주소를 받으러 가면, HA 가 그때부터 새 문장을 합성해(0.6~1.0초) 1초쯤 조용했다.
        첫 소리가 준비된 시각(time.monotonic)을 돌려준다. 받지 못하면 None (그래도 before() 는 부른다)."""
        dec = await asyncio.create_subprocess_exec("ffmpeg", "-v", "quiet", "-i", url, "-f", "s16le", "-ac", "1", "-ar", str(RATE), "-",
                                                   stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, start_new_session=True)
        ap = None
        try:
            first = await asyncio.wait_for(dec.stdout.read(CHUNK * 2), 15)
            ready = time.monotonic() if first else None
            await before()
            if not first:
                return None
            for attempt in range(3):
                ap = await asyncio.create_subprocess_exec("aplay", "-q", "-D", self.out, "-t", "raw", "-f", "S16_LE", "-r", str(RATE), "-c", "1",
                                                          stdin=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, start_new_session=True)
                try:
                    ap.stdin.write(first)
                    await ap.stdin.drain()
                    await asyncio.wait_for(ap.wait(), 0.08)  # 장치를 못 열면 바로 끝난다 (Device busy)
                except asyncio.TimeoutError:
                    break  # 재생 중
                except (BrokenPipeError, ConnectionResetError):
                    await ap.wait()
                log.warning("응답 재생 시작 실패(코드 %s) — %d번째 다시 시도", ap.returncode, attempt + 1)
                ap = None
                await asyncio.sleep(0.15)
            if ap is None:
                return ready
            while chunk := await dec.stdout.read(8192):
                ap.stdin.write(chunk)
                await ap.stdin.drain()
            ap.stdin.close()
            await ap.wait()
            return ready
        except (BrokenPipeError, ConnectionResetError):
            return None
        finally:
            for proc in (dec, ap):
                if proc is not None and proc.returncode is None:
                    try:
                        os.killpg(proc.pid, signal.SIGTERM)
                    except ProcessLookupError:
                        pass
                    await proc.wait()

    async def wait_wake(self) -> int:
        for m in self.models:
            m.reset()
        while True:
            a = await self.q.get()
            for c, m in enumerate(self.models):
                s = m.predict(a[:, c].copy())["hey_kkobung"]
                if s > self.thr:
                    log.info("웨이크워드 감지 ch%d 점수 %.3f", c, s)
                    return c

    async def converse(self, ch: int, conversation_id: str | None, base: float | None = None,
                       ack_end: float | None = None) -> tuple[str | None, bool]:
        """명령 한 번: 마이크 소리를 파이프라인에 보내고, 응답을 재생한다. (conversation_id, 이어서 들을지) 를 돌려준다.
        base: 구간 시각의 기준점(웨이크워드 감지 시각). 없으면 턴 시작."""
        base = base if base is not None else time.monotonic()
        marks: dict[str, float] = {"네끝": ack_end - base} if ack_end is not None else {}
        mark = lambda k: marks.setdefault(k, time.monotonic() - base)
        ws_url = self.s.ha_url.replace("http", "ws", 1) + "/api/websocket"
        async with websockets.connect(ws_url, max_size=None) as ws:
            await ws.recv()
            await ws.send(json.dumps({"type": "auth", "access_token": self.s.ha_token}))
            await ws.recv()
            msg = {"id": 1, "type": "assist_pipeline/run", "start_stage": "stt", "end_stage": "tts",
                   "input": {"sample_rate": RATE}}
            if self.pipeline:
                msg["pipeline"] = self.pipeline
            if conversation_id:
                msg["conversation_id"] = conversation_id
            await ws.send(json.dumps(msg))
            handler = None
            while handler is None:
                ev = json.loads(await ws.recv())
                if ev.get("type") == "result" and not ev.get("success", True):
                    raise RuntimeError(ev.get("error"))
                if ev.get("type") == "event" and ev["event"]["type"] == "run-start":
                    handler = ev["event"]["data"]["runner_data"]["stt_binary_handler_id"]
            stt_done = asyncio.Event()
            t0 = time.monotonic()
            mark("연결")
            st0 = await asyncio.to_thread(router_status)
            seq0 = st0["seq"] if st0 else None
            waiting: list[asyncio.Task] = []  # "잠시만 기다려주세요" 재생 작업

            async def watch_slow() -> None:
                """Router 가 이번 요청을 느린 경로(P3·P4·P5)로 처리하기 시작하면 대기 안내를 한 번 재생한다."""
                if seq0 is None:
                    return
                while True:
                    st = await asyncio.to_thread(router_status)
                    if st and st["seq"] > seq0 and st["slow"]:
                        log.info("느린 경로(%s) — 대기 안내 재생", st["path"])
                        waiting.append(asyncio.create_task(self.play(pcm=self.wait)))
                        return
                    await asyncio.sleep(0.1)

            watcher: asyncio.Task | None = None

            speech_started = asyncio.Event()
            first_turn = conversation_id is None

            async def send() -> None:
                # 되묻기 뒤 짧은 "응"은 HA 말 시작 기준(누적 0.3초)을 못 넘어 MAX_LISTEN(12초)을 다 기다렸다 (12/01 3회·12/02 1회, 받아쓰기는 매번 '응').
                # 그 턴은 FOLLOW_LISTEN 까지 말 시작이 없으면 끝 신호를 보낸다. 말 시작이 잡혔으면(긴 대답) 그대로 HA 말 끝까지 듣는다.
                # 소리 크기로 단말이 직접 판정하는 방법도 시험했으나, piper "응"의 말소리 구간이 0.1초 남짓이라 잡음 튐과 구분되지 않아 접었다.
                # 4초 직전에 말을 시작하면 HA 가 말 시작(0.3초 필요)을 잡기 전에 끊길 수 있다 → 마지막 0.24초 중 한 조각이라도 이 턴의 조용한 구간보다
                # 확실히 크면 FOLLOW_GRACE 까지 미룬다. 잡음을 말로 잘못 봐도 조금 늦어질 뿐이다.
                levels: list[float] = []
                while not stt_done.is_set() and time.monotonic() - t0 < MAX_LISTEN:
                    el = time.monotonic() - t0
                    if not first_turn and not speech_started.is_set() and el >= FOLLOW_LISTEN:
                        thr = max(1000.0, 4 * float(np.percentile(levels, 20))) if len(levels) > 8 else float("inf")
                        loud = any(v > thr for v in levels[-3:])
                        if not loud or el >= FOLLOW_LISTEN + FOLLOW_GRACE:
                            log.info("되묻기 뒤 %.1f초 동안 말 시작 판정 없음 — 들어온 소리로 받아쓰기", el)
                            break
                    try:
                        a = await asyncio.wait_for(self.q.get(), 0.5)
                    except asyncio.TimeoutError:
                        continue
                    x = a[:, ch]
                    levels.append(float(np.sqrt(np.mean(x.astype(np.float32) ** 2))))
                    await ws.send(bytes([handler]) + x.tobytes())
                if first_turn and not speech_started.is_set() and not stt_done.is_set():
                    # 말소리 없음 (2026-12-02): 웨이크워드 뒤 MAX_LISTEN 동안 HA VAD 가 말 시작을 못 잡았으면 받아쓰지 않고 끝낸다.
                    # 그대로 보내면 Whisper 가 잡음을 '감사합니다'·'박준영 박준영…'으로 지어내 "천만에요" 등으로 답했다.
                    # 첫 턴만: 되묻기 뒤 짧은 "응"은 HA 말 시작 기준(0.3초)을 못 넘는 일이 잦아 그대로 받아쓴다.
                    res["no_speech"] = True
                    await ws.close()
                    return
                await ws.send(bytes([handler]))  # 스트림 끝

            res: dict = {"cid": conversation_id, "more": False}
            sender = asyncio.create_task(send())
            try:
                while True:
                    try:
                        ev = json.loads(await asyncio.wait_for(ws.recv(), MAX_LISTEN + 20))
                    except websockets.ConnectionClosed:
                        if res.get("no_speech"):
                            break
                        raise
                    if ev.get("type") != "event":
                        continue
                    et, data = ev["event"]["type"], ev["event"].get("data") or {}
                    key = {"stt-vad-start": "말시작", "stt-vad-end": "말끝", "stt-end": "받아씀", "intent-end": "응답",
                           "tts-end": "음성URL"}.get(et)
                    if key:
                        mark(key)
                    if et == "stt-vad-start":
                        speech_started.set()
                        waiting_warm = asyncio.create_task(asyncio.to_thread(router_warm))  # noqa: F841 (참조 유지)
                    elif et == "stt-vad-end":
                        stt_done.set()
                    elif et == "stt-end":
                        stt_done.set()
                        watcher = asyncio.create_task(watch_slow())
                        log.info("받아쓰기: %s (%.1fs)", data["stt_output"].get("text"), time.monotonic() - t0)
                    elif et == "intent-end":
                        if watcher:
                            watcher.cancel()
                        out = data.get("intent_output") or {}
                        res["cid"] = out.get("conversation_id") or conversation_id
                        res["more"] = bool(out.get("continue_conversation"))
                        speech = (((out.get("response") or {}).get("speech") or {}).get("plain") or {}).get("speech")
                        log.info("응답: %s (이어 듣기 %s)", speech, res["more"])
                    elif et == "tts-end":
                        url = (data.get("tts_output") or {}).get("url")

                        async def stop_waiting() -> None:
                            """대기 소리가 아직 나고 있으면 끊는다 (2026-11-20). 11-28부터는 응답 첫 소리가 준비된 뒤에 부른다."""
                            for w in waiting:
                                if not w.done():
                                    w.cancel()
                                    log.info("대기 안내 끊고 응답 재생")
                            await asyncio.gather(*waiting, return_exceptions=True)
                        if url:
                            ready = await self.play_when_ready(url if url.startswith("http") else self.s.ha_url + url, stop_waiting)
                            if ready is not None:
                                marks.setdefault("첫소리", ready - base)
                            mark("재생끝")
                        else:
                            await stop_waiting()
                    elif et == "error":
                        log.warning("파이프라인 오류: %s", data)
                        res["more"] = False
                        if data.get("code") == "stt-no-text-recognized":  # 말소리 없음 → 조용히 끝내지 않고 알려 준다
                            await self.play(pcm=self.no_speech)
                        break
                    elif et == "run-end":
                        break
            finally:
                if res.get("no_speech"):
                    log.info("말소리 없음 — 받아쓰지 않고 끝냄")
                log.info("구간 %s", " ".join(f"{k}={v:.2f}" for k, v in marks.items()))
                stt_done.set()
                sender.cancel()
                if watcher:
                    watcher.cancel()
                for w in waiting:  # 응답 없이 끝나도(오류·시간 초과) 대기 소리는 반드시 멈춘다
                    w.cancel()
                await asyncio.gather(*waiting, return_exceptions=True)
            if res.get("no_speech"):
                await self.play(pcm=self.no_speech)
            return res["cid"], res["more"]

    async def run(self) -> None:
        mic = asyncio.create_task(self.mic())
        mic.add_done_callback(lambda t: (log.error("마이크 입력 끊김: %r — 종료(systemd 가 재시작)", t.exception()), os._exit(1)))
        log.info("대기 시작 (임계값 %.2f, 입력 %s, 출력 %s)", self.thr, self.device, self.out)
        while True:
            ch = await self.wait_wake()
            t_wake = time.monotonic()
            await self.play(pcm=self.ack)
            t_ack = time.monotonic()
            self.drain()  # 알림음 재생 중 들어온 소리(웨이크워드 끝·알림음)는 버린다
            cid, more, turns = None, True, 0
            while more and turns < 3:
                turns += 1
                try:
                    cid, more = await self.converse(ch, cid, *((t_wake, t_ack) if turns == 1 else ()))
                except Exception:
                    log.exception("명령 처리 실패")
                    more = False
                if more:
                    await self.play(pcm=beep(660))
                self.drain()
            self.drain()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--device", default="plughw:0,0")
    ap.add_argument("--out", default="plughw:0,0")
    ap.add_argument("--thr", type=float, default=0.95)
    ap.add_argument("--wait-voice", action="store_true", help="대기 소리 대신 예전 음성 안내('잠시만 기다려주세요')")
    ap.add_argument("--pipeline", default=None, help="HA 파이프라인 id (없으면 기본 파이프라인)")
    args = ap.parse_args()
    s = Settings.load()
    s.log_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
                        handlers=[logging.FileHandler(s.log_dir / "voice_terminal.log"), logging.StreamHandler()])
    asyncio.run(Terminal(s, args.device, args.out, args.thr, args.pipeline, args.wait_voice).run())


if __name__ == "__main__":
    main()
