"""Wyoming STT 클라이언트 — 16kHz 모노 PCM 을 Whisper 서버(Wyoming :10300)에 보내 받아 적은 텍스트를 받는다.

상태: 검증됨 — 2026-11-06 녹음 58개 받아쓰기·대조 (eval/results/stt_whisper-small_phone-quiet_20261106.json)
HA Assist 파이프라인이 쓰는 것과 같은 Whisper 컨테이너에 직접 붙는다 (STT 측정·디버깅용, 나중에 위성 없이 테스트할 때도 사용).
프로토콜: transcribe → audio-start → audio-chunk… → audio-stop → transcript 이벤트 수신.
"""
from __future__ import annotations

import asyncio

from wyoming.asr import Transcribe, Transcript
from wyoming.audio import AudioChunk, AudioStart, AudioStop
from wyoming.client import AsyncTcpClient

RATE, WIDTH, CHANNELS = 16000, 2, 1
CHUNK = 3200


class WyomingSTT:
    def __init__(self, host: str = "127.0.0.1", port: int = 10300, language: str = "ko", timeout: float = 60.0):
        self._host, self._port, self._lang, self._timeout = host, port, language, timeout

    async def _run(self, pcm: bytes) -> str:
        async with AsyncTcpClient(self._host, self._port) as client:
            await client.write_event(Transcribe(language=self._lang).event())
            await client.write_event(AudioStart(rate=RATE, width=WIDTH, channels=CHANNELS).event())
            for i in range(0, len(pcm), CHUNK):
                await client.write_event(AudioChunk(rate=RATE, width=WIDTH, channels=CHANNELS, audio=pcm[i:i + CHUNK]).event())
            await client.write_event(AudioStop().event())
            while True:
                event = await client.read_event()
                if event is None:
                    raise ConnectionError("STT 서버가 연결을 끊음")
                if Transcript.is_type(event.type):
                    return Transcript.from_event(event).text.strip()

    def transcribe(self, pcm: bytes) -> str:
        return asyncio.run(asyncio.wait_for(self._run(pcm), self._timeout))
