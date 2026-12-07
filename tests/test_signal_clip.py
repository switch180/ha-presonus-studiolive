"""Signal and clip binary sensors: rare state changes from the 1 s meter windows."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.presonus_studiolive.binary_sensor import (
    ClipSensor,
    MeterSensorConfig,
    SignalSensor,
)
from custom_components.presonus_studiolive.const import CONF_SIGNAL_SENSORS, DOMAIN

CFG = MeterSensorConfig(signal_dbfs=-50, on_delay=3, off_hold=60, clip_dbfs=-0.5, clip_hold=30)


def _sensor(cls, entry: MockConfigEntry):  # type: ignore[no-untyped-def]
    from custom_components.presonus_studiolive.hub import Channel

    return cls(entry.runtime_data, Channel("aux", 7), CFG)


async def test_signal_on_delay_and_off_hold(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    s = _sensor(SignalSensor, entry)

    def step(peak: float | None, t: float) -> bool:
        s._on = s._evaluate(peak, t)
        return s._on

    assert step(-70, 0) is False
    assert step(-30, 1) is False  # first second above
    assert step(-30, 2) is False
    assert step(-30, 3) is True  # 3 s of signal
    assert step(-80, 4) is True  # held
    assert step(-80, 62) is True
    assert step(-80, 64) is False  # 60 s after the last audio
    assert step(None, 65) is False


async def test_clip_latches(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    c = _sensor(ClipSensor, entry)
    assert c._evaluate(-6, 0) is False
    assert c._evaluate(0.0, 1) is True
    assert c._evaluate(-20, 20) is True
    assert c._evaluate(-20, 32) is False


async def test_sensors_only_with_option(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    assert hass.states.get("binary_sensor.test_mixer_aux_5_6_monitors_signal") is None
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, CONF_SIGNAL_SENSORS: True}
    )
    await hass.async_block_till_done()
    sig = hass.states.get("binary_sensor.test_mixer_aux_5_6_monitors_signal")
    clip = hass.states.get("binary_sensor.test_mixer_aux_7_sub_clip")
    assert sig is not None and clip is not None
    assert sig.attributes["device_class"] == "sound"
    assert clip.attributes["device_class"] == "problem"
    assert sig.attributes["friendly_name"] == "Monitors Signal"
    assert hass.states.get("binary_sensor.test_mixer_aux_6_monitors_signal") is None
    # turning the option off removes them from the registry
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, CONF_SIGNAL_SENSORS: False}
    )
    await hass.async_block_till_done()
    reg = er.async_get(hass)
    assert reg.async_get("binary_sensor.test_mixer_aux_5_6_monitors_signal") is None
    assert reg.async_get_entity_id("binary_sensor", DOMAIN, "TEST0001_aux_7_clip") is None
