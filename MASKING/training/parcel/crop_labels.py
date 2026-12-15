# 운송장 사진에서 운송장만 잘라 반듯하게 편다(네 모서리 → 직사각형).
# 사용: python crop_labels.py <운송장 사진 폴더> <출력 폴더>
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

# 파일 이름 → 운송장 네 모서리 목록 [(좌상, 우상, 우하, 좌하)]. None 이면 사진 전체가 운송장
QUADS = {
    "cj대한통운.jpg": None, "cj대한통운2.jpg": None, "cj대한통운3.jpg": None, "cj대한통운4.jpg": None,
    "CU편의점.jfif": [[(78, 152), (868, 122), (878, 476), (28, 507)]],
    "CU편의점2.png": [[(42, 178), (835, 178), (835, 568), (37, 568)]],
    "CU편의점3.png": None,
    "e마트 + CU편의점.jfif": [[(45, 3), (495, 3), (495, 188), (45, 188)],
                            [(45, 192), (495, 192), (495, 385), (45, 385)]],
    "GS편의점.jfif": None,
    "로젠.gif": None, "로젠2.png": None,
    "로젠3.png": [[(3, 45), (350, 45), (350, 195), (3, 195)]],
    "롯데1.png": None, "롯데2.jpg": None,
    "롯데3.jpg": [[(135, 160), (1148, 158), (1148, 708), (138, 672)]],
    "우체국.png": [[(5, 3), (586, 3), (586, 324), (5, 324)]],  # 왼쪽 상자 배경 4줄, 오른쪽 끝 배경 줄 잘라냄
    "우체국2.jpg": None,
    "쿠팡.jpg": None,
    "쿠팡2.jfif": [[(5, 25), (470, 12), (495, 365), (5, 378)]],
    "쿠팡3.jfif": [[(10, 25), (500, 8), (505, 385), (10, 385)]],
    "쿠팡4.jfif": [[(20, 8), (468, 12), (472, 386), (20, 386)]],
    "한진.png": None, "한진2.png": None, "한진3.jfif": None, "한진4.jpg": None,
}
# 운송장이 아니라 빼는 것 (16·17은 실제 택배 사진이라 라벨용으로 따로 씀)
SKIP = {"여러 택배들.jfif": "실제 사진(라벨용)", "여러 택배들2.jpg": "실제 사진(라벨용)",
        "여러 택배들3.jpg": "상자 그림", "쿠팡 택배 종류.png": "상자 종류 표"}


def homography(src, dst):
    A = []
    for (x, y), (u, v) in zip(src, dst):
        A += [[x, y, 1, 0, 0, 0, -u * x, -u * y, -u], [0, 0, 0, x, y, 1, -v * x, -v * y, -v]]
    _, _, vt = np.linalg.svd(np.array(A, float))
    return vt[-1].reshape(3, 3)


def warp(im, q):
    (x0, y0), (x1, y1), (x2, y2), (x3, y3) = q
    w = int(round((np.hypot(x1 - x0, y1 - y0) + np.hypot(x2 - x3, y2 - y3)) / 2))
    h = int(round((np.hypot(x3 - x0, y3 - y0) + np.hypot(x2 - x1, y2 - y1)) / 2))
    H = homography([(0, 0), (w, 0), (w, h), (0, h)], q)  # 결과 좌표 → 원본 좌표
    H = H / H[2, 2]
    coeffs = H.flatten()[:8]
    return im.transform((w, h), Image.PERSPECTIVE, coeffs, Image.BICUBIC)


def main():
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    meta, crops = [], []
    for name, quads in QUADS.items():
        im = ImageOps.exif_transpose(Image.open(src / name))
        if getattr(im, "n_frames", 1) > 1:
            im.seek(0)
        im = im.convert("RGB")
        for k, q in enumerate(quads or [None]):
            c = im if q is None else warp(im, q)
            fn = f"label_{len(crops) + 1:02d}.png"
            c.save(out / fn)
            crops.append((fn, name, c))
            meta.append({"crop": fn, "source": name, "quad": q, "size": c.size})
    (out / "crops.json").write_text(json.dumps({"crops": meta, "skipped": SKIP}, ensure_ascii=False, indent=1), encoding="utf-8")
    # 확인용 격자
    cell, cols = 330, 5
    rows = (len(crops) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cell, rows * (cell + 40)), (235, 235, 235))
    d = ImageDraw.Draw(sheet)
    font = ImageFont.truetype("C:/Windows/Fonts/malgun.ttf", 16)
    for i, (fn, name, c) in enumerate(crops):
        x, y = (i % cols) * cell, (i // cols) * (cell + 40)
        t = c.copy(); t.thumbnail((cell - 10, cell - 10))
        sheet.paste(t, (x + 5, y + 5))
        d.text((x + 5, y + cell - 2), f"{fn}", fill=(0, 0, 0), font=font)
        d.text((x + 5, y + cell + 17), f"← {name}", fill=(90, 90, 90), font=font)
    sheet.save(out / "확인용_한눈에보기.jpg", quality=88)
    print(len(crops), "crops ->", out)


if __name__ == "__main__":
    main()
