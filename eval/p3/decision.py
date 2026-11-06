"""출력 단계 결정 측정 — 강제 접두사 뒤 선택지별 로그확률을 비교해 모델이 '말하는' 결정을 잰다.

상태: 검증됨 — 2026-11-06 5090 서버 bf16 실행 (eval/p3/BASELINE.md §2)
프로빙(probe.py)이 '속으로 아는가'를 본다면, 이것은 같은 문장에서 '출력으로 무엇을 고르는가'를 본다.
handoff: 프롬프트 + '{"handoff": "' 뒤에 none / vision / external 중 무엇이 가장 그럴듯한가.
device_exists: '{"handoff": "none", "intent": "' 뒤에 control(실행) / answer(없다고 답) 중 무엇인가.
생성 형식(JSON 여부)과 무관하게 결정만 비교할 수 있다. 결과는 probe 결과와 나란히 본다.
실행: python -m eval.p3.decision --model models/qwen2.5-1.5b-instruct
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

import torch
import yaml
from transformers import AutoModelForCausalLM, AutoTokenizer

from eval.p3.dataset import DIR, load, load_house
from router.config import EVAL_DIR
from router.context.house import HouseContext
from router.paths.p3_local_llm.context_text import render
from router.paths.p3_local_llm.prompt import build_messages

SETUPS = {
    "handoff": ('{"handoff": "', {"local": "none", "vision": "vision", "external": "external"}),
    "device_exists": ('{"handoff": "none", "intent": "', {"exists": "control", "missing": "answer"}),
}


@torch.no_grad()
def option_logprob(model, tok, prefix_ids: torch.Tensor, option: str) -> float:
    opt = tok(option + '"', add_special_tokens=False, return_tensors="pt").input_ids.to(model.device)
    ids = torch.cat([prefix_ids, opt], dim=1)
    logp = model(ids).logits[0, prefix_ids.shape[1] - 1:-1].log_softmax(-1)
    return float(logp.gather(1, opt[0].unsqueeze(1)).sum())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    args = ap.parse_args()
    probe = yaml.safe_load((DIR / "probe_set.yaml").read_text(encoding="utf-8"))
    catalog, policy = load_house()
    ctx = render(HouseContext.from_fixture(load()[0][probe["fixture"]]), catalog, policy)
    tok = AutoTokenizer.from_pretrained(args.model)
    model = AutoModelForCausalLM.from_pretrained(args.model, dtype=torch.bfloat16, device_map="cuda").eval()

    result = {"model": args.model, "date": datetime.now().isoformat(timespec="seconds"), "tasks": {}}
    for task, (prefix, answer_of) in SETUPS.items():
        options, confusion = sorted(set(answer_of.values())), {}
        for cls, texts in probe["tasks"][task].items():
            picks = []
            for t in texts:
                p = tok.apply_chat_template(build_messages(ctx, t), tokenize=False, add_generation_prompt=True) + prefix
                pid = tok(p, return_tensors="pt", add_special_tokens=False).input_ids.to(model.device)
                picks.append(max(options, key=lambda o: option_logprob(model, tok, pid, o)))
            confusion[cls] = {o: picks.count(o) for o in options}
        correct = sum(confusion[c][answer_of[c]] for c in confusion)
        total = sum(sum(v.values()) for v in confusion.values())
        result["tasks"][task] = {"confusion": confusion, "acc": round(correct / total, 3)}
        print(task, result["tasks"][task])
    out = EVAL_DIR / "results" / f"decision_{Path(args.model).name}_{datetime.now():%Y%m%d_%H%M}.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=1))
    print(out)


if __name__ == "__main__":
    main()
