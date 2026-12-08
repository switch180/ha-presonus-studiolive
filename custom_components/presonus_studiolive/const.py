"""Constants for the PreSonus StudioLive integration."""

from __future__ import annotations

from typing import Any, Final

from homeassistant.util.hass_dict import HassKey

DOMAIN: Final = "presonus_studiolive"
DEFAULT_PORT: Final = 53000

CONF_VOLUME_STEP: Final = "volume_step_db"
CONF_SEND_ENTITIES: Final = "send_entities"
# Signal and clip binary sensors per output bus (off by default), from the meters.
CONF_SIGNAL_SENSORS: Final = "signal_sensors"
CONF_SIGNAL_DBFS: Final = "signal_threshold_dbfs"
CONF_SIGNAL_ON_DELAY: Final = "signal_on_delay"
CONF_SIGNAL_OFF_HOLD: Final = "signal_off_hold"
CONF_CLIP_DBFS: Final = "clip_threshold_dbfs"
CONF_CLIP_HOLD: Final = "clip_hold"
DEFAULT_SIGNAL_DBFS: Final = -50.0
DEFAULT_SIGNAL_ON_DELAY: Final = 1
DEFAULT_SIGNAL_OFF_HOLD: Final = 30
DEFAULT_CLIP_DBFS: Final = -0.5
DEFAULT_CLIP_HOLD: Final = 30
# YAML-only (configuration.yaml): level a bus turned on at -inf starts at, if its previous
# level is unknown. Clamped to the entry's "max level at 100%".
CONF_TURN_ON_DEFAULT_DB: Final = "turn_on_default_db"
DEFAULT_TURN_ON_DB: Final = -40.0
YAML_SETTINGS: Final[HassKey[dict[str, Any]]] = HassKey(f"{DOMAIN}_yaml")
# Option (off by default): a Repairs issue when the console has been offline this long.
CONF_OUTAGE_REPAIR: Final = "outage_repair"
OUTAGE_REPAIR_AFTER_MINUTES: Final = 15
# Scene entities for the loaded project's scenes (on by default).
CONF_SCENE_ENTITIES: Final = "scene_entities"
DEFAULT_SCENE_ENTITIES: Final = True
# Entity selection: Main, the aux buses and mute groups are always created.
CONF_INPUTS: Final = "include_inputs"
CONF_FX: Final = "include_fx"
CONF_SUBGROUPS: Final = "include_subgroups"
CONF_DCAS: Final = "include_dcas"
ALWAYS_KINDS: Final = frozenset({"main", "aux"})
OPTIONAL_KINDS: Final[dict[str, frozenset[str]]] = {
    CONF_INPUTS: frozenset({"line", "return", "talkback"}),
    CONF_FX: frozenset({"fxbus", "fxreturn"}),
    CONF_SUBGROUPS: frozenset({"sub"}),
    CONF_DCAS: frozenset({"filtergroup"}),
}
DEFAULT_VOLUME_STEP: Final = 1.0
# Media player volume 100% = this fader level in dB (unity by default, for safety).
CONF_MAX_DB: Final = "max_level_db"
DEFAULT_MAX_DB: Final = 0.0
MIN_MAX_DB: Final = -30.0
# Media player on/off = unmute/mute (state off while muted, playing otherwise).
CONF_POWER_MUTE: Final = "power_is_mute"
DEFAULT_POWER_MUTE: Final = True

MIN_DB: Final = -84.0
MAX_DB: Final = 10.0

# Channel kinds, in display order, with labels.
CHANNEL_KINDS: Final[dict[str, str]] = {
    "line": "Ch",
    "return": "Return",
    "fxreturn": "FX Return",
    "talkback": "Talkback",
    "aux": "Aux",
    "fxbus": "FX",
    "sub": "Subgroup",
    "main": "Main",
    "filtergroup": "DCA",
}
# Input channel kinds (Fat Channel, high-pass, routing, pan entities).
INPUT_KINDS: Final = frozenset({"line", "return", "fxreturn", "talkback"})
# Buses that get a media_player wrapper.
BUS_KINDS: Final = ("main", "aux", "fxbus", "sub")

CARD_URL: Final = "/presonus_studiolive/studiolive-mixer-card.js"
