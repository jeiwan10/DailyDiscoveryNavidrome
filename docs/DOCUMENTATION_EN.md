# Daily Discovery – Full Documentation (EN)

## 1. Architecture
- **Entrypoints (root):** `daily_discovery.py`, `mb_prefetch.py`, `web_panel.py`, `index.html`, `install.sh`
- **Core package (`discovery_modules/`):**
  - `config.py` — Unified `.env` parser and environment helpers
  - `security.py` — Fernet encryption (`state/.master.key`) and per-user state isolation (`state/users/<user>/`)
  - `db.py` — SQLite WAL database (`state/daily_discovery.db`) + legacy JSON migration
  - `storage.py` — `1775` folder setup with rollback, `navidrome.db` RO discovery, `quota_gb` FIFO eviction, global deduplication
  - `worker.py` — Persistent `jobs_queue` background worker + ZIP packaging
  - `logger.py` — Structured logging (`INFO`/`DEBUG`/`WARN`/`ERROR`, `[user:<name>]` tags)
  - `providers/` — Unified `BaseProvider` interface for `yadal`, `yamdl`, `gamdl`

## 2. Multi-User Roles & Navidrome SSO
- **Regular Users:** Sign in via Navidrome credentials (`/api/auth/login`). Access requires admin approval (`sso_enabled=1` in Admin tab, or `SSO_AUTO_ALLOW=1` in `.env`). All Subsonic calls (`getNowPlaying`, playlists, likes) run using the user's own encrypted `ND_TOKEN`/`ND_SALT`.
- **Admins:** Have access to the **Admin** tab (SSO toggles, folder bindings, quotas, worker queue, disk usage, Debug mode, diagnostics). `startScan` is triggered only for admin jobs; regular users rely on Navidrome's automatic library scanning.

## 3. Storage, Quotas & Deduplication
- **Confirmation & Rollback:** `DailyDiscovery`, `Various`, and `Various Albums` are created with `chmod 1775` only after explicit confirmation in the Web UI. On failure, permissions roll back; pre-existing folders are never deleted.
- **Quotas:** When `discovery_dir` exceeds `quota_gb`, oldest unstarred, non-playing files in `managed_files` are removed FIFO.
- **Deduplication:** Before downloading, `global_library_index` is checked. Same-filesystem matches create hardlinks (`os.link`); cross-filesystem matches create symlinks (if Nextcloud is off) or copies (if Nextcloud is on).

## 4. Downloaders & Web Auth
- **`yadal` (TIDAL):** PKCE OAuth via `pty` in the **Downloaders Auth** tab. `install.sh` tracks `YADAL_INSTALL_SOURCE` (`repo_jeiwan10`, `source_codeberg`, `manual_path`) to check the right upstream during updates.
- **`yamdl` (Yandex Music):** OAuth Device Flow via `yandex-music-api`. Displays a verification URL and one-time code in the Web UI.
- **`gamdl` (Apple Music):** Interactive `gamdl auth` via `pty` using Kotone/Widevine. Supports `isrc:` matching and Apple Music URLs.

## 5. Updating, Local Migration & Backups
- **`--update`:** Clones latest from GitHub, creates a snapshot in `/var/backups/daily_discovery/snapshots/` (keeps 3 newest), migrates SQLite, and restarts services. Rolls back automatically on error.
- **`--localupdate`:** Same backup, cleanup, dependency install, and SQLite migration, but uses the **local** directory instead of cloning GitHub (ideal for manual/air-gapped/local edits).
- **`--restore`:** Interactive menu to restore any of the 3 saved snapshots.

## 6. Troubleshooting & Debug Mode
- **Web UI:** Admin tab -> **Debug: ON** (enables `DEBUG` logging dynamically) and **Run System Diagnostics** (prints Python, SQLite, lock, provider, `systemctl`, and `journalctl` status).
- **Log Filtering:** Use the `ALL / DEBUG / ERROR/WARN` dropdown and `My logs` checkbox in the Log Viewer.
- **CLI Debug:**
```bash
sudo -u navidrome /opt/daily_discovery/venv/bin/python /opt/daily_discovery/daily_discovery.py --dry-run --debug
sudo -u navidrome /opt/daily_discovery/venv/bin/python /opt/daily_discovery/mb_prefetch.py --debug
journalctl -u discovery-web -u discovery-mb-prefetch -n 100 --no-pager
```

## 7. Docker Setup (Navidrome / Nextcloud)
- **Navidrome in Docker:** Set `NAVIDROME_URL` to the host-mapped port (e.g. `http://127.0.0.1:4533`), `MUSIC_ROOT` to the **host** bind-mount directory, and `NAVIDROME_DB_PATH` to the host path of `navidrome.db` (or leave empty). Match `SVC_USER` UID/GID with the container's `PUID`/`PGID`.
- **Nextcloud in Docker:** Set `NEXTCLOUD_OCC_CMD` to `docker exec -u www-data <nextcloud_container> php /var/www/html/occ` and ensure `SVC_USER` can run `docker exec` (e.g. member of `docker` group).

## 8. Activation, Pausing & Media Organization
- **Service Activation / Stop:** Regular users only see a single **Activate Recommendation Service** button (enabled after saving ListenBrainz credentials and authenticating at least one downloader). Both regular users and admins can click **Stop Recommendations** to pause personal rotation and prefetching without deleting any files or affecting other users/server services.
- **Quotas (`quota_gb = 0`):** Setting a user's quota to `0` disables eviction (unlimited) and displays available free disk space in `music`.
- **Media Layout & Custom Folders:** Manual downloads support choosing a provider (`Auto`, `yadal`, `yamdl`, `gamdl`) and an optional custom folder name for playlists/compilations. `yamdl` uses `ffprobe` tags and cleans up `dl_logs.txt` automatically; `gamdl` falls back to iTunes Search when MusicBrainz lacks an ISRC.
- **Admin Raw Downloader Logs:** Raw console output (`[DL_RAW]`) from `yadal`/`yamdl`/`gamdl` is visible to admins in the Web UI Log Viewer and hidden from regular users.

> **Disclaimer:** This project's code was generated with AI assistance (vibe-coded), reviewed, and tested by a human in a live environment. Everything works as intended, though you should always back up your data and review configurations before deploying in production.
