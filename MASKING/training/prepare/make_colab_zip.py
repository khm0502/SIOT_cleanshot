# 640 학습 목록(data/train_640/lists/<이름>)을 코랩에서 그대로 쓸 수 있게 한 압축 파일로 묶는다. 압축 안: ds/train.txt·val.txt(./로 시작하는 상대 경로), ds/data.yaml(path: /content/ds), 사진·라벨, 시작 가중치 init.pt. 사진은 이미 jpg라 압축하지 않고 담는다(ZIP_STORED). 결과: colab/<이름>.zip. 상태: 작업중
import argparse
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "data/train_640"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("name")
    parser.add_argument("--init", default=str(ROOT / "training/label/runs/yolo11n_640_face_label/weights/best.pt"))
    args = parser.parse_args()
    src = BASE / "lists" / args.name
    out = ROOT / "colab" / f"{args.name}.zip"; out.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
        for split in ("train", "val"):
            rel = []
            for line in (src / f"{split}.txt").read_text(encoding="utf-8").split("\n"):
                if not line:
                    continue
                p = Path(line); r = p.relative_to(BASE).as_posix(); rel.append("./" + r)
                z.write(p, f"ds/{r}")
                lab = Path(str(p).replace("\\", "/").replace("/images/", "/labels/")).with_suffix(".txt")
                if lab.exists():
                    z.write(lab, "ds/" + lab.relative_to(BASE).as_posix())
            z.writestr(f"ds/{split}.txt", "\n".join(rel) + "\n")
            print(split, len(rel), flush=True)
        z.writestr("ds/data.yaml", "path: /content/ds\ntrain: /content/ds/train.txt\nval: /content/ds/val.txt\nnames:\n  0: label\n  1: face\n")
        z.write(args.init, "init.pt")
    print(out, round(out.stat().st_size / 1e9, 2), "GB")


if __name__ == "__main__":
    main()
