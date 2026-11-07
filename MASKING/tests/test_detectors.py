# 검출기 6종(D1 운송장, D2 YuNet, D1+D2 통합, D3 PP-OCRv4·v5·우리 글자 YOLO)이 SPEC §7 규칙을 지키는지 확인한다: kind 값, 박스가 사진 안의 양수 크기 정수인지, 모델 파일이 없거나 입력이 잘못되면 예외(빈 목록 금지), 같은 입력이면 같은 출력. 실제로 찾는지와 학습 라이브러리 import 여부는 test_detectors_find.py. 실행: python MASKING/tests/test_detectors.py. 상태: 작업중
import numpy as np

from det_common import FACTORIES, M, check_boxes, det, sample


def test_kind_and_box_range():
    img = np.random.default_rng(0).integers(0, 255, (600, 900, 3), dtype=np.uint8)
    for name in FACTORIES:
        check_boxes(det(name).detect(img), img)


def test_missing_model_raises():
    for name in FACTORIES:
        try:
            FACTORIES[name](model_path=M / "없는_모델.onnx")
        except FileNotFoundError:
            continue
        raise AssertionError(f"{name}: 모델이 없는데 예외가 없음")


def test_bad_input_raises():
    bad = [None, np.zeros((100, 100), np.uint8), np.zeros((100, 100, 4), np.uint8),
           np.zeros((100, 100, 3), np.float32), np.zeros((1025, 800, 3), np.uint8)]
    for name in FACTORIES:
        for img in bad:
            try:
                det(name).detect(img)
            except ValueError:
                continue
            raise AssertionError(f"{name}: 잘못된 입력 {None if img is None else (img.shape, img.dtype)}에 예외가 없음")


def test_same_input_same_output():
    img = sample("label")
    if img is None:
        img = np.random.default_rng(1).integers(0, 255, (768, 1024, 3), dtype=np.uint8)
    for name in FACTORIES:
        assert det(name).detect(img.copy()) == det(name).detect(img.copy()), name


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f(); print("통과", k)
