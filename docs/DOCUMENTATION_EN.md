# Daily Discovery for Navidrome — Complete Technical Documentation (EN)

> **🤖 AI / Vibe-Coding Disclaimer:** This project's code was generated with AI assistance (vibe-coded), reviewed, and tested by a human on a live server. It works reliably in production; always keep backups (`--restore` is built in) and review configurations before deploying.

---

## 1. System Overview & Architecture

**Daily Discovery for Navidrome** is a multi-user music discovery, playlist rotation, and lossless media management platform built for **Navidrome** (Subsonic API). It combines **ListenBrainz** collaborative filtering & weekly playlists, **MusicBrainz** metadata caching, and three modular lossless downloaders (**yadal**, **yamdl**, **gamdl**).

### Directory & Module Layout
```text
/opt/daily_discovery/
├── daily_discovery.py            # Main multi-user rotator & feedback CLI entrypoint
├── mb_prefetch.py                # Periodic MusicBrainz metadata prefetcher (systemd timer)
├── web_panel.py                  # FastAPI Web Portal & REST API
├── index.html                    # Single-file Windows-style retro Web UI (EN/RU)
├── install.sh                    # Interactive installer, updater, backup/restore & migrator
├── requirements.txt              # Python dependencies
├── .env / .env.example           # Runtime configuration
├── SECURITY.md / LICENSE / README.md
├── docs/                         # Detailed documentation & screenshots
├── logs/
│   ├── daily_discovery.log       # Unified application & [DL_RAW] log
│   └── install.log               # Installer execution log
├── state/
│   ├── .master.key               # Fernet 32-byte key (chmod 0600)
│   ├── daily_discovery.db        # SQLite WAL database
│   ├── dailydiscoveryjobs/       # Temporary staging & ZIP packaging directory
│   └── users/<username>/         # Per-user isolated downloader sessions/tokens
│       ├── yadal/session.json
│       ├── yamdl_token.enc
│       └── gamdl/apple-auth.json
├── config/                       # Global yadal config (music)
├── config_single/                # Global yadal config (DailyDiscovery / Various)
└── config_album/                 # Global yadal config (Various Albums / ZIP)
```

<details>
<summary><b>📦 Internal Python Modules (discovery_modules/)</b></summary>

| Module | Responsibility |
|---|---|
| `discovery_modules/config.py` | Unified `.env` parser (`_split_env_value_and_comment`, `_unquote_env_value`, `load_env_file`), path constants (`SCRIPT_DIR`, `STATE_DIR`, `LOGS_DIR`, `LOG_FILE`, `LOCK_FILE`, `DB_FILE`), typed getters (`env_str`, `env_int`, `env_float`, `env_bool`). |
| `discovery_modules/security.py` | Generates and loads `state/.master.key` (`0600`), provides `encrypt_secret()` / `decrypt_secret()` (Fernet with `enc:` prefix) and `get_user_state_dir(username)` with path-traversal sanitization (`safe_username`). |
| `discovery_modules/db.py` | SQLite WAL connection manager (`get_conn`, `db_tx`), schema initialization (`init_db`), legacy JSON-to-SQLite migration (`migrate_legacy_json_if_needed`), and CRUD helpers for users, storage, cache, retry queue, playlists, blacklist, managed files, global library index, and job queue. |
| `discovery_modules/logger.py` | Structured UTC logger (`log_msg`, `log_debug`, `is_debug_enabled`) supporting `INFO`, `WARN`, `ERROR`, `DEBUG`, and `DL_RAW` levels with `[user:<name>]` tags. |
| `discovery_modules/storage.py` | Read-only `navidrome.db` inspection (`discover_navidrome_libraries`), `1775` directory setup with permission rollback (`confirm_and_setup_user_storage`), FIFO quota enforcement (`enforce_user_quota`), server-wide deduplication (`index_library_songs`, `find_and_link_from_global_index`), and two-level deletion guard (`safe_handle_managed_file`). |
| `discovery_modules/worker.py` | Single background worker thread consuming `jobs_queue` (`discovery_run`, `provider_download`, `nextcloud_scan`), ZIP packaging with one-time download tickets, `dl_logs.txt` cleanup, and admin-only `startScan`. |
| `discovery_modules/i18n.py` | Bilingual (`en`/`ru`) message catalog (`CATALOG`) and `tr()` helper. |
| `discovery_modules/providers/base.py` | `BaseProvider` ABC, `TrackQuery`, and `DownloadResult` dataclasses. |
| `discovery_modules/providers/yadal.py` | TIDAL API ISRC+title search, OAuth token refresh, per-user `session.json` isolation (admin-only system fallback), and `pty` interactive PKCE auth for Web UI. |
| `discovery_modules/providers/yamdl.py` | `yandex-music-api` OAuth Device Flow (`start_device_auth`) + normalized track search, staging downloads via `yamdl --output`, `dl_logs.txt` removal, and `ffprobe`-based file/folder organization. |
| `discovery_modules/providers/gamdl.py` | Apple Music `isrc:` + iTunes Search API fallback, `gamdl` template flags per target mode, and `pty` interactive `gamdl auth` for Web UI. |

