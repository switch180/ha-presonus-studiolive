"""Entity behaviour against the fake console."""

from __future__ import annotations

import asyncio

import pytest
from aiostudiolive.testing import FakeMixer
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

from custom_components.presonus_studiolive.diagnostics import (
    async_get_config_entry_diagnostics,
)

AUX56 = "media_player.test_mixer_aux_5_6_monitors"
AUX7 = "media_player.test_mixer_aux_7_sub"


async def _wait(cond, timeout: float = 2.0) -> None:  # type: ignore[no-untyped-def]
    async with asyncio.timeout(timeout):
        while not cond():
            await asyncio.sleep(0.01)


async def test_entities_created(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    assert hass.states.get(AUX56) is not None
    assert hass.states.get(AUX7) is not None
    # linked partner has no separate media player
    assert hass.states.get("media_player.test_mixer_aux_6_monitors") is None
    st = hass.states.get(AUX56)
    assert st.attributes["linked_with"] == "aux/ch6"
    assert st.attributes["fader_position"] == pytest.approx(0.5)
    assert st.attributes["volume_level"] == pytest.approx(0.5 / 0.7466, abs=1e-3)
    assert st.attributes["max_db"] == 0.0
    assert hass.states.get("switch.test_mixer_aux_7_sub_mute").state == "off"
    assert hass.states.get("number.test_mixer_main_volume").state == "0.0"
    assert hass.states.get("binary_sensor.test_mixer_connection").state == "on"
    reg = er.async_get(hass)
    solo = reg.async_get("switch.test_mixer_aux_7_sub_solo")
    assert solo is not None and solo.disabled_by is not None


async def test_mute_and_volume_step(
    hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer
) -> None:
    await hass.services.async_call(
        "media_player", "volume_mute", {"entity_id": AUX56, "is_volume_muted": True}, blocking=True
    )
    await _wait(lambda: mixer.values["aux/ch6/mute"] == 1.0)
    await _wait(lambda: hass.states.get("switch.test_mixer_aux_6_monitors_mute").state == "on")
    assert hass.states.get(AUX56).attributes["is_volume_muted"] is True

    before = hass.states.get(AUX7).attributes["volume_db"]
    await hass.services.async_call("media_player", "volume_up", {"entity_id": AUX7}, blocking=True)
    await _wait(
        lambda: hass.states.get(AUX7).attributes["volume_db"] == pytest.approx(before + 1, abs=0.15)
    )
    await hass.services.async_call(
        "media_player", "volume_down", {"entity_id": AUX7}, blocking=True
    )
    await _wait(
        lambda: hass.states.get(AUX7).attributes["volume_db"] == pytest.approx(before, abs=0.15)
    )


async def test_console_change_pushes_state(
    hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer
) -> None:
    await mixer.apply("aux/ch7/mute", 1.0, exclude=None)
    await _wait(lambda: hass.states.get("switch.test_mixer_aux_7_sub_mute").state == "on")
    await mixer.apply("aux/ch7/volume", 0.7466, exclude=None)
    await _wait(lambda: hass.states.get(AUX7).attributes["volume_db"] == pytest.approx(0, abs=0.1))


async def test_number_sets_db(
    hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer
) -> None:
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.test_mixer_aux_7_sub_volume", "value": -10},
        blocking=True,
    )
    await _wait(lambda: abs(mixer.values["aux/ch7/volume"] - 0.492) < 1e-3)


async def test_fade_service(hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer) -> None:
    await hass.services.async_call(
        "presonus_studiolive",
        "fade",
        {"entity_id": AUX7, "volume_db": 0, "duration": 0.2},
        blocking=True,
    )
    await _wait(lambda: abs(mixer.values["aux/ch7/volume"] - 0.7466) < 2e-3)


async def test_unavailable_on_disconnect(
    hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer
) -> None:
    mixer.silent = True
    await mixer.drop_clients()
    await _wait(lambda: hass.states.get(AUX7).state == "unavailable")
    assert hass.states.get("binary_sensor.test_mixer_connection").state == "off"


