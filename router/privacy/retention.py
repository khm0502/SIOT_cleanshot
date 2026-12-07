"""원본 이미지 보관 — 요청 하나가 끝나면(답변 성공·실패 모두) 원본 카메라 이미지를 메모리에서 지운다 (Agent.md §12 결정).

상태: 검증됨 — tests/test_p4_cloud_privacy.py (답변 후·거절 후 모두 0 으로 덮였는지)
원본은 처음부터 디스크·요청 로그·trace 에 쓰지 않는다(메모리에서만). 이 모듈은 '답변이 끝나면 폐기'를 명시적으로 지킨다:
스냅샷 바이트는 받자마자 가변 버퍼(bytearray)로 옮기고, 원본에서 나온 배열(디코드·축소·마스킹 전후)을 등록해 두었다가
with 블록이 끝날 때 전부 0 으로 덮고 참조를 버린다. 카메라가 준 불변 bytes 사본은 덮을 수 없어 참조만 끊는다(GC). 보드 카메라는 bytearray 를 줘서 그것까지 덮는다.
"""
from __future__ import annotations

import numpy as np


class RawImageHold:
    def __init__(self, data: bytes | bytearray):
        # bytearray 는 복사하지 않고 그대로 받는다 → 덮으면 카메라가 준 버퍼 자체가 지워진다 (QmmfCamera)
        self.buffer = data if isinstance(data, bytearray) else bytearray(data)
        self._arrays: list[np.ndarray] = []
        self.discarded = False

    def keep(self, arr: np.ndarray) -> np.ndarray:
        self._arrays.append(arr)
        return arr

    def discard(self) -> None:
        self.buffer[:] = bytes(len(self.buffer))
        for a in self._arrays:
            a.fill(0)
        self._arrays.clear()
        self.discarded = True

    def __enter__(self) -> "RawImageHold":
        return self

    def __exit__(self, *exc) -> None:
        self.discard()
