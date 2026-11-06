"""테스트 공용 도우미.

상태: 검증됨
unrelated: 마스킹한 영역이 원본과 무관한지 — 원본과 다르고(80% 이상 픽셀), 밝기 상관계수 |r| < 0.2, 값이 넓게 퍼져 있음(노이즈).
"""
import numpy as np


def unrelated(masked: np.ndarray, original: np.ndarray) -> bool:
    a = masked.astype(float).mean(axis=2).ravel()
    b = original.astype(float).mean(axis=2).ravel()
    changed = (np.abs(masked.astype(int) - original.astype(int)).max(axis=2) > 20).mean()
    r = np.corrcoef(a, b)[0, 1] if a.std() > 0 and b.std() > 0 else 0.0
    return changed > 0.8 and abs(r) < 0.2 and a.std() > 25
