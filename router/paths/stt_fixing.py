"""STT 보정 감싸개 — 규칙 경로(P1·P2)가 거절하면 보정문으로 한 번 더 시도한다.

상태: 검증됨 — tests/test_stt_fix.py
받아들이는 조건: 원문이 거절되고, 보정문(router/nlu/stt_fix.py)이 같은 경로를 통과할 때만. 보정문도 거절되면 원문의 거절 사유를 그대로 낸다.
보정 내용은 trace 의 'p1.stt_fix' 같은 하위 단계 note 에 남는다 (요청 로그에 함께 기록됨). 원문이 통과하면 보정하지 않는다.
"""
from __future__ import annotations

from router.core.errors import PathRejected
from router.core.trace import Trace
from router.core.types import PathId, Utterance
from router.nlu.stt_fix import SttFixer
from router.paths.base import DataPath
from router.schemas import RouteOutput


class SttFixingPath:
    def __init__(self, inner: DataPath, fixer: SttFixer):
        self._inner = inner
        self._fixer = fixer
        self.path_id: PathId = inner.path_id

    def run(self, utt: Utterance, trace: Trace) -> RouteOutput:
        try:
            return self._inner.run(utt, trace)
        except PathRejected as first:
            fixed, changes = self._fixer.fix(utt.text)
            if not changes:
                raise
            try:
                with trace.stage(f"{self.path_id.value.lower()}.stt_fix") as rec:
                    rec.note = ", ".join(f"{a}→{b}" for a, b in changes)
                    return self._inner.run(Utterance(utt.request, fixed), trace)
            except PathRejected:
                raise first from None
