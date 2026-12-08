"""Action errors, connection logging and the fade action (Quality Scale Bronze/Silver)."""

from __future__ import annotations

import asyncio
import logging
from unittest.mock import patch

import pytest
from aiostudiolive.testing import FakeMixer
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_platform
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.presonus_studiolive import media_player, number, select, switch
from custom_components.presonus_studiolive.const import DOMAIN

AUX7 = "media_player.test_mixer_aux_7_sub"
AUX7_NUMBER = "number.test_mixer_aux_7_sub_volume"
POS_0DB = 0.7466
POS_M40 = 0.146


async def _wait(cond, timeout: float = 3.0) -> None:  # type: ignore[no-untyped-def]
    async with asyncio.timeout(timeout):
        while not cond():
            await asyncio.sleep(0.01)


def _entity(hass: HomeAssistant, entity_id: str):  # type: ignore[no-untyped-def]
    for platform in entity_platform.async_get_platforms(hass, DOMAIN):
        if entity_id in platform.entities:
            return platform.entities[entity_id]
    raise AssertionError(entity_id)


def test_parallel_updates_everywhere() -> None:
    from custom_components.presonus_studiolive import binary_sensor, sensor

    for module in (binary_sensor, media_player, number, select, sensor, switch):
        assert module.PARALLEL_UPDATES == 0


async def test_write_failure_is_translated(
    hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer
) -> None:
    client = entry.runtime_data.client
    with (
        patch.object(client, "set_value", side_effect=OSError("broken pipe")),
        pytest.raises(HomeAssistantError) as exc,
    ):
        await hass.services.async_call(
            "media_player",
            "volume_mute",
            {"entity_id": AUX7, "is_volume_muted": True},
            blocking=True,
        )
    assert exc.value.translation_key == "write_failed"
    assert exc.value.translation_domain == DOMAIN


async def test_not_connected_is_translated(
    hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer
) -> None:
    player = _entity(hass, AUX7)
    client = entry.runtime_data.client
    with patch.object(client, "connected", False), pytest.raises(HomeAssistantError) as exc:
        await player.async_volume_up()
    assert exc.value.translation_key == "not_connected"


async def test_fade_does_not_block(
    hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer
) -> None:
    loop = asyncio.get_running_loop()
    start = loop.time()
    await hass.services.async_call(
        DOMAIN, "fade", {"entity_id": AUX7, "volume_db": 0, "duration": 2}, blocking=True
    )
    assert loop.time() - start < 1.0
    await hass.services.async_call(
        "media_player", "volume_mute", {"entity_id": AUX7, "is_volume_muted": True}, blocking=True
    )


async def test_fade_wait(hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer) -> None:
    await hass.services.async_call(
        DOMAIN,
        "fade",
        {"entity_id": AUX7, "volume_db": 0, "duration": 0.3, "wait": True},
        blocking=True,
    )
    assert abs(mixer.values["aux/ch7/volume"] - POS_0DB) < 2e-3


@pytest.mark.parametrize(
    ("domain", "service", "data"),
    [
        ("media_player", "volume_up", {}),
        ("media_player", "volume_down", {}),
        ("media_player", "volume_set", {"volume_level": 0.2}),
        ("media_player", "volume_mute", {"is_volume_muted": True}),
    ],
)
async def test_manual_change_stops_fade(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    mixer: FakeMixer,
    domain: str,
    service: str,
    data: dict[str, object],
) -> None:
    await hass.services.async_call(
        DOMAIN, "fade", {"entity_id": AUX7, "volume_db": 10, "duration": 3}, blocking=True
    )
    await asyncio.sleep(0.2)
    await hass.services.async_call(domain, service, {"entity_id": AUX7, **data}, blocking=True)
    await asyncio.sleep(0.1)  # let the write reach the fake console
    settled = mixer.values["aux/ch7/volume"]
    await asyncio.sleep(0.3)
    assert mixer.values["aux/ch7/volume"] == settled
    assert settled < 0.9


