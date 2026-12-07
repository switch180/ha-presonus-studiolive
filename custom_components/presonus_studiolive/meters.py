"""Live meters: streamed to the mixer card over the websocket, never written as entity states.

The console sends meter frames about 20 times a second. They feed two consumers:

* a :class:`aiostudiolive.MeterSmoother` (display ballistics, at most 20 updates a second)
  whose output goes only to websocket subscribers, i.e. the mixer card;
* a :class:`aiostudiolive.MeterTracker` that the optional meter sensors sample once a second.

Nothing here touches the state machine, so meter levels never reach the recorder.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

import voluptuous as vol
from aiostudiolive import MeterFrame, MeterSmoother, MeterTracker, StudioLiveClient
from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

WS_SUBSCRIBE = f"{DOMAIN}/subscribe_meters"
MAX_RATE_HZ = 20.0
SENSOR_INTERVAL = timedelta(seconds=1)
MAX_PATHS = 256

type MeterLevels = dict[str, tuple[float, float]]


@dataclass(eq=False)
class _Subscriber:
    """One websocket subscription; sends only levels that changed since its last message."""

    send: Callable[[dict[str, list[float]]], None]
    paths: frozenset[str] | None
    last: dict[str, tuple[float, float]] = field(default_factory=dict)

    def push(self, levels: MeterLevels) -> None:
        changed = {
            path: [lvl, peak]
            for path, (lvl, peak) in levels.items()
            if (self.paths is None or path in self.paths) and self.last.get(path) != (lvl, peak)
        }
        if changed:
            self.last.update((p, (v[0], v[1])) for p, v in changed.items())
            self.send(changed)


# Websocket subscribers per config entry id. Kept at domain level so a subscription survives a
# reload of its entry (the new MeterHub picks it up).
SUBSCRIBERS: HassKey[dict[str, set[_Subscriber]]] = HassKey(f"{DOMAIN}_meter_subscribers")


class MeterHub:
    """Receives meter frames for one console and fans them out at bounded rates."""

    def __init__(self, hass: HomeAssistant, client: StudioLiveClient, entry_id: str) -> None:
        self.hass = hass
        self.client = client
        self.entry_id = entry_id
        self.tracker = MeterTracker()
        self._smoother = MeterSmoother(max_rate_hz=MAX_RATE_HZ)
        self.latest: MeterLevels = {}
        # peaks of the last sensor window (1 s), keyed by path
        self.window: dict[str, float] = {}
        self._sensor_listeners: set[CALLBACK_TYPE] = set()
        self._sample_unsub: CALLBACK_TYPE | None = None
        self.running = False

    async def start(self) -> None:
        try:
            await self.client.subscribe_meters(self._on_frame)
        except OSError as err:
            # Controls still work without meters; don't fail the entry.
            _LOGGER.warning("Live meters unavailable: %s", err)
            return
        self.running = True

    async def stop(self) -> None:
        if self._sample_unsub is not None:
            self._sample_unsub()
            self._sample_unsub = None
        self._sensor_listeners.clear()
        if self.running:
            self.running = False
            await self.client.unsubscribe_meters()

    @callback
    def _on_frame(self, frame: MeterFrame) -> None:
        self.tracker.feed(frame)
        subscribers = self.hass.data.get(SUBSCRIBERS, {}).get(self.entry_id)
        if not subscribers:
            self.latest = {}
            return
        levels = frame.by_path()
        if not levels:
            return
        out = self._smoother.update(levels, time.monotonic())
        if out is None:
            return
        self.latest = out
        for sub in list(subscribers):
            sub.push(out)

    # -------------------------------------------------------------- sensors
    @callback
    def listen_sensor(self, listener: CALLBACK_TYPE) -> CALLBACK_TYPE:
        """Call ``listener`` once a second with a fresh :attr:`window`."""
        self._sensor_listeners.add(listener)
        if self._sample_unsub is None:
            self.tracker.snapshot()  # start a fresh window
            self._sample_unsub = async_track_time_interval(
                self.hass, self._sample, SENSOR_INTERVAL, name="StudioLive meter sensors"
            )

        @callback
        def _remove() -> None:
            self._sensor_listeners.discard(listener)
            if not self._sensor_listeners and self._sample_unsub is not None:
                self._sample_unsub()
                self._sample_unsub = None

        return _remove

    @callback
    def _sample(self, _now: Any = None) -> None:
        self.window = self.tracker.snapshot()
        for listener in list(self._sensor_listeners):
            listener()

    def window_peak(self, path: str) -> float | None:
        """Peak of the last window; ``main/ch1`` resolves to max(L, R)."""
        if path in self.window:
            return self.window[path]
        sides = [self.window[k] for k in (f"{path}/L", f"{path}/R") if k in self.window]
        return max(sides) if sides else None


# ------------------------------------------------------------------ websocket
@callback
def async_register_websocket(hass: HomeAssistant) -> None:
    hass.data.setdefault(SUBSCRIBERS, {})
    websocket_api.async_register_command(hass, ws_subscribe_meters)


def _resolve_entry_id(hass: HomeAssistant, msg: dict[str, Any]) -> str | None:
    if "entry_id" in msg:
        entry_id = msg["entry_id"]
        entry = hass.config_entries.async_get_entry(entry_id)
        return entry_id if entry is not None and entry.domain == DOMAIN else None
    reg_entry = er.async_get(hass).async_get(msg["entity_id"])
    if reg_entry is None or reg_entry.platform != DOMAIN:
        return None
    return reg_entry.config_entry_id


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_SUBSCRIBE,
        vol.Exclusive("entry_id", "target"): vol.All(str, vol.Length(min=1)),
        vol.Exclusive("entity_id", "target"): vol.All(str, vol.Length(min=1)),
        vol.Optional("paths"): vol.All(
            [vol.All(str, vol.Length(max=64))], vol.Length(max=MAX_PATHS)
        ),
    }
)
@callback
def ws_subscribe_meters(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Stream ``{path: [level_db, peak_db]}`` (changed paths only) at up to 20 Hz."""
    if "entry_id" not in msg and "entity_id" not in msg:
        connection.send_error(msg["id"], websocket_api.ERR_INVALID_FORMAT, "entry_id or entity_id")
        return
    entry_id = _resolve_entry_id(hass, msg)
    entry = hass.config_entries.async_get_entry(entry_id) if entry_id else None
    if entry is None or entry.state is not ConfigEntryState.LOADED:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Console not found")
        return

    msg_id = msg["id"]
    paths = msg.get("paths")

    @callback
    def _send(levels: dict[str, list[float]]) -> None:
        connection.send_message(websocket_api.event_message(msg_id, levels))

    sub = _Subscriber(_send, frozenset(paths) if paths is not None else None)
    subscribers = hass.data[SUBSCRIBERS].setdefault(entry.entry_id, set())
    subscribers.add(sub)

    @callback
    def _unsubscribe() -> None:
        subscribers.discard(sub)
        if not subscribers and hass.data[SUBSCRIBERS].get(entry.entry_id) is subscribers:
            del hass.data[SUBSCRIBERS][entry.entry_id]

    connection.subscriptions[msg_id] = _unsubscribe
    connection.send_result(msg_id)
    meters: MeterHub | None = getattr(entry.runtime_data, "meters", None)
    if meters is not None and meters.latest:
        sub.push(meters.latest)
