"""Connection hub: owns the aiostudiolive client and dispatches updates to entities."""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from aiostudiolive import StudioLiveClient
from homeassistant.helpers.device_registry import DeviceInfo

from .const import CHANNEL_KINDS, DOMAIN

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

# Console updates can arrive at ~60 Hz while a fader is dragged; entity state writes are
# coalesced to at most this rate (latest value wins).
COALESCE_SECONDS = 0.05


@dataclass(slots=True)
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
    _path_listeners: dict[str, list[Listener]] = field(default_factory=lambda: defaultdict(list))
    _all_listeners: list[Listener] = field(default_factory=list)
    _unsubs: list[Callable[[], None]] = field(default_factory=list)
    _pending: dict[int, Listener] = field(default_factory=dict)
    _flush_handle: asyncio.TimerHandle | None = None
    _failing: set[int] = field(default_factory=set)
    _fades: dict[str, asyncio.Task[None]] = field(default_factory=dict)
    _offline_logged: bool = False

    def start(self) -> None:
        self._unsubs.append(self.client.on_change(self._on_change))
        self._unsubs.append(self.client.on_connection(self._on_connection))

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
        # Log each outage once, and its end once (Quality Scale: log-when-unavailable).
        if not connected and not self._offline_logged:
            self._offline_logged = True
            _LOGGER.info(
                "Lost the connection to the StudioLive console at %s; "
                "its entities are unavailable until it reconnects",
                self.client.host,
            )
        elif connected and self._offline_logged:
            self._offline_logged = False
            _LOGGER.info("Reconnected to the StudioLive console at %s", self.client.host)
        self._notify_all()

    def _on_change(self, path: str, _value: Any) -> None:
        if not path:  # full state reload
            self._notify_all()
            return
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
    def console_device_info(self) -> DeviceInfo:
        client = self.client
        return DeviceInfo(
            identifiers={(DOMAIN, self.serial)},
            manufacturer="PreSonus",
            model=client.model,
            name=client.get("global/devicename") or client.model or "StudioLive",
            serial_number=self.serial,
            sw_version=client.firmware,
            configuration_url="https://www.presonus.com/",
        )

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

    def label(self, channel: Channel) -> str:
        """Human label, e.g. 'Aux 5 Monitors' or 'Main'."""
        prefix = CHANNEL_KINDS.get(channel.kind, channel.kind)
        base = prefix if channel.kind in ("main", "talkback") else f"{prefix} {channel.number}"
        name = self.client.channel_name(channel.path)
        generic = {
            None,
            base,
            f"{prefix}{channel.number}",
            f"Ch. {channel.number}",
            f"{prefix} {channel.number}",
        }
        return base if name in generic else f"{base} {name}"

    def linked_partner(self, channel: Channel) -> Channel | None:
        """For a linked odd/even bus pair, return the other side."""
        if channel.kind not in ("aux", "fxbus", "sub", "line") or not self.client.is_linked(
            channel.path
        ):
            return None
        other = channel.number + 1 if channel.number % 2 else channel.number - 1
        return Channel(channel.kind, other)
