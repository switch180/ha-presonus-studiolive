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


async def test_repair_issue_when_offline_at_startup(hass: HomeAssistant) -> None:
    from homeassistant.const import CONF_HOST, CONF_PORT

    e = MockConfigEntry(
        domain=DOMAIN,
        unique_id="X",
        title="Den",
        data={CONF_HOST: "127.0.0.1", CONF_PORT: 1},
        options={CONF_OUTAGE_REPAIR: True},
    )
    e.add_to_hass(hass)
    await hass.config_entries.async_setup(e.entry_id)
    reg = ir.async_get(hass)
    issue_id = f"console_offline_{e.entry_id}"
    assert reg.async_get_issue(DOMAIN, issue_id) is None  # first failure: not yet
    from custom_components.presonus_studiolive import FIRST_FAILURE

    hass.data[FIRST_FAILURE][e.entry_id] -= timedelta(minutes=16)
    await hass.config_entries.async_reload(e.entry_id)  # next setup attempt
    await hass.async_block_till_done()
    assert reg.async_get_issue(DOMAIN, issue_id) is not None
    assert await hass.config_entries.async_remove(e.entry_id)
    await hass.async_block_till_done()
    assert reg.async_get_issue(DOMAIN, issue_id) is None


async def test_no_detectors_without_meters(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    from custom_components.presonus_studiolive.signal import DetectorConfig

    hub = entry.runtime_data
    hub.detectors.clear()
    hub.detector_cfg = DetectorConfig()
    hub.meters.running = False
    hub.start_detectors()
    assert hub.detectors == {}
    hub.meters.running = True


async def test_loss_reason_and_attempts(
    hass: HomeAssistant, entry: MockConfigEntry, caplog: pytest.LogCaptureFixture
) -> None:
    from aiostudiolive import DisconnectReason

    from custom_components.presonus_studiolive.binary_sensor import Connected

    caplog.set_level(logging.INFO, logger="custom_components.presonus_studiolive")
    hub = entry.runtime_data
    client = hub.client
    with patch.object(client, "connected", False):
        client.last_disconnect_reason = DisconnectReason.NO_REPLY
        hub._on_connection(False)
        await _flush(hass)
        attrs = hass.states.get(CONN).attributes
        assert attrs["last_error"] == "Console not answering (network OK)"
    client.last_disconnect_reason = None
    client.reconnect_attempts = 3
    hub._on_connection(True)
    await _flush(hass)
    assert any(
        "Console not answering (network OK)" in r.message and r.levelno == logging.WARNING
        for r in caplog.records
    )
    assert any("(3 attempts)" in r.message for r in caplog.records)
    attrs = hass.states.get(CONN).attributes
    assert attrs["last_error"] == "Console not answering (network OK)"  # the last outage's
    assert attrs["reconnect_attempts"] == 3
    assert attrs["last_seen"] is not None
    assert {"last_seen", "reconnect_attempts"} <= Connected._unrecorded_attributes
    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["connection"]["last_error"] == "Console not answering (network OK)"


def test_every_reason_has_text() -> None:
    from aiostudiolive import DisconnectReason

    from custom_components.presonus_studiolive.hub import reason_text

    for reason in DisconnectReason:
        assert reason_text(reason) != "Unknown"
    assert reason_text(None) == "Unknown"
