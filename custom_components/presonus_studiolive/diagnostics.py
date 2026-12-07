"""Diagnostics (access code and serial redacted)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from aiostudiolive.client import (
    KEEPALIVE_INTERVAL,
    LIVENESS_TIMEOUT,
    RECONNECT_MAX,
    RECONNECT_MIN,
)
from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant

from . import StudioLiveConfigEntry

TO_REDACT = {CONF_HOST, "global/mixer_serial", "permissions/access_code", "serial"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: StudioLiveConfigEntry
) -> dict[str, Any]:
    hub = entry.runtime_data
    client = hub.client
    state = client.state.redacted()
    return async_redact_data(
        {
            "entry": {"data": dict(entry.data), "options": dict(entry.options)},
            "connected": client.connected,
            "connection": {
                "connected_since": _iso(hub.connected_since),
                "offline_since": _iso(hub.offline_since),
                "recent_outages": list(hub.disconnects),
                "last_error": hub.last_error,
                "reconnect_attempts": client.reconnect_attempts,
                "last_seen": _iso(client.last_rx),
                "keepalive_s": KEEPALIVE_INTERVAL,
                "liveness_timeout_s": LIVENESS_TIMEOUT,
                "reconnect_backoff_s": [RECONNECT_MIN, RECONNECT_MAX],
            },
            "model": client.model,
            "firmware": client.firmware,
            "serial": client.serial,
            "state": state,
        },
        TO_REDACT,
    )


def _iso(value: datetime | None) -> str | None:
    return None if value is None else value.isoformat()
