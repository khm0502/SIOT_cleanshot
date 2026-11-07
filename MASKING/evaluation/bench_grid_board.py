# 루빅파이 3 CPU에서 "운송장·얼굴 찾는 방법 7가지 × 글자 찾는 방법 5가지" 35개 조합의 사진 1장 처리 시간을 모두 같은 조건(frames.npz 25장×3회, 4스레드)으로 잰다. 검출기 단독 시간도 함께 잰다. 결과는 JSON 한 줄씩. 상태: 작업중
import json, statistics, sys, time
from pathlib import Path
import numpy as np
here = Path(__file__).parent; sys.path.insert(0, str(here))
from detectors.label import LabelDetector
from detectors.face import FaceDetector
from detectors.privacy import PrivacyDetector
from detectors.text import TextDetector
from detectors.text_yolo import TextYoloDetector
frames = list(np.load(here / "frames.npz").values())
yn = here / "face_detection_yunet_2023mar.onnx"
D = {"label": LabelDetector(model_path=here / "label_yolo11n_640_synth.onnx"),
     "yunet1024": FaceDetector(model_path=yn), "yunet768": FaceDetector(model_path=yn, side=768),
     "yunet640": FaceDetector(model_path=yn, side=640), "yunet512": FaceDetector(model_path=yn, side=512),
     "A": PrivacyDetector(model_path=here / "privacy_yolo11n_640.onnx"),
     "B": PrivacyDetector(model_path=here / "privacy_yolo11n_640_all.onnx"),
     "C": PrivacyDetector(model_path=here / "privacy_yolo11n_640_rep.onnx"),
     "v4_480": TextDetector(model_path=here / "text_ppocrv4_det.onnx", side=480),
     "v5_480": TextDetector(model_path=here / "text_ppocrv5_det.onnx", side=480),
     "v5_640": TextDetector(model_path=here / "text_ppocrv5_det.onnx", side=640),
     "ours": TextYoloDetector(model_path=here / "text_yolo11n_640.onnx")}
ROWS = {"label+yunet1024": ["label", "yunet1024"], "label+yunet768": ["label", "yunet768"], "label+yunet640": ["label", "yunet640"],
        "label+yunet512": ["label", "yunet512"], "A": ["A"], "B": ["B"], "C": ["C"]}
COLS = {"none": [], "v4_480": ["v4_480"], "v5_480": ["v5_480"], "v5_640": ["v5_640"], "ours": ["ours"]}
def bench(names):
    for f in frames[:3]:
        for n in names: D[n].detect(f)
    t = []
    for _ in range(3):
        for f in frames:
            s = time.perf_counter()
            for n in names: D[n].detect(f)
            t.append((time.perf_counter() - s) * 1000)
    t.sort(); return {"p50_ms": round(statistics.median(t), 1), "p95_ms": round(t[int(len(t) * 0.95) - 1], 1)}
for n in D: print(json.dumps({"single": n, **bench([n])}), flush=True)
for r, a in ROWS.items():
    for c, b in COLS.items():
        print(json.dumps({"row": r, "col": c, **bench(a + b)}), flush=True)
