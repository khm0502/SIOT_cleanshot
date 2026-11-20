"""P4 클라우드 경로 — OpenRouter 요청 형식·오류, 경로 end-to-end(가짜 VLM), 마스킹 실패·VLM 미설정 시 거절.

상태: 검증됨 (전부 통과)
핵심 검사: VLM 으로 실제로 나가는 이미지에서 얼굴·코드가 검출되지 않고 송장 스티커가 전부 가려졌는가.
"""
import json

import cv2
import pytest

from router.bootstrap import build_assistant
from router.config import EVAL_DIR
from router.core.errors import CloudError
from router.core.types import PathId, Request
from router.llm.openrouter import OpenRouterLLM
from router.llm.scripted import ScriptedLLM
from router.paths.p4_cloud_privacy.factory import FACE_MODEL
from router.privacy.detectors import CodeDetector, FaceDetector
from router.privacy.masker import PrivacyMasker
from router.vision.image import from_data_url, limit_size
from tests.helpers import unrelated

IMAGES = EVAL_DIR / "p4" / "images"
ANSWER = json.dumps({"handoff": "none", "intent": "answer", "speech": "현관 앞에 택배 상자가 하나 있어요."}, ensure_ascii=False)


def test_openrouter_request_format():
    sent = {}
    def fake_post(url, headers, body):
        sent.update(url=url, headers=headers, body=body)
        return {"choices": [{"message": {"content": ANSWER}}]}
    llm = OpenRouterLLM("sk-test", "some/vlm", post=fake_post)
    msgs = [{"role": "user", "content": [{"type": "text", "text": "q"}, {"type": "image_url", "image_url": {"url": "data:,"}}]}]
    assert llm.chat_json(msgs, {"type": "object"}) == ANSWER
    assert sent["url"] == "https://openrouter.ai/api/v1/chat/completions"
    assert sent["headers"]["Authorization"] == "Bearer sk-test"
    assert sent["body"]["model"] == "some/vlm" and sent["body"]["messages"] == msgs
    assert sent["body"]["response_format"]["json_schema"]["strict"] is True


def test_openrouter_errors():
    with pytest.raises(CloudError, match="설정되지 않음"):
        OpenRouterLLM(None, None)
    with pytest.raises(CloudError, match="응답 형식"):
        OpenRouterLLM("k", "m", post=lambda *a: {"error": "x"}).chat_json([], None)


def test_p4_end_to_end_sends_only_masked_image(ha):
    vlm = ScriptedLLM({"택배": ANSWER})
    res = build_assistant(ha=ha, vlm=vlm).handle(Request("현관에 택배 왔어?"))
    assert res.ok, res.error
    assert res.path == PathId.P4 and res.speech == "현관 앞에 택배 상자가 하나 있어요."
    assert [s for s in res.trace.names() if s.startswith("p4.")] == ["p4.camera", "p4.mask", "p4.encode", "p4.vlm", "p4.gate"]
    image_part = vlm.calls[0][-1]["content"][1]["image_url"]["url"]
    sent = from_data_url(image_part)
    assert FaceDetector(FACE_MODEL).detect(sent) == [] and CodeDetector().codes(sent) == []
    scale = sent.shape[1] / 1280
    sticker = sent[round(350 * scale):round(540 * scale), round(560 * scale):round(830 * scale)]
    original = limit_size(cv2.imread(str(IMAGES / "entry_parcel_sample.jpg")), 1024)
    orig_sticker = original[round(350 * scale):round(540 * scale), round(560 * scale):round(830 * scale)]
    assert unrelated(sticker, orig_sticker)
    prompt = vlm.calls[0][-1]["content"][0]["text"]
    assert "얼굴 1곳" in prompt and "송장" in prompt


def test_p4_rejects_without_sending_when_masking_fails(ha, monkeypatch):
    vlm = ScriptedLLM({"택배": ANSWER})
    assistant = build_assistant(ha=ha, vlm=vlm)
    monkeypatch.setattr(PrivacyMasker, "mask", lambda self, img: (_ for _ in ()).throw(RuntimeError("검출기 오류")))
    res = assistant.handle(Request("현관에 택배 왔어?"))
    assert not res.ok and "마스킹 실패" in res.error
    assert vlm.calls == []


def test_p4_rejects_when_vlm_not_configured(ha):
    res = build_assistant(ha=ha).handle(Request("현관에 택배 왔어?"))
    assert not res.ok and "클라우드 VLM 실패" in res.error


def _track_holds(monkeypatch):
    import router.paths.p4_cloud_privacy.path as p4
    holds = []

    class Tracked(p4.RawImageHold):
        def __init__(self, data):
            super().__init__(data)
            holds.append(self)
    monkeypatch.setattr(p4, "RawImageHold", Tracked)
    return holds


@pytest.mark.parametrize("vlm", [ScriptedLLM({"택배": ANSWER}), None], ids=["answered", "rejected"])
def test_raw_image_discarded_after_request(ha, monkeypatch, vlm):
    holds = _track_holds(monkeypatch)
    res = build_assistant(ha=ha, vlm=vlm).handle(Request("현관에 택배 왔어?"))
    assert res.ok == (vlm is not None)
    (hold,) = holds
    assert hold.discarded and len(hold.buffer) > 0 and not any(hold.buffer)


def test_stt_alias_fixes_question_sent_to_vlm(ha):
    """2026-11-20 실제 음성: '택배' 가 '특별히'·'특볘' 로 받아써져 모델이 사람 얘기만 했다 → 모델에게는 '택배' 로 고쳐 보낸다."""
    vlm = ScriptedLLM({"택배": ANSWER})
    res = build_assistant(ha=ha, vlm=vlm).handle(Request("현관에 특별히 왔어?"))
    assert res.path == PathId.P4 and res.speech == "현관 앞에 택배 상자가 하나 있어요."
    assert "현관에 택배 왔어?" in vlm.calls[0][-1]["content"][0]["text"]
    assert "질문 보정" in next(s.note for s in res.trace.stages if s.name == "p4.encode")
