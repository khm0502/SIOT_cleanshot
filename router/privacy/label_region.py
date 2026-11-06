"""송장 라벨 영역 찾기 — 코드(QR·바코드)를 품고 있는 밝은 스티커 영역 전체를 찾는다.

상태: 기준선(임시) — 합성 이미지에서만 동작 확인. 실제 송장 사진에는 맞지 않을 가능성이 높다 (MASKING/SPEC.md 로 대체 예정)
코드 주변의 이름·주소·전화번호는 위치가 라벨마다 달라서, 코드 기준 대칭 확장으로는 글자를 놓친다(2026-11-06 확인).
방법: 코드의 흰 칸 = 라벨 종이 색이므로, 코드 안 밝기 상위값을 '종이 밝기'로 재고 그보다 PAPER_MARGIN 이내로 밝은 곳만 라벨로 본다.
      (고정 임계값은 배경 벽까지, ROI Otsu 는 벽+라벨을 한 덩어리로 잡아 상자 전체를 가렸음 — 2026-11-06 확인)
      닫힘 연산으로 글자 구멍을 메운 뒤, 코드 중심을 포함하는 가장 작은 외곽선을 라벨로 본다.
못 찾으면 코드 영역을 사방 FALLBACK_SCALE 배로 넓혀 가린다 (덜 가리는 것보다 더 가리는 쪽).
"""
from __future__ import annotations

import cv2
import numpy as np

from router.privacy.boxes import Box

ROI_SCALE = 6.0
FALLBACK_SCALE = 3.0
PAD = 1.06
PAPER_MARGIN = 30


def _paper_level(img: np.ndarray, code: Box) -> float:
    gray = cv2.cvtColor(img[code.y:code.y + code.h, code.x:code.x + code.w], cv2.COLOR_BGR2GRAY)
    return float(np.percentile(gray, 90))


def _bright_regions(roi: np.ndarray, k: int, paper: float) -> list[tuple[int, int, int, int]]:
    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
    _, bright = cv2.threshold(gray, max(0.0, paper - PAPER_MARGIN), 255, cv2.THRESH_BINARY)
    closed = cv2.morphologyEx(bright, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
    contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    return [cv2.boundingRect(c) for c in contours]


def label_box(img: np.ndarray, code: Box) -> Box:
    r = code.expand(ROI_SCALE, ROI_SCALE, img.shape)
    roi = img[r.y:r.y + r.h, r.x:r.x + r.w]
    cx, cy = code.x + code.w / 2 - r.x, code.y + code.h / 2 - r.y
    k = max(5, min(code.w, code.h) // 3)
    fits = [(w * h, x, y, w, h) for x, y, w, h in _bright_regions(roi, k, _paper_level(img, code))
            if x <= cx <= x + w and y <= cy <= y + h and code.w * code.h < w * h < 0.9 * r.w * r.h]
    if not fits:
        b = code.expand(FALLBACK_SCALE, FALLBACK_SCALE, img.shape)
        return Box(b.x, b.y, b.w, b.h, "label")
    _, x, y, w, h = min(fits)
    return Box(r.x + x, r.y + y, w, h, "label").expand(PAD, PAD, img.shape)
