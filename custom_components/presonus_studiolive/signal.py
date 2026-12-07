"""Signal-present and clip detectors per output bus, fed by the 1 s meter windows.

One detector per bus is shared by the Signal/Clip binary sensors and the bus media player
(playing vs idle), so they always agree. Only edges are reported, so the recorder sees a
handful of state changes; no meter level is ever stored.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from .const import (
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


@dataclass(frozen=True, slots=True)
class DetectorConfig:
    signal_dbfs: float = DEFAULT_SIGNAL_DBFS
    on_delay: float = DEFAULT_SIGNAL_ON_DELAY
    off_hold: float = DEFAULT_SIGNAL_OFF_HOLD
    clip_dbfs: float = DEFAULT_CLIP_DBFS
    clip_hold: float = DEFAULT_CLIP_HOLD

    @classmethod
    def from_options(cls, options: Mapping[str, Any]) -> DetectorConfig | None:
        """The detector settings, or None when signal sensing is off in the options."""
        if not options.get(CONF_SIGNAL_SENSORS):
            return None
        return cls(
            signal_dbfs=float(options.get(CONF_SIGNAL_DBFS, DEFAULT_SIGNAL_DBFS)),
            on_delay=float(options.get(CONF_SIGNAL_ON_DELAY, DEFAULT_SIGNAL_ON_DELAY)),
            off_hold=float(options.get(CONF_SIGNAL_OFF_HOLD, DEFAULT_SIGNAL_OFF_HOLD)),
            clip_dbfs=float(options.get(CONF_CLIP_DBFS, DEFAULT_CLIP_DBFS)),
            clip_hold=float(options.get(CONF_CLIP_HOLD, DEFAULT_CLIP_HOLD)),
        )


@dataclass(slots=True)
class BusDetector:
    """Signal (on delay, off hold) and clip (latched) state of one bus."""

    cfg: DetectorConfig
    signal: bool = False
    clip: bool = False
    _above_since: float | None = field(default=None, repr=False)
    _last_above: float | None = field(default=None, repr=False)
    _last_clip: float | None = field(default=None, repr=False)

    def update(self, peak: float | None, now: float) -> bool:
        """Feed the peak of the last 1 s window; True when signal or clip changed."""
        before = (self.signal, self.clip)
        self.signal = self._signal(peak, now)
        self.clip = self._clip(peak, now)
        return (self.signal, self.clip) != before

    def _signal(self, peak: float | None, now: float) -> bool:
        if peak is not None and peak >= self.cfg.signal_dbfs:
            if self._above_since is None:
                self._above_since = now
            self._last_above = now
            # each sample covers the last second, so a 1 s delay turns on at once
            return self.signal or now - self._above_since >= self.cfg.on_delay - 1
        self._above_since = None
        if not self.signal:
            return False
        return self._last_above is not None and now - self._last_above < self.cfg.off_hold

    def _clip(self, peak: float | None, now: float) -> bool:
        if peak is not None and peak >= self.cfg.clip_dbfs:
            self._last_clip = now
            return True
        return self._last_clip is not None and now - self._last_clip < self.cfg.clip_hold


def detector_path(bus_path: str) -> str:
    """The pseudo state path entities listen on for detector changes."""
    return f"_detector/{bus_path}"
