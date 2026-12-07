"""Switches: mute, solo, mute groups, and optional send on/off."""

from __future__ import annotations

from typing import Any

from aiostudiolive.client import MUTE_GROUPS, SOLO_KINDS
from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import StudioLiveConfigEntry
from .const import CONF_SEND_ENTITIES
from .entity import ChannelEntity, StudioLiveEntity, handle_errors
from .hub import Channel, StudioLiveHub

# Writes go straight to the console over one connection; don't serialise them.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: StudioLiveConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    hub = entry.runtime_data
    channels = hub.all_channels()
    entities: list[SwitchEntity] = [MuteSwitch(hub, ch) for ch in channels]
    entities += [SoloSwitch(hub, ch) for ch in channels if ch.kind in SOLO_KINDS]
    entities += [MuteGroupSwitch(hub, n) for n in range(1, MUTE_GROUPS + 1)]
    if entry.options.get(CONF_SEND_ENTITIES):
        auxes = hub.channels("aux")
        entities += [SendEnabled(hub, ch, aux) for ch in hub.channels("line") for aux in auxes]
    async_add_entities(entities)


class MuteSwitch(ChannelEntity, SwitchEntity):
    """Mute of a channel or bus."""

    _attr_icon = "mdi:volume-off"

    def __init__(self, hub: StudioLiveHub, channel: Channel) -> None:
        super().__init__(hub, channel, "mute", [f"{channel.path}/mute"])

    @property
    def name(self) -> str:
        return f"{self.channel_label} mute"

    @property
    def is_on(self) -> bool:
        return self.hub.client.is_muted(self.channel.path)

    @handle_errors
    async def async_turn_on(self, **kwargs: Any) -> None:
        self.cancel_fades()
        await self.hub.client.set_mute(self.channel.path, True)
        self.async_write_ha_state()

    @handle_errors
    async def async_turn_off(self, **kwargs: Any) -> None:
        self.cancel_fades()
        await self.hub.client.set_mute(self.channel.path, False)
        self.async_write_ha_state()


class SoloSwitch(ChannelEntity, SwitchEntity):
    """Solo of a channel or bus (only kinds the console can solo)."""

    _attr_icon = "mdi:headphones"
    _attr_entity_registry_enabled_default = False

    def __init__(self, hub: StudioLiveHub, channel: Channel) -> None:
        super().__init__(hub, channel, "solo", [f"{channel.path}/solo"])

    @property
    def name(self) -> str:
        return f"{self.channel_label} solo"

    @property
    def is_on(self) -> bool:
        return self.hub.client.is_soloed(self.channel.path)

    @handle_errors
    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.hub.client.set_solo(self.channel.path, True)
        self.async_write_ha_state()

    @handle_errors
    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.hub.client.set_solo(self.channel.path, False)
        self.async_write_ha_state()


class MuteGroupSwitch(StudioLiveEntity, SwitchEntity):
    """One of the console's mute groups, named as on the console."""

    _attr_icon = "mdi:volume-variant-off"

    def __init__(self, hub: StudioLiveHub, group: int) -> None:
        self.group = group
        super().__init__(
            hub,
            f"mutegroup_{group}",
            [f"mutegroup/mutegroup{group}", f"mutegroup/mutegroup{group}username"],
        )

    @property
    def name(self) -> str:
        return self.hub.client.mute_group_name(self.group)

    @property
    def is_on(self) -> bool:
        return self.hub.client.is_mute_group_active(self.group)

    @handle_errors
    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.hub.client.set_mute_group(self.group, True)
        self.async_write_ha_state()

    @handle_errors
    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.hub.client.set_mute_group(self.group, False)
        self.async_write_ha_state()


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

    @handle_errors
    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.hub.client.set_send_enabled(self.channel.path, self.aux.number, True)
        self.async_write_ha_state()

    @handle_errors
    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.hub.client.set_send_enabled(self.channel.path, self.aux.number, False)
        self.async_write_ha_state()
