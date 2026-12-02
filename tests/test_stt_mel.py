"""빠른 log-mel(router/stt/npu/mel.py)이 transformers WhisperFeatureExtractor 와 비트까지 같은지.
transformers 가 있는 .venv-npu 에서만 돈다: .venv-npu/bin/python -m pytest --noconftest tests/test_stt_mel.py (.venv 에서는 건너뜀)"""
import numpy as np
import pytest

transformers = pytest.importorskip("transformers")

from router.stt.npu.mel import LogMel  # noqa: E402
from router.stt.npu.whisper import MODEL_DIR  # noqa: E402


@pytest.mark.parametrize("n", [1, 10, 400, 16000 * 3 + 7, 480000 - 300, 480000 + 5000])
def test_same_as_hf(n):
    fe = transformers.WhisperFeatureExtractor.from_pretrained(MODEL_DIR / "hf")
    rng = np.random.default_rng(n)
    a = (rng.normal(0, 0.1, n) * np.hanning(n)).astype(np.float32)
    ref = fe(a, sampling_rate=16000, return_tensors="np")["input_features"]
    assert np.array_equal(LogMel(fe.mel_filters)(a), ref)
