"""TTS 지연 측정 — 응답 문장을 piper(Wyoming :10200)에 직접, 그리고 HA TTS API 로 보내 첫 소리·전체 생성 시간을 잰다.

상태: 검증됨 — 2026-11-06 piper ko_KR-kss-medium, 루빅파이 CPU (eval/results/tts_*.json)
직접: synthesize → audio-start/chunk…/stop. 첫 chunk 도착 = 재생을 시작할 수 있는 시점.
HA: POST /api/tts_get_url → 받은 URL GET (HA 가 piper 호출 + mp3 변환). HA 음성 비서가 실제로 거치는 경로.
문장: 템플릿 응답(짧음) 3개 + 클라우드 답변 길이(중간·김) 2개. 각 n 회, 첫 회는 버린다(캐시·워밍업). HA 는 같은 문장을 캐시하므로 회마다 끝에 다른 숫자를 붙인다.
실행: python -m eval.tts.run [-n 5]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import statistics as st
import urllib.request
from datetime import datetime
from time import perf_counter

from wyoming.audio import AudioChunk, AudioStop
from wyoming.client import AsyncTcpClient
from wyoming.tts import Synthesize

from router.config import EVAL_DIR, Settings

TEXTS = ["침실 불을 껐어요.", "거실 커튼을 닫았어요.", "켜져 있는 장치가 없어요.",
         "현관 앞에 택배 상자 하나가 놓여 있어요. 문 앞에 사람은 보이지 않아요.",
         "오늘 미세먼지는 보통이고 오후부터 좋아질 예정이에요. 지금은 창문을 잠깐 열어 환기해도 괜찮아요. 저녁에는 다시 닫는 걸 추천해요."]


async def direct(text: str) -> dict:
    t0, first, n = perf_counter(), None, 0
    async with AsyncTcpClient("127.0.0.1", 10200) as c:
        await c.write_event(Synthesize(text=text).event())
        while (ev := await c.read_event()) is not None:
            if AudioChunk.is_type(ev.type):
                ch = AudioChunk.from_event(ev)
                first = first or perf_counter() - t0
                n += len(ch.audio) / (ch.rate * ch.width * ch.channels)
            elif AudioStop.is_type(ev.type):
                break
    return {"first_s": first, "total_s": perf_counter() - t0, "audio_s": n}


def via_ha(text: str, s: Settings) -> float:
    h = {"Authorization": f"Bearer {s.ha_token}", "Content-Type": "application/json"}
    t0 = perf_counter()
    body = json.dumps({"engine_id": "tts.piper", "message": text, "language": "ko_KR"}).encode()
    url = json.load(urllib.request.urlopen(urllib.request.Request(f"{s.ha_url}/api/tts_get_url", body, h), timeout=60))["url"]
    urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=60).read()
    return perf_counter() - t0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("-n", type=int, default=5)
    n, s, rows = ap.parse_args().n, Settings.load(), []
    for text in TEXTS:
        d = [asyncio.run(direct(text)) for _ in range(n + 1)][1:]
        ha = [via_ha(f"{text} {i}", s) for i in range(n + 1)][1:]
        r = {"text": text, "chars": len(text), "audio_s": round(d[0]["audio_s"], 2),
             "direct_first_p50": round(st.median(x["first_s"] for x in d), 3), "direct_total_p50": round(st.median(x["total_s"] for x in d), 3),
             "ha_p50": round(st.median(ha), 3)}
        rows.append(r)
        print(json.dumps(r, ensure_ascii=False))
    path = EVAL_DIR / "results" / f"tts_piper-kss_{datetime.now():%Y%m%d_%H%M}.json"
    path.write_text(json.dumps({"date": datetime.now().isoformat(timespec="seconds"), "n": n, "rows": rows}, ensure_ascii=False, indent=1))
    print(path)


if __name__ == "__main__":
    main()
