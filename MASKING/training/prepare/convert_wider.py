# WIDER FACE 정답(wider_face_{train,val}_bbx_gt.txt)과 사진을 1024x1024로 변환해 COCO 형식(annotations.json, 클래스 face 하나)으로 저장한다. 흐림·표정·조명·invalid·가림·자세 값은 attributes에 그대로 남긴다. 상태: 작업중
import argparse
import json
from pathlib import Path

from letterbox import letterbox, scale_box

ATTRS = ("blur", "expression", "illumination", "invalid", "occlusion", "pose")


def read_gt(path: Path):
    lines = iter(path.read_text(encoding="utf-8").split("\n"))
    for name in lines:
        if not name.strip():
            continue
        count = int(next(lines))
        rows = [next(lines).split() for _ in range(max(count, 1))]
        yield name.strip(), [list(map(int, r)) for r in rows[:count]]


def convert_split(root: Path, split: str, dst: Path, limit=None):
    gt = root / "wider_face_split" / "wider_face_split" / f"wider_face_{split}_bbx_gt.txt"
    image_dir = root / f"WIDER_{split}" / f"WIDER_{split}" / "images"
    images, annotations = [], []
    for image_id, (name, rows) in enumerate(read_gt(gt)):
        if limit and image_id >= limit:
            break
        info = letterbox(image_dir / name, dst / "images" / name)
        images.append({"id": image_id, "file_name": name, **info})
        for row in rows:
            box = scale_box(row[:4], info["scale"])
            annotations.append({"id": len(annotations), "image_id": image_id, "category_id": 0, "bbox": box,
                                "area": round(box[2] * box[3], 2), "iscrowd": 0, "segmentation": [],
                                "attributes": dict(zip(ATTRS, row[4:10]))})
    data = {"images": images, "annotations": annotations, "categories": [{"id": 0, "name": "face"}]}
    dst.mkdir(parents=True, exist_ok=True)
    (dst / "annotations.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return len(images), len(annotations)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path, help="wider_face 폴더 (WIDER_train, WIDER_val, wider_face_split가 들어 있는 곳)")
    parser.add_argument("dst", type=Path)
    parser.add_argument("--limit", type=int, help="split마다 앞에서 N장만 (시험용)")
    args = parser.parse_args()
    for split in ("train", "val"):
        n_img, n_ann = convert_split(args.root, split, args.dst / split, args.limit)
        print(f"{split}: 사진 {n_img}, 얼굴 {n_ann}")


if __name__ == "__main__":
    main()
