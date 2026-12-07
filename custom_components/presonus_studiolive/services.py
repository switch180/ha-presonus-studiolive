"""The ``presonus_studiolive.fade`` action, registered once in ``async_setup``."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

import voluptuous as vol
from homeassistant.auth.permissions.const import POLICY_CONTROL
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError, Unauthorized
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_platform, service

from .const import DOMAIN, MAX_DB, MIN_DB

SERVICE_FADE = "fade"
WS_SET_FADER = f"{DOMAIN}/set_fader"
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
    @callback
    def _fadeable() -> dict[str, Any]:
        return {
            entity_id: entity
            for platform in entity_platform.async_get_platforms(hass, DOMAIN)
            for entity_id, entity in platform.entities.items()
            if isinstance(entity, Fadeable)
        }

    async def _fade(call: ServiceCall) -> None:
        wanted = await service.async_extract_entity_ids(call)
        if not wanted & _fadeable().keys():
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="no_fade_target"
            )
        # HA's entity-service dispatcher: checks the user's control permission on each target
        # and runs all targets at once (so wait: true doesn't fade them one after another).
        await service.entity_service_call(hass, _fadeable, "async_fade", call)

    hass.services.async_register(DOMAIN, SERVICE_FADE, _fade, schema=FADE_SCHEMA)
    websocket_api.async_register_command(hass, ws_set_fader)


def _find_entity(hass: HomeAssistant, entity_id: str) -> Any:
    for platform in entity_platform.async_get_platforms(hass, DOMAIN):
        if (entity := platform.entities.get(entity_id)) is not None:
            return entity
    return None


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_SET_FADER,
        vol.Required("entity_id"): cv.entity_id,
        vol.Required("position"): vol.All(vol.Coerce(float), vol.Range(0.0, 1.0)),
    }
)
@websocket_api.async_response
async def ws_set_fader(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Set a bus fader over its full range (the mixer card's fader)."""
    if not connection.user.permissions.check_entity(msg["entity_id"], POLICY_CONTROL):
        raise Unauthorized(entity_id=msg["entity_id"], permission=POLICY_CONTROL)
    entity = _find_entity(hass, msg["entity_id"])
    if entity is None or not hasattr(entity, "async_set_fader_position"):
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Not a StudioLive bus")
        return
    try:
        await entity.async_set_fader_position(msg["position"])
    except HomeAssistantError as err:
        connection.send_error(msg["id"], websocket_api.ERR_HOME_ASSISTANT_ERROR, str(err))
        return
    connection.send_result(msg["id"])
