"""Binary sensors: connection and console-wide solo."""

from __future__ import annotations

import time
from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import StudioLiveConfigEntry
from .const import (
    BUS_KINDS,
    CONF_CLIP_DBFS,
    CONF_CLIP_HOLD,
    CONF_SIGNAL_DBFS,
    CONF_SIGNAL_OFF_HOLD,
    CONF_SIGNAL_ON_DELAY,
    CONF_SIGNAL_SENSORS,
    DEFAULT_CLIP_DBFS,
    DEFAULT_CLIP_HOLD,
    DEFAULT_SIGNAL_DBFS,
    DEFAULT_SIGNAL_OFF_HOLD,
    DEFAULT_SIGNAL_ON_DELAY,
)
from .entity import ChannelEntity, StudioLiveEntity, pin_entity_ids
from .hub import Channel, StudioLiveHub

PARALLEL_UPDATES = 0

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: StudioLiveConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    hub = entry.runtime_data
    entities: list[BinarySensorEntity] = [
        Connected(hub, "connected", []),
        SoloActive(hub, "solo_active", ["mastersection/anysolo"]),
    ]
    if entry.options.get(CONF_SIGNAL_SENSORS) and hub.meters is not None:
        o = entry.options
        cfg = MeterSensorConfig(
            signal_dbfs=float(o.get(CONF_SIGNAL_DBFS, DEFAULT_SIGNAL_DBFS)),
            on_delay=float(o.get(CONF_SIGNAL_ON_DELAY, DEFAULT_SIGNAL_ON_DELAY)),
            off_hold=float(o.get(CONF_SIGNAL_OFF_HOLD, DEFAULT_SIGNAL_OFF_HOLD)),
            clip_dbfs=float(o.get(CONF_CLIP_DBFS, DEFAULT_CLIP_DBFS)),
            clip_hold=float(o.get(CONF_CLIP_HOLD, DEFAULT_CLIP_HOLD)),
        )
        for kind in BUS_KINDS:
            for ch in hub.channels(kind):
                if hub.bus_of(ch) != ch:
                    continue  # the even side of a linked pair
                entities += [SignalSensor(hub, ch, cfg), ClipSensor(hub, ch, cfg)]
    async_add_entities(pin_entity_ids("binary_sensor", entities))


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


@dataclass(frozen=True, slots=True)
class MeterSensorConfig:
    signal_dbfs: float
    on_delay: float
    off_hold: float
    clip_dbfs: float
    clip_hold: float


class _BusMeterSensor(ChannelEntity, BinarySensorEntity):
    """Base for signal/clip: samples the bus's peak level once a second.

    Only on/off transitions are written, so the recorder sees a handful of state changes;
    no meter level is ever stored.
    """

    _suffix = ""

    def __init__(self, hub: StudioLiveHub, bus: Channel, cfg: MeterSensorConfig) -> None:
        super().__init__(hub, bus, self._suffix, [])
        self.cfg = cfg
        self.partner = hub.linked_partner(bus)
        self._on = False

    @property
    def legacy_name(self) -> str:
        label = self.channel_label
        if self.partner is not None and self.channel.kind == "aux":
            prefix = f"Aux {self.channel.number}"
            if label.startswith(prefix):
                label = f"{prefix}/{self.partner.number}{label[len(prefix) :]}"
        return f"{label} {self._what}"

    @property
    def name(self) -> str:
        return self._what[:1].upper() + self._what[1:]

    @property
    def available(self) -> bool:
        return super().available and self.hub.meters is not None and self.hub.meters.running

    @property
    def is_on(self) -> bool:
        return self._on

    def _peak(self) -> float | None:
        assert self.hub.meters is not None
        peaks = [self.hub.meters.window_peak(self.channel.path)]
        if self.partner is not None:
            peaks.append(self.hub.meters.window_peak(self.partner.path))
        values = [p for p in peaks if p is not None]
        return max(values) if values else None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if self.hub.meters is not None:
            self.async_on_remove(self.hub.meters.listen_sensor(self._sampled))

    @callback
    def _sampled(self) -> None:
        on = self._evaluate(self._peak(), time.monotonic())
        if on != self._on:
            self._on = on
            self.async_write_ha_state()

    def _evaluate(self, peak: float | None, now: float) -> bool:
        raise NotImplementedError


class SignalSensor(_BusMeterSensor):
    """On while the bus carries audio above the threshold (on delay, off hold)."""

    _attr_device_class = BinarySensorDeviceClass.SOUND
    _suffix = "signal"
    _what = "signal"

    def __init__(self, hub: StudioLiveHub, bus: Channel, cfg: MeterSensorConfig) -> None:
        super().__init__(hub, bus, cfg)
        self._above_since: float | None = None
        self._last_above: float | None = None

    def _evaluate(self, peak: float | None, now: float) -> bool:
        if peak is not None and peak >= self.cfg.signal_dbfs:
            if self._above_since is None:
                self._above_since = now
            self._last_above = now
            # the sample covers the last second, so a 1 s delay turns on at once
            return self._on or now - self._above_since >= self.cfg.on_delay - 1
        self._above_since = None
        if not self._on:
            return False
        return self._last_above is not None and now - self._last_above < self.cfg.off_hold


class ClipSensor(_BusMeterSensor):
    """On for a while (latched) after the bus peaked at or near full scale."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _suffix = "clip"
    _what = "clip"

    def __init__(self, hub: StudioLiveHub, bus: Channel, cfg: MeterSensorConfig) -> None:
        super().__init__(hub, bus, cfg)
        self._last_clip: float | None = None

    def _evaluate(self, peak: float | None, now: float) -> bool:
        if peak is not None and peak >= self.cfg.clip_dbfs:
            self._last_clip = now
            return True
        return self._last_clip is not None and now - self._last_clip < self.cfg.clip_hold
