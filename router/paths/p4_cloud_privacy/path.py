"""P4 CLOUD_PRIVACY — 카메라 스냅샷을 로컬에서 개인정보 마스킹한 뒤 클라우드 VLM 에 묻는 경로.

상태: 검증됨 (가짜 VLM) — tests/test_p4_cloud_privacy.py. 실제 VLM 은 모델 확정 후
처리 순서(고정): ① 스냅샷 → ② 축소(긴 변 1024) → ③ 검출 → ④ 노이즈로 교체 → ⑤ 마스킹본만 JPEG → ⑥ VLM → 게이트
축소를 검출보다 먼저 하는 이유는 지연 시간이다. 대가로 멀리 있는 작은 얼굴·송장을 놓칠 위험이 있다 (MASKING/SPEC.md §2).
원본 이미지는 인코딩 단계에 들어가지 않는다. 마스킹 중 오류가 나면 전송하지 않고 거절한다.
원본 보관: 메모리에서만, 요청이 끝나면(성공·실패 모두) 0 으로 덮어 폐기 (router/privacy/retention.py).
가린 영역 수는 trace 의 p4.mask 기록(note)에 남긴다.
보낸 마스킹본은 같은 바이트를 마스킹 화면으로도 내보낸다(메모리 1장, router/privacy/preview.py, :8301).
"""
from __future__ import annotations

from router.llm.openrouter import usage_note
from router.common.llm_gate import gate
from router.common.validator import Validator
from router.core.errors import CloudDown, CloudError, CloudUnreachable, PathRejected
from router.core.trace import Trace
from router.core.types import PathId, Utterance
from router.paths.p4_cloud_privacy.prompt import SCHEMA, build_messages
from router.privacy.masker import PrivacyMasker
from router.privacy.preview import LAST, MaskedPreview
from router.privacy.retention import RawImageHold
from router.schemas import RouteOutput
from router.vision.camera import CameraSource
from router.vision.image import decode, encode_jpeg, jpeg_data_url, limit_size

MAX_SIDE = 1024


class CloudPrivacyPath:
    path_id = PathId.P4

    def __init__(self, vlm_factory, pick_camera, masker: PrivacyMasker, validator: Validator,
                 aliases: dict[str, tuple[str, ...]] | None = None, preview: MaskedPreview = LAST):
        self._aliases = aliases or {}  # 받아쓰기 오류 → 원래 단어 ('특볘' → '택배'), 모델에게 보내는 질문에만
        self._vlm_factory = vlm_factory
        self._pick_camera = pick_camera
        self._masker = masker
        self._validator = validator
        self._preview = preview  # 데모 화면용: 보낸 마스킹본 1장 (router/privacy/preview.py)

    def _snapshot(self, text: str) -> tuple[CameraSource, bytes]:
        cam = self._pick_camera(text)
        if cam is None:
            raise PathRejected("사용할 카메라 없음")
        return cam, cam.snapshot()

    def run(self, utt: Utterance, trace: Trace) -> RouteOutput:
        with trace.stage("p4.camera"):
            cam, raw = self._snapshot(utt.request.text)
        hold = RawImageHold(raw)
        del raw
        with hold:
            return self._answer(utt, trace, cam, hold)

    def _answer(self, utt: Utterance, trace: Trace, cam: CameraSource, hold: RawImageHold) -> RouteOutput:
        with trace.stage("p4.mask") as rec:
            try:
                img = hold.keep(decode(hold.buffer))
                masked, report = self._masker.mask(hold.keep(limit_size(img, MAX_SIDE)))
                hold.keep(masked)
            except Exception as e:
                raise PathRejected(f"마스킹 실패 — 이미지를 보내지 않음: {e}") from e
            rec.note = str(report.counts())
        with trace.stage("p4.encode") as rec:
            question = utt.request.text
            for word, wrong in self._aliases.items():
                for w in wrong:
                    question = question.replace(w, word)
            if question != utt.request.text:
                rec.note = f"질문 보정: {question}"
            jpeg = encode_jpeg(masked)
            self._preview.set(jpeg, cam.name, report.counts())
            messages = build_messages(question, cam.name, jpeg_data_url(jpeg), report.counts())
        with trace.stage("p4.vlm") as rec:
            try:
                vlm = self._vlm_factory()
                raw_out = vlm.chat_json(messages, SCHEMA)
            except CloudUnreachable as e:
                raise CloudDown(f"클라우드 VLM 연결 끊김: {e}") from e
            except CloudError as e:
                raise PathRejected(f"클라우드 VLM 실패: {e}") from e
            rec.note = usage_note(vlm)
        with trace.stage("p4.gate"):
            result = gate(raw_out, self._validator)
        if not result.passed:
            raise PathRejected("VLM 출력 게이트 탈락: " + "; ".join(result.reasons))
        return result.output
