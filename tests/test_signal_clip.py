"""Signal/clip detector, its binary sensors, and the media player's playing/idle state."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.presonus_studiolive.const import CONF_SIGNAL_SENSORS, DOMAIN
from custom_components.presonus_studiolive.signal import BusDetector, DetectorConfig

CFG = DetectorConfig(signal_dbfs=-50, on_delay=3, off_hold=60, clip_dbfs=-0.5, clip_hold=30)
AUX7 = "media_player.test_mixer_aux_7_sub"


def test_defaults() -> None:
    d = DetectorConfig()
    assert (d.signal_dbfs, d.on_delay, d.off_hold) == (-50.0, 1, 30)
    assert DetectorConfig.from_options({}) is None
    assert DetectorConfig.from_options({CONF_SIGNAL_SENSORS: True}) == d


def test_signal_on_delay_and_off_hold() -> None:
    det = BusDetector(CFG)
    seq = [(-70, 0, False), (-30, 1, False), (-30, 2, False), (-30, 3, True), (-80, 4, True)]
    seq += [(-80, 62, True), (-80, 64, False), (None, 65, False)]
    for peak, t, expected in seq:
        det.update(peak, t)
        assert det.signal is expected, (peak, t)


def test_one_second_on_delay_is_immediate() -> None:
    det = BusDetector(DetectorConfig())
    assert det.update(-40, 0) is True
    assert det.signal


def test_clip_latches() -> None:
    det = BusDetector(CFG)
    det.update(-6, 0)
    assert not det.clip
    det.update(0.0, 1)
    assert det.clip
    det.update(-20, 20)
    assert det.clip
    det.update(-20, 32)
    assert not det.clip


async def _enable(hass: HomeAssistant, entry: MockConfigEntry, on: bool) -> None:
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, CONF_SIGNAL_SENSORS: on}
    )
    await hass.async_block_till_done()


async def test_sensors_and_player_share_the_detector(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    assert hass.states.get("binary_sensor.test_mixer_aux_5_6_monitors_signal") is None
    # signal sensing off: an unmuted bus is playing
    assert hass.states.get(AUX7).state == "playing"
    await _enable(hass, entry, True)
    sig = hass.states.get("binary_sensor.test_mixer_aux_7_sub_signal")
    clip = hass.states.get("binary_sensor.test_mixer_aux_7_sub_clip")
    assert sig is not None and clip is not None
    assert sig.attributes["device_class"] == "sound"
    assert clip.attributes["device_class"] == "problem"
    assert (
        hass.states.get("binary_sensor.test_mixer_aux_5_6_monitors_signal").attributes[
            "friendly_name"
        ]
        == "Monitors Signal"
    )
    assert hass.states.get("binary_sensor.test_mixer_aux_6_monitors_signal") is None
    # silent: signal off and the player idle
    assert sig.state == "off"
    assert hass.states.get(AUX7).state == "idle"
    # audio: both follow the same detector
    hub = entry.runtime_data
    from custom_components.presonus_studiolive.hub import Channel

    det = hub.detector(Channel("aux", 7))
    assert det is not None
    hub.meters.window = {"aux/ch7": -20.0}
    hub._sample_detectors()
    await hass.async_block_till_done()
    import asyncio

    await asyncio.sleep(0.1)
    assert hass.states.get("binary_sensor.test_mixer_aux_7_sub_signal").state == "on"
    assert hass.states.get(AUX7).state == "playing"
    # turning the option off removes the sensors from the registry
    await _enable(hass, entry, False)
    reg = er.async_get(hass)
    assert reg.async_get_entity_id("binary_sensor", DOMAIN, "TEST0001_aux_7_clip") is None
    assert hass.states.get(AUX7).state == "playing"
