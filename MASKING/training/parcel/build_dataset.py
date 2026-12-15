# 합성 + 실제 사진 정답을 YOLO 데이터셋으로 묶는다.
# 두 형식을 함께 만든다: labels_obb/ (네 꼭짓점, YOLO-OBB: "cls x1 y1 x2 y2 x3 y3 x4 y4" 0~1) 와
# labels/ (똑바른 박스, YOLO 기본: "cls cx cy w h" 0~1). 학습 = 합성 1,500 + 실제 학습 31, 검증 = 실제 6, 시험 = 실제 13.
# 사용: python build_dataset.py  →  data/parcel_dataset/yolo/{images,labels,labels_obb}/{train,val,test}, data_obb.yaml, data_det.yaml
import json
import shutil
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
DS = ROOT / "data/parcel_dataset"
OUT = DS / "yolo"
CLS = {"label": 0, "parcel": 1}


def load_real():
    anns = {}
    for f in ("annotations_final.json", "annotations_add_final.json", "annotations_addbg.json"):
        for k, v in json.loads((DS / "real" / f).read_text(encoding="utf-8")).items():
            if not k.startswith("_"):
                anns[k] = v
    return anns


def quad(q):
    import cv2
    q = np.array(q, np.float32)
    return q if len(q) == 4 else cv2.boxPoints(cv2.minAreaRect(q))


def write(split, src_img, name, items, W, H):
    (OUT / "images" / split).mkdir(parents=True, exist_ok=True)
    (OUT / "labels" / split).mkdir(parents=True, exist_ok=True)
    (OUT / "labels_obb" / split).mkdir(parents=True, exist_ok=True)
    shutil.copy2(src_img, OUT / "images" / split / name)
    obb, det = [], []
    for cls, q in items:
        q = np.clip(quad(q), 0, [W, H])
        obb.append(f"{CLS[cls]} " + " ".join(f"{x / W:.6f} {y / H:.6f}" for x, y in q))
        x0, y0 = q.min(0); x1, y1 = q.max(0)
        if x1 - x0 > 1 and y1 - y0 > 1:
            det.append(f"{CLS[cls]} {(x0 + x1) / 2 / W:.6f} {(y0 + y1) / 2 / H:.6f} {(x1 - x0) / W:.6f} {(y1 - y0) / H:.6f}")
    stem = Path(name).stem
    (OUT / "labels_obb" / split / f"{stem}.txt").write_text("\n".join(obb) + ("\n" if obb else ""), encoding="utf-8")
    (OUT / "labels" / split / f"{stem}.txt").write_text("\n".join(det) + ("\n" if det else ""), encoding="utf-8")
    return len(obb)


def main():
    from PIL import Image
    if OUT.exists():
        shutil.rmtree(OUT)
    real = load_real()
    n = {"train": [0, 0], "val": [0, 0], "test": [0, 0]}
    split = None
    for sd in ("synth", "synth2"):  # 합성 두 묶음 (synth2 = 가까이·멀리·실제 확대를 더 넣은 것)
        if not (DS / sd / "annotations.json").exists():
            continue
        syn = json.loads((DS / sd / "annotations.json").read_text(encoding="utf-8"))
        split = split or syn["split_real"]
        for name, a in syn["images"].items():
            W, H = a["size"]
            items = [("label", q) for q in a["label"]] + [("parcel", q) for q in a["parcel"]]
            n["train"][1] += write("train", DS / sd / "images" / name, name, items, W, H); n["train"][0] += 1
    # 공개 운송장 학습 사진 147장(Roboflow, CC BY 4.0): 택배 정답이 없어(운송장만) 상자를 '택배 아님'으로 배우게 되므로 기본은 뺀다.
    # 넣으려면: python build_dataset.py --with_pub
    pub = ROOT / "data/train_1024/label/train"
    for img in (sorted((pub / "images").glob("*.jpg")) if "--with_pub" in sys.argv else []):
        items = []
        for line in (pub / "labels" / f"{img.stem}.txt").read_text().split("\n"):
            v = line.split()
            if len(v) == 5:
                cx, cy, w, h = (float(x) * 1024 for x in v[1:])
                items.append(("label", [[cx - w / 2, cy - h / 2], [cx + w / 2, cy - h / 2], [cx + w / 2, cy + h / 2], [cx - w / 2, cy + h / 2]]))
        n["train"][1] += write("train", img, "pub_" + img.name, items, 1024, 1024); n["train"][0] += 1
    for sp in ("train", "val", "test"):
        for k in split[sp]:
            W, H = Image.open(DS / "real" / k).size
            a = real[k]
            items = [("label", q) for q in a["label"]] + [("parcel", q) for q in a["parcel"]]
            name = "real_" + k.replace("/images/", "_").replace("/", "_")
            n[sp][1] += write(sp, DS / "real" / k, name, items, W, H); n[sp][0] += 1
    for kind, lab in (("obb", "labels_obb"), ("det", "labels")):
        y = (f"# 택배 운송장 데이터셋 ({'네 꼭짓점 YOLO-OBB' if kind == 'obb' else '똑바른 박스 YOLO'}). 학습=합성+실제, 검증·시험=실제만\n"
             f"path: {OUT.as_posix()}\ntrain: images/train\nval: images/val\ntest: images/test\n"
             + ("# 주의: ultralytics는 labels/ 폴더를 읽으므로 OBB 학습 땐 labels_obb 를 labels 로 바꿔 쓴다\n" if kind == "obb" else "")
             + "names:\n  0: label\n  1: parcel\n")
        (OUT / f"data_{kind}.yaml").write_text(y, encoding="utf-8")
    print({k: f"사진 {v[0]}장, 정답 {v[1]}개" for k, v in n.items()})


if __name__ == "__main__":
    main()
