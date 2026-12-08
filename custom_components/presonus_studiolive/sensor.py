"""Sensors: loaded project and scene, and optional low-rate meter sensors."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from aiostudiolive import StudioLiveError
from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import MATCH_ALL, PERCENTAGE, EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_time_interval

from . import StudioLiveConfigEntry
from .const import INPUT_KINDS
from .entity import ChannelEntity, StudioLiveEntity, pin_entity_ids
from .hub import Channel, StudioLiveHub

PING_INTERVAL = timedelta(minutes=1)

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: StudioLiveConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    hub = entry.runtime_data
    entities: list[SensorEntity] = [
        PathSensor(hub, "loaded_project", "Loaded project", "presets/loaded_project_name"),
        PathSensor(hub, "loaded_scene", "Loaded scene", "presets/loaded_scene_name"),
        OfflineSince(hub, "offline_since", []),
        Firmware(hub, "firmware", []),
        RoundTrip(hub, "round_trip", []),
    ]
    # read-only console values, only where the console reports them
    if hub.client.get(MONITOR_PATH) is not None:
        entities.append(MonitorLevel(hub, "monitor_level", [MONITOR_PATH]))
    if hub.client.get(RECORDER_STATUS) is not None:
        entities.append(Recorder(hub, "recorder", RECORDER_PATHS))
    entities += [Pan(hub, ch) for ch in hub.all_channels() if ch.kind in INPUT_KINDS]
    if hub.sends:
        pairs = [
            aux
            for aux in hub.channels("aux")
            if aux.number % 2 and hub.linked_partner(aux) is not None
        ]
        entities += [SendPan(hub, ch, aux) for ch in hub.channels("line") for aux in pairs]
    if hub.meters is not None:
        main = Channel("main", 1)
        entities += [MeterSensor(hub, main, side) for side in ("L", "R")]
        entities += [MeterSensor(hub, ch) for ch in hub.channels("aux")]
        entities += [MeterSensor(hub, ch) for ch in hub.channels("line")]
    async_add_entities(pin_entity_ids("sensor", entities))
    entry.runtime_data.platforms_ready.add("sensor")


class PathSensor(StudioLiveEntity, SensorEntity):
    def __init__(self, hub: StudioLiveHub, key: str, name: str, path: str) -> None:
        super().__init__(hub, key, [path])
        self._attr_translation_key = key
        self._legacy_name = name
        self._path = path

    @property
    def native_value(self) -> str | None:
        v = self.hub.client.get(self._path)
        return str(v) if v not in (None, "") else None


class OfflineSince(StudioLiveEntity, SensorEntity):
    """When the console went offline; unknown while it is connected. Always available."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "offline_since"
    _legacy_name = "Offline since"

    @property
    def available(self) -> bool:
        return True

    @property
    def native_value(self) -> datetime | None:
        return None if self.hub.client.connected else self.hub.offline_since


class MeterSensor(ChannelEntity, SensorEntity):
    """Peak level of one channel over the last second, in dBFS.

    Disabled by default, updated at most once a second, no state_class (no long-term
    statistics) and no recorded attributes. Live meters go to the card over the websocket.
    """

    _attr_entity_registry_enabled_default = False
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_native_unit_of_measurement = "dB"
    _attr_suggested_display_precision = 1
    _attr_translation_key = "meter"
    _unrecorded_attributes = frozenset({MATCH_ALL})

    def __init__(self, hub: StudioLiveHub, channel: Channel, side: str | None = None) -> None:
        self._side = side
        self._what = f"meter {side}" if side else "meter"
        suffix = f"meter_{side.lower()}" if side else "meter"
        super().__init__(hub, channel, suffix, [])
        self._meter_path = f"{channel.path}/{side}" if side else channel.path
        self._value: float | None = None

    @property
    def available(self) -> bool:
        return super().available and self.hub.meters is not None and self.hub.meters.running

    @property
    def native_value(self) -> float | None:
        return self._value

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if self.hub.meters is not None:
            self.async_on_remove(self.hub.meters.listen_sensor(self._sampled))

    @callback
    def _sampled(self) -> None:
        assert self.hub.meters is not None
        value = self.hub.meters.window_peak(self._meter_path)
        value = None if value is None else round(value, 1)
        if value != self._value:
            self._value = value
            self.async_write_ha_state()


