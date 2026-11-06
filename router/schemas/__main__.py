"""RouteOutput JSON Schema 출력.

상태: 검증됨 — docs/schemas/route_output.schema.json 생성에 사용
"""
import json

from router.schemas import json_schema

print(json.dumps(json_schema(), ensure_ascii=False, indent=2))
