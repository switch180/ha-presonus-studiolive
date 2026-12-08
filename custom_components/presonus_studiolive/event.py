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


class RecallEvent(StudioLiveEntity, EventEntity):
    _attr_event_types = ["project_recalled", "scene_recalled"]  # noqa: RUF012
    _attr_translation_key = "recall"
    _legacy_name = "Recall"

    def __init__(self, hub: StudioLiveHub) -> None:
        super().__init__(hub, "recall", [])
        self._seen = (hub.client.loaded_project, hub.client.loaded_scene)

    async def async_added_to_hass(self) -> None:
        # no generic state writes: this entity only changes when it fires
        self.async_on_remove(self.hub.listen([PROJECT_PATH, SCENE_PATH], self._changed))

    @callback
    def _changed(self) -> None:
        project, scene = self.hub.client.loaded_project, self.hub.client.loaded_scene
        before_project, before_scene = self._seen
        self._seen = (project, scene)
        if project and project != before_project:
            self._trigger_event("project_recalled", {"project": project, "scene": scene})
        elif scene and scene != before_scene:
            self._trigger_event("scene_recalled", {"project": project, "scene": scene})
        else:
            return
        self.async_write_ha_state()
