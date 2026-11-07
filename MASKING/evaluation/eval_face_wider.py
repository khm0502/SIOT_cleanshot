# 얼굴 검출기를 WIDER FACE val(1024 변환본)에서 평가한다. 검출기 종류(yunet / privacy)별로 원래 박스를 한 번 모아 raw json으로 저장하고, 점수 기준·박스 확장 조합마다 크기별(24px 미만 / 24~48 / 48 이상) 가림·놓침 개수, 얼굴과 전혀 안 겹친 박스 수, 누출 사진 수를 표로 낸다(채점은 face_score.py). invalid 표시 얼굴은 빼고 센다. 상태: 작업중
import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "evaluation"))
from face_score import VAL, load_gt, score_all  # noqa: E402


def collect(kind, model=None, side=None):
    if kind == "yunet":
        from detectors.face import FaceDetector
        det = FaceDetector(conf=0.3, side=side); get = lambda a: [(x, y, x + w, y + h, s) for x, y, w, h, s in det.raw(a)]
    else:
        from detectors.privacy import PrivacyDetector
        det = PrivacyDetector(**({"model_path": model} if model else {})); get = lambda a: [r[1:] for r in det.raw(a) if r[0] == "face"]
    g, _ = load_gt()
    out = {}
    for im in g["images"]:
        a = np.array(Image.open(VAL / "images" / im["file_name"]).convert("RGB").crop((0, 0, im["content_width"], im["content_height"])))
        out[im["file_name"]] = get(np.ascontiguousarray(a[:, :, ::-1]))
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("kind", choices=["yunet", "privacy"])
    parser.add_argument("out", type=Path)
    parser.add_argument("--conf", type=float, nargs="+", default=[0.3])
    parser.add_argument("--expand", type=float, nargs="+", default=[1.0, 1.4, 1.8])
    parser.add_argument("--side", type=int, help="yunet: 긴 변을 이 값으로 줄여 검사")
    parser.add_argument("--jobs", type=int, default=1, help="조합을 동시에 채점할 프로세스 수 (결과는 같다)")
    parser.add_argument("--model", help="privacy onnx 경로 (없으면 기본 모델). 결과 파일 이름에 모델 이름이 붙는다")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    tag = args.kind + (f"_{Path(args.model).stem}" if args.model else "") + (f"_side{args.side}" if args.side else "")
    path = args.out / f"{tag}_raw.json"
    raw = json.loads(path.read_text(encoding="utf-8")) if path.exists() else collect(args.kind, args.model, args.side)
    path.write_text(json.dumps(raw), encoding="utf-8")
    combos = [(c, e) for c in args.conf for e in args.expand]
    n = len(load_gt()[0]["images"]); rows = []
    for (c, e), (bins, det, fp, leak) in zip(combos, score_all(raw, path, combos, args.jobs)):
        rows.append({"conf": c, "expand": e, "bins": bins, "boxes": det, "false_boxes": fp, "leak_images": leak, "images": n})
        print(json.dumps(rows[-1], ensure_ascii=False))
    (args.out / f"{tag}_summary.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
