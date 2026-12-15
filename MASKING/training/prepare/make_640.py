# 1024x1024 학습 목록(data.yaml의 train/val txt)을 640x640 사본으로 만든다.
import argparse
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
D = ROOT / "data"
OUT = D / "train_640"


def label_of(p):
    return Path(str(p).replace("\\", "/").replace("/images/", "/labels/")).with_suffix(".txt")


def one(src):
    src = Path(src); dst = OUT / src.relative_to(D)
    if not dst.exists():
        dst.parent.mkdir(parents=True, exist_ok=True)
        Image.open(src).convert("RGB").resize((640, 640), Image.BILINEAR).save(dst, quality=95)
    lab, dlab = label_of(src), label_of(dst)
    dlab.parent.mkdir(parents=True, exist_ok=True)
    if lab.exists():
        shutil.copyfile(lab, dlab)
    return dst.as_posix()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("name", help="data/train_1024/<name>/data.yaml 기준 목록 폴더")
    args = parser.parse_args()
    src = D / "train_1024" / args.name; dst = OUT / "lists" / args.name
    dst.mkdir(parents=True, exist_ok=True)
    for split in ("train", "val"):
        files = [l for l in (src / f"{split}.txt").read_text(encoding="utf-8").split("\n") if l]
        with ThreadPoolExecutor(8) as ex:
            out = list(ex.map(one, files))
        (dst / f"{split}.txt").write_text("\n".join(out) + "\n", encoding="utf-8")
        print(split, len(out))
    (dst / "data.yaml").write_text(f"path: {OUT.as_posix()}\ntrain: {(dst / 'train.txt').as_posix()}\nval: {(dst / 'val.txt').as_posix()}\nnames:\n  0: label\n  1: face\n", encoding="utf-8")
    print(dst / "data.yaml")


if __name__ == "__main__":
    main()
