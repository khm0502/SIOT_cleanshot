"""NPU Whisper Wyoming 서버 — HA 의 Whisper 컨테이너(:10300)와 같은 프로토콜로 NPU Whisper 를 내놓는다.

상태: 검증됨 — 2026-11-06 녹음 58문장 (eval/results/stt_npu-small-q_*, stt_npu-small-q-mini_*)
실행 (.venv-npu): python -m router.stt.npu.server --port 10302 [--bundle data/npu/<묶음>] [--prompt "침실, 거실, …"]
요청 하나씩 차례로 처리한다 (NPU 세션 하나를 공유). 오디오는 16kHz 모노 16bit 로 받는다고 가정한다 (HA·eval/stt 가 그렇게 보냄).
미리 받아쓰기 (2026-11-23): HA 가 말 끝(무음 0.7초)을 확정하기 전에, 무음 0.3초가 보이면 그때까지의 소리로 받아쓰기를 시작한다.
  HA 의 끝 신호(AudioStop)까지 말소리가 다시 없으면 미리 받아쓴 결과를 돌려주고, 말소리가 다시 나오면 버리고 끝 신호 뒤에 전체를 받아쓴다.
  판정은 HA 와 같은 VAD 로 한다 (router/stt/npu/speculate.py). VAD(pymicro_vad)가 없거나 --no-spec 이면 예전처럼 끝 신호 뒤에만 받아쓴다.
  로그: 끝 신호부터 결과까지의 시간과 미리 받아쓴 결과를 썼는지.
말소리 없음 (2026-12-02): 끝 신호까지 VAD 가 말 시작을 한 번도 보지 못했고(HA 와 같은 기준) 받아쓴 글이 Whisper 가 잡음에서
  지어내는 문구(no_speech_text: '감사합니다', '[...]' 등)면 빈 글자를 돌려준다. 웨이크워드 뒤 아무 말도 안 하면 12초 잡음을
  '감사합니다'로 지어내 "천만에요"라고 답했다(12/02 실사용 2회). 말 시작이 안 잡힌다고 다 버리지 않는 이유: 짧은 "응"도
  말 시작 기준(0.3초)을 못 넘는 일이 잦다(12/01 3회). 빈 글자면 HA 가 'stt-no-text-recognized' 오류를 내고 음성 단말이
  "음성이 감지되지 않았어요."라고 말한다.
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import re
import time
from functools import partial
from pathlib import Path

from wyoming.asr import Transcribe, Transcript
from wyoming.audio import AudioChunk, AudioStop
from wyoming.event import Event
from wyoming.info import AsrModel, AsrProgram, Attribution, Describe, Info
from wyoming.server import AsyncEventHandler, AsyncServer

from router.stt.npu.speculate import Cancelled, EndTracker, default_vad

log = logging.getLogger("siot.stt")

_ATTR = Attribution(name="Qualcomm AI Hub", url="https://huggingface.co/qualcomm/Whisper-Small-Quantized")
INFO = Info(asr=[AsrProgram(name="siot-npu-whisper", description="Whisper-Small-Quantized on QCS6490 NPU", attribution=_ATTR,
                            installed=True, version="0.1", models=[AsrModel(name="whisper-small-w8a16", description="whisper-small",
                            attribution=_ATTR, installed=True, languages=["ko"], version="v0.66.0")])])


# 잡음만 있을 때 Whisper 가 지어내는 글 (12/02 이전 요청 로그: '[감사합니다]' 6, '감사합니다' 9, '[구독과 좋아요는 필수]' 등)
_HALLUCINATED = {"감사합니다", "고맙습니다", "감사드립니다", "시청해주셔서감사합니다", "시청해주셔서고맙습니다", "구독과좋아요부탁드립니다"}


def no_speech_text(text: str) -> bool:
    """말소리가 없었을 때 받아쓴 글이 지어낸 것으로 보이는지 — 괄호로 감싼 글이거나 흔한 인사 문구."""
    t = text.strip()
    return not t or t[0] in "[(" or re.sub(r"[^가-힣]", "", t) in _HALLUCINATED


class Handler(AsyncEventHandler):
    def __init__(self, model, lock: asyncio.Lock, vad_factory, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._model, self._lock, self._vad_factory = model, lock, vad_factory
        self._reset()

    def _reset(self) -> None:
        self._pcm = bytearray()
        self._tracker = EndTracker(self._vad_factory()) if self._vad_factory else None
        self._spec: asyncio.Task | None = None

    async def _transcribe(self, pcm: bytes, cancel=None) -> str:
        async with self._lock:
            return await asyncio.get_running_loop().run_in_executor(None, self._model.transcribe, pcm, cancel)

    def _start_spec(self, n: int) -> None:
        self._drop_spec()
        holder: list[asyncio.Task] = []

        def cancel() -> bool:  # 버려졌으면(지금 미리 받아쓰기 작업이 아니면) 멈춘다 — NPU 스레드에서 불림
            return self._spec is not holder[0]

        holder.append(asyncio.create_task(self._transcribe(bytes(self._pcm[:n]), cancel)))
        self._spec = holder[0]

    def _drop_spec(self) -> None:
        if self._spec is not None:
            old, self._spec = self._spec, None
            old.add_done_callback(lambda t: t.cancelled() or t.exception())  # 버린 작업의 Cancelled 를 조용히 삼킨다

    async def handle_event(self, event: Event) -> bool:
        if Describe.is_type(event.type):
            await self.write_event(INFO.event())
        elif Transcribe.is_type(event.type):
            self._drop_spec()
            self._reset()
        elif AudioChunk.is_type(event.type):
            self._pcm += AudioChunk.from_event(event).audio
            if self._tracker:
                for kind, n in self._tracker.feed(self._pcm):
                    if kind == "spec":
                        self._start_spec(n)
                    else:
                        self._drop_spec()
        elif AudioStop.is_type(event.type):
            t = time.perf_counter()
            text, used = None, False
            if self._spec is not None:
                try:
                    text, used = await self._spec, True
                except Cancelled:
                    text = None
            if text is None:
                text = await self._transcribe(bytes(self._pcm))
                if self._tracker is not None and not self._tracker.started and no_speech_text(text):
                    log.info("말소리 없음 — 지어낸 받아쓰기 버림: %s", text)
                    text = ""
            log.info("받아쓰기 %.2fs (끝 신호 뒤, %s, 소리 %.1fs): %s", time.perf_counter() - t,
                     "미리 받아쓴 결과" if used else ("말소리 없음" if text == "" else "전체"), len(self._pcm) / 32000, text)
            await self.write_event(Transcript(text=text).event())
            return False
        return True


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=10302)
    ap.add_argument("--prompt", default="")
    ap.add_argument("--bundle", default=None, help="모델 묶음 폴더 (기본: Qualcomm 배포본)")
    ap.add_argument("--no-spec", action="store_true", help="미리 받아쓰기 끄기 (끝 신호 뒤에만 받아씀)")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    vad = None if args.no_spec else default_vad()
    log.info("미리 받아쓰기 %s", "켬" if vad else "끔 (VAD 없음 또는 --no-spec)")
    from router.stt.npu.whisper import NpuWhisper  # NPU 런타임은 실행할 때만 (테스트는 가짜 모델)
    model = NpuWhisper(Path(args.bundle), prompt=args.prompt) if args.bundle else NpuWhisper(prompt=args.prompt)
    lock = asyncio.Lock()
    server = AsyncServer.from_uri(f"tcp://0.0.0.0:{args.port}")
    asyncio.run(server.run(partial(Handler, model, lock, vad)))


if __name__ == "__main__":
    main()
