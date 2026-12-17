"""The MainWP integration for Home Assistant."""

from __future__ import annotations

import logging

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import MainWPApiClient, MainWPError
from .const import (
    ATTR_SITE_ID,
    ATTR_TARGET,
    CONF_API_KEY,
    CONF_SCAN_INTERVAL,
    CONF_URL,
    CONF_VERIFY_SSL,
    DEFAULT_SCAN_INTERVAL_MINUTES,
    DEFAULT_VERIFY_SSL,
    DOMAIN,
    PLATFORMS,
    SERVICE_SYNC_ALL,
    SERVICE_SYNC_SITE,
    SERVICE_UPDATE_ALL,
    SERVICE_UPDATE_SITE,
    UPDATE_TARGETS,
)
from .coordinator import MainWPDataUpdateCoordinator

_LOGGER = logging.getLogger(__name__)

SERVICE_SYNC_SITE_SCHEMA = vol.Schema({vol.Required(ATTR_SITE_ID): cv.positive_int})
SERVICE_UPDATE_SITE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_SITE_ID): cv.positive_int,
        vol.Optional(ATTR_TARGET, default="all"): vol.In(UPDATE_TARGETS),
    }
)


def _get_coordinators(hass: HomeAssistant) -> list[MainWPDataUpdateCoordinator]:
    """Return all active MainWP coordinators."""
    return list(hass.data.get(DOMAIN, {}).values())


def _register_services(hass: HomeAssistant) -> None:
    """Register domain services once."""
    if hass.services.has_service(DOMAIN, SERVICE_SYNC_ALL):
        return

    async def handle_sync_all(call: ServiceCall) -> None:
        for coordinator in _get_coordinators(hass):
            try:
                await coordinator.async_run_action(
                    "sync_all",
                    "service_call",
                    coordinator.client.async_sync_all_sites,
                )
            except MainWPError as err:
                raise HomeAssistantError(str(err)) from err

    async def handle_sync_site(call: ServiceCall) -> None:
        site_id = int(call.data[ATTR_SITE_ID])
        for coordinator in _get_coordinators(hass):
            if coordinator.data and site_id in coordinator.data.sites:
                try:
                    await coordinator.async_run_action(
                        f"sync_site:{site_id}",
                        "service_call",
                        lambda c=coordinator: c.client.async_sync_site(site_id),
                    )
                    return
                except MainWPError as err:
                    raise HomeAssistantError(str(err)) from err
        raise HomeAssistantError(f"MainWP site_id {site_id} not found")

    async def handle_update_all(call: ServiceCall) -> None:
        for coordinator in _get_coordinators(hass):
            try:
                await coordinator.async_run_action(
                    "update_all",
                    "service_call",
                    coordinator.client.async_update_all,
                )
            except MainWPError as err:
                raise HomeAssistantError(str(err)) from err

    async def handle_update_site(call: ServiceCall) -> None:
        site_id = int(call.data[ATTR_SITE_ID])
        target = str(call.data.get(ATTR_TARGET, "all"))
        for coordinator in _get_coordinators(hass):
            if coordinator.data and site_id in coordinator.data.sites:
                try:
                    await coordinator.async_run_action(
                        f"update_site:{site_id}:{target}",
                        "service_call",
                        lambda c=coordinator: c.client.async_update_site(site_id, target),
                    )
                    return
                except MainWPError as err:
                    raise HomeAssistantError(str(err)) from err
        raise HomeAssistantError(f"MainWP site_id {site_id} not found")

    hass.services.async_register(DOMAIN, SERVICE_SYNC_ALL, handle_sync_all)
    hass.services.async_register(
        DOMAIN, SERVICE_SYNC_SITE, handle_sync_site, schema=SERVICE_SYNC_SITE_SCHEMA
    )
    hass.services.async_register(DOMAIN, SERVICE_UPDATE_ALL, handle_update_all)
    hass.services.async_register(
        DOMAIN,
        SERVICE_UPDATE_SITE,
        handle_update_site,
        schema=SERVICE_UPDATE_SITE_SCHEMA,
    )


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up MainWP from a config entry."""
    verify_ssl = bool(entry.data.get(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL))
    scan_interval = int(
        entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL_MINUTES)
    )

    session = async_get_clientsession(hass, verify_ssl=verify_ssl)
    client = MainWPApiClient(
        session=session,
        base_url=entry.data[CONF_URL],
        api_key=entry.data[CONF_API_KEY],
        verify_ssl=verify_ssl,
    )

    coordinator = MainWPDataUpdateCoordinator(hass, client, scan_interval)
    await coordinator.async_config_entry_first_refresh()

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    _register_services(hass)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload MainWP entry when options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a MainWP config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
        if not hass.data.get(DOMAIN):
            for service in (
                SERVICE_SYNC_ALL,
                SERVICE_SYNC_SITE,
                SERVICE_UPDATE_ALL,
                SERVICE_UPDATE_SITE,
            ):
                if hass.services.has_service(DOMAIN, service):
                    hass.services.async_remove(DOMAIN, service)
    return unload_ok
