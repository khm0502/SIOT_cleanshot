# 검출기가 공개 사진에서 실제로 찾는지(운송장 사진 → 운송장·글자, 얼굴 사진 → 얼굴), 추론 모듈이 학습 라이브러리(torch·ultralytics·paddle·tensorflow)를 불러오지 않는지 확인한다. 공개 사진이 없는 환경에서는 찾기 시험을 건너뛴다. 실행: python MASKING/tests/test_detectors_find.py. 상태: 작업중
import subprocess
import sys

from det_common import ROOT, det, sample


def test_finds_on_public_photos():
    lab, face = sample("label"), sample("face")
    if lab is not None:
        for name in ("label", "privacy"):
            assert any(b.kind == "label" for b in det(name).detect(lab)), f"{name}: 운송장 사진에서 운송장을 못 찾음"
        for name in ("text_v5", "text_yolo"):
            assert any(b.kind == "text" for b in det(name).detect(lab)), f"{name}: 운송장 사진에서 글자를 못 찾음"
    if face is not None:
        for name in ("face", "privacy"):
            assert any(b.kind == "face" for b in det(name).detect(face)), f"{name}: 얼굴 사진에서 얼굴을 못 찾음"


def test_no_training_imports():
    mods = "detectors.label, detectors.face, detectors.privacy, detectors.text, detectors.text_yolo"
    code = (f"import sys; sys.path.insert(0, r'{ROOT}'); import {mods}; "
            "bad = [m for m in ('torch', 'ultralytics', 'tensorflow', 'paddle') if m in sys.modules]; print(bad); sys.exit(1 if bad else 0)")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f(); print("통과", k)
