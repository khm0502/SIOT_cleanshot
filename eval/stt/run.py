"""STT 측정 실행 — 녹음 폴더를 Whisper(Wyoming)로 받아 적고 CER·지연·P1 결과 유지율을 낸다.

상태: 검증됨 — 2026-11-06 small-base vs small-prompt 비교 (eval/results/stt_small-*)
녹음은 대본(eval/stt/script.yaml) 순서대로라고 본다 (휴대폰 '녹음 (n).m4a' → n 번째 문장, eval/stt/align 으로 확인됨).
P1 결과 유지: 대본 문장이 P1 에서 실행되는 경우에만, 받아쓴 텍스트로도 같은 RouteOutput 이 나오는지. p1_kept_fixed 는 STT 보정(모듈 B) 적용 후.
다시 채점(STT 재실행 없이): python -m eval.stt.rescore eval/results/stt_<label>_*.json
실행: python -m eval.stt.run --audio data/stt_audio/hyunmin --port 10300 --label small-base
     HA 경유(실서비스 경로 지연): ... --ha stt.faster_whisper --label ha-<이름>   (eval/stt/ha_stt.py)
결과: eval/results/stt_<label>_<시각>.json (텍스트만, 음성 없음)
"""
from __future__ import annotations

import argparse
import json
import statistics as st
from datetime import datetime
from pathlib import Path
from time import perf_counter

import yaml

from eval.stt.align import phone_order
from eval.stt.audio import seconds, to_pcm16k
from eval.stt.cer import cer
from eval.stt.p1_check import p1_result
from router.config import EVAL_DIR
from eval.stt.ha_stt import HaSTT
from router.stt.wyoming_stt import WyomingSTT


def transcribe_all(audio_dir: Path, port: int, ha: str | None = None) -> list[dict]:
    sents = yaml.safe_load((EVAL_DIR / "stt" / "script.yaml").read_text(encoding="utf-8"))["sentences"]
    files = sorted(audio_dir.glob("*.m4a"), key=phone_order)
    stt, rows = (HaSTT(ha) if ha else WyomingSTT(port=port)), []
    for f, s in zip(files, sents):
        pcm = to_pcm16k(f)
        t0 = perf_counter()
        hyp = stt.transcribe(pcm)
        rows.append({"id": s["id"], "path": s["path"], "ref": s["text"], "hyp": hyp, "cer": round(cer(s["text"], hyp), 3),
                     "audio_s": round(seconds(pcm), 2), "stt_ms": round((perf_counter() - t0) * 1000)})
    return rows


def summarize(rows: list[dict]) -> dict:
    lat = sorted(r["stt_ms"] for r in rows)
    refs = [p1_result(r["ref"]) for r in rows]
    kept = lambda fix: [a == p1_result(r["hyp"], fix) for a, r in zip(refs, rows) if not isinstance(a, str)]
    p1, p1f = kept(False), kept(True)
    return {"n": len(rows), "cer_mean": round(st.fmean(r["cer"] for r in rows), 3),
            "perfect": sum(r["cer"] == 0 for r in rows), "cer_over_0.2": sum(r["cer"] > 0.2 for r in rows),
            "latency_p50_s": round(st.median(lat) / 1000, 2), "latency_p95_s": round(lat[round(0.95 * (len(lat) - 1))] / 1000, 2),
            "p1_kept": f"{sum(p1)}/{len(p1)}", "p1_kept_fixed": f"{sum(p1f)}/{len(p1f)}"}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--audio", required=True)
    ap.add_argument("--port", type=int, default=10300)
    ap.add_argument("--label", required=True)
    ap.add_argument("--ha", default=None, help="HA STT 엔티티 (예: stt.faster_whisper) — 주면 HA REST 경유")
    args = ap.parse_args()
    rows = transcribe_all(Path(args.audio), args.port, args.ha)
    out = {"label": args.label, "port": args.port, "ha": args.ha, "audio": args.audio, "date": datetime.now().isoformat(timespec="seconds"),
           "summary": summarize(rows), "rows": rows}
    path = EVAL_DIR / "results" / f"stt_{args.label}_{datetime.now():%Y%m%d_%H%M}.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(out["summary"], ensure_ascii=False))
    print(path)


if __name__ == "__main__":
    main()
