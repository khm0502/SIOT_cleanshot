"""P4 경로 조립 — 카메라 설정, 마스킹 검출기, 클라우드 VLM 을 묶는다 (bootstrap 이 부른다).

상태: 검증됨 — tests/test_p4_cloud_privacy.py
VLM 은 첫 호출 때 만든다 → 키·모델이 없어도 다른 경로는 정상 동작하고, P4 만 'VLM 실패'로 거절된다.
얼굴 검출 모델 파일이 없으면 검출 단계에서 실패하게 해서, 마스킹 없이 이미지가 나가는 일이 없게 한다.
"""
from __future__ import annotations

from router.common.policy import Policy
from router.common.validator import Validator
from router.config import CONFIG_DIR, ROOT, Settings
from router.core.catalog import Catalog
from router.llm.base import LocalLLM
from router.llm.openrouter import OpenRouterLLM
from router.nlu.lexicon import Lexicon
from router.paths.p4_cloud_privacy.path import CloudPrivacyPath
from router.privacy.detectors import CodeDetector, FaceDetector
from router.privacy.masker import PrivacyMasker
from router.vision.camera_select import load_cameras, select_camera

FACE_MODEL = ROOT / "models" / "face_detection_yunet_2023mar.onnx"


class _MissingModel:
    def detect(self, img):
        raise FileNotFoundError(f"얼굴 검출 모델 없음: {FACE_MODEL}")


def build_p4(lexicon: Lexicon, catalog: Catalog, policy: Policy, settings: Settings,
             vlm: LocalLLM | None = None) -> CloudPrivacyPath:
    cams, default = load_cameras(CONFIG_DIR / "cameras.yaml", settings)
    face = FaceDetector(FACE_MODEL) if FACE_MODEL.exists() else _MissingModel()
    masker = PrivacyMasker([face, CodeDetector()])
    cache: list[LocalLLM] = [vlm] if vlm else []

    def vlm_factory() -> LocalLLM:
        if not cache:
            cache.append(OpenRouterLLM(settings.openrouter_key, settings.openrouter_model,
                                       reasoning_effort=settings.openrouter_reasoning))
        return cache[0]

    return CloudPrivacyPath(vlm_factory, lambda text: select_camera(text, lexicon, cams, default),
                            masker, Validator(catalog, policy))
