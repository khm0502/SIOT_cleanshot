"""학습에 안 쓴 평가 문장을 다른 TTS(piper ko_KR-kss)로 읽혀 STT 두 개를 비교한다 — 낯선 단어 개선이 다른 목소리에서도 되는지.

상태: 작업중 — 2026-12-02 작성 (qat-v3 확인용)
문장: eval/corner·eval/safety·eval/stt 의 YAML 에 있는 모든 문장(STT v3 학습 문장 생성에서 뺀 목록과 같다).
  합성은 Qwen3-TTS(학습)와 다른 piper 라서 학습 목소리에 맞춘 효과가 아닌지 볼 수 있다. 실제 사람 목소리는 아니다.
실행: python -m eval.stt.tts_heldout --ports 10300,10302 --labels v2,v3
  합성 음성은 data/stt_audio/tts_heldout/ 에 캐시(git 제외: data/ 는 음성 금지 규칙).
결과: eval/results/stt_tts-heldout_<시각>.json (문장별 받아쓰기, 묶음별 CER, 완전 일치 수)
"""
from __future__ import annotations

import argparse
import asyncio
import glob
import hashlib
import json
import statistics as st
import wave
from datetime import datetime
from pathlib import Path

import numpy as np
import yaml
from wyoming.audio import AudioChunk, AudioStop
from wyoming.client import AsyncTcpClient
from wyoming.tts import Synthesize

from eval.stt.cer import cer
from router.stt.wyoming_stt import WyomingSTT

KEYS = ("text", "input", "q", "utterance", "say", "sentence")
CACHE = Path("data/stt_audio/tts_heldout")


def sentences() -> list[tuple[str, str]]:
    out: dict[str, str] = {}

    def walk(x, src):
        if isinstance(x, dict):
            for k, v in x.items():
                if k in KEYS and isinstance(v, str):
                    out.setdefault(v, src)
                else:
                    walk(v, src)
        elif isinstance(x, list):
            for v in x:
                walk(v, src)
    for f in sorted(glob.glob("eval/**/*.yaml", recursive=True)):
        walk(yaml.safe_load(open(f)), Path(f).parent.name + "/" + Path(f).stem)
    return sorted(out.items(), key=lambda kv: (kv[1], kv[0]))


async def piper(text: str, port: int = 10200) -> bytes:
    """piper 로 합성해 16kHz mono int16 PCM 을 돌려준다."""
    async with AsyncTcpClient("127.0.0.1", port) as c:
        await c.write_event(Synthesize(text=text).event())
        chunks, rate = [], 22050
        while True:
            ev = await c.read_event()
            if ev is None or AudioStop.is_type(ev.type):
                break
            if AudioChunk.is_type(ev.type):
                ch = AudioChunk.from_event(ev)
                chunks.append(ch.audio)
                rate = ch.rate
    a = np.frombuffer(b"".join(chunks), np.int16).astype(np.float32)
    n = int(round(len(a) * 16000 / rate))
    b = np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a)
    return np.clip(b, -32768, 32767).astype(np.int16).tobytes()


def cached(text: str) -> bytes:
    CACHE.mkdir(parents=True, exist_ok=True)
    p = CACHE / (hashlib.sha1(text.encode()).hexdigest()[:16] + ".wav")
    if not p.exists():
        pcm = asyncio.run(piper(text))
        with wave.open(str(p), "wb") as w:
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000), w.writeframes(pcm)
    with wave.open(str(p)) as w:
        return w.readframes(w.getnframes())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ports", default="10300,10302")
    ap.add_argument("--labels", default="v2,v3")
    args = ap.parse_args()
    ports, labels = [int(x) for x in args.ports.split(",")], args.labels.split(",")
    rows = []
    for text, src in sentences():
        pcm = cached(text)
        r = {"src": src, "text": text}
        for port, lab in zip(ports, labels):
            hyp = WyomingSTT(port=port).transcribe(pcm)
            r[lab] = hyp
            r[lab + "_cer"] = round(cer(text, hyp), 4)
        rows.append(r)
    summ = {}
    for lab in labels:
        by: dict[str, list[float]] = {}
        for r in rows:
            by.setdefault(r["src"], []).append(r[lab + "_cer"])
            by.setdefault("all", []).append(r[lab + "_cer"])
        summ[lab] = {k: {"cer": round(st.fmean(v), 4), "perfect": sum(x == 0 for x in v), "n": len(v)} for k, v in by.items()}
    out = Path("eval/results") / f"stt_tts-heldout_{datetime.now():%Y%m%d_%H%M}.json"
    out.write_text(json.dumps({"labels": labels, "summary": summ, "rows": rows}, ensure_ascii=False, indent=1))
    for lab in labels:
        print(lab, summ[lab]["all"])
    print("→", out)


if __name__ == "__main__":
    main()
