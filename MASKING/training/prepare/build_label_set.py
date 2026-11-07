# 1024x1024로 변환한 Roboflow 운송장 데이터에서 검수 목록(keep 파일)에 있는 사진만 골라 학습용 데이터를 만든다. 운송장 전체 박스(waybill, shipping-label)만 클래스 label(0)로 남기고 조각 박스(바코드·주소 등)는 버린다. 원래 train/valid/test를 유지하고 COCO(annotations.json)와 YOLO(labels/*.txt, data.yaml)를 함께 쓴다. 상태: 작업중
import argparse
import json
import shutil
from pathlib import Path

FULL = {"waybill", "shipping-label"}
SPLITS = ("train", "valid", "test")


def load_keep(path: Path):
    return {line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()}


def collect(src: Path, keep: set, prefix: str):
    out = {s: [] for s in SPLITS}
    for split in SPLITS:
        data = json.loads((src / split / "annotations.json").read_text(encoding="utf-8"))
        full_ids = {c["id"] for c in data["categories"] if c["name"] in FULL}
        for img in data["images"]:
            if img["file_name"] not in keep:
                continue
            boxes = [(a["bbox"], a.get("segmentation") or []) for a in data["annotations"] if a["image_id"] == img["id"] and a["category_id"] in full_ids]
            out[split].append((src / split / "images" / img["file_name"], f"{prefix}_{img['file_name']}", img, boxes))
    return out


def write_split(dst: Path, split: str, rows):
    images, annotations = [], []
    (dst / split / "images").mkdir(parents=True, exist_ok=True)
    (dst / split / "labels").mkdir(parents=True, exist_ok=True)
    for image_id, (src_file, name, img, boxes) in enumerate(rows):
        shutil.copy2(src_file, dst / split / "images" / name)
        images.append({"id": image_id, "file_name": name, "width": img["width"], "height": img["height"],
                       "content_width": img["content_width"], "content_height": img["content_height"],
                       "orig_width": img["orig_width"], "orig_height": img["orig_height"], "scale": img["scale"]})
        lines = []
        for (x, y, w, h), seg in boxes:
            annotations.append({"id": len(annotations), "image_id": image_id, "category_id": 0, "bbox": [x, y, w, h],
                                "area": round(w * h, 2), "iscrowd": 0, "segmentation": seg})
            lines.append(f"0 {(x + w / 2) / img['width']:.6f} {(y + h / 2) / img['height']:.6f} {w / img['width']:.6f} {h / img['height']:.6f}")
        (dst / split / "labels" / (Path(name).stem + ".txt")).write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    data = {"images": images, "annotations": annotations, "categories": [{"id": 0, "name": "label"}]}
    (dst / split / "annotations.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return len(images), len(annotations)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("dst", type=Path)
    parser.add_argument("--source", nargs=3, action="append", metavar=("DIR", "KEEP", "PREFIX"), required=True,
                        help="변환된 데이터셋 폴더, 남길 파일 이름 목록(한 줄에 하나), 파일 이름 앞에 붙일 짧은 이름")
    args = parser.parse_args()
    merged = {s: [] for s in SPLITS}
    for src, keep, prefix in args.source:
        for split, rows in collect(Path(src), load_keep(Path(keep)), prefix).items():
            merged[split] += rows
    for split in SPLITS:
        n_img, n_box = write_split(args.dst, split, merged[split])
        print(f"{split}: 사진 {n_img}, 운송장 박스 {n_box}")
    (args.dst / "data.yaml").write_text(f"path: {args.dst.as_posix()}\ntrain: train/images\nval: valid/images\ntest: test/images\nnames:\n  0: label\n", encoding="utf-8")


if __name__ == "__main__":
    main()
