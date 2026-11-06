"""말 끝 감지 대기(HA VAD 무음 시간) 설정 비교 — 녹음을 HA 실제 VAD 로 돌려 설정별 '중간 잘림'과 '말 끝 → 판정' 시간을 낸다.

상태: 검증됨 — 2026-11-06 김현민 58 + 정동채 56조각: 0.25초에서도 단어 손실 0 (Agent.md §6.2)
HA 설정값: relaxed 1.25 / default 0.7 / aggressive 0.25초 (위성마다 'Finished speaking detection'). 0.4·0.5 는 비교용.
잘림 판정: 끊은 시각 뒤에 말소리(확률 > 0.5)가 남으면 잘림 → 잘린 음성을 STT(:10300)로 받아써 정답과 비교.
녹음 끝에 2초 약한 잡음을 붙인다(실제 마이크는 말 뒤에도 계속 들림). 정동채 조각은 0.6초 무음으로 잘라 만든 것이라 문장 안 쉼이 0.6초보다 짧은 쪽으로 치우쳐 있다.
실행 (sudo docker 필요): python -m eval.stt.vad_sim
"""
from __future__ import annotations

import json
import struct
import subprocess
from pathlib import Path

import numpy as np
import yaml

from eval.stt.align import phone_order
from eval.stt.audio import to_pcm16k
from eval.stt.cer import cer
from eval.stt.segment import split
from router.config import EVAL_DIR
from router.stt.wyoming_stt import WyomingSTT

DATA = EVAL_DIR.parent / "data" / "stt_audio"
SETTINGS = ["0.25", "0.3", "0.4", "0.5", "0.7", "1.25"]


def clips() -> list[tuple[str, str, bytes]]:
    sents = yaml.safe_load((EVAL_DIR / "stt" / "script.yaml").read_text(encoding="utf-8"))["sentences"]
    out = [("hyunmin", s["text"], to_pcm16k(f)) for f, s in zip(sorted((DATA / "hyunmin").glob("*.m4a"), key=phone_order), sents)]
    rows = json.loads(sorted((EVAL_DIR / "results").glob("stt_ha-npu-qat-v2-dongchae_*.json"))[-1].read_text(encoding="utf-8"))["rows"]
    segs = [p for f in sorted((DATA / "dongchae").glob("*.m4a")) for p in split(to_pcm16k(f))]
    out += [("dongchae", r["ref"], p) for r, p in zip(rows, segs) if r["ref"]]
    return out


def main() -> None:
    cs = clips()
    tail = np.random.default_rng(0).normal(0, 30, 32000).astype(np.int16).tobytes()
    blob = b"".join(struct.pack("<I", len(p) + len(tail)) + p + tail for _, _, p in cs)
    probe = (Path(__file__).parent / "ha_vad_probe.py").read_text(encoding="utf-8")
    sim = json.loads(subprocess.run(["sudo", "-n", "docker", "exec", "-i", "homeassistant", "python3", "-c", probe],
                                    input=blob, capture_output=True, check=True).stdout)
    stt = WyomingSTT(port=10300)
    for s in SETTINGS:
        waits, cut = [], []
        for (spk, ref, p), r in zip(cs, sim):
            c, e = r["cuts"][s], r["speech_end"]
            if c is None or e is None:
                continue
            if c < e - 0.05:
                cut.append((spk, ref, stt.transcribe(p[: int(c * 16000) * 2]), cer(ref, stt.transcribe(p))))
            else:
                waits.append(c - e)
        lost = [x for x in cut if cer(x[1], x[2]) > x[3]]
        print(f"무음 {s}초: 잘림 표시 {len(cut)}/{len(cs)}, 그중 받아쓰기가 나빠진 것 {len(lost)}, 말 끝→판정 p50 {np.median(waits):.2f}초")
        for spk, ref, hyp, _ in lost:
            print(f"   {spk}: {ref} → {hyp}")


if __name__ == "__main__":
    main()
