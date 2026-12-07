"""Constants for the PreSonus StudioLive integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "presonus_studiolive"
DEFAULT_PORT: Final = 53000

CONF_VOLUME_STEP: Final = "volume_step_db"
CONF_SEND_ENTITIES: Final = "send_entities"
DEFAULT_VOLUME_STEP: Final = 1.0
# Media player volume 100% = this fader level in dB (unity by default, for safety).
CONF_MAX_DB: Final = "max_level_db"
DEFAULT_MAX_DB: Final = 0.0
MIN_MAX_DB: Final = -30.0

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
# Buses that get a media_player wrapper.
BUS_KINDS: Final = ("main", "aux", "fxbus", "sub")

CARD_URL: Final = "/presonus_studiolive/studiolive-mixer-card.js"
