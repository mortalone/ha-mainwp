"""Config flow and options flow for the MainWP integration."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import (
    MainWPApiClient,
    MainWPAuthError,
    MainWPConnectionError,
    MainWPError,
    normalize_base_url,
)
from .const import (
    CONF_API_KEY,
    CONF_SCAN_INTERVAL,
    CONF_URL,
    CONF_VERIFY_SSL,
    DEFAULT_SCAN_INTERVAL_MINUTES,
    DEFAULT_VERIFY_SSL,
    DOMAIN,
    MAX_SCAN_INTERVAL_MINUTES,
    MIN_SCAN_INTERVAL_MINUTES,
)

_LOGGER = logging.getLogger(__name__)


class MainWPConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for MainWP."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize the config flow."""
        self._reauth_entry: config_entries.ConfigEntry | None = None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Handle the initial configuration step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            try:
                base_url = normalize_base_url(user_input[CONF_URL])
            except ValueError:
                errors["base"] = "invalid_url"
            else:
                api_key = user_input[CONF_API_KEY].strip()
                verify_ssl = bool(user_input.get(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL))
                scan_interval = int(
                    user_input.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL_MINUTES)
                )

                session = async_get_clientsession(self.hass, verify_ssl=verify_ssl)
                client = MainWPApiClient(session, base_url, api_key, verify_ssl=verify_ssl)

                try:
                    await client.async_test_connection()
                except MainWPAuthError:
                    errors["base"] = "invalid_auth"
                except MainWPConnectionError:
                    errors["base"] = "cannot_connect"
                except MainWPError:
                    errors["base"] = "cannot_connect"
                except Exception:  # noqa: BLE001
                    _LOGGER.exception("Unexpected exception testing MainWP connection")
                    errors["base"] = "unknown"
                else:
                    await self.async_set_unique_id(base_url.lower())
                    self._abort_if_unique_id_configured()
                    return self.async_create_entry(
                        title=f"MainWP ({client.host})",
                        data={
                            CONF_URL: base_url,
                            CONF_API_KEY: api_key,
                            CONF_VERIFY_SSL: verify_ssl,
                        },
                        options={
                            CONF_SCAN_INTERVAL: scan_interval,
                        },
                    )

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_URL,
                    default=(user_input or {}).get(CONF_URL, "https://"),
                ): str,
                vol.Required(CONF_API_KEY): str,
                vol.Optional(
                    CONF_SCAN_INTERVAL,
                    default=(user_input or {}).get(
                        CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL_MINUTES
                    ),
                ): vol.All(
                    vol.Coerce(int),
                    vol.Range(
                        min=MIN_SCAN_INTERVAL_MINUTES, max=MAX_SCAN_INTERVAL_MINUTES
                    ),
                ),
                vol.Optional(
                    CONF_VERIFY_SSL,
                    default=(user_input or {}).get(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL),
                ): bool,
            }
        )

        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_reauth(self, entry_data: dict[str, Any]) -> FlowResult:
        """Handle reauthentication when API key is rejected."""
        self._reauth_entry = self.hass.config_entries.async_get_entry(
            self.context["entry_id"]
        )
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Confirm updated MainWP API key."""
        errors: dict[str, str] = {}
        assert self._reauth_entry is not None

        if user_input is not None:
            base_url = self._reauth_entry.data[CONF_URL]
            verify_ssl = self._reauth_entry.data.get(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL)
            api_key = user_input[CONF_API_KEY].strip()
            session = async_get_clientsession(self.hass, verify_ssl=verify_ssl)
            client = MainWPApiClient(session, base_url, api_key, verify_ssl=verify_ssl)

            try:
                await client.async_test_connection()
            except MainWPAuthError:
                errors["base"] = "invalid_auth"
            except (MainWPConnectionError, MainWPError):
                errors["base"] = "cannot_connect"
            else:
                self.hass.config_entries.async_update_entry(
                    self._reauth_entry,
                    data={**self._reauth_entry.data, CONF_API_KEY: api_key},
                )
                await self.hass.config_entries.async_reload(self._reauth_entry.entry_id)
                return self.async_abort(reason="reauth_successful")

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_API_KEY): str}),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> MainWPOptionsFlowHandler:
        """Return options flow handler."""
        return MainWPOptionsFlowHandler(config_entry)


class MainWPOptionsFlowHandler(config_entries.OptionsFlow):
    """Handle MainWP options."""

    def __init__(self, config_entry: config_entries.ConfigEntry) -> None:
        self._config_entry = config_entry

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Manage MainWP options."""
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        current_interval = self._config_entry.options.get(
            CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL_MINUTES
        )
        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_SCAN_INTERVAL,
                    default=current_interval,
                ): vol.All(
                    vol.Coerce(int),
                    vol.Range(
                        min=MIN_SCAN_INTERVAL_MINUTES, max=MAX_SCAN_INTERVAL_MINUTES
                    ),
                ),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
