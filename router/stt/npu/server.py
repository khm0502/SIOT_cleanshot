"""NPU Whisper Wyoming 서버 — HA 의 Whisper 컨테이너(:10300)와 같은 프로토콜로 NPU Whisper 를 내놓는다.

상태: 검증됨 — 2026-11-06 녹음 58문장 (eval/results/stt_npu-small-q_*, stt_npu-small-q-mini_*)
실행 (.venv-npu): python -m router.stt.npu.server --port 10302 [--bundle data/npu/<묶음>] [--prompt "침실, 거실, …"]
요청 하나씩 차례로 처리한다 (NPU 세션 하나를 공유). 오디오는 16kHz 모노 16bit 로 받는다고 가정한다 (HA·eval/stt 가 그렇게 보냄).
"""
from __future__ import annotations

import argparse
import asyncio
from functools import partial
from pathlib import Path

from wyoming.asr import Transcribe, Transcript
from wyoming.audio import AudioChunk, AudioStop
from wyoming.event import Event
from wyoming.info import AsrModel, AsrProgram, Attribution, Describe, Info
from wyoming.server import AsyncEventHandler, AsyncServer

from router.stt.npu.whisper import NpuWhisper

_ATTR = Attribution(name="Qualcomm AI Hub", url="https://huggingface.co/qualcomm/Whisper-Small-Quantized")
INFO = Info(asr=[AsrProgram(name="siot-npu-whisper", description="Whisper-Small-Quantized on QCS6490 NPU", attribution=_ATTR,
                            installed=True, version="0.1", models=[AsrModel(name="whisper-small-w8a16", description="whisper-small",
                            attribution=_ATTR, installed=True, languages=["ko"], version="v0.66.0")])])


class Handler(AsyncEventHandler):
    def __init__(self, model: NpuWhisper, lock: asyncio.Lock, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._model, self._lock, self._pcm = model, lock, bytearray()

    async def handle_event(self, event: Event) -> bool:
        if Describe.is_type(event.type):
            await self.write_event(INFO.event())
        elif Transcribe.is_type(event.type):
            self._pcm.clear()
        elif AudioChunk.is_type(event.type):
            self._pcm += AudioChunk.from_event(event).audio
        elif AudioStop.is_type(event.type):
            async with self._lock:
                text = await asyncio.get_running_loop().run_in_executor(None, self._model.transcribe, bytes(self._pcm))
            await self.write_event(Transcript(text=text).event())
            return False
        return True


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=10302)
    ap.add_argument("--prompt", default="")
    ap.add_argument("--bundle", default=None, help="모델 묶음 폴더 (기본: Qualcomm 배포본)")
    args = ap.parse_args()
    model = NpuWhisper(Path(args.bundle), prompt=args.prompt) if args.bundle else NpuWhisper(prompt=args.prompt)
    lock = asyncio.Lock()
    server = AsyncServer.from_uri(f"tcp://0.0.0.0:{args.port}")
    asyncio.run(server.run(partial(Handler, model, lock)))


if __name__ == "__main__":
    main()
