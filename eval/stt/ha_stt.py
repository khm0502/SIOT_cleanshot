"""HA 를 거치는 STT — HA REST STT API(POST /api/stt/<엔티티>)로 음성을 보내 받아쓴 텍스트를 받는다.

상태: 검증됨 — 2026-11-06 NPU qat-v2 실서비스 교체 후 58문장 (eval/results/stt_ha-npu-qat-v2_*)
HA → Wyoming(:10300) → STT 서버 전체 경로라 실제 음성 비서가 겪는 STT 지연에 가깝다 (마이크 전송·VAD 대기는 제외).
장치를 제어하지 않는다 (STT 단계만). 토큰은 router.config(.env) 에서 읽는다.
"""
from __future__ import annotations

import json
import urllib.request

from router.config import Settings

_HEADER = "format=wav; codec=pcm; sample_rate=16000; bit_rate=16; channel=1; language=ko"


class HaSTT:
    def __init__(self, entity: str = "stt.faster_whisper", settings: Settings | None = None):
        s = settings or Settings.load()
        self._url, self._token = f"{s.ha_url}/api/stt/{entity}", s.ha_token

    def transcribe(self, pcm: bytes) -> str:
        req = urllib.request.Request(self._url, data=pcm, method="POST", headers={
            "Authorization": f"Bearer {self._token}", "X-Speech-Content": _HEADER, "Content-Type": "application/octet-stream"})
        with urllib.request.urlopen(req, timeout=60) as r:
            body = json.load(r)
        if body.get("result") != "success":
            raise RuntimeError(f"HA STT 실패: {body}")
        return body.get("text") or ""
