# 새로 학습한 운송장+얼굴 통합 모델(best.pt)을 한 번에 평가한다. ① onnx 변환(640, opset 17) ② 1024→640 Resize 붙이기(models/<이름>.onnx) ③ WIDER val 얼굴 크기별 평가(점수 0.05~0.3, 여유 폭 1.4~2.2배) ④ 운송장·실제 사진 평가(eval_sets privacy) ⑤ YuNet·이전 통합 모델과 비교표를 출력하고 results/compare_<이름>.json에 저장. 사용: python evaluation/eval_new_privacy.py colab/best.pt privacy_yolo11n_640_all. 상태: 작업중
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable


def run(*cmd):
    print(">", " ".join(map(str, cmd)), flush=True)
    subprocess.run([PY, *map(str, cmd)], cwd=ROOT, check=True)


def pick(rows, conf, expand):
    return next(r for r in rows if abs(r["conf"] - conf) < 1e-6 and abs(r["expand"] - expand) < 1e-6)


def line(name, r):
    b = r["bins"]; f = lambda k: f"{b[k][0]}/{sum(b[k])} ({b[k][0] / sum(b[k]):.1%})"
    tot = sum(v[0] for v in b.values()), sum(sum(v) for v in b.values())
    return (f"{name:28s} >=48 {f('>=48'):22s} 24-48 {f('24-48'):22s} <24 {f('<24'):22s} 전체 {tot[0]}/{tot[1]} ({tot[0] / tot[1]:.1%})"
            f"  누출 {r['leak_images']}/{r['images']}  잘못 가린 박스 {r['false_boxes']}/{r['boxes']}")


def main():
    pt, name = Path(sys.argv[1]), sys.argv[2]
    onnx = ROOT / "models" / f"{name}.onnx"
    if not onnx.exists():
        from ultralytics import YOLO
        exported = Path(YOLO(str(pt)).export(format="onnx", imgsz=640, opset=17))
        run("training/label/add_resize.py", exported, onnx)
        shutil.copy(pt, ROOT / "models" / f"{name}.pt")
    fe = ROOT / "results/face_eval"
    run("evaluation/eval_face_wider.py", "privacy", fe, "--model", onnx, "--conf", 0.05, 0.1, 0.2, 0.3, "--expand", 1.4, 1.8, 2.2, "--jobs", 6)
    run("evaluation/eval_sets.py", "privacy", "--model", onnx)
    new = json.loads((fe / f"privacy_{name}_summary.json").read_text(encoding="utf-8"))
    yun = json.loads((fe / "yunet_summary.json").read_text(encoding="utf-8"))
    old = json.loads((fe / "privacy_summary.json").read_text(encoding="utf-8"))
    print("\n== WIDER val 얼굴 (여유 폭 1.8배) ==")
    print(line("YuNet 0.3", pick(yun, 0.3, 1.8)))
    print(line("이전 통합 0.1", pick(old, 0.1, 1.8)))
    for c in (0.05, 0.1, 0.2, 0.3):
        print(line(f"새 통합 {c}", pick(new, c, 1.8)))
    print("\n== 새 통합, 점수 0.1, 여유 폭별 ==")
    for e in (1.4, 1.8, 2.2):
        print(line(f"새 통합 0.1 x{e}", pick(new, 0.1, e)))
    sets = json.loads((ROOT / "results/eval" / name / "summary.json").read_text(encoding="utf-8"))
    olds = json.loads((ROOT / "results/eval/privacy_yolo11n_640/summary.json").read_text(encoding="utf-8"))
    print("\n== 운송장·실제 사진 (새 / 이전 통합) ==")
    for k in ("public22", "porch70"):
        print(k, "새", json.dumps(sets.get(k), ensure_ascii=False)[:300]); print(k, "전", json.dumps(olds.get(k), ensure_ascii=False)[:300])
    out = {"new": new, "sets": sets}
    (ROOT / f"results/compare_{name}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
