# 1024x1024로 변환한 WIDER FACE(COCO json)의 얼굴 박스를 YOLO 형식(클래스 1 = face)으로 images/ 옆 labels/에 쓰고, 운송장(클래스 0)+얼굴 통합 학습용 data.yaml, train 목록(운송장 실제+합성 전부 + WIDER train 중 행사 종류별로 고르게 뽑은 N장), val 목록(운송장 valid 전부 + WIDER val 앞 N장)을 만든다. 너비·높이 1px 이하 박스는 뺀다. 상태: 작업중
import argparse
import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
D = ROOT / "data"


def write_labels(split):
    base = D / "processed_1024/wider_face" / split
    g = json.loads((base / "annotations.json").read_text(encoding="utf-8"))
    boxes = {}
    for a in g["annotations"]:
        x, y, w, h = a["bbox"]
        if w > 1 and h > 1:
            boxes.setdefault(a["image_id"], []).append(f"1 {(x + w / 2) / 1024:.6f} {(y + h / 2) / 1024:.6f} {w / 1024:.6f} {h / 1024:.6f}")
    files = []
    for im in g["images"]:
        p = base / "labels" / Path(im["file_name"]).with_suffix(".txt")
        p.parent.mkdir(parents=True, exist_ok=True)
        rows = boxes.get(im["id"], [])
        p.write_text("\n".join(rows) + ("\n" if rows else ""), encoding="utf-8")
        files.append((base / "images" / im["file_name"]).as_posix())
    return files


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--val-faces", type=int, default=500)
    parser.add_argument("--train-faces", type=int, default=3000, help="WIDER train에서 쓸 장수(행사 종류별로 고르게, 얼굴 없는 사진 제외)")
    parser.add_argument("--out", default="face_label", help="data/train_1024/ 아래 목록 폴더 이름")
    args = parser.parse_args()
    train = [p for p in write_labels("train") if label_of(p).stat().st_size > 0]
    by_event = {}
    for p in train:
        by_event.setdefault(Path(p).parent.name, []).append(p)
    rng = random.Random(0)
    for v in by_event.values():
        rng.shuffle(v)
    picked, k = [], 0
    while len(picked) < min(args.train_faces, len(train)):
        for v in by_event.values():
            if k < len(v) and len(picked) < args.train_faces:
                picked.append(v[k])
        k += 1
    real = [p.as_posix() for d in ("label/train/images", "label_synth/train/images") for p in sorted((D / "train_1024" / d).glob("*.jpg"))]
    val = write_labels("val")[:args.val_faces]
    val += sorted(p.as_posix() for p in (D / "train_1024/label/valid/images").glob("*.jpg"))
    out = D / "train_1024" / args.out
    out.mkdir(parents=True, exist_ok=True)
    (out / "val.txt").write_text("\n".join(val) + "\n", encoding="utf-8")
    (out / "train.txt").write_text("\n".join(real + picked) + "\n", encoding="utf-8")
    yaml = (f"path: {D.as_posix()}\ntrain: {(out / 'train.txt').as_posix()}\nval: {(out / 'val.txt').as_posix()}\nnames:\n  0: label\n  1: face\n")
    (out / "data.yaml").write_text(yaml, encoding="utf-8")
    print("train", len(real), "+ WIDER", len(picked), "| val", len(val), "->", out / "data.yaml")


def label_of(p):
    return Path(p.replace("/images/", "/labels/")).with_suffix(".txt")


if __name__ == "__main__":
    main()
