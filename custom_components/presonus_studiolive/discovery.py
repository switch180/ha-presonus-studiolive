"""Find consoles from their UDP announcements and offer them (integration discovery)."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from aiostudiolive.discovery import DiscoveredDevice, discover
from homeassistant.config_entries import SOURCE_INTEGRATION_DISCOVERY
from homeassistant.const import CONF_HOST, EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, Event, HomeAssistant, callback
from homeassistant.helpers import discovery_flow
from homeassistant.helpers.event import async_track_time_interval

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

SCAN_INTERVAL = timedelta(minutes=15)
LISTEN_SECONDS = 4.0  # consoles announce themselves about every 3 s


async def async_discover(hass: HomeAssistant) -> list[DiscoveredDevice]:
    """Listen for console announcements once; an unusable port just finds nothing."""
    try:
        return await discover(timeout=LISTEN_SECONDS)
    except OSError as err:
        _LOGGER.debug("Console discovery unavailable: %s", err)
        return []


@callback
def async_start_discovery(hass: HomeAssistant) -> None:
    """Scan after startup and every 15 minutes; known consoles get their address updated."""

    async def _scan(_now: Any = None) -> None:
        for device in await async_discover(hass):
            discovery_flow.async_create_flow(
                hass,
                DOMAIN,
                context={"source": SOURCE_INTEGRATION_DISCOVERY},
                data={
                    CONF_HOST: device.host,
                    "serial": device.serial,
                    "model": device.model,
                    "name": device.name,
                },
            )

    @callback
    def _start(_event: Event | None = None) -> None:
        hass.async_create_background_task(_scan(), "StudioLive discovery", eager_start=False)
        async_track_time_interval(
            hass,
            lambda now: hass.async_create_background_task(
                _scan(now), "StudioLive discovery", eager_start=False
            ),
            SCAN_INTERVAL,
            cancel_on_shutdown=True,
        )

    if hass.state is CoreState.running:
        _start()
    else:
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, _start)
