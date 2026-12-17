"""Unit tests for MainWP API client and data parsing."""

from __future__ import annotations

import asyncio
import importlib.util
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import AsyncMock, MagicMock

# Allow running unit tests in environments without aiohttp / homeassistant installed.
if "aiohttp" not in sys.modules:
    try:
        import aiohttp  # noqa: F401
    except ImportError:
        aiohttp_stub = types.ModuleType("aiohttp")

        class _ClientError(Exception):
            pass

        class _ClientTimeout:
            def __init__(self, total: int | None = None) -> None:
                self.total = total

        aiohttp_stub.ClientError = _ClientError
        aiohttp_stub.ClientTimeout = _ClientTimeout
        aiohttp_stub.ClientSession = object
        sys.modules["aiohttp"] = aiohttp_stub

ROOT = Path(__file__).resolve().parents[1]
COMP_DIR = ROOT / "custom_components" / "mainwp"

pkg_cc = types.ModuleType("custom_components")
pkg_cc.__path__ = [str(ROOT / "custom_components")]
sys.modules.setdefault("custom_components", pkg_cc)

pkg_mwp = types.ModuleType("custom_components.mainwp")
pkg_mwp.__path__ = [str(COMP_DIR)]
sys.modules.setdefault("custom_components.mainwp", pkg_mwp)


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


_load_module("custom_components.mainwp.const", COMP_DIR / "const.py")
api_mod = _load_module("custom_components.mainwp.api", COMP_DIR / "api.py")

MainWPApiClient = api_mod.MainWPApiClient
MainWPAuthError = api_mod.MainWPAuthError
MainWPError = api_mod.MainWPError
is_site_online = api_mod.is_site_online
normalize_base_url = api_mod.normalize_base_url
parse_updates_payload = api_mod.parse_updates_payload


def _make_mock_session(status: int, body: dict | str, content_type: str = "application/json"):
    resp = MagicMock()
    resp.status = status
    resp.headers = {"Content-Type": content_type}
    raw_text = body if isinstance(body, str) else json.dumps(body)
    resp.text = AsyncMock(return_value=raw_text)

    cm = MagicMock()
    cm.__aenter__ = AsyncMock(return_value=resp)
    cm.__aexit__ = AsyncMock(return_value=None)

    session = MagicMock()
    session.request = MagicMock(return_value=cm)
    return session


