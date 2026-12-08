"""The PreSonus StudioLive integration."""

from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import attr
import voluptuous as vol
from aiostudiolive import CannotConnect, StudioLiveClient
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT, Platform
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryError, ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .card import async_register_card, async_unregister_card
from .const import (
    CARD_URL,
    CONF_OUTAGE_REPAIR,
    CONF_TURN_ON_DEFAULT_DB,
    DEFAULT_PORT,
    DEFAULT_TURN_ON_DB,
    DOMAIN,
    MAX_DB,
    MIN_DB,
    OUTAGE_REPAIR_AFTER_MINUTES,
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
    Platform.EVENT,
    Platform.MEDIA_PLAYER,
    Platform.NUMBER,
    Platform.SCENE,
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

# when setup first failed to reach each entry's console (startup Repairs issue)
FIRST_FAILURE: HassKey[dict[str, datetime]] = HassKey(f"{DOMAIN}_first_failure")


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Read the YAML settings; serve the mixer card; register the action and discovery."""
    hass.data[YAML_SETTINGS] = config.get(DOMAIN) or {CONF_TURN_ON_DEFAULT_DB: DEFAULT_TURN_ON_DB}
    card = Path(__file__).parent / "frontend" / "studiolive-mixer-card.js"
    await hass.http.async_register_static_paths([StaticPathConfig(CARD_URL, str(card), True)])
    integration = await async_get_integration(hass, DOMAIN)
    await async_register_card(hass, str(integration.version))
    async_register_websocket(hass)
    async_setup_services(hass)
    async_start_discovery(hass)
    return True


async def async_migrate_entry(hass: HomeAssistant, entry: StudioLiveConfigEntry) -> bool:
    """1.1/1.2 -> 1.3: rename fader entity IDs from ..._volume to ..._fader.

    1.2 renamed only the faders in the registry at the time; faders of channel types that
    were turned off came back as ..._volume later (see _fix_deleted_fader_ids), so 1.3
    renames again.
    """
    if entry.version > 1:
        return False  # from a newer version of the integration
    if entry.minor_version < 3:
        _rename_fader_entity_ids(hass, entry)
        hass.config_entries.async_update_entry(entry, minor_version=3)
    return True


_VOLUME_ID = re.compile(r"_volume(_\d+)?$")  # also "..._volume_2" (a taken ID's suffix)


def _rename_fader_entity_ids(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Fader numbers were "volume" up to v0.7.0: "..._volume" IDs become "..._fader".

    An ID that no longer ends in _volume (or _volume_N) is left alone, and so is one whose
    new ID is already taken. Never raises: a failed rename must not stop the setup.
    """
    reg = er.async_get(hass)
    for item in er.async_entries_for_config_entry(reg, entry.entry_id):
        if item.domain != "number" or not item.unique_id.endswith("_volume"):
            continue
        new_id = _VOLUME_ID.sub(r"_fader\1", item.entity_id)
        if new_id == item.entity_id:
            continue
        if reg.async_is_registered(new_id) or not hass.states.async_available(new_id):
            _LOGGER.warning("Kept %s: %s is already taken", item.entity_id, new_id)
            continue
        try:
            reg.async_update_entity(item.entity_id, new_entity_id=new_id)
        except ValueError as err:
            _LOGGER.warning("Kept %s: %s", item.entity_id, err)
        else:
            _LOGGER.info("Renamed %s to %s", item.entity_id, new_id)


def _fix_deleted_fader_ids(hass: HomeAssistant, serial: str) -> None:
    """Make removed faders come back as ..._fader, not as their old ..._volume ID.

    The registry remembers removed entities (a channel type turned off in the options, or
    the integration removed) and gives an entity made again with the same unique ID its old
    entity ID back.
    """
    try:
        _rewrite_deleted_fader_ids(er.async_get(hass), serial)
    except Exception:  # registry internals; must never stop the setup
        _LOGGER.warning("Could not update the IDs of removed faders", exc_info=True)


def _rewrite_deleted_fader_ids(reg: er.EntityRegistry, serial: str) -> None:
    prefix = f"{serial}_"
    changed = False
    for key, item in list(reg.deleted_entities.items()):
        if (
            item.platform != DOMAIN
            or not item.entity_id.startswith("number.")
            or not item.unique_id.startswith(prefix)
            or not item.unique_id.endswith("_volume")
        ):
            continue
        new_id = _VOLUME_ID.sub(r"_fader\1", item.entity_id)
        if new_id != item.entity_id:
            reg.deleted_entities[key] = attr.evolve(item, entity_id=new_id)
            changed = True
    if changed:
        reg.async_schedule_save()


@callback
def _async_remove_stale_entities(
    hass: HomeAssistant, entry: StudioLiveConfigEntry, hub: StudioLiveHub
) -> None:
    """Drop registry entries this setup didn't make: channels or features the console no
    longer has, and unique IDs of earlier versions. Scenes are kept up to date by scene.py.

    Only platforms whose setup finished are checked: Home Assistant logs a failed platform
    setup without raising, and its entities must not be pruned for that.

    Optional entities that depend on a state key (SD recorder, monitor level, talkback,
    high-pass, routing) are pruned if the console doesn't report the key at one startup.
    The registry remembers removed entries, so one that comes back later gets its entity
    ID, name, area and enabled state back.
    """
    reg = er.async_get(hass)
    scenes = f"{hub.serial}_scene_"
    stale = [
        item.entity_id
        for item in er.async_entries_for_config_entry(reg, entry.entry_id)
        if item.domain in hub.platforms_ready
        and item.unique_id not in hub.created_uids
        and not item.unique_id.startswith(scenes)
    ]
    for entity_id in stale:
        reg.async_remove(entity_id)
    if stale:
        _LOGGER.info("Removed %d stale entities: %s", len(stale), ", ".join(stale))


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
        _async_offline_at_startup(hass, entry)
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

    # again here (idempotent), so removing and re-adding a console in one session restores
    # the card's resource and copy without a restart
    integration = await async_get_integration(hass, DOMAIN)
    await async_register_card(hass, str(integration.version), inject=False)
    hub = StudioLiveHub(
        client,
        entry.unique_id or client.serial or entry.entry_id,
        kinds=selected_kinds(entry.options),
        sends=sends_enabled(entry.options),
        detector_cfg=DetectorConfig.from_options(entry.options),
    )
    # The console device first, so bus devices can point at it (via_device_id).
    hub.console_device_id = (
        dr.async_get(hass)
        .async_get_or_create(config_entry_id=entry.entry_id, **hub.console_device_info())
        .id
    )
    _async_track_outage(hass, entry, hub)
    _fix_deleted_fader_ids(hass, hub.serial)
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
        _async_remove_stale_entities(hass, entry, hub)
        _async_remove_stale_devices(hass, entry, hub)
    except Exception:
        await hub.meters.stop()
        hub.stop()
        await client.close()
        raise
    _async_reload_on_layout_change(hass, entry, hub)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


LAYOUT_SETTLE_SECONDS = 2.0


@callback
def _async_reload_on_layout_change(
    hass: HomeAssistant, entry: StudioLiveConfigEntry, hub: StudioLiveHub
) -> None:
    """Reload the entry when a stereo link or the channel layout changes on the console."""
    layout = hub.layout_signature()
    pending: list[CALLBACK_TYPE] = []

    @callback
    def _check(_now: Any = None) -> None:
        pending.clear()
        if hub.client.connected and hub.layout_signature() != layout:
            _LOGGER.info("The console's channel layout changed; reloading %s", entry.title)
            hass.config_entries.async_schedule_reload(entry.entry_id)

    @callback
    def _changed() -> None:
        # links arrive one side at a time; wait for the console to settle
        while pending:
            pending.pop()()
        pending.append(async_call_later(hass, LAYOUT_SETTLE_SECONDS, _check))

    entry.async_on_unload(hub.listen(hub.layout_paths(), _changed))
    entry.async_on_unload(hub.listen(None, _changed))

    @callback
    def _cancel() -> None:
        while pending:
            pending.pop()()

    entry.async_on_unload(_cancel)


def _issue_id(entry: StudioLiveConfigEntry) -> str:
    return f"console_offline_{entry.entry_id}"


@callback
def _async_offline_at_startup(hass: HomeAssistant, entry: StudioLiveConfigEntry) -> None:
    """Setup keeps retrying while the console is off; with the option on, report a long wait."""
    first = hass.data.setdefault(FIRST_FAILURE, {}).setdefault(entry.entry_id, dt_util.utcnow())
    if entry.options.get(CONF_OUTAGE_REPAIR, False) and dt_util.utcnow() - first >= timedelta(
        minutes=OUTAGE_REPAIR_AFTER_MINUTES
    ):
        _async_create_offline_issue(hass, entry)


@callback
def _async_create_offline_issue(hass: HomeAssistant, entry: StudioLiveConfigEntry) -> None:
    ir.async_create_issue(
        hass,
        DOMAIN,
        _issue_id(entry),
        is_fixable=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key="console_offline",
        translation_placeholders={
            "name": entry.title,
            "host": entry.data[CONF_HOST],
            "minutes": str(OUTAGE_REPAIR_AFTER_MINUTES),
        },
    )


async def async_remove_entry(hass: HomeAssistant, entry: StudioLiveConfigEntry) -> None:
    """Deleting the integration also drops its Repairs issue."""
    ir.async_delete_issue(hass, DOMAIN, _issue_id(entry))
    hass.data.get(FIRST_FAILURE, {}).pop(entry.entry_id, None)
    # Ignored discoveries don't count; a disabled console does (it may be re-enabled).
    remaining = [
        e
        for e in hass.config_entries.async_entries(DOMAIN, include_ignore=False)
        if e.entry_id != entry.entry_id
    ]
    if not remaining:  # the last console is gone
        await async_unregister_card(hass)


def _async_track_outage(
    hass: HomeAssistant, entry: StudioLiveConfigEntry, hub: StudioLiveHub
) -> None:
    """Optionally raise a Repairs issue after a long outage; clear it on reconnect."""
    issue_id = _issue_id(entry)
    hass.data.get(FIRST_FAILURE, {}).pop(entry.entry_id, None)  # connected now
    ir.async_delete_issue(hass, DOMAIN, issue_id)
    if not entry.options.get(CONF_OUTAGE_REPAIR, False):
        return
    cancel: list[CALLBACK_TYPE] = []

    @callback
    def _raise(_now: Any) -> None:
        cancel.clear()
        _async_create_offline_issue(hass, entry)

    @callback
    def _on_connection(connected: bool) -> None:
        while cancel:
            cancel.pop()()
        if connected:
            ir.async_delete_issue(hass, DOMAIN, issue_id)
        else:
            cancel.append(
                async_call_later(hass, timedelta(minutes=OUTAGE_REPAIR_AFTER_MINUTES), _raise)
            )

    hub.connection_listeners.append(_on_connection)

    @callback
    def _stop() -> None:
        while cancel:
            cancel.pop()()
        hub.connection_listeners.remove(_on_connection)

    entry.async_on_unload(_stop)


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
