"""카메라 소스 — 스냅샷 1장을 JPEG/PNG 바이트로 돌려준다.

상태: 검증됨 (FileCamera) — tests/test_p4_cloud_privacy.py. HACamera 는 실제 카메라 연결 후
FileCamera: 파일을 카메라처럼 쓴다 (실제 카메라가 없는 지금의 검증용, Agent.md 결정 15).
HACamera:   HA camera_proxy API (`/api/camera_proxy/<entity_id>`). 실제 카메라를 붙이면 이것으로 바꾼다.
어느 카메라를 쓸지는 config/cameras.yaml 에서 위치(area)별로 정한다 → router/vision/camera_select.py
"""
from __future__ import annotations

import urllib.error
import urllib.request
from pathlib import Path
from typing import Protocol

from router.config import ROOT
from router.core.errors import HAError


class CameraSource(Protocol):
    name: str

    def snapshot(self) -> bytes: ...


class FileCamera:
    def __init__(self, name: str, path: str):
        self.name = name
        self._path = Path(path) if Path(path).is_absolute() else ROOT / path

    def snapshot(self) -> bytes:
        return self._path.read_bytes()


class HACamera:
    def __init__(self, name: str, entity_id: str, base_url: str, token: str | None, timeout: float = 5.0):
        self.name = name
        self._url = f"{base_url.rstrip('/')}/api/camera_proxy/{entity_id}"
        self._token = token
        self._timeout = timeout

    def snapshot(self) -> bytes:
        req = urllib.request.Request(self._url, headers={"Authorization": f"Bearer {self._token}"})
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as r:
                return r.read()
        except (urllib.error.URLError, TimeoutError) as e:
            raise HAError(f"카메라 스냅샷 실패 {self.name}: {e}") from e
