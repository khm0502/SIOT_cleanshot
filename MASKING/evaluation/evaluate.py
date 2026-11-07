# 정답(COCO json, 클래스 이름 label·face·text·parcel)과 검출 결과(json: {file_name: [{"bbox":[x,y,w,h],"kind":..,"score":..}]})로 SPEC §6 지표를 계산한다. 1024 축소 좌표 기준이고, 사진에 content_width/height가 있으면 채운 부분을 뺀 실제 사진 영역만 본다. 사진별 원자료(per_image.csv), 누출 목록(leaks.txt), 요약(summary.json)을 남긴다. 상태: 미검증
import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

from metrics import PRIVATE, SIZE_BINS, score_image

TARGET = {"region_coverage": 0.99, "image_leak": 0.01, "condition_leak": 0.05, "size_ge48": 0.99, "visibility": 0.5, "over_mask": 0.05}


def load_gt(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    names = {c["id"]: c["name"] for c in data["categories"]}
    regions = defaultdict(list)
    for a in data["annotations"]:
        regions[a["image_id"]].append({"kind": names[a["category_id"]], "bbox": a["bbox"], "segmentation": a.get("segmentation"),
                                       "ambiguous": (a.get("attributes") or {}).get("ambiguous")})
    return data["images"], regions


def rate(values):
    return round(sum(values) / len(values), 4) if values else None


def summarize(results):
    out, regions = {}, [(r, row) for r in results for row in r["regions"]]
    for kind in PRIVATE:
        rows = [row for _, row in regions if row["kind"] == kind and not row["ambiguous"]]
        out[kind] = {"regions": len(rows), "coverage_rate": rate([not row["leak"] for row in rows]),
                     "ambiguous_coverage_rate": rate([not row["leak"] for _, row in regions if row["kind"] == kind and row["ambiguous"]]),
                     "by_size": {name: rate([not row["leak"] for row in rows if row["size_bin"] == name]) for name, _, _ in SIZE_BINS}}
    out["images"] = len(results)
    out["image_leak_rate"] = rate([r["leak"] for r in results])
    by_condition = defaultdict(list)
    for r in results:
        by_condition[r["condition"]].append(r["leak"])
    out["condition_leak_rate"] = {k: rate(v) for k, v in sorted(by_condition.items())}
    out["visibility_mean"] = rate([r["visibility"] for r in results if r["visibility"] is not None])
    out["over_mask_mean"] = rate([r["over_mask"] for r in results if r["over_mask"] is not None])
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("gt", help="정답 COCO json")
    parser.add_argument("pred", help="검출 결과 json")
    parser.add_argument("out", type=Path, help="결과 폴더")
    args = parser.parse_args()
    images, regions = load_gt(args.gt)
    preds = json.loads(Path(args.pred).read_text(encoding="utf-8"))
    results = []
    for img in images:
        if img["file_name"] not in preds:
            raise KeyError(f"검출 결과에 없는 사진: {img['file_name']}")
        width, height = img.get("content_width", img["width"]), img.get("content_height", img["height"])
        score = score_image(regions[img["id"]], [p["bbox"] for p in preds[img["file_name"]]], width, height)
        results.append({"file_name": img["file_name"], "condition": img.get("condition", "all"), **score})
    args.out.mkdir(parents=True, exist_ok=True)
    with open(args.out / "per_image.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["file_name", "condition", "leak", "min_coverage", "n_regions", "visibility", "over_mask"])
        for r in results:
            cov = [row["coverage"] for row in r["regions"]]
            w.writerow([r["file_name"], r["condition"], r["leak"], round(min(cov), 4) if cov else "", len(cov), r["visibility"], r["over_mask"]])
    (args.out / "leaks.txt").write_text("".join(r["file_name"] + "\n" for r in results if r["leak"]), encoding="utf-8")
    summary = {"summary": summarize(results), "target": TARGET}
    (args.out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary["summary"], ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
