# 루빅파이 3 CPU에서 "D1 운송장 + YuNet(긴 변을 줄여 검사)" 조합 지연을 잰다. bench_board.py와 같은 폴더·사진(frames.npz 25장×3회)·4스레드. 상태: 작업중
import json, statistics, sys, time
from pathlib import Path
import numpy as np
here = Path(__file__).parent; sys.path.insert(0, str(here))
from detectors.label import LabelDetector
from detectors.face import FaceDetector
frames = list(np.load(here / "frames.npz").values())
dets = {"label_640_synth": LabelDetector(model_path=here / "label_yolo11n_640_synth.onnx")}
for s in (None, 768, 640, 512):
    dets[f"yunet_{s or 1024}"] = FaceDetector(model_path=here / "face_detection_yunet_2023mar.onnx", side=s)
def bench(names):
    for f in frames[:3]:
        for n in names: dets[n].detect(f)
    t = []
    for _ in range(3):
        for f in frames:
            s = time.perf_counter()
            for n in names: dets[n].detect(f)
            t.append((time.perf_counter() - s) * 1000)
    t.sort(); return {"p50_ms": round(statistics.median(t), 1), "p95_ms": round(t[int(len(t) * 0.95) - 1], 1)}
for n in dets: print(json.dumps({"single": n, **bench([n])}), flush=True)
for s in (1024, 768, 640, 512): print(json.dumps({"combo": f"label+yunet_{s}", **bench(["label_640_synth", f"yunet_{s}"])}), flush=True)
