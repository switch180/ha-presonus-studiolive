"""Entities for aiostudiolive 0.3.0 features: Fat Channel, high-pass, routing, read-only values."""

from __future__ import annotations

import asyncio

import pytest
from aiostudiolive.testing import FakeMixer
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.presonus_studiolive.const import CONF_SEND_ENTITIES, DOMAIN


async def _wait(cond, timeout: float = 3.0) -> None:  # type: ignore[no-untyped-def]
    async with asyncio.timeout(timeout):
        while not cond():
            await asyncio.sleep(0.01)


def _eid(hass: HomeAssistant, domain: str, suffix: str) -> str:
    eid = er.async_get(hass).async_get_entity_id(domain, DOMAIN, f"TEST0001_{suffix}")
    assert eid is not None, suffix
    return eid


@pytest.fixture
async def enabled(hass: HomeAssistant, entry: MockConfigEntry) -> MockConfigEntry:
    """Sends on, and the disabled-by-default channel entities enabled."""
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, CONF_SEND_ENTITIES: True}
    )
    await hass.async_block_till_done()
    reg = er.async_get(hass)
    for e in er.async_entries_for_config_entry(reg, entry.entry_id):
        if e.disabled_by is not None and any(
            k in e.unique_id for k in ("fat_", "_hpf", "route_", "_pan", "round_trip")
        ):
            reg.async_update_entity(e.entity_id, disabled_by=None)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_disabled_by_default(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    reg = er.async_get(hass)
    for suffix, domain in (
        ("line_1_fat_gate", "switch"),
        ("line_1_route_main", "switch"),
        ("line_1_hpf", "number"),
        ("line_1_pan", "sensor"),
        ("round_trip", "sensor"),
    ):
        e = reg.async_get(_eid(hass, domain, suffix))
        assert e.disabled_by is not None, suffix
    # console-wide read-only values are on
    assert hass.states.get(_eid(hass, "sensor", "monitor_level")) is not None
    assert hass.states.get(_eid(hass, "binary_sensor", "talkback")) is not None
    assert hass.states.get(_eid(hass, "sensor", "recorder")) is not None
    assert hass.states.get(_eid(hass, "sensor", "firmware")) is not None
    assert hass.states.get(_eid(hass, "sensor", "connection_state")).state == "connected"


async def test_fat_channel_and_routing(
    hass: HomeAssistant, enabled: MockConfigEntry, mixer: FakeMixer
) -> None:
    gate = _eid(hass, "switch", "line_1_fat_gate")
    await hass.services.async_call("switch", "turn_on", {"entity_id": gate}, blocking=True)
    await _wait(lambda: mixer.values["line/ch1/gate/on"] == 1.0)
    await hass.services.async_call("switch", "turn_off", {"entity_id": gate}, blocking=True)
    await _wait(lambda: mixer.values["line/ch1/gate/on"] == 0.0)
    main = _eid(hass, "switch", "line_1_route_main")
    await hass.services.async_call("switch", "turn_off", {"entity_id": main}, blocking=True)
    await _wait(lambda: mixer.values["line/ch1/lr"] == 0.0)
    sub_b = _eid(hass, "switch", "line_1_route_sub2")
    await hass.services.async_call("switch", "turn_on", {"entity_id": sub_b}, blocking=True)
    await _wait(lambda: mixer.values["line/ch1/sub2"] == 1.0)
    assert "subgroup B" in hass.states.get(sub_b).attributes["friendly_name"]


async def test_high_pass(hass: HomeAssistant, enabled: MockConfigEntry, mixer: FakeMixer) -> None:
    hpf = _eid(hass, "number", "line_1_hpf")
    await hass.services.async_call(
        "number", "set_value", {"entity_id": hpf, "value": 120}, blocking=True
    )
    await _wait(lambda: hass.states.get(hpf).state not in ("0", "unknown"))
    assert abs(float(hass.states.get(hpf).state) - 120) <= 3
    await hass.services.async_call(
        "number", "set_value", {"entity_id": hpf, "value": 0}, blocking=True
    )
    await _wait(lambda: mixer.values["line/ch1/filter/hpf"] == 0.0)
    assert hass.states.get(hpf).state == "0"


async def test_read_only_values(
    hass: HomeAssistant, enabled: MockConfigEntry, mixer: FakeMixer
) -> None:
    pan = _eid(hass, "sensor", "line_1_pan")
    await mixer.apply("line/ch1/pan", 0.0, exclude=None)
    await _wait(lambda: hass.states.get(pan).state == "-100")
    send_pan = _eid(hass, "sensor", "line_1_send_aux5_6_pan")
    assert hass.states.get(send_pan) is not None
    await mixer.apply("mastersection/talkpressed", 1.0, exclude=None)
    await _wait(lambda: hass.states.get(_eid(hass, "binary_sensor", "talkback")).state == "on")
    mon = _eid(hass, "sensor", "monitor_level")
    await mixer.apply("mastersection/mon_level", 0.5, exclude=None)
    await _wait(lambda: hass.states.get(mon).state == "50")
    rec = hass.states.get(_eid(hass, "sensor", "recorder"))
    assert "recording" in rec.attributes
    from custom_components.presonus_studiolive.sensor import Recorder

    assert {"record_time", "remaining_time"} <= Recorder._unrecorded_attributes


async def test_round_trip(hass: HomeAssistant, enabled: MockConfigEntry) -> None:
    rtt = _eid(hass, "sensor", "round_trip")
    await _wait(lambda: hass.states.get(rtt).state not in ("unknown", "unavailable"))
    assert float(hass.states.get(rtt).state) >= 0
