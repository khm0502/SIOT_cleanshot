"""발화에서 위치를 찾아 카메라를 고른다 (config/cameras.yaml).

상태: 검증됨 — tests/test_p4_cloud_privacy.py
위치 표현은 lexicon 의 areas 를 쓴다 ('현관' → 현관 카메라). 위치가 없거나 그 위치 카메라가 없으면 default.
카메라가 하나도 없으면 None → P4 는 처리할 수 없음.
"""
from __future__ import annotations

from pathlib import Path

import yaml

from router.config import Settings
from router.nlu.lexicon import Lexicon, find_keys
from router.vision.camera import CameraSource, FileCamera, HACamera, LiveQmmfCamera, QmmfCamera


def load_cameras(path: Path, settings: Settings) -> tuple[dict[str, CameraSource], str | None]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    cams: dict[str, CameraSource] = {}
    for area, c in (raw.get("cameras") or {}).items():
        if c["source"] == "file":
            cams[area] = FileCamera(c.get("name", area), c["path"])
        elif c["source"] == "ha":
            cams[area] = HACamera(c.get("name", area), c["entity_id"], settings.ha_url, settings.ha_token)
        elif c["source"] == "qmmf":
            cls = LiveQmmfCamera if c.get("always_on") else QmmfCamera
            cams[area] = cls(c.get("name", area), int(c.get("camera_id", 0)))
        else:
            raise ValueError(f"cameras.yaml: 모르는 source {c['source']}")
    return cams, raw.get("default")


def select_camera(text: str, lex: Lexicon, cameras: dict[str, CameraSource], default: str | None) -> CameraSource | None:
    for area in find_keys(text, lex.areas):
        if area in cameras:
            return cameras[area]
    return cameras.get(default) if default else None
