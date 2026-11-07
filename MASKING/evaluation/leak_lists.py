# 누출 사진 목록과 전후 사진을 만든다(SPEC §5). (1) WIDER val: results/face_eval/<종류>_raw.json과 검출기 기본 설정(점수·확장)으로 누출 사진 이름을 results/leaks/wider_<종류>.txt에 저장 (2) 공개 운송장 22장: 운송장 검출기·통합 검출기의 누출 사진 전후 사진을 results/leaks/public22_<모델>/에 저장. 상태: 작업중
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "evaluation"))
from eval_sets import before_after  # noqa: E402
from metrics import score_image  # noqa: E402

D = ROOT / "data"; OUT = ROOT / "results/leaks"


def wider(kind, conf, expand):
    raw = json.loads((ROOT / f"results/face_eval/{kind}_raw.json").read_text(encoding="utf-8"))
    g = json.loads((D / "processed_1024/wider_face/val/annotations.json").read_text(encoding="utf-8"))
    regs = {}
    for a in g["annotations"]:
        regs.setdefault(a["image_id"], []).append({"kind": "face", "bbox": a["bbox"], "ambiguous": (a.get("attributes") or {}).get("invalid") == 1})
    leaks = []
    for im in g["images"]:
        bx = []
        for x1, y1, x2, y2, s in raw[im["file_name"]]:
            if s >= conf:
                cx, cy, w, h = (x1 + x2) / 2, (y1 + y2) / 2, (x2 - x1) * expand, (y2 - y1) * expand
                bx.append([cx - w / 2, cy - h / 2, w, h])
        if score_image(regs.get(im["id"], []), bx, im["content_width"], im["content_height"])["leak"]:
            leaks.append(im["file_name"])
    (OUT / f"wider_{kind}.txt").write_text("\n".join(leaks) + "\n", encoding="utf-8")
    return len(leaks)


def public22(det, name):
    out = OUT / f"public22_{name}"; out.mkdir(parents=True, exist_ok=True); leaks = []
    for line in (D / "manifests/label_eval_22.txt").read_text(encoding="utf-8").split():
        s, f = line.split("/", 1)
        g = json.loads((D / f"train_1024/label/{s}/annotations.json").read_text(encoding="utf-8"))
        im = next(i for i in g["images"] if i["file_name"] == f)
        crop = Image.open(D / f"train_1024/label/{s}/images/{f}").convert("RGB").crop((0, 0, im["content_width"], im["content_height"]))
        regs = [{"kind": "label", "bbox": x["bbox"], "segmentation": x["segmentation"]} for x in g["annotations"] if x["image_id"] == im["id"]]
        boxes = [b for b in det.detect(np.ascontiguousarray(np.array(crop)[:, :, ::-1])) if b.kind == "label"]
        if score_image(regs, [[b.x, b.y, b.w, b.h] for b in boxes], *crop.size)["leak"]:
            before_after(crop, boxes, out / f); leaks.append(f)
    (out / "leaks.txt").write_text("\n".join(leaks) + "\n", encoding="utf-8")
    return leaks


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    from detectors.face import CONF as YC, SCALE as YS
    from detectors.label import LabelDetector
    from detectors.privacy import CONF as PC, PAD as PP, PrivacyDetector
    print("wider yunet", wider("yunet", YC, YS), "| wider privacy", wider("privacy", PC["face"], 1 + 2 * PP["face"]))
    print("public22 label", public22(LabelDetector(), "label_yolo11n_640_synth"), "| privacy", public22(PrivacyDetector(), "privacy_yolo11n_640"))


if __name__ == "__main__":
    main()
