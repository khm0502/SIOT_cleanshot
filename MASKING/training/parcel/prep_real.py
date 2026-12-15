# 실제 택배 사진을 평가용/배경용으로 나눠 긴 변 1024로 줄여 저장하고(EXIF 회전 반영), 기존 운송장 검출기로 초안 박스를 뽑아
# 좌표 눈금과 함께 그린 확인용 그림을 만든다. 원본은 읽기만 한다.
# 사용: python prep_real.py <바탕화면 택배 폴더> <출력 폴더(data/parcel_dataset/real)>
import json
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from detectors.label import LabelDetector

MINE = "개인적으로 찍은 택배사진들"


def split(name):
    if name.startswith("KakaoTalk_20261124_133341536") or name in ("여러 택배들.jfif", "여러 택배들2.jpg"):
        return "eval"
    return "bg"


def main():
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    files = [src / "여러 택배들.jfif", src / "여러 택배들2.jpg"] + sorted((src / MINE).glob("*.jpg"))
    det = LabelDetector(pad=0.0, conf=0.1)
    font = ImageFont.truetype("C:/Windows/Fonts/malgun.ttf", 14)
    meta = []
    for f in files:
        sp = split(f.name)
        im = ImageOps.exif_transpose(Image.open(f)).convert("RGB")
        s = min(1.0, 1024 / max(im.size))
        im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
        stem = f.stem.replace("KakaoTalk_", "kt_").replace(" ", "_")
        (out / sp / "images").mkdir(parents=True, exist_ok=True)
        (out / "review").mkdir(parents=True, exist_ok=True)
        im.save(out / sp / "images" / f"{stem}.jpg", quality=92)
        boxes = det.detect(cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2BGR))
        props = [[int(b.x), int(b.y), int(b.x + b.w), int(b.y + b.h), round(float(b.score), 2)] for b in boxes]
        meta.append({"file": f"{sp}/images/{stem}.jpg", "source": str(f.relative_to(src)), "size": im.size, "proposals": props})
        # 확인용: 50px 눈금 + 초안 박스
        v = im.copy(); d = ImageDraw.Draw(v)
        for x in range(0, v.width, 50):
            d.line([(x, 0), (x, v.height)], fill=(255, 0, 0) if x % 100 == 0 else (255, 180, 180))
            if x % 100 == 0: d.text((x + 2, 2), str(x), fill=(255, 0, 0), font=font)
        for y in range(0, v.height, 50):
            d.line([(0, y), (v.width, y)], fill=(0, 0, 255) if y % 100 == 0 else (180, 180, 255))
            if y % 100 == 0: d.text((2, y + 2), str(y), fill=(0, 0, 255), font=font)
        for i, (x0, y0, x1, y1, sc) in enumerate(props):
            d.rectangle([x0, y0, x1, y1], outline=(0, 200, 0), width=3)
            d.text((x0 + 3, y0 + 3), f"{i}:{sc}", fill=(0, 160, 0), font=font)
        v.save(out / "review" / f"{sp}_{stem}.jpg", quality=88)
        print(sp, stem, im.size, len(props))
    (out / "proposals.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
