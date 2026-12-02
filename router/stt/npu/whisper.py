"""NPU Whisper — Qualcomm Whisper-Small-Quantized(w8a16, QCS6490) 로 16kHz PCM 을 한국어로 받아 적는다.

상태: 검증됨 — 2026-11-06 녹음 58문장 (eval/results/stt_npu-small-q_*, stt_npu-small-q-mini_*)
흐름: PCM → log-mel(80×3000, 30초 고정) → 인코더(NPU, 교차 KV 캐시) → 디코더(NPU) 토큰 하나씩 탐욕 디코딩 → 텍스트
시작 토큰을 [SOT, <|ko|>, <|transcribe|>, <|notimestamps|>] 로 고정한다 (모델이 언어를 고르지 않게). 초기 프롬프트는 <|startofprev|> + 프롬프트 토큰을 앞에 붙인다
  — 단 프롬프트 토큰도 디코더를 한 번씩 돌리므로(약 25ms/토큰) 지연이 그만큼 는다.
양자화: 입출력이 정수형이라 metadata.json 의 scale·zero_point 로 변환. 자기 KV 캐시는 출력을 그대로 다음 입력으로 넘긴다. 로짓은 정수 그대로 argmax(scale>0).
모델 묶음(bundle): encoder/decoder.onnx(EPContext 래퍼) + .bin + metadata.json. 기본은 Qualcomm 배포본, 직접 컴파일한 묶음은 data/npu/<이름>/ (git 제외).
토크나이저·mel 설정: data/npu/whisper_small_q/hf (openai/whisper-small)
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from transformers import WhisperFeatureExtractor, WhisperTokenizer

from router.stt.npu.mel import LogMel
from router.stt.npu.runtime import npu_session
from router.stt.npu.speculate import Cancelled

MODEL_DIR = Path(__file__).resolve().parents[3] / "data/npu/whisper_small_q"
QUALCOMM = MODEL_DIR / "whisper_small_quantized-precompiled_qnn_onnx-w8a16-qualcomm_qcs6490"
_MAX = 200


class NpuWhisper:
    def __init__(self, bundle: Path = QUALCOMM, language: str = "ko", prompt: str = "", model_dir: Path = MODEL_DIR):
        meta = json.loads((bundle / "metadata.json").read_text())["model_files"]
        self._in_q = meta["encoder.onnx"]["inputs"]["input_features"]["quantization_parameters"]
        self._dec_in = meta["decoder.onnx"]["inputs"]
        self._enc = npu_session(bundle / "encoder.onnx")
        self._dec = npu_session(bundle / "decoder.onnx")
        self._fe = WhisperFeatureExtractor.from_pretrained(model_dir / "hf")
        self._mel = LogMel(self._fe.mel_filters)  # HF 와 같은 결과를 약 7ms 에 (HF 는 약 80ms, router/stt/npu/mel.py)
        self._tok = WhisperTokenizer.from_pretrained(model_dir / "hf")
        t = self._tok.convert_tokens_to_ids
        self._eot = self._tok.eos_token_id
        prev = [t("<|startofprev|>")] + self._tok.encode(" " + prompt, add_special_tokens=False) if prompt else []
        self._prefix = prev + [t("<|startoftranscript|>"), t(f"<|{language}|>"), t("<|transcribe|>"), t("<|notimestamps|>")]

    def _features(self, pcm: bytes) -> np.ndarray:
        audio = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768.0
        mel = self._mel(audio[:16000 * 30])
        q = np.round(mel / self._in_q["scale"]) + self._in_q["zero_point"]
        return np.clip(q, 0, 65535).astype(np.uint16)

    def _self_cache(self) -> dict[str, np.ndarray]:
        return {k: np.full(v["shape"], v["quantization_parameters"]["zero_point"], np.uint8)
                for k, v in self._dec_in.items() if k.startswith(("k_cache_self", "v_cache_self"))}

    def tokens(self, pcm: bytes, cancel=None) -> list[int]:
        """cancel: 부르면 참/거짓을 돌려주는 함수. 참이면 디코더 스텝 사이에서 Cancelled 로 멈춘다 (미리 받아쓰기용)."""
        if cancel is not None and cancel():
            raise Cancelled
        enc_names = [o.name for o in self._enc.get_outputs()]
        cross = dict(zip(enc_names, self._enc.run(None, {"input_features": self._features(pcm)})))
        cache, ids = self._self_cache(), list(self._prefix)
        mask = np.zeros((1, 1, 1, _MAX), np.uint16)
        out_names = [o.name for o in self._dec.get_outputs()]
        for n in range(_MAX - 1):
            if cancel is not None and cancel():
                raise Cancelled
            mask[..., _MAX - n - 1] = 65535
            feed = {"input_ids": np.array([[ids[n]]], np.int32), "position_ids": np.array([n], np.int32),
                    "attention_mask": mask, **cache, **cross}
            outs = dict(zip(out_names, self._dec.run(None, feed)))
            cache = {k.replace("_out", "_in"): v for k, v in outs.items() if "cache_self" in k}
            if n < len(self._prefix) - 1:
                continue
            nxt = int(np.argmax(outs["logits"].reshape(-1)))
            if nxt == self._eot:
                break
            ids.append(nxt)
        return ids[len(self._prefix):]

    def transcribe(self, pcm: bytes, cancel=None) -> str:
        return self._tok.decode(self.tokens(pcm, cancel), skip_special_tokens=True).strip()