MONITOR_PATH = "mastersection/mon_level"
RECORDER_STATUS = "sdrecorder/status"
# Status, record and the warnings only: the record/remaining times change every second
# while recording and are read when one of these changes, so the state isn't rewritten
# once a second.
RECORDER_PATHS = [
    RECORDER_STATUS,
    "sdrecorder/transport/record",
    "sdrecorder/transport/diskSpaceWarning",
    "sdrecorder/transport/fileSizeWarning",
    "sdrecorder/transport/performanceWarning",
    "sdrecorder/transport/record_error",
]


class Firmware(StudioLiveEntity, SensorEntity):
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "firmware"
    _legacy_name = "Firmware"

    @property
    def native_value(self) -> str | None:
        return self.hub.client.firmware

    @property
    def extra_state_attributes(self) -> dict[str, object]:
        return {"date": self.hub.client.firmware_date}


class RoundTrip(StudioLiveEntity, SensorEntity):
    """Request/response time to the console, measured once a minute while enabled."""

    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.MILLISECONDS
    _attr_suggested_display_precision = 0
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_enabled_default = False
    _attr_translation_key = "round_trip"
    _legacy_name = "Round trip"

    _rtt_ms: float | None = None

    @property
    def native_value(self) -> float | None:
        return self._rtt_ms

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_track_time_interval(
                self.hass, self._schedule_ping, PING_INTERVAL, name="StudioLive ping"
            )
        )
        self._schedule_ping()

    @callback
    def _schedule_ping(self, _now: Any = None) -> None:
        assert self.platform.config_entry is not None
        self.platform.config_entry.async_create_background_task(
            self.hass, self._ping(), "StudioLive ping"
        )

    async def _ping(self) -> None:
        """Measure once; unknown after a failed ping, not the last good value."""
        if not self.hub.client.connected:
            return
        try:
            rtt = await self.hub.client.ping()
        except StudioLiveError, TimeoutError, OSError:
            self._rtt_ms = None
        else:
            self._rtt_ms = round(rtt * 1000, 1)
        self.async_write_ha_state()


class MonitorLevel(StudioLiveEntity, SensorEntity):
    """The console's monitor (headphone/control room) level knob, 0-100 %. Read-only."""

    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_enabled_default = False
    _attr_translation_key = "monitor_level"
    _legacy_name = "Monitor level"

    @property
    def native_value(self) -> int | None:
        v = self.hub.client.get_monitor_level()
        return None if v is None else round(v * 100)


class Recorder(StudioLiveEntity, SensorEntity):
    """SD recorder status, with times and warnings as attributes. Read-only."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "recorder"
    _legacy_name = "SD recorder"
    # the times change every second while recording; keep them out of history
    _unrecorded_attributes = frozenset({"record_time", "remaining_time"})

    @property
    def native_value(self) -> str | None:
        return self.hub.client.recorder_status

    @property
    def extra_state_attributes(self) -> dict[str, object]:
        c = self.hub.client
        return {
            "recording": c.is_recording,
            "record_time": c.recorder_record_time,
            "remaining_time": c.recorder_remaining_time,
            "warnings": c.recorder_warnings,
        }


def _pan_percent(value: float | None) -> int | None:
    """0..1 console pan as -100 (left) .. 0 (centre) .. 100 (right)."""
    return None if value is None else round((value - 0.5) * 200)


class Pan(ChannelEntity, SensorEntity):
    """A channel's pan, -100 (left) to 100 (right). Read-only."""

    _what = "pan"
    _attr_translation_key = "pan"
    _attr_entity_registry_enabled_default = False
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, hub: StudioLiveHub, channel: Channel) -> None:
        super().__init__(hub, channel, "pan", [f"{channel.path}/pan"])

    @property
    def native_value(self) -> int | None:
        return _pan_percent(self.hub.client.get_pan(self.channel.path))


class SendPan(ChannelEntity, SensorEntity):
    """A channel's pan into a stereo aux pair, -100..100. Read-only."""

    _attr_translation_key = "pan"
    _attr_entity_registry_enabled_default = False
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, hub: StudioLiveHub, channel: Channel, aux: Channel) -> None:
        self.aux = aux
        n = aux.number
        super().__init__(
            hub, channel, f"send_aux{n}_{n + 1}_pan", [f"{channel.path}/aux{n}{n + 1}_pan"]
        )

    @property
    def legacy_name(self) -> str:
        return f"{self.channel_label} → {self.hub.label(self.aux)} send pan"

    @property
    def native_value(self) -> int | None:
        try:
            return _pan_percent(self.hub.client.get_send_pan(self.channel.path, self.aux.number))
        except ValueError:  # the pair was unlinked
            return None
