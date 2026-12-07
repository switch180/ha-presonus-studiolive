"""Base entity."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN
from .hub import Channel, StudioLiveHub


class StudioLiveEntity(Entity):
    """An entity bound to one console and a set of state paths."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, hub: StudioLiveHub, key: str, paths: list[str]) -> None:
        self.hub = hub
        self._paths = paths
        self._attr_unique_id = f"{hub.serial}_{key}"
        client = hub.client
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, hub.serial)},
            manufacturer="PreSonus",
            model=client.model,
            name=client.get("global/devicename") or client.model or "StudioLive",
            serial_number=hub.serial,
            sw_version=client.firmware,
            configuration_url="https://www.presonus.com/",
        )

    @property
    def available(self) -> bool:
        return self.hub.client.connected

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self.hub.listen(self._paths, self.async_write_ha_state))
        self.async_on_remove(self.hub.listen(None, self.async_write_ha_state))


class ChannelEntity(StudioLiveEntity):
    """Entity for one channel or bus."""

    def __init__(self, hub: StudioLiveHub, channel: Channel, suffix: str, paths: list[str]) -> None:
        self.channel = channel
        super().__init__(hub, f"{channel.kind}_{channel.number}_{suffix}", paths)

    @property
    def channel_label(self) -> str:
        return self.hub.label(self.channel)
