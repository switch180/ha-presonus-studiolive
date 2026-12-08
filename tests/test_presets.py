"""Project and scene selects: refresh on project change, empty slots, no project."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

import pytest
from aiostudiolive import protocol as p
from aiostudiolive.testing import FakeMixer, default_values
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from pytest_homeassistant_custom_component.common import MockConfigEntry

SCENE = "select.test_mixer_scene"
PROJECT = "select.test_mixer_project"


async def _wait(cond, timeout: float = 3.0) -> None:  # type: ignore[no-untyped-def]
    async with asyncio.timeout(timeout):
        while not cond():
            await asyncio.sleep(0.01)


@pytest.fixture
async def mixer() -> AsyncIterator[FakeMixer]:
    m = FakeMixer()
    m.files["presets/proj"].append({"name": "proj2.proj", "title": "Project 2"})
    m.files["presets/proj"].append({"name": "", "title": "* Empty Location *"})
    m.files["presets/proj"].append({"name": "empty.proj", "title": "* Empty Location *"})
    m.files["presets/proj/proj2.proj"] = [
        {"name": "a.scn", "title": "Show A"},
        {"name": "empty.scn", "title": "* Empty Location *"},
    ]
    await m.start()
    yield m
    await m.stop()


async def test_placeholders_hidden(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    assert hass.states.get(PROJECT).attributes["options"] == ["Project 1", "Project 2"]


async def test_scene_list_follows_project(
    hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer
) -> None:
    assert hass.states.get(SCENE).attributes["options"] == ["Scene 1"]
    await mixer.broadcast("PS", p.encode_ps("presets/loaded_project_name", "proj2"))
    await _wait(lambda: hass.states.get(SCENE).attributes["options"] == ["Show A"])
    await hass.services.async_call(
        "select", "select_option", {"entity_id": SCENE, "option": "Show A"}, blocking=True
    )
    await _wait(lambda: any(p.code == "JM" and b"a.scn" in p.payload for p in mixer.received))


async def test_no_project_loaded(hass: HomeAssistant) -> None:
    from homeassistant.const import CONF_HOST, CONF_PORT

    from custom_components.presonus_studiolive.const import DOMAIN

    values = default_values()
    values["presets/loaded_project_name"] = ""
    values["presets/loaded_scene_name"] = ""
    m = FakeMixer(values)
    await m.start()
    e = MockConfigEntry(
        domain=DOMAIN, unique_id="TEST0001", data={CONF_HOST: "127.0.0.1", CONF_PORT: m.port}
    )
    e.add_to_hass(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    state = hass.states.get("select.studiolive_24r_scene") or next(
        s for s in hass.states.async_all("select") if s.entity_id.endswith("_scene")
    )
    assert state.attributes["options"] == []
    entity = None
    from homeassistant.helpers import entity_platform

    for platform in entity_platform.async_get_platforms(hass, DOMAIN):
        entity = platform.entities.get(state.entity_id) or entity
    with pytest.raises(ServiceValidationError) as exc:
        await entity.async_select_option("anything")
    assert exc.value.translation_key == "no_project"
    await hass.config_entries.async_unload(e.entry_id)
    await hass.async_block_till_done()
    await m.stop()


def test_project_folder_forms() -> None:
    from custom_components.presonus_studiolive.presets import project_folder

    assert project_folder("proj/01.SDK test.proj") == "01.SDK test.proj"
    assert project_folder("01.SDK test.proj") == "01.SDK test.proj"
    assert project_folder("proj1") == "proj1.proj"
    assert project_folder("") is None


async def test_only_scene_files_are_scenes(
    hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer
) -> None:
    from custom_components.presonus_studiolive.presets import list_scenes

    mixer.files["presets/proj/proj2.proj"].append({"name": "x.cnfg", "title": "Proj config"})
    scenes = await list_scenes(entry.runtime_data, "proj2.proj")
    assert "Proj config" not in scenes
    assert "Show A" in scenes
