"""Whisper 입력 log-mel 을 빠르게 — transformers WhisperFeatureExtractor 와 비트까지 같은 결과 (2026-12-01).

상태: 검증됨 — 녹음 63개 + 경계 4개(빈 소리·10샘플·30초 초과·30초 직전)에서 HF 결과와 최대 차이 0, 양자화 입력도 모두 같음
  (scratchpad 비교, tests/test_stt_mel.py 는 .venv-npu 에서 돈다).
왜: HF 구현은 30초로 0을 채운 소리를 3001개 프레임 반복문으로 FFT 한다 → 받아쓰기마다 약 80ms (Rubik Pi CPU).
  여기서는 (1) 프레임을 한 번에 FFT 하고 (2) 말소리 뒤 0만 있는 프레임은 계산하지 않는다(FFT·멜 결과가 0 → 바닥값 1e-10).
  자료형 순서는 HF 와 같게: float32 소리 → reflect 패딩 → float64 FFT → complex64 저장 → float64 크기² → 멜 → log10 → float32.
  → 약 7ms.
"""
from __future__ import annotations

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

N_SAMPLES, N_FFT, HOP = 480000, 400, 160
N_FRAMES = 1 + N_SAMPLES // HOP  # center 패딩 뒤 프레임 수 (3001), 마지막 하나는 버린다


def hann(n: int = N_FFT) -> np.ndarray:
    """transformers.audio_utils.window_function(n, 'hann') (periodic) 와 같다."""
    return np.hanning(n + 1)[:-1].astype(np.float64)


class LogMel:
    def __init__(self, mel_filters: np.ndarray):
        self._melt = np.asarray(mel_filters).T  # (80, 201)
        self._win = hann()

    def __call__(self, audio: np.ndarray) -> np.ndarray:
        """audio: float32 [-1, 1] 16kHz. 돌려주는 것: (1, 80, 3000) float32 — HF input_features 와 같음."""
        a = np.asarray(audio[:N_SAMPLES], np.float32)
        n = len(a)
        x = np.zeros(N_SAMPLES, np.float32)
        x[:n] = a
        x = np.pad(x, N_FFT // 2, mode="reflect").astype(np.float64)
        # 프레임 i 는 원래 소리 [160i-200, 160i+200) — 160i-200 >= n 이면 모두 0 (끝의 reflect 도 0)
        used = N_FRAMES if n >= N_SAMPLES - N_FFT else min(N_FRAMES, -(-(n + N_FFT // 2) // HOP) + 1)
        frames = sliding_window_view(x, N_FFT)[::HOP][:used]
        spec = np.fft.rfft(frames * self._win, n=N_FFT).astype(np.complex64)
        power = (np.abs(spec, dtype=np.float64) ** 2).T
        mel = np.full((self._melt.shape[0], N_FRAMES), 1e-10)
        mel[:, :used] = np.maximum(1e-10, np.dot(self._melt, power))
        log = np.asarray(np.log10(mel), np.float32)[:, :-1]
        log = np.maximum(log, log.max() - 8.0)
        return ((log + 4.0) / 4.0)[None]
