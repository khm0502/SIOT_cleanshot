# 루빅파이 3 CPU에서 최종 후보 구성의 합계 지연을 한 번에 잰다. ① 운송장 따로 + YuNet(1024·768·512), ② 운송장·얼굴 한 모델(3차), 각각에 D3 글자(YOLO 글자 / PP-OCRv5 480)를 붙인 경우. 같은 사진(frames.npz 25장×3회)·4스레드. 상태: 작업중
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
D = {"label": LabelDetector(model_path=here / "label_yolo11n_640_synth.onnx"),
     "yunet1024": FaceDetector(model_path=here / "face_detection_yunet_2023mar.onnx"),
     "yunet768": FaceDetector(model_path=here / "face_detection_yunet_2023mar.onnx", side=768),
     "yunet512": FaceDetector(model_path=here / "face_detection_yunet_2023mar.onnx", side=512),
     "privacy_rep": PrivacyDetector(model_path=here / "privacy_yolo11n_640_rep.onnx"),
     "text_yolo": TextYoloDetector(model_path=here / "text_yolo11n_640.onnx"),
     "text_v5_480": TextDetector(model_path=here / "text_ppocrv5_det.onnx", side=480)}
C = {"text_yolo": ["text_yolo"], "privacy_rep": ["privacy_rep"],
     "label+yunet1024": ["label", "yunet1024"], "label+yunet768": ["label", "yunet768"], "label+yunet512": ["label", "yunet512"],
     "privacy_rep+text_yolo": ["privacy_rep", "text_yolo"], "privacy_rep+text_v5_480": ["privacy_rep", "text_v5_480"],
     "label+yunet1024+text_yolo": ["label", "yunet1024", "text_yolo"], "label+yunet512+text_yolo": ["label", "yunet512", "text_yolo"],
     "label+yunet1024+text_v5_480": ["label", "yunet1024", "text_v5_480"], "label+yunet512+text_v5_480": ["label", "yunet512", "text_v5_480"]}
if len(sys.argv) > 1:
    C = {k: v for k, v in C.items() if k in sys.argv[1:]}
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
for c, names in C.items(): print(json.dumps({"combo": c, **bench(names)}), flush=True)