async def test_diagnostics_redacts(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    diag = await async_get_config_entry_diagnostics(hass, entry)
    text = repr(diag)
    assert "99999" not in text
    assert "TEST0001" not in text
    assert "127.0.0.1" not in text


async def test_card_served(
    hass: HomeAssistant, entry: MockConfigEntry, hass_client: ClientSessionGenerator
) -> None:
    client = await hass_client()
    resp = await client.get("/presonus_studiolive/studiolive-mixer-card.js")
    assert resp.status == 200
    assert "studiolive-mixer-card" in await resp.text()


async def test_scene_select(hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer) -> None:
    st = hass.states.get("select.test_mixer_scene")
    assert st is not None
    assert st.attributes["options"] == ["Scene 1"]
    assert st.state == "Scene 1"
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.test_mixer_scene", "option": "Scene 1"},
        blocking=True,
    )
    await _wait(lambda: any(p.code == "JM" and b"scene1.scn" in p.payload for p in mixer.received))


async def test_rapid_updates_are_coalesced(
    hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer
) -> None:
    writes: list[str] = []
    hass.bus.async_listen(
        "state_changed",
        lambda ev: writes.append(ev.data["entity_id"]) if ev.data["entity_id"] == AUX7 else None,
    )
    for i in range(30):  # a fast fader drag from the console
        await mixer.apply("aux/ch7/volume", 0.3 + i * 0.01, exclude=None)
    await _wait(
        lambda: hass.states.get(AUX7).attributes["fader_position"] == pytest.approx(0.59, abs=1e-3)
    )
    await hass.async_block_till_done()
    assert len(writes) < 10


async def test_serial_mismatch_refused(hass: HomeAssistant, mixer: FakeMixer) -> None:
    from homeassistant.config_entries import ConfigEntryState
    from homeassistant.const import CONF_HOST, CONF_PORT

    e = MockConfigEntry(
        domain="presonus_studiolive",
        unique_id="SOMEONE_ELSE",
        data={CONF_HOST: "127.0.0.1", CONF_PORT: mixer.port},
    )
    e.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(e.entry_id)
    assert e.state is ConfigEntryState.SETUP_ERROR


async def test_setup_retry_leaves_no_client(hass: HomeAssistant) -> None:
    from homeassistant.config_entries import ConfigEntryState
    from homeassistant.const import CONF_HOST, CONF_PORT

    e = MockConfigEntry(
        domain="presonus_studiolive", unique_id="X", data={CONF_HOST: "127.0.0.1", CONF_PORT: 1}
    )
    e.add_to_hass(hass)
    await hass.config_entries.async_setup(e.entry_id)
    assert e.state is ConfigEntryState.SETUP_RETRY
    await hass.config_entries.async_unload(e.entry_id)


async def test_fade_replaced_by_new_fade(
    hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer
) -> None:
    first = hass.async_create_task(
        hass.services.async_call(
            "presonus_studiolive",
            "fade",
            {"entity_id": AUX7, "volume_db": 10, "duration": 3},
            blocking=True,
        )
    )
    await asyncio.sleep(0.2)
    await hass.services.async_call(
        "presonus_studiolive",
        "fade",
        {"entity_id": AUX7, "volume_db": -40, "duration": 0.1},
        blocking=True,
    )
    await first
    await asyncio.sleep(0.3)
    assert abs(mixer.values["aux/ch7/volume"] - 0.146) < 2e-3


def test_translations_match_strings() -> None:
    import json
    from pathlib import Path

    base = Path(__file__).parent.parent / "custom_components" / "presonus_studiolive"
    strings = json.loads((base / "strings.json").read_text(encoding="utf-8"))
    en = json.loads((base / "translations" / "en.json").read_text(encoding="utf-8"))
    assert strings == en
