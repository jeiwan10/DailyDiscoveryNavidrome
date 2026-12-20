# Daily Discovery

Automated music discovery and TIDAL download portal built around Navidrome (Subsonic API), ListenBrainz CF recommendations, `yadal`, and an optional Nextcloud `occ` integration.

## What It Does
- Rotates three `Daily Discovery` playlists (`Daily Discovery 1–3`) with a 50/50 mix of local library tracks and newly discovered tracks from ListenBrainz / MusicBrainz / TIDAL.
- Applies artist caps (`MAX_PER_ARTIST`), deduplication, and anti-ban pacing (`sleep`, batch pauses, run caps, circuit breaker).
- Processes user feedback: moves starred tracks from `DailyDiscovery` to `Various` and deletes unliked tracks older than `RETENTION_DAYS`.
- Runs a background `mb_prefetch.py` worker via systemd timer to warm up the MusicBrainz recording cache.
- Provides a FastAPI + retro Windows-style web UI (`web_panel.py` + `index.html`) with live logs, manual scans, TIDAL downloads across three `yadal` config profiles (`config_single`, `config_album`, `config`), and ZIP export.

## Before You Start
1. Ensure **Navidrome** (or another Subsonic-compatible music server) is installed, running, and reachable over HTTP/local API.
2. Create a **ListenBrainz** account (and API token if needed) so collaborative filtering recommendations are available.
3. Prepare a reverse proxy (such as **Nginx**) if you plan to expose the web UI over HTTPS with Basic Auth.
4. Check disk permissions for the service user (`www-data` by default) on your music directories.

## Installer Modes
- `sudo ./install.sh` — full interactive installation (packages, optional `yadal` build & PKCE auth, `.env`, `config.toml` profiles, Nginx/htpasswd, cron, systemd).
- `sudo ./install.sh --check` — dry-run diagnostics without modifying files.
- `sudo ./install.sh --update` — update scripts, UI, and units while preserving `.env`, sessions, state, and caches.
- `sudo ./install.sh --reconfigure` — re-enter configuration variables, anti-ban/retention settings, templates, and proxy blocks.
- `sudo ./install.sh --lang <en|de|es|ru|uk|zh|ja>` — switch global locale, ensure UTF-8 system locale, and restart the web service.
- `sudo ./install.sh --remove` — uninstall this slop (only systemd units created by script, cron, directory, NOT REMOVING ANY MUSIC).
- `sudo ./install.sh --reniew-session` — you can manually obtain new auth file (session.json) for yadal. Or point to your existing session.json.


## `.env` Variables
- `UI_LANG`, `LANG`, `LC_ALL` — application language (`en`, `de`, `es`, `ru`, `uk`, `zh`, `ja`) and UTF-8 system locale for logs and journals.
- `NAVIDROME_URL`, `ND_USER`, `ND_PASS` — Subsonic API endpoint and credentials.
- `LISTENBRAINZ_USER`, `LISTENBRAINZ_TOKEN` — ListenBrainz username and optional token.
- `MB_USER_AGENT` — required contact User-Agent for ListenBrainz/MusicBrainz API requests (stored locally in `.env`).
- `WEB_USER`, `WEB_PASS`, `WEB_PORT` — Basic Auth credentials and local bind port for the FastAPI panel (also synced to `/etc/nginx/.htpasswd_discovery`).
- `YADAL_BIN`, `YADAL_CMD_TEMPLATE`, `TIDAL_SESSION_FILES`, `TIDAL_COUNTRY` — `yadal` binary path, command template, comma-separated PKCE session files for rotation, and catalog country.
- `NEXTCLOUD_ENABLED`, `NEXTCLOUD_OCC_CMD`, `NEXTCLOUD_USER` — toggle and command for `occ files:scan`.
- `MUSIC_ROOT`, `DISCOVERY_DIR`, `VARIOUS_DIR`, `VARIOUS_ALBUMS_DIR` — library root and target folders.
- `MAX_DOWNLOADS_PER_RUN`, `YADAL_MAX_FAILURES`, `YADAL_DELAY_*`, `YADAL_BATCH_*`, `CRON_SLEEP_MAX_SEC` — anti-ban limits and pacing.
- `RETENTION_DAYS`, `MB_RETRY_DELAY_MINUTES` — cleanup age for unliked discovery tracks and MusicBrainz 503 backoff.

## File Layout

