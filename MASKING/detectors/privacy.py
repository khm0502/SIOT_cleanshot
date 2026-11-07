# 운송장+얼굴 통합 검출기(SPEC §7 규격). YOLO11n 하나(클래스 0 label, 1 face)를 onnxruntime으로 돌린다. 입력은 BGR 사진(긴 변 1024 이하)이고 1024x1024 왼쪽 위에 놓아 회색(114)으로 채운 뒤 모델 안에서 640으로 줄인다. 클래스마다 점수 기준과 여유 폭(박스를 사방으로 넓히는 비율)을 따로 둔다. 모델이 없거나 입력이 잘못되면 예외를 던진다. 상태: 미검증
from pathlib import Path

import numpy as np
import onnxruntime as ort

try:
    from router.privacy.boxes import Box
except ImportError:
    from collections import namedtuple
    Box = namedtuple("Box", "x y w h kind score")

from detectors.label import nms

MODEL = Path(__file__).resolve().parents[1] / "models" / "privacy_yolo11n_640.onnx"
SIZE = 1024
KINDS = ("label", "face")
CONF = {"label": 0.25, "face": 0.1}
PAD = {"label": 0.15, "face": 0.6}
IOU = 0.5
THREADS = 4


class PrivacyDetector:
    def __init__(self, model_path=MODEL, conf=None, pad=None, threads=THREADS):
        if not Path(model_path).exists():
            raise FileNotFoundError(f"통합 모델 없음: {model_path}")
        options = ort.SessionOptions()
        if threads:
            options.intra_op_num_threads = threads
        self.session = ort.InferenceSession(str(model_path), options, providers=["CPUExecutionProvider"])
        self.input = self.session.get_inputs()[0].name
        self.scale = float(self.session.get_modelmeta().custom_metadata_map.get("coord_scale", 1.0))
        self.conf, self.pad = {**CONF, **(conf or {})}, {**PAD, **(pad or {})}

    def raw(self, img, floor=0.05):
        if img is None or img.ndim != 3 or img.shape[2] != 3 or img.dtype != np.uint8:
            raise ValueError("BGR uint8 (H, W, 3) 사진이 아님")
        height, width = img.shape[:2]
        if max(height, width) > SIZE:
            raise ValueError(f"긴 변이 {SIZE}보다 큼: {width}x{height}")
        canvas = np.full((SIZE, SIZE, 3), 114, dtype=np.uint8)
        canvas[:height, :width] = img[:, :, ::-1]
        out = self.session.run(None, {self.input: np.ascontiguousarray(canvas.transpose(2, 0, 1)[None], dtype=np.float32) / 255.0})[0][0]
        result = []
        for k, kind in enumerate(KINDS):
            scores = out[4 + k]
            mask = scores >= floor
            if not mask.any():
                continue
            cx, cy, w, h = out[:4, mask] * self.scale
            xyxy = np.stack([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2], axis=1)
            for i in nms(xyxy, scores[mask], IOU):
                result.append((kind, *xyxy[i].tolist(), float(scores[mask][i])))
        return result

    def detect(self, img: np.ndarray) -> list:
        found = self.raw(img)  # 입력 검사를 먼저 한다
        height, width = img.shape[:2]
        result = []
        for kind, x1, y1, x2, y2, score in found:
            if score < self.conf[kind]:
                continue
            dx, dy = (x2 - x1) * self.pad[kind], (y2 - y1) * self.pad[kind]
            x1, y1 = max(0.0, x1 - dx), max(0.0, y1 - dy)
            x2, y2 = min(float(width), x2 + dx), min(float(height), y2 + dy)
            if x2 > x1 and y2 > y1:
                left, top = int(np.floor(x1)), int(np.floor(y1))
                result.append(Box(left, top, int(np.ceil(x2)) - left, int(np.ceil(y2)) - top, kind, score))
        return result
