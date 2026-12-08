"""Base entity and the error mapping shared by every write path."""

from __future__ import annotations

import asyncio
import functools
import math
from collections.abc import Awaitable, Callable, Coroutine
from typing import Any, Concatenate

from aiostudiolive import StudioLiveError
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.entity import Entity
from homeassistant.util import slugify

from .const import DOMAIN
from .hub import Channel, StudioLiveHub


def not_connected_error() -> HomeAssistantError:
    return HomeAssistantError(translation_domain=DOMAIN, translation_key="not_connected")


async def guarded[T](hub: StudioLiveHub, write: Awaitable[T]) -> T:
    """Await a console write, turning library and socket errors into translated HA errors."""
    if not hub.client.connected:
        if hasattr(write, "close"):
            write.close()  # type: ignore[union-attr]
        raise not_connected_error()
    try:
        return await write
    except (StudioLiveError, OSError, TimeoutError) as err:
        if not hub.client.connected:
            raise not_connected_error() from err
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="write_failed",
            translation_placeholders={"error": str(err) or type(err).__name__},
        ) from err


async def wait_for_fade(task: asyncio.Task[None]) -> None:
    """Wait for a fade; one that was replaced or stopped by a manual change just ends."""
    await asyncio.wait({task})
    if not task.cancelled() and (err := task.exception()) is not None:
        raise err


def handle_errors[E: StudioLiveEntity, **P, R](
    func: Callable[Concatenate[E, P], Coroutine[Any, Any, R]],
) -> Callable[Concatenate[E, P], Coroutine[Any, Any, R]]:
    """Decorate an entity action so automation traces show a readable, translated error."""

    @functools.wraps(func)
    async def wrapper(self: E, *args: P.args, **kwargs: P.kwargs) -> R:
        # Our own input check: service schemas let NaN/inf through. Other ValueErrors are
        # bugs and are raised (and logged) as they are.
        for value in (*args, *kwargs.values()):
            if isinstance(value, float) and not math.isfinite(value):
                raise ServiceValidationError(
                    translation_domain=DOMAIN, translation_key="invalid_number"
                )
        return await guarded(self.hub, func(self, *args, **kwargs))

    return wrapper


class StudioLiveEntity(Entity):
    """An entity bound to one console and a set of state paths."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, hub: StudioLiveHub, key: str, paths: list[str]) -> None:
        self.hub = hub
        self._paths = paths
        self._attr_unique_id = f"{hub.serial}_{key}"
        hub.created_uids.add(self._attr_unique_id)
        self._attr_device_info = hub.console_device_info()

    # English name for entity IDs when the shown name comes from a translation
    _legacy_name: str | None = None

    @property
    def legacy_name(self) -> str:
        """The name entity IDs are made from: as up to v0.3 (all on the console), but fader IDs end
        in _fader since v0.7.1."""
        if self._legacy_name is not None:
            return self._legacy_name
        name = self.name
        return name if isinstance(name, str) else ""

    def pin_entity_id(self, domain: str) -> None:
        """Suggest a stable entity ID, '<console> <legacy name>' (as earlier versions made).

        This keeps entity IDs stable when the integration is removed and added again,
        whatever device or area an entity is on. An ID already in the registry wins.
        """
        self.entity_id = f"{domain}.{slugify(f'{self.hub.console_name} {self.legacy_name}')}"

    @property
    def available(self) -> bool:
        return self.hub.client.connected

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self.hub.listen(self._paths, self.async_write_ha_state))
        self.async_on_remove(self.hub.listen(None, self.async_write_ha_state))


def pin_entity_ids[T: StudioLiveEntity](domain: str, entities: list[T]) -> list[T]:
    for entity in entities:
        entity.pin_entity_id(domain)
    return entities


class ChannelEntity(StudioLiveEntity):
    """Entity for one channel or bus.

    Entities of an output bus live on that bus's own device ("Monitors", "Sub"), so they can
    be put in an area; input channels stay on the console device.
    """

    # what the entity is, e.g. "fader" -> "Ch 3 Vocal fader" (console) / "Fader" (bus)
    _what: str = ""

    def __init__(self, hub: StudioLiveHub, channel: Channel, suffix: str, paths: list[str]) -> None:
        self.channel = channel
        super().__init__(hub, f"{channel.kind}_{channel.number}_{suffix}", paths)
        self.bus = hub.bus_of(channel)
        if self.bus is not None:
            self._attr_device_info = hub.bus_device_info(self.bus)

    @property
    def channel_label(self) -> str:
        return self.hub.label(self.channel)

    @property
    def legacy_name(self) -> str:
        return f"{self.channel_label} {self._what}"

    @property
    def name(self) -> str | None:
        if self.bus is None:
            return self.legacy_name
        if self.hub.linked_partner(self.bus) is None:
            return self._what[:1].upper() + self._what[1:]
        # one side of a linked pair: "Aux 5 fader" on the "Monitors" device
        return f"{self.hub.base_label(self.channel)} {self._what}"

    def cancel_fades(self) -> None:
        """A manual change to this channel stops a running fade on it (and its linked side)."""
        self.hub.cancel_fade(self.channel)
