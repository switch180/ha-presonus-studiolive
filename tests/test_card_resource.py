"""The mixer card is a dashboard resource, so it loads like other custom cards."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from homeassistant.components.lovelace.const import LOVELACE_DATA
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.presonus_studiolive.card import LOCAL_URL, async_register_card
from custom_components.presonus_studiolive.const import CARD_URL, DOMAIN


def _ours(hass: HomeAssistant) -> list[dict]:
    return [
        i
        for i in hass.data[LOVELACE_DATA].resources.async_items()
        if i["url"].split("?")[0] in (CARD_URL, LOCAL_URL)
    ]


async def test_card_added_once_and_updated(hass: HomeAssistant) -> None:
    assert await async_setup_component(hass, "lovelace", {})
    assert await async_setup_component(hass, DOMAIN, {})
    await hass.async_block_till_done()
    items = _ours(hass)
    assert len(items) == 1
    assert items[0]["type"] == "module"
    assert "?v=" in items[0]["url"]
    await async_register_card(hass, "9.9.9")  # an upgrade: same resource, new version
    items = _ours(hass)
    assert len(items) == 1
    assert items[0]["url"].endswith("?v=9.9.9")
    await async_register_card(hass, "9.9.9")  # unchanged: nothing written
    assert len(_ours(hass)) == 1


async def test_yaml_mode_resources_left_alone(hass: HomeAssistant) -> None:
    assert await async_setup_component(
        hass, "lovelace", {"lovelace": {"resource_mode": "yaml", "resources": []}}
    )
    assert await async_setup_component(hass, DOMAIN, {})
    await hass.async_block_till_done()
    assert _ours(hass) == []


async def test_removing_last_console_removes_card(hass: HomeAssistant) -> None:
    assert await async_setup_component(hass, "lovelace", {})
    entry = MockConfigEntry(domain=DOMAIN, unique_id="X", data={"host": "127.0.0.1"})
    entry.add_to_hass(hass)  # not set up: removing still runs async_remove_entry
    await async_register_card(hass, "1.0.0")
    assert len(_ours(hass)) == 1
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert _ours(hass) == []


async def _lovelace(hass: HomeAssistant):  # type: ignore[no-untyped-def]
    assert await async_setup_component(hass, "lovelace", {})
    res = hass.data[LOVELACE_DATA].resources
    await res.async_get_info()
    return res


async def test_adopts_hand_added_and_removes_duplicates(hass: HomeAssistant) -> None:
    res = await _lovelace(hass)
    await res.async_create_item({"res_type": "js", "url": CARD_URL})  # hand-added, unversioned
    await res.async_create_item({"res_type": "module", "url": f"{CARD_URL}?v=0.1"})
    other = await res.async_create_item({"res_type": "module", "url": "/local/other-card.js"})
    await async_register_card(hass, "2.0.0")
    items = _ours(hass)
    assert len(items) == 1
    assert items[0]["url"].endswith("?v=2.0.0")
    assert items[0]["type"] == "module"
    urls = [i["url"] for i in res.async_items()]
    assert other["url"] in urls  # the user's own resources are untouched


async def test_resource_kept_while_a_console_remains(hass: HomeAssistant) -> None:
    await _lovelace(hass)
    first = MockConfigEntry(domain=DOMAIN, unique_id="A", data={"host": "10.0.0.1"})
    second = MockConfigEntry(domain=DOMAIN, unique_id="B", data={"host": "10.0.0.2"})
    first.add_to_hass(hass)
    second.add_to_hass(hass)
    await async_register_card(hass, "1.0.0")
    await hass.config_entries.async_remove(first.entry_id)
    await hass.async_block_till_done()
    assert len(_ours(hass)) == 1
    await hass.config_entries.async_remove(second.entry_id)
    await hass.async_block_till_done()
    assert _ours(hass) == []


async def test_ignored_discovery_does_not_keep_resource(hass: HomeAssistant) -> None:
    from homeassistant.config_entries import SOURCE_IGNORE

    await _lovelace(hass)
    real = MockConfigEntry(domain=DOMAIN, unique_id="A", data={"host": "10.0.0.1"})
    ignored = MockConfigEntry(domain=DOMAIN, unique_id="B", source=SOURCE_IGNORE, data={})
    real.add_to_hass(hass)
    ignored.add_to_hass(hass)
    await async_register_card(hass, "1.0.0")
    await hass.config_entries.async_remove(real.entry_id)
    await hass.async_block_till_done()
    assert _ours(hass) == []


async def test_broken_resource_store_does_not_fail(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    from homeassistant.components.lovelace.resources import ResourceStorageCollection

    from custom_components.presonus_studiolive.card import async_unregister_card

    await _lovelace(hass)
    with patch.object(
        ResourceStorageCollection, "async_get_info", side_effect=RuntimeError("corrupt")
    ):
        await async_register_card(hass, "1.0.0")
        await async_unregister_card(hass)
    assert "Could not add the mixer card" in caplog.text
    assert "Could not remove the mixer card" in caplog.text


async def test_without_frontend(hass: HomeAssistant) -> None:
    """No frontend (e.g. a headless install): no injected script, the resource still works."""
    await _lovelace(hass)
    with patch("custom_components.presonus_studiolive.card.add_extra_js_url") as inject:
        if "frontend" in hass.config.components:
            hass.config.components.remove("frontend")
        await async_register_card(hass, "1.0.0")
    inject.assert_not_called()
    assert len(_ours(hass)) == 1


async def test_served_from_local_once_www_exists(hass: HomeAssistant, tmp_path) -> None:  # type: ignore[no-untyped-def]
    """config/www is served by HA from the start of boot; the card is copied there."""
    from pathlib import Path

    from custom_components.presonus_studiolive.card import async_unregister_card

    await _lovelace(hass)
    www = Path(hass.config.path("www"))
    await hass.async_add_executor_job(lambda: www.mkdir(exist_ok=True))
    mine = www / "presonus_studiolive" / "mine.txt"
    with patch("custom_components.presonus_studiolive.card._local_served", return_value=True):
        await async_register_card(hass, "3.0.0")
    await hass.async_add_executor_job(mine.write_text, "keep me")
    assert _ours(hass)[0]["url"] == f"{LOCAL_URL}?v=3.0.0"
    copied = www / "presonus_studiolive" / "studiolive-mixer-card.js"
    assert await hass.async_add_executor_job(copied.is_file)
    await async_unregister_card(hass)
    assert not await hass.async_add_executor_job(copied.exists)
    assert await hass.async_add_executor_job(mine.exists)  # the user's file stays
    assert _ours(hass) == []


async def test_first_run_without_local_route_uses_integration_path(hass: HomeAssistant) -> None:
    await _lovelace(hass)
    target = "custom_components.presonus_studiolive.card._local_served"
    with patch(target, return_value=False):
        await async_register_card(hass, "3.0.0")
    assert _ours(hass)[0]["url"] == f"{CARD_URL}?v=3.0.0"  # /local not served yet
    with patch(target, return_value=True):
        await async_register_card(hass, "3.0.0")  # next start: /local is served
    assert _ours(hass)[0]["url"] == f"{LOCAL_URL}?v=3.0.0"


async def test_copy_failure_falls_back(hass: HomeAssistant) -> None:
    await _lovelace(hass)
    with (
        patch("custom_components.presonus_studiolive.card._local_served", return_value=True),
        patch(
            "custom_components.presonus_studiolive.card._copy_to_www",
            side_effect=OSError("read-only"),
        ),
    ):
        await async_register_card(hass, "3.0.0")
    assert _ours(hass)[0]["url"] == f"{CARD_URL}?v=3.0.0"


def test_copy_is_atomic_and_refuses_symlinked_folder(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from custom_components.presonus_studiolive.card import (
        CARD_FILE,
        _copy_to_www,
        _remove_from_www,
    )

    _copy_to_www(tmp_path)
    target = tmp_path / "presonus_studiolive" / CARD_FILE.name
    assert target.read_bytes() == CARD_FILE.read_bytes()
    assert target.stat().st_mode & 0o777 == 0o644  # readable by others (e.g. Samba)
    elsewhere = tmp_path / "elsewhere.js"
    elsewhere.write_text("not ours")
    target.unlink()
    target.symlink_to(elsewhere)
    _copy_to_www(tmp_path)  # replaces the link, doesn't write through it
    assert not target.is_symlink()
    assert elsewhere.read_text() == "not ours"
    _remove_from_www(tmp_path)
    assert not (tmp_path / "presonus_studiolive").exists()
    linked = tmp_path / "linked"
    linked.mkdir()
    other = tmp_path / "www2"
    other.mkdir()
    (other / "presonus_studiolive").symlink_to(linked)
    with pytest.raises(OSError):  # noqa: PT011
        _copy_to_www(other)


async def test_concurrent_registration_creates_one_resource(hass: HomeAssistant) -> None:
    import asyncio

    await _lovelace(hass)
    await asyncio.gather(*(async_register_card(hass, "4.0.0") for _ in range(3)))
    assert len(_ours(hass)) == 1
