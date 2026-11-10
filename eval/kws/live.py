"""웨이크워드 실시간 마이크 테스트 — 마이크(XVF3800) 소리를 80ms 조각으로 openWakeWord 에 흘려 감지를 출력한다.

상태: 실험용 — 실제 마이크 첫 연결 확인 (2026-11-10)
XVF3800 은 2채널로 열린다. 어느 채널이 말소리를 잘 받는지 몰라 채널마다 모델을 따로 돌린다(조각당 약 4.5ms라 부담 없음).
녹음은 저장하지 않는다. 0.5초마다 채널별 소리 크기(RMS)와 최고 점수만 출력하고, 감지되면 줄을 따로 찍는다.
실행 (.venv-kws): python -m eval.kws.live --sec 180 [--device plughw:0,0] [--thr 0.95]
"""
from __future__ import annotations

import argparse
import subprocess
import time
from pathlib import Path

import numpy as np
from openwakeword.model import Model

CHUNK = 1280  # 80 ms @ 16 kHz
CH = 2


def load(kws: Path) -> Model:
    return Model(wakeword_models=[str(kws / "hey_kkobung.onnx")], inference_framework="onnx",
                 melspec_model_path=str(kws / "melspectrogram.onnx"), embedding_model_path=str(kws / "embedding_model.onnx"))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--device", default="plughw:0,0")
    ap.add_argument("--sec", type=float, default=180)
    ap.add_argument("--thr", type=float, default=0.95)
    ap.add_argument("--model-dir", default="data/kws")
    args = ap.parse_args()
    models = [load(Path(args.model_dir)) for _ in range(CH)]
    rec = subprocess.Popen(["arecord", "-q", "-D", args.device, "-f", "S16_LE", "-r", "16000", "-c", str(CH), "-t", "raw"],
                           stdout=subprocess.PIPE)
    t0, last_hit = time.monotonic(), [-9.0] * CH
    win_peak, win_rms, n = [0.0] * CH, [0.0] * CH, 0
    print(f"듣는 중 ({args.sec:.0f}초, 임계값 {args.thr}) — '헤이 꼬붕' 이라고 말해 보세요", flush=True)
    try:
        while (now := time.monotonic() - t0) < args.sec:
            buf = rec.stdout.read(CHUNK * CH * 2)
            if len(buf) < CHUNK * CH * 2:
                break
            a = np.frombuffer(buf, np.int16).reshape(-1, CH)
            for c in range(CH):
                s = models[c].predict(a[:, c].copy())["hey_kkobung"]
                win_peak[c] = max(win_peak[c], s)
                win_rms[c] = max(win_rms[c], float(np.sqrt((a[:, c].astype(np.float64) ** 2).mean())))
                if s > args.thr and now - last_hit[c] > 1.0:
                    last_hit[c] = now
                    print(f"[{now:6.1f}s] *** 감지 ch{c} 점수 {s:.3f}", flush=True)
            n += 1
            if n % 6 == 0:
                cols = "  ".join(f"ch{c} 크기 {win_rms[c]:5.0f} 점수 {win_peak[c]:.2f}" for c in range(CH))
                print(f"[{now:6.1f}s] {cols}", flush=True)
                win_peak, win_rms = [0.0] * CH, [0.0] * CH
    finally:
        rec.terminate()


if __name__ == "__main__":
    main()
