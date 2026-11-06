"""요청 로그 — 성공·거절·예외 모두 JSONL 한 줄씩 남는지, 로그 쓰기 실패가 요청을 막지 않는지.

상태: 검증됨 (전부 통과)
"""
import json

import pytest

from router.bootstrap import build_assistant
from router.core.request_log import RequestLogger
from router.core.types import PathId, Request


class Boom:
    path_id = PathId.P3

    def run(self, utt, trace):
        raise RuntimeError("모듈 버그")


def _lines(tmp_path):
    files = list((tmp_path / "logs").glob("requests-*.jsonl"))
    return [json.loads(x) for f in files for x in f.read_text(encoding="utf-8").splitlines()]


def test_success_and_rejection_are_logged(ha, tmp_path):
    a = build_assistant(ha=ha)
    a.handle(Request("침실 불 꺼줘", conversation_id="c1"))
    a.handle(Request("아무 말"))
    rows = _lines(tmp_path)
    assert [r["text"] for r in rows] == ["침실 불 꺼줘", "아무 말"]
    ok = rows[0]
    assert ok["ok"] and ok["path"] == "P1" and ok["conversation_id"] == "c1" and ok["speech"] == "침실 불을 껐어요."
    assert ok["output"]["actions"][0]["entity_id"] == "light.bedroom_bulb"
    assert {s["stage"] for s in ok["trace"]} >= {"normalize", "P1.run", "execute"}
    p1_run = next(s["ms"] for s in ok["trace"] if s["stage"] == "P1.run")
    assert ok["total_ms"] >= p1_run
    assert not rows[1]["ok"] and rows[1]["error"].startswith("P1: ")


def test_exception_is_logged_then_raised(ha, tmp_path):
    a = build_assistant(ha=ha, overrides={PathId.P3: Boom()})
    with pytest.raises(RuntimeError):
        a.handle(Request("나 아까 나갈 때 창문 닫고 나갔어?"))
    row = _lines(tmp_path)[-1]
    assert not row["ok"] and row["error"] == "RuntimeError: 모듈 버그"


def test_log_failure_does_not_break_request(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    RequestLogger(blocker / "sub").write(Request("x"), None)
