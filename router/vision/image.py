"""이미지 바이트 ↔ 배열 변환, 크기 제한, 전송용 인코딩.

상태: 검증됨 — tests/test_p4_cloud_privacy.py
전송 전에 긴 변을 max_side 로 줄인다 (클라우드 비용·지연 감소, 원본 해상도 유출 방지).
인코딩은 JPEG, 결과는 data URL (OpenAI 호환 image_url 형식).
"""
from __future__ import annotations

import base64

import cv2
import numpy as np


def decode(data: bytes) -> np.ndarray:
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("이미지를 읽을 수 없음")
    return img


def limit_size(img: np.ndarray, max_side: int) -> np.ndarray:
    h, w = img.shape[:2]
    scale = max_side / max(h, w)
    return img if scale >= 1 else cv2.resize(img, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA)


def encode_jpeg(img: np.ndarray, quality: int = 85) -> bytes:
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise ValueError("JPEG 인코딩 실패")
    return buf.tobytes()


def jpeg_data_url(jpeg: bytes) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()


def to_data_url(img: np.ndarray, quality: int = 85) -> str:
    return jpeg_data_url(encode_jpeg(img, quality))


def from_data_url(url: str) -> np.ndarray:
    return decode(base64.b64decode(url.split(",", 1)[1]))
