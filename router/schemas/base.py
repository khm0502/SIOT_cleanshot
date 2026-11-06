"""스키마 공통 베이스와 열거형.

상태: 검증됨 — tests/test_schemas.py
Strict: 정의되지 않은 필드가 오면 실패시켜, 모델이 지어낸 키를 바로 걸러낸다.
"""
from enum import Enum

from pydantic import BaseModel, ConfigDict

HA_ID = r"^[a-z0-9_]+\.[a-z0-9_]+$"
GENERIC_DOMAINS = {"homeassistant"}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=True)


class Handoff(str, Enum):
    NONE = "none"
    VISION = "vision"
    EXTERNAL = "external"


class Intent(str, Enum):
    CONTROL = "control"
    QUERY = "query"
    ANSWER = "answer"
    CLARIFY = "clarify"


class HvacMode(str, Enum):
    OFF = "off"
    HEAT = "heat"
    COOL = "cool"
    AUTO = "auto"
    DRY = "dry"
    FAN_ONLY = "fan_only"
