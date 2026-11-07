# 루빅파이 3 CPU 지연 측정. 보드 ~/masking_bench에 detectors/, models의 onnx, frames.npz(공개 운송장 평가 25장을 1024로 줄여 BGR로 저장)를 두고 실행한다. 검출기 단독과 조합별로 25장×3회를 재 p50·p95(ms)를 출력한다. 실행: PYTHONPATH=.:<opencv 4.14 .pydeps>:<onnxruntime 폴더> python3 bench_board.py. 상태: 작업중
import json, statistics, sys, time
from pathlib import Path
import numpy as np
here = Path(__file__).parent; sys.path.insert(0, str(here))
from detectors.label import LabelDetector
from detectors.privacy import PrivacyDetector
from detectors.face import FaceDetector
from detectors.text import TextDetector
frames = list(np.load(here / "frames.npz").values())
dets = {"label_640_synth": LabelDetector(model_path=here / "label_yolo11n_640_synth.onnx"),
        "privacy_640": PrivacyDetector(model_path=here / "privacy_yolo11n_640.onnx"),
        "face_yunet_1024": FaceDetector(model_path=here / "face_detection_yunet_2023mar.onnx"),
        "text_480": TextDetector(model_path=here / "text_ppocrv4_det.onnx", side=480)}
combos = {"label+yunet": ["label_640_synth", "face_yunet_1024"], "label+yunet+text": ["label_640_synth", "face_yunet_1024", "text_480"],
          "privacy": ["privacy_640"], "privacy+text": ["privacy_640", "text_480"]}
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
for n in dets: print(json.dumps({"single": n, **bench([n])}))
for c, names in combos.items(): print(json.dumps({"combo": c, **bench(names)}))
