"""Media players: one per output bus (main, aux, FX, subgroup), linked pairs combined."""

from __future__ import annotations

from aiostudiolive import db_to_position, position_to_db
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
    CONF_POWER_MUTE,
    CONF_TURN_ON_DEFAULT_DB,
    CONF_VOLUME_STEP,
    DEFAULT_MAX_DB,
    DEFAULT_POWER_MUTE,
    DEFAULT_TURN_ON_DB,
    DEFAULT_VOLUME_STEP,
    MIN_DB,
    YAML_SETTINGS,
)
from .entity import ChannelEntity, guarded, handle_errors, pin_entity_ids, wait_for_fade
from .hub import Channel, StudioLiveHub
from .signal import detector_path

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
    power = bool(entry.options.get(CONF_POWER_MUTE, DEFAULT_POWER_MUTE))
    entities: list[BusMediaPlayer] = []
    for kind in BUS_KINDS:
        for ch in hub.channels(kind):
            partner = hub.linked_partner(ch)
            if partner and partner.number < ch.number:
                continue  # represented by the odd (master) side
            entities.append(BusMediaPlayer(hub, ch, partner, step, max_db, power))
    async_add_entities(pin_entity_ids("media_player", entities))
    entry.runtime_data.platforms_ready.add("media_player")


class BusMediaPlayer(ChannelEntity, MediaPlayerEntity):
    """Fader level and mute of an output bus as a media player.

    ``volume_level`` 1.0 is the "max level at 100%" option (unity by default), so a voice
    command, tile slider or Music Assistant at 100% can't push the bus into overdrive. The
    mixer card and the dB ``number`` still reach the full fader range (``fader_position``).
    """

    _attr_device_class = MediaPlayerDeviceClass.SPEAKER

    def __init__(
        self,
        hub: StudioLiveHub,
        channel: Channel,
        partner: Channel | None,
        step_db: float,
        max_db: float = DEFAULT_MAX_DB,
        power_is_mute: bool = DEFAULT_POWER_MUTE,
    ) -> None:
        paths = [f"{channel.path}/volume", f"{channel.path}/mute", detector_path(channel.path)]
        if partner:
            paths += [f"{partner.path}/volume", f"{partner.path}/mute"]
        super().__init__(hub, channel, "bus", paths)
        self.partner = partner
        self._step_db = step_db
        self._max_db = max_db
        self._max_pos = db_to_position(max_db)
        # "Turning off = mute": off while muted, playing while not (Assist's relative
        # volume commands only pick playing players).
        self._power_is_mute = power_is_mute
        features = (
            MediaPlayerEntityFeature.VOLUME_SET
            | MediaPlayerEntityFeature.VOLUME_STEP
            | MediaPlayerEntityFeature.VOLUME_MUTE
        )
        if power_is_mute:
            features |= MediaPlayerEntityFeature.TURN_ON | MediaPlayerEntityFeature.TURN_OFF
        self._attr_supported_features = features

    @property
    def legacy_name(self) -> str:
        label = self.channel_label
        if self.partner:
            prefix = f"Aux {self.channel.number}" if self.channel.kind == "aux" else None
            if prefix and label.startswith(prefix):
                label = f"{prefix}/{self.partner.number}{label[len(prefix) :]}"
        return label

    @property
    def name(self) -> None:
        """The bus's own device carries the name ("Monitors")."""
        return None

    def _at_minus_inf(self) -> bool:
        pos = self.hub.client.get_volume(self.channel.path)
        return pos is None or pos <= 0.0 or position_to_db(pos) <= MIN_DB

    @property
    def state(self) -> MediaPlayerState:
        """Off: muted or fader at -inf. Otherwise playing while the bus's signal detector
        hears audio and idle while it doesn't (playing when signal sensing is off), so
        on/off never flaps with the audio."""
        if not self._power_is_mute:
            return MediaPlayerState.ON
        if self.hub.client.is_muted(self.channel.path) or self._at_minus_inf():
            return MediaPlayerState.OFF
        detector = self.hub.detector(self.channel)
        if detector is None or detector.signal:
            return MediaPlayerState.PLAYING
        return MediaPlayerState.IDLE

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
            # HA leaves the standard attributes out while a player is off (= muted here);
            # keep the mute state so templates and the mixer card still see it.
            "is_volume_muted": self.is_volume_muted,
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

    async def _set_muted(self, mute: bool) -> None:
        self.cancel_fades()
        await self.hub.client.set_mute(self.channel.path, mute)
        if self.partner is not None:  # both sides of a linked pair
            await self.hub.client.set_mute(self.partner.path, mute)
        self.async_write_ha_state()

    @handle_errors
    async def async_mute_volume(self, mute: bool) -> None:
        await self._set_muted(mute)

    @handle_errors
    async def async_turn_off(self) -> None:
        """Off = muted."""
        await self._set_muted(True)

    def turn_on_level_db(self) -> float:
        """Fallback level for a bus at -inf with no known previous level (YAML setting)."""
        settings = self.hass.data.get(YAML_SETTINGS, {})
        default = float(settings.get(CONF_TURN_ON_DEFAULT_DB, DEFAULT_TURN_ON_DB))
        return min(default, self._max_db)

    @handle_errors
    async def async_turn_on(self) -> None:
        """Unmute; a fader at -inf goes back to its previous level (else a low default)."""
        if self.hub.client.is_muted(self.channel.path) or (
            self.partner is not None and self.hub.client.is_muted(self.partner.path)
        ):
            await self._set_muted(False)
        if self._at_minus_inf():
            self.cancel_fades()
            previous = self.hub.last_level(self.channel)
            if previous is not None:
                await self.hub.client.set_volume(self.channel.path, previous)
            else:
                await self.hub.client.set_volume_db(self.channel.path, self.turn_on_level_db())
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