async def test_number_and_mute_switch_stop_fade(
    hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer
) -> None:
    for domain, service, data in (
        ("number", "set_value", {"entity_id": AUX7_NUMBER, "value": -20}),
        ("switch", "turn_on", {"entity_id": "switch.test_mixer_aux_7_sub_mute"}),
    ):
        await hass.services.async_call(
            DOMAIN, "fade", {"entity_id": AUX7, "volume_db": 10, "duration": 3}, blocking=True
        )
        await asyncio.sleep(0.2)
        await hass.services.async_call(domain, service, data, blocking=True)
        await asyncio.sleep(0.1)  # let the write reach the fake console
        settled = mixer.values["aux/ch7/volume"]
        await asyncio.sleep(0.3)
        assert mixer.values["aux/ch7/volume"] == settled


async def test_fade_number_target(
    hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer
) -> None:
    await hass.services.async_call(
        DOMAIN,
        "fade",
        {"entity_id": "number.test_mixer_ch_1_volume", "volume_db": -40, "duration": 0.2},
        blocking=True,
    )
    await _wait(lambda: abs(mixer.values["line/ch1/volume"] - POS_M40) < 2e-3)


async def test_fade_needs_a_target(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    with pytest.raises(ServiceValidationError) as exc:
        await hass.services.async_call(
            DOMAIN,
            "fade",
            {"entity_id": "binary_sensor.test_mixer_connection", "volume_db": 0},
            blocking=True,
        )
    assert exc.value.translation_key == "no_fade_target"


async def test_fade_registered_without_entries(hass: HomeAssistant) -> None:
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, DOMAIN, {})
    assert hass.services.has_service(DOMAIN, "fade")


async def test_connection_logged_once_each_way(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    mixer: FakeMixer,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="custom_components.presonus_studiolive")
    hub = entry.runtime_data
    hub._on_connection(False)
    hub._on_connection(False)
    hub._on_connection(True)
    hub._on_connection(True)
    assert caplog.text.count("Lost the connection") == 1
    assert caplog.text.count("Reconnected") == 1


async def test_fade_wait_runs_targets_together(
    hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer
) -> None:
    loop = asyncio.get_running_loop()
    start = loop.time()
    await hass.services.async_call(
        DOMAIN,
        "fade",
        {
            "entity_id": [AUX7, "media_player.test_mixer_main", AUX7_NUMBER.replace("7", "8")],
            "volume_db": -20,
            "duration": 0.5,
            "wait": True,
        },
        blocking=True,
    )
    assert loop.time() - start < 1.2  # not 3 x 0.5 s


async def test_fade_checks_permissions(
    hass: HomeAssistant, entry: MockConfigEntry, hass_read_only_user
) -> None:  # type: ignore[no-untyped-def]
    from homeassistant.core import Context
    from homeassistant.exceptions import Unauthorized

    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            DOMAIN,
            "fade",
            {"entity_id": AUX7, "volume_db": 0},
            blocking=True,
            context=Context(user_id=hass_read_only_user.id),
        )


async def test_failing_fade_target_does_not_block_others(
    hass: HomeAssistant, entry: MockConfigEntry, mixer: FakeMixer
) -> None:
    main = _entity(hass, "media_player.test_mixer_main")
    with (
        patch.object(main, "async_fade", side_effect=HomeAssistantError("boom")),
        pytest.raises(HomeAssistantError),
    ):
        await hass.services.async_call(
            DOMAIN,
            "fade",
            {
                "entity_id": ["media_player.test_mixer_main", AUX7],
                "volume_db": 0,
                "duration": 0.2,
                "wait": True,
            },
            blocking=True,
        )
    assert abs(mixer.values["aux/ch7/volume"] - POS_0DB) < 2e-3  # aux 7 still faded


async def test_non_finite_numbers_are_rejected(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    player = _entity(hass, AUX7)
    for bad in (float("nan"), float("inf")):
        with pytest.raises(ServiceValidationError) as exc:
            await player.async_set_volume_level(bad)
        assert exc.value.translation_key == "invalid_number"


async def test_other_value_errors_are_not_hidden(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    player = _entity(hass, AUX7)
    with (
        patch.object(entry.runtime_data.client, "set_volume", side_effect=ValueError("bug")),
        pytest.raises(ValueError, match="bug"),
    ):
        await player.async_set_volume_level(0.5)
