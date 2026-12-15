# 실제 사진 정답(annotations.json)을 네 꼭짓점으로 정리해 사진 위에 그린다.
# 택배 윤곽 점이 4개보다 많거나 [x0,y0,x1,y1]이면 그것을 감싸는 가장 작은 기울어진 네모(네 꼭짓점)로 바꾼다.
# 결과: annotations_quad.json(모두 네 꼭짓점) + 확인용 그림
# 사용: python draw_ann.py <real 폴더> <출력 폴더>
import json
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont


def to_quad(obj):
    if len(obj) == 4 and not isinstance(obj[0], list):  # [x0,y0,x1,y1]
        x0, y0, x1, y1 = obj
        return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
    if len(obj) == 4:
        return [[int(x), int(y)] for x, y in obj]
    pts = cv2.boxPoints(cv2.minAreaRect(np.array(obj, np.float32)))
    return [[int(round(x)), int(round(y))] for x, y in pts]


def main():
    root, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*.jpg"):
        f.unlink()
    ann = json.loads((root / "annotations.json").read_text(encoding="utf-8"))
    font = ImageFont.truetype("C:/Windows/Fonts/malgunbd.ttf", 15)
    quad, n = {}, 0
    for rel, a in ann.items():
        if rel.startswith("_"):
            continue
        im = Image.open(root / rel).convert("RGB")
        W, H = im.size
        q = {k: [[[min(max(x, 0), W), min(max(y, 0), H)] for x, y in to_quad(o)] for o in a[k]] for k in ("label", "parcel")}
        quad[rel] = {"size": [W, H], **q}
        d = ImageDraw.Draw(im)
        for i, p in enumerate(q["parcel"]):
            d.polygon([tuple(v) for v in p], outline=(30, 90, 255), width=2)
            x, y = max(p, key=lambda v: v[1])
            d.text((x + 3, y - 18), f"P{i+1}", fill=(30, 90, 255), font=font, stroke_width=2, stroke_fill=(255, 255, 255))
        for i, p in enumerate(q["label"]):
            d.polygon([tuple(v) for v in p], outline=(255, 30, 30), width=3)
            x, y = min(p, key=lambda v: v[1])
            d.text((x + 3, y + 2), f"L{i+1}", fill=(255, 30, 30), font=font, stroke_width=2, stroke_fill=(255, 255, 255))
        n += 1
        im.save(out / f"{n:02d}_{rel.replace('/images/', '_').replace('.jpg', '')}.jpg", quality=88)
        print(f"{n:02d}", rel, "운송장", len(q["label"]), "택배", len(q["parcel"]))
    (root / "annotations_quad.json").write_text(json.dumps(quad, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
