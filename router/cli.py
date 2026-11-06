"""명령줄에서 발화 하나를 처리해 결과·단계별 시간을 출력한다.

상태: 검증됨 — 실제 HA 로 수동 실행 확인
    python -m router.cli "침실 불 꺼줘"            실제 HA
    python -m router.cli --dry-run "침실 불 꺼줘"  HA 호출 없이 (모든 장치 'off' 로 가정)
"""
from __future__ import annotations

import argparse
import json

from router.bootstrap import build_assistant
from router.config import CONFIG_DIR
from router.core.catalog import Catalog
from router.core.types import Request, Response
from router.ha.memory import InMemoryHAClient


def _to_json(res: Response, ha) -> str:
    return json.dumps({
        "speech": res.speech,
        "ok": res.ok,
        "path": res.path.value if res.path else None,
        "error": res.error,
        "output": res.output.model_dump(exclude_defaults=True) if res.output else None,
        "trace": res.trace.as_dict() if res.trace else [],
        "ha_calls": getattr(ha, "calls", None),
    }, ensure_ascii=False, indent=2)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("text")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    ha = None
    if args.dry_run:
        ha = InMemoryHAClient({d.entity_id: "off" for d in Catalog.from_yaml(CONFIG_DIR / "devices.yaml")})
    print(_to_json(build_assistant(ha=ha).handle(Request(args.text)), ha))


if __name__ == "__main__":
    main()
