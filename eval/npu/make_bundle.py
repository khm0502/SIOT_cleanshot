"""NPU 모델 묶음 만들기 — 서버에서 직접 컴파일한 encoder/decoder.bin 에 맞춰 Qualcomm EPContext 래퍼 ONNX·metadata.json 의 양자화 값을 바꿔 넣는다.

상태: 검증됨 — 2026-11-06 기본 보정값으로 직접 컴파일한 묶음이 Qualcomm 배포본과 같은 결과 (eval/results/stt_npu-own-default_*: CER 0.154)
입력: --bins 폴더 (encoder.bin, decoder.bin, encoder.json, decoder.json — json 은 qnn-context-binary-utility 출력)
래퍼 구조: 입력 DQ→Q→EPContext→DQ→Q 출력. 초기값 '<텐서>_scale', '<텐서>_zp' 를 바이너리의 scaleOffset(scale, zp=-offset)으로 바꾼다. 그래프·텐서 이름은 같아야 한다.
실행 (.venv-npu): python -m eval.npu.make_bundle --bins <폴더> --out data/npu/<이름>
"""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

import numpy as np
import onnx
from onnx import numpy_helper

TEMPLATE = Path("data/npu/whisper_small_q/whisper_small_quantized-precompiled_qnn_onnx-w8a16-qualcomm_qcs6490")


def io_params(ctx_json: Path) -> dict[str, tuple[float, int]]:
    g = json.loads(ctx_json.read_text())["info"]["graphs"][0]["info"]
    out = {}
    for t in g["graphInputs"] + g["graphOutputs"]:
        q = t["info"]["quantizeParams"]
        if q["definition"] == "QNN_DEFINITION_DEFINED":
            out[t["info"]["name"]] = (q["scaleOffset"]["scale"], -q["scaleOffset"]["offset"])
    return out


def patch_onnx(src: Path, dst: Path, params: dict[str, tuple[float, int]]) -> int:
    m = onnx.load(src)
    n = 0
    for init in m.graph.initializer:
        for suffix, idx in (("_scale", 0), ("_zp", 1)):
            name = init.name.removesuffix(suffix)
            if init.name.endswith(suffix) and name in params:
                old = numpy_helper.to_array(init)
                init.CopyFrom(numpy_helper.from_array(np.array(params[name][idx], dtype=old.dtype).reshape(old.shape), init.name))
                n += 1
    onnx.save(m, dst)
    return n


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bins", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    bins, out = Path(args.bins), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    meta = json.loads((TEMPLATE / "metadata.json").read_text())
    for part in ("encoder", "decoder"):
        params = io_params(bins / f"{part}.json")
        print(part, "patched", patch_onnx(TEMPLATE / f"{part}.onnx", out / f"{part}.onnx", params), "of", 2 * len(params))
        shutil.copy(bins / f"{part}.bin", out / f"{part}.bin")
        for io in ("inputs", "outputs"):
            for name, spec in meta["model_files"][f"{part}.onnx"][io].items():
                if name in params and spec.get("quantization_parameters"):
                    spec["quantization_parameters"] = {"scale": params[name][0], "zero_point": params[name][1]}
    meta["source"] = str(bins)
    (out / "metadata.json").write_text(json.dumps(meta, indent=1))


if __name__ == "__main__":
    main()
