# 한국식 가짜 운송장 이미지를 그린다(학습 보조용 합성, 평가에 쓰지 않음 — SPEC §4.1). 이름·주소·번호는 모두 무작위로 만든 가짜이고 실제 택배사 로고는 넣지 않는다. 종류: 하늘색 패널 운송장, 흰 표 운송장, 작은 바코드 스티커. 상태: 작업중
import random

from PIL import Image, ImageDraw, ImageFont

FONT = "C:/Windows/Fonts/malgun.ttf"
BOLD = "C:/Windows/Fonts/malgunbd.ttf"
SUR = "김이박최정강조윤장임한오서신권황안송류홍"
SYL = "민서준지현우영수진하은도윤재성희경태호연아"
CITY = ["서울특별시 마포구", "인천광역시 연수구", "경기도 성남시 분당구", "부산광역시 해운대구", "대전광역시 유성구", "경기도 수원시 영통구"]
ROAD = ["송도과학로", "월드컵북로", "판교역로", "센텀중앙로", "대학로", "광교중앙로"]


def font(size, bold=False):
    return ImageFont.truetype(BOLD if bold else FONT, size)


def fake(r):
    name = r.choice(SUR) + "*" + r.choice(SYL)
    addr = f"{r.choice(CITY)} {r.choice(ROAD)} {r.randint(1, 300)}"
    unit = f"{r.randint(101, 120)}동 {r.randint(1, 30)}{r.randint(1, 9):02d}호"
    phone = f"010-****-{r.randint(1000, 9999)}"
    return name, addr, unit, phone


def barcode(draw, x, y, w, h, r):
    cx = x
    while cx < x + w:
        bw = r.choice([1, 1, 2, 3])
        if r.random() < 0.55:
            draw.rectangle([cx, y, cx + bw - 1, y + h], fill=(20, 20, 20))
        cx += bw


def qr(draw, x, y, s, r):
    n = 21
    c = s / n
    for i in range(n):
        for j in range(n):
            finder = (i < 7 and j < 7) or (i < 7 and j >= n - 7) or (i >= n - 7 and j < 7)
            on = (min(i % 7, j % 7, 6 - i % 7, 6 - j % 7) != 1) if finder else r.random() < 0.5
            if on:
                draw.rectangle([x + j * c, y + i * c, x + (j + 1) * c, y + (i + 1) * c], fill=(20, 20, 20))


def lines(draw, x, y, w, rows, r, size=13):
    for k in range(rows):
        draw.text((x, y + k * (size + 4)), "".join(r.choice(SYL + "0123456789 -") for _ in range(r.randint(8, w // size))), fill=(40, 40, 40), font=font(size))


KINDS = {"panel": 0.3, "table": 0.25, "sticker": 0.15, "frame": 0.3}


def waybill(r: random.Random, kind=None):
    kind = kind or r.choices(list(KINDS), list(KINDS.values()))[0]
    if kind == "frame":
        from label_frame import frame
        return frame(r)
    name, addr, unit, phone = fake(r)
    if kind == "sticker":
        w, h = r.randint(180, 260), r.randint(55, 80)
        im = Image.new("RGB", (w, h), (250, 250, 250))
        d = ImageDraw.Draw(im)
        barcode(d, 8, 6, w - 16, h - 26, r)
        d.text((8, h - 18), "".join(r.choice("0123456789") for _ in range(14)), fill=(30, 30, 30), font=font(12))
        return im
    w, h = r.randint(420, 520), r.randint(260, 340)
    bg = r.choice([(250, 250, 250), (246, 248, 252), (252, 250, 240)])
    im = Image.new("RGB", (w, h), bg)
    d = ImageDraw.Draw(im)
    if kind == "panel":
        panel = r.choice([(170, 215, 240), (190, 225, 245), (250, 225, 170), (240, 200, 210)])
        px = int(w * r.uniform(0.38, 0.5))
        d.rectangle([px, 0, w, h], fill=panel)
        d.text((px + 10, 6), f"{r.choice('ABCDEFGH')}{r.randint(1, 9)} ★ {r.randint(100, 999)}", fill=(20, 20, 20), font=font(34, True))
        d.text((px + 10, 60), addr, fill=(20, 20, 20), font=font(17, True))
        d.text((px + 10, 84), unit, fill=(20, 20, 20), font=font(20, True))
        d.text((px + 10, 116), f"{name}  {phone}", fill=(20, 20, 20), font=font(16))
        barcode(d, px + 10, h - 70, w - px - 90, 40, r)
        d.text((w - 78, h - 52), f"{r.randint(100, 999)}", fill=(20, 20, 20), font=font(26, True))
        lines(d, 10, 12, px - 20, 4, r)
        barcode(d, 10, 100, px - 60, 34, r)
        lines(d, 10, 150, px - 20, 5, r, 12)
    else:
        d.rectangle([2, 2, w - 3, h - 3], outline=(30, 30, 30), width=2)
        for yy in (h * 0.22, h * 0.5, h * 0.72):
            d.line([2, yy, w - 3, yy], fill=(30, 30, 30), width=1)
        d.text((10, 8), f"{r.randint(1000, 9999)}-{r.randint(1000, 9999)}-{r.randint(1000, 9999)}", fill=(20, 20, 20), font=font(24, True))
        d.text((10, h * 0.24), f"받는분 {name}  {phone}", fill=(20, 20, 20), font=font(16))
        d.text((10, h * 0.24 + 22), f"{addr} {unit}", fill=(20, 20, 20), font=font(15))
        lines(d, 10, h * 0.52, w // 2, 3, r, 12)
        qr(d, w - h * 0.42, h * 0.52, h * 0.38, r)
        barcode(d, 10, h * 0.75, w - 20, h * 0.18, r)
    return im
