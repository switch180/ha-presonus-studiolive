"""Connection hub: owns the aiostudiolive client and dispatches updates to entities."""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from aiostudiolive import StudioLiveClient

from .const import CHANNEL_KINDS

_LOGGER = logging.getLogger(__name__)

Listener = Callable[[], None]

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
    _path_listeners: dict[str, list[Listener]] = field(default_factory=lambda: defaultdict(list))
    _all_listeners: list[Listener] = field(default_factory=list)
    _unsubs: list[Callable[[], None]] = field(default_factory=list)
    _pending: dict[int, Listener] = field(default_factory=dict)
    _flush_handle: asyncio.TimerHandle | None = None

    def start(self) -> None:
        self._unsubs.append(self.client.on_change(self._on_change))
        self._unsubs.append(self.client.on_connection(lambda _c: self._notify_all()))

    def stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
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
        for listener in pending.values():
            try:
                listener()
            except Exception:
                _LOGGER.exception("Entity update failed")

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

    # ------------------------------------------------------------------ model
    def channels(self, kind: str) -> list[Channel]:
        count = self.client.channel_count(kind)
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
