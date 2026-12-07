"""Config flow for the Vitesy Local integration."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.config_entries import ConfigFlowResult
from homeassistant.components.bluetooth import BluetoothServiceInfoBleak
from homeassistant.const import CONF_NAME

from .const import (
    CONF_ADDRESS,
    CONF_DEVICE_TYPE,
    CONF_FAMILY,
    CONF_REVISION,
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DEVICE_TYPE_NAMES,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)
from .protocol import parse_name


def _device_type_options() -> dict[str, str]:
    return {
        f"{family}:{revision}": name
        for (family, revision), name in DEVICE_TYPE_NAMES.items()
    }


def _normalize_address(value: str) -> str:
    value = value.strip().replace("-", ":")
    if ":" not in value and len(value) == 12:
        value = ":".join(value[index : index + 2] for index in range(0, 12, 2))
    parts = value.split(":")
    if len(parts) != 6 or any(not 1 <= len(part) <= 2 for part in parts):
        raise ValueError("expected six groups")
    try:
        return ":".join(f"{int(part, 16):02x}" for part in parts)
    except ValueError as err:
        raise ValueError("not hexadecimal") from err


def _scan_interval_schema(default: int) -> vol.Schema:
    return vol.Schema(
        {
            vol.Optional(CONF_SCAN_INTERVAL, default=default): vol.All(
                vol.Coerce(int),
                vol.Range(min=MIN_SCAN_INTERVAL, max=MAX_SCAN_INTERVAL),
            )
        }
    )


class VitesyLocalConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Discover a Vitesy device, or add one by address."""

    VERSION = 1

    def __init__(self) -> None:
        self._discovery: dict[str, Any] | None = None

    async def async_step_bluetooth(
        self, discovery_info: BluetoothServiceInfoBleak
    ) -> ConfigFlowResult:
        address = discovery_info.address.lower()
        await self.async_set_unique_id(address)
        self._abort_if_unique_id_configured()

        name = discovery_info.name or address
        parsed = parse_name(name)
        self._discovery = {CONF_ADDRESS: address, CONF_NAME: name}
        if parsed is not None:
            self._discovery[CONF_FAMILY] = parsed.family
            self._discovery[CONF_REVISION] = parsed.revision

        self.context["title_placeholders"] = {"name": name}
        return await self.async_step_bluetooth_confirm()

    async def async_step_bluetooth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        assert self._discovery is not None
        known_type = self._discovery.get(CONF_FAMILY) is not None

        if user_input is not None:
            if not known_type:
                family, revision = user_input[CONF_DEVICE_TYPE].split(":", 1)
                self._discovery[CONF_FAMILY] = family
                self._discovery[CONF_REVISION] = revision
            return self.async_create_entry(
                title=self._discovery[CONF_NAME],
                data=self._discovery,
                options={CONF_SCAN_INTERVAL: DEFAULT_SCAN_INTERVAL},
            )

        if known_type:
            return self.async_show_form(
                step_id="bluetooth_confirm",
                description_placeholders={"name": self._discovery[CONF_NAME]},
            )
        return self.async_show_form(
            step_id="bluetooth_confirm",
            data_schema=vol.Schema(
                {vol.Required(CONF_DEVICE_TYPE): vol.In(_device_type_options())}
            ),
            description_placeholders={"name": self._discovery[CONF_NAME]},
        )

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        options = _device_type_options()

        if user_input is not None:
            try:
                address = _normalize_address(user_input[CONF_ADDRESS])
            except ValueError:
                errors["base"] = "invalid_address"
            else:
                await self.async_set_unique_id(address)
                self._abort_if_unique_id_configured()

                family, revision = user_input[CONF_DEVICE_TYPE].split(":", 1)
                name = (
                    user_input.get(CONF_NAME) or DEVICE_TYPE_NAMES[(family, revision)]
                )
                return self.async_create_entry(
                    title=name,
                    data={
                        CONF_ADDRESS: address,
                        CONF_NAME: name,
                        CONF_FAMILY: family,
                        CONF_REVISION: revision,
                    },
                    options={
                        CONF_SCAN_INTERVAL: user_input.get(
                            CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL
                        )
                    },
                )

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_ADDRESS): str,
                    vol.Optional(CONF_NAME, default=""): str,
                    vol.Required(CONF_DEVICE_TYPE): vol.In(options),
                    vol.Optional(
                        CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL
                    ): vol.All(
                        vol.Coerce(int),
                        vol.Range(min=MIN_SCAN_INTERVAL, max=MAX_SCAN_INTERVAL),
                    ),
                }
            ),
            errors=errors,
        )

    @staticmethod
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> config_entries.OptionsFlow:
        return VitesyLocalOptionsFlow()


class VitesyLocalOptionsFlow(config_entries.OptionsFlow):
    """Change the polling interval."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        current = self.config_entry.options.get(
            CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL
        )
        return self.async_show_form(
            step_id="init", data_schema=_scan_interval_schema(current)
        )
