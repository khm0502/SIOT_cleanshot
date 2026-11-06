"""요청 로그 — 모든 요청을 날짜별 JSONL 한 줄로 남긴다 (Agent.md §9.1, 디버깅·평가용).

상태: 검증됨 — tests/test_request_log.py
위치: SIOT_LOG_DIR (기본 data/logs) / requests-YYYY-MM-DD.jsonl (한국 시간 기준 날짜)
남기는 것: 시각, 대화 ID, 원문, 경로, 성공 여부, 오류, 응답 문장, RouteOutput, 단계별 시간, 예외(있으면).
이미지 같은 원본 데이터는 남기지 않는다 (P4 는 가린 영역 개수만 trace 에 있다).
로그 쓰기가 실패해도 요청 처리를 막지 않는다.
total_ms: 상위 단계 합. 'p1.parse' 같은 경로 내부 하위 단계(소문자 p+숫자)는 'P1.run' 에 이미 포함돼 있어 뺀다.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from router.core.clock import now
from router.core.types import Request, Response

_SUB = re.compile(r"^p\d\.")


class RequestLogger:
    def __init__(self, log_dir: Path):
        self._dir = log_dir

    def _record(self, request: Request, response: Response | None, exc: BaseException | None) -> dict:
        r = response
        return {
            "ts": now().isoformat(timespec="milliseconds"),
            "conversation_id": request.conversation_id,
            "device_id": request.device_id,
            "text": request.text,
            "path": r.path.value if r and r.path else None,
            "ok": bool(r and r.ok),
            "error": (r.error if r else None) or (f"{type(exc).__name__}: {exc}" if exc else None),
            "speech": r.speech if r else None,
            "output": r.output.model_dump(exclude_defaults=True) if r and r.output else None,
            "trace": r.trace.as_dict() if r and r.trace else [],
            "total_ms": round(sum(s.ms for s in r.trace.stages if not _SUB.match(s.name)), 2) if r and r.trace else None,
        }

    def write(self, request: Request, response: Response | None, exc: BaseException | None = None) -> None:
        try:
            self._dir.mkdir(parents=True, exist_ok=True)
            path = self._dir / f"requests-{now():%Y-%m-%d}.jsonl"
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(self._record(request, response, exc), ensure_ascii=False) + "\n")
        except OSError:
            pass
