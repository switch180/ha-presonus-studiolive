"""Entity IDs of an entry with default options must not change between versions.

Set UPDATE_SNAPSHOT=1 to rewrite tests/snapshots/default_entity_ids.json after an
intended change, and review the diff.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from aiostudiolive.testing import FakeMixer
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.presonus_studiolive.const import DOMAIN

SNAPSHOT = Path(__file__).parent / "snapshots" / "default_entity_ids.json"


async def test_default_entity_ids(hass: HomeAssistant, mixer: FakeMixer) -> None:
    e = MockConfigEntry(
        domain=DOMAIN,
        unique_id="TEST0001",
        title="Test Mixer",
        data={CONF_HOST: "127.0.0.1", CONF_PORT: mixer.port},
    )
    e.add_to_hass(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    reg = er.async_get(hass)
    current = {
        entry.unique_id: [entry.entity_id, entry.disabled_by is None]
        for entry in er.async_entries_for_config_entry(reg, e.entry_id)
        if not entry.unique_id.startswith("TEST0001_scene_")
    }
    await hass.config_entries.async_unload(e.entry_id)
    await hass.async_block_till_done()
    if os.environ.get("UPDATE_SNAPSHOT"):
        SNAPSHOT.write_text(json.dumps(dict(sorted(current.items())), indent=1) + "\n")
    assert current == json.loads(SNAPSHOT.read_text())
