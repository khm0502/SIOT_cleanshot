# 합성 학습 데이터를 만든다. 복도 장면 N장 + 실제 train 사진에 가짜 운송장을 붙인 M장을 밝기·흐림·잡음·JPEG로 흔든 뒤 1024x1024(오른쪽·아래 회색 채움)로 data/train_1024/label_synth/train/{images,labels}에 YOLO 형식으로 저장하고, 실제 train+합성 train / 실제 valid를 쓰는 data.yaml을 만든다. 같은 seed면 같은 결과. 상태: 작업중
import argparse
import io
import json
import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter

from bag import bag_scene
from scene import corridor, paste

ROOT = Path(__file__).resolve().parents[3]
REAL = ROOT / "data/train_1024/label"


def jitter(img, r):
    img = ImageEnhance.Brightness(img).enhance(r.uniform(0.55, 1.3))
    img = ImageEnhance.Contrast(img).enhance(r.uniform(0.7, 1.2))
    if r.random() < 0.4:
        img = img.filter(ImageFilter.GaussianBlur(r.uniform(0.3, 1.5)))
    a = np.asarray(img, dtype=np.float32) + np.random.default_rng(r.randint(0, 1 << 30)).normal(0, r.uniform(0, 8), (img.size[1], img.size[0], 3))
    buf = io.BytesIO()
    Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).save(buf, "JPEG", quality=r.randint(55, 92))
    return Image.open(buf).convert("RGB")


def save(img, polys, out, name):
    W, H = img.size
    canvas = Image.new("RGB", (1024, 1024), (114, 114, 114))
    canvas.paste(img, (0, 0))
    canvas.save(out / "images" / f"{name}.jpg", quality=92)
    rows = []
    for p in polys:
        xs, ys = np.clip(p[0::2], 0, W), np.clip(p[1::2], 0, H)
        x0, y0, x1, y1 = xs.min(), ys.min(), xs.max(), ys.max()
        if x1 - x0 > 3 and y1 - y0 > 3:
            rows.append(f"0 {(x0 + x1) / 2048:.6f} {(y0 + y1) / 2048:.6f} {(x1 - x0) / 1024:.6f} {(y1 - y0) / 1024:.6f}")
    (out / "labels" / f"{name}.txt").write_text("\n".join(rows) + ("\n" if rows else ""), encoding="utf-8")
    return len(rows)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenes", type=int, default=900)
    parser.add_argument("--pastes", type=int, default=400)
    parser.add_argument("--bags", type=int, default=400, help="무늬 가방 + 작은 바코드 스티커 장면 수")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--v1", action="store_true", help="첫 합성과 같은 구성(하늘색 패널 45%·흰 표 35%·스티커 20%, 테두리형 없음)")
    args = parser.parse_args()
    if args.v1:
        import label_render
        label_render.KINDS.clear(); label_render.KINDS.update({"panel": 0.45, "table": 0.35, "sticker": 0.2})
    r = random.Random(args.seed)
    out = ROOT / "data/train_1024/label_synth/train"
    (out / "images").mkdir(parents=True, exist_ok=True); (out / "labels").mkdir(parents=True, exist_ok=True)
    n_box = 0
    for k in range(args.scenes):
        W, H = r.choice([(1024, 768), (768, 1024), (1024, 576)])
        img, polys, _ = corridor(r, W, H)
        n_box += save(jitter(img, r), polys, out, f"sc_{k:04d}")
    for k in range(args.bags):
        W, H = r.choice([(1024, 768), (768, 1024), (1024, 576)])
        img, polys = bag_scene(r, W, H)
        n_box += save(jitter(img, r), polys, out, f"bg_{k:04d}")
    real = json.loads((REAL / "train/annotations.json").read_text(encoding="utf-8"))
    for k in range(args.pastes):
        im = r.choice(real["images"])
        img = Image.open(REAL / "train/images" / im["file_name"]).convert("RGB").crop((0, 0, im["content_width"], im["content_height"]))
        boxes = [a["bbox"] for a in real["annotations"] if a["image_id"] == im["id"]]
        polys = [[x, y, x + w, y, x + w, y + h, x, y + h] for x, y, w, h in boxes]
        polys += paste(r, img, boxes)
        n_box += save(jitter(img, r), polys, out, f"rp_{k:04d}")
    yaml = (f"path: {ROOT.as_posix()}/data/train_1024\ntrain:\n  - label/train/images\n  - label_synth/train/images\n"
            f"val: label/valid/images\ntest: label/test/images\nnames:\n  0: label\n")
    (ROOT / "data/train_1024/label_synth/data.yaml").write_text(yaml, encoding="utf-8")
    print(f"합성 {args.scenes + args.pastes + args.bags}장, 운송장 박스 {n_box}")


if __name__ == "__main__":
    main()
