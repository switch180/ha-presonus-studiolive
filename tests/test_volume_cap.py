"""Max level at 100%: media player volume is scaled to a cap; card and dB faders are not."""

from __future__ import annotations

import asyncio

import pytest
from aiostudiolive.testing import FakeMixer
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.typing import WebSocketGenerator

from custom_components.presonus_studiolive.const import CONF_MAX_DB, DOMAIN

AUX7 = "media_player.test_mixer_aux_7_sub"
POS_0DB = 0.7466
POS_M10 = 0.492


async def _wait(cond, timeout: float = 3.0) -> None:  # type: ignore[no-untyped-def]
    async with asyncio.timeout(timeout):
        while not cond():
            await asyncio.sleep(0.01)


async def _set_cap(hass: HomeAssistant, entry: MockConfigEntry, max_db: float) -> None:
    hass.config_entries.async_update_entry(entry, options={CONF_MAX_DB: max_db})
    await hass.async_block_till_done()
    await _wait(lambda: hass.states.get(AUX7).attributes.get("max_db") == max_db)


async def test_default_cap_is_unity(
    hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer
) -> None:
    await mixer.apply("aux/ch7/volume", POS_0DB, exclude=None)
    await _wait(lambda: hass.states.get(AUX7).attributes["volume_level"] == pytest.approx(1.0))
    await mixer.apply("aux/ch7/volume", 1.0, exclude=None)  # +10 dB set at the console
    await _wait(lambda: hass.states.get(AUX7).attributes["fader_position"] == 1.0)
    assert hass.states.get(AUX7).attributes["volume_level"] == 1.0

    await hass.services.async_call(
        "media_player", "volume_set", {"entity_id": AUX7, "volume_level": 1.0}, blocking=True
    )
    await _wait(lambda: abs(mixer.values["aux/ch7/volume"] - POS_0DB) < 1e-3)
    await hass.services.async_call(
        "media_player",
        "volume_set",
        {"entity_id": AUX7, "volume_level": POS_M10 / POS_0DB},
        blocking=True,
    )
    await _wait(lambda: abs(mixer.values["aux/ch7/volume"] - POS_M10) < 1e-3)


async def test_volume_up_stops_at_cap(
    hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer
) -> None:
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.test_mixer_aux_7_sub_volume", "value": -0.5},
        blocking=True,
    )
    for _ in range(3):
        await hass.services.async_call(
            "media_player", "volume_up", {"entity_id": AUX7}, blocking=True
        )
    await asyncio.sleep(0.1)
    assert abs(mixer.values["aux/ch7/volume"] - POS_0DB) < 2e-3
    # above the cap (set elsewhere), volume up leaves it alone; volume down works
    await mixer.apply("aux/ch7/volume", 1.0, exclude=None)
    await _wait(lambda: hass.states.get(AUX7).attributes["fader_position"] == 1.0)
    await hass.services.async_call("media_player", "volume_up", {"entity_id": AUX7}, blocking=True)
    assert mixer.values["aux/ch7/volume"] == 1.0
    await hass.services.async_call(
        "media_player", "volume_down", {"entity_id": AUX7}, blocking=True
    )
    await _wait(lambda: mixer.values["aux/ch7/volume"] < 1.0)


async def test_fade_honours_cap_but_number_does_not(
    hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer
) -> None:
    await hass.services.async_call(
        DOMAIN,
        "fade",
        {"entity_id": AUX7, "volume_db": 10, "duration": 0.1, "wait": True},
        blocking=True,
    )
    assert abs(mixer.values["aux/ch7/volume"] - POS_0DB) < 2e-3
    await hass.services.async_call(
        DOMAIN,
        "fade",
        {
            "entity_id": "number.test_mixer_aux_7_sub_volume",
            "volume_db": 10,
            "duration": 0.1,
            "wait": True,
        },
        blocking=True,
    )
    assert mixer.values["aux/ch7/volume"] == pytest.approx(1.0)
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.test_mixer_aux_7_sub_volume", "value": 6},
        blocking=True,
    )
    await _wait(lambda: hass.states.get("number.test_mixer_aux_7_sub_volume").state == "6.0")


async def test_card_fader_reaches_full_range(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    mixer: FakeMixer,
    hass_ws_client: WebSocketGenerator,
) -> None:
    ws = await hass_ws_client(hass)
    await ws.send_json_auto_id({"type": f"{DOMAIN}/set_fader", "entity_id": AUX7, "position": 1.0})
    assert (await ws.receive_json())["success"]
    await _wait(lambda: mixer.values["aux/ch7/volume"] == 1.0)
    await ws.send_json_auto_id(
        {
            "type": f"{DOMAIN}/set_fader",
            "entity_id": "binary_sensor.test_mixer_connection",
            "position": 0.5,
        }
    )
    msg = await ws.receive_json()
    assert not msg["success"]
    assert msg["error"]["code"] == "not_found"


async def test_cap_plus_10_is_raw_position(
    hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer
) -> None:
    await _set_cap(hass, entry, 10.0)
    await mixer.apply("aux/ch7/volume", POS_M10, exclude=None)
    await _wait(
        lambda: hass.states.get(AUX7).attributes["volume_level"] == pytest.approx(POS_M10, abs=1e-3)
    )
    await hass.services.async_call(
        "media_player", "volume_set", {"entity_id": AUX7, "volume_level": 1.0}, blocking=True
    )
    await _wait(lambda: mixer.values["aux/ch7/volume"] == 1.0)


async def test_card_fader_needs_control_permission(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    mixer: FakeMixer,
    hass_ws_client: WebSocketGenerator,
    hass_read_only_access_token: str,
) -> None:
    ws = await hass_ws_client(hass, hass_read_only_access_token)
    await ws.send_json_auto_id({"type": f"{DOMAIN}/set_fader", "entity_id": AUX7, "position": 1.0})
    msg = await ws.receive_json()
    assert not msg["success"]
    assert msg["error"]["code"] == "unauthorized"