- `/opt/daily_discovery/*.py`, `index.html`, `requirements.txt`, `venv/` — root-owned application & runtime.
- `/opt/daily_discovery/.env`, `config/`, `config_single/`, `config_album/`, `logs/` — service-user-owned config, profiles, and logs (`daily_discovery.log`, `cron.log`, `weekly_*.log`).
- `/etc/nginx/.htpasswd_discovery` — Basic Auth credentials.

## Systemd Services & Timers

- `discovery-web.service` — FastAPI web portal on `127.0.0.1:WEB_PORT`.
- `discovery-mb-prefetch.service` / `discovery-mb-prefetch.timer` — MusicBrainz cache prefetcher.

```bash
sudo systemctl restart discovery-web.service
sudo systemctl start discovery-mb-prefetch.service
```

## Diagnostics

```bash
sudo bash install.sh --check
sudo -u navidrome /opt/daily_discovery/venv/bin/python /opt/daily_discovery/daily_discovery.py --dry-run
journalctl -u discovery-mb-prefetch.service -n 100 --no-pager
```

## Nginx Example

```nginx
# --- Daily Discovery BEGIN ---
sub_filter_once on;
sub_filter_types text/html;
sub_filter '</body>' '<script>(function(){if(document.getElementById("dd-footer-link"))return;var a=document.createElement("a");a.id="dd-footer-link";a.href="https://m.jeiwan.eu.cc/run/updatedailydiscovery/";a.target="_blank";a.rel="noopener noreferrer";a.textContent="daily update";a.style.cssText="position:fixed;right:10px;bottom:6px;z-index:9999;font-size:11px;opacity:.65;color:inherit;text-decoration:underline;";document.body.appendChild(a);})();</script></body>';

location = /run/updatedailydiscovery/api/auth/login {
    limit_req zone=discovery_login burst=5 nodelay;
    limit_conn discovery_conn 5;
    limit_req_status 429;
    add_header X-Robots-Tag "noindex, nofollow, noarchive" always;
    add_header X-Content-Type-Options "nosniff" always;
    add_header X-Frame-Options "DENY" always;
    add_header Referrer-Policy "no-referrer" always;
    add_header Cache-Control "no-store" always;

    proxy_pass http://127.0.0.1:8765/api/auth/login;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header X-Forwarded-Prefix /run/updatedailydiscovery;
}

location ^~ /run/updatedailydiscovery/ {
    limit_req zone=discovery_auth burst=60 nodelay;
    limit_conn discovery_conn 15;
    limit_req_status 429;
    add_header X-Robots-Tag "noindex, nofollow, noarchive" always;
    add_header X-Content-Type-Options "nosniff" always;
    add_header X-Frame-Options "DENY" always;
    add_header Referrer-Policy "no-referrer" always;
    add_header Cache-Control "no-store" always;

    proxy_pass http://127.0.0.1:8765/;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header X-Forwarded-Prefix /run/updatedailydiscovery;

    proxy_read_timeout 1600s;
    proxy_send_timeout 1600s;
    proxy_buffering off;
}
location = /run/updatedailydiscovery { return 301 /run/updatedailydiscovery/; }
# --- Daily Discovery END ---
```

## Nginx conf.d/discovery-ratelimit.conf
```discovery-ratelimit.conf
# /etc/nginx/conf.d/discovery-ratelimit.conf
limit_req_zone $binary_remote_addr zone=discovery_auth:10m rate=120r/m;
limit_req_zone $binary_remote_addr zone=discovery_login:10m rate=10r/m;
limit_conn_zone $binary_remote_addr zone=discovery_conn:10m;
```

## Credits & Disclaimers

## Resources & Credits
- `yadal` by **tomkoid** (Codeberg): https://codeberg.org/tomkoid/yadal — huge thanks to the author for the CLI tool and documentation.
- Navidrome: https://www.navidrome.org/
- ListenBrainz: https://listenbrainz.org/
- MusicBrainz: https://musicbrainz.org/
- Nextcloud: https://nextcloud.com/

## Disclaimers
- **Vibe-coded project:** This codebase and installer were largely assembled with AI assistance ("vibecoded"). Review scripts, permissions, and Nginx changes before running them in production.
- **Legal & ToS notice:** Downloading media from TIDAL may violate TIDAL Terms of Service or local copyright laws. You are solely responsible for how you deploy and use this software.
