"""Scene entities, the Recall event entity, recall_scene and auto-reload on layout changes."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

import pytest
from aiostudiolive import protocol as p
from aiostudiolive.testing import FakeMixer
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.presonus_studiolive.const import CONF_SCENE_ENTITIES, DOMAIN

SCENE1 = "scene.test_mixer_scene_scene_1"


async def _wait(cond, timeout: float = 3.0) -> None:  # type: ignore[no-untyped-def]
    async with asyncio.timeout(timeout):
        while not cond():
            await asyncio.sleep(0.01)


@pytest.fixture
async def mixer() -> AsyncIterator[FakeMixer]:
    m = FakeMixer()
    m.files["presets/proj"].append({"name": "proj2.proj", "title": "Project 2"})
    m.files["presets/proj/proj2.proj"] = [
        {"name": "a.scn", "title": "Show A"},
        {"name": "b.scn", "title": "Show B"},
        {"name": "e.scn", "title": "* Empty Location *"},
    ]
    await m.start()
    yield m
    await m.stop()


def _recalled(mixer: FakeMixer, needle: bytes) -> bool:
    return any(pk.code == "JM" and needle in pk.payload for pk in mixer.received)


async def test_scene_entities_follow_the_project(
    hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer
) -> None:
    assert hass.states.get(SCENE1) is not None
    assert hass.states.get(SCENE1).attributes["friendly_name"] == "Scene 1"
    await hass.services.async_call("scene", "turn_on", {"entity_id": SCENE1}, blocking=True)
    await _wait(lambda: _recalled(mixer, b"proj1.proj/scene1.scn"))
    # the console loads another project: its scenes replace the old ones (no empty slots)
    await mixer.broadcast("PS", p.encode_ps("presets/loaded_project_name", "proj2"))
    await _wait(lambda: hass.states.get("scene.test_mixer_scene_show_a") is not None)
    assert hass.states.get("scene.test_mixer_scene_show_b") is not None
    # only the loaded project's scenes exist
    await _wait(lambda: er.async_get(hass).async_get(SCENE1) is None)
    titles = {
        s.attributes["friendly_name"]
        for s in hass.states.async_all("scene")
        if s.state != "unavailable"
    }
    assert titles == {"Show A", "Show B"}
    await mixer.broadcast("PS", p.encode_ps("presets/loaded_project_name", "proj1"))
    await _wait(lambda: (st := hass.states.get(SCENE1)) is not None and st.state != "unavailable")


async def test_scene_option_off_removes_them(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    assert hass.states.get(SCENE1) is not None
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, CONF_SCENE_ENTITIES: False}
    )
    await hass.async_block_till_done()
    assert er.async_get(hass).async_get(SCENE1) is None


async def test_recall_event(hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer) -> None:
    ev = "event.test_mixer_recall"
    assert hass.states.get(ev).state == "unknown"
    await mixer.broadcast("PS", p.encode_ps("presets/loaded_project_name", "proj2"))
    await _wait(lambda: hass.states.get(ev).attributes.get("event_type") == "project_recalled")
    # the console sends the scene's title and file name together
    await mixer.broadcast("PS", p.encode_ps("presets/loaded_scene_title", "Show B"))
    await mixer.broadcast("PS", p.encode_ps("presets/loaded_scene_name", "b"))
    await _wait(lambda: hass.states.get(ev).attributes.get("event_type") == "scene_recalled")
    assert hass.states.get(ev).attributes["scene"] == "Show B"


async def test_recall_scene_action(
    hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer
) -> None:
    await hass.services.async_call(
        DOMAIN, "recall_scene", {"project": "Project 2", "scene": "show b"}, blocking=True
    )
    await _wait(lambda: _recalled(mixer, b"proj2.proj/b.scn"))
    await hass.services.async_call(DOMAIN, "recall_scene", {"project": "proj2"}, blocking=True)
    await hass.services.async_call(DOMAIN, "recall_scene", {"scene": "Scene 1"}, blocking=True)
    await _wait(lambda: _recalled(mixer, b"proj1.proj/scene1.scn"))
    for data, key in (
        ({"project": "Nope"}, "unknown_project"),
        ({"project": "Project 2", "scene": "Nope"}, "unknown_scene"),
        ({"scene": "Scene 1", "config_entry_id": "missing"}, "choose_console"),
    ):
        with pytest.raises(ServiceValidationError) as exc:
            await hass.services.async_call(DOMAIN, "recall_scene", data, blocking=True)
        assert exc.value.translation_key == key
    with pytest.raises(Exception):  # noqa: B017, PT011 - schema: needs project or scene
        await hass.services.async_call(DOMAIN, "recall_scene", {}, blocking=True)


async def test_reload_when_a_link_changes(
    hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer
) -> None:
    from unittest.mock import patch

    with (
        patch.object(hass.config_entries, "async_schedule_reload") as reload,
        patch("custom_components.presonus_studiolive.LAYOUT_SETTLE_SECONDS", 0.1),
    ):
        # a change that doesn't touch the layout: no reload
        await mixer.apply("aux/ch7/volume", 0.4, exclude=None)
        await asyncio.sleep(0.3)
        reload.assert_not_called()
    # settle time is read when the change arrives; patch the module constant for the rest
    import custom_components.presonus_studiolive as integ

    old = integ.LAYOUT_SETTLE_SECONDS
    integ.LAYOUT_SETTLE_SECONDS = 0.1
    try:
        with patch.object(hass.config_entries, "async_schedule_reload") as reload:
            await mixer.apply("aux/ch5/link", 0.0, exclude=None)  # unlink Aux 5/6
            await _wait(lambda: reload.called)
            reload.assert_called_once_with(entry.entry_id)
    finally:
        integ.LAYOUT_SETTLE_SECONDS = old


async def test_failed_scene_list_keeps_scenes(
    hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer
) -> None:
    from unittest.mock import patch

    from aiostudiolive import StudioLiveError
    from homeassistant.exceptions import HomeAssistantError

    with patch.object(
        entry.runtime_data.client, "list_files", side_effect=StudioLiveError("timeout")
    ):
        await mixer.broadcast("PS", p.encode_ps("presets/loaded_project_name", "proj2"))
        await asyncio.sleep(0.5)
        assert hass.states.get(SCENE1).state != "unavailable"
        assert er.async_get(hass).async_get(SCENE1) is not None
        with pytest.raises(HomeAssistantError) as exc:
            await hass.services.async_call(
                DOMAIN, "recall_scene", {"project": "Project 2"}, blocking=True
            )
        assert exc.value.translation_key == "list_failed"


async def test_recall_event_unavailable_offline(
    hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer
) -> None:
    mixer.silent = True
    await mixer.drop_clients()
    await _wait(lambda: hass.states.get("event.test_mixer_recall").state == "unavailable")


async def test_input_link_does_not_reload(hass: HomeAssistant, mixer: FakeMixer) -> None:
    from unittest.mock import patch

    from homeassistant.const import CONF_HOST, CONF_PORT

    import custom_components.presonus_studiolive as integ

    e = MockConfigEntry(
        domain=DOMAIN,
        unique_id="TEST0001",
        title="Test Mixer",
        data={CONF_HOST: "127.0.0.1", CONF_PORT: mixer.port},
    )  # default options: no input channels
    e.add_to_hass(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    old = integ.LAYOUT_SETTLE_SECONDS
    integ.LAYOUT_SETTLE_SECONDS = 0.1
    try:
        with patch.object(hass.config_entries, "async_schedule_reload") as reload:
            await mixer.apply("line/ch1/link", 1.0, exclude=None)
            await asyncio.sleep(0.4)
            reload.assert_not_called()
    finally:
        integ.LAYOUT_SETTLE_SECONDS = old
    await hass.config_entries.async_unload(e.entry_id)
    await hass.async_block_till_done()


async def test_scene_deleted_on_console_is_removed(
    hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer
) -> None:
    await mixer.broadcast("PS", p.encode_ps("presets/loaded_project_name", "proj2"))
    await _wait(lambda: hass.states.get("scene.test_mixer_scene_show_b") is not None)
    mixer.files["presets/proj/proj2.proj"] = [{"name": "a.scn", "title": "Show A"}]
    await mixer.broadcast("PS", p.encode_ps("presets/loaded_scene_name", "a"))  # triggers a refresh
    await _wait(lambda: er.async_get(hass).async_get("scene.test_mixer_scene_show_b") is None)
    assert hass.states.get("scene.test_mixer_scene_show_a") is not None


async def test_same_scene_title_in_two_projects(
    hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer
) -> None:
    mixer.files["presets/proj/proj2.proj"].append({"name": "s1.scn", "title": "Scene 1"})
    for project in ("proj2", "proj1", "proj2"):
        await mixer.broadcast("PS", p.encode_ps("presets/loaded_project_name", project))
        await asyncio.sleep(0.4)
        await hass.async_block_till_done()
        named = [
            e.entity_id
            for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
            if e.domain == "scene" and e.original_name == "Scene 1"
        ]
        assert named == [SCENE1], project  # one entity, always the same ID
