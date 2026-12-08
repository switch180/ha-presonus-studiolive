"""Event entity: a project or scene was recalled (at the console, or from Home Assistant)."""

from __future__ import annotations

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import StudioLiveConfigEntry
from .entity import StudioLiveEntity, pin_entity_ids
from .hub import StudioLiveHub
from .presets import PROJECT_PATH, SCENE_PATH

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: StudioLiveConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(pin_entity_ids("event", [RecallEvent(entry.runtime_data)]))
    entry.runtime_data.platforms_ready.add("event")


class RecallEvent(StudioLiveEntity, EventEntity):
    _attr_event_types = ["project_recalled", "scene_recalled"]  # noqa: RUF012
    _attr_translation_key = "recall"
    _legacy_name = "Recall"

    def __init__(self, hub: StudioLiveHub) -> None:
        super().__init__(hub, "recall", [])
        self._seen = self._loaded()

    def _loaded(self) -> tuple[object, object]:
        # compare file names (titles can stay the same across projects)
        return self.hub.client.get(PROJECT_PATH), self.hub.client.get(SCENE_PATH)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self.hub.listen([PROJECT_PATH, SCENE_PATH], self._changed))
        # connection changes: unavailable while the console is offline
        self.async_on_remove(self.hub.listen(None, self.async_write_ha_state))

    @callback
    def _changed(self) -> None:
        project_file, scene_file = self._loaded()
        before_project, before_scene = self._seen
        self._seen = (project_file, scene_file)
        data = {"project": self.hub.client.loaded_project, "scene": self.hub.client.loaded_scene}
        if project_file and project_file != before_project:
            self._trigger_event("project_recalled", data)
        elif scene_file and scene_file != before_scene:
            self._trigger_event("scene_recalled", data)
        else:
            return
        self.async_write_ha_state()
