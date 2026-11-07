# 누출 사례를 가리기 전·후 사진으로 남긴다(SPEC §5). 얼굴: 공개 얼굴 사진 WIDER FACE 3,226장(이미 모아 둔 검출 결과 raw json 사용), 글자: COCO-Text 손글씨 사진 389장(검출기를 다시 돌림). 왼쪽 = 원본에 검출기 박스(빨강)와 덜 가려진 정답 영역(노랑), 오른쪽 = 검출기 박스를 노이즈로 가린 결과. 누출 사진 전체 이름은 leaks.txt에, 사진은 종류(행사·사진)별로 고르게 최대 N장. 결과: results/leaks/<세트>_<이름>/. 상태: 작업중
import argparse
import json
import random
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "evaluation")]
from metrics import score_image  # noqa: E402


def draw(im, boxes, leaked, out):
    a = np.array(im); m = a.copy(); b4 = im.copy(); d = ImageDraw.Draw(b4); rng = np.random.default_rng(0)
    W, H = im.size
    for x, y, w, h in boxes:
        x1, y1, x2, y2 = max(0, int(x)), max(0, int(y)), min(W, int(x + w) + 1), min(H, int(y + h) + 1)
        if x2 > x1 and y2 > y1:
            m[y1:y2, x1:x2] = rng.integers(0, 256, m[y1:y2, x1:x2].shape, dtype=np.uint8)
            d.rectangle([x1, y1, x2, y2], outline=(255, 0, 0), width=2)
    for r in leaked:
        x, y, w, h = r["bbox"]; d.rectangle([x, y, x + w, y + h], outline=(255, 230, 0), width=2)
    c = Image.new("RGB", (W * 2 + 10, H), (255, 255, 255)); c.paste(b4, (0, 0)); c.paste(Image.fromarray(m), (W + 10, 0)); c.save(out, quality=85)


def faces(name, conf, expand):
    from face_score import VAL, load_gt
    g, regs = load_gt()
    raw = json.loads((ROOT / f"results/face_eval/{name}_raw.json").read_text(encoding="utf-8"))
    for im in g["images"]:
        bx = []
        for x1, y1, x2, y2, s in raw[im["file_name"]]:
            if s >= conf:
                cx, cy, w, h = (x1 + x2) / 2, (y1 + y2) / 2, (x2 - x1) * expand, (y2 - y1) * expand
                bx.append([cx - w / 2, cy - h / 2, w, h])
        pic = lambda im=im: Image.open(VAL / "images" / im["file_name"]).convert("RGB").crop((0, 0, im["content_width"], im["content_height"]))
        yield im["file_name"], pic, regs.get(im["id"], []), bx, im["content_width"], im["content_height"]


def texts(model, conf, pad):
    from eval_text_cocotext import SRC, load_gt
    from detectors.text_yolo import TextYoloDetector
    from detectors.text import TextDetector
    det = TextYoloDetector(model_path=ROOT / "models" / model, conf=conf, pad=pad) if "yolo" in model else \
        TextDetector(model_path=ROOT / "models" / model, side=640, pad=pad)
    for n, split, regs, other in load_gt():
        if split != "val":
            continue
        im = Image.open(SRC / "images" / n).convert("RGB"); W, H = im.size; r = 1024 / max(W, H) if "yolo" in model else 1.0
        src = im.resize((round(W * r), round(H * r)), Image.BILINEAR) if r != 1.0 else im
        bx = [[b.x / r, b.y / r, b.w / r, b.h / r] for b in det.detect(np.ascontiguousarray(np.array(src)[:, :, ::-1]))]
        yield n, (lambda im=im: im), regs, bx, W, H


def main():
    p = argparse.ArgumentParser()
    p.add_argument("kind", choices=["face", "text"]); p.add_argument("name"); p.add_argument("--tag", required=True)
    p.add_argument("--conf", type=float, default=0.3); p.add_argument("--expand", type=float, default=2.2, help="얼굴: 박스 배율 / 글자: 여유 폭")
    p.add_argument("--n", type=int, default=50)
    a = p.parse_args()
    out = ROOT / "results/leaks" / a.tag; out.mkdir(parents=True, exist_ok=True)
    gen = faces(a.name, a.conf, a.expand) if a.kind == "face" else texts(a.name, a.conf, a.expand)
    rows, keep = [], {}
    for n, pic, regs, bx, W, H in gen:
        r = score_image(regs, bx, W, H)
        if not r["leak"]:
            continue
        leaked = [g for g, q in zip(regs, r["regions"]) if q["leak"] and not q["ambiguous"]]
        rows.append(f"{n}\t덜 가려진 {a.kind} {len(leaked)}개"); keep.setdefault(n.split("/")[0] if "/" in n else "all", []).append((n, pic, leaked, bx))
    (out / "leaks.txt").write_text(f"# 누출 사진 {len(rows)}장 (사진 이름, 덜 가려진 영역 수)\n" + "\n".join(rows) + "\n", encoding="utf-8")
    rng = random.Random(0); pools = [rng.sample(v, len(v)) for v in keep.values()]; picked = []
    while len(picked) < a.n and any(pools):
        for v in pools:
            if v and len(picked) < a.n:
                picked.append(v.pop())
    for n, pic, leaked, bx in picked:
        draw(pic(), bx, leaked, out / Path(n).name)
    print(a.tag, "누출", len(rows), "사진", len(picked))


if __name__ == "__main__":
    main()
