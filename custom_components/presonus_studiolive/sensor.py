"""Sensors: loaded project and scene, and optional low-rate meter sensors."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import MATCH_ALL, EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import StudioLiveConfigEntry
from .entity import ChannelEntity, StudioLiveEntity, pin_entity_ids
from .hub import Channel, StudioLiveHub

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
    ]
    if hub.meters is not None:
        main = Channel("main", 1)
        entities += [MeterSensor(hub, main, side) for side in ("L", "R")]
        entities += [MeterSensor(hub, ch) for ch in hub.channels("aux")]
        entities += [MeterSensor(hub, ch) for ch in hub.channels("line")]
    async_add_entities(pin_entity_ids("sensor", entities))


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
