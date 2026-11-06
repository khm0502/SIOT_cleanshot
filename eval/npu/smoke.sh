#!/usr/bin/env bash
# NPU 스모크 테스트 — Qualcomm Whisper-Small-Quantized 인코더를 QCS6490 NPU(HTP V68)에서 한 번 돌려 로드 가능 여부·지연을 본다.
# 상태: 작업중 — 2026-11-06 작성, 아직 실행 못 함(외부 실행 파일 권한)
# 시스템 QAIRT(2.46)는 건드리지 않고 data/npu/qairt/2.50.0.260828 의 라이브러리만 쓴다 (모델이 2.50 으로 컴파일돼 있어서).
# 파일 출처: Qualcomm 공개 다운로드 — SDK softwarecenter.qualcomm.com (QAIRT 2.50.0.260828), 모델 AI Hub v0.66.0 qcs6490 context binary
# 실행: bash eval/npu/smoke.sh
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
Q=$ROOT/data/npu/qairt/2.50.0.260828
M=$ROOT/data/npu/whisper_small_q
CTX=$M/whisper_small_quantized-qnn_context_binary-w8a16-qualcomm_qcs6490
export LD_LIBRARY_PATH=$Q/lib/aarch64-oe-linux-gcc11.2
export ADSP_LIBRARY_PATH="$Q/lib/hexagon-v68/unsigned;/usr/lib/dsp/cdsp"
cd "$M"
"$Q/bin/aarch64-oe-linux-gcc11.2/qnn-net-run" --backend "$Q/lib/aarch64-oe-linux-gcc11.2/libQnnHtp.so" \
  --retrieve_context "$CTX/encoder.bin" --input_list run/list.txt --output_dir run/out \
  --perf_profile burst --profiling_level basic --num_inferences 5 2>&1 | tail -6
ls run/out/Result_0 | head -3
