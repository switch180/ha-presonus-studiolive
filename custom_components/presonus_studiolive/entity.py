"""Base entity and the error mapping shared by every write path."""

from __future__ import annotations

import asyncio
import functools
from collections.abc import Awaitable, Callable, Coroutine
from typing import Any, Concatenate

from aiostudiolive import StudioLiveError
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity import Entity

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
        self._attr_device_info = hub.console_device_info()

    @property
    def available(self) -> bool:
        return self.hub.client.connected

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self.hub.listen(self._paths, self.async_write_ha_state))
        self.async_on_remove(self.hub.listen(None, self.async_write_ha_state))


class ChannelEntity(StudioLiveEntity):
    """Entity for one channel or bus."""

    def __init__(self, hub: StudioLiveHub, channel: Channel, suffix: str, paths: list[str]) -> None:
        self.channel = channel
        super().__init__(hub, f"{channel.kind}_{channel.number}_{suffix}", paths)

    @property
    def channel_label(self) -> str:
        return self.hub.label(self.channel)

    def cancel_fades(self) -> None:
        """A manual change to this channel stops a running fade on it (and its linked side)."""
        self.hub.cancel_fade(self.channel)
