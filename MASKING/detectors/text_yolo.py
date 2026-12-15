# D3 글자 영역 검출기, YOLO 판. COCO-Text로 글자만(클래스 1개) 학습한 YOLO11n을 D1 운송장 검출기와 같은 방식(1024 회색 채움, onnx 안에서 640으로 축소, coord_scale로 좌표 복원)으로 돌린다.
from pathlib import Path

import numpy as np

from detectors.label import Box, LabelDetector

MODEL = Path(__file__).resolve().parents[1] / "models" / "text_yolo11n_640.onnx"
PAD = 0.5
CONF = 0.1


class TextYoloDetector(LabelDetector):
    KIND = "text"

    def __init__(self, model_path=MODEL, pad=PAD, conf=CONF, threads=4):
        super().__init__(model_path=model_path, pad=0.0, conf=conf, threads=threads)
        self.text_pad = pad

    def detect(self, img: np.ndarray) -> list:
        height, width = img.shape[:2] if img is not None and getattr(img, "ndim", 0) == 3 else (0, 0)
        result = []
        for b in super().detect(img):
            d = b.h * self.text_pad
            x1, y1 = max(0.0, b.x - d), max(0.0, b.y - d)
            x2, y2 = min(float(width), b.x + b.w + d), min(float(height), b.y + b.h + d)
            left, top = int(np.floor(x1)), int(np.floor(y1))
            result.append(Box(left, top, int(np.ceil(x2)) - left, int(np.ceil(y2)) - top, "text", b.score))
        return result
