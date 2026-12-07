"""Sensors: loaded project and scene."""

from __future__ import annotations

from homeassistant.components.sensor import SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import StudioLiveConfigEntry
from .entity import StudioLiveEntity
from .hub import StudioLiveHub


async def async_setup_entry(
    hass: HomeAssistant,
    entry: StudioLiveConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    hub = entry.runtime_data
    async_add_entities(
        [
            PathSensor(hub, "loaded_project", "Loaded project", "presets/loaded_project_name"),
            PathSensor(hub, "loaded_scene", "Loaded scene", "presets/loaded_scene_name"),
        ]
    )


class PathSensor(StudioLiveEntity, SensorEntity):
    _attr_icon = "mdi:folder-music"

    def __init__(self, hub: StudioLiveHub, key: str, name: str, path: str) -> None:
        super().__init__(hub, key, [path])
        self._attr_name = name
        self._path = path

    @property
    def native_value(self) -> str | None:
        v = self.hub.client.get(self._path)
        return str(v) if v not in (None, "") else None
