"""Bus sub-devices (for areas) and on/off = mute."""

from __future__ import annotations

import asyncio

from aiostudiolive.testing import FakeMixer
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.presonus_studiolive.const import CONF_POWER_MUTE, DOMAIN

AUX56 = "media_player.test_mixer_aux_5_6_monitors"
AUX7 = "media_player.test_mixer_aux_7_sub"


async def _wait(cond, timeout: float = 3.0) -> None:  # type: ignore[no-untyped-def]
    async with asyncio.timeout(timeout):
        while not cond():
            await asyncio.sleep(0.01)


def _device(hass: HomeAssistant, entry_id: str, ident: str) -> dr.DeviceEntry | None:
    found = dr.async_get(hass).async_get_devices(
        identifiers={(DOMAIN, ident)}, config_entry_id=entry_id
    )
    return found[0] if found else None


async def test_bus_devices(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entities = er.async_get(hass)
    console = _device(hass, entry.entry_id, "TEST0001")
    monitors = _device(hass, entry.entry_id, "TEST0001_bus_aux_5")
    sub = _device(hass, entry.entry_id, "TEST0001_bus_aux_7")
    assert console is not None and monitors is not None and sub is not None
    assert monitors.name == "Monitors"
    assert sub.name == "Sub"
    assert monitors.via_device_id == console.id
    assert _device(hass, entry.entry_id, "TEST0001_bus_aux_6") is None

    def device_of(entity_id: str) -> str | None:
        reg = entities.async_get(entity_id)
        assert reg is not None, entity_id
        return reg.device_id

    # media player, faders, mutes and meters of both sides sit on the bus device
    for eid in (
        AUX56,
        "number.test_mixer_aux_5_monitors_volume",
        "number.test_mixer_aux_6_monitors_volume",
        "switch.test_mixer_aux_5_monitors_mute",
        "switch.test_mixer_aux_6_monitors_mute",
        "sensor.test_mixer_aux_5_monitors_meter",
    ):
        assert device_of(eid) == monitors.id
    assert device_of("number.test_mixer_aux_7_sub_volume") == sub.id
    assert device_of("number.test_mixer_ch_1_volume") == console.id
    assert device_of("switch.test_mixer_mute_group_1") == console.id
    # names come from the bus device; entity IDs stay as before
    assert hass.states.get(AUX56).attributes["friendly_name"] == "Monitors"
    assert hass.states.get("number.test_mixer_aux_7_sub_volume").attributes["friendly_name"] == (
        "Sub Volume"
    )
    assert hass.states.get("number.test_mixer_aux_5_monitors_volume").attributes[
        "friendly_name"
    ] == ("Monitors Aux 5 volume")


async def test_turn_off_mutes_both_sides(
    hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer
) -> None:
    assert hass.states.get(AUX56).state == "playing"
    await hass.services.async_call("media_player", "turn_off", {"entity_id": AUX56}, blocking=True)
    await _wait(lambda: mixer.values["aux/ch5/mute"] == 1.0 and mixer.values["aux/ch6/mute"] == 1.0)
    await _wait(lambda: hass.states.get(AUX56).state == "off")
    st = hass.states.get(AUX56)
    assert st.attributes["is_volume_muted"] is True  # kept while off
    assert "fader_position" in st.attributes
    await hass.services.async_call("media_player", "turn_on", {"entity_id": AUX56}, blocking=True)
    await _wait(lambda: mixer.values["aux/ch5/mute"] == 0.0 and mixer.values["aux/ch6/mute"] == 0.0)
    await _wait(lambda: hass.states.get(AUX56).state == "playing")
    # muting at the console shows as off
    await mixer.apply("aux/ch7/mute", 1.0, exclude=None)
    await _wait(lambda: hass.states.get(AUX7).state == "off")


async def test_power_option_off_keeps_old_behaviour(
    hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer
) -> None:
    hass.config_entries.async_update_entry(entry, options={**entry.options, CONF_POWER_MUTE: False})
    await hass.async_block_till_done()
    await _wait(lambda: hass.states.get(AUX7) is not None and hass.states.get(AUX7).state == "on")
    await mixer.apply("aux/ch7/mute", 1.0, exclude=None)
    await _wait(lambda: hass.states.get(AUX7).attributes.get("is_volume_muted") is True)
    assert hass.states.get(AUX7).state == "on"
    assert not hass.states.get(AUX7).attributes["supported_features"] & 0x180  # no on/off


async def test_entity_ids_survive_remove_and_readd(hass: HomeAssistant, mixer: FakeMixer) -> None:
    from homeassistant.const import CONF_HOST, CONF_PORT

    from .conftest import ALL_CHANNELS

    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="TEST0001",
        title="Test Mixer",
        data={CONF_HOST: "127.0.0.1", CONF_PORT: mixer.port},
        options=ALL_CHANNELS,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    entities = er.async_get(hass)
    before = sorted(
        (e.unique_id, e.entity_id)
        for e in er.async_entries_for_config_entry(entities, entry.entry_id)
    )
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    again = MockConfigEntry(
        domain=DOMAIN,
        unique_id="TEST0001",
        title="Test Mixer",
        data=entry.data,
        options=entry.options,
    )
    again.add_to_hass(hass)
    assert await hass.config_entries.async_setup(again.entry_id)
    await hass.async_block_till_done()
    after = sorted(
        (e.unique_id, e.entity_id)
        for e in er.async_entries_for_config_entry(entities, again.entry_id)
    )
    assert after == before
    await hass.config_entries.async_unload(again.entry_id)
    await hass.async_block_till_done()


async def test_stale_bus_device_removed(
    hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer
) -> None:
    devices = dr.async_get(hass)
    stale = devices.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(DOMAIN, "TEST0001_bus_aux_99")}
    )
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert devices.async_get(stale.id) is None
