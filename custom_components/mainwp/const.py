"""Constants for the MainWP integration."""

from __future__ import annotations

DOMAIN = "mainwp"

CONF_URL = "url"
CONF_API_KEY = "api_key"
CONF_VERIFY_SSL = "verify_ssl"
CONF_SCAN_INTERVAL = "scan_interval"

DEFAULT_SCAN_INTERVAL_MINUTES = 15
MIN_SCAN_INTERVAL_MINUTES = 5
MAX_SCAN_INTERVAL_MINUTES = 1440

DEFAULT_VERIFY_SSL = True

API_PREFIX = "/wp-json/mainwp/v2"
READ_TIMEOUT_SECONDS = 30
ACTION_TIMEOUT_SECONDS = 180

PLATFORMS = ["sensor", "binary_sensor", "button"]

SERVICE_SYNC_ALL = "sync_all"
SERVICE_SYNC_SITE = "sync_site"
SERVICE_UPDATE_ALL = "update_all"
SERVICE_UPDATE_SITE = "update_site"

ATTR_SITE_ID = "site_id"
ATTR_TARGET = "target"

UPDATE_TARGETS = ("all", "wp", "plugins", "themes", "translations")
