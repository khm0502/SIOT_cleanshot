"""개인정보 영역 검출기 — 얼굴(YuNet), 송장 라벨(QR·1D 바코드를 품은 스티커 전체).

상태: 기준선(임시) — 합성 이미지에서만 동작 확인. 실데이터 미검증. 실데이터 학습 검출기로 교체 예정 (MASKING/SPEC.md)
FaceDetector: OpenCV YuNet (models/face_detection_yunet_2023mar.onnx, OpenCV Zoo, MIT). 검출 영역을 1.4배로 키운다.
CodeDetector: QR 은 ArUco 기반 검출기를 쓴다 (OpenCV 5.0 기본 QRCodeDetector.detectMulti 는 실패, 2026-11-06 확인).
              코드를 찾으면 그 코드를 품은 라벨 전체를 가린다 → router/privacy/label_region.py
한계: 코드 없이 글자만 있는 라벨, 손글씨 주소는 못 잡는다 → 글자 영역 검출기는 이후 추가 대상.
"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from router.privacy.boxes import Box
from router.privacy.label_region import label_box

FACE_SCALE = 1.4
cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)


class FaceDetector:
    def __init__(self, model_path: Path, score_threshold: float = 0.6):
        self._det = cv2.FaceDetectorYN.create(str(model_path), "", (320, 320), score_threshold)

    def detect(self, img: np.ndarray) -> list[Box]:
        h, w = img.shape[:2]
        self._det.setInputSize((w, h))
        _, faces = self._det.detect(img)
        if faces is None:
            return []
        return [Box(int(f[0]), int(f[1]), int(f[2]), int(f[3]), "face", float(f[-1])).expand(FACE_SCALE, FACE_SCALE, img.shape)
                for f in faces]


class CodeDetector:
    def __init__(self):
        self._qr = cv2.QRCodeDetectorAruco()
        self._bar = cv2.barcode.BarcodeDetector()

    def codes(self, img: np.ndarray) -> list[Box]:
        found = []
        for det in (self._qr.detectMulti, self._bar.detect):
            ok, pts = det(img)
            if ok and pts is not None:
                found += [Box.from_points(p, "code") for p in pts]
        return found

    def detect(self, img: np.ndarray) -> list[Box]:
        return list(dict.fromkeys(label_box(img, c) for c in self.codes(img)))
