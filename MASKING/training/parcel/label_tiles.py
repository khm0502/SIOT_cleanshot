# 운송장마다 주변을 확대한 조각을 모아, 손으로 잡은 것(노랑)·자동 보정(빨강)을 비교하는 격자 그림을 만든다.
# 조각 위에는 사진 원래 좌표 눈금(10px)을 그린다. 번호 = "사진번호-L번호".
# 사용: python label_tiles.py <real 폴더> <출력 jpg> [시작 번호 끝 번호]
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

root, outp = Path(sys.argv[1]), Path(sys.argv[2])
a0 = json.loads((root / "annotations_quad.json").read_text(encoding="utf-8"))
a1 = json.loads((root / "annotations_refined.json").read_text(encoding="utf-8"))
font = ImageFont.truetype("C:/Windows/Fonts/malgunbd.ttf", 13)
small = ImageFont.truetype("C:/Windows/Fonts/malgun.ttf", 10)
tiles = []
for pi, rel in enumerate(a0, 1):
    for li, (q0, q1) in enumerate(zip(a0[rel]["label"], a1[rel]["label"]), 1):
        tiles.append((f"{pi}-L{li}", rel, q0, q1))
lo, hi = (int(sys.argv[3]), int(sys.argv[4])) if len(sys.argv) > 4 else (0, len(tiles))
tiles = tiles[lo:hi]
T = 300
cols = 4
sheet = Image.new("RGB", (cols * T, ((len(tiles) + cols - 1) // cols) * (T + 18)), (255, 255, 255))
for k, (name, rel, q0, q1) in enumerate(tiles):
    im = Image.open(root / rel).convert("RGB")
    xs = [p[0] for p in q0 + q1]; ys = [p[1] for p in q0 + q1]
    w, h = max(xs) - min(xs), max(ys) - min(ys)
    m = max(15, 0.3 * max(w, h))
    X0, Y0 = max(0, min(xs) - m), max(0, min(ys) - m)
    X1, Y1 = min(im.width, max(xs) + m), min(im.height, max(ys) + m)
    s = (T - 4) / max(X1 - X0, Y1 - Y0)
    c = im.crop((int(X0), int(Y0), int(X1), int(Y1))).resize((max(1, int((X1 - X0) * s)), max(1, int((Y1 - Y0) * s))), Image.LANCZOS)
    d = ImageDraw.Draw(c)
    for v in range(int(X0 // 10 + 1) * 10, int(X1), 10):
        x = (v - X0) * s; d.line([(x, 0), (x, c.height)], fill=(120, 120, 255) if v % 50 == 0 else (200, 200, 255), width=1)
        if v % 50 == 0: d.text((x + 1, 1), str(v), fill=(0, 0, 200), font=small)
    for v in range(int(Y0 // 10 + 1) * 10, int(Y1), 10):
        y = (v - Y0) * s; d.line([(0, y), (c.width, y)], fill=(120, 120, 255) if v % 50 == 0 else (200, 200, 255), width=1)
        if v % 50 == 0: d.text((1, y + 1), str(v), fill=(0, 0, 200), font=small)
    for q, col in ((q0, (255, 190, 0)), (q1, (255, 0, 0))):
        d.polygon([((x - X0) * s, (y - Y0) * s) for x, y in q], outline=col, width=2)
    x, y = (k % cols) * T, (k // cols) * (T + 18)
    sheet.paste(c, (x + 2, y + 2))
    ImageDraw.Draw(sheet).text((x + 4, y + T), name, fill=(0, 0, 0), font=font)
sheet.save(outp, quality=90)
print(len(tiles), "tiles")
