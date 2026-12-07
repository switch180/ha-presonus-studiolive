"""Config flow for PreSonus StudioLive."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from aiostudiolive import CannotConnect, StudioLiveClient
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
)

from .const import (
    CONF_DCAS,
    CONF_FX,
    CONF_INPUTS,
    CONF_MAX_DB,
    CONF_POWER_MUTE,
    CONF_SEND_ENTITIES,
    CONF_SUBGROUPS,
    CONF_VOLUME_STEP,
    DEFAULT_MAX_DB,
    DEFAULT_PORT,
    DEFAULT_POWER_MUTE,
    DEFAULT_VOLUME_STEP,
    DOMAIN,
    MAX_DB,
    MIN_MAX_DB,
)

_LOGGER = logging.getLogger(__name__)


async def _probe(host: str, port: int) -> tuple[str, str]:
    """Connect once; return (serial, title)."""
    client = StudioLiveClient(host, port, client_name="Home Assistant", auto_reconnect=False)
    try:
        await client.connect(timeout=10)
        serial = client.serial or host
        title = client.get("global/devicename") or client.model or "StudioLive"
        return serial, str(title)
    finally:
        await client.close()


def _schema(host: str = "", port: int = DEFAULT_PORT) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_HOST, default=host): str,
            vol.Optional(CONF_PORT, default=port): vol.All(int, vol.Range(min=1, max=65535)),
        }
    )


class StudioLiveConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                serial, title = await _probe(user_input[CONF_HOST], user_input[CONF_PORT])
            except CannotConnect:
                errors["base"] = "cannot_connect"
            except Exception:
                _LOGGER.exception("Unexpected error")
                errors["base"] = "unknown"
            else:
                await self.async_set_unique_id(serial)
                self._abort_if_unique_id_configured(updates=user_input)
                return self.async_create_entry(title=title, data=user_input)
        return self.async_show_form(step_id="user", data_schema=_schema(), errors=errors)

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


class StudioLiveOptionsFlow(OptionsFlow):
    """Options: volume step, max level at 100%, and which channels get entities."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        opts = self.config_entry.options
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
                    ): vol.All(
                        NumberSelector(
                            NumberSelectorConfig(
                                min=MIN_MAX_DB,
                                max=MAX_DB,
                                step=0.5,
                                unit_of_measurement="dB",
                                mode=NumberSelectorMode.BOX,
                            )
                        ),
                        vol.Coerce(float),
                    ),
                    vol.Optional(
                        CONF_POWER_MUTE, default=opts.get(CONF_POWER_MUTE, DEFAULT_POWER_MUTE)
                    ): bool,
                    **{
                        vol.Optional(key, default=opts.get(key, False)): bool
                        for key in (CONF_INPUTS, CONF_FX, CONF_SUBGROUPS, CONF_DCAS)
                    },
                    vol.Optional(
                        CONF_SEND_ENTITIES, default=opts.get(CONF_SEND_ENTITIES, False)
                    ): bool,
                }
            ),
        )
