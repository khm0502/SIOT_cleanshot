# D3 글자 영역 검출기(SPEC §7 규격, 보조 안전망). PaddleOCR PP-OCRv4 모바일 검출 모델(DBNet, RapidOCR onnx 변환본, Apache-2.0)로 BGR 사진(긴 변 1024 이하)을 긴 변 SIDE로 줄여(32의 배수) 글자 확률 지도를 만들고, 기준 이상 연결 영역(글자 픽셀 평균 점수 BOX 이상)의 외곽 사각형을 원래 좌표로 되돌려 글자 높이×PAD만큼 넓혀 돌려준다(DBNet은 글자 영역을 줄여 내놓으므로). 글자를 읽지 않는다. 상태: 미검증
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort

try:
    from router.privacy.boxes import Box
except ImportError:
    from collections import namedtuple
    Box = namedtuple("Box", "x y w h kind score")

MODEL = Path(__file__).resolve().parents[1] / "models" / "text_ppocrv4_det.onnx"
SIDE = 640
BIN = 0.3
BOX = 0.6
MIN_SIDE = 4
PAD = 1.0
THREADS = 4
MEAN = np.array([0.485, 0.456, 0.406], np.float32)
STD = np.array([0.229, 0.224, 0.225], np.float32)


class TextDetector:
    def __init__(self, model_path=MODEL, side=SIDE, box=BOX, pad=PAD, threads=THREADS):
        if not Path(model_path).exists():
            raise FileNotFoundError(f"글자 모델 없음: {model_path}")
        options = ort.SessionOptions()
        if threads:
            options.intra_op_num_threads = threads
        self.session = ort.InferenceSession(str(model_path), options, providers=["CPUExecutionProvider"])
        self.input = self.session.get_inputs()[0].name
        self.side, self.box, self.pad = side, box, pad

    def detect(self, img: np.ndarray) -> list:
        if img is None or img.ndim != 3 or img.shape[2] != 3 or img.dtype != np.uint8:
            raise ValueError("BGR uint8 (H, W, 3) 사진이 아님")
        height, width = img.shape[:2]
        if max(height, width) > 1024:
            raise ValueError(f"긴 변이 1024보다 큼: {width}x{height}")
        s = min(1.0, self.side / max(height, width))
        nw, nh = max(32, round(width * s / 32) * 32), max(32, round(height * s / 32) * 32)
        x = (cv2.resize(img, (nw, nh)).astype(np.float32) / 255.0 - MEAN) / STD
        prob = self.session.run(None, {self.input: np.ascontiguousarray(x.transpose(2, 0, 1)[None])})[0][0, 0]
        n, labels, stats, _ = cv2.connectedComponentsWithStats((prob > BIN).astype(np.uint8), connectivity=8)
        sx, sy = width / nw, height / nh
        result = []
        for k in range(1, n):
            bx, by, bw, bh, _ = stats[k]
            if min(bw, bh) < MIN_SIDE:
                continue
            score = float(prob[labels == k].mean())
            if score < self.box:
                continue
            dx, dy = bh * self.pad, bh * self.pad
            x1, y1 = max(0.0, (bx - dx) * sx), max(0.0, (by - dy) * sy)
            x2, y2 = min(float(width), (bx + bw + dx) * sx), min(float(height), (by + bh + dy) * sy)
            left, top = int(np.floor(x1)), int(np.floor(y1))
            result.append(Box(left, top, int(np.ceil(x2)) - left, int(np.ceil(y2)) - top, "text", score))
        return result
