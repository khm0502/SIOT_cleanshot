"""미리 받아쓰기 시점 판정 — HA 가 말 끝(무음 0.7초)을 확정하기 전에, 무음 0.3초에서 받아쓰기를 미리 시작할지 정한다.

상태: 검증됨 (가짜 VAD) — tests/test_stt_speculate.py. 녹음 검증은 eval/stt/speculate_sim.py
배경 (2026-11-23): HA 는 말하는 동안 소리를 STT 서버로 실시간으로 넘기지만, 서버는 HA 가 끝 신호(AudioStop)를 줄 때까지
받아 두기만 했다. 끝 신호는 무음 0.7초 뒤에 오고, 받아쓰기는 그때부터 약 0.74초가 걸린다.
여기서는 HA 와 같은 VAD(pymicro_vad.MicroVad, HA 와 같은 1.0.1)로 10ms 마다 말소리 확률을 보고,
- 말이 시작된 뒤(확률 > 0.2 가 누적 0.3초, HA VoiceCommandSegmenter 와 같은 기준) 확률 ≤ 0.5 인 프레임이 연속 SPEC_SILENCE 초면 'spec' (미리 받아쓰기 시작)
- 그 뒤 확률 > 0.5 프레임이 하나라도 나오면 'speech' (미리 받아쓴 것은 버림 → 다시 무음이 쌓이면 또 'spec')
HA 도 확률 > 0.5 만 말소리로 보므로, 'spec' 이후 말소리 프레임이 없으면 HA 가 끊을 때까지 들어온 소리는 HA 기준으로도 무음이다.
"""
from __future__ import annotations

from typing import Callable, Protocol

FRAME = 320  # 10ms, 16kHz 16bit 모노
SPEC_SILENCE = 0.3
START_SPEECH = 0.3       # HA VoiceCommandSegmenter.speech_seconds
BEFORE_THRESHOLD = 0.2   # HA before_command_speech_threshold
IN_THRESHOLD = 0.5       # HA in_command_speech_threshold


class Cancelled(Exception):
    """미리 받아쓰기를 중간에 멈춤 (말이 다시 시작됨). NpuWhisper.transcribe(cancel=…) 가 던진다."""


class Vad(Protocol):
    def Process10ms(self, frame: bytes) -> float: ...


def default_vad() -> Callable[[], Vad] | None:
    """HA 와 같은 VAD. 설치돼 있지 않으면 None (미리 받아쓰기를 끈다)."""
    try:
        from pymicro_vad import MicroVad
    except ImportError:
        return None
    return MicroVad


class EndTracker:
    def __init__(self, vad: Vad, silence: float = SPEC_SILENCE, resume: float = IN_THRESHOLD):
        self._vad = vad
        self._resume = resume  # 미리 받아쓰기 뒤 이 확률을 넘는 프레임이 오면 버린다
        self._need = round(silence * 100)
        self._start_left = round(START_SPEECH * 100)
        self.started = False
        self._quiet = 0
        self.speculating = False
        self._pos = 0  # 처리한 바이트 수

    def feed(self, pcm: bytes | bytearray) -> list[tuple[str, int]]:
        """지금까지 쌓인 소리 전체(pcm)를 받아, 새로 들어온 10ms 프레임들을 처리한다.
        돌려주는 것: [('spec', 미리 받아쓸 바이트 길이) | ('speech', 위치)] — 순서대로."""
        events = []
        while self._pos + FRAME <= len(pcm):
            p = self._vad.Process10ms(bytes(pcm[self._pos:self._pos + FRAME]))
            self._pos += FRAME
            if not self.started:
                if p > BEFORE_THRESHOLD:
                    self._start_left -= 1
                    self.started = self._start_left <= 0
                continue
            if p > (self._resume if self.speculating else IN_THRESHOLD):
                self._quiet = 0
                if self.speculating:
                    self.speculating = False
                    events.append(("speech", self._pos))
            else:
                self._quiet += 1
                if self._quiet == self._need and not self.speculating:
                    self.speculating = True
                    events.append(("spec", self._pos))
        return events
