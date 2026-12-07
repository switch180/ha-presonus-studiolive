"""Binary sensors: connection, console-wide solo, and per-bus signal and clip."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import StudioLiveConfigEntry
from .const import BUS_KINDS
from .entity import ChannelEntity, StudioLiveEntity, pin_entity_ids
from .hub import Channel, StudioLiveHub
from .signal import detector_path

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
    for kind in BUS_KINDS:
        for ch in hub.channels(kind):
            if hub.detector(ch) is not None:  # one per bus, with signal sensing on
                entities += [SignalSensor(hub, ch), ClipSensor(hub, ch)]
    async_add_entities(pin_entity_ids("binary_sensor", entities))


class Connected(StudioLiveEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_name = "Connection"

    @property
    def available(self) -> bool:
        return True

    @property
    def extra_state_attributes(self) -> dict[str, object]:
        """When the link last changed and how many outages there were (edges only)."""
        hub = self.hub
        since = hub.connected_since if hub.client.connected else hub.offline_since
        return {
            "since": None if since is None else since.isoformat(),
            "outages": len(hub.disconnects),
        }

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


class _BusDetectorSensor(ChannelEntity, BinarySensorEntity):
    """Signal or clip of a bus, from the bus's shared detector (see signal.py)."""

    _suffix = ""

    def __init__(self, hub: StudioLiveHub, bus: Channel) -> None:
        super().__init__(hub, bus, self._suffix, [detector_path(bus.path)])
        self.partner = hub.linked_partner(bus)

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


class SignalSensor(_BusDetectorSensor):
    """On while the bus carries audio above the threshold (on delay, off hold)."""

    _attr_device_class = BinarySensorDeviceClass.SOUND
    _suffix = "signal"
    _what = "signal"

    @property
    def is_on(self) -> bool:
        detector = self.hub.detector(self.channel)
        return detector is not None and detector.signal


class ClipSensor(_BusDetectorSensor):
    """On for a while (latched) after the bus peaked at or near full scale."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _suffix = "clip"
    _what = "clip"

    @property
    def is_on(self) -> bool:
        detector = self.hub.detector(self.channel)
        return detector is not None and detector.clip
