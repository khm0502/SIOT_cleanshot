# 택배 운송장 합성 데이터를 만든다. 정답은 운송장(label)·택배(parcel) 모두 네 꼭짓점.
# 두 방식: (1) 실제 사진(학습용으로 나눈 것) 위에 운송장·택배를 더 붙임 (2) 복도·바닥·선반 장면을 새로 그려 택배를 놓음.
# 운송장 재료는 잘라 낸 실제 운송장(label_crops)과 가짜 운송장(label_render.waybill). 비닐 주름·테이프·손글씨·반사광·가림·화면 밖 잘림·
# 원근·회전·흐림·잡음을 무작위로 넣는다. 가려진 정도는 픽셀 단위로 계산해 25% 미만만 보이는 운송장은 정답에서 뺀다.
# 사용: python synth_parcel.py --n 1500 --out data/parcel_dataset/synth [--preview 24] [--seed 0]
import argparse
import json
import math
import random
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "training/label/synth"))
from label_render import waybill  # noqa: E402

DS = ROOT / "data/parcel_dataset"
REAL = DS / "real"
FONT = "C:/Windows/Fonts/malgun.ttf"
BOLD = "C:/Windows/Fonts/malgunbd.ttf"
SIZES = [(1024, 768), (768, 1024), (768, 1024), (1024, 576), (1024, 1024)]
# 실제 사진 나누기: 학습(합성 바탕), 검증, 시험
ADD_VAL = {"add_03", "add_09", "add_11", "add_14", "add_19", "add_22"}

# ---------------------------------------------------------------- 기하

def coeffs(dst, w, h):
    src = [(0, 0), (w, 0), (w, h), (0, h)]
    a = []
    for (x, y), (u, v) in zip(dst, src):
        a += [[x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]]
    return np.linalg.solve(np.array(a, float), np.array(src, float).reshape(8)).tolist()


def rot(p, a):
    c, s = math.cos(a), math.sin(a)
    return (p[0] * c - p[1] * s, p[0] * s + p[1] * c)


def bilinear(face, u, v):
    (x0, y0), (x1, y1), (x2, y2), (x3, y3) = face
    return ((1 - u) * (1 - v) * x0 + u * (1 - v) * x1 + u * v * x2 + (1 - u) * v * x3,
            (1 - u) * (1 - v) * y0 + u * (1 - v) * y1 + u * v * y2 + (1 - u) * v * y3)


def face_size(f):
    d = lambda a, b: math.hypot(a[0] - b[0], a[1] - b[1])
    return (d(f[0], f[1]) + d(f[3], f[2])) / 2, (d(f[0], f[3]) + d(f[1], f[2])) / 2


def to_quad(pts):
    pts = np.array(pts, np.float32)
    if len(pts) == 4:
        return pts
    return cv2.boxPoints(cv2.minAreaRect(pts)).astype(np.float32)


def order_quad(q):
    q = np.array(q, np.float32)
    c = q.mean(0)
    q = q[np.argsort(np.arctan2(q[:, 1] - c[1], q[:, 0] - c[0]))]
    return np.roll(q, -int(np.argmin(q.sum(1))), 0)


def poly_area(q):
    q = np.array(q, np.float64)
    return 0.5 * abs(np.dot(q[:, 0], np.roll(q[:, 1], 1)) - np.dot(q[:, 1], np.roll(q[:, 0], 1)))

# ---------------------------------------------------------------- 그리기 도구

class Canvas:
    """그림 + 맨 위에 보이는 물체 번호(idmap) + 합성으로 덮인 곳(syn)"""

    def __init__(self, img):
        self.img = img.convert("RGB")
        self.W, self.H = self.img.size
        self.id = np.zeros((self.H, self.W), np.int32)
        self.syn = np.zeros((self.H, self.W), bool)
        self.items = []  # dict(cls, quad, real)

    def new_item(self, cls, quad, real=False):
        self.items.append({"cls": cls, "quad": np.array(quad, np.float32), "real": real})
        return len(self.items)  # 번호는 1부터

    def paste(self, tex, quad, oid=None, alpha=1.0, mark=True):
        q = np.array(quad, np.float32)
        x0, y0 = np.floor(q.min(0)).astype(int)
        x1, y1 = np.ceil(q.max(0)).astype(int)
        X0, Y0, X1, Y1 = max(0, x0), max(0, y0), min(self.W, x1), min(self.H, y1)
        if X1 <= X0 or Y1 <= Y0:
            return
        w, h = X1 - X0, Y1 - Y0
        lq = [(float(x - X0), float(y - Y0)) for x, y in q]
        tex = tex if tex.mode in ("RGB", "RGBA") else tex.convert("RGB")
        warped = tex.transform((w, h), Image.Transform.PERSPECTIVE, coeffs(lq, *tex.size), Image.Resampling.BILINEAR)
        mask = Image.new("L", (w, h), 0)
        ImageDraw.Draw(mask).polygon(lq, fill=255)
        if warped.mode == "RGBA":
            mask = Image.fromarray((np.asarray(mask, np.float32) * np.asarray(warped.split()[3], np.float32) / 255).astype(np.uint8))
            warped = warped.convert("RGB")
        if alpha < 1:
            mask = Image.fromarray((np.asarray(mask, np.float32) * alpha).astype(np.uint8))
        self.img.paste(warped, (X0, Y0), mask)
        if mark:
            m = np.asarray(mask) > 127
            if oid is not None:
                self.id[Y0:Y1, X0:X1][m] = oid
            self.syn[Y0:Y1, X0:X1] |= m

    def poly(self, pts, fill, oid=None, alpha=1.0, mark=True):
        lay = Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0))
        ImageDraw.Draw(lay).polygon([tuple(map(float, p)) for p in pts], fill=tuple(fill) + (int(255 * alpha),))
        self.img.paste(lay, (0, 0), lay)
        if mark and alpha > 0.8:
            m = np.asarray(lay.split()[3]) > 127
            if oid is not None:
                self.id[m] = oid
            self.syn |= m


