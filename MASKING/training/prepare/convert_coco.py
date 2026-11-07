# Roboflow COCO 내보내기(<폴더>/{train,valid,test}/_annotations.coco.json)를 1024x1024로 변환한다. 박스(bbox)·다각형(segmentation)·면적을 같은 비율로 바꾸고, 클래스 이름은 원본 그대로 둔다. 상태: 작업중
import argparse
import json
from pathlib import Path

from letterbox import letterbox, scale_box, scale_polygons


def convert_split(src: Path, dst: Path, limit=None):
    data = json.loads((src / "_annotations.coco.json").read_text(encoding="utf-8"))
    images = data["images"][:limit] if limit else data["images"]
    kept = {img["id"] for img in images}
    scales = {}
    for img in images:
        info = letterbox(src / img["file_name"], dst / "images" / img["file_name"], (img["width"], img["height"]))
        scales[img["id"]] = info["scale"]
        img.update(info)
    annotations = []
    for ann in data["annotations"]:
        if ann["image_id"] not in kept:
            continue
        s = scales[ann["image_id"]]
        ann["bbox"] = scale_box(ann["bbox"], s)
        ann["segmentation"] = scale_polygons(ann.get("segmentation"), s)
        ann["area"] = round(ann["area"] * s * s, 2)
        annotations.append(ann)
    data["images"], data["annotations"] = images, annotations
    dst.mkdir(parents=True, exist_ok=True)
    (dst / "annotations.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return len(images), len(annotations)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("src", type=Path, help="Roboflow COCO 폴더 (train/valid/test가 들어 있는 곳)")
    parser.add_argument("dst", type=Path)
    parser.add_argument("--limit", type=int, help="split마다 앞에서 N장만 (시험용)")
    args = parser.parse_args()
    for split in ("train", "valid", "test"):
        if (args.src / split / "_annotations.coco.json").exists():
            n_img, n_ann = convert_split(args.src / split, args.dst / split, args.limit)
            print(f"{split}: 사진 {n_img}, 라벨 {n_ann}")


if __name__ == "__main__":
    main()
