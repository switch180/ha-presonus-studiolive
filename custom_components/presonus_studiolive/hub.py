"""Connection hub: owns the aiostudiolive client and dispatches updates to entities."""

from __future__ import annotations

import asyncio
import logging
import time
from collections import defaultdict, deque
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from aiostudiolive import DisconnectReason, StudioLiveClient, position_to_db
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.util import dt as dt_util

from .const import BUS_KINDS, CHANNEL_KINDS, DOMAIN, MIN_DB
from .signal import BusDetector, DetectorConfig, detector_path

if TYPE_CHECKING:
    from .meters import MeterHub

_LOGGER = logging.getLogger(__name__)

Listener = Callable[[], None]

# Upper bounds per channel kind (largest Series III console), so a misbehaving console can't
# make the integration create thousands of entities.
MAX_CHANNELS = {
    "line": 64,
    "return": 8,
    "fxreturn": 8,
    "talkback": 1,
    "aux": 32,
    "fxbus": 8,
    "sub": 8,
    "main": 1,
    "filtergroup": 24,
}


REASON_TEXT: dict[DisconnectReason, str] = {
    DisconnectReason.NO_REPLY: "Console not answering (network OK)",
    DisconnectReason.REFUSED: "Connection refused",
    DisconnectReason.UNREACHABLE: "Unreachable",
    DisconnectReason.CLOSED_BY_PEER: "Connection closed by the console",
}


def reason_text(reason: DisconnectReason | None) -> str:
    """A disconnect reason in words, for attributes and logs."""
    return REASON_TEXT.get(reason, "Unknown") if reason is not None else "Unknown"


def _duration(delta: timedelta | None) -> str:
    if delta is None:
        return "an outage"
    seconds = int(delta.total_seconds())
    if seconds < 120:
        return f"{seconds} s"
    return f"{seconds // 60} min {seconds % 60} s"


def _split(path: str) -> tuple[str, int]:
    kind, ch = path.split("/", 1)
    return kind, int(ch.removeprefix("ch"))


# Console updates can arrive at ~60 Hz while a fader is dragged; entity state writes are
# coalesced to at most this rate (latest value wins).
COALESCE_SECONDS = 0.05
# A fader position is remembered (for turn_on from -inf) once it has been held this long.
LEVEL_HOLD_SECONDS = 1.5


@dataclass(slots=True, frozen=True)
class Channel:
    """A channel or bus on the console."""

    kind: str
    number: int

    @property
    def path(self) -> str:
        return f"{self.kind}/ch{self.number}"


