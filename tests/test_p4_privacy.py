"""P4 개인정보 마스킹 — 이미지 처리, 영역 확장, 얼굴·송장 마스킹, 카메라 선택.

상태: 검증됨 (전부 통과)
핵심 검사: 마스킹 뒤 얼굴·코드가 다시 검출되지 않고, 송장 스티커 전체가 원본과 무관한 노이즈로 바뀌었으며, 택배 상자는 여전히 보이는가.
"""
import cv2
import numpy as np
import pytest

from router.config import EVAL_DIR
from router.paths.p4_cloud_privacy.factory import FACE_MODEL
from router.privacy.boxes import Box
from router.privacy.detectors import CodeDetector, FaceDetector
from router.privacy.masker import PrivacyMasker
from router.vision.camera import FileCamera
from router.vision.camera_select import select_camera
from router.vision.image import from_data_url, limit_size, to_data_url
from tests.helpers import unrelated

IMAGES = EVAL_DIR / "p4" / "images"
STICKER = (slice(350, 540), slice(560, 830))


@pytest.fixture(scope="module")
def sample():
    return cv2.imread(str(IMAGES / "entry_parcel_sample.jpg"))


@pytest.fixture(scope="module")
def masker():
    return PrivacyMasker([FaceDetector(FACE_MODEL), CodeDetector()])


def test_image_roundtrip_and_resize(sample):
    small = limit_size(sample, 640)
    assert max(small.shape[:2]) == 640
    assert from_data_url(to_data_url(small)).shape == small.shape


def test_box_expand_and_points():
    b = Box(10, 10, 20, 20, "face").expand(2.0, 2.0, (100, 100, 3))
    assert (b.x, b.y, b.w, b.h) == (0, 0, 40, 40)
    assert Box.from_points(np.array([[5, 7], [25, 7], [25, 17], [5, 17]]), "code") == Box(5, 7, 20, 10, "code")


def test_face_masked_on_real_photo(masker):
    img = cv2.imread(str(IMAGES / "astronaut.png"))
    masked, report = masker.mask(img)
    assert report.counts().get("face") == 1
    assert FaceDetector(FACE_MODEL).detect(masked) == []


def test_label_fully_masked_but_parcel_still_visible(sample, masker):
    masked, report = masker.mask(sample)
    assert report.counts() == {"face": 1, "label": 3}
    assert unrelated(masked[STICKER], sample[STICKER])
    assert CodeDetector().codes(masked) == []
    assert (masked[330:560, 520:860] == sample[330:560, 520:860]).all(axis=2).mean() > 0.1


def test_select_camera(lex):
    cams = {"현관": FileCamera("현관 카메라", "eval/p4/images/entry_parcel_sample.jpg")}
    assert select_camera("현관에 택배 왔어?", lex, cams, None).name == "현관 카메라"
    assert select_camera("택배 왔어?", lex, cams, "현관").name == "현관 카메라"
    assert select_camera("택배 왔어?", lex, {}, None) is None




def test_noise_patch_is_blocky_random_and_sized():
    from router.privacy.fill import BLOCK, noise_patch
    a, b = noise_patch(10, 13), noise_patch(10, 13)
    assert a.shape == (10, 13, 3) and a.dtype == np.uint8
    assert (a[:BLOCK, :BLOCK] == a[0, 0]).all()
    assert not np.array_equal(a, b)
