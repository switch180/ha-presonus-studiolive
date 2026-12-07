"""The ``presonus_studiolive.fade`` action, registered once in ``async_setup``."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

import voluptuous as vol
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_platform, service

from .const import DOMAIN, MAX_DB, MIN_DB

SERVICE_FADE = "fade"
ATTR_VOLUME_DB = "volume_db"
ATTR_DURATION = "duration"
ATTR_WAIT = "wait"

FADE_SCHEMA = cv.make_entity_service_schema(
    {
        vol.Required(ATTR_VOLUME_DB): vol.All(vol.Coerce(float), vol.Range(MIN_DB, MAX_DB)),
        vol.Optional(ATTR_DURATION, default=2.0): vol.All(vol.Coerce(float), vol.Range(0, 60)),
        vol.Optional(ATTR_WAIT, default=False): cv.boolean,
    }
)


@runtime_checkable
class Fadeable(Protocol):
    async def async_fade(self, volume_db: float, duration: float, wait: bool) -> None: ...


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    async def _fade(call: ServiceCall) -> None:
        wanted = await service.async_extract_entity_ids(call)
        targets = [
            entity
            for platform in entity_platform.async_get_platforms(hass, DOMAIN)
            for entity_id, entity in platform.entities.items()
            if entity_id in wanted and isinstance(entity, Fadeable)
        ]
        if not targets:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="no_fade_target"
            )
        for entity in targets:
            await entity.async_fade(
                call.data[ATTR_VOLUME_DB], call.data[ATTR_DURATION], call.data[ATTR_WAIT]
            )

    hass.services.async_register(DOMAIN, SERVICE_FADE, _fade, schema=FADE_SCHEMA)
