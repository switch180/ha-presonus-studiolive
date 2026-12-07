"""Switches: mute, solo, and optional send on/off."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import StudioLiveConfigEntry
from .const import CONF_SEND_ENTITIES
from .entity import ChannelEntity
from .hub import Channel, StudioLiveHub


async def async_setup_entry(
    hass: HomeAssistant,
    entry: StudioLiveConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    hub = entry.runtime_data
    channels = hub.all_channels()
    entities: list[SwitchEntity] = [ChannelFlag(hub, ch, "mute") for ch in channels]
    entities += [
        ChannelFlag(hub, ch, "solo") for ch in channels if ch.kind not in ("main", "filtergroup")
    ]
    if entry.options.get(CONF_SEND_ENTITIES):
        auxes = hub.channels("aux")
        entities += [SendEnabled(hub, ch, aux) for ch in hub.channels("line") for aux in auxes]
    async_add_entities(entities)


class ChannelFlag(ChannelEntity, SwitchEntity):
    """Mute or solo of a channel or bus."""

    def __init__(self, hub: StudioLiveHub, channel: Channel, flag: str) -> None:
        super().__init__(hub, channel, flag, [f"{channel.path}/{flag}"])
        self._flag = flag
        self._attr_icon = "mdi:volume-off" if flag == "mute" else "mdi:headphones"
        self._attr_entity_registry_enabled_default = flag == "mute"

    @property
    def name(self) -> str:
        return f"{self.channel_label} {self._flag}"

    @property
    def is_on(self) -> bool:
        return bool(self.hub.client.get_float(f"{self.channel.path}/{self._flag}"))

    async def _set(self, on: bool) -> None:
        await self.hub.client.set_value(f"{self.channel.path}/{self._flag}", 1.0 if on else 0.0)
        self.async_write_ha_state()

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set(False)


class SendEnabled(ChannelEntity, SwitchEntity):
    """Whether a channel is sent to an aux mix (on = sent)."""

    _attr_entity_registry_enabled_default = False
    _attr_icon = "mdi:arrow-right-bold-box"

    def __init__(self, hub: StudioLiveHub, channel: Channel, aux: Channel) -> None:
        self.aux = aux
        self._key = f"{channel.path}/assign_aux{aux.number}"
        super().__init__(hub, channel, f"send_aux{aux.number}_on", [self._key])

    @property
    def name(self) -> str:
        return f"{self.channel_label} → {self.hub.label(self.aux)} send"

    @property
    def is_on(self) -> bool:
        return bool(self.hub.client.get_float(self._key))

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.hub.client.set_send_enabled(self.channel.path, self.aux.number, True)
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.hub.client.set_send_enabled(self.channel.path, self.aux.number, False)
        self.async_write_ha_state()
