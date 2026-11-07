# 학습한 운송장 검출기(best.pt)로 정답 COCO json에 있는 사진을 검출해 evaluation/evaluate.py 입력 형식({file_name: [{"bbox","kind","score"}]})으로 저장한다. 채운 회색 부분까지 포함한 1024x1024 사진을 그대로 넣는다(학습과 같은 조건). 상태: 작업중
import argparse
import json
from pathlib import Path

from ultralytics import YOLO


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("weights")
    parser.add_argument("gt", help="정답 annotations.json (같은 폴더의 images/를 읽음)")
    parser.add_argument("out", help="검출 결과 json")
    parser.add_argument("--conf", type=float, default=0.25)
    parser.add_argument("--imgsz", type=int, default=1024)
    args = parser.parse_args()
    gt = Path(args.gt)
    images = json.loads(gt.read_text(encoding="utf-8"))["images"]
    model = YOLO(args.weights)
    preds = {}
    for img in images:
        result = model.predict(str(gt.parent / "images" / img["file_name"]), imgsz=args.imgsz, conf=args.conf, verbose=False)[0]
        preds[img["file_name"]] = [{"bbox": [round(x1, 2), round(y1, 2), round(x2 - x1, 2), round(y2 - y1, 2)], "kind": "label", "score": round(s, 4)}
                                   for (x1, y1, x2, y2), s in zip(result.boxes.xyxy.tolist(), result.boxes.conf.tolist())]
    Path(args.out).write_text(json.dumps(preds, ensure_ascii=False), encoding="utf-8")
    print(len(preds), "images,", sum(len(v) for v in preds.values()), "boxes ->", args.out)


if __name__ == "__main__":
    main()
