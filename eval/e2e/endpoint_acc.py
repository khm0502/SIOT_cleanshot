"""말 끝 판정 무음 0.3초 검증 — 녹음 114개를 실제 HA 파이프라인(STT 까지)에 실시간으로 흘려 0.3초(위성 판정) vs 0.7초(HA 기본)를 비교한다.

상태: 검증됨 — 2026-11-07 김현민 58 + 정동채 56조각 (Agent.md §9.3.1)
0.3: eval/e2e/endpoint_cut.py 로 끊는 시각을 구해 거기까지만 보내고 스트림 종료. 0.7: 끝까지 보내고 HA VAD 가 끊음. 둘 다 같은 약한 잡음 꼬리.
비교: 받아쓰기 CER·완벽 일치, 0.3 이 0.7 보다 나빠진 문장(잘림 의심), P1 처리 결과가 달라진 문장(김현민 대본), 말 끝 → STT 끝 시간.
장치·클라우드는 안 건드린다(end_stage=stt). 실행: .venv/bin/python -m eval.e2e.endpoint_acc [--silence 0.3]
"""
from __future__ import annotations

import argparse
import asyncio
import json
from datetime import datetime

import numpy as np

from eval.e2e.endpoint_cut import TAIL, endpoint_cuts
from eval.e2e.pipeline_run import run, speech_end_s
from eval.stt.cer import cer
from eval.stt.p1_check import p1_result
from eval.stt.vad_sim import clips
from router.config import EVAL_DIR, Settings


def p1_outcome(text: str) -> dict | str:
    r = p1_result(text, fix=True)
    return r.rsplit(": ", 1)[-1] if isinstance(r, str) else r  # 거절 문구에 받아쓴 글자가 들어가므로 사유만 비교


def once(s: Settings, pcm: bytes, cut: float | None) -> tuple[str, float]:
    r = asyncio.run(run(s, pcm, None, cut, end_stage="stt", tail=TAIL))
    if r.get("error"):
        raise RuntimeError(r["error"])
    return r.get("text", ""), r["marks"]["stt-end"] - speech_end_s(pcm)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--silence", type=float, default=0.3)
    args = ap.parse_args()
    s, cs = Settings.load(), clips()
    cuts = endpoint_cuts([p for _, _, p in cs], args.silence)
    rows = []
    for (spk, ref, pcm), cut in zip(cs, cuts):
        a_txt, a_ms = once(s, pcm, cut)
        b_txt, b_ms = once(s, pcm, None)
        row = {"spk": spk, "ref": ref, "short": a_txt, "base": b_txt, "cer_short": round(cer(ref, a_txt), 3), "cer_base": round(cer(ref, b_txt), 3),
               "cut": None if cut is None else round(cut - speech_end_s(pcm), 2), "end_short": round(a_ms, 2), "end_base": round(b_ms, 2)}
        if spk == "hyunmin":
            row["p1_same"] = p1_outcome(a_txt) == p1_outcome(b_txt)
        rows.append(row)
        print(spk, ref, "|", a_txt, "|", b_txt, row["end_short"], row["end_base"], flush=True)
    path = EVAL_DIR / "results" / f"endpoint_{args.silence}_{datetime.now():%Y%m%d_%H%M}.json"
    path.write_text(json.dumps({"silence": args.silence, "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    for spk in ("hyunmin", "dongchae", None):
        rs = [r for r in rows if spk in (None, r["spk"])]
        print(spk or "전체", len(rs), "CER", round(np.mean([r["cer_short"] for r in rs]), 3), "vs", round(np.mean([r["cer_base"] for r in rs]), 3),
              "완벽", sum(r["cer_short"] == 0 for r in rs), "vs", sum(r["cer_base"] == 0 for r in rs),
              "나빠짐", sum(r["cer_short"] > r["cer_base"] for r in rs), "좋아짐", sum(r["cer_short"] < r["cer_base"] for r in rs),
              "STT끝 p50", round(np.median([r["end_short"] for r in rs]), 2), "vs", round(np.median([r["end_base"] for r in rs]), 2))
    print("P1 결과 달라짐:", [r["ref"] for r in rows if r.get("p1_same") is False], path)


if __name__ == "__main__":
    main()
