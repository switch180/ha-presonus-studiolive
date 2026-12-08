"""Switches: mute, solo, mute groups, Fat Channel blocks, routing, and optional sends."""

from __future__ import annotations

from typing import Any

from aiostudiolive.client import (
    FAT_CHANNEL_BLOCKS,
    MUTE_GROUPS,
    ROUTABLE_KINDS,
    SOLO_KINDS,
    SUBGROUPS,
)
from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import StudioLiveConfigEntry
from .const import INPUT_KINDS
from .entity import ChannelEntity, StudioLiveEntity, handle_errors, pin_entity_ids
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
    if hub.sends:
        auxes = hub.channels("aux")
        entities += [SendEnabled(hub, ch, aux) for ch in hub.channels("line") for aux in auxes]
    for ch in (c for c in channels if c.kind in INPUT_KINDS):
        entities += [
            FatChannelSwitch(hub, ch, block, sub)
            for block, sub in FAT_CHANNEL_BLOCKS.items()
            if hub.client.get(f"{ch.path}/{sub}") is not None
        ]
        if ch.kind in ROUTABLE_KINDS:
            # only routes the console reports for this channel
            if hub.client.get(f"{ch.path}/lr") is not None:
                entities.append(RouteSwitch(hub, ch, None))
            entities += [
                RouteSwitch(hub, ch, group)
                for i, group in enumerate(SUBGROUPS, start=1)
                if hub.client.get(f"{ch.path}/sub{i}") is not None
            ]
    async_add_entities(pin_entity_ids("switch", entities))
    entry.runtime_data.platforms_ready.add("switch")


class MuteSwitch(ChannelEntity, SwitchEntity):
    """Mute of a channel or bus."""

    _attr_translation_key = "mute"

    def __init__(self, hub: StudioLiveHub, channel: Channel) -> None:
        super().__init__(hub, channel, "mute", [f"{channel.path}/mute"])
        if channel.kind == "filtergroup":  # DCAs named on the console only
            self._attr_entity_registry_enabled_default = hub.custom_name(channel) is not None

    _what = "mute"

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

    _attr_translation_key = "solo"
    _attr_entity_registry_enabled_default = False

    def __init__(self, hub: StudioLiveHub, channel: Channel) -> None:
        super().__init__(hub, channel, "solo", [f"{channel.path}/solo"])

    _what = "solo"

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

    _attr_translation_key = "mute_group"

    def __init__(self, hub: StudioLiveHub, group: int) -> None:
        self.mute_group = group
        super().__init__(
            hub,
            f"mutegroup_{group}",
            [f"mutegroup/mutegroup{group}", f"mutegroup/mutegroup{group}username"],
        )

    @property
    def name(self) -> str:
        return self.hub.client.mute_group_name(self.mute_group)

    @property
    def is_on(self) -> bool:
        return self.hub.client.is_mute_group_active(self.mute_group)

    @handle_errors
    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.hub.client.set_mute_group(self.mute_group, True)
        self.async_write_ha_state()

    @handle_errors
    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.hub.client.set_mute_group(self.mute_group, False)
        self.async_write_ha_state()


class SendEnabled(ChannelEntity, SwitchEntity):
    """Whether a channel is sent to an aux mix (on = sent)."""

    _attr_entity_registry_enabled_default = False
    _attr_translation_key = "send"

    def __init__(self, hub: StudioLiveHub, channel: Channel, aux: Channel) -> None:
        self.aux = aux
        self._key = f"{channel.path}/assign_aux{aux.number}"
        super().__init__(hub, channel, f"send_aux{aux.number}_on", [self._key])

    @property
    def legacy_name(self) -> str:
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


FAT_LABELS = {"gate": "gate", "comp": "compressor", "eq": "EQ", "limiter": "limiter"}


class FatChannelSwitch(ChannelEntity, SwitchEntity):
    """A Fat Channel block (gate, compressor, EQ, limiter) on or off."""

    _attr_entity_registry_enabled_default = False
    _attr_entity_category = EntityCategory.CONFIG
    _attr_translation_key = "fat_channel"

    def __init__(self, hub: StudioLiveHub, channel: Channel, block: str, sub: str) -> None:
        self.block = block
        self._what = FAT_LABELS.get(block, block)
        super().__init__(hub, channel, f"fat_{block}", [f"{channel.path}/{sub}"])

    @property
    def is_on(self) -> bool:
        return self.hub.client.is_fat_channel_on(self.channel.path, self.block)

    @handle_errors
    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.hub.client.set_fat_channel(self.channel.path, self.block, True)
        self.async_write_ha_state()

    @handle_errors
    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.hub.client.set_fat_channel(self.channel.path, self.block, False)
        self.async_write_ha_state()


class RouteSwitch(ChannelEntity, SwitchEntity):
    """Whether a channel is assigned to the main mix or to subgroup A-D."""

    _attr_entity_registry_enabled_default = False
    _attr_entity_category = EntityCategory.CONFIG
    _attr_translation_key = "route"

    def __init__(self, hub: StudioLiveHub, channel: Channel, group: str | None) -> None:
        self.group = group
        if group is None:
            suffix, self._what, param = "route_main", "to main", "lr"
        else:
            index = SUBGROUPS.index(group) + 1
            suffix, self._what, param = f"route_sub{index}", f"to subgroup {group}", f"sub{index}"
        super().__init__(hub, channel, suffix, [f"{channel.path}/{param}"])

    @property
    def is_on(self) -> bool:
        if self.group is None:
            return self.hub.client.is_main_assigned(self.channel.path)
        return self.hub.client.is_subgroup_assigned(self.channel.path, self.group)

    async def _assign(self, on: bool) -> None:
        if self.group is None:
            await self.hub.client.set_main_assign(self.channel.path, on)
        else:
            await self.hub.client.set_subgroup_assign(self.channel.path, self.group, on)
        self.async_write_ha_state()

    @handle_errors
    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._assign(True)

    @handle_errors
    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._assign(False)
