"""Scene entities: one per scene of the project loaded on the console (option, default on)."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import Any

from homeassistant.components.scene import Scene
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_time_interval

from . import StudioLiveConfigEntry
from .const import CONF_SCENE_ENTITIES, DEFAULT_SCENE_ENTITIES
from .entity import StudioLiveEntity, guarded
from .hub import StudioLiveHub
from .presets import PROJECT_PATH, SCENE_PATH, list_scenes, project_folder

PARALLEL_UPDATES = 0
REFRESH_INTERVAL = timedelta(minutes=10)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: StudioLiveConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    hub = entry.runtime_data
    if not entry.options.get(CONF_SCENE_ENTITIES, DEFAULT_SCENE_ENTITIES):
        _remove_registry_scenes(hass, entry.entry_id, hub.serial, keep=set())
        return
    manager = SceneManager(hass, entry, hub, async_add_entities)
    await manager.refresh()
    entry.async_on_unload(hub.listen([PROJECT_PATH, SCENE_PATH], manager.schedule))
    entry.async_on_unload(hub.listen(None, manager.schedule))
    entry.async_on_unload(
        async_track_time_interval(
            hass, lambda _now: manager.schedule(), REFRESH_INTERVAL, name="StudioLive scenes"
        )
    )
    entry.async_on_unload(manager.cancel)


def _remove_registry_scenes(
    hass: HomeAssistant, entry_id: str, serial: str, keep: set[str]
) -> None:
    registry = er.async_get(hass)
    for reg in er.async_entries_for_config_entry(registry, entry_id):
        if (
            reg.domain == "scene"
            and reg.unique_id not in keep
            and reg.unique_id.startswith(f"{serial}_scene_")
        ):
            registry.async_remove(reg.entity_id)


class SceneManager:
    """Keeps one scene entity per console scene of the loaded project in step."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: StudioLiveConfigEntry,
        hub: StudioLiveHub,
        add: AddConfigEntryEntitiesCallback,
    ) -> None:
        self.hass, self.entry, self.hub, self._add = hass, entry, hub, add
        self.entities: dict[str, ConsoleScene] = {}
        self._task: asyncio.Task[None] | None = None
        self._again = False

    @callback
    def schedule(self) -> None:
        self._again = True
        if self._task is None or self._task.done():
            self._task = self.entry.async_create_background_task(
                self.hass, self._run(), "StudioLive scene refresh"
            )

    async def _run(self) -> None:
        while self._again:
            self._again = False
            await self.refresh()

    @callback
    def cancel(self) -> None:
        if self._task is not None:
            self._task.cancel()

    async def refresh(self) -> None:
        if not self.hub.client.connected:
            return
        folder = project_folder(self.hub.client.get(PROJECT_PATH))
        scenes = await list_scenes(self.hub, folder) if folder else {}
        if scenes is None:
            return  # couldn't read the list: keep the scenes we have
        wanted = {
            ConsoleScene.key(folder, name): (title, name)
            for title, name in scenes.items()
            if folder
        }
        # Scenes of another project (or deleted ones) stay in the registry, unavailable, so
        # their areas, aliases and Assist exposure survive when that project comes back.
        for key, entity in self.entities.items():
            entity.set_present(key in wanted)
        new: list[ConsoleScene] = []
        for key, (title, name) in wanted.items():
            if (entity := self.entities.get(key)) is not None:
                entity.retitle(title)
            else:
                assert folder is not None
                entity = ConsoleScene(self.hub, folder, name, title)
                entity.pin_entity_id("scene")
                self.entities[key] = entity
                new.append(entity)
        if new:
            self._add(new)


class ConsoleScene(StudioLiveEntity, Scene):
    """Recalls one console scene. Named like the scene, so Assist can activate it."""

    def __init__(self, hub: StudioLiveHub, folder: str, file: str, title: str) -> None:
        self.folder, self.file = folder, file
        super().__init__(hub, self.key(folder, file), [])
        self._attr_name = title
        # no device: the scene's own name is what the scene picker and Assist show
        self._attr_device_info = None

    @staticmethod
    def key(folder: str, file: str) -> str:
        return f"scene_{folder}_{file}".replace(" ", "_")

    @property
    def legacy_name(self) -> str:
        return f"scene {self._attr_name}"

    _present = True

    @property
    def available(self) -> bool:
        return super().available and self._present

    @callback
    def set_present(self, present: bool) -> None:
        if present != self._present:
            self._present = present
            if self.hass is not None:
                self.async_write_ha_state()

    @callback
    def retitle(self, title: str) -> None:
        if title != self._attr_name:
            self._attr_name = title
            if self.hass is not None:
                self.async_write_ha_state()

    async def async_activate(self, **kwargs: Any) -> None:
        await guarded(self.hub, self.hub.client.recall_project(self.folder, self.file))
