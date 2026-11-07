# 합성 장면을 만든다. corridor(): 점박이 벽·걸레받이·타일 바닥·문이 있는 아파트 복도를 그리고 택배(골판지·흰 상자·스티로폼·녹색 가방)를 0~3개 놓아 윗면·앞면에 가짜 운송장을 원근 변형해 붙인다. paste(): 실제 사진의 빈 곳에 운송장을 붙인다. 반환은 (RGB 이미지, 운송장 다각형 목록). 상태: 작업중
import random

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from label_render import waybill

BOX_COLORS = [(176, 135, 92), (190, 150, 105), (238, 238, 236), (245, 246, 248), (40, 120, 70)]


def coeffs(dst, w, h):
    src = [(0, 0), (w, 0), (w, h), (0, h)]
    a = []
    for (x, y), (u, v) in zip(dst, src):
        a += [[x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]]
    return np.linalg.solve(np.array(a, float), np.array(src, float).reshape(8)).tolist()


def stick(canvas, quad, r, kind=None):
    lab = waybill(r, kind)
    if r.random() < 0.5:
        lab = lab.filter(ImageFilter.GaussianBlur(r.uniform(0.3, 1.2)))
    W, H = canvas.size
    warped = lab.transform((W, H), Image.Transform.PERSPECTIVE, coeffs(quad, *lab.size), Image.Resampling.BILINEAR)
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).polygon(quad, fill=255)
    canvas.paste(warped, (0, 0), mask)
    return [c for p in quad for c in p]


def sub_quad(face, r, frac):
    (ax, ay), (bx, by), (cx, cy), (dx, dy) = face
    u0, v0 = r.uniform(0.05, 1 - frac[0] - 0.05), r.uniform(0.05, 1 - frac[1] - 0.05)
    def at(u, v):
        top = (ax + (bx - ax) * u, ay + (by - ay) * u)
        bot = (dx + (cx - dx) * u, dy + (cy - dy) * u)
        return (top[0] + (bot[0] - top[0]) * v, top[1] + (bot[1] - top[1]) * v)
    return [at(u0, v0), at(u0 + frac[0], v0), at(u0 + frac[0], v0 + frac[1]), at(u0, v0 + frac[1])]


def corridor(r: random.Random, W, H, n_boxes=None):
    base = np.array([r.randint(175, 215), r.randint(155, 190), r.randint(120, 160)])
    img = Image.new("RGB", (W, H), tuple(base))
    d = ImageDraw.Draw(img)
    horizon = int(H * r.uniform(0.25, 0.6))
    for _ in range(int(W * horizon / 250)):
        x, y = r.randint(0, W), r.randint(0, horizon)
        d.ellipse([x, y, x + r.randint(2, 6), y + r.randint(1, 4)], fill=tuple(int(c) for c in base * r.uniform(0.55, 0.85)))
    d.rectangle([0, horizon - int(H * 0.04), W, horizon], fill=(85, 70, 65))
    if r.random() < 0.7:
        x0 = r.randint(int(W * 0.3), int(W * 0.8))
        d.rectangle([x0, 0, W, horizon + 5], fill=(150, 135, 115))
        d.line([x0 + 40, 0, x0 + 40, horizon], fill=(120, 108, 92), width=3)
    tile = (r.randint(205, 230), r.randint(198, 222), r.randint(180, 205))
    d.rectangle([0, horizon, W, H], fill=tile)
    for k in range(-8, 16):
        d.line([W / 2 + (k - 4) * 60, horizon, W / 2 + (k - 4) * 260, H], fill=(150, 145, 135), width=2)
    y, step = horizon, 25
    while y < H:
        d.line([0, y, W, y], fill=(150, 145, 135), width=2); step *= 1.35; y += step
    polys = []
    for _ in range(r.choices([0, 1, 2, 3], [0.15, 0.55, 0.2, 0.1])[0] if n_boxes is None else n_boxes):
        bw = r.randint(int(W * 0.12), int(W * 0.4)); bh = int(bw * r.uniform(0.4, 0.8)); depth = int(bh * r.uniform(0.3, 0.6))
        x = r.randint(0, W - bw); y = r.randint(horizon + depth, H - bh) if H - bh > horizon + depth else horizon + depth
        sk = int(bw * r.uniform(-0.15, 0.15))
        top = [(x + sk, y - depth), (x + bw + sk, y - depth), (x + bw, y), (x, y)]
        front = [(x, y), (x + bw, y), (x + bw, y + bh), (x, y + bh)]
        col = r.choice(BOX_COLORS)
        x0, x1 = min(x, x + sk), max(x + bw, x + bw + sk)
        polys = [p for p in polys if max(p[0::2]) < x0 or min(p[0::2]) > x1 or max(p[1::2]) < y - depth or min(p[1::2]) > y + bh]
        d.polygon(front, fill=tuple(int(c * 0.85) for c in col)); d.polygon(top, fill=col)
        for face, frac in ((top, (r.uniform(0.35, 0.7), r.uniform(0.45, 0.85))), (front, (r.uniform(0.3, 0.6), r.uniform(0.3, 0.6)))):
            if r.random() < (0.85 if face is top else 0.3):
                polys.append(stick(img, sub_quad(face, r, frac), r))
    return img, polys, horizon


def paste(r: random.Random, img, avoid):
    W, H = img.size
    for _ in range(20):
        w = r.randint(int(W * 0.08), int(W * 0.35)); h = int(w * r.uniform(0.35, 0.75))
        x, y = r.randint(0, W - w), r.randint(0, H - h)
        if all(x + w < ax or ax + aw < x or y + h < ay or ay + ah < y for ax, ay, aw, ah in avoid):
            j = lambda: r.uniform(-0.08, 0.08) * w
            quad = [(x + j(), y + j()), (x + w + j(), y + j()), (x + w + j(), y + h + j()), (x + j(), y + h + j())]
            return [stick(img, quad, r)]
    return []
