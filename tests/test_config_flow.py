"""Config flow tests."""

from __future__ import annotations

from unittest.mock import patch

from aiostudiolive.discovery import DiscoveredDevice
from aiostudiolive.testing import FakeMixer
from homeassistant import config_entries
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.presonus_studiolive.config_flow import NoSerial
from custom_components.presonus_studiolive.const import (
    CONF_INPUTS,
    CONF_SEND_ENTITIES,
    CONF_VOLUME_STEP,
    DOMAIN,
)

FLOW = "custom_components.presonus_studiolive.config_flow"


async def _finish(hass: HomeAssistant, result, options: dict | None = None):  # type: ignore[no-untyped-def]
    """Answer the 'what to create' step that follows a successful probe."""
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "entities"
    return await hass.config_entries.flow.async_configure(result["flow_id"], options or {})


async def test_user_flow(hass: HomeAssistant, mixer: FakeMixer) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "127.0.0.1", CONF_PORT: mixer.port}
    )
    result = await _finish(hass, result)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Test Mixer"
    assert result["result"].unique_id == "TEST0001"
    await hass.async_block_till_done()


async def test_user_flow_cannot_connect(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "127.0.0.1", CONF_PORT: 1}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


async def test_duplicate_aborts(hass: HomeAssistant, mixer: FakeMixer, entry) -> None:  # type: ignore[no-untyped-def]
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "127.0.0.1", CONF_PORT: mixer.port}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_user_flow_recovers_after_error(hass: HomeAssistant, mixer: FakeMixer) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "127.0.0.1", CONF_PORT: 1}
    )
    assert result["errors"] == {"base": "cannot_connect"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "127.0.0.1", CONF_PORT: mixer.port}
    )
    result = await _finish(hass, result)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()


async def test_user_flow_unknown_error(hass: HomeAssistant, mixer: FakeMixer) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    with patch(f"{FLOW}._probe", side_effect=RuntimeError("boom")):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_HOST: "127.0.0.1", CONF_PORT: mixer.port}
        )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "unknown"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "127.0.0.1", CONF_PORT: mixer.port}
    )
    result = await _finish(hass, result)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()


async def test_reconfigure(hass: HomeAssistant, mixer: FakeMixer, entry) -> None:  # type: ignore[no-untyped-def]
    result = await entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "127.0.0.1", CONF_PORT: 1}
    )
    assert result["errors"] == {"base": "cannot_connect"}
    with patch(f"{FLOW}._probe", side_effect=RuntimeError("boom")):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_HOST: "127.0.0.1", CONF_PORT: mixer.port}
        )
    assert result["errors"] == {"base": "unknown"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "127.0.0.1", CONF_PORT: mixer.port}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_PORT] == mixer.port
    await hass.async_block_till_done()


async def test_reconfigure_wrong_device(hass: HomeAssistant, mixer: FakeMixer, entry) -> None:  # type: ignore[no-untyped-def]
    result = await entry.start_reconfigure_flow(hass)
    with patch(f"{FLOW}._probe", return_value=("OTHER", "Other")):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_HOST: "10.9.9.9", CONF_PORT: mixer.port}
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "wrong_device"
    assert entry.data[CONF_HOST] == "127.0.0.1"


async def test_options_flow(hass: HomeAssistant, entry) -> None:  # type: ignore[no-untyped-def]
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_VOLUME_STEP: 2.0,
            "channels": {CONF_SEND_ENTITIES: False, CONF_INPUTS: True},
            "meters": {},
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options[CONF_VOLUME_STEP] == 2.0
    assert entry.options[CONF_INPUTS] is True  # stored flat
    assert "channels" not in entry.options


def _found(port_host: str = "127.0.0.1", serial: str = "TEST0001") -> list[DiscoveredDevice]:
    return [DiscoveredDevice(host=port_host, model="StudioLive 24R", serial=serial, name="Den")]


async def test_user_flow_lists_discovered(
    hass: HomeAssistant, mixer: FakeMixer, no_discovery
) -> None:  # type: ignore[no-untyped-def]
    no_discovery.return_value = _found()
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    # the console is offered; choosing "manual" goes to the address form
    result2 = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"device": "manual"}
    )
    assert result2["step_id"] == "manual"
    result3 = await hass.config_entries.flow.async_configure(
        result2["flow_id"], {CONF_HOST: "127.0.0.1", CONF_PORT: mixer.port}
    )
    result3 = await _finish(hass, result3)
    assert result3["type"] is FlowResultType.CREATE_ENTRY
    assert result3["result"].unique_id == "TEST0001"
    await hass.async_block_till_done()


