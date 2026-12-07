"""Solo, mute groups and live meters against the fake console."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path

import pytest
from aiostudiolive import protocol as p
from aiostudiolive.testing import FakeMixer, default_values
from homeassistant.const import MATCH_ALL
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
from pytest_homeassistant_custom_component.typing import WebSocketGenerator

from custom_components.presonus_studiolive.const import DOMAIN
from custom_components.presonus_studiolive.meters import SUBSCRIBERS, WS_SUBSCRIBE
from custom_components.presonus_studiolive.sensor import MeterSensor

FRAMES = [
    bytes.fromhex(line.strip())
    for line in (Path(__file__).parent / "fixtures" / "meters_24r.hex").read_text().splitlines()
    if line.strip()
]
MAIN_L = "sensor.test_mixer_main_meter_l"
AUX5_METER = "sensor.test_mixer_aux_5_monitors_meter"


@pytest.fixture
async def mixer() -> AsyncIterator[FakeMixer]:
    """A console with one named mute group."""
    values = default_values()
    values["mutegroup/mutegroup2username"] = "Drums"
    m = FakeMixer(values)
    await m.start()
    yield m
    await m.stop()


async def _wait(cond, timeout: float = 2.0) -> None:  # type: ignore[no-untyped-def]
    async with asyncio.timeout(timeout):
        while not cond():
            await asyncio.sleep(0.01)


async def _enable(hass: HomeAssistant, entry: MockConfigEntry, *entity_ids: str) -> None:
    reg = er.async_get(hass)
    for eid in entity_ids:
        reg.async_update_entity(eid, disabled_by=None)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()


async def _send_frames(mixer: FakeMixer) -> None:
    await _wait(lambda: bool(mixer.meter_targets))
    for frame in FRAMES:
        mixer.send_datagram(frame)


# ---------------------------------------------------------------------- solo
async def test_solo_entities_only_for_soloable_kinds(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    reg = er.async_get(hass)
    for key in ("line_1_solo", "aux_7_solo"):
        eid = reg.async_get_entity_id("switch", DOMAIN, f"TEST0001_{key}")
        assert eid is not None
        assert reg.async_get(eid).disabled_by is er.RegistryEntryDisabler.INTEGRATION
    assert reg.async_get_entity_id("switch", DOMAIN, "TEST0001_main_1_solo") is None
    assert hass.states.get("binary_sensor.test_mixer_solo_active").state == "off"


async def test_solo_switch_and_solo_active(
    hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer
) -> None:
    solo = "switch.test_mixer_ch_1_solo"
    await _enable(hass, entry, solo)
    assert hass.states.get(solo).state == "off"

    await hass.services.async_call("switch", "turn_on", {"entity_id": solo}, blocking=True)
    await _wait(lambda: mixer.values.get("line/ch1/solo") == 1.0)
    await _wait(lambda: hass.states.get("binary_sensor.test_mixer_solo_active").state == "on")
    assert hass.states.get(solo).state == "on"

    await hass.services.async_call("switch", "turn_off", {"entity_id": solo}, blocking=True)
    await _wait(lambda: hass.states.get("binary_sensor.test_mixer_solo_active").state == "off")
    assert mixer.values["line/ch1/solo"] == 0.0

    # solo from the console
    await mixer.apply("line/ch1/solo", 1.0, exclude=None)
    await _wait(lambda: hass.states.get(solo).state == "on")
    assert hass.states.get("binary_sensor.test_mixer_solo_active").state == "on"


# ---------------------------------------------------------------- mute groups
async def test_mute_group_names(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    reg = er.async_get(hass)
    ids = [
        reg.async_get_entity_id("switch", DOMAIN, f"TEST0001_mutegroup_{n}") for n in range(1, 9)
    ]
    assert all(ids)
    assert hass.states.get(ids[0]).attributes["friendly_name"] == "Test Mixer Mute group 1"
    assert hass.states.get(ids[1]).attributes["friendly_name"] == "Test Mixer Drums"


async def test_mute_group_switch(
    hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer
) -> None:
    eid = "switch.test_mixer_mute_group_1"
    assert hass.states.get(eid).state == "off"
    await hass.services.async_call("switch", "turn_on", {"entity_id": eid}, blocking=True)
    await _wait(lambda: mixer.values.get("mutegroup/mutegroup1") == 1.0)
    assert hass.states.get(eid).state == "on"

    await mixer.apply("mutegroup/mutegroup1", 0.0, exclude=None)
    await _wait(lambda: hass.states.get(eid).state == "off")

    # renamed on the console
    mixer.values["mutegroup/mutegroup1username"] = "Band"
    await mixer.broadcast("PS", p.encode_ps("mutegroup/mutegroup1username", "Band"))
    await _wait(lambda: hass.states.get(eid).attributes["friendly_name"] == "Test Mixer Band")


# -------------------------------------------------------------------- meters
async def test_meters_stream_over_websocket(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    mixer: FakeMixer,
    hass_ws_client: WebSocketGenerator,
) -> None:
    changes: list[str] = []
    hass.bus.async_listen("state_changed", lambda ev: changes.append(ev.data["entity_id"]))
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {"type": WS_SUBSCRIBE, "entry_id": entry.entry_id, "paths": ["main/ch1/L", "aux/ch5"]}
    )
    msg = await client.receive_json()
    assert msg["success"], msg
    sub_id = msg["id"]

    await _send_frames(mixer)
    async with asyncio.timeout(2):
        msg = await client.receive_json()
    assert msg["id"] == sub_id
    assert msg["type"] == "event"
    levels = msg["event"]
    assert set(levels) <= {"main/ch1/L", "aux/ch5"}
    level, peak = levels["main/ch1/L"]
    assert -60 < level <= peak <= 0
    await hass.async_block_till_done()
    assert changes == []  # meters are never entity states

    await client.send_json_auto_id({"type": "unsubscribe_events", "subscription": sub_id})
    msg = await client.receive_json()
    assert msg["success"]
    await hass.async_block_till_done()
    assert entry.entry_id not in hass.data[SUBSCRIBERS]


async def test_meters_subscribe_by_entity_id(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    mixer: FakeMixer,
    hass_ws_client: WebSocketGenerator,
) -> None:
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {"type": WS_SUBSCRIBE, "entity_id": "media_player.test_mixer_aux_7_sub"}
    )
    msg = await client.receive_json()
    assert msg["success"], msg
    await _send_frames(mixer)
    async with asyncio.timeout(2):
        msg = await client.receive_json()
    assert "line/ch1" in msg["event"]
    assert "main/ch1/R" in msg["event"]


async def test_meters_subscribe_unknown_target(
    hass: HomeAssistant, entry: MockConfigEntry, hass_ws_client: WebSocketGenerator
) -> None:
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": WS_SUBSCRIBE, "entry_id": "nope"})
    msg = await client.receive_json()
    assert not msg["success"]
    assert msg["error"]["code"] == "not_found"
    await client.send_json_auto_id({"type": WS_SUBSCRIBE, "entity_id": "light.kitchen"})
    msg = await client.receive_json()
    assert not msg["success"]
    await client.send_json_auto_id({"type": WS_SUBSCRIBE})
    msg = await client.receive_json()
    assert not msg["success"]
    await client.send_json_auto_id({"type": WS_SUBSCRIBE, "entry_id": ""})
    msg = await client.receive_json()
    assert not msg["success"]


async def test_meter_sensors_disabled_by_default(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    reg = er.async_get(hass)
    for eid in (
        MAIN_L,
        "sensor.test_mixer_main_meter_r",
        AUX5_METER,
        "sensor.test_mixer_ch_1_meter",
    ):
        ent = reg.async_get(eid)
        assert ent is not None, eid
        assert ent.disabled_by is er.RegistryEntryDisabler.INTEGRATION
        assert ent.entity_category == "diagnostic"
        assert hass.states.get(eid) is None


async def test_meter_sensors_update_at_most_once_a_second(
    hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer
) -> None:
    await _enable(hass, entry, MAIN_L, AUX5_METER)
    meters = entry.runtime_data.meters
    st = hass.states.get(MAIN_L)
    assert st is not None
    assert "state_class" not in st.attributes
    assert st.attributes["unit_of_measurement"] == "dB"
    assert MeterSensor._unrecorded_attributes == frozenset({MATCH_ALL})
    if st.state_info is not None:
        assert MATCH_ALL in st.state_info["unrecorded_attributes"]

    writes: list[str] = []
    hass.bus.async_listen(
        "state_changed",
        lambda ev: writes.append(ev.data["entity_id"]) if ev.data["entity_id"] == MAIN_L else None,
    )
    for _ in range(5):  # many frames inside one window
        await _send_frames(mixer)
    await _wait(lambda: meters.tracker.peak_dbfs("main/ch1/L") is not None)
    await hass.async_block_till_done()
    assert writes == []  # nothing written before the 1 s sample

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=1.1))
    await hass.async_block_till_done()
    assert float(hass.states.get(MAIN_L).state) == pytest.approx(-40.7, abs=0.1)
    assert float(hass.states.get(AUX5_METER).state) == pytest.approx(-59.4, abs=0.1)
    assert len(writes) == 1


async def test_unload_stops_meters(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    mixer: FakeMixer,
    hass_ws_client: WebSocketGenerator,
) -> None:
    hub = entry.runtime_data
    assert hub.meters.running
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": WS_SUBSCRIBE, "entry_id": entry.entry_id})
    assert (await client.receive_json())["success"]

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert not hub.meters.running
    assert hub.client._meter_transport is None

    mixer.send_datagram(FRAMES[0])
    with pytest.raises(TimeoutError):
        async with asyncio.timeout(0.3):
            await client.receive_json()
