"""Select entities: project and scene recall."""

from __future__ import annotations

import asyncio
import logging

from aiostudiolive import StudioLiveError
from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import StudioLiveConfigEntry
from .const import DOMAIN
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


def _is_placeholder(title: str, name: str) -> bool:
    """Empty preset slots are listed as '* Empty Location *'."""
    return "empty location" in f"{title} {name}".strip("* ").lower()


async def _list(hub: StudioLiveHub, path: str) -> dict[str, str]:
    """Return {title: file name} for a preset folder, without empty slots."""
    try:
        files = await hub.client.list_files(path)
    except StudioLiveError, TimeoutError, ValueError:
        _LOGGER.debug("Could not list %s", path)
        return {}
    out: dict[str, str] = {}
    for f in files:
        name = str(f.get("name", ""))
        title = str(f.get("title") or name)
        if name and not _is_placeholder(title, name):
            out[title] = name
    return out


class _PresetSelect(StudioLiveEntity, SelectEntity):
    def __init__(self, hub: StudioLiveHub, key: str, path: str) -> None:
        super().__init__(hub, key, [path, PROJECT_PATH])
        self._path = path
        self._files: dict[str, str] = {}
        self._refresh_task: asyncio.Task[None] | None = None
        self._refresh_again = False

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

    async def _refresh(self) -> None:
        raise NotImplementedError

    async def _refresh_and_write(self) -> None:
        # a project change that arrives during a refresh triggers one more refresh
        while True:
            self._refresh_again = False
            await self._refresh()
            self.async_write_ha_state()
            if not self._refresh_again:
                return

    @callback
    def _schedule_refresh(self) -> None:
        """Re-read the preset lists (project loaded, reconnect); one refresh at a time."""
        self._refresh_again = True
        if self._refresh_task is None or self._refresh_task.done():
            self._refresh_task = self.hass.async_create_background_task(
                self._refresh_and_write(), f"StudioLive {self.entity_id} refresh"
            )

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self.hub.listen([PROJECT_PATH], self._schedule_refresh))
        self.async_on_remove(self.hub.listen(None, self._schedule_refresh))
        await self._refresh_and_write()

    async def async_will_remove_from_hass(self) -> None:
        if self._refresh_task is not None:
            self._refresh_task.cancel()


class ProjectSelect(_PresetSelect):
    _attr_translation_key = "project"
    _legacy_name = "Project"

    def __init__(self, hub: StudioLiveHub) -> None:
        super().__init__(hub, "project", PROJECT_PATH)

    async def _refresh(self) -> None:
        if self.hub.client.connected:
            self._files = await _list(self.hub, "presets/proj")

    @handle_errors
    async def async_select_option(self, option: str) -> None:
        await self.hub.client.recall_project(self._files[option])


class SceneSelect(_PresetSelect):
    _attr_translation_key = "scene"
    _legacy_name = "Scene"

    def __init__(self, hub: StudioLiveHub) -> None:
        super().__init__(hub, "scene", SCENE_PATH)
        self._project: str | None = None
        self._folder: str | None = None

    async def _refresh(self) -> None:
        project = self.hub.client.get(PROJECT_PATH)
        if not project:
            self._project = self._folder = None
            self._files = {}
            return
        if str(project) != self._project and self.hub.client.connected:
            folder = str(project) if "." in str(project) else f"{project}.proj"
            self._files = await _list(self.hub, f"presets/proj/{folder}")
            self._project, self._folder = str(project), folder

    @handle_errors
    async def async_select_option(self, option: str) -> None:
        if self._folder is None:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="no_project")
        await self.hub.client.recall_project(self._folder, self._files[option])
