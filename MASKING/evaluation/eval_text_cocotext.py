# D3 글자 검출기(detectors/text.py)를 COCO-Text v1.4에서 손글씨가 있는 사진(train+val 2,175장, COCO 2014 원본 크기 그대로, 긴 변 640)으로 평가한다. 정답 영역은 손글씨 글자(legible=일반, illegible=ambiguous). 인쇄체·기타 글자는 정답에서 빼되, 그 위에 그린 박스는 "잘못 가림"으로 세지 않는다. 입력 크기(side)·여유 폭(pad) 조합마다 크기별 덮음·누출 개수, 누출 사진 수, 글자와 안 겹친 박스 수, 사진당 가린 면적을 낸다. 결과: results/eval/text_cocotext/summary.json. 상태: 작업중
import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "evaluation"))
from metrics import masked_area, score_image  # noqa: E402

SRC = ROOT / "data/raw/public/coco_text"


def load_gt():
    d = json.loads((SRC / "COCO_Text.json").read_text(encoding="utf-8"))
    names = [l for l in (SRC / "hw_files.txt").read_text(encoding="utf-8").split("\n") if l]
    by_name = {v["file_name"]: v for v in d["imgs"].values()}
    anns = {}
    for a in d["anns"].values():
        anns.setdefault(a["image_id"], []).append(a)
    out = []
    for n in names:
        im = by_name[n]
        if not (SRC / "images" / n).exists():
            continue
        regs, other = [], []
        for a in anns.get(im["id"], []):
            if a["class"] == "handwritten":
                regs.append({"kind": "text", "bbox": a["bbox"], "segmentation": [a["mask"]] if a.get("mask") else [],
                             "ambiguous": a["legibility"] != "legible"})
            else:
                other.append(a["bbox"])
        out.append((n, im["set"], regs, other))
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--side", type=int, nargs="+", default=[480, 640])
    parser.add_argument("--pad", type=float, nargs="+", default=[0.5, 1.0])
    parser.add_argument("--box", type=float, default=0.6)
    parser.add_argument("--model", default="text_ppocrv4_det.onnx", help="models/ 안의 글자 검출 onnx")
    parser.add_argument("--split", choices=["all", "val"], default="all", help="val: COCO-Text val 손글씨 389장만 (글자 YOLO 학습에 안 쓴 사진)")
    args = parser.parse_args()
    from detectors.text import TextDetector
    from detectors.text_yolo import TextYoloDetector
    gt = [x for x in load_gt() if args.split == "all" or x[1] == "val"]
    rows = []
    for side in args.side:
        for pad in args.pad:
            if "yolo" in args.model:  # side는 쓰지 않음(모델 안에서 640), box는 점수 기준으로 씀
                det = TextYoloDetector(model_path=ROOT / "models" / args.model, pad=pad, conf=args.box)
            else:
                det = TextDetector(model_path=ROOT / "models" / args.model, side=side, pad=pad, box=args.box)
            bins = {"<24": [0, 0], "24-48": [0, 0], ">=48": [0, 0]}
            leak = nbox = fp = 0; masked = []
            leaks = []
            for n, split, regs, other in gt:
                im = Image.open(SRC / "images" / n).convert("RGB"); W, H = im.size
                if "yolo" in args.model and max(W, H) < 1024:
                    # YOLO 글자 검출기는 파이프라인처럼 긴 변 1024 사진을 받아 안에서 640으로 줄인다.
                    # COCO 사진(긴 변 640)을 그대로 넣으면 0.625배로 더 작아지므로, 1024로 키워 넣고 박스를 되돌린다.
                    r = 1024 / max(W, H)
                    big = np.array(im.resize((round(W * r), round(H * r)), Image.BILINEAR))[:, :, ::-1]
                    bx = [[x.x / r, x.y / r, x.w / r, x.h / r] for x in det.detect(np.ascontiguousarray(big))]
                else:
                    b = det.detect(np.ascontiguousarray(np.array(im)[:, :, ::-1]))
                    bx = [[x.x, x.y, x.w, x.h] for x in b]
                r = score_image(regs, bx, W, H)
                if r["leak"]:
                    leak += 1; leaks.append(n)
                for q in r["regions"]:
                    if not q["ambiguous"]:
                        bins[q["size_bin"]][1 if q["leak"] else 0] += 1
                text = masked_area([q["bbox"] for q in regs] + other, W, H)
                for x, y, w, h in bx:
                    nbox += 1; fp += not text[max(0, int(y)):int(y + h) + 1, max(0, int(x)):int(x + w) + 1].any()
                masked.append(float(masked_area(bx, W, H).mean()))
            row = {"model": args.model, "split": args.split, "side": side, "pad": pad, "box": args.box, "images": len(gt), "bins": bins, "leak_images": leak,
                   "boxes": nbox, "false_boxes": fp, "mean_masked": round(float(np.mean(masked)), 4)}
            rows.append(row); print(json.dumps(row, ensure_ascii=False), flush=True)
            out = ROOT / "results/eval/text_cocotext" / (Path(args.model).stem + ("_val" if args.split == "val" else "")); out.mkdir(parents=True, exist_ok=True)
            (out / f"leaks_{side}_{pad}.txt").write_text("\n".join(leaks) + "\n", encoding="utf-8")
    (out / f"summary_box{args.box}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
