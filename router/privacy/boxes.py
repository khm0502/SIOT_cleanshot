"""가릴 영역(Box)과 영역 확장.

상태: 검증됨 — tests/test_p4_cloud_privacy.py
expand: 중심을 유지한 채 가로·세로를 배율만큼 키우고 이미지 경계로 자른다.
얼굴은 머리카락·윤곽까지, 송장은 코드 주변에 인쇄된 이름·주소·전화번호까지 덮으려고 키운다.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Box:
    x: int
    y: int
    w: int
    h: int
    kind: str
    score: float = 1.0

    def expand(self, sx: float, sy: float, shape: tuple[int, ...]) -> "Box":
        cx, cy = self.x + self.w / 2, self.y + self.h / 2
        w, h = self.w * sx, self.h * sy
        x0, y0 = max(0, round(cx - w / 2)), max(0, round(cy - h / 2))
        x1, y1 = min(shape[1], round(cx + w / 2)), min(shape[0], round(cy + h / 2))
        return Box(x0, y0, x1 - x0, y1 - y0, self.kind, self.score)

    @classmethod
    def from_points(cls, pts: np.ndarray, kind: str) -> "Box":
        p = np.asarray(pts).reshape(-1, 2)
        x0, y0 = p.min(axis=0)
        x1, y1 = p.max(axis=0)
        return cls(int(x0), int(y0), int(x1 - x0), int(y1 - y0), kind)
