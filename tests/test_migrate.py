"""Config entry 1.1 -> 1.2: fader entity IDs move from ..._volume to ..._fader."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from aiostudiolive.testing import FakeMixer
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.presonus_studiolive import _rename_fader_entity_ids
from custom_components.presonus_studiolive.const import CHANNEL_KINDS, DOMAIN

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

    assert e.minor_version == 3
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


async def test_every_fader_id_ends_in_fader(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Inputs, returns, FX, subgroups, DCAs, talkback, buses: all fader IDs end in _fader."""
    reg = er.async_get(hass)
    faders = [
        i
        for i in er.async_entries_for_config_entry(reg, entry.entry_id)
        if i.domain == "number" and i.unique_id.endswith("_volume")
    ]
    kinds = {i.unique_id.split("_")[1] for i in faders}
    # every kind the fake console has (the ID doesn't depend on the kind)
    assert {"line", "talkback", "aux", "main", "filtergroup"} <= kinds
    assert [i.entity_id for i in faders if not i.entity_id.endswith("_fader")] == []


async def test_removed_fader_comes_back_as_fader(hass: HomeAssistant, mixer: FakeMixer) -> None:
    """A fader removed while it was ..._volume (channel type off) returns as ..._fader."""
    reg = er.async_get(hass)
    e = _entry(mixer, version=1, minor_version=3)
    e.add_to_hass(hass)
    old = _old(reg, e, "TEST0001_line_1_volume", "test_mixer_ch_1_volume")
    reg.async_remove(old)  # what turning inputs off did: the registry remembers the old ID
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    new = reg.async_get_entity_id("number", DOMAIN, "TEST0001_line_1_volume")
    assert new == "number.test_mixer_ch_1_fader"
    await hass.config_entries.async_unload(e.entry_id)
    await hass.async_block_till_done()


async def test_migration_from_1_2(hass: HomeAssistant, mixer: FakeMixer) -> None:
    reg = er.async_get(hass)
    e = _entry(mixer, version=1, minor_version=2)
    e.add_to_hass(hass)
    old = _old(reg, e, "TEST0001_line_1_volume", "test_mixer_ch_1_volume")
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    assert e.minor_version == 3
    assert reg.async_get(old) is None
    assert reg.async_get("number.test_mixer_ch_1_fader") is not None
    await hass.config_entries.async_unload(e.entry_id)
    await hass.async_block_till_done()


async def test_stale_entities_pruned(hass: HomeAssistant, mixer: FakeMixer) -> None:
    """Entries no entity of this setup claims are removed; live ones (even disabled) stay."""
    reg = er.async_get(hass)
    e = _entry(mixer, version=1, minor_version=3)
    e.add_to_hass(hass)
    gone_channel = _old(reg, e, "TEST0001_line_99_volume", "test_mixer_ch_99_fader")
    old_scheme = _old(reg, e, "TEST0001_old_style_thing", "test_mixer_old_thing")
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    assert reg.async_get(gone_channel) is None
    assert reg.async_get(old_scheme) is None
    # a disabled-by-default entity of a live channel stays in the registry
    gain = reg.async_get_entity_id("number", DOMAIN, "TEST0001_line_1_preampgain")
    assert gain is not None and reg.async_get(gain).disabled_by is not None
    await hass.config_entries.async_unload(e.entry_id)
    await hass.async_block_till_done()


async def test_deleted_fader_of_other_console_untouched(hass: HomeAssistant) -> None:
    from custom_components.presonus_studiolive import _fix_deleted_fader_ids

    e = _entry_offline(hass)
    reg = er.async_get(hass)
    other = _old(reg, e, "OTHER_line_1_volume", "other_ch_1_volume")
    ours = _old(reg, e, "TEST0001_line_1_volume", "test_mixer_ch_1_volume")
    reg.async_remove(other)
    reg.async_remove(ours)
    _fix_deleted_fader_ids(hass, "TEST0001")
    ids = {k[2]: v.entity_id for k, v in reg.deleted_entities.items()}
    assert ids["OTHER_line_1_volume"] == "number.other_ch_1_volume"
    assert ids["TEST0001_line_1_volume"] == "number.test_mixer_ch_1_fader"


@pytest.mark.parametrize("kind", sorted(CHANNEL_KINDS))
async def test_deleted_fader_fixed_for_every_kind(hass: HomeAssistant, kind: str) -> None:
    from custom_components.presonus_studiolive import _fix_deleted_fader_ids

    e = _entry_offline(hass)
    reg = er.async_get(hass)
    reg.async_remove(_old(reg, e, f"TEST0001_{kind}_1_volume", f"test_mixer_{kind}_1_volume"))
    _fix_deleted_fader_ids(hass, "TEST0001")
    [item] = reg.deleted_entities.values()
    assert item.entity_id == f"number.test_mixer_{kind}_1_fader"


async def test_failed_platform_not_pruned(hass: HomeAssistant, mixer: FakeMixer) -> None:
    """A platform whose setup raised made no entities; its registry entries must stay."""
    reg = er.async_get(hass)
    e = _entry(mixer, version=1, minor_version=3)
    e.add_to_hass(hass)
    live = reg.async_get_or_create(
        "sensor", DOMAIN, "TEST0001_firmware", config_entry=e, suggested_object_id="fw"
    ).entity_id
    gone = reg.async_get_or_create(
        "sensor", DOMAIN, "TEST0001_line_99_meter", config_entry=e, suggested_object_id="m99"
    ).entity_id
    stale_number = _old(reg, e, "TEST0001_line_99_volume", "test_mixer_ch_99_fader")
    with patch(
        "custom_components.presonus_studiolive.sensor.async_setup_entry",
        side_effect=KeyError("firmware"),
    ):
        assert await hass.config_entries.async_setup(e.entry_id)
        await hass.async_block_till_done()
    assert reg.async_get(live) is not None
    assert reg.async_get(gone) is not None
    assert reg.async_get(stale_number) is None  # platforms that did set up still prune
    await hass.config_entries.async_unload(e.entry_id)
    await hass.async_block_till_done()


async def test_user_disabled_entity_kept(hass: HomeAssistant, mixer: FakeMixer) -> None:
    reg = er.async_get(hass)
    e = _entry(mixer, version=1, minor_version=3)
    e.add_to_hass(hass)
    mute = reg.async_get_or_create(
        "switch",
        DOMAIN,
        "TEST0001_line_1_mute",
        config_entry=e,
        suggested_object_id="test_mixer_ch_1_mute",
        disabled_by=er.RegistryEntryDisabler.USER,
    ).entity_id
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    item = reg.async_get(mute)
    assert item is not None and item.disabled_by is er.RegistryEntryDisabler.USER
    await hass.config_entries.async_unload(e.entry_id)
    await hass.async_block_till_done()


async def test_deleted_rewrite_failure_logged(hass: HomeAssistant, caplog) -> None:  # type: ignore[no-untyped-def]
    from custom_components.presonus_studiolive import _fix_deleted_fader_ids

    with patch(
        "custom_components.presonus_studiolive._rewrite_deleted_fader_ids",
        side_effect=AttributeError("deleted_entities"),
    ):
        _fix_deleted_fader_ids(hass, "TEST0001")
    assert "Could not update the IDs of removed faders" in caplog.text
