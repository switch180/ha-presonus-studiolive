"""Config flow for PreSonus StudioLive."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from aiostudiolive import CannotConnect, StudioLiveClient
from aiostudiolive.discovery import DiscoveredDevice
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo
from homeassistant.helpers.typing import DiscoveryInfoType

from .const import (
    CONF_CLIP_DBFS,
    CONF_CLIP_HOLD,
    CONF_DCAS,
    CONF_FX,
    CONF_INPUTS,
    CONF_MAX_DB,
    CONF_OUTAGE_REPAIR,
    CONF_POWER_MUTE,
    CONF_SCENE_ENTITIES,
    CONF_SEND_ENTITIES,
    CONF_SIGNAL_DBFS,
    CONF_SIGNAL_OFF_HOLD,
    CONF_SIGNAL_ON_DELAY,
    CONF_SIGNAL_SENSORS,
    CONF_SUBGROUPS,
    CONF_VOLUME_STEP,
    DEFAULT_CLIP_DBFS,
    DEFAULT_CLIP_HOLD,
    DEFAULT_MAX_DB,
    DEFAULT_PORT,
    DEFAULT_POWER_MUTE,
    DEFAULT_SCENE_ENTITIES,
    DEFAULT_SIGNAL_DBFS,
    DEFAULT_SIGNAL_OFF_HOLD,
    DEFAULT_SIGNAL_ON_DELAY,
    DEFAULT_VOLUME_STEP,
    DOMAIN,
    MAX_DB,
    MIN_MAX_DB,
)
from .discovery import async_discover

_LOGGER = logging.getLogger(__name__)


class NoSerial(Exception):
    """The console didn't report its serial number, which identifies it."""


async def _probe(host: str, port: int) -> tuple[str, str]:
    """Connect once; return (serial, title). See _probe_details for the model too."""
    serial, title, _model = await _probe_details(host, port)
    return serial, title


async def _probe_details(host: str, port: int) -> tuple[str, str, str]:
    """Connect once; return (serial, title, model)."""
    client = StudioLiveClient(host, port, client_name="Home Assistant", auto_reconnect=False)
    try:
        await client.connect(timeout=10)
        if not client.serial:
            raise NoSerial
        title = client.get("global/devicename") or client.model or "StudioLive"
        return client.serial, str(title), str(client.model or "StudioLive")
    finally:
        await client.close()


# channel types offered at setup and in the options' Channels section
CHANNEL_KEYS = (CONF_INPUTS, CONF_FX, CONF_SUBGROUPS, CONF_DCAS, CONF_SEND_ENTITIES)

CONF_DEVICE = "device"
MANUAL = "manual"


def _schema(host: str = "", port: int = DEFAULT_PORT) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_HOST, default=host): str,
            vol.Optional(CONF_PORT, default=port): vol.All(int, vol.Range(min=1, max=65535)),
        }
    )


def _number(low: float, high: float, step: float, unit: str) -> vol.All:
    return vol.All(
        NumberSelector(
            NumberSelectorConfig(
                min=low,
                max=high,
                step=step,
                unit_of_measurement=unit,
                mode=NumberSelectorMode.BOX,
            )
        ),
        vol.Coerce(float),
    )


class StudioLiveConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow: discovered consoles, or an address typed in."""

    VERSION = 1
    MINOR_VERSION = 3  # 1.2/1.3: fader entity IDs end in _fader instead of _volume

    def __init__(self) -> None:
        self._found: dict[str, DiscoveredDevice] = {}
        self._discovered: DiscoveredDevice | None = None
        self._pending: tuple[str, dict[str, Any]] | None = None

    async def _create(self, host: str, port: int) -> tuple[ConfigFlowResult | None, str | None]:
        """Probe and create the entry; returns (result, error)."""
        try:
            serial, title = await _probe(host, port)
        except CannotConnect:
            return None, "cannot_connect"
        except NoSerial:
            return None, "no_serial"
        except Exception:
            _LOGGER.exception("Unexpected error")
            return None, "unknown"
        await self.async_set_unique_id(serial)
        self._abort_if_unique_id_configured(updates={CONF_HOST: host, CONF_PORT: port})
        self._pending = (title, {CONF_HOST: host, CONF_PORT: port})
        return await self.async_step_entities(), None

    async def async_step_entities(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose which channel types get entities (changeable later under Configure)."""
        assert self._pending is not None
        title, data = self._pending
        if user_input is not None:
            return self.async_create_entry(title=title, data=data, options=dict(user_input))
        return self.async_show_form(
            step_id="entities",
            data_schema=vol.Schema(
                {
                    **{vol.Optional(key, default=False): bool for key in CHANNEL_KEYS},
                    vol.Optional(CONF_SIGNAL_SENSORS, default=False): bool,
                }
            ),
            description_placeholders={"name": title},
        )

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """List the consoles found on the network; or go straight to the address form."""
        if user_input is not None:
            choice = user_input[CONF_DEVICE]
            if choice == MANUAL:
                return await self.async_step_manual()
            device = self._found[choice]
            result, error = await self._create(device.host, DEFAULT_PORT)
            if result is not None:
                return result
            return await self.async_step_manual(errors={"base": error or "unknown"})

        configured = self._async_current_ids(include_ignore=False)
        found = await async_discover(self.hass)
        self._found = {d.serial: d for d in found if d.serial not in configured}
        if not self._found:
            return await self.async_step_manual()
        options = [
            SelectOptionDict(value=d.serial, label=f"{d.name} ({d.model}, {d.host})")
            for d in self._found.values()
        ]
        options.append(SelectOptionDict(value=MANUAL, label=MANUAL))
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_DEVICE): SelectSelector(
                        SelectSelectorConfig(
                            options=options,
                            mode=SelectSelectorMode.LIST,
                            translation_key="device",
                        )
                    )
                }
            ),
        )

    async def async_step_manual(
        self, user_input: dict[str, Any] | None = None, errors: dict[str, str] | None = None
    ) -> ConfigFlowResult:
        errors = dict(errors or {})
        if user_input is not None:
            result, error = await self._create(user_input[CONF_HOST], user_input[CONF_PORT])
            if result is not None:
                return result
            errors["base"] = error or "unknown"
        return self.async_show_form(step_id="manual", data_schema=_schema(), errors=errors)

    async def async_step_dhcp(self, discovery_info: DhcpServiceInfo) -> ConfigFlowResult:
        """A device with PreSonus's MAC prefix was seen on the network.

        This also works before any console is set up (the UDP announcements are only
        listened to once the integration is loaded). Other PreSonus devices share the
        prefix, so ask the device for its serial first.
        """
        host = discovery_info.ip
        self._async_abort_entries_match({CONF_HOST: host})  # known console: no probe
        try:
            serial, title, model = await _probe_details(host, DEFAULT_PORT)
        except CannotConnect, NoSerial, TimeoutError, OSError:
            return self.async_abort(reason="not_studiolive")
        await self.async_set_unique_id(serial)
        self._abort_if_unique_id_configured(updates={CONF_HOST: host})
        self._discovered = DiscoveredDevice(host=host, model=model, serial=serial, name=title)
        self.context["title_placeholders"] = {"name": title}
        return await self.async_step_discovery_confirm()

    async def async_step_integration_discovery(
        self, discovery_info: DiscoveryInfoType
    ) -> ConfigFlowResult:
        """A console announced itself; follow its address if it's already set up."""
        device = DiscoveredDevice(
            host=discovery_info[CONF_HOST],
            model=discovery_info["model"],
            serial=discovery_info["serial"],
            name=discovery_info["name"],
        )
        await self.async_set_unique_id(device.serial)
        self._abort_if_unique_id_configured(updates={CONF_HOST: device.host})
        self._discovered = device
        self.context["title_placeholders"] = {"name": device.name}
        return await self.async_step_discovery_confirm()

    async def async_step_discovery_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        assert self._discovered is not None
        device = self._discovered
        errors: dict[str, str] = {}
        if user_input is not None:
            result, error = await self._create(device.host, DEFAULT_PORT)
            if result is not None:
                return result
            errors["base"] = error or "unknown"
        self._set_confirm_only()
        return self.async_show_form(
            step_id="discovery_confirm",
            description_placeholders={
                "name": device.name,
                "model": device.model,
                "host": device.host,
            },
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                serial, _title = await _probe(user_input[CONF_HOST], user_input[CONF_PORT])
            except CannotConnect:
                errors["base"] = "cannot_connect"
            except NoSerial:
                errors["base"] = "no_serial"
            except Exception:
                _LOGGER.exception("Unexpected error")
                errors["base"] = "unknown"
            else:
                await self.async_set_unique_id(serial)
                self._abort_if_unique_id_mismatch(reason="wrong_device")
                return self.async_update_reload_and_abort(entry, data_updates=user_input)
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=_schema(entry.data[CONF_HOST], entry.data.get(CONF_PORT, DEFAULT_PORT)),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return StudioLiveOptionsFlow()


SECTION_CHANNELS = "channels"
SECTION_METERS = "meters"


class StudioLiveOptionsFlow(OptionsFlow):
    """Options: volume behaviour, which channels get entities, signal/clip sensors."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            # sections are only for the form; options stay flat
            flat = dict(user_input)
            for section_key in (SECTION_CHANNELS, SECTION_METERS):
                flat.update(flat.pop(section_key, {}))
            return self.async_create_entry(data={**self.config_entry.options, **flat})
        opts = self.config_entry.options
        channels = vol.Schema(
            {vol.Optional(key, default=opts.get(key, False)): bool for key in CHANNEL_KEYS}
        )
        meters = vol.Schema(
            {
                vol.Optional(
                    CONF_SIGNAL_SENSORS, default=opts.get(CONF_SIGNAL_SENSORS, False)
                ): bool,
                vol.Optional(
                    CONF_SIGNAL_DBFS, default=opts.get(CONF_SIGNAL_DBFS, DEFAULT_SIGNAL_DBFS)
                ): _number(-90, -10, 1, "dBFS"),
                vol.Optional(
                    CONF_SIGNAL_ON_DELAY,
                    default=opts.get(CONF_SIGNAL_ON_DELAY, DEFAULT_SIGNAL_ON_DELAY),
                ): _number(1, 60, 1, "s"),
                vol.Optional(
                    CONF_SIGNAL_OFF_HOLD,
                    default=opts.get(CONF_SIGNAL_OFF_HOLD, DEFAULT_SIGNAL_OFF_HOLD),
                ): _number(5, 3600, 5, "s"),
                vol.Optional(
                    CONF_CLIP_DBFS, default=opts.get(CONF_CLIP_DBFS, DEFAULT_CLIP_DBFS)
                ): _number(-20, 0, 0.5, "dBFS"),
                vol.Optional(
                    CONF_CLIP_HOLD, default=opts.get(CONF_CLIP_HOLD, DEFAULT_CLIP_HOLD)
                ): _number(5, 600, 5, "s"),
            }
        )
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        CONF_VOLUME_STEP,
                        default=opts.get(CONF_VOLUME_STEP, DEFAULT_VOLUME_STEP),
                    ): vol.All(vol.Coerce(float), vol.Range(min=0.5, max=10)),
                    vol.Optional(
                        CONF_MAX_DB, default=opts.get(CONF_MAX_DB, DEFAULT_MAX_DB)
                    ): _number(MIN_MAX_DB, MAX_DB, 0.5, "dB"),
                    vol.Optional(
                        CONF_POWER_MUTE, default=opts.get(CONF_POWER_MUTE, DEFAULT_POWER_MUTE)
                    ): bool,
                    vol.Optional(
                        CONF_OUTAGE_REPAIR, default=opts.get(CONF_OUTAGE_REPAIR, False)
                    ): bool,
                    vol.Optional(
                        CONF_SCENE_ENTITIES,
                        default=opts.get(CONF_SCENE_ENTITIES, DEFAULT_SCENE_ENTITIES),
                    ): bool,
                    vol.Required(SECTION_CHANNELS): section(channels, {"collapsed": False}),
                    vol.Required(SECTION_METERS): section(meters, {"collapsed": True}),
                }
            ),
        )
