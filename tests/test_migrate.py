"""Config entry 1.1 -> 1.2: fader entity IDs move from ..._volume to ..._fader."""

from __future__ import annotations

from aiostudiolive.testing import FakeMixer
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.presonus_studiolive.const import DOMAIN

from .conftest import ALL_CHANNELS


def _entry(mixer: FakeMixer, **kwargs) -> MockConfigEntry:  # type: ignore[no-untyped-def]
    return MockConfigEntry(
        domain=DOMAIN,
        unique_id="TEST0001",
        title="Test Mixer",
        data={CONF_HOST: "127.0.0.1", CONF_PORT: mixer.port},
        options=ALL_CHANNELS,
        **kwargs,
    )


async def test_fader_ids_renamed(hass: HomeAssistant, mixer: FakeMixer) -> None:
    e = _entry(mixer, version=1, minor_version=1)
    e.add_to_hass(hass)
    reg = er.async_get(hass)
    old = reg.async_get_or_create(
        "number",
        DOMAIN,
        "TEST0001_aux_7_volume",
        config_entry=e,
        suggested_object_id="test_mixer_aux_7_sub_volume",
    )
    custom = reg.async_get_or_create(
        "number",
        DOMAIN,
        "TEST0001_line_1_volume",
        config_entry=e,
        suggested_object_id="my_vocal_level",
    )
    gain = reg.async_get_or_create(
        "number",
        DOMAIN,
        "TEST0001_line_2_preampgain",
        config_entry=e,
        suggested_object_id="test_mixer_ch_2_preamp_gain",
    )
    assert old.entity_id == "number.test_mixer_aux_7_sub_volume"

    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()

    assert e.minor_version == 2
    assert reg.async_get(old.id).entity_id == "number.test_mixer_aux_7_sub_fader"
    assert reg.async_get(custom.id).entity_id == "number.my_vocal_level"  # user's own ID kept
    assert reg.async_get(gain.id).entity_id == gain.entity_id
    assert hass.states.get("number.test_mixer_aux_7_sub_fader") is not None
    await hass.config_entries.async_unload(e.entry_id)
    await hass.async_block_till_done()


async def test_newer_entry_not_loaded(hass: HomeAssistant, mixer: FakeMixer) -> None:
    e = _entry(mixer, version=2, minor_version=1)
    e.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(e.entry_id)
