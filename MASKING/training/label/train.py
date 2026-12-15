# 운송장 검출기 학습.
import argparse
from pathlib import Path

from ultralytics import YOLO

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="yolo11n.pt", help="사전학습 가중치 (COCO 사전학습)")
    parser.add_argument("--data", default=str(ROOT / "data/train_1024/label/data.yaml"))
    parser.add_argument("--epochs", type=int, default=100)
    parser.add_argument("--imgsz", type=int, default=1024)
    parser.add_argument("--batch", type=int, default=8)
    parser.add_argument("--name", default="yolo11n_1024")
    parser.add_argument("--device", default="0")
    args = parser.parse_args()
    model = YOLO(args.model)
    model.train(data=args.data, epochs=args.epochs, imgsz=args.imgsz, batch=args.batch, device=args.device,
                project=str(ROOT / "training/label/runs"), name=args.name, exist_ok=True, seed=0, deterministic=True,
                patience=30, fliplr=0.5, mosaic=1.0, scale=0.5, workers=2, plots=True)


if __name__ == "__main__":
    main()
