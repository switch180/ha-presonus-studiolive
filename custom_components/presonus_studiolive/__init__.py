"""The PreSonus StudioLive integration."""

from __future__ import annotations

import logging
from pathlib import Path

import voluptuous as vol
from aiostudiolive import CannotConnect, StudioLiveClient
from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError, ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from .const import (
    CARD_URL,
    CONF_TURN_ON_DEFAULT_DB,
    DEFAULT_PORT,
    DEFAULT_TURN_ON_DB,
    DOMAIN,
    MAX_DB,
    MIN_DB,
    YAML_SETTINGS,
)
from .discovery import async_start_discovery
from .hub import StudioLiveHub
from .meters import MeterHub, async_register_websocket
from .selection import (
    async_remove_unselected,
    selected_kinds,
    sends_enabled,
    signal_enabled,
)
from .services import async_setup_services
from .signal import DetectorConfig

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.MEDIA_PLAYER,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]

# Consoles are set up in the UI. The optional YAML block holds settings that are rarely
# changed and deliberately not in the options form.
CONFIG_SCHEMA = vol.Schema(
    {
        vol.Optional(DOMAIN): vol.Schema(
            {
                vol.Optional(CONF_TURN_ON_DEFAULT_DB, default=DEFAULT_TURN_ON_DB): vol.All(
                    vol.Coerce(float), vol.Range(min=MIN_DB, max=MAX_DB)
                ),
            }
        )
    },
    extra=vol.ALLOW_EXTRA,
)

type StudioLiveConfigEntry = ConfigEntry[StudioLiveHub]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Read the YAML settings; serve the mixer card; register the action and discovery."""
    hass.data[YAML_SETTINGS] = config.get(DOMAIN) or {CONF_TURN_ON_DEFAULT_DB: DEFAULT_TURN_ON_DB}
    card = Path(__file__).parent / "frontend" / "studiolive-mixer-card.js"
    await hass.http.async_register_static_paths([StaticPathConfig(CARD_URL, str(card), True)])
    if "frontend" in hass.config.components:
        # The version in the URL makes browsers (and the frontend's service worker) fetch the
        # new card after an update instead of a cached copy.
        integration = await async_get_integration(hass, DOMAIN)
        add_extra_js_url(hass, f"{CARD_URL}?v={integration.version}")
    async_register_websocket(hass)
    async_setup_services(hass)
    async_start_discovery(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: StudioLiveConfigEntry) -> bool:
    """Connect to the console."""
    client = StudioLiveClient(
        entry.data[CONF_HOST],
        entry.data.get(CONF_PORT, DEFAULT_PORT),
        client_name="Home Assistant",
    )
    try:
        await client.connect()
    except CannotConnect as err:
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN,
            translation_key="cannot_connect",
            translation_placeholders={"host": entry.data[CONF_HOST]},
        ) from err

    # The entry's unique id (set by the config flow) is the console's identity. Refuse a
    # different console at the configured address rather than mixing up entities.
    if entry.unique_id and client.serial and client.serial != entry.unique_id:
        await client.close()
        raise ConfigEntryError(
            translation_domain=DOMAIN,
            translation_key="wrong_console",
            translation_placeholders={"host": entry.data[CONF_HOST]},
        )

    hub = StudioLiveHub(
        client,
        entry.unique_id or client.serial or entry.entry_id,
        kinds=selected_kinds(entry.options),
        sends=sends_enabled(entry.options),
        detector_cfg=DetectorConfig.from_options(entry.options),
    )
    # Categories turned off in the options are not created; drop their old registry entries.
    async_remove_unselected(
        hass, entry.entry_id, hub.serial, hub.kinds, hub.sends, signal_enabled(entry.options)
    )
    hub.start()
    hub.meters = MeterHub(hass, client, entry.entry_id)
    entry.runtime_data = hub
    try:
        await hub.meters.start()
        hub.start_detectors()
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
        _async_remove_stale_devices(hass, entry, hub)
    except Exception:
        await hub.meters.stop()
        hub.stop()
        await client.close()
        raise
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


def _current_device_ids(hub: StudioLiveHub) -> set[str]:
    return {hub.serial} | hub.bus_device_ids()


def _async_remove_stale_devices(
    hass: HomeAssistant, entry: StudioLiveConfigEntry, hub: StudioLiveHub
) -> None:
    """Drop bus devices that no longer exist (unlinked pair, channel type turned off)."""
    registry = dr.async_get(hass)
    current = _current_device_ids(hub)
    for device in dr.async_entries_for_config_entry(registry, entry.entry_id):
        ids = {ident for domain, ident in device.identifiers if domain == DOMAIN}
        if ids and not ids & current:
            registry.async_update_device(device.id, remove_config_entry_id=entry.entry_id)


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: StudioLiveConfigEntry, device: dr.DeviceEntry
) -> bool:
    """Allow deleting a device only when it is no longer on the console."""
    ids = {ident for domain, ident in device.identifiers if domain == DOMAIN}
    return not ids & _current_device_ids(entry.runtime_data)


async def _async_reload(hass: HomeAssistant, entry: StudioLiveConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: StudioLiveConfigEntry) -> bool:
    """Disconnect."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        if entry.runtime_data.meters is not None:
            await entry.runtime_data.meters.stop()
        entry.runtime_data.stop()
        await entry.runtime_data.client.close()
    return unloaded
