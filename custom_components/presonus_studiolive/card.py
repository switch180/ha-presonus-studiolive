"""Load the bundled mixer card the way other custom cards load: as a dashboard resource.

Dashboards fetch their resources every time they load, also after Home Assistant restarts
or the browser reconnects. A script injected only at startup (``add_extra_js_url``) is
missed by a page that loaded while Home Assistant was starting, and so is a file served
from a path the integration registers later in startup: either way the card showed
"Configuration error" until a full reload. The card is therefore copied to config/www and
loaded from /local, which Home Assistant serves from the start of boot. The injected
script stays as a fallback for dashboards whose resources are managed in YAML.
"""

from __future__ import annotations

import asyncio
import contextlib
import filecmp
import logging
import os
import tempfile
from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.lovelace.const import LOVELACE_DATA
from homeassistant.core import HomeAssistant
from homeassistant.util.hass_dict import HassKey

from .const import CARD_URL, DOMAIN

_LOGGER = logging.getLogger(__name__)

CARD_FILE = Path(__file__).parent / "frontend" / "studiolive-mixer-card.js"
# Served by Home Assistant itself from the start of boot (config/www), before any custom
# integration is set up, so a dashboard opened while Home Assistant starts gets the card.
LOCAL_SUBDIR = "presonus_studiolive"
LOCAL_URL = f"/local/{LOCAL_SUBDIR}/{CARD_FILE.name}"


def _is_ours(item: dict) -> bool:
    return str(item.get("url", "")).split("?", 1)[0] in (CARD_URL, LOCAL_URL)


def _copy_to_www(www: Path) -> None:
    """Copy the card into config/www atomically; never write through a symlink."""
    folder = www / LOCAL_SUBDIR
    if folder.is_symlink():
        raise OSError(f"{folder} is a symlink")
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / CARD_FILE.name
    if target.is_file() and not target.is_symlink() and filecmp.cmp(CARD_FILE, target, False):
        return
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".card-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(CARD_FILE.read_bytes())
        os.chmod(tmp, 0o644)  # mkstemp makes it 0600; others (e.g. Samba) must read it
        os.replace(tmp, target)  # atomic; replaces a symlink instead of following it
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def _remove_from_www(www: Path) -> None:
    """Delete only our file, and the folder only if nothing else is in it."""
    folder = www / LOCAL_SUBDIR
    if folder.is_symlink():
        return
    with contextlib.suppress(FileNotFoundError):
        (folder / CARD_FILE.name).unlink()
    with contextlib.suppress(OSError):
        folder.rmdir()  # fails (and is left) when it isn't empty


def _local_served(hass: HomeAssistant) -> bool:
    """Whether the frontend registered /local (it does only if www existed at its start)."""
    app = getattr(getattr(hass, "http", None), "app", None)
    if app is None:
        return False
    return any(getattr(res, "canonical", None) == "/local" for res in app.router.resources())


async def _async_card_base_url(hass: HomeAssistant) -> str:
    """/local when Home Assistant already serves config/www, else the integration's path.

    /local exists only if config/www existed when the frontend started. On a first install
    without it, the card uses the integration's own path until the next restart.
    """
    www = Path(hass.config.path("www"))
    served = _local_served(hass)
    try:
        await hass.async_add_executor_job(_copy_to_www, www)
    except OSError:
        _LOGGER.warning("Could not copy the mixer card to %s; serving it from the integration", www)
        return CARD_URL
    return LOCAL_URL if served else CARD_URL


REGISTER_LOCK: HassKey[asyncio.Lock] = HassKey(f"{DOMAIN}_card_lock")


async def async_register_card(hass: HomeAssistant, version: str, *, inject: bool = True) -> None:
    """Copy the card and add/update its dashboard resource. Safe to call repeatedly."""
    lock = hass.data.setdefault(REGISTER_LOCK, asyncio.Lock())
    async with lock:  # two consoles setting up at once must not both create the resource
        await _async_register_card(hass, version, inject=inject)


async def _async_register_card(hass: HomeAssistant, version: str, *, inject: bool) -> None:
    if inject and "frontend" in hass.config.components:
        add_extra_js_url(hass, f"{CARD_URL}?v={version}")
    # a new version in the URL makes browsers and the apps fetch the new card
    url = f"{await _async_card_base_url(hass)}?v={version}"
    lovelace = hass.data.get(LOVELACE_DATA)
    if lovelace is None or lovelace.resource_mode != "storage":
        return  # YAML-managed resources: the injected script is all we can do
    resources = lovelace.resources
    try:
        await resources.async_get_info()  # loads the stored resources
        ours = [item for item in resources.async_items() if _is_ours(item)]
        if not ours:
            await resources.async_create_item({"res_type": "module", "url": url})
            return
        # adopt the first (also a hand-added or unversioned one), drop duplicates
        first, *extra = ours
        if first["url"] != url or first.get("type") != "module":
            await resources.async_update_item(first["id"], {"res_type": "module", "url": url})
        for item in extra:
            await resources.async_delete_item(item["id"])
    except Exception:
        # a broken resource store must not stop the integration from setting up
        _LOGGER.exception("Could not add the mixer card to the dashboard resources")


async def async_unregister_card(hass: HomeAssistant) -> None:
    """Remove the card's resource and its copy in config/www when the last console goes."""
    await hass.async_add_executor_job(_remove_from_www, Path(hass.config.path("www")))
    lovelace = hass.data.get(LOVELACE_DATA)
    if lovelace is None or lovelace.resource_mode != "storage":
        return
    try:
        await lovelace.resources.async_get_info()
        for item in list(lovelace.resources.async_items()):
            if _is_ours(item):
                await lovelace.resources.async_delete_item(item["id"])
    except Exception:
        _LOGGER.exception("Could not remove the mixer card from the dashboard resources")
