"""위성 말 끝 판정 흉내 — HA 실제 VAD(MicroVad + VoiceCommandSegmenter)로 녹음마다 '무음 N초' 끊는 시각을 구한다.

상태: 검증됨 — 2026-11-07 녹음 114개, 무음 0.3초 (Agent.md §9.3.1)
HA 컨테이너 안에서 eval/stt/ha_vad_probe.py 를 돌린다(sudo docker 필요). STT 서버도 같은 MicroVad 로 0.3초 판정을 해 미리 받아쓰기를 시작한다.
녹음 끝에 약한 잡음 2초(TAIL)를 붙여 판정한다 — 실제 마이크는 말 뒤에도 계속 들린다. 보낼 때도 같은 TAIL 을 붙여야 시각이 맞는다.
"""
from __future__ import annotations

import json
import struct
import subprocess
from pathlib import Path

import numpy as np

TAIL = np.random.default_rng(0).normal(0, 30, 32000).astype(np.int16).tobytes()
PROBE = Path(__file__).parents[1] / "stt" / "ha_vad_probe.py"


def endpoint_cuts(pcms: list[bytes], silence: float) -> list[float | None]:
    blob = b"".join(struct.pack("<I", len(p) + len(TAIL)) + p + TAIL for p in pcms)
    out = subprocess.run(["sudo", "-n", "docker", "exec", "-i", "homeassistant", "python3", "-c", PROBE.read_text(encoding="utf-8")],
                         input=blob, capture_output=True, check=True).stdout
    return [r["cuts"][str(silence)] for r in json.loads(out)]
