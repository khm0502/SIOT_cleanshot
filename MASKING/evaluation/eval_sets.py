# 운송장·얼굴 검출기를 평가 세트 4개에서 한 번에 잰다. (1) 공개 운송장 22장(data/manifests/label_eval_22.txt, 정답 있음): 가림·놓침 개수, 운송장과 안 겹친 박스 수, 운송장 밖 가린 면적 (2) 우리 현관 7장·(3) 우리 카메라 얼굴 5장(정답 없음): 사진별 검출 수와 가린 면적, 전후 사진 저장 (4) 공개 현관 택배 70장(상자 정답만 있음): 택배 가시성, 아무것도 못 찾은 사진 수. 결과는 results/eval/<모델 이름>/에 저장. 상태: 작업중
import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "evaluation"))
from metrics import masked_area, region_mask, score_image  # noqa: E402

D = ROOT / "data"


def load(path, long=1024):
    im = Image.open(path).convert("RGB"); s = min(1.0, long / max(im.size))
    return im.resize((round(im.size[0] * s), round(im.size[1] * s)), Image.Resampling.BOX)


def before_after(im, boxes, out):
    a = np.array(im); m = a.copy(); b4 = im.copy(); d = ImageDraw.Draw(b4); rng = np.random.default_rng(0)
    for b in boxes:
        m[b.y:b.y + b.h, b.x:b.x + b.w] = rng.integers(0, 256, m[b.y:b.y + b.h, b.x:b.x + b.w].shape, dtype=np.uint8)
        d.rectangle([b.x, b.y, b.x + b.w, b.y + b.h], outline=(255, 0, 0), width=3)
    W, H = im.size; c = Image.new("RGB", (W * 2 + 10, H), (255, 255, 255)); c.paste(b4, (0, 0)); c.paste(Image.fromarray(m), (W + 10, 0)); c.save(out, quality=90)


def public22(det, kind):
    by = {}
    for line in (D / "manifests/label_eval_22.txt").read_text(encoding="utf-8").split():
        s, f = line.split("/", 1); by.setdefault(s, set()).add(f)
    ok = miss = fp = 0; extra = []; leaks = []
    for s, files in by.items():
        g = json.loads((D / f"train_1024/label/{s}/annotations.json").read_text(encoding="utf-8"))
        for im in g["images"]:
            if im["file_name"] not in files:
                continue
            W, H = im["content_width"], im["content_height"]
            a = np.array(Image.open(D / f"train_1024/label/{s}/images/{im['file_name']}").convert("RGB").crop((0, 0, W, H)))
            regs = [{"kind": "label", "bbox": x["bbox"], "segmentation": x["segmentation"]} for x in g["annotations"] if x["image_id"] == im["id"]]
            boxes = [b for b in det.detect(np.ascontiguousarray(a[:, :, ::-1])) if b.kind == kind]
            r = score_image(regs, [[b.x, b.y, b.w, b.h] for b in boxes], W, H)
            ok += sum(not q["leak"] for q in r["regions"]); miss += sum(q["leak"] for q in r["regions"])
            if r["leak"]: leaks.append(im["file_name"])
            lab = np.zeros((H, W), bool)
            for q in regs: lab |= region_mask(q, W, H)
            fp += sum(not lab[b.y:b.y + b.h, b.x:b.x + b.w].any() for b in boxes)
            extra.append(float((masked_area([[b.x, b.y, b.w, b.h] for b in boxes], W, H) & ~lab).mean()))
    return {"covered": ok, "missed": miss, "false_boxes": fp, "over_mask_mean": round(float(np.mean(extra)), 4), "leak_images": leaks}


def photos(det, folder, out, kinds):
    out.mkdir(parents=True, exist_ok=True); rows = {}
    for f in sorted(folder.glob("*.jpg")):
        im = load(f); boxes = [b for b in det.detect(np.ascontiguousarray(np.array(im)[:, :, ::-1])) if b.kind in kinds]
        before_after(im, boxes, out / f.name)
        rows[f.name] = {"boxes": [[b.x, b.y, b.w, b.h, b.kind, round(b.score, 3)] for b in boxes], "masked": round(float(masked_area([[b.x, b.y, b.w, b.h] for b in boxes], *im.size).mean()), 4)}
    return rows


def porch(det):
    P = D / "raw/public/package/pafd"; vis = []; none = 0
    for s in ("valid", "test"):
        g = json.loads((P / s / "_annotations.coco.json").read_text(encoding="utf-8"))
        for im in g["images"]:
            a = np.array(Image.open(P / s / im["file_name"]).convert("RGB")); H, W = a.shape[:2]
            boxes = [b for b in det.detect(np.ascontiguousarray(a[:, :, ::-1])) if b.kind == "label"]; none += not boxes
            parcel = masked_area([x["bbox"] for x in g["annotations"] if x["image_id"] == im["id"]], W, H)
            cov = masked_area([[b.x, b.y, b.w, b.h] for b in boxes], W, H)
            if parcel.sum(): vis.append(float((parcel & ~cov).sum() / parcel.sum()))
    return {"images": len(vis), "visibility_mean": round(float(np.mean(vis)), 3), "no_detection_images": none}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("detector", choices=["label", "privacy", "yunet"])
    parser.add_argument("--model", help="onnx 경로 (label·privacy)")
    args = parser.parse_args()
    if args.detector == "yunet":
        from detectors.face import FaceDetector
        det, name = FaceDetector(), "yunet"
    elif args.detector == "label":
        from detectors.label import LabelDetector
        det = LabelDetector(**({"model_path": args.model} if args.model else {})); name = Path(args.model or "label_default").stem
    else:
        from detectors.privacy import PrivacyDetector
        det = PrivacyDetector(**({"model_path": args.model} if args.model else {})); name = Path(args.model or "privacy_yolo11n_640").stem
    out = ROOT / "results/eval" / name; out.mkdir(parents=True, exist_ok=True); res = {}
    if args.detector != "yunet":
        res["public22"] = public22(det, "label"); res["home7"] = photos(det, D / "raw/home", out / "home", {"label", "face"}); res["porch70"] = porch(det)
    if args.detector != "label":
        res["faces5"] = photos(det, D / "raw/faces", out / "faces", {"face"})
    (out / "summary.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k in ("public22", "porch70")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
