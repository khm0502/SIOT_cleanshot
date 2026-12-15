# 지표의 사진 1장 단위 계산. 정답 영역(박스 또는 다각형)과 검출 박스를 1024 축소 사진 크기의 마스크로 그려 면적을 센다.
import numpy as np
from PIL import Image, ImageDraw

LEAK_THRESHOLD = 0.98
PRIVATE = ("label", "face", "text")
SIZE_BINS = (("<24", 0, 24), ("24-48", 24, 48), (">=48", 48, float("inf")))


def _canvas(width, height):
    return Image.new("1", (width, height), 0)


def masked_area(boxes, width, height):
    canvas = _canvas(width, height)
    draw = ImageDraw.Draw(canvas)
    for x, y, w, h in boxes:
        if w > 0 and h > 0:
            draw.rectangle([x, y, x + w, y + h], fill=1)
    return np.array(canvas, dtype=bool)


def region_mask(region, width, height):
    canvas = _canvas(width, height)
    draw = ImageDraw.Draw(canvas)
    polygons = region.get("segmentation") or []
    if polygons:
        for poly in polygons:
            draw.polygon(list(zip(poly[0::2], poly[1::2])), fill=1)
    else:
        x, y, w, h = region["bbox"]
        if w > 0 and h > 0:
            draw.rectangle([x, y, x + w, y + h], fill=1)
    return np.array(canvas, dtype=bool)


def size_bin(bbox):
    side = max(bbox[2], bbox[3])
    return next(name for name, low, high in SIZE_BINS if low <= side < high)


def score_image(regions, pred_boxes, width, height):
    covered = masked_area(pred_boxes, width, height)
    rows = []
    for region in regions:
        if region["kind"] not in PRIVATE:
            continue
        mask = region_mask(region, width, height)
        area = int(mask.sum())
        coverage = float((mask & covered).sum() / area) if area else 1.0
        rows.append({"kind": region["kind"], "coverage": coverage, "leak": coverage < LEAK_THRESHOLD,
                     "size_bin": size_bin(region["bbox"]), "ambiguous": bool(region.get("ambiguous"))})
    parcels = [r for r in regions if r["kind"] == "parcel"]
    visibility = None
    if parcels:
        parcel = np.zeros((height, width), dtype=bool)
        for r in parcels:
            parcel |= region_mask(r, width, height)
        for r in regions:
            if r["kind"] == "label":
                parcel &= ~region_mask(r, width, height)
        visible_base = int(parcel.sum())
        visibility = float((parcel & ~covered).sum() / visible_base) if visible_base else None
    over = None if rows else float(covered.sum() / (width * height))
    return {"regions": rows, "visibility": visibility, "over_mask": over,
            "leak": any(r["leak"] and not r["ambiguous"] for r in rows)}
