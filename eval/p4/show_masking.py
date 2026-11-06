"""마스킹 전·후 비교 이미지 — P4 경로를 실제로 돌려 VLM 에 '보내는 이미지'를 꺼내 원본 옆에 붙인다.

상태: 검증됨 — eval/p4/images/masking_before_after.jpg 생성
왼쪽: 카메라 원본(전송 크기로 축소), 오른쪽: VLM 으로 나가는 실제 이미지(가짜 VLM 이 받은 것, 가린 영역은 노이즈).
실행: python -m eval.p4.show_masking
"""
from __future__ import annotations

import json

import cv2
import numpy as np

from router.bootstrap import build_assistant
from router.config import EVAL_DIR
from router.core.types import Request
from router.ha.memory import InMemoryHAClient
from router.llm.scripted import ScriptedLLM
from router.paths.p4_cloud_privacy.path import MAX_SIDE
from router.vision.image import from_data_url, limit_size

IMAGES = EVAL_DIR / "p4" / "images"
OUT = IMAGES / "masking_before_after.jpg"


def _label(img: np.ndarray, text: str) -> np.ndarray:
    bar = np.full((44, img.shape[1], 3), 255, np.uint8)
    cv2.putText(bar, text, (12, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 0), 2)
    return np.vstack([bar, img])


def main() -> None:
    vlm = ScriptedLLM({}, default=json.dumps({"handoff": "none", "intent": "answer", "speech": "-"}))
    res = build_assistant(ha=InMemoryHAClient(), vlm=vlm).handle(Request("현관에 택배 왔어?"))
    sent = from_data_url(vlm.calls[0][-1]["content"][1]["image_url"]["url"])
    before = limit_size(cv2.imread(str(IMAGES / "entry_parcel_sample.jpg")), MAX_SIDE)
    masked_note = next(s.note for s in res.trace.stages if s.name == "p4.mask")
    out = np.hstack([_label(before, "BEFORE (camera)"), _label(sent, f"AFTER (sent to VLM) {masked_note}")])
    cv2.imwrite(str(OUT), out, [cv2.IMWRITE_JPEG_QUALITY, 92])
    print(OUT, masked_note)


if __name__ == "__main__":
    main()
