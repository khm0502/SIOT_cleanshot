# 루빅파이 3 CPU에서 D3 글자 검출기 v4·v5를 입력 480·640으로 재고, 통합 모델과 합친 지연도 잰다. bench_board.py와 같은 폴더(~/masking_bench)·같은 사진(frames.npz 25장×3회)·4스레드. 상태: 작업중
import json, statistics, sys, time
from pathlib import Path
import numpy as np
here = Path(__file__).parent; sys.path.insert(0, str(here))
from detectors.privacy import PrivacyDetector
from detectors.text import TextDetector
frames = list(np.load(here / "frames.npz").values())
dets = {"privacy_640": PrivacyDetector(model_path=here / "privacy_yolo11n_640.onnx")}
for v in ("v4", "v5"):
    for side in (480, 640):
        dets[f"text_{v}_{side}"] = TextDetector(model_path=here / f"text_ppocr{v}_det.onnx", side=side)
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
for n in dets:
    if n.startswith("text"): print(json.dumps({"single": n, **bench([n])}), flush=True)
for n in ("text_v5_480", "text_v5_640"): print(json.dumps({"combo": f"privacy+{n}", **bench(["privacy_640", n])}), flush=True)
