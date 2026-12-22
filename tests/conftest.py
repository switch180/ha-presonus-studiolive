"""Fixtures: a FakeMixer console and a configured entry."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from aiostudiolive.testing import FakeMixer
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.presonus_studiolive.const import (
    CONF_DCAS,
    CONF_FX,
    CONF_INPUTS,
    CONF_SUBGROUPS,
    DOMAIN,
)

# Most tests exercise every channel type; test_selection.py covers the defaults.
ALL_CHANNELS = {CONF_INPUTS: True, CONF_FX: True, CONF_SUBGROUPS: True, CONF_DCAS: True}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: Any) -> None:
    """Load integrations from custom_components."""


@pytest.fixture(autouse=True, scope="session")
def mock_bluetooth_adapters() -> None:
    """Replace the test plugin's Bluetooth mocks, which break on habluetooth 10.

    The plugin patches habluetooth.util.recover_adapter, removed in 10.0. This integration
    doesn't use Bluetooth, so it needs none of those mocks.
    """


@pytest.fixture(autouse=True)
def allow_sockets(socket_enabled: Any) -> None:
    """The fake console listens on a local TCP socket."""


@pytest.fixture(autouse=True)
def no_discovery() -> Iterator[AsyncMock]:
    """No UDP discovery in tests unless a test sets found consoles."""
    with patch("custom_components.presonus_studiolive.discovery.discover", return_value=[]) as mock:
        yield mock


@pytest.fixture
def expected_lingering_tasks() -> bool:
    """Client reconnect/keepalive tasks may outlive a failed test's teardown."""
    return True


@pytest.fixture
async def mixer() -> AsyncIterator[FakeMixer]:
    m = FakeMixer()
    await m.start()
    yield m
    await m.stop()


@pytest.fixture
async def entry(hass: HomeAssistant, mixer: FakeMixer) -> AsyncIterator[MockConfigEntry]:
    e = MockConfigEntry(
        domain=DOMAIN,
        unique_id="TEST0001",
        title="Test Mixer",
        data={CONF_HOST: "127.0.0.1", CONF_PORT: mixer.port},
        options=ALL_CHANNELS,
    )
    e.add_to_hass(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    yield e
    await hass.config_entries.async_unload(e.entry_id)
    await hass.async_block_till_done()
