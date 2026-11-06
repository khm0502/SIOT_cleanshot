"""이상적 라우터 — eval/scenarios.yaml 의 정답 경로를 그대로 돌려준다.

상태: 검증됨 — tests/test_p1_local_direct.py
경로별 파이프라인을 먼저 검증하기 위한 자리 표시자. 시나리오(변형 포함)에 없는 발화는 빈 목록. 정답 경로 하나만 돌려주므로 거절되면 다음 경로로 넘기지 않는다.
실제 라우터(캐스케이드/학습형)는 같은 Router 인터페이스로 만들어 bootstrap 에서 교체한다.
"""
from __future__ import annotations

from pathlib import Path

import yaml

from router.core.types import PathId, Utterance
from router.nlu.normalize import normalize


class OracleRouter:
    def __init__(self, labels: dict[str, PathId]):
        self._labels = {normalize(t): p for t, p in labels.items()}

    @classmethod
    def from_scenarios(cls, path: Path) -> "OracleRouter":
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        labels: dict[str, PathId] = {}
        for s in raw["scenarios"]:
            for text in [s["text"], *(v["text"] for v in s.get("variants") or [])]:
                labels[text] = PathId(s["path"])
        return cls(labels)

    def route(self, utt: Utterance) -> list[PathId]:
        p = self._labels.get(utt.text)
        return [p] if p else []
