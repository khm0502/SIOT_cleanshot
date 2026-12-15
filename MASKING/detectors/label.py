# D1 운송장 검출기(SPEC §7 규격). BGR 사진(긴 변 1024 이하)을 학습 때처럼 1024x1024 왼쪽 위에 놓고 오른쪽·아래를 회색(114)으로 채워 onnxruntime으로 YOLO11n을 돌린다. 작은 입력 모델은 onnx 안에서 줄이고 메타데이터 coord_scale로 좌표를 되돌린다. 찾은 박스를 가로·세로 각 15%씩 사방으로 넓혀(PAD) 사진 안으로 잘라 돌려준다. 모델 파일이 없거나 입력이 잘못되면 예외를 던진다(빈 목록 금지). onnxruntime·numpy만 쓴다. 상태: 미검증(공개 데이터 valid 22장만 확인, 현관 사진·루빅파이 미확인)
from pathlib import Path

import numpy as np
import onnxruntime as ort

try:
    from router.privacy.boxes import Box
except ImportError:
    from collections import namedtuple
    Box = namedtuple("Box", "x y w h kind score")

MODEL = Path(__file__).resolve().parents[1] / "models" / "label_yolo11n_640_synth.onnx"
SIZE = 1024
PAD = 0.085  # 2026-12-08 현장: 가림이 너무 넓어 박스 크기를 90%로 (가로·세로 1.30배 → 1.17배). 전에는 0.15
CONF = 0.25
IOU = 0.5
THREADS = 4


def nms(boxes, scores, iou):
    order, keep = scores.argsort()[::-1], []
    while order.size:
        i = order[0]
        keep.append(i)
        x1 = np.maximum(boxes[i, 0], boxes[order[1:], 0])
        y1 = np.maximum(boxes[i, 1], boxes[order[1:], 1])
        x2 = np.minimum(boxes[i, 2], boxes[order[1:], 2])
        y2 = np.minimum(boxes[i, 3], boxes[order[1:], 3])
        inter = np.clip(x2 - x1, 0, None) * np.clip(y2 - y1, 0, None)
        area = (boxes[:, 2] - boxes[:, 0]) * (boxes[:, 3] - boxes[:, 1])
        order = order[1:][inter / (area[i] + area[order[1:]] - inter + 1e-9) < iou]
    return keep


class LabelDetector:
    KIND = "label"

    def __init__(self, model_path=MODEL, pad=PAD, conf=CONF, threads=THREADS):
        if not Path(model_path).exists():
            raise FileNotFoundError(f"운송장 모델 없음: {model_path}")
        options = ort.SessionOptions()
        if threads:
            options.intra_op_num_threads = threads
        self.session = ort.InferenceSession(str(model_path), options, providers=["CPUExecutionProvider"])
        self.input = self.session.get_inputs()[0].name
        self.scale = float(self.session.get_modelmeta().custom_metadata_map.get("coord_scale", 1.0))
        self.pad, self.conf = pad, conf

    def detect(self, img: np.ndarray) -> list:
        if img is None or img.ndim != 3 or img.shape[2] != 3 or img.dtype != np.uint8:
            raise ValueError("BGR uint8 (H, W, 3) 사진이 아님")
        height, width = img.shape[:2]
        if max(height, width) > SIZE:
            raise ValueError(f"긴 변이 {SIZE}보다 큼: {width}x{height}")
        canvas = np.full((SIZE, SIZE, 3), 114, dtype=np.uint8)
        canvas[:height, :width] = img[:, :, ::-1]
        blob = np.ascontiguousarray(canvas.transpose(2, 0, 1)[None], dtype=np.float32) / 255.0
        out = self.session.run(None, {self.input: blob})[0][0]
        scores = out[4]
        mask = scores >= self.conf
        if not mask.any():
            return []
        cx, cy, w, h = out[:4, mask] * self.scale
        xyxy = np.stack([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2], axis=1)
        keep = nms(xyxy, scores[mask], IOU)
        result = []
        for (x1, y1, x2, y2), score in zip(xyxy[keep], scores[mask][keep]):
            dx, dy = (x2 - x1) * self.pad, (y2 - y1) * self.pad
            x1, y1 = max(0.0, x1 - dx), max(0.0, y1 - dy)
            x2, y2 = min(float(width), x2 + dx), min(float(height), y2 + dy)
            if x2 > x1 and y2 > y1:
                left, top = int(np.floor(x1)), int(np.floor(y1))
                result.append(Box(left, top, int(np.ceil(x2)) - left, int(np.ceil(y2)) - top, self.KIND, float(score)))
        return result
