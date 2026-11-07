# 쿠팡 신선 가방처럼 무늬가 화려한 보냉 가방에 작은 바코드 스티커 2~4장이 붙은 장면을 합성한다(실제 로고·글자는 넣지 않음). 복도 배경 위에 가방(윗면·앞면)을 그리고 큰 원·잎 모양·흰 글자 띠로 무늬를 낸 뒤 스티커를 기울여 붙인다. 반환은 (RGB 이미지, 스티커 다각형 목록). 상태: 작업중
import math
import random

from PIL import Image, ImageDraw

from label_render import barcode, font
from scene import corridor, stick

BASES = [(30, 110, 60), (25, 95, 55), (200, 60, 80), (60, 60, 140), (235, 235, 235)]
SPOTS = [(230, 70, 60), (245, 245, 245), (240, 160, 40), (90, 60, 160), (240, 190, 210), (120, 190, 70)]


def pattern(d, face, r):
    xs, ys = [p[0] for p in face], [p[1] for p in face]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    for _ in range(r.randint(4, 9)):
        cx, cy, rad = r.uniform(x0, x1), r.uniform(y0, y1), r.uniform(0.06, 0.2) * (x1 - x0)
        d.ellipse([cx - rad, cy - rad * r.uniform(0.6, 1), cx + rad, cy + rad], fill=r.choice(SPOTS))
    for _ in range(r.randint(0, 2)):
        d.text((r.uniform(x0, x1 - 80), r.uniform(y0, y1 - 30)), "".join(r.choice("abcdefgnopu") for _ in range(r.randint(4, 7))),
               fill=(245, 245, 245), font=font(int(r.uniform(18, 40)), True))


def sticker_quad(face, r):
    xs, ys = [p[0] for p in face], [p[1] for p in face]
    w = r.uniform(0.18, 0.32) * (max(xs) - min(xs)); h = w * r.uniform(0.28, 0.4)
    cx, cy = r.uniform(min(xs) + w / 2, max(xs) - w / 2), r.uniform(min(ys) + h, max(ys) - h)
    a = math.radians(r.uniform(-35, 35))
    pts = [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]
    return [(cx + x * math.cos(a) - y * math.sin(a), cy + x * math.sin(a) + y * math.cos(a)) for x, y in pts]


def bag_scene(r: random.Random, W, H):
    img, polys, horizon = corridor(r, W, H, n_boxes=0)
    d = ImageDraw.Draw(img)
    bw = r.randint(int(W * 0.25), int(W * 0.55)); bh = int(bw * r.uniform(0.3, 0.5)); depth = int(bw * r.uniform(0.3, 0.55))
    lo, hi = min(horizon + depth, H - bh - 2), H - bh - 2
    x = r.randint(0, W - bw); y = r.randint(max(depth, lo), max(depth, hi))
    sk = int(bw * r.uniform(-0.2, 0.2))
    top = [(x + sk, y - depth), (x + bw + sk, y - depth), (x + bw, y), (x, y)]
    front = [(x, y), (x + bw, y), (x + bw, y + bh), (x, y + bh)]
    base = r.choice(BASES)
    d.polygon(front, fill=tuple(int(c * 0.8) for c in base)); d.polygon(top, fill=base)
    for face in (top, front):
        layer = img.copy(); pattern(ImageDraw.Draw(layer), face, r)
        mask = Image.new("L", img.size, 0); ImageDraw.Draw(mask).polygon(face, fill=255)
        img.paste(layer, (0, 0), mask)
    for _ in range(r.randint(2, 4)):
        face = top if r.random() < 0.7 else front
        polys.append(stick(img, sticker_quad(face, r), r, "sticker"))
    return img, polys
