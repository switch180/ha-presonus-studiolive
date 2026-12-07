"""Number entities: fader volume (dB), preamp gain and optional send levels."""

from __future__ import annotations

import math

from aiostudiolive import db_to_position, position_to_db
from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import StudioLiveConfigEntry
from .const import CONF_SEND_ENTITIES, MAX_DB, MIN_DB
from .entity import ChannelEntity, guarded, handle_errors, wait_for_fade
from .hub import Channel, StudioLiveHub

DB = "dB"

# Writes go straight to the console over one connection; don't serialise them.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: StudioLiveConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    hub = entry.runtime_data
    entities: list[NumberEntity] = [FaderVolume(hub, ch) for ch in hub.all_channels()]
    entities += [PreampGain(hub, ch) for ch in hub.channels("line")]
    if entry.options.get(CONF_SEND_ENTITIES):
        auxes = hub.channels("aux")
        entities += [SendLevel(hub, ch, aux) for ch in hub.channels("line") for aux in auxes]
    async_add_entities(entities)


class FaderVolume(ChannelEntity, NumberEntity):
    """Fader level in dB."""

    _attr_native_min_value = MIN_DB
    _attr_native_max_value = MAX_DB
    _attr_native_step = 0.5
    _attr_native_unit_of_measurement = DB
    _attr_mode = NumberMode.SLIDER

    def __init__(self, hub: StudioLiveHub, channel: Channel) -> None:
        super().__init__(hub, channel, "volume", [f"{channel.path}/volume"])
        self._attr_entity_registry_enabled_default = channel.kind != "filtergroup"

    @property
    def name(self) -> str:
        return f"{self.channel_label} volume"

    @property
    def native_value(self) -> float | None:
        db = self.hub.client.get_volume_db(self.channel.path)
        return None if db is None else round(db, 1)

    @handle_errors
    async def async_set_native_value(self, value: float) -> None:
        self.cancel_fades()
        await self.hub.client.set_volume_db(self.channel.path, value)
        self.async_write_ha_state()

    @handle_errors
    async def async_fade(self, volume_db: float, duration: float, wait: bool) -> None:
        """Fade this fader to a level in the background (presonus_studiolive.fade)."""
        task = self.hub.start_fade(
            self.channel,
            guarded(
                self.hub,
                self.hub.client.fade(self.channel.path, db_to_position(volume_db), duration),
            ),
        )
        if wait:
            await wait_for_fade(task)


class PreampGain(ChannelEntity, NumberEntity):
    """Analog preamp gain in dB (input gain staging)."""

    _attr_native_unit_of_measurement = DB
    _attr_native_step = 1.0
    _attr_mode = NumberMode.BOX
    _attr_entity_category = EntityCategory.CONFIG
    _attr_entity_registry_enabled_default = False

    def __init__(self, hub: StudioLiveHub, channel: Channel) -> None:
        super().__init__(hub, channel, "preampgain", [f"{channel.path}/preampgain"])
        rng = hub.client.state.ranges.get(f"{channel.path}/preampgain")
        valid = rng is not None and math.isfinite(rng.min) and math.isfinite(rng.max)
        self._min, self._max = (rng.min, rng.max) if valid and rng.max > rng.min else (0.0, 60.0)
        self._attr_native_min_value = self._min
        self._attr_native_max_value = self._max

    @property
    def name(self) -> str:
        return f"{self.channel_label} preamp gain"

    @property
    def available(self) -> bool:
        # Only analog sources use the preamp; digital sources use digital gain.
        return super().available and not self.hub.client.get_float(
            f"{self.channel.path}/diggainactive"
        )

    @property
    def native_value(self) -> float | None:
        pos = self.hub.client.get_float(f"{self.channel.path}/preampgain")
        if pos is None:
            return None
        return round(self._min + min(1.0, max(0.0, pos)) * (self._max - self._min), 1)

    @handle_errors
    async def async_set_native_value(self, value: float) -> None:
        pos = (value - self._min) / (self._max - self._min)
        await self.hub.client.set_preamp_gain(self.channel.path, pos)
        self.async_write_ha_state()


class SendLevel(ChannelEntity, NumberEntity):
    """A channel's send level into an aux mix, in dB."""

    _attr_native_min_value = MIN_DB
    _attr_native_max_value = MAX_DB
    _attr_native_step = 0.5
    _attr_native_unit_of_measurement = DB
    _attr_mode = NumberMode.SLIDER
    _attr_entity_registry_enabled_default = False

    def __init__(self, hub: StudioLiveHub, channel: Channel, aux: Channel) -> None:
        self.aux = aux
        self._key = f"{channel.path}/aux{aux.number}"
        super().__init__(hub, channel, f"send_aux{aux.number}", [self._key])

    @property
    def name(self) -> str:
        return f"{self.channel_label} → {self.hub.label(self.aux)} send level"

    @property
    def native_value(self) -> float | None:
        pos = self.hub.client.get_float(self._key)
        return None if pos is None else round(position_to_db(pos), 1)

    @handle_errors
    async def async_set_native_value(self, value: float) -> None:
        await self.hub.client.set_send_level(
            self.channel.path, self.aux.number, db_to_position(value)
        )
        self.async_write_ha_state()
