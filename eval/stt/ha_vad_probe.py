"""HA 컨테이너 안에서 도는 말 끝 감지 시뮬레이터 — stdin 으로 받은 PCM 조각마다 HA 실제 VAD(MicroVad)+VoiceCommandSegmenter 로 설정별 끊는 시점을 낸다.

상태: 검증됨 — 2026-11-06 녹음 114개 (eval/stt/vad_sim.py 가 docker exec 로 넘겨 실행)
입력: [4바이트 길이 + 16kHz 16bit 모노 PCM] 반복. 출력: JSON [{cuts: {무음초: 끊는 시각}, speech_end: 마지막 말소리 시각}]
"""
import sys, json, struct
from pymicro_vad import MicroVad
from homeassistant.components.assist_pipeline.vad import VoiceCommandSegmenter
SETTINGS = [0.25, 0.3, 0.4, 0.5, 0.7, 1.25]
data = sys.stdin.buffer.read(); off = 0; out = []
while off < len(data):
    n = struct.unpack("<I", data[off:off+4])[0]; off += 4
    pcm = data[off:off+n]; off += n
    vad = MicroVad(); probs = []
    for i in range(0, len(pcm) - 319, 320):
        probs.append(vad.Process10ms(pcm[i:i+320]))
    res = {}
    for s in SETTINGS:
        seg = VoiceCommandSegmenter(silence_seconds=s); cut = None
        for k, p in enumerate(probs):
            if not seg.process(0.01, p):
                cut = (k + 1) * 0.01; break
        res[str(s)] = cut
    sp = [k for k, p in enumerate(probs) if p > 0.5]
    out.append({"cuts": res, "speech_end": (sp[-1] + 1) * 0.01 if sp else None})
print(json.dumps(out))
