"""가린 영역 채우기 — 원본과 무관한 무작위 블록 노이즈로 교체한다.

상태: 검증됨 — tests/test_p4_privacy.py, tests/test_p4_cloud_privacy.py (원본과 상관관계 없음 확인)
원본 위에 노이즈를 '더하지' 않고 '교체'한다. 더하면 노이즈 제거로 원본이 복원될 수 있다 (2026-11-06 결정).
노이즈는 BLOCK px 단위 블록이다 — 픽셀 단위 노이즈는 JPEG 압축에서 뭉개져 다른 무늬로 보일 수 있다.
난수는 매번 새로 뽑는다 (원본 픽셀에서 유도하지 않는다).
"""
from __future__ import annotations

import numpy as np

BLOCK = 4


def noise_patch(h: int, w: int, rng: np.random.Generator | None = None) -> np.ndarray:
    rng = rng or np.random.default_rng()
    small = rng.integers(0, 256, size=(-(-h // BLOCK), -(-w // BLOCK), 3), dtype=np.uint8)
    return np.repeat(np.repeat(small, BLOCK, axis=0), BLOCK, axis=1)[:h, :w]
