"""Diagnostics (access code and serial redacted)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant

from . import StudioLiveConfigEntry

TO_REDACT = {CONF_HOST, "global/mixer_serial", "permissions/access_code", "serial"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: StudioLiveConfigEntry
) -> dict[str, Any]:
    client = entry.runtime_data.client
    state = client.state.redacted()
    return async_redact_data(
        {
            "entry": {"data": dict(entry.data), "options": dict(entry.options)},
            "connected": client.connected,
            "model": client.model,
            "firmware": client.firmware,
            "serial": client.serial,
            "state": state,
        },
        TO_REDACT,
    )
