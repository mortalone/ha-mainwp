"""Binary sensor platform for the MainWP integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import MainWPDataUpdateCoordinator
from .entity import MainWPHubEntity, MainWPSiteEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up MainWP binary sensor entities."""
    coordinator: MainWPDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id]

    entities: list[BinarySensorEntity] = [
        MainWPUpdatesAvailableBinarySensor(coordinator, entry),
    ]

    if coordinator.data:
        for site_id in coordinator.data.sites:
            entities.append(MainWPSiteOnlineBinarySensor(coordinator, entry, site_id))

    async_add_entities(entities)


class MainWPUpdatesAvailableBinarySensor(MainWPHubEntity, BinarySensorEntity):
    """Binary sensor indicating whether any WordPress site has pending updates."""

    _attr_translation_key = "updates_available"
    _attr_device_class = BinarySensorDeviceClass.UPDATE

    def __init__(self, coordinator: MainWPDataUpdateCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry, "updates_available")

    @property
    def is_on(self) -> bool:
        return bool(self.coordinator.data and self.coordinator.data.total_updates > 0)


class MainWPSiteOnlineBinarySensor(MainWPSiteEntity, BinarySensorEntity):
    """Connectivity binary sensor for an individual WordPress child site."""

    _attr_translation_key = "site_status"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    def __init__(
        self,
        coordinator: MainWPDataUpdateCoordinator,
        entry: ConfigEntry,
        site_id: int,
    ) -> None:
        super().__init__(coordinator, entry, site_id, "status")

    @property
    def is_on(self) -> bool | None:
        return self.site.online if self.site else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        site = self.site
        if not site:
            return {}
        return {
            "url": site.url,
            "http_status": site.http_status,
            "sync_errors": site.sync_errors,
            "last_sync": site.last_sync,
            "suspended": site.suspended,
        }
