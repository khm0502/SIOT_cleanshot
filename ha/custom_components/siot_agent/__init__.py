"""siot_agent — HA 대화 에이전트를 SIOT Router 로 바꾸는 얇은 통합 (Agent.md §6.3). 로직은 Router 에만 둔다.

상태: 검증됨 — 2026-11-06 HA 2026.9.4 설치, conversation/process·음성 파이프라인 end-to-end (Agent.md §6.3)
설치: 이 폴더를 HA config 의 custom_components/siot_agent 로 복사 → HA 재시작 → 설정 > 기기 및 서비스 > 통합 추가 'SIOT Agent'.
"""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .client import RouterClient
from .const import CONF_URL, DOMAIN

PLATFORMS = [Platform.CONVERSATION]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = RouterClient(async_get_clientsession(hass), entry.data[CONF_URL])
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        hass.data[DOMAIN].pop(entry.entry_id)
    return ok
