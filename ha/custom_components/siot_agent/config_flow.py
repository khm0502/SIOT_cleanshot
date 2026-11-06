"""siot_agent 설정 화면 — Router 서버 주소를 받고 /health 로 연결을 확인한다.

상태: 검증됨 — 2026-11-06 HA 2026.9.4 설치, conversation/process·음성 파이프라인 end-to-end (Agent.md §6.3)
한 집에 하나만 둔다(단일 인스턴스).
"""
from __future__ import annotations

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .client import RouterClient
from .const import CONF_URL, DEFAULT_URL, DOMAIN


class SiotAgentConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        errors = {}
        if user_input is not None:
            if await RouterClient(async_get_clientsession(self.hass), user_input[CONF_URL]).health():
                return self.async_create_entry(title="SIOT Agent", data=user_input)
            errors["base"] = "cannot_connect"
        schema = vol.Schema({vol.Required(CONF_URL, default=DEFAULT_URL): str})
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)
