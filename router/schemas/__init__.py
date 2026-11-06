"""공통 출력 스키마 패키지 — `from router.schemas import RouteOutput, Action, ...`

상태: 검증됨 — tests/test_schemas.py
JSON Schema 내보내기: python -m router.schemas > docs/schemas/route_output.schema.json
"""
from router.schemas.action import Action, Query, ServiceData
from router.schemas.base import Handoff, HvacMode, Intent
from router.schemas.route_output import RouteOutput


def json_schema() -> dict:
    return RouteOutput.model_json_schema()


__all__ = ["Action", "Query", "ServiceData", "Handoff", "HvacMode", "Intent", "RouteOutput", "json_schema"]
