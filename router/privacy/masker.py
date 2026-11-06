"""개인정보 마스킹 — 검출기들이 찾은 영역을 무작위 노이즈로 교체한 사본과 보고를 돌려준다.

상태: 검증됨 — tests/test_p4_privacy.py
채우기는 router/privacy/fill.py (원본과 무관한 블록 노이즈로 교체, 더하기 아님). 원본 배열은 바꾸지 않는다.
검출기에서 예외가 나면 그대로 던진다 → P4 는 이미지를 보내지 않고 거절한다.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Protocol

import numpy as np

from router.privacy.boxes import Box
from router.privacy.fill import noise_patch


class Detector(Protocol):
    def detect(self, img: np.ndarray) -> list[Box]: ...


@dataclass
class MaskReport:
    boxes: list[Box] = field(default_factory=list)

    def counts(self) -> dict[str, int]:
        return dict(Counter(b.kind for b in self.boxes))


class PrivacyMasker:
    def __init__(self, detectors: list[Detector]):
        self._detectors = detectors

    def mask(self, img: np.ndarray) -> tuple[np.ndarray, MaskReport]:
        boxes = [b for d in self._detectors for b in d.detect(img)]
        out = img.copy()
        for b in boxes:
            out[b.y:b.y + b.h, b.x:b.x + b.w] = noise_patch(b.h, b.w)
        return out, MaskReport(boxes)
