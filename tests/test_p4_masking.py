"""P4 마스킹 검출기 연결 — factory 가 정동채 검출기(MASKING/detectors)를 쓰는지, 모델이 없으면 막히는지, 샘플에서 실제로 가리는지.

상태: 검증됨 — 2026-11-07 루빅파이 (모델 파일이 없으면 실제 검출 검사는 건너뜀: MASKING/models 는 git 제외)
"""
import cv2
import numpy as np
import pytest

from MASKING.detectors.face import FaceDetector
from MASKING.detectors.label import LabelDetector
from router.config import EVAL_DIR
from router.paths.p4_cloud_privacy import factory
from router.privacy.masker import PrivacyMasker
from router.vision.image import limit_size

SAMPLE = EVAL_DIR / "p4" / "images" / "entry_parcel_sample.jpg"
HAVE_MODELS = (factory.MASK_MODELS / "label_yolo11n_640_synth.onnx").exists()


def test_missing_model_blocks_masking(monkeypatch, tmp_path):
    monkeypatch.setattr(factory, "MASK_MODELS", tmp_path)
    masker = PrivacyMasker(factory.build_detectors())
    with pytest.raises(FileNotFoundError):
        masker.mask(np.zeros((100, 100, 3), np.uint8))


@pytest.mark.skipif(not HAVE_MODELS, reason="MASKING/models 없음")
def test_detectors_used_and_sample_masked():
    dets = factory.build_detectors()
    assert isinstance(dets[0], LabelDetector) and isinstance(dets[1], FaceDetector)
    img = limit_size(cv2.imread(str(SAMPLE)), 1024)
    masked, report = PrivacyMasker(dets).mask(img)
    assert report.counts().get("label", 0) >= 1 and report.counts().get("face", 0) >= 1
    assert dets[1].detect(masked) == []
    assert dets[0].detect(masked) == []
