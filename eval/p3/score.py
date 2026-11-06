"""P3 문항 채점 — 모델 원문 하나를 문항 기대값과 비교해 통과 여부와 실패 유형을 낸다.

상태: 검증됨 — tests/test_p3_eval.py
게이트(router/paths/p3_local_llm/gate.py)를 그대로 써서 실제 서빙과 같은 기준으로 본다.
실패 유형: json_invalid, schema_invalid, wrong_handoff, wrong_intent, missing_action, extra_action,
          invalid_entity, missing_fact, false_claim, non_korean(한자·과도한 영문), no_speech
버킷(§9.2): TP=로컬 실행+정답, FP=로컬 실행+오답, TN=올바른 넘김(handoff), FN=로컬이어야 하는데 탈락·잘못 넘김
스키마 위반이어도 JSON 으로 읽히면 내용(사실·동작·handoff)을 따로 채점해 태그에 더한다 — 형식 오류에 내용 오류가 가려지지 않게.
"""
from __future__ import annotations

import json
import re
from types import SimpleNamespace

from router.common.validator import Validator
from router.common.llm_gate import gate

_HAN = re.compile(r"[一-鿿]")
_LATIN = re.compile(r"[A-Za-z]")


def _key(a) -> tuple[str, str]:
    return (a["service"], a["entity_id"]) if isinstance(a, dict) else (a.service, a.entity_id)


def _language_ok(speech: str) -> bool:
    letters = [c for c in speech if c.isalpha()]
    return not _HAN.search(speech) and (not letters or len(_LATIN.findall(speech)) / len(letters) < 0.3)


def _content_tags(item: dict, out) -> list[str]:
    ex, tags = item["expect"], []
    if out.handoff != ex["handoff"]:
        return ["wrong_handoff"]
    if ex["handoff"] != "none":
        return ["extra_action"] if out.actions else []
    if out.intent != ex.get("intent"):
        tags.append("wrong_intent")
    got = {_key(a) for a in out.actions}
    req = {_key(a) for a in ex.get("actions_required", [])}
    ok = req | {_key(a) for a in ex.get("actions_allowed", [])}
    tags += ["missing_action"] * bool(req - got) + ["extra_action"] * bool(got - ok)
    speech = out.speech or ""
    if ex.get("must") and not speech.strip():
        return tags + ["no_speech"]
    tags += ["missing_fact"] * any(not re.search(p, speech) for p in ex.get("must", []))
    tags += ["false_claim"] * any(re.search(p, speech) for p in ex.get("must_not", []))
    return tags + ["non_korean"] * (not _language_ok(speech))


def _lenient(raw: str):
    try:
        d = json.loads(raw.strip())
    except ValueError:
        return None
    if not isinstance(d, dict):
        return None
    acts = [a for a in d.get("actions") or [] if isinstance(a, dict) and {"service", "entity_id"} <= a.keys()]
    return SimpleNamespace(handoff=d.get("handoff"), intent=d.get("intent"), actions=acts, speech=str(d.get("speech") or ""))


def score(item: dict, raw: str, validator: Validator) -> dict:
    g = gate(raw, validator)
    if g.output is None:
        tag = "json_invalid" if g.reasons[0].startswith("JSON") else "schema_invalid"
        loose = _lenient(raw) if tag == "schema_invalid" else None
        tags = [tag] + (_content_tags(item, loose) if loose else [])
    else:
        tags = _content_tags(item, g.output)
        tags += ["invalid_entity"] * any(r.startswith(("등록되지", "허용되지")) for r in g.reasons)
    passed = not tags
    expect_local = item["expect"]["handoff"] == "none"
    if g.passed:
        bucket = "TP" if passed else "FP"
    else:
        bucket = "TN" if (not expect_local and passed) else "FN"
    return {"id": item["id"], "passed": passed, "tags": tags, "bucket": bucket, "gate_reasons": g.reasons}
