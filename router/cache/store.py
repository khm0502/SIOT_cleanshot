"""경로 캐시 저장소 — 발화(정규화한 문장) → 실행 계획(RouteOutput)을 파일에 저장한다.

상태: 검증됨 — tests/test_cache.py
키: router/nlu/normalize.compact 로 띄어쓰기·기호를 지운 문장 (물음표도 지운다). "거실 불 좀 꺼 줘" == "거실불좀꺼줘".
저장하는 것: actions/queries 와 intent 만. 답변 문장(speech)은 저장하지 않는다 → 실행할 때마다 실제 결과로 Responder 가 만든다
            (조회 결과·장치 상태는 매번 달라지기 때문).
저장 조건 (cacheable): intent 가 control 또는 query 이고 handoff=none. answer(외부 정보 답변은 시간에 따라 바뀜)·clarify(되묻기)는 저장하지 않는다.
                     Assistant 가 실행이 모두 성공했을 때만 put 한다. 어휘 사전을 주면 저장 전에 의미 확인(router/cache/consistency.py)도 한다.
민감 주제 거부 (2026-11-20): 클라우드가 2차로 거부한 answer(router/common/safety.py 거부 문장)도 kind="refusal" 로 저장한다.
             같은 문장은 다음부터 클라우드 없이 바로 거부되고, "그거 아니야" 로 지울 수 있다. 상담 안내(109)는 저장하지 않는다.
put 은 "saved"·"saved: refusal" 또는 저장하지 않은 이유를 돌려준다 (요청 로그 cache.store 단계 note).
무효화: 저장할 때 장치 목록 지문(catalog_id)을 함께 남기고, 지문이 다르면 없는 것으로 본다 (장치 추가·삭제·이름 변경 시 자동 무효).
        forget(text) 로 하나를 지울 수 있다.
받아쓰기 변형 (2026-11-20): 글자가 같은 문장이 없으면, 자모 거리가 아주 가까운 저장 문장 하나를 쓴다 ("환풍기 좀 들려줘" → "…돌려줘").
             확실한 경우만: 거리 1 이하(9글자 이상이면 2 이하), 그 거리의 후보가 하나뿐, 그리고 두 문장의 동작·장치 종류·위치 단어,
             숫자, 조회 표현, 부정·전부 표현이 모두 같아야 한다 → '켜줘/꺼줘', '열어/닫아' 처럼 뜻이 반대인 차이는 단어가 달라 막힌다.
             어휘 사전이 없으면(lexicon=None) 글자가 같은 문장만 찾는다.
             민감 주제 거부 항목도 변형으로 찾는다 (2026-11-20 실험: "…같애?"/"…같다?" 처럼 받아쓰기가 매번 달라 같은 질문에도 클라우드와
             "잠시만 기다려주세요"가 반복됨).
파일: data/route_cache.json (git 제외). 쓰기 실패는 요청 처리를 막지 않는다.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path

import re

from router.cache.consistency import mismatch
from router.nlu.jamo import distance
from router.nlu.lexicon import contains_any, find_keys
from router.common.safety import SENSITIVE_REPLY, is_refusal
from router.core.catalog import Catalog
from router.nlu.lexicon import Lexicon
from router.core.clock import now
from router.nlu.normalize import compact
from router.schemas import Handoff, Intent, RouteOutput

CACHEABLE = {Intent.CONTROL, Intent.QUERY}
PLAN, REFUSAL = "plan", "refusal"  # 항목 종류: 실행 계획 / 2차 민감 주제 거부


def cache_key(text: str) -> str:
    return compact(text).strip("?!.,~")


def catalog_id(catalog: Catalog) -> str:
    rows = sorted(f"{d.entity_id}|{d.name}|{d.kind}|{d.area}" for d in catalog)
    return hashlib.sha256("\n".join(rows).encode()).hexdigest()[:12]


def _signature(text: str, lex: Lexicon) -> tuple:
    """뜻을 가르는 단어들. 변형으로 묶을 두 문장은 이것이 같아야 한다."""
    present = lambda words: frozenset(w for w in words if contains_any(text, (w,)))
    return (tuple(find_keys(text, lex.actions)), tuple(find_keys(text, lex.kinds)), tuple(find_keys(text, lex.areas)),
            tuple(re.findall(r"\d+", text)), present(lex.query_markers), present(lex.negations),
            frozenset(w for w in lex.quantifiers if w in text.strip("?!.,~ ").split()))  # '다' 는 띄어쓰기 단위로만 ('같다' 의 '다' 제외)


def cacheable(out: RouteOutput) -> bool:
    return out.handoff == Handoff.NONE and out.intent in CACHEABLE and bool(out.actions or out.queries)


class RouteCache:
    def __init__(self, path: Path, catalog: Catalog, lexicon: Lexicon | None = None):
        self._path = path
        self._catalog, self._lex = catalog, lexicon
        self._cid = catalog_id(catalog)
        self.last_variant: str | None = None
        try:
            self._rows: dict[str, dict] = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self._rows = {}

    def _find(self, text: str) -> str | None:
        """저장 키: 글자가 같은 문장, 없으면 확실한 받아쓰기 변형 하나 (위 설명). 없으면 None."""
        key = cache_key(text)
        row = self._rows.get(key)
        if row and row.get("catalog") == self._cid:
            return key
        if self._lex is None or not key:
            return None
        limit = 1 if len(key) < 9 else 2
        near = [(distance(key, k), k) for k, r in self._rows.items()
                if r.get("catalog") == self._cid and abs(len(k) - len(key)) <= limit]
        near = [(d, k) for d, k in near if d <= limit]
        if not near:
            return None
        best = min(d for d, _ in near)
        ks = [k for d, k in near if d == best]
        if len(ks) != 1 or _signature(text, self._lex) != _signature(self._rows[ks[0]]["text"], self._lex):
            return None
        return ks[0]

    def get(self, text: str) -> RouteOutput | None:
        key = self._find(text)
        self.last_variant = None  # 변형으로 찾았으면 저장된 원래 문장 (요청 로그용)
        if key is None:
            return None
        row = self._rows[key]
        if key != cache_key(text):
            self.last_variant = row["text"]
        row["hits"] = row.get("hits", 0) + 1
        row["last_hit"] = now().isoformat(timespec="seconds")
        self._save()
        if row.get("kind") == REFUSAL:  # 거부 문장은 저장하지 않고 지금 설정(routing.yaml sensitive_reply)으로 채운다
            return RouteOutput.model_validate({**row["output"], "speech": SENSITIVE_REPLY})
        return RouteOutput.model_validate(row["output"])

    def put(self, text: str, out: RouteOutput) -> str:
        if is_refusal(out.speech) and out.intent == Intent.ANSWER and not (out.actions or out.queries):
            return self._store(text, out, REFUSAL)  # 2차(클라우드) 민감 주제 거부 → 같은 문장은 다음부터 바로 거부
        if not cacheable(out):
            return "skip: 저장 대상 아님 (control·query 아님)"
        if self._lex is not None and (why := mismatch(text, out, self._lex, self._catalog)):
            return "skip: " + why
        return self._store(text, out, PLAN)

    def _store(self, text: str, out: RouteOutput, kind: str) -> str:
        plan = out.model_copy(update={"speech": ""}).model_dump(mode="json")
        self._rows[cache_key(text)] = {"text": text, "kind": kind, "output": plan, "catalog": self._cid, "hits": 0,
                                        "created": now().isoformat(timespec="seconds")}
        self._save()
        return "saved" if kind == PLAN else "saved: refusal"

    def forget(self, text: str) -> bool:
        key = self._find(text)
        gone = key is not None and self._rows.pop(key, None) is not None
        if gone:
            self._save()
        return gone

    def __len__(self) -> int:
        return len(self._rows)

    def _save(self) -> None:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._rows, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(self._path)
        except OSError:
            pass
