"""llama.cpp(llama-cpp-python) 로컬 LLM — GGUF 모델, 결정적 디코딩(temperature 0).

상태: 검증됨 — 루빅파이(CPU)·5090 서버(CPU)에서 P3 기준선 실행
schema 를 주면 llama.cpp 의 JSON 스키마 문법으로 출력 형식을 강제한다.
n_gpu_layers=-1 이면 GPU(5090 서버)에 전부 올리고, 루빅파이에서는 0 (CPU).
"""
from __future__ import annotations

from pathlib import Path


class LlamaCppLLM:
    def __init__(self, model_path: Path, n_ctx: int = 4096, n_threads: int | None = None,
                 n_gpu_layers: int = 0, max_tokens: int = 384):
        from llama_cpp import Llama

        self.name = f"llama.cpp:{Path(model_path).name}"
        self._max_tokens = max_tokens
        self._llm = Llama(model_path=str(model_path), n_ctx=n_ctx, n_threads=n_threads,
                          n_gpu_layers=n_gpu_layers, seed=0, verbose=False)

    def chat_json(self, messages: list[dict], schema: dict | None = None) -> str:
        fmt = {"type": "json_object", "schema": schema} if schema else None
        out = self._llm.create_chat_completion(messages=messages, temperature=0.0, top_p=1.0,
                                               max_tokens=self._max_tokens, response_format=fmt)
        return out["choices"][0]["message"]["content"] or ""