async def test_user_flow_pick_discovered(
    hass: HomeAssistant, mixer: FakeMixer, no_discovery
) -> None:  # type: ignore[no-untyped-def]
    no_discovery.return_value = _found()
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    with patch(f"{FLOW}.DEFAULT_PORT", mixer.port):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"device": "TEST0001"}
        )
    result = await _finish(hass, result)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {CONF_HOST: "127.0.0.1", CONF_PORT: mixer.port}
    await hass.async_block_till_done()


async def test_discovery_creates_entry(hass: HomeAssistant, mixer: FakeMixer) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_INTEGRATION_DISCOVERY},
        data={
            CONF_HOST: "127.0.0.1",
            "serial": "TEST0001",
            "model": "StudioLive 24R",
            "name": "Den",
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "discovery_confirm"
    with patch(f"{FLOW}.DEFAULT_PORT", mixer.port):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    result = await _finish(hass, result)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == "TEST0001"
    await hass.async_block_till_done()


async def test_discovery_follows_new_address(hass: HomeAssistant, mixer: FakeMixer) -> None:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    old = MockConfigEntry(
        domain=DOMAIN,
        unique_id="TEST0001",
        title="Test Mixer",
        data={CONF_HOST: "10.9.9.9", CONF_PORT: mixer.port},
    )
    old.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_INTEGRATION_DISCOVERY},
        data={
            CONF_HOST: "127.0.0.1",
            "serial": "TEST0001",
            "model": "StudioLive 24R",
            "name": "Den",
        },
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert old.data[CONF_HOST] == "127.0.0.1"
    await hass.async_block_till_done()
    await hass.config_entries.async_unload(old.entry_id)
    await hass.async_block_till_done()


async def test_no_serial_is_an_error(hass: HomeAssistant, mixer: FakeMixer) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    with patch(f"{FLOW}._probe", side_effect=NoSerial):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_HOST: "127.0.0.1", CONF_PORT: mixer.port}
        )
    assert result["errors"] == {"base": "no_serial"}


async def test_startup_scan_offers_console(hass: HomeAssistant, no_discovery) -> None:  # type: ignore[no-untyped-def]
    from homeassistant.setup import async_setup_component

    no_discovery.return_value = _found(serial="NEW1")
    with patch(f"{FLOW}._probe", return_value=("NEW1", "Den")):
        assert await async_setup_component(hass, DOMAIN, {})
        await hass.async_block_till_done()
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [f["context"]["unique_id"] for f in flows] == ["NEW1"]


async def test_setup_chooses_dcas(hass: HomeAssistant, mixer: FakeMixer) -> None:
    from custom_components.presonus_studiolive.const import CONF_DCAS

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "127.0.0.1", CONF_PORT: mixer.port}
    )
    result = await _finish(hass, result, {CONF_DCAS: True})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    entry = result["result"]
    assert entry.options[CONF_DCAS] is True
    assert entry.options[CONF_INPUTS] is False
    await hass.async_block_till_done()
    assert "filtergroup" in entry.runtime_data.kinds
    assert "line" not in entry.runtime_data.kinds


async def test_setup_signal_sensors_and_sends_without_inputs(
    hass: HomeAssistant, mixer: FakeMixer
) -> None:
    from custom_components.presonus_studiolive.const import CONF_SIGNAL_SENSORS

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "127.0.0.1", CONF_PORT: mixer.port}
    )
    result = await _finish(hass, result, {CONF_SIGNAL_SENSORS: True, CONF_SEND_ENTITIES: True})
    entry = result["result"]
    await hass.async_block_till_done()
    assert entry.options[CONF_SIGNAL_SENSORS] is True
    hub = entry.runtime_data
    assert hub.sends is False  # sends need the input channels
    assert hub.detector_cfg is not None


async def test_dhcp_discovery(hass: HomeAssistant, mixer: FakeMixer) -> None:
    from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo

    info = DhcpServiceInfo(ip="127.0.0.1", hostname="studiolive", macaddress="000a92022d8f")
    with patch(f"{FLOW}.DEFAULT_PORT", mixer.port):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_DHCP}, data=info
        )
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "discovery_confirm"
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    result = await _finish(hass, result)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == "TEST0001"
    await hass.async_block_till_done()


async def test_dhcp_other_presonus_device(hass: HomeAssistant) -> None:
    from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo

    info = DhcpServiceInfo(ip="127.0.0.1", hostname="x", macaddress="000a92000001")
    with patch(f"{FLOW}.DEFAULT_PORT", 1):  # nothing answers like a console
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_DHCP}, data=info
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "not_studiolive"


async def test_dhcp_known_console_not_probed(hass: HomeAssistant, entry) -> None:  # type: ignore[no-untyped-def]
    from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo

    info = DhcpServiceInfo(ip="127.0.0.1", hostname="x", macaddress="000a92022d8f")
    with patch(f"{FLOW}._probe_details") as probe:
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_DHCP}, data=info
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    probe.assert_not_called()
