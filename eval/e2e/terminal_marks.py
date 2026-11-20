"""음성 단말 구간 로그 요약 — data/logs/voice_terminal.log 의 '구간' 줄(2026-11-20 추가)을 모아 구간별 중앙값을 낸다.

상태: 첫 버전 (2026-11-20) — 실제 음성 시험 전. 구간 줄 형식은 voice_terminal/__main__.py 맨 위 설명 참고.
구간 길이: 네(웨이크워드→네끝), 연결(네끝→연결), 말 시작까지(연결→말시작, 사람 반응 + VAD 말 시작 판정 0.3초),
말하기+무음 대기(말시작→말끝), STT(말끝→받아씀), Router+HA(받아씀→응답), TTS URL(응답→음성URL), 재생(음성URL→재생끝, 합성·재생 포함).
실행: python -m eval.e2e.terminal_marks [--since 2026-11-20]
"""
from __future__ import annotations

import argparse
import re
import statistics as st

from router.config import Settings

SPANS = [("네", None, "네끝"), ("연결", "네끝", "연결"), ("말 시작까지", "연결", "말시작"), ("말하기+무음 대기", "말시작", "말끝"),
         ("STT", "말끝", "받아씀"), ("Router+HA", "받아씀", "응답"), ("TTS URL", "응답", "음성URL"), ("재생(합성 포함)", "음성URL", "재생끝"),
         ("웨이크워드→받아씀", None, "받아씀")]


def parse(lines: list[str], since: str = "") -> list[dict[str, float]]:
    out = []
    for l in lines:
        if l[:10] >= since and " 구간 " in l:
            out.append({k: float(v) for k, v in re.findall(r"(\S+)=(-?\d+\.\d+)", l)})
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", default="")
    args = ap.parse_args()
    rows = parse((Settings.load().log_dir / "voice_terminal.log").read_text(encoding="utf-8").splitlines(), args.since)
    print(f"턴 {len(rows)}개 (웨이크워드로 시작한 턴 {sum('네끝' in r for r in rows)}개)")
    for name, a, b in SPANS:
        v = [r[b] - (r[a] if a else 0) for r in rows if b in r and (a is None or a in r) and ("네끝" in r or a)]
        if v:
            print(f"{name:14} n={len(v):3}  중앙값 {st.median(v):5.2f}초  범위 {min(v):.2f}~{max(v):.2f}")


if __name__ == "__main__":
    main()
