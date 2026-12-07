"""Connection status: logging, attributes, Offline since, diagnostics, optional repair."""

from __future__ import annotations

import logging
from datetime import timedelta
from unittest.mock import patch

import pytest
from aiostudiolive.testing import FakeMixer
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.presonus_studiolive.const import CONF_OUTAGE_REPAIR, DOMAIN
from custom_components.presonus_studiolive.diagnostics import (
    async_get_config_entry_diagnostics,
)

CONN = "binary_sensor.test_mixer_connection"
OFFLINE = "sensor.test_mixer_offline_since"


async def _flush(hass: HomeAssistant) -> None:
    import asyncio

    await asyncio.sleep(0.1)
    await hass.async_block_till_done()


async def test_status_entities_and_diagnostics(
    hass: HomeAssistant, entry: MockConfigEntry, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="custom_components.presonus_studiolive")
    hub = entry.runtime_data
    assert hass.states.get(OFFLINE).state == "unknown"
    assert hass.states.get(CONN).attributes["since"] is not None
    with patch.object(hub.client, "connected", False):
        hub._on_connection(False)
        await _flush(hass)
        assert hass.states.get(OFFLINE).state not in ("unknown", "unavailable")
        assert hass.states.get(CONN).state == "off"
    hub._on_connection(True)
    await _flush(hass)
    assert hass.states.get(OFFLINE).state == "unknown"
    assert hass.states.get(CONN).attributes["outages"] == 1
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert any("Lost the connection" in r.message for r in warnings)
    assert any("Reconnected" in r.message and "after" in r.message for r in caplog.records)
    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert len(diag["connection"]["recent_outages"]) == 1
    assert diag["connection"]["liveness_timeout_s"] > 0


async def test_no_repair_issue_by_default(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.runtime_data._on_connection(False)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=16))
    await hass.async_block_till_done()
    assert not ir.async_get(hass).issues
    entry.runtime_data._on_connection(True)


async def test_repair_issue_after_long_outage(
    hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer
) -> None:
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, CONF_OUTAGE_REPAIR: True}
    )
    await hass.async_block_till_done()
    hub = entry.runtime_data
    issue_id = f"console_offline_{entry.entry_id}"
    reg = ir.async_get(hass)
    hub._on_connection(False)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=10))
    await hass.async_block_till_done()
    assert reg.async_get_issue(DOMAIN, issue_id) is None
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=16))
    await hass.async_block_till_done()
    issue = reg.async_get_issue(DOMAIN, issue_id)
    assert issue is not None and issue.translation_key == "console_offline"
    assert issue.is_fixable is False
    hub._on_connection(True)
    await hass.async_block_till_done()
    assert reg.async_get_issue(DOMAIN, issue_id) is None


async def test_mute_group_has_no_group_attribute(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    from homeassistant.helpers import entity_platform

    for platform in entity_platform.async_get_platforms(hass, DOMAIN):
        for entity in platform.entities.values():
            assert "group" not in vars(entity)
