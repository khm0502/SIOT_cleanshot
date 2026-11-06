"""HA 서비스 호출(Action)·상태 조회(Query) 단위 타입.

상태: 검증됨 — tests/test_schemas.py
ServiceData 는 자유 dict 대신 허용 키만 정의한다. 범위는 물리적 한계만 막고, 실제 허용 범위는 policy 가 정한다.
새 장치 종류를 붙일 때 ServiceData 에 필드를 추가한다.
"""
from pydantic import Field, model_validator

from router.schemas.base import GENERIC_DOMAINS, HA_ID, HvacMode, Strict


class ServiceData(Strict):
    brightness_pct: int | None = Field(None, ge=0, le=100, description="조명 밝기 %")
    temperature: float | None = Field(None, ge=5, le=40, description="목표 온도 (°C)")
    hvac_mode: HvacMode | None = Field(None, description="냉난방 모드")
    percentage: int | None = Field(None, ge=0, le=100, description="팬 속도 %")

    def to_ha(self) -> dict:
        return self.model_dump(exclude_none=True)


class Action(Strict):
    service: str = Field(pattern=HA_ID, description="HA 서비스, 예: light.turn_off")
    entity_id: str = Field(pattern=HA_ID, description="대상 엔티티, 예: light.bedroom_bulb")
    data: ServiceData = Field(default_factory=ServiceData)

    @model_validator(mode="after")
    def _domain_matches(self) -> "Action":
        svc, ent = self.service.split(".", 1)[0], self.entity_id.split(".", 1)[0]
        if svc not in GENERIC_DOMAINS and svc != ent:
            raise ValueError(f"서비스 도메인({svc})과 엔티티 도메인({ent})이 다름")
        return self


class Query(Strict):
    entity_id: str = Field(pattern=HA_ID)
    attribute: str | None = Field(None, description="None 이면 state, 아니면 해당 attribute")
