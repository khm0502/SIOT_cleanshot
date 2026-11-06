"""층별 선형 프로빙 — 모델 내부(은닉 상태)에 '넘김 종류'·'장치 존재' 구분이 있는지 본다.

상태: 검증됨 — 2026-11-06 5090 서버 bf16 실행 (eval/p3/BASELINE.md §2)
실제 P3 프롬프트(시스템 지시 + dev 컨텍스트 + 발화)를 넣고, 각 층에서 생성 직전 마지막 토큰의 은닉 상태를 모은다.
층마다 로지스틱 회귀 5-fold 교차검증 정확도를 내고, 발화 글자 n-gram 만 쓰는 분류기(표면 단서 기준선)와 비교한다.
해석: 출력은 틀리는데 중간층 정확도가 높고 표면 기준선보다 확실히 높다 → 정보는 있는데 안 쓰는 것(방해물, 편집 후보).
      층 정확도가 낮다 → 구분 자체를 못 함(능력 부족, 편집으로는 어려움).
실행: python -m eval.p3.probe --model models/qwen2.5-1.5b-instruct
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

import numpy as np
import torch
import yaml
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold, cross_val_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from transformers import AutoModelForCausalLM, AutoTokenizer

from eval.p3.dataset import DIR, load, load_house
from router.config import EVAL_DIR
from router.context.house import HouseContext
from router.paths.p3_local_llm.context_text import render
from router.paths.p3_local_llm.prompt import PROMPT_VERSION, build_messages

CV = StratifiedKFold(n_splits=5, shuffle=True, random_state=0)


@torch.no_grad()
def last_token_states(model, tok, ctx: str, texts: list[str]) -> np.ndarray:
    out = []
    for t in texts:
        prompt = tok.apply_chat_template(build_messages(ctx, t), tokenize=False, add_generation_prompt=True)
        ids = tok(prompt, return_tensors="pt").to(model.device)
        hs = model(**ids, output_hidden_states=True).hidden_states
        out.append(torch.stack([h[0, -1] for h in hs]).float().cpu().numpy())
    return np.stack(out)


def layer_scores(X: np.ndarray, y: np.ndarray) -> list[float]:
    clf = make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000, C=0.1))
    return [round(float(cross_val_score(clf, X[:, l], y, cv=CV).mean()), 3) for l in range(X.shape[1])]


def surface_score(texts: list[str], y: np.ndarray) -> float:
    clf = make_pipeline(TfidfVectorizer(analyzer="char_wb", ngram_range=(1, 3)), LogisticRegression(max_iter=2000))
    return round(float(cross_val_score(clf, texts, y, cv=CV).mean()), 3)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    args = ap.parse_args()
    probe = yaml.safe_load((DIR / "probe_set.yaml").read_text(encoding="utf-8"))
    catalog, policy = load_house()
    ctx = render(HouseContext.from_fixture(load()[0][probe["fixture"]]), catalog, policy)
    tok = AutoTokenizer.from_pretrained(args.model)
    model = AutoModelForCausalLM.from_pretrained(args.model, torch_dtype=torch.bfloat16, device_map="cuda").eval()

    result = {"model": args.model, "prompt": PROMPT_VERSION, "date": datetime.now().isoformat(timespec="seconds"), "tasks": {}}
    for task, classes in probe["tasks"].items():
        texts = [t for ts in classes.values() for t in ts]
        y = np.array([i for i, ts in enumerate(classes.values()) for _ in ts])
        X = last_token_states(model, tok, ctx, texts)
        scores = layer_scores(X, y)
        result["tasks"][task] = {"classes": list(classes), "n": len(texts), "chance": round(float(np.bincount(y).max() / len(y)), 3),
                                 "surface_baseline": surface_score(texts, y), "layer_acc": scores,
                                 "best_layer": int(np.argmax(scores)), "best_acc": max(scores)}
        np.save(EVAL_DIR / "results" / f"probe_states_{task}.npy", X)
        print(task, {k: v for k, v in result["tasks"][task].items() if k != "layer_acc"})
        print("  layer_acc", scores)
    out = EVAL_DIR / "results" / f"probe_{Path(args.model).name}_{datetime.now():%Y%m%d_%H%M}.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=1))
    print(out)


if __name__ == "__main__":
    main()