</details>

---

## 2. Database Schema (SQLite WAL)

All persistent state lives in `state/daily_discovery.db` (`PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON;`). On first run, legacy JSON files (`mb_cache.json`, `mb_retry_queue.json`, `discovery_state.json`, `discovery_blacklist.json`) are automatically imported and renamed to `*.json.migrated.bak`.

<details>
<summary><b>🗄️ Full SQLite DDL & Table Descriptions</b></summary>

```sql
CREATE TABLE app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
); -- Stores legacy_migrated, debug_logging, yadal_session_idx:<user>

CREATE TABLE users (
    username TEXT PRIMARY KEY,
    is_admin INTEGER NOT NULL DEFAULT 0,
    sso_enabled INTEGER NOT NULL DEFAULT 0,
    service_active INTEGER NOT NULL DEFAULT 1,
    lb_user TEXT NOT NULL DEFAULT '',
    lb_token_enc TEXT NOT NULL DEFAULT '',      -- Fernet-encrypted
    nd_token_enc TEXT NOT NULL DEFAULT '',      -- Fernet-encrypted Subsonic MD5(pass+salt)
    nd_salt_enc TEXT NOT NULL DEFAULT '',       -- Fernet-encrypted Subsonic salt
    quota_gb REAL NOT NULL DEFAULT 5.0,         -- 0 = unlimited
    provider_priority_json TEXT NOT NULL DEFAULT '["yadal","yamdl","gamdl"]',
    weekly_playlists_enabled INTEGER NOT NULL DEFAULT 1,
    last_run_at REAL NOT NULL DEFAULT 0.0,
    last_run_status TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL DEFAULT 0.0
);

CREATE TABLE user_storage (
    username TEXT PRIMARY KEY REFERENCES users(username) ON DELETE CASCADE,
    music_root TEXT NOT NULL DEFAULT '',
    discovery_dir TEXT NOT NULL DEFAULT '',
    various_dir TEXT NOT NULL DEFAULT '',
    various_albums_dir TEXT NOT NULL DEFAULT '',
    nextcloud_enabled INTEGER NOT NULL DEFAULT 0,
    nc_occ_cmd TEXT NOT NULL DEFAULT '',
    nc_path_music TEXT NOT NULL DEFAULT '',
    nc_path_discovery TEXT NOT NULL DEFAULT '',
    nc_path_various TEXT NOT NULL DEFAULT '',
    nc_path_various_albums TEXT NOT NULL DEFAULT '',
    dirs_confirmed INTEGER NOT NULL DEFAULT 0,
    updated_at REAL NOT NULL DEFAULT 0.0
);

CREATE TABLE mb_cache (
    mbid TEXT PRIMARY KEY,
    artist TEXT NOT NULL,
    title TEXT NOT NULL,
    isrcs_json TEXT NOT NULL DEFAULT '[]',
    updated_at REAL NOT NULL DEFAULT 0.0
);

CREATE TABLE mb_retry_queue (
    mbid TEXT PRIMARY KEY,
    retry_after REAL NOT NULL DEFAULT 0.0,
    retry_streak INTEGER NOT NULL DEFAULT 0,
    added_at REAL NOT NULL DEFAULT 0.0
);

CREATE TABLE playlist_state (
    username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
    slot_name TEXT NOT NULL,                    -- "Daily Discovery 1..3"
    playlist_id TEXT NOT NULL DEFAULT '',
    last_updated REAL NOT NULL DEFAULT 0.0,
    track_count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (username, slot_name)
);

CREATE TABLE blacklist (
    username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
    norm TEXT NOT NULL,                         -- Normalized "artist title" not found on providers
    created_at REAL NOT NULL DEFAULT 0.0,
    PRIMARY KEY (username, norm)
);

CREATE TABLE managed_files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
    file_path TEXT NOT NULL UNIQUE,             -- Resolved absolute path inside discovery_dir
    norm TEXT NOT NULL DEFAULT '',
    size_bytes INTEGER NOT NULL DEFAULT 0,
    source_provider TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL DEFAULT 0.0
);

CREATE TABLE global_library_index (
    norm TEXT NOT NULL,
    artist_norm TEXT NOT NULL DEFAULT '',
    file_path TEXT NOT NULL PRIMARY KEY,
    dev_id INTEGER NOT NULL DEFAULT 0,          -- st_dev for same-filesystem os.link check
    size_bytes INTEGER NOT NULL DEFAULT 0,
    updated_at REAL NOT NULL DEFAULT 0.0
);

CREATE TABLE jobs_queue (
    job_id TEXT PRIMARY KEY,
    username TEXT NOT NULL,
    job_type TEXT NOT NULL,                     -- discovery_run | provider_download | nextcloud_scan
    payload_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'queued',      -- queued | running | done | ready | error | cancelled
    created_at REAL NOT NULL DEFAULT 0.0,
    started_at REAL NOT NULL DEFAULT 0.0,
    finished_at REAL NOT NULL DEFAULT 0.0,
    result_json TEXT NOT NULL DEFAULT '{}',
    error TEXT NOT NULL DEFAULT ''
);
```

