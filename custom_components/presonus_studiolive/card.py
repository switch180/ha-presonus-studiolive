"""Load the bundled mixer card the way other custom cards load: as a dashboard resource.

Dashboards fetch their resources every time they load, also after Home Assistant restarts
or the browser reconnects. A script injected only at startup (``add_extra_js_url``) is
missed by a page that loaded while Home Assistant was starting, so the card would show
"Configuration error" until a full reload. The injected script stays as a fallback for
dashboards whose resources are managed in YAML.
"""

from __future__ import annotations

import logging

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.lovelace.const import LOVELACE_DATA
from homeassistant.core import HomeAssistant

from .const import CARD_URL

_LOGGER = logging.getLogger(__name__)


def _is_ours(item: dict) -> bool:
    return str(item.get("url", "")).split("?", 1)[0] == CARD_URL


async def async_register_card(hass: HomeAssistant, version: str) -> None:
    url = f"{CARD_URL}?v={version}"  # a new version makes browsers fetch the new card
    if "frontend" in hass.config.components:
        add_extra_js_url(hass, url)
    lovelace = hass.data.get(LOVELACE_DATA)
    if lovelace is None or lovelace.resource_mode != "storage":
        return  # YAML-managed resources: the injected script is all we can do
    resources = lovelace.resources
    await resources.async_get_info()  # loads the stored resources
    ours = [item for item in resources.async_items() if _is_ours(item)]
    try:
        if not ours:
            await resources.async_create_item({"res_type": "module", "url": url})
        elif ours[0]["url"] != url:
            await resources.async_update_item(ours[0]["id"], {"res_type": "module", "url": url})
    except Exception:
        _LOGGER.exception("Could not add the mixer card to the dashboard resources")


async def async_unregister_card(hass: HomeAssistant) -> None:
    """Remove the card's resource when the last console is removed."""
    lovelace = hass.data.get(LOVELACE_DATA)
    if lovelace is None or lovelace.resource_mode != "storage":
        return
    await lovelace.resources.async_get_info()
    for item in list(lovelace.resources.async_items()):
        if _is_ours(item):
            await lovelace.resources.async_delete_item(item["id"])
