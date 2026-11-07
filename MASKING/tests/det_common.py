# 검출기 테스트 공통 도구(test_detectors*.py가 쓴다): 검출기 5종을 만드는 함수, 한 번 만든 검출기 재사용, 공개 데이터 사진 하나 꺼내기, 박스 규격(kind·정수·사진 안) 확인. 상태: 작업중
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from detectors.face import FaceDetector  # noqa: E402
from detectors.label import LabelDetector  # noqa: E402
from detectors.privacy import PrivacyDetector  # noqa: E402
from detectors.text import TextDetector  # noqa: E402
from detectors.text_yolo import TextYoloDetector  # noqa: E402

M = ROOT / "models"
KINDS = {"label", "face", "text"}
FACTORIES = {
    "label": lambda **k: LabelDetector(**k),
    "face": lambda **k: FaceDetector(**k),
    "privacy": lambda **k: PrivacyDetector(**k),
    "text_v4": lambda **k: TextDetector(**k),
    "text_v5": lambda **k: TextDetector(**{"model_path": M / "text_ppocrv5_det.onnx", **k}),
    "text_yolo": lambda **k: TextYoloDetector(**k),
}
_cache = {}


def det(name):
    if name not in _cache:
        _cache[name] = FACTORIES[name]()
    return _cache[name]


def sample(kind):
    from PIL import Image
    base = {"label": ROOT / "data/train_1024/label/valid", "face": ROOT / "data/processed_1024/wider_face/val"}[kind]
    ann = base / "annotations.json"
    if not ann.exists():
        return None
    g = json.loads(ann.read_text(encoding="utf-8"))
    if kind == "face":
        big = {a["image_id"] for a in g["annotations"] if max(a["bbox"][2:]) >= 80 and not a["attributes"]["invalid"]}
        im = next(i for i in g["images"] if i["id"] in big)
    else:
        im = g["images"][0]
    a = np.array(Image.open(base / "images" / im["file_name"]).convert("RGB").crop((0, 0, im["content_width"], im["content_height"])))
    return np.ascontiguousarray(a[:, :, ::-1])


def check_boxes(boxes, img):
    assert isinstance(boxes, list)
    h, w = img.shape[:2]
    for b in boxes:
        assert b.kind in KINDS
        assert all(isinstance(v, (int, np.integer)) for v in (b.x, b.y, b.w, b.h))
        assert b.w > 0 and b.h > 0 and b.x >= 0 and b.y >= 0 and b.x + b.w <= w and b.y + b.h <= h
