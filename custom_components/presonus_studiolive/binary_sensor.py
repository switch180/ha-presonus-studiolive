"""Binary sensors: connection and console-wide solo."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import StudioLiveConfigEntry
from .entity import StudioLiveEntity, pin_entity_ids

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: StudioLiveConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    hub = entry.runtime_data
    async_add_entities(
        pin_entity_ids(
            "binary_sensor",
            [
                Connected(hub, "connected", []),
                SoloActive(hub, "solo_active", ["mastersection/anysolo"]),
            ],
        )
    )


class Connected(StudioLiveEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_name = "Connection"

    @property
    def available(self) -> bool:
        return True

    @property
    def is_on(self) -> bool:
        return self.hub.client.connected


class SoloActive(StudioLiveEntity, BinarySensorEntity):
    """On while any channel on the console is soloed."""

    _attr_icon = "mdi:headphones"
    _attr_name = "Solo active"

    @property
    def is_on(self) -> bool:
        return self.hub.client.any_solo
