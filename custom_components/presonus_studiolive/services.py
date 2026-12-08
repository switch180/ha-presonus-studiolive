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
SERVICE_RECALL_SCENE = "recall_scene"
ATTR_PROJECT = "project"
ATTR_SCENE = "scene"
ATTR_CONFIG_ENTRY = "config_entry_id"

RECALL_SCHEMA = vol.All(
    vol.Schema(
        {
            vol.Optional(ATTR_CONFIG_ENTRY): cv.string,
            vol.Optional(ATTR_PROJECT): vol.All(cv.string, vol.Length(min=1, max=128)),
            vol.Optional(ATTR_SCENE): vol.All(cv.string, vol.Length(min=1, max=128)),
        }
    ),
    cv.has_at_least_one_key(ATTR_PROJECT, ATTR_SCENE),
)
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

    async def _recall(call: ServiceCall) -> None:
        await async_recall_scene(hass, call.data)

    hass.services.async_register(DOMAIN, SERVICE_RECALL_SCENE, _recall, schema=RECALL_SCHEMA)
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


def _invalid(key: str, **placeholders: str) -> ServiceValidationError:
    return ServiceValidationError(
        translation_domain=DOMAIN, translation_key=key, translation_placeholders=placeholders
    )


def _listed(files: dict[str, str] | None) -> dict[str, str]:
    """A preset list, or a connection error (not "unknown scene") when it couldn't be read."""
    if files is None:
        raise HomeAssistantError(translation_domain=DOMAIN, translation_key="list_failed")
    return files


async def async_recall_scene(hass: HomeAssistant, data: dict[str, Any]) -> None:
    """Recall a project and/or a scene by title or file name."""
    from .entity import guarded
    from .presets import PROJECT_PATH, find, list_projects, list_scenes, project_folder

    entries = [
        e
        for e in hass.config_entries.async_loaded_entries(DOMAIN)
        if ATTR_CONFIG_ENTRY not in data or e.entry_id == data[ATTR_CONFIG_ENTRY]
    ]
    if len(entries) != 1:
        raise _invalid("choose_console")
    hub = entries[0].runtime_data
    if ATTR_PROJECT in data:
        folder = find(_listed(await guarded(hub, list_projects(hub))), data[ATTR_PROJECT])
        if folder is None:
            raise _invalid("unknown_project", project=data[ATTR_PROJECT])
    else:
        folder = project_folder(hub.client.get(PROJECT_PATH))
        if folder is None:
            raise _invalid("no_project")
    if ATTR_SCENE not in data:
        await guarded(hub, hub.client.recall_project(folder))
        return
    scene = find(_listed(await guarded(hub, list_scenes(hub, folder))), data[ATTR_SCENE])
    if scene is None:
        raise _invalid("unknown_scene", scene=data[ATTR_SCENE])
    await guarded(hub, hub.client.recall_project(folder, scene))
