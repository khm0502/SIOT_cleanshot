# WIDER FACE val 얼굴 채점 함수 모음(eval_face_wider.py가 쓴다). 정답 읽기(invalid 얼굴은 ambiguous로 표시), 점수 기준·박스 확장 조합 하나의 크기별 가림·놓침 개수, 얼굴과 안 겹친 박스 수, 누출 사진 수 계산, 여러 조합을 프로세스 여러 개로 동시에 채점하기(결과는 하나씩 할 때와 같다). 상태: 검증됨(병렬·순차 결과 일치 확인)
import json
from pathlib import Path

from metrics import masked_area, score_image

VAL = Path(__file__).resolve().parents[1] / "data/processed_1024/wider_face/val"


def load_gt():
    g = json.loads((VAL / "annotations.json").read_text(encoding="utf-8"))
    regs = {}
    for a in g["annotations"]:
        regs.setdefault(a["image_id"], []).append({"kind": "face", "bbox": a["bbox"], "ambiguous": (a.get("attributes") or {}).get("invalid") == 1})
    return g, regs


def score(raw, conf, expand, g, regs):
    bins = {"<24": [0, 0], "24-48": [0, 0], ">=48": [0, 0]}
    det = fp = leak = 0
    for im in g["images"]:
        W, H = im["content_width"], im["content_height"]; rg = regs.get(im["id"], [])
        bx = []
        for x1, y1, x2, y2, s in raw[im["file_name"]]:
            if s >= conf:
                cx, cy, w, h = (x1 + x2) / 2, (y1 + y2) / 2, (x2 - x1) * expand, (y2 - y1) * expand
                bx.append([cx - w / 2, cy - h / 2, w, h])
        r = score_image(rg, bx, W, H); leak += r["leak"]
        for q in r["regions"]:
            if not q["ambiguous"]:
                bins[q["size_bin"]][1 if q["leak"] else 0] += 1
        gt = masked_area([q["bbox"] for q in rg], W, H)
        for x, y, w, h in bx:
            det += 1; fp += not gt[max(0, int(y)):int(y + h) + 1, max(0, int(x)):int(x + w) + 1].any()
    return bins, det, fp, leak


_W = {}


def _init(raw_path):
    g, regs = load_gt()
    _W.update(raw=json.loads(Path(raw_path).read_text(encoding="utf-8")), g=g, regs=regs)


def _score_one(ce):
    return score(_W["raw"], ce[0], ce[1], _W["g"], _W["regs"])


def score_all(raw, raw_path, combos, jobs=1):
    if jobs > 1:
        from multiprocessing import Pool
        with Pool(min(jobs, len(combos)), initializer=_init, initargs=(str(raw_path),)) as pool:
            return pool.map(_score_one, combos)
    g, regs = load_gt()
    return [score(raw, c, e, g, regs) for c, e in combos]
