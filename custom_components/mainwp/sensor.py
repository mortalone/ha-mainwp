"""Sensor platform for the MainWP integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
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
    """Set up MainWP sensor entities."""
    coordinator: MainWPDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id]

    entities: list[SensorEntity] = [
        MainWPTotalUpdatesSensor(coordinator, entry),
        MainWPSitesCountSensor(coordinator, entry),
        MainWPPluginUpdatesSensor(coordinator, entry),
        MainWPThemeUpdatesSensor(coordinator, entry),
        MainWPCoreUpdatesSensor(coordinator, entry),
        MainWPDiagnosticsSensor(coordinator, entry),
    ]

    if coordinator.data:
        for site_id in coordinator.data.sites:
            entities.append(MainWPSiteUpdatesSensor(coordinator, entry, site_id))

    async_add_entities(entities)


class MainWPTotalUpdatesSensor(MainWPHubEntity, SensorEntity):
    """Total pending updates across all MainWP sites."""

    _attr_translation_key = "total_updates"
    _attr_icon = "mdi:package-up"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: MainWPDataUpdateCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry, "total_updates")

    @property
    def native_value(self) -> int:
        return self.coordinator.data.total_updates if self.coordinator.data else 0

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        if not self.coordinator.data:
            return {}
        data = self.coordinator.data
        sites_with_updates = [
            {
                "site_id": s.site_id,
                "name": s.name,
                "url": s.url,
                "total": s.total_updates,
                "wp": s.wp_update_count,
                "plugins": s.plugin_update_count,
                "themes": s.theme_update_count,
                "translations": s.translation_updates,
            }
            for s in data.sites.values()
            if s.total_updates > 0
        ]
        return {
            "wp_core": data.total_wp_updates,
            "plugins": data.total_plugin_updates,
            "themes": data.total_theme_updates,
            "translations": data.total_translation_updates,
            "sites_with_updates_count": len(sites_with_updates),
            "sites_with_updates": sites_with_updates,
        }


class MainWPSitesCountSensor(MainWPHubEntity, SensorEntity):
    """Total connected WordPress sites in MainWP."""

    _attr_translation_key = "sites_count"
    _attr_icon = "mdi:wordpress"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: MainWPDataUpdateCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry, "sites_count")

    @property
    def native_value(self) -> int:
        return len(self.coordinator.data.sites) if self.coordinator.data else 0

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        if not self.coordinator.data:
            return {}
        data = self.coordinator.data
        return {
            "online": data.online_sites,
            "offline": data.offline_sites,
            "with_sync_errors": data.sites_with_sync_errors,
            "suspended": data.suspended_sites,
            "sites": [
                {
                    "site_id": s.site_id,
                    "name": s.name,
                    "url": s.url,
                    "online": s.online,
                    "updates": s.total_updates,
                }
                for s in data.sites.values()
            ],
        }


class MainWPPluginUpdatesSensor(MainWPHubEntity, SensorEntity):
    """Total pending plugin updates across all sites."""

    _attr_translation_key = "plugin_updates"
    _attr_icon = "mdi:puzzle-outline"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: MainWPDataUpdateCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry, "plugin_updates")

    @property
    def native_value(self) -> int:
        return self.coordinator.data.total_plugin_updates if self.coordinator.data else 0


class MainWPThemeUpdatesSensor(MainWPHubEntity, SensorEntity):
    """Total pending theme updates across all sites."""

    _attr_translation_key = "theme_updates"
    _attr_icon = "mdi:palette-outline"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: MainWPDataUpdateCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry, "theme_updates")

    @property
    def native_value(self) -> int:
        return self.coordinator.data.total_theme_updates if self.coordinator.data else 0


class MainWPCoreUpdatesSensor(MainWPHubEntity, SensorEntity):
    """Total pending WordPress core updates across all sites."""

    _attr_translation_key = "wp_core_updates"
    _attr_icon = "mdi:wordpress"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: MainWPDataUpdateCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry, "wp_core_updates")

    @property
    def native_value(self) -> int:
        return self.coordinator.data.total_wp_updates if self.coordinator.data else 0


class MainWPDiagnosticsSensor(MainWPHubEntity, SensorEntity):
    """Diagnostic telemetry sensor exposing API health, heartbeat, and last action."""

    _attr_translation_key = "diagnostics"
    _attr_icon = "mdi:heart-pulse"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: MainWPDataUpdateCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry, "diagnostics")

    @property
    def available(self) -> bool:
        """Keep diagnostic sensor readable even if last poll failed."""
        return True

    @property
    def native_value(self) -> str:
        return "busy" if self.coordinator.action_in_progress else self.coordinator.api_status

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return self.coordinator.get_diagnostics()


class MainWPSiteUpdatesSensor(MainWPSiteEntity, SensorEntity):
    """Pending updates sensor for an individual WordPress child site."""

    _attr_translation_key = "site_updates"
    _attr_icon = "mdi:update"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(
        self,
        coordinator: MainWPDataUpdateCoordinator,
        entry: ConfigEntry,
        site_id: int,
    ) -> None:
        super().__init__(coordinator, entry, site_id, "updates")

    @property
    def native_value(self) -> int | None:
        return self.site.total_updates if self.site else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        site = self.site
        if not site:
            return {}
        return {
            "site_id": site.site_id,
            "url": site.url,
            "wp_version": site.wp_version,
            "php_version": site.php_version,
            "active_theme": site.active_theme,
            "http_status": site.http_status,
            "health_score": site.health_score,
            "health_status": site.health_status,
            "last_sync": site.last_sync,
            "sync_errors": site.sync_errors,
            "suspended": site.suspended,
            "wp_update": site.wp_update,
            "plugin_updates_count": site.plugin_update_count,
            "plugin_updates": site.plugin_updates,
            "theme_updates_count": site.theme_update_count,
            "theme_updates": site.theme_updates,
            "translation_updates_count": site.translation_updates,
        }