</details>

---

## 3. Core Algorithms & Workflows

<details>
<summary><b>🔄 Playlist Rotation, Feedback, Quotas & Deduplication (daily_discovery.py)</b></summary>

1. **Per-User Guard:** `run_for_user(username)` checks `service_active == 1`, `dirs_confirmed == 1`, and valid `nd_token`/`nd_salt`.
2. **Active Playback Check:** Calls `getNowPlaying` via the user's Subsonic credentials. If the API is unreachable, aborts safely without modifying files.
3. **Feedback Loop (`process_discovery_feedback`):**
   - Queries `search3` for songs inside `discovery_dir`. Skips currently playing tracks.
   - **Starred tracks:** Moved to `various_dir` via `safe_handle_managed_file(..., action="move")`.
   - **Expired tracks:** Deleted if `ctime >= RETENTION_DAYS` via `safe_handle_managed_file(..., action="delete")`.
   - **Two-Level Safety Guard:** A file is touched **only** if `is_safe_regular_file_inside(full_path, discovery_dir)` is True **AND** `is_managed_file(username, full_path)` exists in SQLite.
4. **Quota Enforcement (`enforce_user_quota`):**
   - If `quota_gb > 0` and `get_dir_size_bytes(discovery_dir) > quota_gb * 1024^3`: iterates `managed_files` in FIFO order (`created_at ASC`), skips currently playing paths, unlinks oldest unstarred files, and unregisters them until under quota.
   - If `quota_gb <= 0`: unlimited (no eviction).
5. **Library Indexing & Weekly Playlists:**
   - Fetches random local songs (`getRandomSongs`), indexes them into `global_library_index`.
   - If `weekly_playlists_enabled == 1`, fetches `/1/user/{lb_user}/playlists/createdfor` and syncs `LB Weekly Exploration` and `LB Weekly Jams` using local matches.
6. **Target Slot Selection (`choose_targets_for_update`):**
   - If `--init` or any of `Daily Discovery 1..3` is missing: updates all non-playing slots.
   - Otherwise: picks the oldest-updated slot that is not currently playing.
7. **Track Assembly (`build_playlist_tracks`):**
   - 50% (`TOTAL_TRACKS // 2`) from local library respecting `MAX_PER_ARTIST`.
   - 50% from ListenBrainz CF recommendations (`mb_cache`):
     - If already in local library -> uses local track ID.
     - Else checks `global_library_index` -> if found on same `st_dev`, creates **hardlink (`os.link`)**; if different `st_dev`, creates **symlink** (without Nextcloud) or **copy** (with Nextcloud).
     - Else downloads via `download_with_fallback()` across `provider_priority` (`yadal`, `yamdl`, `gamdl`), respecting `MAX_DOWNLOADS_PER_RUN`, `YADAL_MAX_FAILURES` circuit breaker, `MAX_RUN_MINUTES`, and batch pauses.
   - Registers downloaded files in `managed_files`, runs Nextcloud `occ` (if enabled for user) and `startScan` (only if user `is_admin`), then pads any remaining slots with local tracks.

