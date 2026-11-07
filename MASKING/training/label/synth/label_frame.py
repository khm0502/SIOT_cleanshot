# 하늘색 테두리 운송장(국내 대형 쇼핑몰 상자에 흔한 형식)을 그린다. 두꺼운 색 테두리 안에 흰 칸을 나누고, 위쪽에 큰 분류 번호(기호+숫자+영문), 양옆에 세로 바코드, 가운데에 받는 사람 칸, 아래에 큰 지역·번호 줄을 둔다. 이름·주소·번호는 모두 가짜이고 로고는 넣지 않는다. 상태: 작업중
from PIL import Image, ImageDraw

from label_render import SYL, barcode, fake, font, lines


def vbarcode(im, x, y, w, h, r):
    strip = Image.new("RGB", (h, w), (250, 250, 250))
    barcode(ImageDraw.Draw(strip), 0, 0, h, w, r)
    im.paste(strip.rotate(90, expand=True), (x, y))


def frame(r):
    name, addr, unit, phone = fake(r)
    w, h = r.randint(480, 560), r.randint(380, 460)
    border = r.choice([(70, 170, 225), (90, 185, 235), (60, 150, 215), (120, 200, 235)])
    im = Image.new("RGB", (w, h), border)
    d = ImageDraw.Draw(im)
    b = r.randint(10, 16)
    d.rectangle([b, b + 34, w - b, h - b], fill=(250, 250, 250))
    d.text((b + 6, 6), "".join(r.choice(SYL) for _ in range(r.randint(5, 8))) + f"  {r.randint(1000, 1999)}-{r.randint(1000, 9999)}", fill=(255, 255, 255), font=font(20, True))
    bar = int(w * 0.13)
    vbarcode(im, b + 4, b + 110, bar, int(h * 0.42), r)
    vbarcode(im, w - b - bar - 4, b + 60, bar, int(h * 0.5), r)
    d.text((b + 6, b + 44), f"{r.choice('ABCDEF')}.{r.randint(1, 9)}", fill=(20, 20, 20), font=font(40, True))
    d.rectangle([bar + b + 14, b + 40, w - bar - b - 14, b + 100], outline=border, width=3)
    d.text((bar + b + 24, b + 46), f"{r.choice('♣♠★◆●')} {r.randint(100, 399)} {r.choice('ABCDEFGH')}{r.randint(1, 9):02d}", fill=(20, 20, 20), font=font(34, True))
    d.text((w - bar - b - 90, b + 46), f"{r.randint(1, 12):02d}/{r.randint(1, 28):02d}", fill=(20, 20, 20), font=font(20, True))
    px0, py0, px1, py1 = bar + b + 14, b + 112, w - bar - b - 14, int(h * 0.75)
    d.rectangle([px0, py0, px1, py1], outline=border, width=4)
    d.text((px0 + 8, py0 + 8), f"{name}  {phone}", fill=(20, 20, 20), font=font(16, True))
    d.text((px0 + 8, py0 + 30), addr, fill=(20, 20, 20), font=font(15))
    d.text((px0 + 8, py0 + 50), unit, fill=(20, 20, 20), font=font(15))
    lines(d, px0 + 8, py0 + 74, px1 - px0 - 16, 3, r, 11)
    d.text((b + 8, int(h * 0.78)), f"{r.randint(10, 99)}{r.choice('ABCDE')} {r.choice(SYL)}{r.choice(SYL)}{r.randint(1, 9)}", fill=(20, 20, 20), font=font(22, True))
    d.text((int(w * 0.38), int(h * 0.76)), f"{r.choice('ABCDEFT')}{r.randint(1, 9)} {r.choice(SYL)}", fill=(20, 20, 20), font=font(42, True))
    d.text((int(w * 0.64), int(h * 0.78)), f"{r.choice(SYL)}{r.choice(SYL)} {r.randint(100, 9999)}", fill=(20, 20, 20), font=font(30, True))
    return im
