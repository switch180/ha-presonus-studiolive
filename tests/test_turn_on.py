"""Media player off/on: off = muted or fader at -inf; turn_on unmutes and restores a level."""

from __future__ import annotations

import asyncio

import pytest
import voluptuous as vol
from aiostudiolive import db_to_position
from aiostudiolive.testing import FakeMixer
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.presonus_studiolive import CONFIG_SCHEMA
from custom_components.presonus_studiolive.const import CONF_MAX_DB, DOMAIN, YAML_SETTINGS

AUX7 = "media_player.test_mixer_aux_7_sub"


async def _wait(cond, timeout: float = 3.0) -> None:  # type: ignore[no-untyped-def]
    async with asyncio.timeout(timeout):
        while not cond():
            await asyncio.sleep(0.01)


@pytest.fixture(autouse=True)
def short_hold(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("custom_components.presonus_studiolive.hub.LEVEL_HOLD_SECONDS", 0.3)


async def _turn_on(hass: HomeAssistant) -> None:
    await hass.services.async_call("media_player", "turn_on", {"entity_id": AUX7}, blocking=True)
    await asyncio.sleep(0.1)


async def test_fader_at_minus_inf_is_off(
    hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer
) -> None:
    assert hass.states.get(AUX7).state == "playing"
    await mixer.apply("aux/ch7/volume", 0.0, exclude=None)
    await _wait(lambda: hass.states.get(AUX7).state == "off")
    await mixer.apply("aux/ch7/volume", 0.3, exclude=None)
    await _wait(lambda: hass.states.get(AUX7).state == "playing")


async def test_turn_on_muted_at_normal_level(
    hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer
) -> None:
    await mixer.apply("aux/ch7/volume", 0.4, exclude=None)
    await mixer.apply("aux/ch7/mute", 1.0, exclude=None)
    await _wait(lambda: hass.states.get(AUX7).state == "off")
    await _turn_on(hass)
    assert mixer.values["aux/ch7/mute"] == 0.0
    assert mixer.values["aux/ch7/volume"] == pytest.approx(0.4)  # fader untouched


async def test_turn_on_restores_previous_level(
    hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer
) -> None:
    await mixer.apply("aux/ch7/volume", 0.35, exclude=None)
    await _wait(
        lambda: hass.states.get(AUX7).attributes["fader_position"] == pytest.approx(0.35, abs=1e-3)
    )
    await asyncio.sleep(0.4)  # held long enough to count
    await mixer.apply("aux/ch7/volume", 0.0, exclude=None)
    await _wait(lambda: hass.states.get(AUX7).state == "off")
    await _turn_on(hass)
    await _wait(lambda: mixer.values["aux/ch7/volume"] == pytest.approx(0.35, abs=1e-3))


async def test_turn_on_without_previous_level_uses_default(
    hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer
) -> None:
    hub = entry.runtime_data
    await mixer.apply("aux/ch7/volume", 0.0, exclude=None)
    await _wait(lambda: hass.states.get(AUX7).state == "off")
    hub._last_level.clear()  # nothing known
    await _turn_on(hass)
    await _wait(
        lambda: mixer.values["aux/ch7/volume"] == pytest.approx(db_to_position(-40), abs=1e-3)
    )


def test_yaml_schema() -> None:
    assert CONFIG_SCHEMA({}) == {}  # no block
    cfg = CONFIG_SCHEMA({DOMAIN: {"turn_on_default_db": -30}, "other": {}})
    assert cfg[DOMAIN]["turn_on_default_db"] == -30.0
    assert CONFIG_SCHEMA({DOMAIN: {}})[DOMAIN]["turn_on_default_db"] == -40.0
    with pytest.raises(vol.Invalid):
        CONFIG_SCHEMA({DOMAIN: {"turn_on_default_db": 20}})


async def test_yaml_default_applied_and_clamped(hass: HomeAssistant, mixer: FakeMixer) -> None:
    from homeassistant.const import CONF_HOST, CONF_PORT

    assert await async_setup_component(hass, DOMAIN, {DOMAIN: {"turn_on_default_db": 5}})
    assert hass.data[YAML_SETTINGS]["turn_on_default_db"] == 5.0
    e = MockConfigEntry(
        domain=DOMAIN,
        unique_id="TEST0001",
        title="Test Mixer",
        data={CONF_HOST: "127.0.0.1", CONF_PORT: mixer.port},
        options={CONF_MAX_DB: -6.0},
    )
    e.add_to_hass(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    await mixer.apply("aux/ch7/volume", 0.0, exclude=None)
    await _wait(lambda: hass.states.get(AUX7).state == "off")
    e.runtime_data._last_level.clear()
    await _turn_on(hass)
    # +5 dB from YAML, clamped to the -6 dB cap
    await _wait(
        lambda: mixer.values["aux/ch7/volume"] == pytest.approx(db_to_position(-6), abs=1e-3)
    )
    await hass.config_entries.async_unload(e.entry_id)
    await hass.async_block_till_done()


async def test_yaml_default_without_block(hass: HomeAssistant) -> None:
    assert await async_setup_component(hass, DOMAIN, {})
    assert hass.data[YAML_SETTINGS]["turn_on_default_db"] == -40.0


async def test_turn_on_after_ramp_restores_level_before_it(
    hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer
) -> None:
    """A fade or drag down to -inf passes -60, -80 dB...; turn_on restores the start."""
    await mixer.apply("aux/ch7/volume", 0.4, exclude=None)
    await _wait(
        lambda: hass.states.get(AUX7).attributes["fader_position"] == pytest.approx(0.4, abs=1e-3)
    )
    await asyncio.sleep(0.4)
    for pos in (0.3, 0.2, 0.1, 0.05, 0.02, 0.0):  # quicker than the hold time
        await mixer.apply("aux/ch7/volume", pos, exclude=None)
        await asyncio.sleep(0.03)
    await _wait(lambda: hass.states.get(AUX7).state == "off")
    await asyncio.sleep(0.4)  # resting at -inf doesn't count either
    await _turn_on(hass)
    await _wait(lambda: mixer.values["aux/ch7/volume"] == pytest.approx(0.4, abs=1e-3))