</details>

<details>
<summary><b>📥 Modular Downloaders & Media Organization</b></summary>

- **Provider Priority & Fallback:** Each user has `provider_priority` (default `yadal,yamdl,gamdl`). `download_with_fallback()` tries each available & authenticated provider in order.
- **Standardized Output Structure:**
  - `various` / `DailyDiscovery`: flat files `Artist - Title.ext`
  - `various_albums` / `zip`: `Artist - Album/01 Title.ext`
  - `music`: `Artist/Artist - Album/01 Title.ext`
  - Custom `folder_name` (Web UI): `<outdir>/<folder_name>/...`
- **`yamdl` Specifics:** Downloads to a temporary staging directory, removes `dl_logs.txt`, reads embedded tags via `ffprobe`, and moves/renames tracks into the target structure. Search uses `yandex-music-api` (`Client(token).search`) with normalized title+artist matching.
- **`gamdl` Specifics:** Uses `isrc:<ISRC>` when available, or falls back to iTunes Search API (`https://itunes.apple.com/search`). Uses native `--album-folder-template` and `--single-disc-file-template` flags.
- **`yadal` Specifics:** Uses TIDAL API (`isrc` then `search/tracks` with `allowStreaming`/`streamReady`), refreshes OAuth tokens automatically, and isolates `session.json` per user (system fallback allowed only for admins).
- **Raw Console Logging:** All stdout/stderr lines from downloaders are logged with `[DL_RAW]` and shown in the Web UI Log Viewer **only to admins**.

</details>

---

## 4. Complete `.env` Reference (Every Variable)

<details>
<summary><b>⚙️ Full List of Environment Variables</b></summary>

