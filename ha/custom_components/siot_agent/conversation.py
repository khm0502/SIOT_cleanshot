"""siot_agent 대화 엔티티 — HA Assist 가 받아 적은 텍스트를 Router 로 넘기고 응답 문장을 돌려준다.

상태: 검증됨 — 2026-11-06 HA 2026.9.4 설치, conversation/process·음성 파이프라인 end-to-end (Agent.md §6.3)
HA 의 음성 파이프라인에서 '대화 에이전트'로 고른다. 기기(device_id)는 위성 기기 → 방 추정용으로 그대로 전달.
conversation_id 가 없으면 새로 만들어 돌려준다 (다음 발화와 이어 붙이는 확인 질문 흐름용, Agent.md §6.5).
"""
from __future__ import annotations

from typing import Literal

from homeassistant.components import conversation
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import intent
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import ulid

from .client import RouterClient
from .const import DOMAIN


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
    add([SiotAgentEntity(entry, hass.data[DOMAIN][entry.entry_id])])


class SiotAgentEntity(conversation.ConversationEntity):
    _attr_has_entity_name = True
    _attr_name = None

    def __init__(self, entry: ConfigEntry, client: RouterClient) -> None:
        self._client = client
        self._attr_unique_id = entry.entry_id
        self._attr_device_info = {"identifiers": {(DOMAIN, entry.entry_id)}, "name": "SIOT Agent"}

    @property
    def supported_languages(self) -> list[str] | Literal["*"]:
        return ["ko"]

    async def async_process(self, user_input: conversation.ConversationInput) -> conversation.ConversationResult:
        conv_id = user_input.conversation_id or ulid.ulid_now()
        speech, cont = await self._client.converse(user_input.text, conv_id, user_input.device_id, user_input.language)
        response = intent.IntentResponse(language=user_input.language)
        response.async_set_speech(speech)
        return conversation.ConversationResult(response=response, conversation_id=conv_id, continue_conversation=cont)
