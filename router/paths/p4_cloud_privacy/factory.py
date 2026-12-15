"""P4 경로 조립 — 카메라 설정, 마스킹 검출기, 클라우드 VLM 을 묶는다 (bootstrap 이 부른다).

상태: 검증됨 — 실제 보드 카메라(2026-12-07), tests/test_p4_cloud_privacy.py, tests/test_p4_masking.py
VLM 은 첫 호출 때 만든다 → 키·모델이 없어도 다른 경로는 정상 동작하고, P4 만 'VLM 실패'로 거절된다.
검출기: 운송장 YOLO11n(ft1202g, 실제 택배 사진 603장으로 이어 학습) + YuNet 원래 크기(MASKING/결과보고.md 구성 ① 기반)
+ 기존 바코드·QR 라벨 검출기(안전망, 거의 공짜). 글자 검출기는 넣지 않음 — 현관 사진의 29%까지 가려 택배가 안 보이고 큰 글씨도 82%뿐.
모델 파일이 없으면 검출 단계에서 실패하게 해서, 마스킹 없이 이미지가 나가는 일이 없게 한다.
"""
from __future__ import annotations

import os
from pathlib import Path

from router.common.policy import Policy
from router.common.validator import Validator
from router.config import CONFIG_DIR, ROOT, Settings
from router.core.catalog import Catalog
from router.llm.base import LocalLLM
from router.llm.openrouter import OpenRouterLLM
from router.nlu.lexicon import Lexicon
from router.paths.p4_cloud_privacy.path import CloudPrivacyPath
from MASKING.detectors.face import FaceDetector
from MASKING.detectors.label import LabelDetector
from router.privacy.detectors import CodeDetector
from router.privacy.masker import PrivacyMasker
from router.vision.camera_select import load_cameras, select_camera

FACE_MODEL = ROOT / "models" / "face_detection_yunet_2023mar.onnx"
MASK_MODELS = ROOT / "MASKING" / "models"


class _Missing:
    def __init__(self, err: Exception):
        self._err = err

    def detect(self, img):
        raise self._err


def _load(make):
    try:
        return make()
    except FileNotFoundError as e:
        return _Missing(e)


def build_detectors() -> list:
    return [_load(lambda: LabelDetector(MASK_MODELS / "label_yolo11n_640_ft1202g.onnx")),
            _load(lambda: FaceDetector(MASK_MODELS / "face_detection_yunet_2023mar.onnx")),
            CodeDetector()]


def build_p4(lexicon: Lexicon, catalog: Catalog, policy: Policy, settings: Settings,
             vlm: LocalLLM | None = None) -> CloudPrivacyPath:
    cams, default = load_cameras(Path(os.environ.get("SIOT_CAMERAS", CONFIG_DIR / "cameras.yaml")), settings)  # 테스트는 파일 카메라
    masker = PrivacyMasker(build_detectors())
    cache: list[LocalLLM] = [vlm] if vlm else []

    def vlm_factory() -> LocalLLM:
        if not cache:
            cache.append(OpenRouterLLM(settings.openrouter_key, settings.openrouter_model,
                                       reasoning_effort=settings.openrouter_reasoning))
        return cache[0]

    return CloudPrivacyPath(vlm_factory, lambda text: select_camera(text, lexicon, cams, default),
                            masker, Validator(catalog, policy), lexicon.stt_aliases)
