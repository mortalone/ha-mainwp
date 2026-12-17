"""Shared entity base classes and device helpers for MainWP."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import MainWPDataUpdateCoordinator, MainWPSiteData


def hub_device_info(entry: ConfigEntry, coordinator: MainWPDataUpdateCoordinator) -> DeviceInfo:
    """Return DeviceInfo for the MainWP Dashboard hub device."""
    return DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)},
        name=f"MainWP ({coordinator.client.host})",
        manufacturer="MainWP",
        model="MainWP Dashboard (REST API v2)",
        entry_type=DeviceEntryType.SERVICE,
        configuration_url=coordinator.client.base_url,
    )


def site_device_info(
    entry: ConfigEntry,
    coordinator: MainWPDataUpdateCoordinator,
    site: MainWPSiteData,
) -> DeviceInfo:
    """Return DeviceInfo for an individual WordPress child site."""
    return DeviceInfo(
        identifiers={(DOMAIN, f"{entry.entry_id}_site_{site.site_id}")},
        name=site.name,
        manufacturer="WordPress",
        model=f"WordPress {site.wp_version}" if site.wp_version else "WordPress Site",
        sw_version=f"WP {site.wp_version} / PHP {site.php_version}".strip(" /"),
        via_device=(DOMAIN, entry.entry_id),
        configuration_url=site.url or coordinator.client.base_url,
    )


class MainWPHubEntity(CoordinatorEntity[MainWPDataUpdateCoordinator]):
    """Base entity attached to the MainWP Dashboard hub device."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: MainWPDataUpdateCoordinator,
        entry: ConfigEntry,
        unique_suffix: str,
    ) -> None:
        """Initialize the hub entity."""
        super().__init__(coordinator)
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_{unique_suffix}"
        self._attr_device_info = hub_device_info(entry, coordinator)


class MainWPSiteEntity(CoordinatorEntity[MainWPDataUpdateCoordinator]):
    """Base entity attached to an individual WordPress child site device."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: MainWPDataUpdateCoordinator,
        entry: ConfigEntry,
        site_id: int,
        unique_suffix: str,
    ) -> None:
        """Initialize the site entity."""
        super().__init__(coordinator)
        self._entry = entry
        self._site_id = site_id
        self._attr_unique_id = f"{entry.entry_id}_site_{site_id}_{unique_suffix}"
        site = coordinator.data.sites.get(site_id) if coordinator.data else None
        if site is not None:
            self._attr_device_info = site_device_info(entry, coordinator, site)

    @property
    def site(self) -> MainWPSiteData | None:
        """Return current site data from coordinator."""
        if not self.coordinator.data:
            return None
        return self.coordinator.data.sites.get(self._site_id)

    @property
    def available(self) -> bool:
        """Entity is available if coordinator succeeded and site still exists."""
        return super().available and self.site is not None
