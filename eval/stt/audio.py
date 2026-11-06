"""녹음 파일(m4a·mp3·wav …) → STT 입력 형식(16kHz, 모노, 16bit PCM) 변환.

상태: 검증됨 — 2026-11-06 녹음 58개 받아쓰기·대조 (eval/results/stt_whisper-small_phone-quiet_20261106.json)
ffmpeg 로 디코딩한다 (루빅파이에 설치돼 있음). 스테레오는 모노로 섞는다.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

RATE = 16000


def to_pcm16k(path: Path) -> bytes:
    cmd = ["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-"]
    out = subprocess.run(cmd, capture_output=True, check=True)
    return out.stdout


def seconds(pcm: bytes) -> float:
    return len(pcm) / (RATE * 2)
