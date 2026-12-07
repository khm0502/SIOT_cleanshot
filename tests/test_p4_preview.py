"""마스킹 화면 길 — P4 가 VLM 에 보낸 JPEG 와 같은 바이트가 화면 서버로 나가는지,
보드 카메라 소스가 앞 프레임을 버리고 다음 1장을 돌려주는지 (실제 카메라·유료 API 없이).
"""
import base64
import json
import sys
import urllib.request

import pytest

from router.bootstrap import build_assistant
from router.core.errors import HAError
from router.core.types import Request
from router.llm.scripted import ScriptedLLM
from router.privacy import preview
from router.vision.camera import LiveQmmfCamera, QmmfCamera


ANSWER = json.dumps({"handoff": "none", "intent": "answer", "speech": "현관 앞에 택배 상자가 하나 있어요."}, ensure_ascii=False)


def _sent_jpeg(messages) -> bytes:
    return base64.b64decode(messages[-1]["content"][1]["image_url"]["url"].split(",", 1)[1])


def test_preview_gets_exactly_what_was_sent(ha):
    vlm = ScriptedLLM({"택배": ANSWER})
    seq0, _ = preview.LAST.get()
    assert build_assistant(ha=ha, vlm=vlm).handle(Request("현관에 택배 왔어?")).ok
    seq, p = preview.LAST.get()
    assert seq == seq0 + 1 and p.jpeg == _sent_jpeg(vlm.calls[0]) and p.camera.startswith("현관")


def test_server_serves_view_and_last():
    pv = preview.MaskedPreview()
    srv = preview.serve("127.0.0.1", 0, pv)
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        assert b"P4" in urllib.request.urlopen(base + "/").read()
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(base + "/last.jpg")
        pv.set(b"\xff\xd8jpeg\xff\xd9", "현관 카메라", {"label": 1})
        assert urllib.request.urlopen(base + "/last.jpg").read() == b"\xff\xd8jpeg\xff\xd9"
        assert json.loads(urllib.request.urlopen(base + "/last.json").read())["counts"] == {"label": 1}
    finally:
        srv.shutdown()


def _jpeg(level: int) -> bytes:
    import cv2
    import numpy as np
    return cv2.imencode(".jpg", np.full((64, 64, 3), level, np.uint8))[1].tobytes()


def _fake(levels: list[int], tmp_path) -> list[str]:
    for i, lv in enumerate(levels):
        (tmp_path / f"{i:02d}.jpg").write_bytes(_jpeg(lv))
    code = ("import sys,time,pathlib\n"
            f"for f in sorted(pathlib.Path({str(tmp_path)!r}).glob('*.jpg')):\n"
            "    sys.stdout.buffer.write(f.read_bytes()); sys.stdout.flush(); time.sleep(0.01)\n"
            "time.sleep(5)\n")
    return [sys.executable, "-c", code]


def test_qmmf_camera_waits_for_exposure(tmp_path):
    levels = [1, 1, 6, 12, 33, 80, 85, 89, 88]   # 실측과 같은 모양: 6번째부터 안정
    frame = QmmfCamera("현관", cmd=_fake(levels, tmp_path)).snapshot()
    assert isinstance(frame, bytearray) and bytes(frame) == _jpeg(85)


def test_qmmf_camera_too_few_frames_raises(tmp_path):
    with pytest.raises(HAError):
        QmmfCamera("현관", timeout=1.0, cmd=_fake([1, 1], tmp_path)).snapshot()


def test_preview_expires_and_is_wiped():
    import time
    pv = preview.MaskedPreview(ttl=0.2)
    pv.set(b"\xff\xd8abc\xff\xd9", "현관", {})
    held = pv.get()[1].jpeg
    time.sleep(0.4)
    assert pv.get()[1] is None and held == bytearray(len(held))


def test_raw_hold_wipes_camera_buffer_in_place():
    from router.privacy.retention import RawImageHold
    frame = bytearray(b"\xff\xd8raw\xff\xd9")
    with RawImageHold(frame):
        pass
    assert frame == bytearray(len(frame))


def _stream(levels_then: list[int], tmp_path, gap: float) -> list[str]:
    for i, lv in enumerate(levels_then):
        (tmp_path / f"{i:03d}.jpg").write_bytes(_jpeg(lv))
    code = ("import sys,time,pathlib\n"
            f"fs=sorted(pathlib.Path({str(tmp_path)!r}).glob('*.jpg'))\n"
            "for f in fs:\n"
            f"    sys.stdout.buffer.write(f.read_bytes()); sys.stdout.flush(); time.sleep({gap})\n"
            "time.sleep(5)\n")
    return [sys.executable, "-c", code]


def test_live_camera_hands_over_only_a_frame_after_request(tmp_path):
    import time
    levels = [1, 6, 33, 80, 85, 86] + list(range(100, 160))   # 준비 뒤 프레임마다 밝기가 달라 어느 프레임인지 안다
    cam = LiveQmmfCamera("현관", cmd=_stream(levels, tmp_path, 0.03), wait=2.0)
    try:
        deadline = time.monotonic() + 3
        while not cam.ready and time.monotonic() < deadline:
            time.sleep(0.02)
        assert cam.ready
        time.sleep(0.2)                      # 그동안 들어온 프레임은 버려져야 한다
        t = time.monotonic()
        frame = cam.snapshot()
        import cv2, numpy as np
        level = cv2.imdecode(np.frombuffer(bytes(frame), np.uint8), 0).mean()
        assert isinstance(frame, bytearray) and level >= 100 and time.monotonic() - t < 0.5
        assert cam._out == []                # 넘긴 1장 말고 쌓아 둔 프레임 없음
    finally:
        cam.close()
