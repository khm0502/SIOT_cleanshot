# 글자 영역 검출기(detectors/text.py)를 우리 현관 7장과 공개 운송장 22장에 돌려 사진별 검출 박스 수와 가린 면적을 저장하고 전후 사진을 만든다. 글자 정답이 없어 정확도는 재지 않는다(참고용). 결과: results/eval/text_<입력 크기>/. 상태: 작업중
import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "evaluation"))
from eval_sets import before_after, load  # noqa: E402
from metrics import masked_area  # noqa: E402


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--side", type=int, default=480)
    args = parser.parse_args()
    from detectors.text import TextDetector
    det = TextDetector(side=args.side)
    out = ROOT / f"results/eval/text_{args.side}"; (out / "home").mkdir(parents=True, exist_ok=True)
    res = {}
    for f in sorted((ROOT / "data/raw/home").glob("*.jpg")):
        im = load(f); b = det.detect(np.ascontiguousarray(np.array(im)[:, :, ::-1]))
        before_after(im, b, out / "home" / f.name)
        res[f.name] = {"boxes": len(b), "masked": round(float(masked_area([[x.x, x.y, x.w, x.h] for x in b], *im.size).mean()), 4)}
    (out / "summary.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    main()