def noise_tex(r, w, h, base, amp=12, fine=6):
    w, h = max(2, int(w)), max(2, int(h))
    low = np.random.default_rng(r.randint(0, 1 << 30)).normal(0, amp, (max(2, h // 40), max(2, w // 40), 1))
    low = cv2.resize(low, (w, h), interpolation=cv2.INTER_CUBIC)[..., None] if low.ndim == 3 else low
    low = low.reshape(h, w, 1)
    hi = np.random.default_rng(r.randint(0, 1 << 30)).normal(0, fine, (h, w, 1))
    a = np.array(base, np.float32)[None, None] + low + hi
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


KOR_PRINT = ["coupang", "로켓배송", "로켓프레시", "택배", "FRAGILE", "취급주의", "this side up", "BOX", "1577-7011", "우체국택배", "CJ대한통운", "한진택배", "LOGEN", "GS Postbox", "eco box", "물기주의"]


def cardboard(r, w, h, white=False):
    if white:
        base = r.choice([(236, 236, 232), (242, 242, 240), (228, 230, 230), (246, 244, 238)])
        im = noise_tex(r, w, h, base, 6, 4)
    else:
        base = r.choice([(196, 160, 115), (185, 148, 102), (205, 172, 128), (172, 132, 92), (214, 184, 144), (160, 120, 84)])
        im = noise_tex(r, w, h, base, 14, 7)
    d = ImageDraw.Draw(im)
    if r.random() < 0.55:  # 테이프 띠
        tw = int(h * r.uniform(0.08, 0.2))
        y = int(h * r.uniform(0.3, 0.7))
        col = r.choice([(176, 140, 95), (205, 180, 140), (60, 60, 60), (230, 225, 210), (40, 120, 70)])
        lay = Image.new("RGBA", im.size, (0, 0, 0, 0))
        ImageDraw.Draw(lay).rectangle([0, y - tw // 2, w, y + tw // 2], fill=col + (r.randint(120, 230),))
        im.paste(lay, (0, 0), lay)
    for _ in range(r.choice([0, 0, 1, 1, 2, 3])):  # 인쇄 글자
        s = int(min(w, h) * r.uniform(0.08, 0.22))
        if s < 8:
            continue
        txt = r.choice(KOR_PRINT)
        col = r.choice([(30, 30, 30), (40, 60, 150), (180, 40, 40), (30, 30, 30), (20, 100, 60)])
        d.text((r.uniform(0, w * 0.6), r.uniform(0, h * 0.8)), txt, fill=col, font=ImageFont.truetype(BOLD, s))
    return im


def vinyl_color(r):
    return r.choice([(150, 182, 214), (160, 190, 222), (236, 238, 240), (225, 228, 233), (120, 126, 138), (95, 100, 110), (200, 210, 225)])


def vinyl_tex(r, w, h, col):
    im = noise_tex(r, w, h, col, 10, 4)
    a = np.asarray(im, np.float32)
    lay = np.zeros(a.shape[:2], np.float32)
    rr = np.random.default_rng(r.randint(0, 1 << 30))
    for _ in range(r.randint(8, 25)):  # 주름: 밝은·어두운 선
        x0, y0, x1, y1 = rr.uniform(0, w), rr.uniform(0, h), rr.uniform(0, w), rr.uniform(0, h)
        cv2.line(lay, (int(x0), int(y0)), (int(x1), int(y1)), float(rr.choice([-1, 1]) * rr.uniform(20, 60)), int(max(2, min(w, h) * rr.uniform(0.01, 0.04))))
    lay = cv2.GaussianBlur(lay, (0, 0), max(1.5, min(w, h) * 0.015))
    a = np.clip(a + lay[..., None], 0, 255)
    return Image.fromarray(a.astype(np.uint8))

# ---------------------------------------------------------------- 재료

class Assets:
    def __init__(self, r):
        self.r = r
        self.crops = [Image.open(p).convert("RGB") for p in sorted((DS / "label_crops").glob("label_*.png"))]
        self.real_train, self.real_val, self.real_test = [], [], []
        anns = {}
        for f in ("annotations_final.json", "annotations_add_final.json", "annotations_addbg.json"):
            for k, v in json.loads((REAL / f).read_text(encoding="utf-8")).items():
                if not k.startswith("_"):
                    anns[k] = {"label": [to_quad(q).tolist() for q in v["label"]], "parcel": [to_quad(q).tolist() for q in v["parcel"]]}
        self.anns = anns
        for k in anns:
            stem = Path(k).stem
            if k.startswith("eval/"):
                self.real_test.append(k)
            elif stem in ADD_VAL:
                self.real_val.append(k)
            else:
                self.real_train.append(k)
        # 바닥·벽 질감: 학습용 실제 사진에서 택배·운송장이 없는 곳만 잘라 냄
        self.patches = []
        for k in self.real_train:
            im = Image.open(REAL / k).convert("RGB")
            m = np.zeros((im.height, im.width), np.uint8)
            for q in anns[k]["parcel"] + anns[k]["label"]:
                cv2.fillPoly(m, [np.array(q, np.int32)], 1)
            m = cv2.dilate(m, np.ones((25, 25), np.uint8))
            for _ in range(40):
                pw, ph = int(im.width * r.uniform(0.2, 0.45)), int(im.height * r.uniform(0.15, 0.35))
                x, y = r.randint(0, im.width - pw), r.randint(0, im.height - ph)
                if m[y:y + ph, x:x + pw].sum() == 0:
                    self.patches.append(im.crop((x, y, x + pw, y + ph)))
        # 택배 겉면 질감(쿠팡 가방·비닐·상자): 운송장이 없는 바탕 사진의 택배 안쪽
        self.surfaces = []
        for stem in ("add_01", "add_12", "add_15"):  # add_05·07은 바코드가 있어서 뺌
            k = f"add_bg/images/{stem}.jpg"
            im = Image.open(REAL / k).convert("RGB")
            for q in anns[k]["parcel"]:
                q = np.array(q)
                x0, y0 = q.min(0); x1, y1 = q.max(0)
                mx, my = (x1 - x0) * 0.18, (y1 - y0) * 0.18
                self.surfaces.append(im.crop((int(x0 + mx), int(y0 + my), int(x1 - mx), int(y1 - my))))

    def label_image(self, r, small=False):
        if r.random() < 0.65:
            im = r.choice(self.crops).copy()
        else:
            im = waybill(r, "sticker" if (small and r.random() < 0.5) else None)
        im = ImageEnhance.Brightness(im).enhance(r.uniform(0.75, 1.12))
        im = ImageEnhance.Contrast(im).enhance(r.uniform(0.75, 1.15))
        if r.random() < 0.25:  # 누렇게 바램
            a = np.asarray(im, np.float32) * np.array([1.0, 0.98, r.uniform(0.82, 0.95)])
            im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
        return im

# ---------------------------------------------------------------- 운송장 붙이기와 효과

def crumple(r, im):
    a = np.asarray(im)
    h, w = a.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    amp = min(w, h) * r.uniform(0.01, 0.035)
    fx, fy = r.uniform(1.5, 5) * 2 * math.pi / w, r.uniform(1.5, 5) * 2 * math.pi / h
    mx = xx + amp * np.sin(yy * fy + r.uniform(0, 6))
    my = yy + amp * np.sin(xx * fx + r.uniform(0, 6))
    out = cv2.remap(a, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    sh = (np.sin(xx * fx * 1.3 + 1) * np.sin(yy * fy * 0.7) * r.uniform(10, 35))[..., None]
    return Image.fromarray(np.clip(out.astype(np.float32) + sh, 0, 255).astype(np.uint8))


def place_on_face(r, face, aspect, frac=(0.3, 0.85)):
    Fw, Fh = face_size(face)
    if Fw < 6 or Fh < 6:
        return None
    p = r.random()
    ang = math.radians(r.gauss(0, 8) if p < 0.6 else r.choice([90, -90]) + r.gauss(0, 6) if p < 0.75 else 180 + r.gauss(0, 6) if p < 0.85 else r.uniform(-45, 45))
    for _ in range(6):
        lw = Fw * r.uniform(*frac)
        lh = lw / aspect
        ex = abs(lw / 2 * math.cos(ang)) + abs(lh / 2 * math.sin(ang))
        ey = abs(lw / 2 * math.sin(ang)) + abs(lh / 2 * math.cos(ang))
        if ex * 2 <= Fw * 0.97 and ey * 2 <= Fh * 0.97:
            cx, cy = r.uniform(ex, Fw - ex), r.uniform(ey, Fh - ey)
            pts = [rot(p, ang) for p in [(-lw / 2, -lh / 2), (lw / 2, -lh / 2), (lw / 2, lh / 2), (-lw / 2, lh / 2)]]
            return [bilinear(face, (cx + x) / Fw, (cy + y) / Fh) for x, y in pts]
        frac = (frac[0] * 0.75, frac[1] * 0.75)
    return None


def handwriting(r, cv, quad):
    q = np.array(quad)
    x0, y0 = q.min(0); x1, y1 = q.max(0)
    s = max(8, int(min(x1 - x0, y1 - y0) * r.uniform(0.25, 0.5)))
    txt = r.choice(["6/10", "F318", "714", "7/3", "G동", "1/2", "502", "정*민", "보관실", "B-12", "11/24"])
    col = r.choice([(40, 60, 180), (30, 30, 40), (190, 40, 40), (40, 60, 180)])
    t = Image.new("RGBA", (int(s * len(txt) * 0.9) + 10, int(s * 1.5)), (0, 0, 0, 0))
    ImageDraw.Draw(t).text((4, 0), txt, fill=col + (r.randint(170, 240),), font=ImageFont.truetype(FONT, s))
    t = t.rotate(r.uniform(-30, 30), expand=True, resample=Image.BICUBIC)
    cx, cy = r.uniform(x0, x1), r.uniform(y0, y1)
    cv.img.paste(t, (int(cx - t.width / 2), int(cy - t.height / 2)), t)


def effects(r, cv, quad, parcel_id, on_vinyl):
    q = np.array(quad)
    x0, y0 = q.min(0); x1, y1 = q.max(0)
    w, h = x1 - x0, y1 - y0
    if r.random() < 0.3:
        handwriting(r, cv, quad)
    if r.random() < 0.15:  # 테이프가 운송장을 가로지름
        th = max(3, min(w, h) * r.uniform(0.1, 0.3))
        a = r.uniform(-0.6, 0.6)
        cx, cy = r.uniform(x0, x1), r.uniform(y0, y1)
        L = max(w, h) * 1.6
        dx, dy = math.cos(a), math.sin(a)
        pts = [(cx - dx * L - dy * th, cy - dy * L + dx * th), (cx + dx * L - dy * th, cy + dy * L + dx * th),
               (cx + dx * L + dy * th, cy + dy * L - dx * th), (cx - dx * L + dy * th, cy - dy * L - dx * th)]
        opa = r.choice([0.35, 0.5, 0.65, 0.95])
        cv.poly(pts, r.choice([(176, 140, 95), (220, 215, 200), (60, 60, 60), (205, 180, 140)]), parcel_id, opa)
    if on_vinyl and r.random() < 0.45 or r.random() < 0.05:  # 비닐 반사·뿌연 막
        lay = Image.new("RGBA", (cv.W, cv.H), (0, 0, 0, 0))
        e = [x0 + w * r.uniform(-0.2, 0.5), y0 + h * r.uniform(-0.2, 0.5)]
        ImageDraw.Draw(lay).ellipse([e[0], e[1], e[0] + w * r.uniform(0.4, 1.0), e[1] + h * r.uniform(0.4, 1.0)], fill=(255, 255, 255, r.randint(60, 150)))
        lay = lay.filter(ImageFilter.GaussianBlur(float(max(2, min(w, h) * 0.08))))
        cv.img.paste(lay, (0, 0), lay)


def stick_label(r, cv, A, face, parcel_id, on_vinyl=False, small=False, frac=(0.3, 0.85)):
    lab = A.label_image(r, small)
    if on_vinyl:
        lab = crumple(r, lab)
    for _ in range(6):  # 이미 붙은 운송장과 많이 겹치면 다른 자리
        quad = place_on_face(r, face, lab.width / lab.height, frac)
        if quad is None:
            return
        q = np.array(quad); a0, a1 = q.min(0), q.max(0)
        clash = False
        for it in cv.items:
            if it["cls"] != "label":
                continue
            b0, b1 = it["quad"].min(0), it["quad"].max(0)
            iw, ih = min(a1[0], b1[0]) - max(a0[0], b0[0]), min(a1[1], b1[1]) - max(a0[1], b0[1])
            if iw > 0 and ih > 0 and iw * ih > 0.15 * min(np.prod(a1 - a0), np.prod(b1 - b0)):
                clash = True
                break
        if not clash or r.random() < 0.05:
            break
    else:
        return
    lid = cv.new_item("label", quad)
    cv.paste(lab, quad, lid)
    effects(r, cv, quad, parcel_id, on_vinyl)

# ---------------------------------------------------------------- 택배 그리기

def shadow(r, cv, pts):
    q = np.array(pts)
    lay = Image.new("RGBA", (cv.W, cv.H), (0, 0, 0, 0))
    ImageDraw.Draw(lay).polygon([tuple(p + [r.uniform(2, 10), r.uniform(2, 10)]) for p in q], fill=(0, 0, 0, r.randint(50, 110)))
    lay = lay.filter(ImageFilter.GaussianBlur(float(max(3, (q.max(0) - q.min(0)).max() * 0.04))))
    cv.img.paste(lay, (0, 0), lay)


def box(r, cv, A, cx, cy, W, kind, nlab, small):
    """앞면 아래 가운데가 (cx, cy), 앞면 너비 W 인 상자(골판지·흰 상자·쿠팡 가방)"""
    Hh = W * r.uniform(0.35, 0.9)
    D = W * r.uniform(0.35, 0.9)
    th = math.radians(r.gauss(0, 7))
    v = rot((D * r.uniform(-0.55, 0.55), -D * r.uniform(0.25, 0.6)), th)
    BL, BR = rot((-W / 2, 0), th), rot((W / 2, 0), th)
    TR, TL = rot((W / 2, -Hh), th), rot((-W / 2, -Hh), th)
    o = np.array([cx, cy])
    BL, BR, TR, TL = [np.array(p) + o for p in (BL, BR, TR, TL)]
    v = np.array(v)
    front = [TL, TR, BR, BL]
    top = [TL + v, TR + v, TR, TL]
    side = [TR, TR + v, BR + v, BR] if v[0] > 0 else [TL + v, TL, BL, BL + v]
    outline = np.array(front + top + side)
    hull = cv2.convexHull(outline.astype(np.float32)).reshape(-1, 2)
    shadow(r, cv, hull)
    pid = cv.new_item("parcel", to_quad(hull))
    light = r.uniform(0.8, 1.1)
    for f, k in ((side, 0.72), (front, 0.9), (top, 1.05)):
        fw, fh = face_size(f)
        if fw < 2 or fh < 2:
            continue
        if kind == "bag" and A.surfaces:
            s = r.choice(A.surfaces)
            tx, ty = r.uniform(0, 0.3), r.uniform(0, 0.3)
            tex = s.crop((int(s.width * tx), int(s.height * ty), s.width, s.height)).resize((max(8, int(fw)), max(8, int(fh))))
        else:
            tex = cardboard(r, fw, fh, white=(kind == "white"))
        tex = ImageEnhance.Brightness(tex).enhance(k * light)
        cv.paste(tex, f, pid)
    faces = {"top": top, "front": front, "side": side}
    for _ in range(nlab):
        which = r.choices(["top", "front", "side"], [0.55, 0.35, 0.1])[0]
        stick_label(r, cv, A, faces[which], pid, small=small)
    return hull


def vinyl(r, cv, A, cx, cy, W, nlab, small):
    """납작한 비닐 봉투: 둥근 네모를 기울여 그림"""
    Hh = W * r.uniform(0.55, 1.3)
    th = math.radians(r.uniform(-40, 40))
    n = 28
    pts = []
    for i in range(n):
        t = 2 * math.pi * i / n
        x = W / 2 * np.sign(math.cos(t)) * abs(math.cos(t)) ** 0.35
        y = Hh / 2 * np.sign(math.sin(t)) * abs(math.sin(t)) ** 0.35
        j = 1 + r.uniform(-0.06, 0.06)
        pts.append(np.array(rot((x * j, y * j), th)) + [cx, cy - Hh / 2])
    pts = np.array(pts)
    shadow(r, cv, pts)
    pid = cv.new_item("parcel", to_quad(pts))
    col = vinyl_color(r)
    x0, y0 = pts.min(0); x1, y1 = pts.max(0)
    tex = vinyl_tex(r, x1 - x0 + 2, y1 - y0 + 2, col)
    lay = Image.new("RGBA", (cv.W, cv.H), (0, 0, 0, 0))
    lay.paste(tex, (int(x0), int(y0)))
    m = Image.new("L", (cv.W, cv.H), 0)
    ImageDraw.Draw(m).polygon([tuple(p) for p in pts], fill=255)
    cv.img.paste(lay.convert("RGB"), (0, 0), m)
    mm = np.asarray(m) > 127
    cv.id[mm] = pid
    cv.syn |= mm
    face = [np.array(rot(p, th)) + [cx, cy - Hh / 2] for p in [(-W * 0.4, -Hh * 0.4), (W * 0.4, -Hh * 0.4), (W * 0.4, Hh * 0.4), (-W * 0.4, Hh * 0.4)]]
    for _ in range(nlab):
        stick_label(r, cv, A, face, pid, on_vinyl=True, small=small, frac=(0.35, 0.8))
    return pts


def parcel(r, cv, A, cx, cy, W, nlab=1, small=False):
    kind = r.choices(["card", "white", "bag", "vinyl"], [0.45, 0.1, 0.2, 0.25])[0]
    if kind == "vinyl":
        return vinyl(r, cv, A, cx, cy, W, nlab, small)
    return box(r, cv, A, cx, cy, W, kind, nlab, small)

# ---------------------------------------------------------------- 배경

def sign(r, cv, x, y, s):
    txt = r.choice(["우체국 F", "G동", "택배보관함", "702호", "관계자외 출입금지", "A-3", "B동 1층", "분리수거", "CCTV 촬영중", "732", "소화기", "경비실"])
    f = ImageFont.truetype(BOLD, max(8, int(s)))
    tw = f.getlength(txt)
    bg = r.choice([(245, 245, 245), (250, 250, 240), (40, 40, 45), (230, 60, 50)])
    fg = (20, 20, 20) if sum(bg) > 400 else (240, 240, 240)
    ImageDraw.Draw(cv.img).rectangle([x, y, x + tw + s * 0.6, y + s * 1.5], fill=bg)
    ImageDraw.Draw(cv.img).text((x + s * 0.3, y + s * 0.15), txt, fill=fg, font=f)


def background(r, W, H, A):
    mode = r.choices(["corridor", "floor", "shelf", "real"], [0.25, 0.1, 0.2, 0.45])[0]
    hz = int(H * r.uniform(0.15, 0.55)) if mode in ("corridor", "shelf") else 0
    if mode == "real" and A.patches:
        im = r.choice(A.patches).resize((W, H), Image.LANCZOS)
        if r.random() < 0.5:
            im = im.transpose(Image.FLIP_LEFT_RIGHT)
        return im, hz, mode
    floor_kind = r.choice(["granite", "tile", "wood", "dark"])
    fbase = {"granite": (165, 165, 160), "tile": (210, 200, 185), "wood": (170, 125, 85), "dark": (95, 90, 88)}[floor_kind]
    im = noise_tex(r, W, H, fbase, 4, 14 if floor_kind == "granite" else 5)
    d = ImageDraw.Draw(im)
    if floor_kind in ("tile", "granite", "dark"):  # 원근 줄눈
        vp = (W * r.uniform(0.2, 0.8), hz - H * r.uniform(0.3, 1.2))
        for i in range(-12, 13):
            d.line([vp, (W / 2 + i * W * r.uniform(0.14, 0.2), H * 1.6)], fill=tuple(int(c * 0.82) for c in fbase), width=2)
        y, step = hz + 5, H * 0.05
        while y < H:
            d.line([(0, y), (W, y)], fill=tuple(int(c * 0.82) for c in fbase), width=2)
            step *= 1.35
            y += step
    elif floor_kind == "wood":
        for x in range(0, W, max(20, W // r.randint(6, 12))):
            d.line([(x, hz), (x + W * 0.1, H)], fill=(120, 85, 55), width=2)
    if hz > 0:
        wb = r.choice([(205, 190, 165), (232, 232, 230), (160, 212, 165), (190, 190, 192), (215, 205, 190)])
        wall = noise_tex(r, W, hz, wb, 2.5, 8)
        im.paste(wall, (0, 0))
        d.rectangle([0, hz - max(3, H // 60), W, hz], fill=(70, 66, 62))
        if mode == "corridor" and r.random() < 0.6:  # 문
            dx = int(W * r.uniform(0.3, 0.75)); dw = int(W * r.uniform(0.25, 0.45))
            d.rectangle([dx, 0, dx + dw, hz], fill=r.choice([(120, 112, 104), (140, 136, 132), (95, 85, 78)]))
            d.rectangle([dx + 8, hz * 0.45, dx + 18, hz * 0.62], fill=(40, 40, 42))
    return im, hz, mode

# ---------------------------------------------------------------- 장면

MIX = {"base": (["close", "mid", "pile", "none"], [0.2, 0.4, 0.3, 0.1]),
       "wide": (["close", "mid", "far", "pile", "none"], [0.3, 0.25, 0.15, 0.2, 0.1])}


def scene_procedural(r, A, W, H, mix="base"):
    bg, hz, mode = background(r, W, H, A)
    cv = Canvas(bg)
    kind = r.choices(*MIX[mix])[0]
    for _ in range(r.randint(0, 3)):  # 헷갈리는 흰 표지
        sign(r, cv, r.uniform(0, W * 0.8), r.uniform(0, max(hz, H * 0.3)), r.uniform(10, 30))
    shelves = []
    if mode == "shelf":
        y = hz + H * r.uniform(0.15, 0.3)
        while y < H * 0.95:
            shelves.append(y)
            ImageDraw.Draw(cv.img).rectangle([0, y, W, y + H * 0.02], fill=r.choice([(150, 120, 90), (120, 120, 125), (180, 160, 130)]))
            sign(r, cv, r.uniform(0, W * 0.8), y + 2, r.uniform(9, 18))  # 선반 표지
            y += H * r.uniform(0.22, 0.35)
    if kind == "close":
        for _ in range(r.randint(1, 2)):
            Wd = W * (r.uniform(0.45, 1.05) if mix == "base" else r.uniform(0.55, 1.4))
            parcel(r, cv, A, r.uniform(W * 0.25, W * 0.75), r.uniform(H * 0.75, H * 1.15), Wd, nlab=r.choice([1, 1, 1, 2]))
    elif kind in ("mid", "none"):
        n = r.randint(1, 5) if kind == "mid" else r.randint(0, 3)
        ys = sorted(r.uniform(hz + (H - hz) * 0.25, H * 1.02) for _ in range(n))
        for y in ys:
            sc = (y - hz) / max(1, H - hz)
            parcel(r, cv, A, r.uniform(-0.05, 1.05) * W, y, W * r.uniform(0.12, 0.35) * (0.5 + sc), nlab=0 if kind == "none" else r.choices([1, 2, 0], [0.85, 0.1, 0.05])[0])
    elif kind == "far":  # 복도 끝처럼 멀리 놓인 택배 1~3개
        for _ in range(r.randint(1, 3)):
            y = hz + (H - hz) * r.uniform(0.02, 0.3)
            parcel(r, cv, A, r.uniform(0.05, 0.95) * W, y, W * r.uniform(0.04, 0.1), nlab=r.choice([1, 1, 2]), small=True)
    else:
        rows = shelves or sorted(r.uniform(hz + (H - hz) * 0.15, H * 1.02) for _ in range(r.randint(2, 5)))
        for y in rows:
            sc = (y - hz) / max(1, H - hz)
            x = -W * 0.05
            while x < W * 1.05:
                Wd = W * r.uniform(0.07, 0.2) * (0.5 + sc)
                parcel(r, cv, A, x + Wd / 2, y + r.uniform(-H * 0.02, H * 0.02), Wd, nlab=r.choices([1, 2, 0], [0.8, 0.1, 0.1])[0], small=True)
                x += Wd * r.uniform(0.7, 1.15)
    return cv, kind


def zoom_real(r, img, ann):
    """실제 사진에서 택배 하나 둘레를 잘라 크게 키운다(최대 3배). 정답 좌표도 같이 옮김"""
    pq = ann["parcel"]
    q = np.array(r.choice(pq), np.float32)
    x0, y0 = q.min(0); x1, y1 = q.max(0)
    cx, cy = (x0 + x1) / 2 + r.uniform(-0.15, 0.15) * (x1 - x0), (y0 + y1) / 2 + r.uniform(-0.15, 0.15) * (y1 - y0)
    side = max(x1 - x0, y1 - y0) * r.uniform(0.7, 1.8)
    w, h = (side, side * r.uniform(0.6, 1.0)) if r.random() < 0.5 else (side * r.uniform(0.6, 1.0), side)
    X0, Y0 = int(max(0, cx - w / 2)), int(max(0, cy - h / 2))
    X1, Y1 = int(min(img.width, cx + w / 2)), int(min(img.height, cy + h / 2))
    if X1 - X0 < 60 or Y1 - Y0 < 60:
        return img, ann
    sc = min(3.0, 1024 / max(X1 - X0, Y1 - Y0))
    out = img.crop((X0, Y0, X1, Y1)).resize((int((X1 - X0) * sc), int((Y1 - Y0) * sc)), Image.LANCZOS)
    mv = lambda qs: [((np.array(q, np.float32) - [X0, Y0]) * sc).tolist() for q in qs]
    return out, {"parcel": mv(ann["parcel"]), "label": mv(ann["label"])}


def scene_real(r, A, zoom=0.0):
    k = r.choice(A.real_train)
    img = Image.open(REAL / k).convert("RGB")
    ann = A.anns[k]
    zoomed = bool(ann["parcel"]) and r.random() < zoom
    if zoomed:
        img, ann = zoom_real(r, img, ann)
    cv = Canvas(img)
    for q in ann["parcel"]:
        cv.new_item("parcel", q, real=True)
    for q in ann["label"]:
        cv.new_item("label", q, real=True)
    pq = ann["parcel"]
    med = np.median([face_size(order_quad(q))[0] for q in pq]) if pq else cv.W * 0.25
    # 기존 택배 위에 운송장을 더 붙임
    if pq:
        for _ in range(r.choice([1, 1, 2])):
            j = r.randrange(len(pq))
            face = [tuple(p) for p in order_quad(pq[j])]
            pid = j + 1
            stick_label(r, cv, A, face, pid, on_vinyl=r.random() < 0.3, small=med < cv.W * 0.15, frac=(0.2, 0.45))
    # 택배를 더 놓음
    for _ in range(r.choice([0, 0, 1]) if zoomed else r.choice([0, 1, 1, 2, 3])):
        Wd = med * r.uniform(0.6, 1.4)
        parcel(r, cv, A, r.uniform(0, cv.W), r.uniform(cv.H * 0.35, cv.H * 1.05), Wd, nlab=r.choices([1, 2], [0.9, 0.1])[0], small=Wd < cv.W * 0.15)
    return cv, f"{'zoom' if zoomed else 'real'}:{Path(k).stem}"

# ---------------------------------------------------------------- 마무리(원근·밝기·흐림)와 정답 계산

def finish(r, cv):
    W, H = cv.W, cv.H
    img = np.asarray(cv.img).copy()
    # 원근·회전
    M = np.eye(3)
    if r.random() < 0.7:
        j = 0.06
        src = np.float32([[0, 0], [W, 0], [W, H], [0, H]])
        dst = src + np.float32([[r.uniform(-j, j) * W, r.uniform(-j, j) * H] for _ in range(4)])
        ang = math.radians(r.uniform(-10, 10)); s = r.uniform(0.92, 1.1)
        c = np.array([W / 2, H / 2])
        dst = np.float32([np.array(rot(p - c, ang)) * s + c for p in dst])
        M = cv2.getPerspectiveTransform(src, dst)
        fill = tuple(int(x) for x in img.reshape(-1, 3).mean(0))
        img = cv2.warpPerspective(img, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=fill)
    idm = cv2.warpPerspective(cv.id.astype(np.float32), M, (W, H), flags=cv2.INTER_NEAREST, borderValue=-1).astype(np.int32)
    syn = cv2.warpPerspective(cv.syn.astype(np.uint8), M, (W, H), flags=cv2.INTER_NEAREST, borderValue=0).astype(bool)
    inside = cv2.warpPerspective(np.ones((H, W), np.uint8), M, (W, H), flags=cv2.INTER_NEAREST, borderValue=0).astype(bool)
    # 밝기·색·흐림·잡음
    a = img.astype(np.float32)
    a = a * r.uniform(0.6, 1.25) + r.uniform(-20, 20)
    a = a * np.array([r.uniform(0.92, 1.08), 1, r.uniform(0.9, 1.1)])
    if r.random() < 0.15:  # 어두운 구석
        yy, xx = np.mgrid[0:H, 0:W]
        v = 1 - 0.45 * (((xx - W / 2) / W) ** 2 + ((yy - H / 2) / H) ** 2) * 4
        a *= np.clip(v, 0.4, 1)[..., None]
    img = np.clip(a, 0, 255).astype(np.uint8)
    if r.random() < 0.3:
        img = cv2.GaussianBlur(img, (0, 0), r.uniform(0.5, 1.8))
    if r.random() < 0.1:
        k = r.randint(5, 13); ker = np.zeros((k, k), np.float32); ker[k // 2] = 1 / k
        img = cv2.filter2D(img, -1, cv2.warpAffine(ker, cv2.getRotationMatrix2D((k / 2, k / 2), r.uniform(0, 180), 1), (k, k)))
    if r.random() < 0.15:
        f = r.uniform(0.35, 0.7)
        img = cv2.resize(cv2.resize(img, (int(W * f), int(H * f)), interpolation=cv2.INTER_AREA), (W, H), interpolation=cv2.INTER_LINEAR)
    img = np.clip(img.astype(np.float32) + np.random.default_rng(r.randint(0, 1 << 30)).normal(0, r.uniform(0, 7), img.shape), 0, 255).astype(np.uint8)
    ok, buf = cv2.imencode(".jpg", img[..., ::-1], [cv2.IMWRITE_JPEG_QUALITY, r.randint(55, 95)])
    img = cv2.imdecode(buf, cv2.IMREAD_COLOR)[..., ::-1]
    # 정답: 픽셀 단위로 보이는 부분을 계산
    out = {"label": [], "parcel": []}
    for i, it in enumerate(cv.items, 1):
        q = cv2.perspectiveTransform(it["quad"].reshape(-1, 1, 2), M).reshape(-1, 2)
        full = np.zeros((H, W), np.uint8)
        cv2.fillPoly(full, [np.round(q).astype(np.int32)], 1)
        area = max(poly_area(q), 1.0)
        vis = full.astype(bool) & inside & ((~syn) if it["real"] else (idm == i))
        frac = vis.sum() / area
        # 운송장은 조금이라도 보이면(5% 이상, 40픽셀 이상) 정답에 넣는다: 보이는 조각도 가려야 하므로
        keep = 0.05 if it["cls"] == "label" else 0.15
        minpx = 40 if it["cls"] == "label" else 150
        if frac < keep or vis.sum() < minpx:
            continue
        inside_frame = (q[:, 0] >= 0).all() and (q[:, 0] <= W).all() and (q[:, 1] >= 0).all() and (q[:, 1] <= H).all()
        if frac >= 0.9 and inside_frame:
            qq = q
        else:
            ys, xs = np.nonzero(vis)
            qq = cv2.boxPoints(cv2.minAreaRect(np.stack([xs, ys], 1).astype(np.float32)))
        qq = np.clip(order_quad(qq), [0, 0], [W, H])
        out[it["cls"]].append([[round(float(x), 1), round(float(y), 1)] for x, y in qq])
    return Image.fromarray(img), out


def draw_overlay(img, ann):
    im = img.copy(); d = ImageDraw.Draw(im)
    for q in ann["parcel"]:
        d.polygon([tuple(p) for p in q], outline=(30, 90, 255), width=2)
    for q in ann["label"]:
        d.polygon([tuple(p) for p in q], outline=(255, 30, 30), width=2)
    return im


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=1500)
    ap.add_argument("--real_frac", type=float, default=1 / 3)
    ap.add_argument("--out", default=str(DS / "synth"))
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--mix", default="base", choices=list(MIX), help="wide = 가까이·멀리를 더 많이")
    ap.add_argument("--zoom", type=float, default=0.0, help="실제 사진 장면 중 크게 확대하는 비율")
    ap.add_argument("--prefix", default="syn")
    ap.add_argument("--preview", type=int, default=0, help="정답을 그린 확인용 그림도 이만큼 저장")
    args = ap.parse_args()
    r = random.Random(args.seed)
    np.random.seed(args.seed)
    A = Assets(r)
    out = Path(args.out)
    (out / "images").mkdir(parents=True, exist_ok=True)
    if args.preview:
        (out / "preview").mkdir(exist_ok=True)
    meta = {"split_real": {"train": A.real_train, "val": A.real_val, "test": A.real_test}, "images": {}}
    stats = {"label": 0, "parcel": 0, "empty": 0}
    for i in range(args.n):
        if r.random() < args.real_frac:
            cv, kind = scene_real(r, A, args.zoom)
        else:
            W, H = r.choice(SIZES)
            cv, kind = scene_procedural(r, A, W, H, args.mix)
        img, ann = finish(r, cv)
        name = f"{args.prefix}_{i:05d}.jpg"
        img.save(out / "images" / name, quality=95)
        meta["images"][name] = {"size": list(img.size), "kind": kind, **ann}
        stats["label"] += len(ann["label"]); stats["parcel"] += len(ann["parcel"]); stats["empty"] += not ann["label"]
        if i < args.preview:
            draw_overlay(img, ann).save(out / "preview" / name, quality=85)
        if (i + 1) % 100 == 0:
            print(i + 1, stats, flush=True)
    (out / "annotations.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    print("done", args.n, stats, "real:", len(A.real_train), len(A.real_val), len(A.real_test), "crops", len(A.crops), "patches", len(A.patches), "surfaces", len(A.surfaces))


if __name__ == "__main__":
    main()