class TestMainWPApi(unittest.TestCase):
    """Tests for MainWP REST API v2 parsing and client routes."""

    def test_normalize_base_url(self) -> None:
        self.assertEqual(
            normalize_base_url("https://mainwp.example.com/"),
            "https://mainwp.example.com",
        )
        self.assertEqual(
            normalize_base_url("mainwp.example.com"),
            "https://mainwp.example.com",
        )
        self.assertEqual(
            normalize_base_url("https://mainwp.example.com/wp-json/mainwp/v2/"),
            "https://mainwp.example.com",
        )
        self.assertEqual(
            normalize_base_url("https://mainwp.example.com/wp-admin/admin.php?page=RESTAPI"),
            "https://mainwp.example.com",
        )
        with self.assertRaises(ValueError):
            normalize_base_url("   ")

    def test_parse_updates_payload_dict_format(self) -> None:
        payload = {
            "success": 1,
            "data": {
                "12": {
                    "wp": {"current": "6.7.1", "new": "6.7.2"},
                    "plugins": {
                        "akismet/akismet.php": {
                            "Name": "Akismet Anti-spam",
                            "Version": "5.3.1",
                            "update": {"new_version": "5.3.2"},
                        }
                    },
                    "themes": {
                        "twentytwentyfour": {
                            "Name": "Twenty Twenty-Four",
                            "Version": "1.1",
                            "update": {"new_version": "1.2"},
                        }
                    },
                    "translations": [{"name": "da_DK"}, {"name": "en_GB"}],
                },
                "15": {
                    "wp": [],
                    "plugins": [],
                    "themes": [],
                    "translations": [],
                },
            },
        }
        parsed = parse_updates_payload(payload)
        self.assertIn(12, parsed)
        self.assertEqual(
            parsed[12]["wp"], {"current_version": "6.7.1", "new_version": "6.7.2"}
        )
        self.assertEqual(len(parsed[12]["plugins"]), 1)
        self.assertEqual(parsed[12]["plugins"][0]["name"], "Akismet Anti-spam")
        self.assertEqual(parsed[12]["plugins"][0]["new_version"], "5.3.2")
        self.assertEqual(len(parsed[12]["themes"]), 1)
        self.assertEqual(parsed[12]["translations"], 2)

        self.assertIsNone(parsed[15]["wp"])
        self.assertEqual(parsed[15]["plugins"], [])
        self.assertEqual(parsed[15]["translations"], 0)

    def test_parse_updates_payload_list_format(self) -> None:
        payload = {
            "success": 1,
            "data": [
                {"site_id": 7, "type": "wp", "current": "6.7.0", "new": "6.7.2"},
                {
                    "site_id": 7,
                    "type": "plugin",
                    "slug": "woocommerce/woocommerce.php",
                    "name": "WooCommerce",
                    "current_version": "9.1.0",
                    "new_version": "9.2.0",
                },
                {"site_id": 7, "type": "translation"},
            ],
        }
        parsed = parse_updates_payload(payload)
        self.assertEqual(
            parsed[7]["wp"], {"current_version": "6.7.0", "new_version": "6.7.2"}
        )
        self.assertEqual(len(parsed[7]["plugins"]), 1)
        self.assertEqual(parsed[7]["plugins"][0]["name"], "WooCommerce")
        self.assertEqual(parsed[7]["translations"], 1)

    def test_is_site_online(self) -> None:
        self.assertTrue(
            is_site_online({"http_status": "200", "sync_errors": "", "suspended": 0})
        )
        self.assertFalse(
            is_site_online({"http_status": "500", "sync_errors": "", "suspended": 0})
        )
        self.assertFalse(
            is_site_online(
                {"http_status": "200", "sync_errors": "Connection refused", "suspended": 0}
            )
        )
        self.assertFalse(
            is_site_online({"http_status": "200", "sync_errors": "", "suspended": 1})
        )

    def test_client_auth_header_and_routes(self) -> None:
        session = _make_mock_session(200, {"success": 1, "message": "Synced"})
        client = MainWPApiClient(session, "https://mainwp.example.com", "secret-token-123")

        res = asyncio.run(client.async_sync_site(42))
        self.assertEqual(res["success"], 1)

        call_args = session.request.call_args
        self.assertEqual(call_args.args[0], "POST")
        self.assertEqual(
            call_args.args[1],
            "https://mainwp.example.com/wp-json/mainwp/v2/sites/42/sync",
        )
        self.assertEqual(
            call_args.kwargs["headers"]["Authorization"], "Bearer secret-token-123"
        )

    def test_client_update_site_routes(self) -> None:
        session = _make_mock_session(200, {"success": 1})
        client = MainWPApiClient(session, "https://mainwp.example.com", "tok")

        asyncio.run(client.async_update_site(5, "all"))
        self.assertTrue(session.request.call_args.args[1].endswith("/updates/5/update"))

        asyncio.run(client.async_update_site(5, "plugins"))
        self.assertTrue(
            session.request.call_args.args[1].endswith("/updates/5/update/plugins")
        )

        asyncio.run(client.async_update_site(5, "wp"))
        self.assertTrue(
            session.request.call_args.args[1].endswith("/updates/5/update/wp")
        )

        with self.assertRaises(ValueError):
            asyncio.run(client.async_update_site(5, "invalid"))

    def test_client_auth_error(self) -> None:
        session = _make_mock_session(401, {"code": "rest_forbidden", "message": "Invalid key"})
        client = MainWPApiClient(session, "https://mainwp.example.com", "bad-key")

        with self.assertRaises(MainWPAuthError):
            asyncio.run(client.async_test_connection())

    def test_client_server_error(self) -> None:
        session = _make_mock_session(500, {"message": "Internal error"})
        client = MainWPApiClient(session, "https://mainwp.example.com", "key")

        with self.assertRaises(MainWPError):
            asyncio.run(client.async_update_all())

    def test_client_non_json_raises(self) -> None:
        session = _make_mock_session(200, "<!DOCTYPE html><html>Login</html>", "text/html")
        client = MainWPApiClient(session, "https://mainwp.example.com", "key")

        with self.assertRaises(MainWPError):
            asyncio.run(client.async_test_connection())

    def test_client_get_sites_dict_format(self) -> None:
        session = _make_mock_session(
            200,
            {
                "success": 1,
                "total": 2,
                "data": {
                    "1": {"id": 1, "name": "Site A", "url": "https://a.example.com"},
                    "2": {"id": 2, "name": "Site B", "url": "https://b.example.com"},
                },
            },
        )
        client = MainWPApiClient(session, "https://mainwp.example.com", "key")
        sites = asyncio.run(client.async_get_sites())
        self.assertEqual(len(sites), 2)
        self.assertEqual(client.last_sites_raw_count, 2)

    def test_json_manifests_valid(self) -> None:
        json_files = [
            ROOT / "hacs.json",
            COMP_DIR / "manifest.json",
            COMP_DIR / "strings.json",
            COMP_DIR / "translations" / "en.json",
            COMP_DIR / "translations" / "da.json",
        ]
        for path in json_files:
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertIsInstance(data, dict)


if __name__ == "__main__":
    unittest.main()
