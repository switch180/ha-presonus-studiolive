"""Preamp gain, sends and solo against the fake console (inputs and sends turned on)."""

from __future__ import annotations

import asyncio

import pytest
from aiostudiolive.testing import FakeMixer
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.presonus_studiolive.const import CONF_SEND_ENTITIES


async def _wait(cond, timeout: float = 3.0) -> None:  # type: ignore[no-untyped-def]
    async with asyncio.timeout(timeout):
        while not cond():
            await asyncio.sleep(0.01)


@pytest.fixture
async def sends(hass: HomeAssistant, entry: MockConfigEntry) -> MockConfigEntry:
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, CONF_SEND_ENTITIES: True}
    )
    await hass.async_block_till_done()
    reg = er.async_get(hass)
    for e in er.async_entries_for_config_entry(reg, entry.entry_id):
        if e.disabled_by is not None and (
            "send" in e.unique_id or "preampgain" in e.unique_id or e.unique_id.endswith("solo")
        ):
            reg.async_update_entity(e.entity_id, disabled_by=None)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _find(hass: HomeAssistant, domain: str, unique_suffix: str) -> str:
    reg = er.async_get(hass)
    eid = reg.async_get_entity_id(domain, "presonus_studiolive", f"TEST0001_{unique_suffix}")
    assert eid is not None, unique_suffix
    return eid


async def test_send_level_and_switch(
    hass: HomeAssistant, sends: MockConfigEntry, mixer: FakeMixer
) -> None:
    level = _find(hass, "number", "line_1_send_aux2")
    on = _find(hass, "switch", "line_1_send_aux2_on")
    assert hass.states.get(on).state == "on"
    await hass.services.async_call(
        "number", "set_value", {"entity_id": level, "value": -10}, blocking=True
    )
    await _wait(lambda: abs(mixer.values["line/ch1/aux2"] - 0.492) < 2e-3)
    await hass.services.async_call("switch", "turn_off", {"entity_id": on}, blocking=True)
    await _wait(lambda: mixer.values["line/ch1/assign_aux2"] == 0.0)
    await hass.services.async_call("switch", "turn_on", {"entity_id": on}, blocking=True)
    await _wait(lambda: mixer.values["line/ch1/assign_aux2"] == 1.0)
    assert "→" in hass.states.get(level).attributes["friendly_name"]


async def test_preamp_gain(hass: HomeAssistant, sends: MockConfigEntry, mixer: FakeMixer) -> None:
    gain = _find(hass, "number", "line_1_preampgain")
    st = hass.states.get(gain)
    assert st.state == "0.0"
    await hass.services.async_call(
        "number", "set_value", {"entity_id": gain, "value": 30}, blocking=True
    )
    await _wait(lambda: abs(mixer.values["line/ch1/preampgain"] - 0.5) < 1e-3)


async def test_solo_switch(hass: HomeAssistant, sends: MockConfigEntry, mixer: FakeMixer) -> None:
    solo = _find(hass, "switch", "line_1_solo")
    await hass.services.async_call("switch", "turn_on", {"entity_id": solo}, blocking=True)
    await _wait(lambda: mixer.values.get("line/ch1/solo") == 1.0)
    await hass.services.async_call("switch", "turn_off", {"entity_id": solo}, blocking=True)
    await _wait(lambda: mixer.values.get("line/ch1/solo") == 0.0)
