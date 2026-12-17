"""Button platform for 1-click MainWP sync and updates."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import MainWPError
from .const import DOMAIN
from .coordinator import MainWPDataUpdateCoordinator
from .entity import MainWPHubEntity, MainWPSiteEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up MainWP button entities."""
    coordinator: MainWPDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id]

    entities: list[ButtonEntity] = [
        MainWPSyncAllButton(coordinator, entry),
        MainWPUpdateAllButton(coordinator, entry),
        MainWPCheckAllSitesButton(coordinator, entry),
    ]

    if coordinator.data:
        for site_id in coordinator.data.sites:
            entities.extend(
                [
                    MainWPSiteSyncButton(coordinator, entry, site_id),
                    MainWPSiteUpdateAllButton(coordinator, entry, site_id),
                    MainWPSiteUpdatePluginsButton(coordinator, entry, site_id),
                ]
            )

    async_add_entities(entities)


class MainWPSyncAllButton(MainWPHubEntity, ButtonEntity):
    """Button to sync all connected WordPress sites."""

    _attr_translation_key = "sync_all"
    _attr_icon = "mdi:sync"

    def __init__(self, coordinator: MainWPDataUpdateCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry, "sync_all")

    async def async_press(self) -> None:
        try:
            await self.coordinator.async_run_action(
                "sync_all",
                "button_press",
                self.coordinator.client.async_sync_all_sites,
            )
        except MainWPError as err:
            raise HomeAssistantError(str(err)) from err


class MainWPUpdateAllButton(MainWPHubEntity, ButtonEntity):
    """Button to update everything (WordPress core, plugins, themes, translations) on all sites."""

    _attr_translation_key = "update_all"
    _attr_icon = "mdi:update"

    def __init__(self, coordinator: MainWPDataUpdateCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry, "update_all")

    async def async_press(self) -> None:
        try:
            await self.coordinator.async_run_action(
                "update_all",
                "button_press",
                self.coordinator.client.async_update_all,
            )
        except MainWPError as err:
            raise HomeAssistantError(str(err)) from err


class MainWPCheckAllSitesButton(MainWPHubEntity, ButtonEntity):
    """Button to trigger online/offline check for all sites."""

    _attr_translation_key = "check_all_sites"
    _attr_icon = "mdi:web-check"

    def __init__(self, coordinator: MainWPDataUpdateCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry, "check_all_sites")

    async def async_press(self) -> None:
        try:
            await self.coordinator.async_run_action(
                "check_all_sites",
                "button_press",
                self.coordinator.client.async_check_all_sites,
            )
        except MainWPError as err:
            raise HomeAssistantError(str(err)) from err


class MainWPSiteSyncButton(MainWPSiteEntity, ButtonEntity):
    """Button to sync a single WordPress child site."""

    _attr_translation_key = "site_sync"
    _attr_icon = "mdi:sync"

    def __init__(
        self,
        coordinator: MainWPDataUpdateCoordinator,
        entry: ConfigEntry,
        site_id: int,
    ) -> None:
        super().__init__(coordinator, entry, site_id, "sync")

    async def async_press(self) -> None:
        try:
            await self.coordinator.async_run_action(
                f"sync_site:{self._site_id}",
                "button_press",
                lambda: self.coordinator.client.async_sync_site(self._site_id),
            )
        except MainWPError as err:
            raise HomeAssistantError(str(err)) from err


class MainWPSiteUpdateAllButton(MainWPSiteEntity, ButtonEntity):
    """Button to update all items on a single WordPress child site."""

    _attr_translation_key = "site_update_all"
    _attr_icon = "mdi:update"

    def __init__(
        self,
        coordinator: MainWPDataUpdateCoordinator,
        entry: ConfigEntry,
        site_id: int,
    ) -> None:
        super().__init__(coordinator, entry, site_id, "update_all")

    async def async_press(self) -> None:
        try:
            await self.coordinator.async_run_action(
                f"update_site:{self._site_id}:all",
                "button_press",
                lambda: self.coordinator.client.async_update_site(self._site_id, "all"),
            )
        except MainWPError as err:
            raise HomeAssistantError(str(err)) from err


class MainWPSiteUpdatePluginsButton(MainWPSiteEntity, ButtonEntity):
    """Button to update plugins only on a single WordPress child site."""

    _attr_translation_key = "site_update_plugins"
    _attr_icon = "mdi:puzzle-outline"

    def __init__(
        self,
        coordinator: MainWPDataUpdateCoordinator,
        entry: ConfigEntry,
        site_id: int,
    ) -> None:
        super().__init__(coordinator, entry, site_id, "update_plugins")

    async def async_press(self) -> None:
        try:
            await self.coordinator.async_run_action(
                f"update_site:{self._site_id}:plugins",
                "button_press",
                lambda: self.coordinator.client.async_update_site(self._site_id, "plugins"),
            )
        except MainWPError as err:
            raise HomeAssistantError(str(err)) from err
