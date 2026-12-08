"""Config entry 1.1 -> 1.2: fader entity IDs move from ..._volume to ..._fader."""

from __future__ import annotations

from unittest.mock import patch

from aiostudiolive.testing import FakeMixer
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.presonus_studiolive import _rename_fader_entity_ids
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
    assert reg.async_get(custom.id).entity_id == "number.my_vocal_level"  # no longer _volume
    assert reg.async_get(gain.id).entity_id == gain.entity_id
    assert hass.states.get("number.test_mixer_aux_7_sub_fader") is not None
    await hass.config_entries.async_unload(e.entry_id)
    await hass.async_block_till_done()


async def test_newer_entry_not_loaded(hass: HomeAssistant, mixer: FakeMixer) -> None:
    e = _entry(mixer, version=2, minor_version=1)
    e.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(e.entry_id)


def _old(reg: er.EntityRegistry, e: MockConfigEntry, unique: str, object_id: str) -> str:
    return reg.async_get_or_create(
        "number", DOMAIN, unique, config_entry=e, suggested_object_id=object_id
    ).entity_id


async def test_taken_target_kept(hass: HomeAssistant, caplog) -> None:  # type: ignore[no-untyped-def]
    """A target held by a state without a registry entry (YAML) or by the registry is skipped."""
    e = _entry_offline(hass)
    reg = er.async_get(hass)
    a = _old(reg, e, "TEST0001_aux_1_volume", "test_mixer_aux_1_volume")
    b = _old(reg, e, "TEST0001_aux_2_volume", "test_mixer_aux_2_volume")
    hass.states.async_set("number.test_mixer_aux_1_fader", "1")  # e.g. a template number
    reg.async_get_or_create("number", "other", "x", suggested_object_id="test_mixer_aux_2_fader")
    _rename_fader_entity_ids(hass, e)
    assert reg.async_get(a) is not None and reg.async_get(b) is not None
    assert "Kept number.test_mixer_aux_1_volume" in caplog.text


async def test_update_refused_is_logged(hass: HomeAssistant, caplog) -> None:  # type: ignore[no-untyped-def]
    e = _entry_offline(hass)
    reg = er.async_get(hass)
    a = _old(reg, e, "TEST0001_aux_1_volume", "test_mixer_aux_1_volume")
    with patch.object(reg, "async_update_entity", side_effect=ValueError("in use")):
        _rename_fader_entity_ids(hass, e)
    assert reg.async_get(a) is not None
    assert "in use" in caplog.text


async def test_suffixed_id_and_twice(hass: HomeAssistant) -> None:
    e = _entry_offline(hass)
    reg = er.async_get(hass)
    _old(reg, e, "TEST0001_aux_1_volume", "test_mixer_aux_1_volume_2")
    user = _old(reg, e, "TEST0001_aux_2_volume", "sub_volume")  # still ends in _volume
    _rename_fader_entity_ids(hass, e)
    _rename_fader_entity_ids(hass, e)  # a second run changes nothing
    assert reg.async_get("number.test_mixer_aux_1_fader_2") is not None
    assert reg.async_get(user) is None and reg.async_get("number.sub_fader") is not None
    ids = sorted(i.entity_id for i in er.async_entries_for_config_entry(reg, e.entry_id))
    assert ids == ["number.sub_fader", "number.test_mixer_aux_1_fader_2"]


async def test_no_number_entities(hass: HomeAssistant) -> None:
    e = _entry_offline(hass)
    reg = er.async_get(hass)
    sw = reg.async_get_or_create(
        "switch", DOMAIN, "TEST0001_aux_1_volume", config_entry=e, suggested_object_id="x_volume"
    )
    _rename_fader_entity_ids(hass, e)
    assert reg.async_get(sw.entity_id) is not None


def _entry_offline(hass: HomeAssistant) -> MockConfigEntry:
    e = MockConfigEntry(domain=DOMAIN, unique_id="TEST0001", title="Test Mixer", data={})
    e.add_to_hass(hass)
    return e
