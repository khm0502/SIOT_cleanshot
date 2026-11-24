"""미리 받아쓰기 검증 — 녹음마다 HA 실제 VAD 로 '미리 받아쓸 시점'과 'HA 가 끊는 시점(무음 0.7초)'을 구해,
미리 받아쓴 결과가 HA 가 끊은 소리 전체를 받아쓴 결과와 같은지, 끝 신호 전에 얼마나 일찍 시작하는지 잰다.

상태: 검증됨 — 2026-11-24 녹음 114개 (김현민 58·정동채 56, 휴대폰 녹음):
  기본(무음 0.3초, 버림 기준 0.5): 미리 받아쓴 결과 사용 111, 그중 108개가 전체 결과와 같음, 끝 신호보다 중앙값 0.40초 먼저 시작.
  다른 3개는 무음 뒤쪽 잡음 길이에 Whisper 가 흔들린 것(2개 나빠짐, 1개 띄어쓰기만 다름). 버림 기준을 0.2·0.05 로 낮춰도,
  미리 받아쓸 소리 끝에 무음을 이어 붙여 길이를 맞춰도 다른 문장 수가 줄지 않았다(어느 쪽이 꾸준히 낫지 않음) → 기본값 유지.
VAD 확률은 HA 컨테이너 안 MicroVad 로 낸다(sudo docker 필요, STT 서버와 같은 1.0.1). 판정은 router/stt/npu/speculate.py 그대로.
받아쓰기는 운영 STT 서버(:10300)로 한다. 녹음 끝에 약한 잡음 2초를 붙인다 (eval/stt/vad_sim.py 와 같음).
실행: python -m eval.stt.speculate_sim
"""
from __future__ import annotations

import json
import struct
import subprocess

import numpy as np

from eval.stt.cer import cer
from eval.stt.vad_sim import clips
from router.stt.npu.speculate import FRAME, EndTracker
from router.stt.wyoming_stt import WyomingSTT

PROBE = r'''
import sys, json, struct
from pymicro_vad import MicroVad
from homeassistant.components.assist_pipeline.vad import VoiceCommandSegmenter
data = sys.stdin.buffer.read(); off = 0; out = []
while off < len(data):
    n = struct.unpack("<I", data[off:off+4])[0]; off += 4
    pcm = data[off:off+n]; off += n
    vad = MicroVad(); probs = [vad.Process10ms(pcm[i:i+320]) for i in range(0, len(pcm) - 319, 320)]
    seg = VoiceCommandSegmenter(silence_seconds=0.7); cut = None
    for k, p in enumerate(probs):
        if not seg.process(0.01, p):
            cut = k + 1; break
    out.append({"probs": probs, "cut": cut})
print(json.dumps(out))
'''


class ListVad:
    def __init__(self, probs):
        self._it = iter(probs)

    def Process10ms(self, frame):
        return next(self._it)


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--silence", type=float, default=0.3)
    ap.add_argument("--resume", type=float, default=0.5)
    args = ap.parse_args()
    cs = clips()
    tail = np.random.default_rng(0).normal(0, 30, 32000).astype(np.int16).tobytes()
    pcms = [p + tail for _, _, p in cs]
    blob = b"".join(struct.pack("<I", len(p)) + p for p in pcms)
    sim = json.loads(subprocess.run(["sudo", "-n", "docker", "exec", "-i", "homeassistant", "python3", "-c", PROBE],
                                    input=blob, capture_output=True, check=True).stdout)
    stt = WyomingSTT(port=10300)
    used, resumed, none, same, worse, leads, rows = 0, 0, 0, 0, [], [], []
    for (spk, ref, _), pcm, r in zip(cs, pcms, sim):
        if r["cut"] is None:
            none += 1
            continue
        audio = pcm[: r["cut"] * FRAME]
        t = EndTracker(ListVad(r["probs"]), args.silence, args.resume)
        spec = None
        for kind, n in t.feed(audio):
            spec = n if kind == "spec" else None
        if spec is None:
            resumed += 1
            continue
        used += 1
        leads.append((len(audio) - spec) / 32000)
        a, b = stt.transcribe(audio[:spec]), stt.transcribe(audio)
        if a == b:
            same += 1
        else:
            worse.append((spk, ref, a, b, cer(ref, a) - cer(ref, b)))
    print(f"[무음 {args.silence}초, 버림 기준 확률 > {args.resume}]")
    print(f"녹음 {len(cs)}개: 미리 받아쓴 결과 사용 {used}, 말이 다시 나와 전체 받아쓰기 {resumed}, HA 가 못 끊음 {none}")
    print(f"미리 받아쓴 결과 = 전체 결과: {same}/{used}")
    print(f"끝 신호보다 먼저 시작한 시간: 중앙값 {np.median(leads):.2f}초 (최소 {min(leads):.2f}, 최대 {max(leads):.2f})")
    for spk, ref, a, b, d in worse:
        print(f"  다름 [{spk}] 정답 '{ref}'\n     미리: '{a}'\n     전체: '{b}'  (CER 차이 {d:+.3f})")


if __name__ == "__main__":
    main()
