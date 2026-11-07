# SPEC §6 지표를 검출기별로 모은다. 공개 운송장 22장(정답 있음)에서 운송장 크기별 덮음률·사진 누출률, 우리 현관 7장(사람 없음)에서 얼굴 검출기의 잘못 가린 면적, WIDER val 요약(results/face_eval)에서 얼굴 크기별 덮음률·사진 누출률을 읽어 results/spec_metrics.json으로 저장한다. 상태: 작업중
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "evaluation"))
from eval_sets import load  # noqa: E402
from metrics import masked_area, score_image  # noqa: E402

D = ROOT / "data"


def label_sizes(det):
    by = {}
    for line in (D / "manifests/label_eval_22.txt").read_text(encoding="utf-8").split():
        s, f = line.split("/", 1); by.setdefault(s, set()).add(f)
    bins = {"<24": [0, 0], "24-48": [0, 0], ">=48": [0, 0]}; leak = n = 0
    for s, files in by.items():
        g = json.loads((D / f"train_1024/label/{s}/annotations.json").read_text(encoding="utf-8"))
        for im in g["images"]:
            if im["file_name"] not in files:
                continue
            W, H = im["content_width"], im["content_height"]
            a = np.array(Image.open(D / f"train_1024/label/{s}/images/{im['file_name']}").convert("RGB").crop((0, 0, W, H)))
            regs = [{"kind": "label", "bbox": x["bbox"], "segmentation": x["segmentation"]} for x in g["annotations"] if x["image_id"] == im["id"]]
            r = score_image(regs, [[b.x, b.y, b.w, b.h] for b in det.detect(np.ascontiguousarray(a[:, :, ::-1])) if b.kind == "label"], W, H)
            for q in r["regions"]:
                bins[q["size_bin"]][1 if q["leak"] else 0] += 1
            leak += r["leak"]; n += 1
    return {"bins": bins, "leak_images": leak, "images": n}


def face_false_on_home(det):
    vals = {}
    for f in sorted((D / "raw/home").glob("*.jpg")):
        im = load(f); b = [x for x in det.detect(np.ascontiguousarray(np.array(im)[:, :, ::-1])) if x.kind == "face"]
        vals[f.name] = round(float(masked_area([[x.x, x.y, x.w, x.h] for x in b], *im.size).mean()), 4)
    return vals


def main():
    from detectors.face import FaceDetector, CONF as YC, SCALE as YS
    from detectors.label import LabelDetector
    from detectors.privacy import PrivacyDetector, CONF as PC, PAD as PP
    res = {"label": label_sizes(LabelDetector()), "privacy_label": label_sizes(PrivacyDetector()),
           "yunet_face_on_home": face_false_on_home(FaceDetector()), "privacy_face_on_home": face_false_on_home(PrivacyDetector())}
    fy = json.loads((ROOT / "results/face_eval/yunet_summary.json").read_text(encoding="utf-8"))
    fp = json.loads((ROOT / "results/face_eval/privacy_summary.json").read_text(encoding="utf-8"))
    res["yunet_wider"] = next(r for r in fy if r["conf"] == YC and r["expand"] == YS)
    res["privacy_wider"] = next(r for r in fp if r["conf"] == PC["face"] and abs(r["expand"] - (1 + 2 * PP["face"])) < 1e-6)
    (ROOT / "results/spec_metrics.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    main()
