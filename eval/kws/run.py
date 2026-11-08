"""웨이크워드 실측 — 녹음 파일을 openWakeWord 로 실시간처럼(80ms 조각) 흘려 감지 여부·최고 점수·CPU 시간을 낸다.

상태: 검증됨 — 2026-11-06 김현민 "헤이 꼬붕" 14개 + 대본 녹음 8분 (eval/results/kws_hey-kkobung-v2_20261106.json)
양성: 웨이크워드만 말한 녹음 폴더 (파일마다 1번) → 재현율. 음성: STT 대본 녹음(웨이크워드 없음) → 오탐 횟수.
파일마다 앞뒤 1초 무음을 붙이고 모델 상태를 초기화한다. 감지는 점수 > 임계값 (한 번 넘으면 1초 무시).
실행 (.venv-kws): python -m eval.kws.run --pos data/stt_audio/kws_hyunmin --neg data/stt_audio/hyunmin data/stt_audio/dongchae
모델: data/kws/hey_kkobung.onnx (+ 같은 폴더의 melspectrogram/embedding_model.onnx, git 제외)
"""
from __future__ import annotations

import argparse
import json
import subprocess
import time
from datetime import datetime
from pathlib import Path

import numpy as np
from openwakeword.model import Model

KWS = Path("data/kws")  # --model-dir 로 바꿈 (예: data/kws_v3)
CHUNK = 1280


def pcm(path: Path) -> np.ndarray:
    out = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                         capture_output=True, check=True).stdout
    pad = np.zeros(16000, np.int16)
    return np.concatenate([pad, np.frombuffer(out, np.int16), pad])


def stream(model: Model, audio: np.ndarray, thr: float) -> tuple[float, int, float]:
    model.reset()
    scores, t0 = [], time.perf_counter()
    for i in range(0, len(audio) - CHUNK + 1, CHUNK):
        scores.append(model.predict(audio[i: i + CHUNK])["hey_kkobung"])
    cpu = (time.perf_counter() - t0) / max(1, len(scores))
    hits, last = 0, -99
    for i, s in enumerate(scores):
        if s > thr and i - last > 12:
            hits, last = hits + 1, i
    return max(scores), hits, cpu


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pos", nargs="*", default=[])
    ap.add_argument("--neg", nargs="*", default=[])
    ap.add_argument("--thr", type=float, nargs="*", default=[0.5, 0.9, 0.95])
    ap.add_argument("--model-dir", default=str(KWS))
    args = ap.parse_args()
    kws = Path(args.model_dir)
    model = Model(wakeword_models=[str(kws / "hey_kkobung.onnx")], inference_framework="onnx",
                  melspec_model_path=str(kws / "melspectrogram.onnx"), embedding_model_path=str(kws / "embedding_model.onnx"))
    res = {"pos": [], "neg": []}
    for kind in ("pos", "neg"):
        for d in getattr(args, kind):
            for f in sorted(Path(d).glob("*.m4a")):
                a = pcm(f)
                peak, _, cpu = stream(model, a, 2.0)
                res[kind].append({"file": f.name, "peak": round(float(peak), 4), "sec": len(a) / 16000,
                                  "hits": {t: stream(model, a, t)[1] for t in args.thr}, "ms_per_frame": round(cpu * 1000, 2)})
    neg_h = sum(r["sec"] for r in res["neg"]) / 3600
    for t in args.thr:
        rec = np.mean([r["hits"][t] > 0 for r in res["pos"]]) if res["pos"] else float("nan")
        fa = sum(r["hits"][t] for r in res["neg"])
        print(f"thr {t}: 재현율 {rec:.3f} ({len(res['pos'])}개), 오탐 {fa}회 / 음성 {neg_h * 60:.1f}분")
    print("양성 최고 점수:", sorted(r["peak"] for r in res["pos"]))
    print("음성 최고 점수 상위:", sorted((r["peak"] for r in res["neg"]), reverse=True)[:5])
    print("80ms 조각당 CPU ms (p50):", np.median([r["ms_per_frame"] for r in res["pos"] + res["neg"]]))
    Path(f"eval/results/kws_{kws.name}_{datetime.now():%Y%m%d_%H%M}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
