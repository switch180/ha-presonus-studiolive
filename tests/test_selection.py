"""Entity selection: default categories, more on request, registry cleanup."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from aiostudiolive.testing import FakeMixer
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.presonus_studiolive.const import (
    CONF_DCAS,
    CONF_FX,
    CONF_INPUTS,
    CONF_SEND_ENTITIES,
    CONF_SUBGROUPS,
    DOMAIN,
)


@pytest.fixture
async def default_entry(hass: HomeAssistant, mixer: FakeMixer) -> AsyncIterator[MockConfigEntry]:
    e = MockConfigEntry(
        domain=DOMAIN,
        unique_id="TEST0001",
        title="Test Mixer",
        data={CONF_HOST: "127.0.0.1", CONF_PORT: mixer.port},
    )
    e.add_to_hass(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    yield e
    await hass.config_entries.async_unload(e.entry_id)
    await hass.async_block_till_done()


def _kinds(hass: HomeAssistant, entry: MockConfigEntry) -> set[str]:
    reg = er.async_get(hass)
    kinds = set()
    for e in er.async_entries_for_config_entry(reg, entry.entry_id):
        parts = e.unique_id.split("_")
        if len(parts) > 3 and parts[2].isdigit():
            kinds.add(parts[1])
    return kinds


async def _set_options(hass: HomeAssistant, entry: MockConfigEntry, **options: bool) -> None:
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"channels": options, "meters": {}}
    )
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()


async def test_defaults_main_aux_mute_groups(
    hass: HomeAssistant, default_entry: MockConfigEntry
) -> None:
    assert _kinds(hass, default_entry) == {"main", "aux"}
    assert hass.states.get("media_player.test_mixer_main") is not None
    assert hass.states.get("media_player.test_mixer_aux_7_sub") is not None
    assert hass.states.get("switch.test_mixer_mute_group_1") is not None
    assert hass.states.get("number.test_mixer_ch_1_volume") is None
    assert hass.states.get("select.test_mixer_project") is not None


async def test_add_and_remove_categories(
    hass: HomeAssistant, default_entry: MockConfigEntry
) -> None:
    reg = er.async_get(hass)
    before = {
        e.entity_id: e.unique_id
        for e in er.async_entries_for_config_entry(reg, default_entry.entry_id)
    }
    await _set_options(
        hass,
        default_entry,
        **{CONF_INPUTS: True, CONF_FX: True, CONF_SUBGROUPS: True, CONF_DCAS: True},
    )
    # every channel type the fake console has is created now
    kinds = _kinds(hass, default_entry)
    assert {"line", "main", "aux"} <= kinds <= default_entry.runtime_data.kinds
    assert default_entry.runtime_data.kinds >= {"fxbus", "fxreturn", "sub", "filtergroup"}
    assert hass.states.get("number.test_mixer_ch_1_volume") is not None

    await _set_options(
        hass,
        default_entry,
        **{CONF_INPUTS: True, CONF_SEND_ENTITIES: True, CONF_FX: False, CONF_SUBGROUPS: False},
    )
    kinds = _kinds(hass, default_entry)
    assert "fxbus" not in kinds
    assert "line" in kinds
    assert reg.async_get_entity_id("number", DOMAIN, "TEST0001_line_1_send_aux1") is not None

    await _set_options(
        hass,
        default_entry,
        **dict.fromkeys(
            (CONF_INPUTS, CONF_FX, CONF_SUBGROUPS, CONF_DCAS, CONF_SEND_ENTITIES), False
        ),
    )
    assert _kinds(hass, default_entry) == {"main", "aux"}
    assert reg.async_get_entity_id("number", DOMAIN, "TEST0001_line_1_send_aux1") is None
    after = {
        e.entity_id: e.unique_id
        for e in er.async_entries_for_config_entry(reg, default_entry.entry_id)
    }
    # everything that stayed kept its entity_id and unique_id
    assert after == before
