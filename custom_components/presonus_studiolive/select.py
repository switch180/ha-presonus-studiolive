"""Select entities: project and scene recall."""

from __future__ import annotations

import logging

from aiostudiolive import StudioLiveError
from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import StudioLiveConfigEntry
from .entity import StudioLiveEntity, handle_errors, pin_entity_ids
from .hub import StudioLiveHub

_LOGGER = logging.getLogger(__name__)

PROJECT_PATH = "presets/loaded_project_name"
SCENE_PATH = "presets/loaded_scene_name"

# Writes go straight to the console over one connection; don't serialise them.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: StudioLiveConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    hub = entry.runtime_data
    async_add_entities(pin_entity_ids("select", [ProjectSelect(hub), SceneSelect(hub)]))


async def _list(hub: StudioLiveHub, path: str) -> dict[str, str]:
    """Return {title: file name} for a preset folder."""
    try:
        files = await hub.client.list_files(path)
    except StudioLiveError, TimeoutError, ValueError:
        _LOGGER.debug("Could not list %s", path)
        return {}
    out: dict[str, str] = {}
    for f in files:
        name = str(f.get("name", ""))
        if name:
            out[str(f.get("title") or name)] = name
    return out


class _PresetSelect(StudioLiveEntity, SelectEntity):
    _attr_icon = "mdi:playlist-music"

    def __init__(self, hub: StudioLiveHub, key: str, path: str) -> None:
        super().__init__(hub, key, [path, PROJECT_PATH])
        self._path = path
        self._files: dict[str, str] = {}

    @property
    def options(self) -> list[str]:
        return list(self._files)

    def _current_file(self) -> str | None:
        v = self.hub.client.get(self._path)
        return str(v) if v else None

    @property
    def current_option(self) -> str | None:
        current = self._current_file()
        for title, name in self._files.items():
            if current and (name == current or name.rsplit(".", 1)[0] == current):
                return title
        return None


class ProjectSelect(_PresetSelect):
    _attr_name = "Project"

    def __init__(self, hub: StudioLiveHub) -> None:
        super().__init__(hub, "project", PROJECT_PATH)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self._files = await _list(self.hub, "presets/proj")
        self.async_write_ha_state()

    @handle_errors
    async def async_select_option(self, option: str) -> None:
        await self.hub.client.recall_project(self._files[option])


class SceneSelect(_PresetSelect):
    _attr_name = "Scene"

    def __init__(self, hub: StudioLiveHub) -> None:
        super().__init__(hub, "scene", SCENE_PATH)
        self._project: str | None = None

    async def _refresh(self) -> None:
        project = self.hub.client.get(PROJECT_PATH)
        if project and project != self._project:
            self._project = str(project)
            folder = self._project if "." in self._project else f"{self._project}.proj"
            self._files = await _list(self.hub, f"presets/proj/{folder}")
            self._folder = folder

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        await self._refresh()
        self.async_write_ha_state()

    async def async_update(self) -> None:
        await self._refresh()

    @handle_errors
    async def async_select_option(self, option: str) -> None:
        await self.hub.client.recall_project(self._folder, self._files[option])
