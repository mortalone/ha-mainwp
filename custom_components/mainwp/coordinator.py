"""DataUpdateCoordinator for the MainWP integration."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import logging
import time
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    MainWPApiClient,
    MainWPAuthError,
    MainWPConnectionError,
    MainWPError,
    _extract_named_updates,
    _extract_translation_count,
    _extract_wp_update,
    is_site_online,
)
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)


@dataclass
class MainWPSiteData:
    """Normalized state and update summary for a single WordPress child site."""

    site_id: int
    name: str
    url: str
    online: bool
    wp_version: str = ""
    php_version: str = ""
    active_theme: str = ""
    http_status: str = ""
    health_score: str = ""
    health_status: str = ""
    last_sync: str = ""
    sync_errors: str = ""
    suspended: bool = False
    wp_update: dict[str, str] | None = None
    plugin_updates: list[dict[str, str]] = field(default_factory=list)
    theme_updates: list[dict[str, str]] = field(default_factory=list)
    translation_updates: int = 0

    @property
    def wp_update_count(self) -> int:
        """Return 1 if a WordPress core update is pending, else 0."""
        return 1 if self.wp_update else 0

    @property
    def plugin_update_count(self) -> int:
        """Return number of pending plugin updates."""
        return len(self.plugin_updates)

    @property
    def theme_update_count(self) -> int:
        """Return number of pending theme updates."""
        return len(self.theme_updates)

    @property
    def total_updates(self) -> int:
        """Return total pending updates for this site."""
        return (
            self.wp_update_count
            + self.plugin_update_count
            + self.theme_update_count
            + self.translation_updates
        )


@dataclass
class MainWPData:
    """Aggregated MainWP state returned by the coordinator."""

    sites: dict[int, MainWPSiteData] = field(default_factory=dict)
    total_wp_updates: int = 0
    total_plugin_updates: int = 0
    total_theme_updates: int = 0
    total_translation_updates: int = 0
    total_updates: int = 0
    online_sites: int = 0
    offline_sites: int = 0
    sites_with_sync_errors: int = 0
    suspended_sites: int = 0


def build_mainwp_data(
    raw_sites: list[dict[str, Any]],
    updates_by_site: dict[int, dict[str, Any]],
) -> MainWPData:
    """Merge raw MainWP site objects with pending updates into MainWPData."""
    data = MainWPData()

    for raw in raw_sites:
        try:
            site_id = int(raw["id"])
        except (KeyError, ValueError, TypeError):
            continue

        upd = updates_by_site.get(site_id)
        if upd is not None:
            wp_upd = upd.get("wp")
            plugin_upds = list(upd.get("plugins") or [])
            theme_upds = list(upd.get("themes") or [])
            trans_count = int(upd.get("translations") or 0)
        else:
            wp_upd = _extract_wp_update(raw.get("wp_upgrades"))
            plugin_upds = _extract_named_updates(raw.get("plugin_upgrades"))
            theme_upds = _extract_named_updates(raw.get("theme_upgrades"))
            trans_count = _extract_translation_count(raw.get("translation_upgrades"))

        suspended = str(raw.get("suspended") or "0") in ("1", "true", "True")
        online = is_site_online(raw)
        sync_errors = str(raw.get("sync_errors") or "").strip()

        site = MainWPSiteData(
            site_id=site_id,
            name=str(raw.get("name") or raw.get("url") or f"Site {site_id}"),
            url=str(raw.get("url") or ""),
            online=online,
            wp_version=str(raw.get("wp_version") or ""),
            php_version=str(raw.get("php_version") or ""),
            active_theme=str(raw.get("active_theme") or ""),
            http_status=str(raw.get("http_status") or ""),
            health_score=str(raw.get("health_score") or ""),
            health_status=str(raw.get("health_status") or ""),
            last_sync=str(raw.get("last_sync") or ""),
            sync_errors=sync_errors,
            suspended=suspended,
            wp_update=wp_upd,
            plugin_updates=plugin_upds,
            theme_updates=theme_upds,
            translation_updates=trans_count,
        )

        data.sites[site_id] = site
        data.total_wp_updates += site.wp_update_count
        data.total_plugin_updates += site.plugin_update_count
        data.total_theme_updates += site.theme_update_count
        data.total_translation_updates += site.translation_updates
        data.total_updates += site.total_updates
        if site.online:
            data.online_sites += 1
        else:
            data.offline_sites += 1
        if site.sync_errors:
            data.sites_with_sync_errors += 1
        if site.suspended:
            data.suspended_sites += 1

    return data


class MainWPDataUpdateCoordinator(DataUpdateCoordinator[MainWPData]):
    """Coordinator managing polling, actions, and diagnostic telemetry for MainWP."""

    def __init__(
        self,
        hass: HomeAssistant,
        client: MainWPApiClient,
        scan_interval_minutes: int,
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{client.host}",
            update_interval=timedelta(minutes=scan_interval_minutes),
        )
        self.client = client
        self._action_lock = asyncio.Lock()

        # Diagnostic telemetry (Observability & Self-Check Standard)
        self.api_status: str = "initializing"
        self.last_poll_utc: str | None = None
        self.last_poll_duration_ms: int | None = None
        self.last_action: str | None = None
        self.last_action_reason: str | None = None
        self.last_action_result: str | None = None
        self.last_action_utc: str | None = None
        self.last_error: str | None = None
        self.consecutive_errors: int = 0

    @property
    def action_in_progress(self) -> bool:
        """Return True when a sync or update action is currently running."""
        return self._action_lock.locked()

    def get_diagnostics(self) -> dict[str, Any]:
        """Return diagnostic telemetry attributes for sensor.mainwp_diagnostics."""
        return {
            "host": self.client.host,
            "base_url": self.client.base_url,
            "api_status": "busy" if self.action_in_progress else self.api_status,
            "last_poll_utc": self.last_poll_utc,
            "last_poll_duration_ms": self.last_poll_duration_ms,
            "last_sites_raw_count": self.client.last_sites_raw_count,
            "last_sites_response_keys": self.client.last_sites_response_keys,
            "last_updates_response_keys": self.client.last_updates_response_keys,
            "last_action": self.last_action,
            "last_action_reason": self.last_action_reason,
            "last_action_result": self.last_action_result,
            "last_action_utc": self.last_action_utc,
            "last_error": self.last_error,
            "consecutive_errors": self.consecutive_errors,
            "scan_interval_minutes": int(self.update_interval.total_seconds() // 60)
            if self.update_interval
            else None,
        }

    async def _async_update_data(self) -> MainWPData:
        """Fetch sites and pending updates from MainWP."""
        started = time.monotonic()
        try:
            raw_sites, updates_by_site = await asyncio.gather(
                self.client.async_get_sites(),
                self.client.async_get_updates(),
            )
            merged = build_mainwp_data(raw_sites, updates_by_site)
            self.last_poll_duration_ms = int((time.monotonic() - started) * 1000)
            self.last_poll_utc = datetime.now(timezone.utc).isoformat()
            self.api_status = "ok"
            self.last_error = None
            self.consecutive_errors = 0
            return merged
        except MainWPAuthError as err:
            self.api_status = "auth_error"
            self.last_error = str(err)
            self.consecutive_errors += 1
            raise ConfigEntryAuthFailed(str(err)) from err
        except (MainWPConnectionError, MainWPError) as err:
            self.api_status = "error"
            self.last_error = str(err)
            self.consecutive_errors += 1
            raise UpdateFailed(str(err)) from err

    async def async_run_action(
        self,
        action_name: str,
        reason: str,
        coro_factory: Any,
    ) -> dict[str, Any]:
        """Execute a MainWP write action safely, record telemetry, and refresh state."""
        if self._action_lock.locked():
            self.last_action = action_name
            self.last_action_reason = reason
            self.last_action_result = "skipped: another action is already running"
            self.last_action_utc = datetime.now(timezone.utc).isoformat()
            self.async_update_listeners()
            raise MainWPError("Another MainWP sync or update action is already running")

        result: dict[str, Any] = {}
        try:
            async with self._action_lock:
                self.last_action = action_name
                self.last_action_reason = reason
                self.last_action_result = "running"
                self.last_action_utc = datetime.now(timezone.utc).isoformat()
                self.async_update_listeners()

                try:
                    response = await coro_factory()
                    msg = (
                        response.get("message")
                        if isinstance(response, dict) and response.get("message")
                        else "ok"
                    )
                    self.last_action_result = f"ok: {msg}"
                    self.last_error = None
                    result = response if isinstance(response, dict) else {"result": response}
                except MainWPError as err:
                    self.last_action_result = f"error: {err}"
                    self.last_error = str(err)
                    raise
                finally:
                    self.last_action_utc = datetime.now(timezone.utc).isoformat()
        finally:
            # Lock is now released so listeners see api_status="ok" instead of "busy".
            self.async_update_listeners()
            try:
                await self.async_request_refresh()
            except Exception:  # noqa: BLE001
                _LOGGER.debug("Post-action refresh failed", exc_info=True)
        return result
