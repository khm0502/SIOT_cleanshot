"""외부 정보 캐시 — 주제별 최신 ExternalFact 를 파일에 저장하고, 오래되면 다시 받는다.

상태: 검증됨 — tests/test_p5_external.py
갱신 방식 (2026-11-06 결정): ① 1시간마다 타이머가 refresh_all (python -m router.external.refresh)
                            ② 질문 시 캐시가 유효 기한을 넘었으면 그 자리에서 다시 받는다 (타이머 실패·재부팅 대비)
캐시 파일은 Router 와 타이머가 함께 쓴다 (data/external_cache.json, git 제외).
받기에 실패하면 오래된 값을 쓰지 않고 그 주제를 비운다 → 모델에게 '정보 없음'으로 알린다.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from router.core.errors import CloudError
from router.external.providers.base import InfoProvider
from router.external.schemas import ExternalFact


class ExternalInfoStore:
    def __init__(self, providers: list[InfoProvider], path: Path):
        self._providers = {p.topic: p for p in providers}
        self._path = path

    def _load(self) -> dict[str, ExternalFact]:
        if not self._path.exists():
            return {}
        raw = json.loads(self._path.read_text(encoding="utf-8"))
        return {k: ExternalFact.model_validate(v) for k, v in raw.items()}

    def _save(self, facts: dict[str, ExternalFact]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps({k: v.model_dump(mode="json") for k, v in facts.items()},
                                         ensure_ascii=False, indent=1), encoding="utf-8")

    def refresh(self, topics: list[str], now: datetime, force: bool = False) -> dict[str, ExternalFact | None]:
        facts, out = self._load(), {}
        for t in topics:
            cached = facts.get(t)
            if cached and cached.is_fresh(now) and not force:
                out[t] = cached
                continue
            try:
                facts[t] = out[t] = self._providers[t].fetch(now)
            except (CloudError, KeyError, ValueError):
                facts.pop(t, None)
                out[t] = None
        self._save(facts)
        return out

    def get(self, topics: list[str], now: datetime) -> dict[str, ExternalFact | None]:
        return self.refresh([t for t in topics if t in self._providers], now)

    def refresh_all(self, now: datetime) -> dict[str, ExternalFact | None]:
        return self.refresh(list(self._providers), now, force=True)
