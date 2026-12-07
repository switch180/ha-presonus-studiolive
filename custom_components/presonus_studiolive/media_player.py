"""Media players: one per output bus (main, aux, FX, subgroup), linked pairs combined."""

from __future__ import annotations

from aiostudiolive import db_to_position
from homeassistant.components.media_player import (
    MediaPlayerDeviceClass,
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import StudioLiveConfigEntry
from .const import (
    BUS_KINDS,
    CONF_MAX_DB,
    CONF_VOLUME_STEP,
    DEFAULT_MAX_DB,
    DEFAULT_VOLUME_STEP,
)
from .entity import ChannelEntity, guarded, handle_errors, wait_for_fade
from .hub import Channel, StudioLiveHub

# Writes go straight to the console over one connection; don't serialise them.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: StudioLiveConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    hub = entry.runtime_data
    step = float(entry.options.get(CONF_VOLUME_STEP, DEFAULT_VOLUME_STEP))
    max_db = float(entry.options.get(CONF_MAX_DB, DEFAULT_MAX_DB))
    entities: list[BusMediaPlayer] = []
    for kind in BUS_KINDS:
        for ch in hub.channels(kind):
            partner = hub.linked_partner(ch)
            if partner and partner.number < ch.number:
                continue  # represented by the odd (master) side
            entities.append(BusMediaPlayer(hub, ch, partner, step, max_db))
    async_add_entities(entities)


class BusMediaPlayer(ChannelEntity, MediaPlayerEntity):
    """Fader level and mute of an output bus as a media player.

    ``volume_level`` 1.0 is the "max level at 100%" option (unity by default), so a voice
    command, tile slider or Music Assistant at 100% can't push the bus into overdrive. The
    mixer card and the dB ``number`` still reach the full fader range (``fader_position``).
    """

    _attr_device_class = MediaPlayerDeviceClass.SPEAKER
    _attr_supported_features = (
        MediaPlayerEntityFeature.VOLUME_SET
        | MediaPlayerEntityFeature.VOLUME_STEP
        | MediaPlayerEntityFeature.VOLUME_MUTE
    )

    def __init__(
        self,
        hub: StudioLiveHub,
        channel: Channel,
        partner: Channel | None,
        step_db: float,
        max_db: float = DEFAULT_MAX_DB,
    ) -> None:
        paths = [f"{channel.path}/volume", f"{channel.path}/mute"]
        if partner:
            paths += [f"{partner.path}/volume", f"{partner.path}/mute"]
        super().__init__(hub, channel, "bus", paths)
        self.partner = partner
        self._step_db = step_db
        self._max_db = max_db
        self._max_pos = db_to_position(max_db)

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
        pos = self.hub.client.get_volume(self.channel.path)
        return None if pos is None else min(1.0, pos / self._max_pos)

    @property
    def is_volume_muted(self) -> bool:
        return self.hub.client.is_muted(self.channel.path)

    @property
    def extra_state_attributes(self) -> dict[str, object]:
        db = self.hub.client.get_volume_db(self.channel.path)
        attrs: dict[str, object] = {
            "volume_db": None if db is None else round(db, 1),
            "max_db": self._max_db,
            "fader_position": self.hub.client.get_volume(self.channel.path),
            "path": self.channel.path,
        }
        if self.partner:
            attrs["linked_with"] = self.partner.path
        return attrs

    @handle_errors
    async def async_set_volume_level(self, volume: float) -> None:
        self.cancel_fades()
        await self.hub.client.set_volume(self.channel.path, volume * self._max_pos)
        self.async_write_ha_state()

    @handle_errors
    async def async_set_fader_position(self, position: float) -> None:
        """Set the raw fader (0..1 over the full range), as the mixer card does."""
        self.cancel_fades()
        await self.hub.client.set_volume(self.channel.path, position)
        self.async_write_ha_state()

    @handle_errors
    async def async_volume_up(self) -> None:
        self.cancel_fades()
        current = self.hub.client.get_volume_db(self.channel.path)
        if current is None or current >= self._max_db:
            return  # at or above the cap already: never raise it further
        target = min(current + self._step_db, self._max_db)
        await self.hub.client.set_volume_db(self.channel.path, target)
        self.async_write_ha_state()

    @handle_errors
    async def async_volume_down(self) -> None:
        self.cancel_fades()
        await self.hub.client.step_volume_db(self.channel.path, -self._step_db)
        self.async_write_ha_state()

    @handle_errors
    async def async_mute_volume(self, mute: bool) -> None:
        self.cancel_fades()
        await self.hub.client.set_mute(self.channel.path, mute)
        self.async_write_ha_state()

    @handle_errors
    async def async_fade(self, volume_db: float, duration: float, wait: bool) -> None:
        """Fade to a level in the background; a new fade or manual change replaces it."""
        target = db_to_position(min(volume_db, self._max_db))
        task = self.hub.start_fade(
            self.channel,
            guarded(
                self.hub,
                self.hub.client.fade(self.channel.path, target, duration),
            ),
        )
        if wait:
            await wait_for_fade(task)

    async def async_will_remove_from_hass(self) -> None:
        self.cancel_fades()
