"""Which channel categories become entities (options flow), and registry cleanup."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er

from .const import (
    ALWAYS_KINDS,
    CHANNEL_KINDS,
    CONF_INPUTS,
    CONF_SEND_ENTITIES,
    CONF_SIGNAL_SENSORS,
    OPTIONAL_KINDS,
)


def selected_kinds(options: Mapping[str, Any]) -> frozenset[str]:
    kinds = set(ALWAYS_KINDS)
    for option, extra in OPTIONAL_KINDS.items():
        if options.get(option, False):
            kinds |= extra
    return frozenset(kinds)


def sends_enabled(options: Mapping[str, Any]) -> bool:
    """Per-input sends need the input channels."""
    return bool(options.get(CONF_SEND_ENTITIES) and options.get(CONF_INPUTS))


def _wanted(serial: str, unique_id: str, kinds: frozenset[str], sends: bool, signal: bool) -> bool:
    prefix = f"{serial}_"
    if not unique_id.startswith(prefix):
        return True
    parts = unique_id[len(prefix) :].split("_")
    if len(parts) < 3 or parts[0] not in CHANNEL_KINDS or not parts[1].isdigit():
        return True  # console-wide entity (mute group, project, connection, ...)
    if parts[0] not in kinds:
        return False
    if parts[2] in ("signal", "clip"):
        return signal
    return sends or not parts[2].startswith("send")


@callback
def async_remove_unselected(
    hass: HomeAssistant,
    entry_id: str,
    serial: str,
    kinds: frozenset[str],
    sends: bool,
    signal: bool = False,
) -> int:
    """Remove registry entries of categories that are no longer selected."""
    registry = er.async_get(hass)
    removed = 0
    for reg_entry in er.async_entries_for_config_entry(registry, entry_id):
        if not _wanted(serial, reg_entry.unique_id, kinds, sends, signal):
            registry.async_remove(reg_entry.entity_id)
            removed += 1
    return removed


def signal_enabled(options: Mapping[str, Any]) -> bool:
    return bool(options.get(CONF_SIGNAL_SENSORS))