@dataclass
class StudioLiveHub:
    """Shared state for one console."""

    client: StudioLiveClient
    serial: str
    meters: MeterHub | None = None
    # channel kinds that get entities (see selection.py); all kinds when not given
    kinds: frozenset[str] = frozenset(CHANNEL_KINDS)
    sends: bool = False
    detector_cfg: DetectorConfig | None = None
    detectors: dict[str, BusDetector] = field(default_factory=dict)
    _last_level: dict[str, float] = field(default_factory=dict)
    # latest fader position per channel and when it arrived (see _remember_level)
    _level_candidate: dict[str, tuple[float, float]] = field(default_factory=dict)
    _path_listeners: dict[str, list[Listener]] = field(default_factory=lambda: defaultdict(list))
    _all_listeners: list[Listener] = field(default_factory=list)
    _unsubs: list[Callable[[], None]] = field(default_factory=list)
    _pending: dict[int, Listener] = field(default_factory=dict)
    _flush_handle: asyncio.TimerHandle | None = None
    _failing: set[int] = field(default_factory=set)
    _fades: dict[str, asyncio.Task[None]] = field(default_factory=dict)
    _offline_logged: bool = False
    console_device_id: str | None = None
    # connection history (diagnostics, Connection attributes, Offline since sensor)
    connected_since: datetime | None = None
    offline_since: datetime | None = None
    disconnects: deque[dict[str, Any]] = field(default_factory=lambda: deque(maxlen=10))
    connection_listeners: list[Callable[[bool], None]] = field(default_factory=list)
    last_error: str | None = None  # why the last outage happened, in words
    # unique IDs of the entities this setup made (also disabled ones); the rest is stale
    created_uids: set[str] = field(default_factory=set)
    # platforms whose setup finished; only their registry entries are checked for staleness
    platforms_ready: set[str] = field(default_factory=set)

    def start(self) -> None:
        self._unsubs.append(self.client.on_change(self._on_change))
        self._unsubs.append(self.client.on_connection(self._on_connection))
        if self.client.connected:
            self.connected_since = dt_util.utcnow()
        for kind in BUS_KINDS:
            for ch in self.channels(kind):
                self._remember_level(
                    ch.path, self.client.get_float(f"{ch.path}/volume"), settled=True
                )

    def start_detectors(self) -> None:
        """Run a signal/clip detector per bus from the meters (signal sensing option on)."""
        if self.detector_cfg is None or self.meters is None or not self.meters.running:
            return  # no meters: no detectors, so players report playing (not stuck idle)
        for kind in BUS_KINDS:
            for ch in self.channels(kind):
                if self.bus_of(ch) == ch:
                    self.detectors[ch.path] = BusDetector(self.detector_cfg)
        if self.detectors:
            self._unsubs.append(self.meters.listen_sensor(self._sample_detectors))

    def _sample_detectors(self) -> None:
        assert self.meters is not None
        now = time.monotonic()
        for path, detector in self.detectors.items():
            channel = Channel(*_split(path))
            peaks = [self.meters.window_peak(path)]
            if (partner := self.linked_partner(channel)) is not None:
                peaks.append(self.meters.window_peak(partner.path))
            values = [p for p in peaks if p is not None]
            if detector.update(max(values) if values else None, now):
                for listener in self._path_listeners.get(detector_path(path), ()):
                    self._queue(listener)

    def detector(self, bus: Channel) -> BusDetector | None:
        return self.detectors.get(bus.path)

    def _remember_level(
        self, channel_path: str, position: float | None, *, settled: bool = False
    ) -> None:
        """Track the last level a fader *rested* at, not the steps of a fade or drag.

        A position counts once it has been held for LEVEL_HOLD_SECONDS; so after a fade or
        a drag down to -inf, turn_on restores the level from before it, not -80 dB.
        """
        if position is None:
            return
        now = time.monotonic()
        previous = self._level_candidate.get(channel_path)
        if previous is not None and now - previous[1] >= LEVEL_HOLD_SECONDS:
            self._keep_level(channel_path, previous[0])
        self._level_candidate[channel_path] = (
            position,
            now - LEVEL_HOLD_SECONDS if settled else now,
        )
        if settled:
            self._keep_level(channel_path, position)

    def _keep_level(self, channel_path: str, position: float) -> None:
        if position > 0 and position_to_db(position) > MIN_DB:
            self._last_level[channel_path] = position

    def last_level(self, channel: Channel) -> float | None:
        """The last fader position above -inf this channel rested at."""
        candidate = self._level_candidate.get(channel.path)
        if candidate is not None and time.monotonic() - candidate[1] >= LEVEL_HOLD_SECONDS:
            self._keep_level(channel.path, candidate[0])
        return self._last_level.get(channel.path)

    def stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        for task in self._fades.values():
            task.cancel()
        self._fades.clear()
        if self._flush_handle is not None:
            self._flush_handle.cancel()
            self._flush_handle = None
        self._pending.clear()

    def _queue(self, listener: Listener) -> None:
        self._pending[id(listener)] = listener
        if self._flush_handle is None:
            self._flush_handle = asyncio.get_running_loop().call_later(
                COALESCE_SECONDS, self._flush
            )

    def _flush(self) -> None:
        self._flush_handle = None
        pending, self._pending = self._pending, {}
        for key, listener in pending.items():
            try:
                listener()
            except Exception:
                if key not in self._failing:  # log once per listener until it recovers
                    self._failing.add(key)
                    _LOGGER.exception("Entity update failed")
            else:
                self._failing.discard(key)

    def _on_connection(self, connected: bool) -> None:
        # Log each outage once (warning) and its end once (Quality Scale: log-when-unavailable).
        now = dt_util.utcnow()
        if not connected and not self._offline_logged:
            self._offline_logged = True
            self.offline_since = now
            self.last_error = reason_text(self.client.last_disconnect_reason)
            # The library logs its retries at debug level; this is the one warning.
            _LOGGER.warning(
                "Lost the connection to the StudioLive console at %s: %s. Its entities are "
                "unavailable until it reconnects",
                self.client.host,
                self.last_error,
            )
        elif connected and self._offline_logged:
            self._offline_logged = False
            down = (now - self.offline_since) if self.offline_since else None
            if self.offline_since is not None:
                self.disconnects.append(
                    {
                        "disconnected": self.offline_since.isoformat(),
                        "reconnected": now.isoformat(),
                        "seconds": round(down.total_seconds(), 1) if down else None,
                    }
                )
            self.offline_since = None
            self.connected_since = now
            attempts = self.client.reconnect_attempts
            _LOGGER.info(
                "Reconnected to the StudioLive console at %s after %s (%s attempt%s)",
                self.client.host,
                _duration(down),
                attempts,
                "" if attempts == 1 else "s",
            )
        elif connected:
            self.connected_since = self.connected_since or now
        for listener in list(self.connection_listeners):
            listener(connected)
        self._notify_all()

    def _on_change(self, path: str, value: Any) -> None:
        if not path:  # full state reload
            self._notify_all()
            return
        if path.endswith("/volume") and isinstance(value, int | float):
            self._remember_level(path.removesuffix("/volume"), float(value))
        for listener in self._path_listeners.get(path, ()):
            self._queue(listener)

    def _notify_all(self) -> None:
        for listeners in list(self._path_listeners.values()):
            for listener in listeners:
                self._queue(listener)
        for listener in self._all_listeners:
            self._queue(listener)

    def listen(self, paths: list[str] | None, listener: Listener) -> Callable[[], None]:
        """Call ``listener`` when any of ``paths`` changes (None: any full refresh)."""
        if paths is None:
            self._all_listeners.append(listener)
            return lambda: self._all_listeners.remove(listener)
        for p in paths:
            self._path_listeners[p].append(listener)

        def _remove() -> None:
            for p in paths:
                self._path_listeners[p].remove(listener)

        return _remove

    # ------------------------------------------------------------------ fades
    def _fade_key(self, channel: Channel) -> str:
        partner = self.linked_partner(channel)
        if partner is not None and partner.number < channel.number:
            return partner.path
        return channel.path

    def start_fade(self, channel: Channel, fade: Coroutine[Any, Any, None]) -> asyncio.Task[None]:
        """Run a fade in the background, replacing any fade on the same channel."""
        self.cancel_fade(channel)
        key = self._fade_key(channel)
        task = asyncio.get_running_loop().create_task(fade, name=f"StudioLive fade {key}")
        self._fades[key] = task

        def _done(t: asyncio.Task[None]) -> None:
            if self._fades.get(key) is t:
                del self._fades[key]
            if not t.cancelled() and (err := t.exception()) is not None:
                _LOGGER.warning("Fade on %s stopped: %s", key, err)

        task.add_done_callback(_done)
        return task

    def cancel_fade(self, channel: Channel) -> None:
        """Stop a running fade on ``channel`` (or its linked side)."""
        task = self._fades.pop(self._fade_key(channel), None)
        if task is not None:
            task.cancel()

    # ---------------------------------------------------------------- devices
    @property
    def console_name(self) -> str:
        return str(self.client.get("global/devicename") or self.client.model or "StudioLive")

    def console_device_info(self) -> DeviceInfo:
        client = self.client
        return DeviceInfo(
            identifiers={(DOMAIN, self.serial)},
            manufacturer="PreSonus",
            model=client.model,
            name=self.console_name,
            serial_number=self.serial,
            sw_version=client.firmware,
            configuration_url="https://www.presonus.com/",
        )

    def layout_signature(self) -> tuple[object, ...]:
        """Channel counts and stereo links: a change means entities must be rebuilt."""
        # only channel types that have entities: an input link changes nothing here
        counts = tuple(
            (kind, self.client.channel_count(kind)) for kind in CHANNEL_KINDS if kind in self.kinds
        )
        links = tuple(
            f"{kind}/ch{n}"
            for kind, count in counts
            if kind in ("aux", "fxbus", "sub", "line")
            for n in range(1, min(count, MAX_CHANNELS.get(kind, 0)) + 1)
            if self.client.is_linked(f"{kind}/ch{n}")
        )
        return counts, links

    def layout_paths(self) -> list[str]:
        """State paths whose change can alter :meth:`layout_signature`."""
        return [
            f"{kind}/ch{n}/link"
            for kind in ("aux", "fxbus", "sub", "line")
            if kind in self.kinds
            for n in range(1, min(self.client.channel_count(kind), MAX_CHANNELS.get(kind, 0)) + 1)
        ]

    def bus_of(self, channel: Channel) -> Channel | None:
        """The output bus (odd side of a linked pair) that ``channel`` belongs to, if any."""
        if channel.kind not in BUS_KINDS:
            return None
        partner = self.linked_partner(channel)
        if partner is not None and partner.number < channel.number:
            return partner
        return channel

    def bus_device_id(self, bus: Channel) -> str:
        return f"{self.serial}_bus_{bus.kind}_{bus.number}"

    def bus_device_name(self, bus: Channel) -> str:
        """The bus's console name ("Monitors"), else its label ("Aux 5/6", "Main")."""
        if (name := self.custom_name(bus)) is not None:
            return name
        partner = self.linked_partner(bus)
        base = self.base_label(bus)
        return f"{base}/{partner.number}" if partner is not None else base

    def bus_device_info(self, bus: Channel) -> DeviceInfo:
        partner = self.linked_partner(bus)
        model = f"{self.base_label(bus)}/{partner.number}" if partner else self.base_label(bus)
        return DeviceInfo(
            identifiers={(DOMAIN, self.bus_device_id(bus))},
            manufacturer="PreSonus",
            model=f"Output bus {model}",
            name=self.bus_device_name(bus),
            # via_device (identifier) is deprecated for device creation in HA 2027.8
            **({"via_device_id": self.console_device_id} if self.console_device_id else {}),
        )

    def bus_device_ids(self) -> set[str]:
        """Device identifiers of the buses that get entities now."""
        buses = {self.bus_of(ch) for kind in BUS_KINDS for ch in self.channels(kind)}
        return {self.bus_device_id(bus) for bus in buses if bus is not None}

    # ------------------------------------------------------------------ model
    def channels(self, kind: str) -> list[Channel]:
        if kind not in self.kinds:
            return []
        count = self.client.channel_count(kind)
        limit = MAX_CHANNELS.get(kind, 0)
        if count > limit:
            _LOGGER.warning(
                "Console reports %s %s channels; using the first %s", count, kind, limit
            )
            count = limit
        return [Channel(kind, n) for n in range(1, count + 1)]

    def all_channels(self) -> list[Channel]:
        return [ch for kind in CHANNEL_KINDS for ch in self.channels(kind)]

    def base_label(self, channel: Channel) -> str:
        """'Aux 5', 'Ch 3' or 'Main'."""
        prefix = CHANNEL_KINDS.get(channel.kind, channel.kind)
        return prefix if channel.kind in ("main", "talkback") else f"{prefix} {channel.number}"

    def custom_name(self, channel: Channel) -> str | None:
        """The name given on the console, or None while it has its default name."""
        prefix = CHANNEL_KINDS.get(channel.kind, channel.kind)
        base = self.base_label(channel)
        name = self.client.channel_name(channel.path)
        generic = {
            None,
            base,
            f"{prefix}{channel.number}",
            f"Ch. {channel.number}",
            f"{prefix} {channel.number}",
        }
        return None if name in generic else name

    def label(self, channel: Channel) -> str:
        """Human label, e.g. 'Aux 5 Monitors' or 'Main'."""
        base = self.base_label(channel)
        name = self.custom_name(channel)
        return base if name is None else f"{base} {name}"

    def linked_partner(self, channel: Channel) -> Channel | None:
        """For a linked odd/even bus pair, return the other side."""
        if channel.kind not in ("aux", "fxbus", "sub", "line") or not self.client.is_linked(
            channel.path
        ):
            return None
        other = channel.number + 1 if channel.number % 2 else channel.number - 1
        return Channel(channel.kind, other)
