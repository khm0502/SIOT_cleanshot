# 검출기 지연 측정(SPEC §6). "모듈:클래스"로 검출기를 불러 사진 폴더의 jpg마다 detect()를 반복 호출하고 p50·p95·최대(ms)를 낸다. 루빅파이에서 1024px 사진으로 돌려야 합격 기준과 비교할 수 있다. 상태: 미검증
import argparse
import importlib
import json
import statistics
import time
from pathlib import Path

import numpy as np
from PIL import Image


def load_detector(spec):
    module, cls = spec.split(":")
    return getattr(importlib.import_module(module), cls)()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("detector", help="모듈:클래스 (예: detectors.label:LabelDetector)")
    parser.add_argument("images", type=Path, help="jpg 폴더")
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--warmup", type=int, default=3)
    args = parser.parse_args()
    detector = load_detector(args.detector)
    files = sorted(args.images.rglob("*.jpg"))
    if not files:
        raise FileNotFoundError(f"jpg 없음: {args.images}")
    frames = [np.ascontiguousarray(np.array(Image.open(p).convert("RGB"))[:, :, ::-1]) for p in files]
    for img in frames[:args.warmup]:
        detector.detect(img)
    times = []
    for _ in range(args.repeat):
        for img in frames:
            start = time.perf_counter()
            detector.detect(img)
            times.append((time.perf_counter() - start) * 1000)
    times.sort()
    result = {"images": len(frames), "calls": len(times), "p50_ms": round(statistics.median(times), 2),
              "p95_ms": round(times[int(len(times) * 0.95) - 1], 2), "max_ms": round(times[-1], 2), "target_p95_ms": 200}
    print(json.dumps(result, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
