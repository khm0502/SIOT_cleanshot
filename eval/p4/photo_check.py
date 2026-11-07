"""P4 마스킹 육안 점검 — 정답 박스 없는 실제 사진(배송완료 사진 등)에 검출기 구성 여러 개를 돌려 전후 사진과 수치를 남긴다.

상태: 검증됨 — 2026-11-07 배송완료 사진 12장 (data/p4_photos)
수치: 구성별 박스 수(종류별), 가린 면적 비율, 처리 시간. 판정(운송장 찾음/누출/택배 보임)은 전후 사진을 보고 사람이 한다.
전후 사진은 실제 이름·주소가 보이므로 data/ 아래(git 제외)에만 저장한다.
실행: .venv/bin/python -m eval.p4.photo_check --photos data/p4_photos [--configs current,privacy_a,privacy_c,text]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from time import perf_counter

import cv2
import numpy as np

from router.config import ROOT
from router.paths.p4_cloud_privacy.factory import MASK_MODELS, build_detectors
from router.privacy.masker import PrivacyMasker
from router.vision.image import limit_size

sys.path.insert(0, str(ROOT / "MASKING"))
from detectors.privacy import PrivacyDetector  # noqa: E402
from detectors.text_yolo import TextYoloDetector  # noqa: E402

CONFIGS = {
    "current": build_detectors,
    "privacy_a": lambda: [PrivacyDetector(MASK_MODELS / "privacy_yolo11n_640.onnx")],
    "privacy_c": lambda: [PrivacyDetector(MASK_MODELS / "privacy_yolo11n_640_rep.onnx")],
    "text": lambda: [TextYoloDetector(MASK_MODELS / "text_yolo11n_640.onnx")],
}


def masked_ratio(boxes, shape) -> float:
    m = np.zeros(shape[:2], bool)
    for b in boxes:
        m[b.y:b.y + b.h, b.x:b.x + b.w] = True
    return round(float(m.mean()), 3)


def draw(img, boxes):
    out = img.copy()
    for b in boxes:
        color = {"label": (0, 0, 255), "face": (0, 255, 0), "text": (255, 0, 0)}.get(b.kind, (0, 255, 255))
        cv2.rectangle(out, (b.x, b.y), (b.x + b.w, b.y + b.h), color, 3)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--photos", required=True)
    ap.add_argument("--configs", default=",".join(CONFIGS))
    args = ap.parse_args()
    out_dir = Path(args.photos) / "out"
    out_dir.mkdir(exist_ok=True)
    maskers = {c: PrivacyMasker(CONFIGS[c]()) for c in args.configs.split(",")}
    rows = []
    for f in sorted(p for p in Path(args.photos).iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png")):
        img = limit_size(cv2.imread(str(f)), 1024)
        tiles = [img]
        for name, m in maskers.items():
            t0 = perf_counter()
            masked, rep = m.mask(img)
            ms = round((perf_counter() - t0) * 1000)
            rows.append({"photo": f.name, "config": name, "counts": rep.counts(), "masked": masked_ratio(rep.boxes, img.shape), "ms": ms})
            tiles.append(draw(masked, rep.boxes) if name != "current" else masked)
            if name == "current":
                tiles.insert(1, draw(img, rep.boxes))
        cv2.imwrite(str(out_dir / f"{f.stem}.jpg"), np.hstack(tiles), [cv2.IMWRITE_JPEG_QUALITY, 80])
    (out_dir / "summary.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    for r in rows:
        print(r["photo"][-12:], r["config"], r["counts"], r["masked"], f'{r["ms"]}ms')


if __name__ == "__main__":
    main()
