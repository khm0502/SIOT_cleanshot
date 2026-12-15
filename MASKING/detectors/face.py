# D2 얼굴 검출기(SPEC §7 규격). OpenCV YuNet(face_detection_yunet_2023mar.onnx, opencv_zoo, MIT)으로 BGR 사진(긴 변 1024 이하)을 원래 크기 그대로 검사하고, 찾은 박스를 중심 기준 SCALE배로 키워 사진 안으로 잘라 돌려준다. 모델이 없거나 입력이 잘못되면 예외를 던진다. 상태: 미검증
from pathlib import Path

import cv2
import numpy as np

try:
    from router.privacy.boxes import Box
except ImportError:
    from collections import namedtuple
    Box = namedtuple("Box", "x y w h kind score")

MODEL = Path(__file__).resolve().parents[1] / "models" / "face_detection_yunet_2023mar.onnx"
SIZE = 1024
SCALE = 2.0  # 2026-12-08 현장: 가림이 너무 넓어 약 90%로 (전에는 2.2)
CONF = 0.3
NMS = 0.3
THREADS = 4


class FaceDetector:
    def __init__(self, model_path=MODEL, scale=SCALE, conf=CONF, threads=THREADS, side=None):
        if not Path(model_path).exists():
            raise FileNotFoundError(f"얼굴 모델 없음: {model_path}")
        if threads:
            cv2.setNumThreads(threads)
        buf = np.fromfile(str(model_path), dtype=np.uint8)  # 파일을 직접 읽어 넘김: OpenCV는 윈도우에서 한글 경로를 못 읽음
        self.net = cv2.FaceDetectorYN.create("onnx", buf, np.array([], np.uint8), (320, 320), conf, NMS, 5000)
        self.scale, self.side = scale, side  # side: 긴 변을 이 값으로 줄여 검사(빠르게). None이면 원래 크기

    def raw(self, img):
        if img is None or img.ndim != 3 or img.shape[2] != 3 or img.dtype != np.uint8:
            raise ValueError("BGR uint8 (H, W, 3) 사진이 아님")
        height, width = img.shape[:2]
        if max(height, width) > SIZE:
            raise ValueError(f"긴 변이 {SIZE}보다 큼: {width}x{height}")
        r = 1.0
        if self.side and max(height, width) > self.side:
            r = self.side / max(height, width)
            img = cv2.resize(img, (round(width * r), round(height * r)), interpolation=cv2.INTER_AREA)
        self.net.setInputSize((img.shape[1], img.shape[0]))
        _, faces = self.net.detect(img)
        return [] if faces is None else [(float(f[0]) / r, float(f[1]) / r, float(f[2]) / r, float(f[3]) / r, float(f[14])) for f in faces]

    def detect(self, img: np.ndarray) -> list:
        found = self.raw(img)  # 입력 검사를 먼저 한다
        height, width = img.shape[:2]
        result = []
        for x, y, w, h, score in found:
            cx, cy, s = x + w / 2, y + h / 2, self.scale / 2
            x1, y1 = max(0.0, cx - w * s), max(0.0, cy - h * s)
            x2, y2 = min(float(width), cx + w * s), min(float(height), cy + h * s)
            if x2 > x1 and y2 > y1:
                left, top = int(np.floor(x1)), int(np.floor(y1))
                result.append(Box(left, top, int(np.ceil(x2)) - left, int(np.ceil(y2)) - top, "face", score))
        return result
