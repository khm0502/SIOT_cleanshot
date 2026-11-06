"""긴 녹음을 문장 단위로 자르기 — 무음 구간(에너지 기준)으로 나눈다. 한 파일에 여러 문장을 이어 읽은 녹음용.

상태: 검증됨 — 2026-11-06 정동채 녹음 5파일 → 57조각 (58문장 중 이어 읽은 1쌍만 붙음)
30ms 프레임 RMS 가 (조용한 쪽 10% 분위수 × FACTOR) 보다 낮으면 무음. 무음이 GAP_S 이상 이어지면 자른다.
앞뒤로 PAD_S 를 붙이고, MIN_S 보다 짧은 조각(잡음·숨소리)은 버린다.
"""
from __future__ import annotations

import numpy as np

from eval.stt.audio import RATE

FRAME = int(0.03 * RATE)
FACTOR, GAP_S, PAD_S, MIN_S = 4.0, 0.6, 0.2, 0.5


def split(pcm: bytes) -> list[bytes]:
    x = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
    n = len(x) // FRAME
    rms = np.sqrt((x[: n * FRAME].reshape(n, FRAME) ** 2).mean(axis=1)) + 1e-3
    voiced = rms > np.quantile(rms, 0.1) * FACTOR
    segs, start, quiet = [], None, 0
    for i, v in enumerate(voiced):
        if v:
            start, quiet = (i if start is None else start), 0
        elif start is not None:
            quiet += 1
            if quiet * 0.03 >= GAP_S:
                segs.append((start, i - quiet + 1))
                start, quiet = None, 0
    if start is not None:
        segs.append((start, n))
    pad = int(PAD_S / 0.03)
    out = []
    for a, b in segs:
        if (b - a) * 0.03 >= MIN_S:
            a, b = max(0, a - pad), min(n, b + pad)
            out.append(x[a * FRAME: b * FRAME].astype(np.int16).tobytes())
    return out
