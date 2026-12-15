# 운송장 네 꼭짓점을 사진의 실제 흰 종이 경계에 맞춘다.
# 밝고 채도 낮은 부분(종이)을 찾아, 원래 네모와 가장 많이 겹치는 덩어리의 윤곽을 네 꼭짓점으로 줄인다.
# 결과가 원래 네모와 많이 다르면(겹침 비율 0.5 미만, 넓이 0.6~1.8배 밖) 원래 것을 그대로 둔다.
# 결과: annotations_quad.json 의 label 을 바꾼 annotations_refined.json + 고치기 전(노랑)·후(빨강) 확인용 그림
# 사용: python refine_labels.py <real 폴더>
import json
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont


def poly_mask(shape, q):
    m = np.zeros(shape, np.uint8)
    cv2.fillPoly(m, [np.array(q, np.int32)], 1)
    return m


def order(pts):
    pts = np.array(pts, np.float32)
    c = pts.mean(0)
    ang = np.arctan2(pts[:, 1] - c[1], pts[:, 0] - c[0])
    pts = pts[np.argsort(ang)]
    k = int(np.argmin(pts.sum(1)))  # 왼쪽 위부터 시계 방향
    return np.roll(pts, -k, 0)


def refine(img, q):
    H, W = img.shape[:2]
    q = np.array(q, np.float32)
    x0, y0 = q.min(0); x1, y1 = q.max(0)
    mx, my = max(12, (x1 - x0) * 0.25), max(12, (y1 - y0) * 0.25)
    X0, Y0 = int(max(0, x0 - mx)), int(max(0, y0 - my))
    X1, Y1 = int(min(W, x1 + mx)), int(min(H, y1 + my))
    crop = img[Y0:Y1, X0:X1]
    if crop.size == 0:
        return None, "빈 영역"
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    v, s = hsv[..., 2].astype(np.float32), hsv[..., 1].astype(np.float32)
    ref = poly_mask(crop.shape[:2], q - [X0, Y0])
    vin = v[ref > 0]
    if vin.size < 20:
        return None, "너무 작음"
    thr = max(110.0, np.percentile(vin, 40) - 25)
    paper = ((v >= thr) & (s <= 70)).astype(np.uint8)
    paper = cv2.morphologyEx(paper, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8), iterations=2)
    paper = cv2.morphologyEx(paper, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n, lab = cv2.connectedComponents(paper)
    best, bi = 0, -1
    for i in range(1, n):
        ov = int(((lab == i) & (ref > 0)).sum())
        if ov > best:
            best, bi = ov, i
    if bi < 0:
        return None, "종이 못 찾음"
    blob = (lab == bi).astype(np.uint8)
    cs, _ = cv2.findContours(blob, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    hull = cv2.convexHull(max(cs, key=cv2.contourArea))
    peri = cv2.arcLength(hull, True)
    quad = None
    for eps in np.linspace(0.01, 0.12, 23):
        ap = cv2.approxPolyDP(hull, eps * peri, True)
        if len(ap) == 4:
            quad = ap.reshape(4, 2).astype(np.float32)
            break
    if quad is None:
        quad = cv2.boxPoints(cv2.minAreaRect(hull))
    new = order(quad + [X0, Y0])
    a_old, a_new = cv2.contourArea(q), cv2.contourArea(new)
    inter = (poly_mask((H, W), q) & poly_mask((H, W), new)).sum()
    union = (poly_mask((H, W), q) | poly_mask((H, W), new)).sum()
    iou = inter / max(union, 1)
    if iou < 0.5 or not (0.6 <= a_new / max(a_old, 1) <= 1.8):
        return None, f"차이 큼(겹침 {iou:.2f}, 넓이 {a_new / max(a_old, 1):.2f}배)"
    return [[int(round(x)), int(round(y))] for x, y in new], f"겹침 {iou:.2f}"


def main():
    root = Path(sys.argv[1])
    ann = json.loads((root / "annotations_quad.json").read_text(encoding="utf-8"))
    out = root / "확인용_운송장보정"
    out.mkdir(exist_ok=True)
    for f in out.glob("*.jpg"):
        f.unlink()
    font = ImageFont.truetype("C:/Windows/Fonts/malgunbd.ttf", 14)
    res, log, n = {}, [], 0
    for rel, a in ann.items():
        img = cv2.cvtColor(np.asarray(Image.open(root / rel).convert("RGB")), cv2.COLOR_RGB2BGR)  # 한글 경로
        labs = []
        for i, q in enumerate(a["label"]):
            new, why = refine(img, q)
            labs.append(new if new else q)
            log.append(f"{rel} L{i+1}: {'고침' if new else '그대로'} ({why})")
        res[rel] = {**a, "label": labs}
        if not a["label"]:
            continue
        im = Image.open(root / rel).convert("RGB"); d = ImageDraw.Draw(im)
        for i, (q0, q1) in enumerate(zip(a["label"], labs)):
            d.polygon([tuple(p) for p in q0], outline=(255, 200, 0), width=2)
            d.polygon([tuple(p) for p in q1], outline=(255, 20, 20), width=2)
            d.text((q1[0][0] + 2, q1[0][1] - 17), f"L{i+1}", fill=(255, 20, 20), font=font, stroke_width=2, stroke_fill=(255, 255, 255))
        n += 1
        im.save(out / f"{n:02d}_{rel.replace('/images/', '_').replace('.jpg', '')}.jpg", quality=90)
    (root / "annotations_refined.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "보정기록.txt").write_text("\n".join(log), encoding="utf-8")
    print("\n".join(log))


if __name__ == "__main__":
    main()
