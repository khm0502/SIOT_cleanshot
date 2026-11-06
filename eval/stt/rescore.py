"""STT 결과 다시 채점 — 받아쓴 텍스트는 그대로 두고 summary 만 새 기준(예: 보정 모듈 B 추가)으로 다시 계산한다.

상태: 검증됨 — 2026-11-06 stt_small-* 세 결과에 p1_kept_fixed 추가
실행: python -m eval.stt.rescore eval/results/stt_small-base_*.json …   (파일을 덮어쓴다)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from eval.stt.run import summarize

if __name__ == "__main__":
    for name in sys.argv[1:]:
        path = Path(name)
        data = json.loads(path.read_text(encoding="utf-8"))
        data["summary"] = summarize(data["rows"])
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        print(path.name, json.dumps(data["summary"], ensure_ascii=False))