| Variable | Default | Description |
|---|---|---|
| `SVC_USER` | `navidrome` | Linux user running systemd services and owning `state/`, `logs/`, `.env`. |
| `UI_LANG` | `en` | Default UI & log language (`en` or `ru`). |
| `LANG` / `LC_ALL` | `C.UTF-8` | System locale for Python subprocesses (`ru_RU.UTF-8` if `UI_LANG=ru`). |
| `STATE_DIR` | `/opt/daily_discovery/state` | Directory for SQLite DB, `.master.key`, and per-user state. |
| `DB_FILE` | `/opt/daily_discovery/state/daily_discovery.db` | Path to SQLite WAL database. |
| `STATE_FILE` | `/opt/daily_discovery/state/discovery_state.json` | Legacy JSON state path (auto-migrated to SQLite). |
| `BLACKLIST_FILE` | `/opt/daily_discovery/state/discovery_blacklist.json` | Legacy JSON blacklist path (auto-migrated to SQLite). |
| `MB_CACHE_FILE` | `/opt/daily_discovery/state/mb_cache.json` | Legacy JSON MusicBrainz cache (auto-migrated to SQLite). |
| `RETRY_QUEUE_FILE` | `/opt/daily_discovery/state/mb_retry_queue.json` | Legacy JSON retry queue (auto-migrated to SQLite). |
| `STATE_LOCK` | `/tmp/daily_discovery.lock` | `flock` path shared between `daily_discovery.py` and `mb_prefetch.py`. |
| `LOGS_DIR` | `/opt/daily_discovery/logs` | Directory for log files. |
| `LOG_FILE` | `/opt/daily_discovery/logs/daily_discovery.log` | Main log file path. |
| `NAVIDROME_URL` | `http://127.0.0.1:4533` | Base URL of Navidrome server (host or Docker mapped port). |
| `NAVIDROME_DB_PATH` | `""` | Optional host path to `navidrome.db` (opened strictly Read-Only `?mode=ro`). |
| `ND_USER` | `admin` | System admin Navidrome username (used for admin `startScan`). |
| `ND_TOKEN` | `""` | Admin Subsonic API token (`MD5(password+salt)`). |
| `ND_SALT` | `""` | Admin Subsonic API salt. |
| `NOW_PLAYING_MAX_MINUTES` | `15` | Max `minutesAgo` to consider a track actively playing. |
| `SCAN_WAIT_SEC` | `10` | Seconds to wait after admin `startScan`. |
| `SSO_AUTO_ALLOW` | `0` | `1` = allow all Navidrome users to log in via SSO automatically; `0` = require admin approval. |
| `DEFAULT_USER_QUOTA_GB` | `5.0` | Default `discovery_dir` quota in GB for new users (`0` = unlimited). |
| `LISTENBRAINZ_USER` | `""` | Default/admin ListenBrainz username. |
| `LISTENBRAINZ_TOKEN` | `""` | Default/admin ListenBrainz user token. |
| `LISTENBRAINZ_LIMIT` | `150` | Max CF recommendations fetched per user. |
| `SITE_URL` | `https://example.com` | Public URL used in `MB_USER_AGENT` and Nginx footer link. |
| `MB_USER_AGENT` | `DailyDiscoveryYadal/1.0 (...)` | MusicBrainz API User-Agent (requires contact URL/email). |
| `MB_CACHE_ONLY` | `1` | `1` = `daily_discovery.py` reads only from local `mb_cache`. |
| `MB_PREFETCH_BATCH_SIZE` | `25` | Number of MBIDs resolved per `mb_prefetch.py` run. |
| `MB_PREFETCH_SLEEP_SEC` | `1.6` | Delay between MusicBrainz API calls (seconds). |
| `MB_RETRY_DELAY_MINUTES` | `15` | Base backoff delay on MusicBrainz global 503. |
| `WEB_PORT` | `8765` | Localhost port for Uvicorn (`web_panel:app`). |
| `YADAL_TMP_DIR` | `""` | Custom temp directory for downloads/ZIPs (defaults to `STATE_DIR/dailydiscoveryjobs`). |
| `YADAL_BIN` | `/usr/local/bin/yadal` | Path to `yadal` binary. |
| `YADAL_INSTALL_SOURCE` | `repo_jeiwan10` | Tracks install origin (`repo_jeiwan10`, `source_codeberg`, `manual_path`). |
| `YADAL_RELEASE_TAG` | `""` | Last installed `yadal` release tag (prevents repeat update prompts). |
| `YADAL_QUALITY` | `hi-res` | `yadal` audio quality (`hi-res`, `lossless`, `high`, `low`). |
| `TIDAL_COUNTRY` | `US` | Fallback TIDAL storefront country code. |
| `TIDAL_TOKEN` | `CzET4vdadNUFQ5JU` | Legacy fallback TIDAL search token. |
| `TIDAL_SESSION_FILES` | `""` | Comma-separated session paths for admin rotation. |
| `YADAL_CONFIG_DIR` | `/opt/daily_discovery/config/yadal` | `HOME` for `yadal` (`music` mode). |
| `YADAL_SINGLE_CONFIG_HOME` | `/opt/daily_discovery/config_single` | `XDG_CONFIG_HOME` for `yadal` (`DailyDiscovery` / `Various`). |
| `YADAL_ALBUM_CONFIG_HOME` | `/opt/daily_discovery/config_album` | `XDG_CONFIG_HOME` for `yadal` (`Various Albums` / `ZIP`). |
| `YADAL_CMD_TEMPLATE` | `/usr/local/bin/yadal download ...` | Legacy CLI template. |
| `YADAL_SESSION_CMD_TEMPLATE` | `/usr/local/bin/yadal download --session-file ...` | Legacy session CLI template. |
| `YADAL_TIMEOUT_SEC` | `120` | Per-track download timeout (seconds). |
| `YADAL_DELAY_MIN_SEC` / `MAX_SEC` | `5.0` / `20.0` | Random jitter delay between track downloads. |
| `YADAL_BATCH_SIZE` | `6` | Tracks per batch before longer pause. |
| `YADAL_BATCH_PAUSE_MIN_SEC` / `MAX_SEC` | `60.0` / `79.0` | Random pause between batches. |
| `YAMDL_BIN` | `/usr/local/bin/yamdl` | Path to `yamdl` binary. |
| `YAMDL_RELEASE_TAG` | `""` | Last installed `yamdl` release tag. |
| `YAMDL_FORMAT` | `flac` | `yamdl` target format (`flac` or `mp3`). |
| `YAMDL_PROXY` | `""` | Optional HTTP/HTTPS/SOCKS5 proxy for `yamdl`. |
| `GAMDL_BIN` | `/opt/daily_discovery/venv/bin/gamdl` | Path to `gamdl` executable. |
| `GAMDL_ENABLED` | `0` | `1` if `gamdl` was installed by `install.sh`. |
| `GAMDL_CODEC_PRIORITY` | `alac,aac` | Comma-separated codec priority for `gamdl`. |
| `GAMDL_DRM_FALLBACK` | `auto` | `gamdl` DRM fallback (`auto`, `widevine`, `playready`). |
| `GAMDL_PLAYREADY_DEVICE` | `""` | Optional path to `.prd` PlayReady device file. |
| `PROVIDER_PRIORITY` | `yadal,yamdl,gamdl` | Default downloader fallback order for new users. |
| `MAX_DOWNLOADS_PER_RUN` | `20` | Max new tracks downloaded per user per run. |
| `YADAL_MAX_FAILURES` | `3` | Consecutive download failures before circuit breaker stops run. |
| `MAX_RUN_MINUTES` | `45` | Max runtime budget per user run. |
| `DRY_RUN_DOWNLOAD` | `0` | `1` = simulate without downloading or deleting. |
| `TOTAL_TRACKS` | `150` | Target track count per `Daily Discovery` playlist. |
| `MAX_PER_ARTIST` | `3` | Max tracks per artist in a single playlist (`0` = unlimited). |
| `RETENTION_DAYS` | `30` | Days before unstarred tracks in `DailyDiscovery` expire. |
| `CRON_SLEEP_MAX_SEC` | `129600` | Max random sleep (36h) before `--cron` execution. |
| `MUSIC_ROOT` | `/srv/music` | Default music library root directory. |
| `DISCOVERY_DIR` | `/srv/music/DailyDiscovery` | Default `DailyDiscovery` folder. |
| `VARIOUS_DIR` | `/srv/music/Various` | Default `Various` folder. |
| `VARIOUS_ALBUMS_DIR` | `/srv/music/Various Albums` | Default `Various Albums` folder. |
| `NEXTCLOUD_ENABLED` | `0` | `1` = enable Nextcloud `occ` integration. |
| `NEXTCLOUD_OCC_CMD` | `""` | `occ` command (e.g. `php /var/www/nextcloud/occ` or `docker exec -u www-data nextcloud php /var/www/html/occ`). |
| `NEXTCLOUD_USER` | `""` | Nextcloud username for default `NC_PATH_*` paths. |
| `NC_PATH_MUSIC` / `DISCOVERY` / `VARIOUS` / `VARIOUS_ALBUMS` | `""` | Nextcloud virtual paths passed to `occ files:scan --path=...`. |

