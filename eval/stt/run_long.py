"""긴 녹음(여러 문장을 이어 읽음) STT 측정 — 무음으로 자르고, 받아쓴 뒤 가장 가까운 대본 문장과 대조해 채점한다.

상태: 검증됨 — 2026-11-06 정동채 녹음 (eval/results/stt_ha-npu-qat-v2-dongchae_*)
대본 순서를 믿을 수 없어 문장마다 best_match(CER 최소, eval/stt/align.py)로 정답을 찾는다 → 오인식이 아주 심한 조각은 '판단 불가'로 빠져서 CER 이 약간 낙관적일 수 있다.
실행: python -m eval.stt.run_long --audio data/stt_audio/dongchae --ha stt.faster_whisper --label ha-npu-qat-v2-dongchae
결과: eval/results/stt_<label>_<시각>.json (텍스트만, 음성 없음)
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path
from time import perf_counter

import yaml

from eval.stt.align import best_match, report
from eval.stt.audio import seconds, to_pcm16k
from eval.stt.cer import cer
from eval.stt.ha_stt import HaSTT
from eval.stt.run import summarize
from eval.stt.segment import split
from router.config import EVAL_DIR
from router.stt.wyoming_stt import WyomingSTT


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--audio", required=True)
    ap.add_argument("--port", type=int, default=10300)
    ap.add_argument("--ha", default=None)
    ap.add_argument("--label", required=True)
    args = ap.parse_args()
    sents = yaml.safe_load((EVAL_DIR / "stt" / "script.yaml").read_text(encoding="utf-8"))["sentences"]
    stt = HaSTT(args.ha) if args.ha else WyomingSTT(port=args.port)
    rows = []
    for f in sorted(Path(args.audio).glob("*.m4a")):
        for i, pcm in enumerate(split(to_pcm16k(f))):
            t0 = perf_counter()
            hyp = stt.transcribe(pcm)
            ms = round((perf_counter() - t0) * 1000)
            s, score = best_match(hyp, sents)
            rows.append({"file": f"{f.name}#{i}", "match_id": s and s["id"], "id": s and s["id"], "path": s and s["path"],
                         "ref": s and s["text"], "hyp": hyp, "cer": round(cer(s["text"], hyp), 3) if s else score,
                         "audio_s": round(seconds(pcm), 2), "stt_ms": ms})
    ok = [r for r in rows if r["match_id"]]
    out = {"label": args.label, "ha": args.ha, "audio": args.audio, "date": datetime.now().isoformat(timespec="seconds"),
           "segments": len(rows), "summary": summarize(ok), "alignment": report(rows, sents), "rows": rows}
    path = EVAL_DIR / "results" / f"stt_{args.label}_{datetime.now():%Y%m%d_%H%M}.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"segments": len(rows), **out["summary"], **out["alignment"]}, ensure_ascii=False))
    print(path)


if __name__ == "__main__":
    main()
