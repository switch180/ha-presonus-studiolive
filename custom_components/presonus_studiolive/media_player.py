"""Media players: one per output bus (main, aux, FX, subgroup), linked pairs combined."""

from __future__ import annotations

import asyncio
import contextlib

import voluptuous as vol
from aiostudiolive import db_to_position
from homeassistant.components.media_player import (
    MediaPlayerDeviceClass,
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_platform
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import StudioLiveConfigEntry
from .const import BUS_KINDS, CONF_VOLUME_STEP, DEFAULT_VOLUME_STEP, MAX_DB, MIN_DB
from .entity import ChannelEntity
from .hub import Channel, StudioLiveHub

SERVICE_FADE = "fade"
ATTR_VOLUME_DB = "volume_db"
ATTR_DURATION = "duration"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: StudioLiveConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    hub = entry.runtime_data
    step = float(entry.options.get(CONF_VOLUME_STEP, DEFAULT_VOLUME_STEP))
    entities: list[BusMediaPlayer] = []
    for kind in BUS_KINDS:
        for ch in hub.channels(kind):
            partner = hub.linked_partner(ch)
            if partner and partner.number < ch.number:
                continue  # represented by the odd (master) side
            entities.append(BusMediaPlayer(hub, ch, partner, step))
    async_add_entities(entities)

    platform = entity_platform.async_get_current_platform()
    platform.async_register_entity_service(
        SERVICE_FADE,
        {
            vol.Required(ATTR_VOLUME_DB): vol.All(vol.Coerce(float), vol.Range(MIN_DB, MAX_DB)),
            vol.Optional(ATTR_DURATION, default=2.0): vol.All(vol.Coerce(float), vol.Range(0, 60)),
        },
        "async_fade",
    )


class BusMediaPlayer(ChannelEntity, MediaPlayerEntity):
    """Fader level and mute of an output bus as a media player."""

    _attr_device_class = MediaPlayerDeviceClass.SPEAKER
    _attr_supported_features = (
        MediaPlayerEntityFeature.VOLUME_SET
        | MediaPlayerEntityFeature.VOLUME_STEP
        | MediaPlayerEntityFeature.VOLUME_MUTE
    )

    def __init__(
        self, hub: StudioLiveHub, channel: Channel, partner: Channel | None, step_db: float
    ) -> None:
        paths = [f"{channel.path}/volume", f"{channel.path}/mute"]
        if partner:
            paths += [f"{partner.path}/volume", f"{partner.path}/mute"]
        super().__init__(hub, channel, "bus", paths)
        self.partner = partner
        self._step_db = step_db
        self._fade_task: asyncio.Task[None] | None = None

    @property
    def name(self) -> str:
        label = self.channel_label
        if self.partner:
            prefix = f"Aux {self.channel.number}" if self.channel.kind == "aux" else None
            if prefix and label.startswith(prefix):
                label = f"{prefix}/{self.partner.number}{label[len(prefix) :]}"
        return label

    @property
    def state(self) -> MediaPlayerState:
        return MediaPlayerState.ON

    @property
    def volume_level(self) -> float | None:
        return self.hub.client.get_volume(self.channel.path)

    @property
    def is_volume_muted(self) -> bool:
        return self.hub.client.is_muted(self.channel.path)

    @property
    def extra_state_attributes(self) -> dict[str, object]:
        db = self.hub.client.get_volume_db(self.channel.path)
        attrs: dict[str, object] = {
            "volume_db": None if db is None else round(db, 1),
            "path": self.channel.path,
        }
        if self.partner:
            attrs["linked_with"] = self.partner.path
        return attrs

    async def async_set_volume_level(self, volume: float) -> None:
        await self._cancel_fade()
        await self.hub.client.set_volume(self.channel.path, volume)
        self.async_write_ha_state()

    async def async_volume_up(self) -> None:
        await self.hub.client.step_volume_db(self.channel.path, self._step_db)
        self.async_write_ha_state()

    async def async_volume_down(self) -> None:
        await self.hub.client.step_volume_db(self.channel.path, -self._step_db)
        self.async_write_ha_state()

    async def async_mute_volume(self, mute: bool) -> None:
        await self.hub.client.set_mute(self.channel.path, mute)
        self.async_write_ha_state()

    async def _cancel_fade(self) -> None:
        task, self._fade_task = self._fade_task, None
        if task is not None and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    async def async_fade(self, volume_db: float, duration: float) -> None:
        """Fade to a level; a new fade or volume change replaces a running one."""
        await self._cancel_fade()
        self._fade_task = asyncio.create_task(
            self.hub.client.fade(self.channel.path, db_to_position(volume_db), duration)
        )
        with contextlib.suppress(asyncio.CancelledError):
            await self._fade_task
        self.async_write_ha_state()

    async def async_will_remove_from_hass(self) -> None:
        await self._cancel_fade()
