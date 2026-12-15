"""응답 문장 생성 — 실행 결과를 사용자에게 읽어 줄 한국어 문장으로 만든다.

상태: 검증됨 — tests/test_common.py, tests/test_p1_local_direct.py
RouteOutput.speech 가 있으면(LLM·클라우드 경로) 그대로 쓰고, 없거나 제어가 실패했으면 템플릿으로 만든다.
제어: '침실 불을 껐어요.' / 이미 그 상태였으면 '거실 불은 이미 켜져 있어요.' (2026-12-02)  조회: '창문은 열려 있어요.' / '실내 온도는 23.5도예요.'
"""
from __future__ import annotations

from router.common.executor import UNAVAILABLE, ActionResult, ExecutionReport, QueryResult
from router.core.catalog import Catalog
from router.nlu.korean import josa
from router.schemas import RouteOutput

MSG_REJECTED = "죄송해요, 아직 그 요청은 처리할 수 없어요."
MSG_INVALID = "요청하신 동작은 실행할 수 없어요."
MSG_NO_PATH = "아직 지원하지 않는 요청이에요."
MSG_ERROR = "죄송해요, 처리 중에 문제가 생겼어요."
MSG_OFFLINE = "지금 인터넷 연결이 불안정해서 처리하지 못했어요."  # 클라우드 연결이 끊긴 게 분명할 때만 (2026-12-07)
MSG_CONFIRM = "확인이 필요한 동작이에요. 실행할까요?"

_DONE = {"turn_on": "켰어요", "turn_off": "껐어요", "open_cover": "열었어요", "close_cover": "닫았어요"}
_ALREADY = {"turn_on": "켜져 있어요", "turn_off": "꺼져 있어요", "open_cover": "열려 있어요", "close_cover": "닫혀 있어요"}
_ON_OFF = {"on": "켜져 있어요", "off": "꺼져 있어요"}
_STATE_TEXT = {
    "light": _ON_OFF,
    "fan": _ON_OFF,
    "window": {"on": "열려 있어요", "off": "닫혀 있어요"},
    "presence": {"on": "사람이 있다고 감지돼요", "off": "사람이 없다고 감지돼요"},
    "heater": {"heat": "켜져 있어요(난방 중)", "off": "꺼져 있어요"},
    "aircon": {"cool": "켜져 있어요(냉방 중)", "off": "꺼져 있어요"},
    "curtain": {"open": "열려 있어요", "closed": "닫혀 있어요"},
    "blind": {"open": "열려 있어요", "closed": "닫혀 있어요"},
    "air_purifier": _ON_OFF,
    "dehumidifier": _ON_OFF,
    "humidifier": _ON_OFF,
}
_VALUE_TEXT = {"temperature": "{v}도예요", "humidity": "{v}%예요"}
_UNKNOWN = (None, "unavailable", "unknown")


class Responder:
    def __init__(self, catalog: Catalog):
        self._catalog = catalog

    def _name(self, entity_id: str) -> str:
        d = self._catalog.get(entity_id)
        return d.name if d else entity_id

    def _query_sentence(self, r: QueryResult) -> str:
        device = self._catalog.get(r.query.entity_id)
        subject = josa(self._name(r.query.entity_id), "은", "는")
        if not r.ok or r.value in _UNKNOWN:
            return f"{subject} 지금 상태를 확인할 수 없어요."
        kind = device.kind if device else ""
        if kind in _VALUE_TEXT:
            return f"{subject} {_VALUE_TEXT[kind].format(v=r.value)}."
        phrase = _STATE_TEXT.get(kind, {}).get(r.value)
        return f"{subject} {phrase}." if phrase else f"{subject} '{r.value}' 상태예요."

    def _action_sentence(self, r: ActionResult) -> str:
        name = self._name(r.action.entity_id)
        if r.error == UNAVAILABLE:
            return f"{josa(name, '이', '가')} 지금 연결되어 있지 않아요."
        if not r.ok:
            return f"{name} 제어에 실패했어요."
        act = r.action.service.split(".", 1)[1]
        if r.already and act in _ALREADY:
            return f"{josa(name, '은', '는')} 이미 {_ALREADY[act]}."
        verb = _DONE.get(act, "실행했어요")
        return f"{josa(name, '을', '를')} {verb}."

    def render(self, out: RouteOutput, report: ExecutionReport) -> str:
        if out.speech and all(r.ok and not r.already for r in report.actions):
            return out.speech  # 제어가 하나라도 실패했거나 이미 그 상태였으면 모델 문장("켰어요") 대신 실제 결과로 답한다
        sentences = [self._action_sentence(r) for r in report.actions]
        sentences += [self._query_sentence(r) for r in report.queries]
        return " ".join(sentences) or "완료했어요."
