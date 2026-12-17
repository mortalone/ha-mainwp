# MainWP for Home Assistant

Custom Home Assistant integration for **MainWP Dashboard** using **MainWP REST API v2** (`/wp-json/mainwp/v2/`).

Monitor all your WordPress sites, pending updates (Core, Plugins, Themes, Translations), online status, and trigger **1-click Sync** and **1-click Updates** directly from Home Assistant — without logging in via control panels or cookies.

## Features

- **MainWP Dashboard Hub Device**
  - `sensor` — Total updates, Connected sites, Plugin updates, Theme updates, WordPress core updates
  - `sensor` (diagnostic) — API health, poll latency, last action, reason, result, and error telemetry
  - `binary_sensor` — Updates available (`update` device class)
  - `button` — **Sync all sites**, **Update everything**, **Check all sites**
- **Per-Site Devices (automatically created for every WordPress child site)**
  - `sensor` — Pending updates count + rich attributes (plugin/theme list with versions, WP/PHP version, health score, last sync)
  - `binary_sensor` — Online/connected status (`connectivity` device class)
  - `button` — **Sync site**, **Update all**, **Update plugins**
- **Services**
  - `mainwp.sync_all`
  - `mainwp.sync_site` (`site_id`)
  - `mainwp.update_all`
  - `mainwp.update_site` (`site_id`, `target`: `all` | `wp` | `plugins` | `themes` | `translations`)

## Installation (HACS)

1. Open **HACS** → **Integrations** → Menu (`⋮`) → **Custom repositories**.
2. Add `https://github.com/mortalone/ha-mainwp` with category **Integration**.
3. Search for **MainWP**, download it, and restart Home Assistant.
4. Go to **Settings → Devices & Services → Add Integration → MainWP**.

## Configuration

1. In your MainWP Dashboard, go to **API Access → API Keys → Create New API Key**.
2. Grant **Read & Write** permissions (required for Sync & Update buttons) and copy the generated API key.
3. In Home Assistant, enter your MainWP Dashboard URL (e.g. `https://mainwp.example.com`) and the API key.