</details>

---

## 5. Web Panel REST API Reference

<details>
<summary><b>🌐 All HTTP Endpoints (web_panel.py)</b></summary>

| Method & Path | Auth | Description |
|---|---|---|
| `GET /` | Public | Serves `index.html`. |
| `POST /api/auth/login` | Public | Authenticates against `NAVIDROME_URL/auth/login`, checks SSO permission, generates & encrypts Subsonic `nd_token`/`nd_salt`, returns Navidrome JWT. |
| `GET /api/auth/me` | User | Validates `X-ND-Token` JWT via `/api/keepalive/keepalive`, returns `{username, is_admin}`. |
| `GET /api/config` | User | Returns user profile, quota/disk stats, provider auth statuses, Nextcloud flag, and (for admins) `suggested_libraries` & `debug_logging`. |
| `POST /api/navidrome/reauth` | User | Regenerates Subsonic `nd_token`/`nd_salt` (and updates `.env` for admins). |
| `POST /api/user/profile` | User | Updates `lb_user`, `lb_token` (encrypted), `provider_priority`, `weekly_playlists_enabled`, `service_active`. |
| `POST /api/user/activate` | User | Validates LB creds + >=1 authenticated provider, creates/connects `DailyDiscovery`, `Various`, `Various Albums` (`1775`), sets `dirs_confirmed=1` & `service_active=1`. |
| `POST /api/user/deactivate` | User | Sets `service_active=0` and cancels queued `discovery_run` jobs for the user without deleting files. |
| `POST /api/user/storage/confirm` | Admin | Configures custom storage paths & Nextcloud `occ` settings with `1775` setup and rollback. |
| `POST/GET /api/providers/yadal/auth/{start,input,status}` | User | Interactive `pty` TIDAL PKCE login flow. |
| `POST/GET /api/providers/yamdl/auth/{start,status}` | User | Yandex Music OAuth Device Flow (`verification_url` + `user_code`). |
| `POST/GET /api/providers/gamdl/auth/{start,input,status}` | User | Interactive `pty` Apple Music `gamdl auth` flow. |
| `GET /api/logs` | User | Returns tailed logs (filtered by `mine`, `level`, and hiding `[DL_RAW]` from non-admins) + worker/queue/lock state. |
| `POST /api/rebuild` | User | Enqueues `discovery_run` (`init=0|1`, `dry_run=0|1`). |
| `POST /api/nextcloud/scan` | User | Enqueues `nextcloud_scan` (`scope=all|music|various|various_albums|discovery`). |
| `POST /api/tidal/download` | User | Enqueues `provider_download` (`url`, `target`, `provider=auto|yadal|yamdl|gamdl`, `folder_name`). |
| `GET /api/tidal/status/{job_id}` | User | Returns job status and one-time `download_ticket` when ZIP is ready. |
| `GET /api/tidal/zip/{job_id}?ticket=...` | Ticket | Streams ZIP archive and deletes temp job folder on completion. |
| `GET /api/admin/overview` | Admin | Syncs all Navidrome users via `/api/user`, returns users, jobs queue, disk usage, and MB cache count. |
| `POST /api/admin/user` | Admin | Updates user's `sso_enabled`, `service_active`, `quota_gb`, and custom storage paths. |
| `POST /api/debug/toggle` | Admin | Toggles `debug_logging` (`0`/`1`) in SQLite. |
| `GET /api/debug/diagnostics` | Admin | Runs system health snapshot (`Python`, `SQLite`, locks, providers, `systemctl`, `journalctl`). |

