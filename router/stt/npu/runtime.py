"""NPU 런타임 — ONNX Runtime + QNN 플러그인(onnxruntime-qnn)으로 Qualcomm 사전 컴파일 모델(EPContext ONNX)을 HTP(NPU)에 올린다.

상태: 검증됨 — 2026-11-06 Whisper-Small-Quantized 인코더 NPU 실행 270~290ms (QCS6490, HTP V68)
별도 가상환경(.venv-npu)에서만 쓴다: onnxruntime-qnn 2.7.0 (QAIRT 2.51 포함 → 2.50 으로 컴파일된 모델 로드 가능). 시스템 QAIRT 2.46 은 안 쓴다.
ADSP_LIBRARY_PATH 를 패키지 폴더(HTP V68 skel 포함)로 먼저 잡아야 NPU 장치가 열린다 (안 잡으면 QNN_DEVICE_ERROR_INVALID_CONFIG).
"""
from __future__ import annotations

import os
from pathlib import Path

import onnxruntime as ort
import onnxruntime_qnn as oq

_LIB_DIR = os.path.dirname(oq.get_library_path())
os.environ["ADSP_LIBRARY_PATH"] = f"{_LIB_DIR};/usr/lib/dsp/cdsp"
_registered = False


def npu_session(model: Path) -> ort.InferenceSession:
    global _registered
    if not _registered:
        ort.register_execution_provider_library(oq.get_ep_name(), oq.get_library_path())
        _registered = True
    ort.set_default_logger_severity(3)
    devs = [d for d in ort.get_ep_devices() if d.ep_name == oq.get_ep_name()]
    so = ort.SessionOptions()
    so.add_provider_for_devices(devs, {"backend_type": "htp", "htp_performance_mode": "burst"})
    return ort.InferenceSession(str(model), so)
