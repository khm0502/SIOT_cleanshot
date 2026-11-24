"""미리 받아쓰기 (2026-11-23) — 가짜 VAD·가짜 모델로 판정과 서버 동작을 확인한다 (NPU·녹음 없음).

상태: 검증됨 (전부 통과)
"""
import asyncio

from wyoming.asr import Transcribe, Transcript
from wyoming.audio import AudioChunk, AudioStop

from router.stt.npu.server import Handler
from router.stt.npu.speculate import FRAME, Cancelled, EndTracker


class ScriptVad:
    """프레임 첫 바이트를 말소리 확률(×100)로 쓴다."""
    def Process10ms(self, frame: bytes) -> float:
        return frame[0] / 100


def frames(*runs: tuple[int, int]) -> bytes:
    """(확률×100, 프레임 수) 묶음들 → PCM."""
    return b"".join(bytes([p]) * FRAME * n for p, n in runs)


def test_spec_after_short_silence_and_dropped_on_new_speech():
    t = EndTracker(ScriptVad(), silence=0.3)
    pcm = bytearray(frames((90, 50), (10, 30)))
    assert t.feed(pcm) == [("spec", FRAME * 80)]
    pcm += frames((10, 20))
    assert t.feed(pcm) == []           # 무음이 더 와도 다시 시작하지 않는다
    pcm += frames((90, 1))
    assert t.feed(pcm) == [("speech", FRAME * 101)]
    pcm += frames((10, 30))
    assert t.feed(pcm) == [("spec", FRAME * 131)]


def test_no_spec_before_speech_starts():
    t = EndTracker(ScriptVad(), silence=0.3)
    assert t.feed(frames((10, 100))) == []


def test_partial_frames_wait_for_more_audio():
    t = EndTracker(ScriptVad(), silence=0.3)
    pcm = bytearray(frames((90, 40), (10, 29)) + bytes([10]) * (FRAME // 2))
    assert t.feed(pcm) == []
    pcm += bytes([10]) * (FRAME // 2)
    assert t.feed(pcm) == [("spec", FRAME * 70)]


class FakeModel:
    def __init__(self):
        self.calls: list[int] = []

    def transcribe(self, pcm: bytes, cancel=None) -> str:
        if cancel is not None and cancel():
            raise Cancelled
        self.calls.append(len(pcm))
        return f"{len(pcm) // FRAME}프레임"


def run(chunks: list[bytes]) -> tuple[str, FakeModel]:
    async def go():
        model = FakeModel()
        h = Handler(model, asyncio.Lock(), ScriptVad, reader=None, writer=None)
        out = []

        async def write_event(e):
            out.append(e)
        h.write_event = write_event
        await h.handle_event(Transcribe().event())
        for c in chunks:
            await h.handle_event(AudioChunk(rate=16000, width=2, channels=1, audio=c).event())
            await asyncio.sleep(0)
        await h.handle_event(AudioStop().event())
        return Transcript.from_event(out[-1]).text, model
    return asyncio.run(go())


def test_server_returns_spec_result_when_only_silence_followed():
    text, model = run([frames((90, 50)), frames((10, 30)), frames((10, 40))])
    assert text == "80프레임" and model.calls == [FRAME * 80]  # 끝 신호 뒤 다시 받아쓰지 않음


def test_server_retranscribes_everything_when_speech_resumed():
    text, model = run([frames((90, 50)), frames((10, 30)), frames((90, 20)), frames((10, 10))])
    assert text == "110프레임" and model.calls[-1] == FRAME * 110


def test_server_without_vad_behaves_as_before():
    async def go():
        model = FakeModel()
        h = Handler(model, asyncio.Lock(), None, reader=None, writer=None)
        out = []

        async def write_event(e):
            out.append(e)
        h.write_event = write_event
        await h.handle_event(Transcribe().event())
        await h.handle_event(AudioChunk(rate=16000, width=2, channels=1, audio=frames((90, 50), (10, 70))).event())
        await h.handle_event(AudioStop().event())
        return Transcript.from_event(out[-1]).text, model.calls
    assert asyncio.run(go()) == ("120프레임", [FRAME * 120])