</details>

---

## 6. Installer (`install.sh`), Backups, Docker & Debugging

<details>
<summary><b>🛠️ install.sh Flags, 3-Snapshot Backups, Docker & Debug Commands</b></summary>

- `--check`: Checks `systemd` units, timer, cron, SQLite table counts, downloader binaries, and listening port.
- `--dry-run`: Runs `daily_discovery.py --dry-run`.
- `--update`: Clones latest from GitHub, creates a snapshot backup (keeps 3 newest in `/var/backups/daily_discovery/snapshots/`), updates `venv` & binaries, migrates SQLite, restarts services. Auto-rolls back via `set -E` ERR trap on failure.
- `--localupdate`: Same as `--update`, but deploys from the current local directory without cloning GitHub.
- `--restore`: Interactive menu to restore any of the 3 saved snapshots.
- `--reconfigure` / `--reniew-session` / `--lang en|ru` / `--remove`: Reconfiguration, CLI TIDAL PKCE setup, language switch, and clean uninstall (never deletes music).

**Docker Setup:**
- **Navidrome in Docker:** Set `NAVIDROME_URL=http://127.0.0.1:4533`, `MUSIC_ROOT` to the **host** bind-mount folder, and `NAVIDROME_DB_PATH` to the host path of `navidrome.db` (or leave empty). Match `SVC_USER` UID:GID with the container's `PUID:PGID`.
- **Nextcloud in Docker:** Set `NEXTCLOUD_OCC_CMD="docker exec -u www-data <container> php /var/www/html/occ"` and add `SVC_USER` to the `docker` group.

**CLI Debugging:**
```bash
sudo -u navidrome /opt/daily_discovery/venv/bin/python /opt/daily_discovery/daily_discovery.py --dry-run --debug
sudo -u navidrome /opt/daily_discovery/venv/bin/python /opt/daily_discovery/mb_prefetch.py --debug
sudo journalctl -u discovery-web -u discovery-mb-prefetch -n 100 --no-pager
```

</details>

## 9. Encrypted Sessions (`/dev/shm`), Web Themes & Licensing
- **Session Encryption:** `yadal_session.enc` and `gamdl_auth.enc` are encrypted per user with `HKDF-SHA256(master_key, username)` and decrypted only into `/dev/shm` (`0700`) during CLI execution. Plaintext `session.json` / `apple-auth.json` files are automatically migrated and removed.
- **Web UI Modularity & Themes:** Frontend is split into `index.html`, `static/styles.css`, and `static/app.js` with 3 themes (**Retro XP**, **Modern Light**, **Modern Dark**) selectable from the taskbar, and suppresses Nginx's `dd-footer-link` injection.
- **License:** Project code is under **PolyForm Noncommercial License 1.0.0**; `yadal` binary is **GPL-3.0** (`LICENSE-yadal-GPL3.txt`).
