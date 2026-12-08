"""The mixer card is a dashboard resource, so it loads like other custom cards."""

from __future__ import annotations

from homeassistant.components.lovelace.const import LOVELACE_DATA
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.presonus_studiolive.card import async_register_card
from custom_components.presonus_studiolive.const import CARD_URL, DOMAIN


def _ours(hass: HomeAssistant) -> list[dict]:
    return [
        i for i in hass.data[LOVELACE_DATA].resources.async_items() if i["url"].startswith(CARD_URL)
    ]


async def test_card_added_once_and_updated(hass: HomeAssistant) -> None:
    assert await async_setup_component(hass, "lovelace", {})
    assert await async_setup_component(hass, DOMAIN, {})
    await hass.async_block_till_done()
    items = _ours(hass)
    assert len(items) == 1
    assert items[0]["type"] == "module"
    assert items[0]["url"].startswith(f"{CARD_URL}?v=")
    await async_register_card(hass, "9.9.9")  # an upgrade: same resource, new version
    items = _ours(hass)
    assert len(items) == 1
    assert items[0]["url"] == f"{CARD_URL}?v=9.9.9"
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
