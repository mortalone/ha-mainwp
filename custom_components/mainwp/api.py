"""Async API client for MainWP REST API v2."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any
from urllib.parse import urlparse

import aiohttp

from .const import ACTION_TIMEOUT_SECONDS, API_PREFIX, READ_TIMEOUT_SECONDS

_LOGGER = logging.getLogger(__name__)


class MainWPError(Exception):
    """Base exception for MainWP API errors."""


class MainWPAuthError(MainWPError):
    """Raised when MainWP rejects the API key (401/403)."""


class MainWPConnectionError(MainWPError):
    """Raised on network, DNS, SSL, or timeout errors."""


def normalize_base_url(raw_url: str) -> str:
    """Normalize a MainWP Dashboard URL to scheme://host[:port][/subpath] without trailing slash.

    Also strips accidental /wp-admin..., /wp-login.php..., or /wp-json/mainwp/v2 suffixes
    when users paste directly from the browser address bar.
    """
    url = raw_url.strip()
    if not url:
        raise ValueError("URL must not be empty")
    if not url.startswith(("http://", "https://")):
        url = f"https://{url}"
    parsed = urlparse(url)
    if not parsed.netloc:
        raise ValueError("Invalid URL")

    path = parsed.path or ""
    for marker in ("/wp-admin", "/wp-login.php", API_PREFIX, "/wp-json"):
        idx = path.lower().find(marker)
        if idx != -1:
            path = path[:idx]
            break

    clean_path = path.rstrip("/")
    return f"{parsed.scheme}://{parsed.netloc}{clean_path}"


def _maybe_decode_json(value: Any) -> Any:
    """Decode JSON-encoded strings that MainWP occasionally returns in site fields."""
    if isinstance(value, str):
        stripped = value.strip()
        if stripped and stripped[0] in ("{", "["):
            try:
                return json.loads(stripped)
            except (ValueError, TypeError):
                return value
    return value


def _extract_wp_update(raw: Any) -> dict[str, str] | None:
    """Normalize a MainWP wp_upgrades / wp update payload into a single update dict or None."""
    raw = _maybe_decode_json(raw)
    if not raw:
        return None
    if isinstance(raw, list):
        if not raw:
            return None
        first = raw[0]
        if isinstance(first, dict):
            raw = first
        else:
            return None
    if isinstance(raw, dict):
        current = str(raw.get("current") or raw.get("current_version") or "").strip()
        new = str(raw.get("new") or raw.get("new_version") or "").strip()
        if new and new != current:
            return {"current_version": current, "new_version": new}
        if raw.get("new") or raw.get("new_version"):
            return {"current_version": current, "new_version": new}
    return None


def _extract_named_updates(raw: Any) -> list[dict[str, str]]:
    """Normalize MainWP plugin/theme update dicts or lists into a clean list."""
    raw = _maybe_decode_json(raw)
    if not raw:
        return []

    items: list[dict[str, str]] = []
    if isinstance(raw, dict):
        for slug, info in raw.items():
            if not isinstance(info, dict):
                continue
            update_obj = info.get("update") if isinstance(info.get("update"), dict) else {}
            name = str(info.get("Name") or info.get("name") or slug)
            current = str(info.get("Version") or info.get("version") or info.get("current_version") or "")
            new = str(
                update_obj.get("new_version")
                or info.get("new_version")
                or info.get("new")
                or ""
            )
            items.append(
                {
                    "slug": str(slug),
                    "name": name,
                    "current_version": current,
                    "new_version": new,
                }
            )
    elif isinstance(raw, list):
        for entry in raw:
            if not isinstance(entry, dict):
                continue
            update_obj = entry.get("update") if isinstance(entry.get("update"), dict) else {}
            slug = str(entry.get("slug") or entry.get("plugin") or entry.get("Name") or entry.get("name") or "")
            name = str(entry.get("Name") or entry.get("name") or slug)
            current = str(entry.get("Version") or entry.get("version") or entry.get("current_version") or "")
            new = str(
                update_obj.get("new_version")
                or entry.get("new_version")
                or entry.get("new")
                or ""
            )
            items.append(
                {
                    "slug": slug,
                    "name": name,
                    "current_version": current,
                    "new_version": new,
                }
            )
    return items


def _extract_translation_count(raw: Any) -> int:
    """Count pending translation updates from MainWP payload."""
    raw = _maybe_decode_json(raw)
    if not raw:
        return 0
    if isinstance(raw, (list, dict)):
        return len(raw)
    return 0


def parse_updates_payload(payload: Any) -> dict[int, dict[str, Any]]:
    """Parse GET /wp-json/mainwp/v2/updates into a mapping keyed by integer site_id."""
    if not isinstance(payload, dict):
        return {}
    data = payload.get("data", payload)
    parsed: dict[int, dict[str, Any]] = {}

    if isinstance(data, dict):
        for raw_site_id, entry in data.items():
            try:
                site_id = int(raw_site_id)
            except (ValueError, TypeError):
                continue
            if not isinstance(entry, dict):
                continue
            parsed[site_id] = {
                "wp": _extract_wp_update(entry.get("wp")),
                "plugins": _extract_named_updates(entry.get("plugins")),
                "themes": _extract_named_updates(entry.get("themes")),
                "translations": _extract_translation_count(entry.get("translations")),
            }
    elif isinstance(data, list):
        for entry in data:
            if not isinstance(entry, dict):
                continue
            raw_site_id = entry.get("site_id") or entry.get("id")
            try:
                site_id = int(raw_site_id)
            except (ValueError, TypeError):
                continue
            bucket = parsed.setdefault(
                site_id, {"wp": None, "plugins": [], "themes": [], "translations": 0}
            )
            update_type = str(entry.get("type") or "").lower()
            if update_type == "wp":
                bucket["wp"] = _extract_wp_update(entry)
            elif update_type == "plugin":
                bucket["plugins"].extend(_extract_named_updates([entry]))
            elif update_type == "theme":
                bucket["themes"].extend(_extract_named_updates([entry]))
            elif update_type == "translation":
                bucket["translations"] += 1
            else:
                if "wp" in entry:
                    bucket["wp"] = _extract_wp_update(entry.get("wp"))
                if "plugins" in entry:
                    bucket["plugins"] = _extract_named_updates(entry.get("plugins"))
                if "themes" in entry:
                    bucket["themes"] = _extract_named_updates(entry.get("themes"))
                if "translations" in entry:
                    bucket["translations"] = _extract_translation_count(entry.get("translations"))

    return parsed


def is_site_online(site: dict[str, Any]) -> bool:
    """Determine if a MainWP child site is healthy/connected based on site fields."""
    if str(site.get("suspended") or "0") in ("1", "true", "True"):
        return False
    sync_errors = str(site.get("sync_errors") or "").strip()
    if sync_errors:
        return False
    http_status = str(site.get("http_status") or "").strip()
    if http_status and http_status.isdigit():
        code = int(http_status)
        if code >= 400 or code == 0:
            return False
    status = site.get("status")
    if isinstance(status, str) and status.lower() in ("disconnected", "offline", "error"):
        return False
    return True


class MainWPApiClient:
    """Client for MainWP REST API v2."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        base_url: str,
        api_key: str,
        verify_ssl: bool = True,
    ) -> None:
        """Initialize the MainWP API client."""
        self._session = session
        self._base_url = normalize_base_url(base_url)
        self._api_key = api_key.strip()
        self._verify_ssl = verify_ssl
        self.last_sites_response_keys: list[str] = []
        self.last_sites_raw_count: int | None = None
        self.last_updates_response_keys: list[str] = []

    @property
    def base_url(self) -> str:
        """Return normalized dashboard base URL."""
        return self._base_url

    @property
    def host(self) -> str:
        """Return hostname of the MainWP Dashboard."""
        return urlparse(self._base_url).netloc

    async def _request(
        self,
        method: str,
        endpoint: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        timeout: int = READ_TIMEOUT_SECONDS,
    ) -> Any:
        """Perform an authenticated HTTP request against MainWP REST API v2."""
        url = f"{self._base_url}{API_PREFIX}/{endpoint.lstrip('/')}"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Accept": "application/json",
        }
        if json_body is not None:
            headers["Content-Type"] = "application/json"

        try:
            async with self._session.request(
                method,
                url,
                headers=headers,
                params=params,
                json=json_body,
                ssl=self._verify_ssl,
                timeout=aiohttp.ClientTimeout(total=timeout),
            ) as resp:
                text = await resp.text()
                content_type = resp.headers.get("Content-Type", "")
                if text:
                    try:
                        data = json.loads(text)
                    except ValueError as err:
                        if resp.status in (401, 403):
                            raise MainWPAuthError(
                                f"Authentication failed ({resp.status}) on {endpoint}"
                            ) from err
                        snippet = text.strip().replace("\n", " ")[:140]
                        raise MainWPError(
                            f"Non-JSON response (HTTP {resp.status}, {content_type}) "
                            f"from {endpoint}: {snippet}"
                        ) from err
                else:
                    data = {}

                if resp.status in (401, 403):
                    msg = data.get("message") if isinstance(data, dict) else f"HTTP {resp.status}"
                    raise MainWPAuthError(f"Authentication failed ({resp.status}): {msg}")

                if resp.status >= 400:
                    msg = data.get("message") if isinstance(data, dict) else f"HTTP {resp.status}"
                    raise MainWPError(f"MainWP API error ({resp.status}) on {endpoint}: {msg}")

                return data

        except (MainWPAuthError, MainWPError):
            raise
        except asyncio.TimeoutError as err:
            raise MainWPConnectionError(
                f"Timeout ({timeout}s) calling {endpoint} on {self.host}"
            ) from err
        except aiohttp.ClientError as err:
            raise MainWPConnectionError(
                f"Connection error calling {endpoint} on {self.host}: {err}"
            ) from err

    async def async_test_connection(self) -> dict[str, Any]:
        """Verify URL and API key validity using GET /sites/count."""
        return await self._request("GET", "sites/count")

    async def async_get_sites(self) -> list[dict[str, Any]]:
        """Fetch all connected sites with pagination."""
        all_sites: list[dict[str, Any]] = []
        page = 1
        per_page = 100

        while True:
            payload = await self._request(
                "GET",
                "sites",
                params={"page": page, "per_page": per_page},
            )
            if isinstance(payload, dict):
                self.last_sites_response_keys = list(payload.keys())
                raw_batch = payload.get("data")
                if raw_batch is None:
                    raw_batch = payload.get("sites", [])
            else:
                self.last_sites_response_keys = [type(payload).__name__]
                raw_batch = payload

            if isinstance(raw_batch, dict):
                batch = [v for v in raw_batch.values() if isinstance(v, dict)]
            elif isinstance(raw_batch, list):
                batch = [v for v in raw_batch if isinstance(v, dict)]
            else:
                batch = []

            if not batch:
                break
            all_sites.extend(batch)
            total = payload.get("total") if isinstance(payload, dict) else None
            if len(batch) < per_page or (isinstance(total, int) and len(all_sites) >= total):
                break
            page += 1
            if page > 20:
                break

        self.last_sites_raw_count = len(all_sites)
        return all_sites

    async def async_get_updates(self) -> dict[int, dict[str, Any]]:
        """Fetch all pending updates across all sites."""
        payload = await self._request("GET", "updates")
        if isinstance(payload, dict):
            self.last_updates_response_keys = list(payload.keys())
        return parse_updates_payload(payload)

    async def async_sync_all_sites(self) -> dict[str, Any]:
        """Trigger synchronization for all child sites."""
        return await self._request("POST", "sites/sync", timeout=ACTION_TIMEOUT_SECONDS)

    async def async_sync_site(self, site_id: int) -> dict[str, Any]:
        """Trigger synchronization for a single child site."""
        return await self._request(
            "POST", f"sites/{site_id}/sync", timeout=ACTION_TIMEOUT_SECONDS
        )

    async def async_check_all_sites(self) -> dict[str, Any]:
        """Trigger online/offline check for all child sites."""
        return await self._request("POST", "sites/check", timeout=ACTION_TIMEOUT_SECONDS)

    async def async_update_all(self) -> dict[str, Any]:
        """Trigger Update Everything across all sites."""
        return await self._request("POST", "updates/update", timeout=ACTION_TIMEOUT_SECONDS)

    async def async_update_site(self, site_id: int, target: str = "all") -> dict[str, Any]:
        """Trigger updates on a single site (all, wp, plugins, themes, translations)."""
        target = target.lower().strip()
        if target == "all":
            endpoint = f"updates/{site_id}/update"
        elif target in ("wp", "plugins", "themes", "translations"):
            endpoint = f"updates/{site_id}/update/{target}"
        else:
            raise ValueError(f"Unsupported update target: {target}")
        return await self._request("POST", endpoint, timeout=ACTION_TIMEOUT_SECONDS)
