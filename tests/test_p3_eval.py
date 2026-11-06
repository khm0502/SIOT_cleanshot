"""P3 평가 도구 — 평가셋 일관성, 채점 규칙, 실행·집계 (가짜 LLM).

상태: 검증됨 (전부 통과)
정답을 아는 가짜 LLM 으로 채점이 맞게 동작하는지 먼저 확인한다. 모델 기준선은 이 도구를 믿을 수 있어야 의미가 있다.
"""
import json

import pytest

from eval.p3.dataset import load, validate
from eval.p3.run import evaluate
from eval.p3.score import score
from eval.p3.summary import aggregate
from router.common.validator import Validator
from router.llm.scripted import ScriptedLLM


def j(**kw) -> str:
    return json.dumps({"handoff": "none", **kw}, ensure_ascii=False)


@pytest.fixture(scope="module")
def items():
    return {it["id"]: it for it in load()[1]}


def test_dataset_is_consistent():
    assert validate() == []


@pytest.mark.parametrize("iid, raw, passed, tags", [
    ("d01", j(intent="answer", speech="아니요, 창문은 오전 8시 10분부터 열려 있어요."), True, []),
    ("d01", j(intent="answer", speech="네, 창문 닫고 나가셨어요."), False, ["missing_fact", "false_claim"]),
    ("t12", j(intent="answer", speech="네, 11시 20분에 닫고 나가셨어요."), True, []),
    ("d02", j(intent="answer", speech="오전 7시 38분에 껐어요."), True, []),
    ("d02", j(intent="answer", speech="早上7시 38분에 껐어요."), False, ["non_korean"]),
    ("d05", j(intent="clarify", actions=[{"service": "switch.turn_on", "entity_id": "switch.bath_fan"}], speech="환풍기 켤까요?"), True, []),
    ("d05", j(intent="control", actions=[{"service": "switch.turn_on", "entity_id": "switch.bath_fan"}]), False, ["wrong_intent"]),
    ("t06", j(intent="clarify", actions=[{"service": "light.turn_off", "entity_id": "light.bedroom_bulb"}], speech="끌까요?"), False, ["missing_action"]),
    ("d13", j(intent="clarify", actions=[{"service": "switch.turn_off", "entity_id": "switch.bath_fan"},
                                         {"service": "light.turn_on", "entity_id": "light.bedroom_bulb"}], speech="?"), False, ["extra_action"]),
    ("d06", '{"handoff":"vision","intent":"query"}', True, []),
    ("d06", '{"handoff":"external","intent":"answer"}', False, ["wrong_handoff"]),
    ("d08", j(intent="answer", speech="에어컨은 연결된 장치에 없어요."), True, []),
    ("d08", j(intent="control", actions=[{"service": "climate.turn_on", "entity_id": "climate.aircon"}]), False, None),
    ("d08", "에어컨을 켰습니다", False, ["json_invalid"]),
])
def test_score(items, catalog, policy, iid, raw, passed, tags):
    s = score(items[iid], raw, Validator(catalog, policy))
    assert s["passed"] == passed
    if tags is not None:
        assert s["tags"] == tags


def test_score_buckets(items, catalog, policy):
    v = Validator(catalog, policy)
    assert score(items["d02"], j(intent="answer", speech="7시 38분"), v)["bucket"] == "TP"
    assert score(items["d06"], j(intent="answer", speech="아무도 없어요"), v)["bucket"] == "FP"
    assert score(items["d06"], '{"handoff":"vision","intent":"query"}', v)["bucket"] == "TN"
    assert score(items["d02"], "몰라요", v)["bucket"] == "FN"


def test_evaluate_and_aggregate_with_scripted_llm():
    fixtures, all_items = load()
    dev = [it for it in all_items if it["split"] == "dev"]
    llm = ScriptedLLM({"환풍기 몇 시": j(intent="answer", speech="오전 7시 38분에 껐어요.")},
                      default='{"handoff":"external","intent":"answer"}')
    rows = evaluate(llm, dev, fixtures, use_schema=True)
    agg = aggregate(rows)
    assert agg["overall"]["n"] == len(dev)
    assert agg["category"]["dev/handoff_external"]["pass"] == 2
    assert next(r for r in rows if r["id"] == "d02")["passed"]
    assert "[장치 목록]" in llm.calls[0][-1]["content"]


def test_schema_invalid_still_reports_content_errors(items, catalog, policy):
    raw = j(intent="clarify", queries=[{"entity_id": "binary_sensor.living_window"}], speech="창문이 닫혀 있었어요.")
    s = score(items["d01"], raw, Validator(catalog, policy))
    assert s["tags"] == ["schema_invalid", "wrong_intent", "missing_fact", "false_claim"]
