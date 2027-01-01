# Daily Discovery for Navidrome — Complete Technical Documentation & System Architecture (schema v3)

> **🤖 Engineering Disclaimer:** This project was originally designed with AI assistance, then audited, hardened, upgraded to an immutable UUID-first identity architecture (`v3.0.0`), and verified in production Linux environments. Encrypted backups and restore (`install.sh --restore`, AES-256-CBC PBKDF2 200k) are built in.

> **⚖️ Legal Notice:** Daily Discovery is **NOT** a DRM circumvention tool, encryption breaker, or Terms-of-Service violator. It is a self-hosted media orchestration hub for Navidrome with optional pluggable adapters for external utilities (`yadal`, `yamdl`, `gamdl`, and the `yamdl_native v1.3.2` plugin). No DRM keys (`.wvd`/`.prd`), copyrighted audio content, or hardcoded tokens are distributed with this software. Using unofficial streaming clients may violate platform ToS and lead to account restrictions (including linked **Yandex ID** or **Apple Account** services). Consider using separate/secondary accounts. See [SECURITY.md](../SECURITY.md).

---

## 1. Purpose, Dual Repositories & Technology Stack

Daily Discovery is a self-hosted Discover Weekly / Release Radar alternative for **[Navidrome](https://www.navidrome.org/)** (Subsonic API). The system combines:
1. **ListenBrainz** collaborative filtering (CF) recommendations (`Daily Discovery 1..3` + `LB Weekly Exploration` and `LB Weekly Jams`).
2. **MusicBrainz WS2** recording metadata and ISRC caching.
3. Local library deduplication via hardlinks/symlinks to avoid re-downloading existing tracks.
4. Pluggable downloader adapters (**TIDAL**, **Yandex Music**, **Apple Music**) with mandatory audio stream verification.
5. Rotating discovery playlists with a feedback loop (starred tracks move permanently to `Various`; unstarred tracks expire after retention days or get evicted FIFO by logical quota).
6. A multi-user Web Control Portal (5 responsive themes, EN/RU) with standalone `--downloaders-only` mode and **Nextcloud `occ files:scan`** integration.

### 1.1 Dual Repository Layout
| Repository | Deployment Path | Version | Role |
|---|---|---|---|
| `DailyDiscoveryNavidrome` | `/opt/daily_discovery/` | Dynamic (`version.txt` / GitHub Releases, `schema_version = 3`) | Web portal, SQLite, workers, rotator, prefetcher, providers, `install.sh` |
| `DailyDiscoveryNavidrome-yamdl-native` | `/opt/daily_discovery/plugins/yamdl-native/` | `releases/latest` (`PLUGIN_API_VERSION = 1`, GPL-3.0) | Optional native in-memory Yandex Music plugin without `--token` in `/proc/<pid>/cmdline` |
| `yadal` | `/opt/daily_discovery/plugins/yadal/yadal` | Pinned rev `683d16b6` (GPL-3.0) | Standalone TIDAL binary |
| `yamdl` | `/opt/daily_discovery/plugins/yamdl/yamdl` | GitHub releases (MIT) | Standalone Yandex Music CLI binary |
| `yt-dlp` | `/opt/daily_discovery/plugins/ytdlp/yt-dlp` | Generated `plugins/ytdlp/update_ytdlp.sh` (Unlicense) | Standalone binary installed & updated at runtime (no `plugins/` in git) |
| `streamrip` (Deezer & Qobuz) | `/opt/daily_discovery/plugins/streamrip/venv/` | Isolated mini-venv `>=2.2,<3` (GPL-3.0-only) | Shared CLI/API runner for Python < 3.14 |

### 1.2 Libraries & External Binaries
- **Python `>= 3.10`** (`requirements.txt`):
  - `fastapi>=0.115.8` & `starlette>=0.45.3` — REST API, `StreamingResponse`, pre-body ASGI middleware.
  - `uvicorn>=0.34.0` — ASGI server (strictly **`--workers 1`** to avoid duplicating background workers).
  - `python-multipart>=0.0.21` — multipart form parsing (playlists <= 5 MB, `apple-auth.json` <= 512 KB default via `GAMDL_MAX_AUTH_STATE_KB`, max 4 MB; route body limit 1 MB default).
  - `cryptography>=44.0.0` — `Fernet` + `HKDF-SHA256` per-user encryption of tokens, proxies, and sessions.
  - `yandex-music[crypto]>=3.2.0` — Yandex Music API, Device Flow OAuth, search, likes, and in-memory `encraw` stream decryption (LGPL-3.0).
  - `ytmusicapi>=1.12.0` — YouTube Music search client (MIT; in main `requirements.txt`).
  - Python stdlib: `sqlite3` (WAL + Backup API), `hashlib.scrypt`, `fcntl.flock`, `pty`/`select`, `zipfile` (`ZIP_STORED`), `urllib.request`, `subprocess`.
- **Optional packages:** `gamdl[widevine]>=5,<6` (MIT) in main venv; `streamrip>=2.2,<3` (GPL-3.0-only) in isolated mini-venv `plugins/streamrip/venv/` (shared by Deezer and Qobuz).
- **System binaries & services:**
  - `ffprobe` & `ffmpeg` — mandatory stream verification (+ 0.25 s `ffmpeg -xerror` decode test) and lossless remux/tagging/cover art (`-c copy`).
  - `yadal` (`/opt/daily_discovery/plugins/yadal/yadal`, Rust, pinned commit `683d16b6bd88c45bc3493411ee384a6fc9ea8b72`, GPL-3.0) — TIDAL downloader (installed/updated from `yadal-*` tags in `install.sh`).
  - `yamdl` (`/opt/daily_discovery/plugins/yamdl/yamdl`, Go CLI, MIT) — CLI fallback for Yandex Music under `YAMDL_BACKEND="auto"` or `"cli"`.
  - `curl` — installed via `ensure_curl_installed()` for `install.sh` and proxied Bandcamp search in `ytdlp.py`.
  - `nginx` — reverse proxy (`v3` block: `discovery_auth` `300r/m` `burst=120`, `discovery_login` `10r/m` `burst=5`), TLS, strict CSP, `footer_link.js` injection into Navidrome.
  - `openssl` — full backup encryption (`AES-256-CBC`, `PBKDF2`, `200000` iterations).
  - `systemd` (sandboxing & timer), `cron`, `logrotate`.

---

## 2. Overall Architecture & Component Interaction

On a Linux host, components run as separate processes and isolated daemon threads coordinating through **SQLite WAL** and persistent `flock` lock files.

- **`discovery-web.service`** (`web_panel.py`, `127.0.0.1:8765`, `--workers 1`) serves HTTP API and static UI. Inside it live three daemon threads (`dd-worker-batch`, `dd-worker-interactive`, and `dd-lb-warmup`):
  - `dd-worker` (`discovery_modules/worker.py`) — holds exclusive `state/.web_worker.lock`, consumes `jobs_queue`, executes `provider_download` and `nextcloud_scan`, spawns `daily_discovery.py` for `discovery_run` and `weekly_sync`, cleans up expired ZIPs and old history, and advances persistent scheduler batches (`playlist_schedule_batches`).
  - `dd-lb-warmup` (`discovery_modules/lb_warmup.py`) — fully isolated thread submitting listening history to ListenBrainz (`/1/submit-listens`) so bulk imports never block downloads or rotations.
- **`discovery-mb-prefetch.service` + `.timer`** (`mb_prefetch.py`) ticks every 20 minutes under its own `state/mb_prefetch.lock`, queries ListenBrainz CF + MusicBrainz WS2, and populates `mb_cache`.
- **Weekly `cron`** invokes `daily_discovery.py --cron` with randomized jitter (respecting `playlist_sync_auto_enabled` and `interval_days`).
- **Maintenance lock (`DD_MAINT_LOCK`, `/var/lock/daily_discovery_maint.lock`):** `install.sh --update/--restore` takes exclusive `LOCK_EX`, while `daily_discovery.py`, `mb_prefetch.py`, and `dd-worker` check shared `LOCK_SH` so background tasks never write during backup/upgrade.

<details>
<summary><b>📐 Architecture & Data Flow Diagram (Mermaid)</b></summary>

```mermaid
flowchart TB
    subgraph Client ["Client & Proxy"]
        Browser["Browser (5 Themes, Zero-Inline JS)"]
        Nginx["Nginx (TLS / Rate-Limit / CSP / footer_link.js)"]
    end

    subgraph WebProc ["discovery-web.service (--workers 1)"]
        ASGI["_StrictBodyLimitASGI + prefix_middleware"]
        API["FastAPI Router (web_panel.py)"]
        Worker["dd-worker (.web_worker.lock)"]
        Warmup["dd-lb-warmup (isolated thread)"]
    end

    subgraph Sched ["Separate Processes"]
        Prefetch["mb_prefetch.py (mb_prefetch.lock)"]
        Rotator["daily_discovery.py (daily_discovery.lock)"]
    end

    subgraph Storage ["Storage & Isolation"]
        DB[("SQLite WAL v3 (user_id UUID PK)")]
        Enc["state/users/id_<user_id>/*.enc (u3enc:)"]
        RAM["/dev/shm (0700) — ephemeral session decrypt"]
        Music["Music Library (1775 sticky bit)"]
    end

    subgraph Ext ["External Services & Tools"]
        ND["Navidrome (POST Subsonic API / REST)"]
        LB["ListenBrainz API (CF / Weekly / submit-listens)"]
        MB["MusicBrainz WS2"]
        NC["Nextcloud (trusted occ files:scan)"]
        Prov["yadal / yamdl_native / yamdl / gamdl + ffprobe/ffmpeg"]
    end

    Browser -->|"HTTPS + Cookie dd_session + X-CSRF-Token"| Nginx --> ASGI --> API
    API -->|"SSO / Verify"| ND
    API -->|"CRUD / enqueue"| DB
    API -.->|"wake"| Worker
    API -.->|"wake"| Warmup
    Worker -->|"claim_next_job / grant check"| DB
    Worker -->|"subprocess --user-id"| Rotator
    Worker -->|"paced download"| Prov
    Worker -->|"scan"| NC
    Prefetch --> LB
    Prefetch --> MB
    Prefetch --> DB
    Rotator -->|"POST Subsonic"| ND
    Rotator -->|"dedup / evict / move"| Music
    Rotator --> DB
    Warmup -->|"POST batches"| LB
    Prov -->|"decrypt"| RAM
    RAM -.->|"HKDF(uid:<user_id>)"| Enc
```

</details>

---

## 3. Operating Modes (`full` vs `downloaders_only`)

Selected via `APP_MODE` in `.env`:

| Capability | `full` (Navidrome SSO) | `downloaders_only` (`--downloaders-only`) |
|---|:---:|:---:|
| Authentication | Navidrome JWT + `(nd_instance_key, nd_external_id)` binding | Local `scrypt` (`N=32768`, explicit `maxmem`) + 256-bit sessions (`SHA-256` in DB) |
| User model | Multi-user | Single local administrator appliance (Variant 2) |
| `Daily Discovery 1..3` & `LB Weekly` | Enabled | Disabled (`daily_discovery.py` exits immediately) |
| LB Warm-Up & MB Prefetcher | Enabled | Disabled (timer stopped) |
| Downloader, Search & Multipart ZIP | Enabled | Enabled |
| Storage (`1775`) & Nextcloud `occ` | Enabled | Enabled |
| 5 Themes & EN/RU Localization | Enabled | Enabled |

### 3.1 Standalone Local Authentication (`discovery_modules/local_auth.py`)
- Passwords are stored exclusively as `scrypt$N$r$p$salt_b64$dk_b64` with explicit `maxmem`. Legacy hashes with lower `N` are upgraded automatically upon successful login.
- `local_sessions` stores **only the SHA-256 hash** of random `secrets.token_urlsafe(32)` tokens.
- Password or role changes bump `local_auth.auth_version`, immediately revoke all existing sessions, and reject concurrent sign-ins holding stale `expected_auth_version`.
- If `must_change=1` is set on a local account, the backend blocks all endpoints except `/api/auth/change-password`, `/api/auth/logout`, `/api/auth/me`, and the UI isolates the user to the password change form without fetching `/api/config`, `/api/jobs`, or `/api/logs`.
- Upgrading to full mode runs `sudo bash install.sh --update --activate-navidrome` (migrates storage, re-encrypts `.enc` files when changing `user_id`, executes `disable_local_auth()`, enables timer and cron).

---

## 4. `v3.0.0` Identity Model, Database Schema & Shadow Migration `v2 → v3`

### 4.1 Why `v3.0.0` Switched to Immutable UUID (`user_id`)
In `v2`, `username` was the primary key. Deleting `alice` in Navidrome and creating a *different* person named `alice` caused the new account to inherit the previous user's settings, history, proxies, and connected providers. Renaming usernames also broke state directories and HKDF keys.

In **`v3.0.0` (`schema_version = 3`)**:
- The sole immutable primary/foreign key across all tables is `user_id` (32-char lowercase hex UUIDv4).
- `username` is a mutable `UNIQUE COLLATE NOCASE` attribute stored in `users` and snapshotted in logs/job cards.
- Navidrome accounts bind to **`(nd_instance_key, nd_external_id)`** (where `nd_instance_key = sha256(normalized NAVIDROME_URL)[:16]`).
  - Matching `(inst, nd_uid)` with a new `username` performs a **seamless rename** keeping all tokens, proxies, storage, and playlists intact.
  - Finding a `username` row already bound to a **different** `nd_external_id` triggers a **hard `HTTP 403`** (`external_identity_mismatch`).
  - Keepalive-only fallback (`nd_uid == ""`) is **never** permitted to attach to a row that already has a bound `nd_external_id` (`HTTP 403`).
- `HKDF-SHA256` derivation uses `salt = f"uid:{user_id}".encode("utf-8")` with ciphertext prefix **`u3enc:`**.
- Per-user directories live at `state/users/id_<user_id>/` with `.owner = uid:<user_id>`.
- Per-user `app_settings` keys use `:user_id`: `yadal_session_idx:<uid>`, `gamdl_storefront:<uid>`, `gamdl_storefront_manual:<uid>`, `storage_progress:<uid>`, `mb_prefetch_act_ts:<uid>`.

### 4.2 Shadow Migration (`discovery_modules/migrate_v3.py`)
If `db.py` encounters a legacy `v2` database (`schema_version < 3`), `init_db()` fails closed (`LegacySchemaError`) instead of corrupting existing data.
- `--check` — read-only inspection of schema version, user count, DB secrets, `.enc` files, `.master.key` validity, and RO `navidrome.db` matches.
- `--dry-run` — builds shadow DB `daily_discovery.db.v3.tmp.<ts>` and staged `state/users/.v3_stage_<ts>/`, re-encrypts every `uenc:` secret to `u3enc:`, runs **byte-for-byte round-trip verification**, executes `PRAGMA integrity_check` & `PRAGMA foreign_key_check`, then cleans up temporary files.
- `--migrate` — performs all checks and **atomically swaps** only after 100% success:
  - old DB saved via SQLite Backup API to `daily_discovery.db.v2.bak.<ts>`;
  - legacy user dirs moved to `state/users/_legacy_v2_bak_<ts>/` (never deleted);
  - pre-existing `managed_files` rows marked `identity_status='legacy_unverified'`;
  - writes `master_key_check` sentinel.
- `install.sh --update` runs an interactive gate before migrating: answering **`n`** safely rolls back keeping `v2` and all credentials intact.

<details>
<summary><b>🗄️ Full SQLite v3.0.0 DDL (single source of truth: <code>create_v3_schema()</code> in <code>discovery_modules/db.py</code>)</b></summary>

```sql
CREATE TABLE app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE users (
    user_id TEXT PRIMARY KEY,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    nd_instance_key TEXT NOT NULL DEFAULT '',
    nd_external_id TEXT NOT NULL DEFAULT '',
    auth_version INTEGER NOT NULL DEFAULT 1,
    is_admin INTEGER NOT NULL DEFAULT 0,
    sso_enabled INTEGER NOT NULL DEFAULT 0,
    sso_explicitly_blocked INTEGER NOT NULL DEFAULT 0,
    service_active INTEGER NOT NULL DEFAULT 1,
    lb_user TEXT NOT NULL DEFAULT '',
    lb_token_enc TEXT NOT NULL DEFAULT '',      -- u3enc:
    nd_token_enc TEXT NOT NULL DEFAULT '',      -- u3enc:
    nd_salt_enc TEXT NOT NULL DEFAULT '',       -- u3enc:
    quota_gb REAL NOT NULL DEFAULT 5.0,         -- 0 = unlimited
    provider_priority_json TEXT NOT NULL DEFAULT '["yadal","yamdl","gamdl"]',
    weekly_playlists_enabled INTEGER NOT NULL DEFAULT 1,
    weekly_download_missing INTEGER NOT NULL DEFAULT 1,
    yamdl_lossy_policy TEXT NOT NULL DEFAULT 'auto', -- auto | yes | no
    ui_lang TEXT NOT NULL DEFAULT '',
    ui_theme TEXT NOT NULL DEFAULT '',
    pl_total_tracks INTEGER,
    pl_max_per_artist INTEGER,
    pl_local_pct INTEGER,
    pl_enhance_uniqueness INTEGER NOT NULL DEFAULT 0,
    last_run_at REAL NOT NULL DEFAULT 0.0,
    last_run_status TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL DEFAULT 0.0
);
CREATE UNIQUE INDEX idx_users_nd_identity
    ON users(nd_instance_key, nd_external_id)
    WHERE nd_instance_key != '' AND nd_external_id != '';

CREATE TABLE user_storage (
    user_id TEXT PRIMARY KEY REFERENCES users(user_id) ON DELETE CASCADE,
    music_root TEXT NOT NULL DEFAULT '',
    discovery_dir TEXT NOT NULL DEFAULT '',
    various_dir TEXT NOT NULL DEFAULT '',
    various_albums_dir TEXT NOT NULL DEFAULT '',
    nextcloud_enabled INTEGER NOT NULL DEFAULT 0,
    nc_occ_cmd TEXT NOT NULL DEFAULT '',        -- deprecated, ignored by resolve_occ_cmd()
    nc_occ_profile TEXT NOT NULL DEFAULT '',    -- trusted preset key in app_settings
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

CREATE TABLE apple_isrc_cache (
    isrc TEXT NOT NULL,
    storefront TEXT NOT NULL DEFAULT '',
    song_id TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL,
    artist TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    album TEXT NOT NULL DEFAULT '',
    audio_traits_json TEXT NOT NULL DEFAULT '[]',
    release_date TEXT NOT NULL DEFAULT '',
    updated_at REAL NOT NULL DEFAULT 0.0,
    expires_at REAL NOT NULL DEFAULT 0.0,
    PRIMARY KEY (isrc, storefront)
);
CREATE INDEX idx_apple_isrc_exp ON apple_isrc_cache(expires_at);

CREATE TABLE mb_retry_queue (
    mbid TEXT PRIMARY KEY,
    retry_after REAL NOT NULL DEFAULT 0.0,
    retry_streak INTEGER NOT NULL DEFAULT 0,
    added_at REAL NOT NULL DEFAULT 0.0
);

CREATE TABLE playlist_state (
    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    slot_name TEXT NOT NULL,
    playlist_id TEXT NOT NULL DEFAULT '',
    last_updated REAL NOT NULL DEFAULT 0.0,
    track_count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, slot_name)
);

CREATE TABLE blacklist (
    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    norm TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT 'not_in_catalog',
    expires_at REAL NOT NULL DEFAULT 0.0,
    created_at REAL NOT NULL DEFAULT 0.0,
    PRIMARY KEY (user_id, norm)
);

CREATE TABLE managed_files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    file_path TEXT NOT NULL UNIQUE,
    target_path TEXT NOT NULL DEFAULT '',
    norm TEXT NOT NULL DEFAULT '',
    size_bytes INTEGER NOT NULL DEFAULT 0,
    source_provider TEXT NOT NULL DEFAULT '',
    dev_id INTEGER NOT NULL DEFAULT 0,
    inode INTEGER NOT NULL DEFAULT 0,
    mtime_ns INTEGER NOT NULL DEFAULT 0,
    sha256_prefix TEXT NOT NULL DEFAULT '',
    symlink_target TEXT NOT NULL DEFAULT '',
    generation INTEGER NOT NULL DEFAULT 1,
    identity_status TEXT NOT NULL DEFAULT 'verified', -- verified | legacy_unverified | conflict
    created_at REAL NOT NULL DEFAULT 0.0
);
CREATE INDEX idx_managed_user ON managed_files(user_id, created_at);

CREATE TABLE global_library_index (
    norm TEXT NOT NULL,
    artist_norm TEXT NOT NULL DEFAULT '',
    file_path TEXT NOT NULL,
    dev_id INTEGER NOT NULL DEFAULT 0,
    size_bytes INTEGER NOT NULL DEFAULT 0,
    updated_at REAL NOT NULL DEFAULT 0.0,
    user_id TEXT NOT NULL DEFAULT '',
    music_root TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (user_id, file_path)
);
CREATE INDEX idx_global_norm ON global_library_index(norm);
CREATE INDEX idx_global_user_norm ON global_library_index(user_id, norm);
CREATE INDEX idx_global_file_path ON global_library_index(file_path);

CREATE TABLE jobs_queue (
    job_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL DEFAULT '',
    username TEXT NOT NULL DEFAULT '',
    job_type TEXT NOT NULL,
    payload_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'queued',
    created_at REAL NOT NULL DEFAULT 0.0,
    started_at REAL NOT NULL DEFAULT 0.0,
    finished_at REAL NOT NULL DEFAULT 0.0,
    result_json TEXT NOT NULL DEFAULT '{}',
    error TEXT NOT NULL DEFAULT '',
    progress_pct REAL NOT NULL DEFAULT 0.0,
    progress_stage TEXT NOT NULL DEFAULT '',
    progress_detail TEXT NOT NULL DEFAULT '',
    cancel_requested INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX idx_jobs_status ON jobs_queue(status, created_at);
CREATE INDEX idx_jobs_user ON jobs_queue(user_id, created_at);

CREATE TABLE job_files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL,
    user_id TEXT NOT NULL DEFAULT '',
    file_path TEXT NOT NULL,
    dev_id INTEGER NOT NULL DEFAULT 0,
    inode INTEGER NOT NULL DEFAULT 0,
    size_bytes INTEGER NOT NULL DEFAULT 0,
    mtime_ns INTEGER NOT NULL DEFAULT 0,
    sha256_prefix TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'present',     -- present | missing | conflict | io_error | deleted
    created_at REAL NOT NULL DEFAULT 0.0,
    UNIQUE(job_id, file_path)
);
CREATE INDEX idx_job_files_job ON job_files(job_id);

CREATE TABLE local_auth (
    user_id TEXT PRIMARY KEY REFERENCES users(user_id) ON DELETE CASCADE,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    is_admin INTEGER NOT NULL DEFAULT 0,
    must_change INTEGER NOT NULL DEFAULT 0,
    auth_version INTEGER NOT NULL DEFAULT 1,
    created_at REAL NOT NULL DEFAULT 0.0,
    updated_at REAL NOT NULL DEFAULT 0.0
);

CREATE TABLE local_sessions (
    token_hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES local_auth(user_id) ON DELETE CASCADE,
    created_at REAL NOT NULL DEFAULT 0.0,
    expires_at REAL NOT NULL DEFAULT 0.0,
    last_seen_at REAL NOT NULL DEFAULT 0.0,
    user_agent TEXT NOT NULL DEFAULT ''
);
CREATE INDEX idx_local_sess_exp ON local_sessions(expires_at);

CREATE TABLE lb_warmup_jobs (
    job_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL DEFAULT '',
    username TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT 'text',
    status TEXT NOT NULL DEFAULT 'queued',
    total_items INTEGER NOT NULL DEFAULT 0,
    processed_items INTEGER NOT NULL DEFAULT 0,
    submitted_items INTEGER NOT NULL DEFAULT 0,
    skipped_items INTEGER NOT NULL DEFAULT 0,
    failed_items INTEGER NOT NULL DEFAULT 0,
    current_item TEXT NOT NULL DEFAULT '',
    error TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL DEFAULT 0.0,
    started_at REAL NOT NULL DEFAULT 0.0,
    finished_at REAL NOT NULL DEFAULT 0.0
);
CREATE INDEX idx_lb_warmup_status ON lb_warmup_jobs(status, created_at);
CREATE UNIQUE INDEX idx_lb_warmup_one_active ON lb_warmup_jobs(user_id) WHERE status IN ('queued', 'running');

CREATE TABLE lb_warmup_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL REFERENCES lb_warmup_jobs(job_id) ON DELETE CASCADE,
    artist TEXT NOT NULL,
    title TEXT NOT NULL,
    album TEXT NOT NULL DEFAULT '',
    dedup_key TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    created_at REAL NOT NULL DEFAULT 0.0
);
CREATE UNIQUE INDEX idx_lb_warmup_item_dedup ON lb_warmup_items(job_id, dedup_key);
CREATE INDEX idx_lb_warmup_item_status ON lb_warmup_items(job_id, status);

CREATE TABLE revoked_tokens (
    token_hash TEXT PRIMARY KEY,
    expires_at REAL NOT NULL DEFAULT 0.0,
    revoked_at REAL NOT NULL DEFAULT 0.0
);
CREATE INDEX idx_revoked_exp ON revoked_tokens(expires_at);

CREATE TABLE web_sessions (
    token_hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    auth_type TEXT NOT NULL DEFAULT 'navidrome',
    auth_version INTEGER NOT NULL DEFAULT 1,
    csrf_token_hash TEXT NOT NULL,
    nd_token_enc TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL DEFAULT 0.0,
    expires_at REAL NOT NULL DEFAULT 0.0,
    last_seen_at REAL NOT NULL DEFAULT 0.0,
    user_agent TEXT NOT NULL DEFAULT ''
);
CREATE INDEX idx_web_sess_exp ON web_sessions(expires_at);
CREATE INDEX idx_web_sess_user ON web_sessions(user_id);

CREATE TABLE playlist_schedule_batches (
    batch_id TEXT PRIMARY KEY,
    pending_users_json TEXT NOT NULL DEFAULT '[]',
    enqueued_users_json TEXT NOT NULL DEFAULT '[]',
    failed_users_json TEXT NOT NULL DEFAULT '[]',
    started_at REAL NOT NULL DEFAULT 0.0,
    completed_at REAL NOT NULL DEFAULT 0.0
);
```

</details>

---

## 5. Core Algorithms & Workflows

### 5.1 Playlist Rotation (`daily_discovery.py`)
1. **Full Library Scan & Feedback Loop:** loads 100% of the non-missing library in a single deterministic `search3(query="", songCount=500, songOffset=...)` pass (skipping `missing=true` entries; falls back to `getRandomSongs` only if a third-party server returns empty for `query=""`). Aborts deletions if the scan is incomplete. Note: Missing Files purging is left to Navidrome's PID matching / `ND_SCANNER_PURGEMISSING` config; Daily Discovery triggers an incremental `startScan` after feedback moves/deletions, quota evictions, and Web UI file deletions.
   - Starred non-playing tracks move to `Various` and unregister from `managed_files`.
   - Unstarred tracks older than `RETENTION_DAYS` are unlinked only after fingerprint verification.
2. **Logical Quota Enforcement (`enforce_user_quota`):** sums unique `(st_dev, st_ino)` strictly within the managed `discovery_dir` scope and evicts oldest unstarred non-playing files FIFO. External hardlinks do not inflate eviction.
3. **Two-Level Playlist Guard:** `Daily Discovery 1..3` and `LB Weekly ...` are updated only if the Subsonic `id` matches `playlist_state.playlist_id` for that `user_id` **and** `owner` matches the user (empty `owner` denied by default when `SUBSONIC_ALLOW_EMPTY_OWNER=0`).
4. **Exact Integer Ratio Math:** eliminates Python `round()` vs JS `Math.round()` drift and guarantees `rec_count * 100 <= eff_total * max_rec_pct`:
   - `max_rec_count = (eff_total * max_rec_pct) // 100`
   - `min_local_count = eff_total - max_rec_count`
   - `local_count = max(min_local_count, min(eff_total, (eff_total * eff_local + 99) // 100))`
   - `rec_count = eff_total - local_count`
   - When local tracks are scarce, `build_playlist_tracks()` trims excess recommendations against actual `len(existing_ids)`.
5. **Separated Keys & Artist Reservation:**
   - `dedup_norm` (`normalize_dedup_text`) preserves `live`, `remix`, `acoustic`, `demo`, `instrumental` for exact dedup linking.
   - `norm` (`normalize_track`) enforces slot diversity.
   - Pending download/link reservations stay in local `pending_*` maps; only tracks that actually resolve to a Navidrome `song_id` commit to `shared_picked_norms`/`shared_artist_counts`.
6. **Append-Then-Remove `sync_playlist()`:**
   - Appends new `song_ids` in chunks of 50 *after* `old_ids` (never empties the playlist on error or `SIGKILL`).
   - Removes old indices `0..old_len-1` only after all adds succeed.
   - On failure mid-add, verifies `cur_ids[:old_len] == old_ids` and rolls back only the appended tail.
7. **Typed Quality Rejections:** `DownloadResult.reason` distinguishes `not_in_catalog`, `policy_rejected`, `temp_error`, `provider_unavailable`, `auth_error`. `lossless_unavailable` under `policy="no"` returns `policy_rejected` — never triggers the circuit breaker and never enters `blacklist`. Genuine `not_in_catalog` entries expire after `BLACKLIST_TTL_DAYS=30`.
8. **Increase Playlist Uniqueness (`users.pl_enhance_uniqueness`):** when enabled in Control -> Playlists -> Playlist parameters, `_load_other_slots_tracks()` reads the other two `Daily Discovery` slots (plus in-run slots during `--init`). Local tracks prioritize zero-overlap entries (soft fallback to least-used `1 -> 2` only if the library is too small). Recommendations target at least `ceil(rec_target / 2)` strictly unique tracks across all 3 playlists (e.g., 150 at 50/50 -> 75 own / 38 unique recs / 37 flexible; 200 at 25/75 -> 50 own / 75 unique recs / 75 flexible) and enforce `max_per_artist` per playlist, logging `[UNIQUENESS]` stats. `daily_discovery.py --cron` also respects `next_run_at` when `last_run_at == 0`.

### 5.2 MusicBrainz Prefetcher (`mb_prefetch.py`)
Runs under `state/mb_prefetch.lock`, decrypting `lb_token_enc` via `decrypt_user_secret(..., user_id, legacy_username=username)`.
- The 12-hour cycle (`MB_PREFETCH_INTERVAL_HOURS`) resets (`mb_prefetch_last_success_at`) **only** when all users complete cleanly without `GLOBAL_503` or network errors.
- Per-user ListenBrainz errors (HTTP 400–404) log WARN and skip that user without global backoff.

<details>
<summary><b>🔁 <code>mb_prefetch.py</code> State Machine (Mermaid)</b></summary>

```mermaid
stateDiagram-v2
    [*] --> Tick: systemd timer (every 20m)
    Tick --> Lock: flock mb_prefetch.lock
    Lock --> [*]: busy or APP_MODE=downloaders_only
    Lock --> Backoff: acquired
    Backoff --> [*]: retry_after active
    Backoff --> Interval: queue empty
    Interval --> [*]: interval active and not forced/requested
    Interval --> FetchLB: start run
    FetchLB --> QueryMB: collect MBIDs across active users
    QueryMB --> Defer503: GLOBAL_503 -> exponential backoff
    QueryMB --> Save: write mb_cache
    Save --> Reset: full success with no network errors
    Save --> Keep: pending items or transient errors
    Reset --> [*]
    Keep --> [*]
    Defer503 --> [*]
```

</details>

### 5.3 ListenBrainz Warm-Up (`discovery_modules/lb_warmup.py`)
- Accepts pasted text, uploaded `.m3u/.m3u8/.txt/.csv/.json` (<= 5 MB, parse semaphore `2`), and favorites from `navidrome` (`POST /rest/getStarred2`), `yadal`, `yamdl`.
- Enforces max 1 active job per `user_id` (`idx_lb_warmup_one_active`).
- **Atomic cancellation:** re-checks `_is_cancelled(job_id)` immediately before `_submit_lb_batch()`, and final status writes require `WHERE job_id=? AND status='running'` with `rowcount` check.

### 5.4 Providers, Stream Verification & Cancellation
Every downloaded file across all providers passes `verify_audio_file()` (`ffprobe` + 0.25 s `ffmpeg -xerror` under `build_sanitized_media_env()`).
- **TIDAL (`yadal`):** PKCE OAuth via PTY, `yadal_session.enc` (`u3enc:`), decrypted into `/dev/shm` under `RLock` + `flock`. ISRC + title lookup.
- **Yandex Music (`yamdl` / `yamdl_native v1.3.2`):** OAuth Device Flow. `YAMDL_BACKEND="auto"` prefers `yamdl_native.py` (in-memory `encraw` decryption, zero `--token` in `/proc/<pid>/cmdline`, mandatory `ffprobe`, lossless remux/tags/cover via `ffmpeg -c copy`). Temporary media staging uses `.yn_stage_*` under `outdir`. `auto` policy runs scheduled jobs silently and prompts once on manual UI downloads (`awaiting_lossy_confirm` + `resume_from_idx`); `yes` always falls back to max lossy; `no` strictly skips non-lossless. Encrypted HTTP/SOCKS5 proxy stored in `yamdl_proxy.enc`.
- **Apple Music (`gamdl`):** prefers **Option A** (local PC auth + `apple-auth.json` upload <= 512 KB default via `GAMDL_MAX_AUTH_STATE_KB` (max 4 MB, route body limit 1 MB default) via single-use pairing token). Option B uses direct Python API in RAM (2FA prompted in UI, password never stored). Always passes `--no-config --no-database --concurrent-downloads 1` into private `.gamdl_stage_*`. For `isrc:...` (automated runs and manual UI downloads), instead of passing `isrc:` to `gamdl` CLI (which fails with `Media selection requires an interactive terminal` when both songs and music-videos match), `_resolve_isrc_to_song_url()` checks the global `apple_isrc_cache` by `(isrc, storefront)`, on miss calls `AppleMusicApi.get_songs_by_isrc()` (songs only, never `music-videos`), deterministically scores candidates (`playParams`, `hi-res-lossless` > `lossless`, exact `artist`/`title` match, studio albums over compilations/Greatest Hits, earliest `releaseDate`), caches the hit globally (`APPLE_ISRC_CACHE_TTL_DAYS=90`), and passes the direct song URL to `gamdl rip` (invalidating stale `404` cache entries automatically).
- **Deezer (`streamrip`):** runs inside the isolated mini-venv `plugins/streamrip/venv/bin/rip` (shared with Qobuz, Python `< 3.14`, `streamrip>=2.1,<3`). The `arl` cookie (`32..512` chars) is encrypted in `state/users/id_<uid>/deezer_arl.enc` (`u3enc:`) and passed exclusively via an ephemeral `/dev/shm/dd_srip_*/config.toml` with `--no-db` (never exposed in `/proc/<pid>/cmdline`). Pre-flight `verify_arl()` (`deezer.getUserData`) checks `ok_acc` (distinguishing `auth_error` vs `temp_error`) and the account's `lossless` tier (FLAC 16-bit/44.1 kHz vs MP3 fallback). Staging uses `.deezer_stage_*` under `outdir`. Under `lossy_policy="no"`, `ffprobe` strictly checks the downloaded codec against `_LOSSLESS_CODECS`; lossy-only tracks return `policy_rejected` (skipped from `blacklist` and circuit breaker), while verification or empty-output failures return `failed=True`. Public search works without login via `api.deezer.com` (track lookup checks valid ISRCs first).
- **Qobuz (`streamrip`):** shares the same isolated mini-venv `plugins/streamrip/venv/` (`rip` plus a `python` helper running `streamrip.client.QobuzClient`). Auth uses `user_id` (practically, the **`X-App-Id`** request header from `play.qobuz.com` DevTools works because Qobuz API v0.2 validates via `user_auth_token` and returns the real `user.id`; numeric `user.id` from `user/login` also works) + **`user_auth_token`** (`X-User-Auth-Token`) + optional custom `app_id` and `secrets`. Direct email/password login was retired by Qobuz in favor of OAuth + reCAPTCHA, and no open public PKCE `client_id` exists for self-hosted apps. Credentials are encrypted in `state/users/id_<uid>/qobuz_auth.enc` (`u3enc:`) and passed via ephemeral `/dev/shm` `config.toml` (`--no-db`). Staging uses `.qobuz_stage_*`. Max audio quality (`qobuz_quality:<uid>`, default `4`): `4` (Hi-Res FLAC 24-bit/up to 192 kHz), `3` (24-bit/up to 96 kHz), `2` (CD Lossless 16-bit/44.1 kHz), `1` (MP3 320 kbps) — applies to both manual and automated downloads; fallback from Hi-Res down to CD 16/44.1 is automatic without prompting. Lossy policy (`qobuz_lossy_policy:<uid>`, default `auto`): `auto` (scheduled runs download best available without prompting; manual UI downloads pause with `awaiting_lossy_confirm` if `ffprobe` detects lossy MP3 320, unless the user explicitly selected max quality `1`; already-saved lossless tracks in the same job are skipped by exact file-size match on retry to prevent `_1.flac` duplicates), `yes` (allows MP3 320 without prompting), `no` (forces `quality >= 2` and strict lossless codec check, returning `policy_rejected`).
- **yt-dlp (YouTube Music / SoundCloud / Bandcamp / YouTube):** standalone binary at `plugins/ytdlp/yt-dlp` (`0750 root:<SVC_GROUP>`). The `plugins/` directory is not committed to git: `plugins/ytdlp/update_ytdlp.sh` (`root:root 0700`) is generated by `install.sh` only after opting into `yt-dlp`, driven by the weekly `discovery-ytdlp-update.timer` and UI trigger `discovery-ytdlp-update.path`. Updates verify `SHA2-256SUMS` plus optional pinned `ytdlp.gpg` (`SHA2-256SUMS.sig`), smoke-test the new binary as `nobody` (`chmod 0755` on the temp dir), and read the installed version as `$SVC_USER`. Public releases work without login; optional Netscape `cookies.txt` (<= `2 MB`, pre-body route cap `3 MB`) are merged under per-user `flock` (`.ytdlp_cookies.lock`) into separate encrypted vaults (`ytdlp_cookies_bandcamp.enc`, `ytdlp_cookies_soundcloud.enc`, `ytdlp_cookies_youtube.enc`; legacy `ytdlp_cookies.enc` migrates safely without data loss), decrypting only the target service's cookies into `/dev/shm`. Optional per-user HTTP/HTTPS/SOCKS5/SOCKS5h proxy (`ytdlp_proxy.enc`, governed by the same admin SSRF policy as `yamdl`): Bandcamp search uses `curl` when proxied (fail-closed if `curl` is missing), checks redirects manually (max 3 hops, blocking non-Bandcamp and private IPs), runs `html.unescape` on titles, and validates `*.bandcamp.com` strictly; `ytmusicapi` passes proxies via `requests.Session` (or falls back to `yt-dlp --proxy`). Auto-detects JS runtime (`deno` or `node >= 20`), passes `--ignore-config --no-exec` and `--` before the URL, retries YouTube HTTP 403 across 3 client profiles, and enforces global limits (`max_video_mb`, `max_audio_mb`, `max_playlist_items`). Modes: `audio` (`download_track` rejects unmatched searches as `not_in_catalog` instead of blindly picking `hits[0]`), `video_separate` (separate streams, 0% transcode; single videos download directly, playlists pack into ZIP with `merge_instructions.txt`), and `video_remux` (`-c copy` into MKV/MP4). Staging uses `.ytdlp_stage_*` / `.ytdlp_track_*`.
- **Cancellation & Job File Deletion:** `SIGTERM` to process group (`killpg`), 2.5 s grace period, then `SIGKILL`. Cancel checks full `count_job_files(job_id) > 0` (covering resumed attempts). Deletion uses parent `dir_fd` (`O_DIRECTORY|O_NOFOLLOW`) + `os.unlink(..., dir_fd=p_fd)` verifying `(dev_id, inode, size_bytes, mtime_ns, sha256_prefix)`. Conflicted/error rows stay in `job_files` and API/UI report `{deleted, missing, conflict, io_error, skipped}`.

### 5.5 Multipart ZIP Archives
- Packed with `ZIP_STORED` into parts <= `ZIP_PART_MAX_MB` (1800 MB), **except** single-track/single-video downloads across all providers (when `_is_single_item_url()` matches and 1 media file is produced, or `target="direct"` for `video_separate`), which are streamed directly as `.flac`/`.m4a`/`.mp3`/`.opus`/`.mkv`/`.mp4` without `.zip` wrapping. Albums, playlists, and multi-track sets always use multipart ZIP.
- Enforces `zip_max_job_mb`, `zip_max_files_per_job`, `zip_total_budget_mb`, and `zip_min_free_mb` (disk reserve also enforced on direct downloads) pre-start, via 3 s watchdog thread, and per file.
- `POST /api/tidal/zip/{job_id}/prepare-cookie?part=N` mints a **fresh** single-download ticket inside an `HttpOnly; SameSite=Strict` cookie scoped to `{prefix}/api/tidal/zip/{job_id}` (`Secure` on HTTPS). Raw `download_ticket` is omitted from JSON (UI uses `has_zip`).
- Parallel downloads of the same part are rejected (`in_flight`, `HTTP 409`). On completion (`sent == file_size`), `ticket` is cleared and part TTL drops to 120 s.
- `_verify_zip_job_grant` fails closed if `grant_user_id` is empty or `grant_auth_version` is missing.
- `GET /api/tidal/status/{job_id}` is strictly read-only and evaluates **all** entries in `parts`.

---

## 6. Security Mechanisms: Rationale & Implementation

<details>
<summary><b>🛡️ Security Hardening Summary (v3.0.0)</b></summary>

| Risk (Why It Matters) | Implementation in `v3.0.0` |
|---|---|
| Deleting and recreating a Navidrome username linked a new user to the prior row | Immutable UUIDv4 `user_id` PK everywhere, `(nd_instance_key, nd_external_id)` binding, `403` on conflict, keepalive fallback denied on bound rows |
| Access revocation & background jobs drifted; `SSO_AUTO_ALLOW=1` re-enabled blocked users | `auth_version` bumps on role/SSO/password changes; `sso_explicitly_blocked=1`; JWT `exp` cache clamp; worker `_verify_job_grant()`; cancels queued `weekly_sync` |
| `full` logout bumped `auth_version` from unverified JWT `sub`; client `exp` bloated `revoked_tokens` | `auth_logout` mutates account state only after Navidrome verification; `REVOKED_TOKEN_MAX_DAYS=7` cap |
| Apple pairing token checked after multipart upload parsing (up to 18 MB) | `reserve_pairing_token()` atomically reserves token in `prefix_middleware` *before* multipart parsing; re-checks `auth_version` under write lock |
| `GET /api/logs` leaked other users' `task`/`lock_holder`/`queue_len` & dropped `LOG_FORMAT=json` | Anonymized metadata for non-admins; structured JSON line parsing in `read_log_tail()` |
| Disabling all downloaders coerced back to all 3 providers | Client sends `"none"`, server accepts `Form(None)` and uses `is not None` in `/api/config` |
| Profile save returned `400` after partially committing fields | `_check_activation_preconditions()` runs *before* `update_user_profile()`; `local_pct=100` skips LB/downloader requirement |
| `must_change=1` lacked a dedicated UI flow | `checkAuthAndBoot()` locks the UI to the password form without calling other endpoints |
| Early `400/401/429` & `500` missed CSP; Swagger enabled by default | Outer `_StrictBodyLimitASGI` attaches security headers to all responses; `ENABLE_OPENAPI_DOCS=0` default |
| Subsonic credentials appeared in URL query strings; Navidrome scan errors swallowed | All Subsonic calls use `POST` form body; separate `nd_scan_failed` tracking |
| Replayable/parallel ZIP tickets; cookie path mismatch on logout; JSON ticket leak | `in_flight` lock, clear `ticket` on complete, `has_zip`, exact cookie path delete, fail-closed grant |
| `GET /api/tidal/status` deleted the entire ZIP dir when part 1 expired | Strictly read-only `GET`, evaluates all `parts` |
| `managed_files` deletion trusted path only | Full `(dev_id, inode, mtime_ns, sha256_prefix, symlink_target, generation, identity_status)` check; `MANAGED_ALLOW_LEGACY_UNVERIFIED=0` |
| `delete_job_files` dropped skipped rows; cancel after resume missed prior files | `dir_fd` + `O_NOFOLLOW`, keeps `conflict`/`io_error` rows, checks `count_job_files(job_id)`, displays stats in UI |
| Partial `sync_playlist` failure left playlist truncated | Append-then-remove with exact tail rollback |
| `round()` vs `Math.round()` exceeded `max_rec_pct` | Exact integer math `(N * max_rec_pct) // 100` and `(N * own_pct + 99) // 100` + final length trim |
| Artist slots committed before indexing; mixed dedup/diversity keys | Split `dedup_norm`/`norm`; commit to `shared_*` only for resolved `song_id`s |
| LB warm-up cancel overwritten by `done` | Re-check cancel pre-batch + `UPDATE ... WHERE job_id=? AND status='running'` |
| Strict lossless rejection permanently entered `blacklist` | Typed `DownloadResult.reason="policy_rejected"` skips `blacklist`; `BLACKLIST_TTL_DAYS=30` |
| "RAM only" claim mismatched default `DD_REQUIRE_SHM=0` & disk staging | Accurate EN/RU `privacy_notice`, `README.md`, `SECURITY.md`, and docs |
| Missing/empty `.master.key` silently generated a new key | Existing-state check + `MasterKeyMissingError` + `master_key_check` sentinel |
| `restore` wiped `$APP_DIR` before checks & started service on failed `pip` | External `STATE_DIR/users` backup, `manifest.json`, pre-wipe file/space/key checks, `pip check` before start |
| `sudo -u` OCC fails under `NoNewPrivileges=true`; external disks unchecked | `NoNewPrivs` detection, OCC warnings, `music_root` writability check in diagnostics |

</details>

- **Key Hierarchy (`v3.0.0`):** `state/.master.key` (`0600`) → `HKDF-SHA256(salt=b"uid:<user_id>", info=b"daily-discovery-user-key-v1")` → `u3enc:` and `state/users/id_<user_id>/*.enc` (`0600`).
- **`/dev/shm` vs Disk Boundaries:** session files decrypt to `0700`/`0600` directories in `/dev/shm`. With default `DD_REQUIRE_SHM=0`, unavailability of `/dev/shm` falls back to disk temp with a WARN log; `DD_REQUIRE_SHM=1` fails closed. Downloaded audio temporarily stages in `.yn_stage_*` / `.yadal_stage_*` / `.gamdl_stage_*` under `outdir`.
- **Sanitized Subprocesses:** `build_sanitized_subprocess_env()` strips `ND_TOKEN`, `ND_SALT`, `LISTENBRAINZ_TOKEN`, and `.env` exports; `build_sanitized_media_env()` strips proxies too for `ffmpeg`/`ffprobe`.
- **Trusted OCC Commands:** `resolve_occ_cmd()` ignores legacy `user_storage.nc_occ_cmd` and uses only admin-configured global/preset commands validated by Nextcloud root markers (`console.php`, `version.php`, `core/`, `config/config.php`) outside temp/app directories (works for any install path such as `/mnt/hdd/.../nextcloud/occ`).
- **Systemd Sandboxing:** `ProtectSystem=strict`, `ProtectHome=true`, `PrivateTmp=true`, `PrivateDevices=true`, `ProtectKernelTunables=true`, `ProtectKernelModules=true`, `ProtectControlGroups=true`, `RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX`, `LockPersonality=true`, `NoNewPrivileges=true`, `CapabilityBoundingSet=`, `UMask=0027`, explicit `ReadWritePaths=`.
- **Strict CSP & Cookie Sessions Frontend:** `default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'`. Zero inline handlers, zero `innerHTML`. Browser sessions use `HttpOnly; SameSite=Strict` cookies (`dd_session`) + `X-CSRF-Token` (`dd_csrf`); deploying on a dedicated origin/subdomain is still recommended for internet exposure.
- **Readable & Isolated Logs (`logger.py` + `web_panel.py`):** `log_msg()` maintains a lightweight RO SQLite user map (`_USER_MAP_CACHE`, 10s TTL) and formats `[user:<username> (<uid[:8]>)]` (plus separate `"user"` & `"user_id"` fields in JSON) so admins see real usernames even on `[DL_RAW]` lines. `read_log_tail()` matches `(username_filter, user_id_filter)` across new, raw UUID, legacy, and JSON lines.
- **Split Task History Auto-Cleanup (`cleanup_old_jobs()`):** terminal statuses are split into `OK_TERMINAL_JOB_STATUSES` (`done`, `downloaded`, `done_no_tracks`, `skipped_busy`, `skipped_lock_busy`, default `30` days) and `ERR_TERMINAL_JOB_STATUSES` (`error`, `partial_error`, `done_partial_error`, `done_scan_failed`, `cancelled`, `expired`, `interrupted`, default `60` days); non-terminal `awaiting_lossy_confirm` expires after `AWAITING_CONFIRM_TTL_HOURS` (`24` h), both minimum `10` days. Pruned every 60s in `dd-worker` (music files on disk are never touched).

---

## 7. User-Web Interaction & Frontend Architecture

The frontend (`index.html`, `static/app.js`, `static/styles.css`) ships 5 responsive themes (**Retro XP**, **Material Light**, **Material Dark**, **Metro Light**, **Y2K / Aero**) persisted per user in `users.ui_theme`.
- All interactions use delegated DOM listeners (`data-action`, `data-tab`, `data-change`, `data-win-focus`).
- **Adaptive Polling & Manual Logs:** Execution logs refresh once at login and manually via button by default (`#autoRefresh` is unchecked by default and auto-disables after 30 minutes). `/api/jobs` uses `count_job_files_bulk()`, omits ZIP cleanup on read, and polls adaptively (`5s` when tasks are active, `69s` when idle), pausing automatically when `document.hidden` is true. `/api/logs` uses a 1.5 s in-memory tail cache (`_LOG_TAIL_CACHE`) and converts UTC timestamps to the browser's local timezone.
- **Hardcoded Header Subtitle:** displays `Navidrome • ListenBrainz • yadal / yamdl / gamdl / ytdlp / deezer / qobuz` (no dynamic overwrite).
- Downloader priority uses up to 6 dynamic ranked dropdowns matching installed modules with deduplication and `Disabled` (all disabled sends `provider_priority="none"` → `[]`, **W07**).
- Playlist parameters include **Increase playlist uniqueness** (`#pl-enhance-uniq`) with live breakdown readout; `#btn-activate-svc` unlocks automatically when `rec_count === 0` (`100%` own library); clearing admin `pl_*` overrides sends `"default"`. Static UI never modifies `localStorage["token"]` (owned by Navidrome on the shared origin).
- The integrated documentation viewer (`#docs-modal`) renders Markdown safely via DOM APIs (`createElement`/`textContent`) with a Back history stack across `README.md`, `SECURITY.md`, `docs/DOCUMENTATION_*.md`, and licenses.
- **In-UI Toast Notifications & Persistent Card Dismissal:** all browser `alert()` popups are replaced by `#dd-toast-container` / `showToast()` (`ok`, `info`, `warn`, `err`, max 4 toasts, hover-to-pause auto-dismiss, themed across all 5 themes and mobile). Clicking `✕` on a task card (including LB Warm-Up) persists dismissal in `localStorage` (`dd_dismissed_jobs`, capped at 200 IDs) without deleting DB records.
- **Admin «Jobs» Tab (`tab-admin-jobs`) & Auto-Cleanup Controls:** displays all-user tasks (`User — Horizontally Scrollable Task — Status — Stop — Delete`), filters by User, Job Type (`discovery_run`, `weekly_sync`, `provider_download`, `nextcloud_scan`, `lb_warmup`), and Status, Sort selector, `(?)` safety tooltip, and an Enter/Escape-aware in-UI confirmation modal (`#dd-confirm-modal`). The Admin tab adds Task History Auto-Cleanup (`ok_days` / `err_days`, min 10 days) with `(?)` tooltip.

---

## 8. Complete Environment Variables Reference (`.env`)

<details>
<summary><b>⚙️ Open Full <code>.env</code> Table</b></summary>

| Variable | Default | Purpose |
|---|---|---|
| `APP_MODE` | `full` | `full` or `downloaders_only` |
| `SVC_USER` | `navidrome` | Unprivileged service user (e.g. `www-data`) |
| `LOCAL_SESSION_TTL_HOURS` | `168` | Local session TTL (standalone mode) |
| `LOCAL_SCRYPT_N` | `32768` | `scrypt` cost parameter (`16384..262144`) |
| `UI_LANG` | `en` | Default UI & log language (`en`/`ru`) |
| `STATE_DIR` | `/opt/daily_discovery/state` | Root for DB, key, and `users/id_<uid>/` |
| `DB_FILE` | `$STATE_DIR/daily_discovery.db` | SQLite DB path |
| `DD_MASTER_KEY_FILE` | `$STATE_DIR/.master.key` | Fernet master key path (`0600`) |
| `DD_REQUIRE_SHM` | `0` | `1` forbids disk temp fallback if `/dev/shm` unavailable |
| `MANAGED_ALLOW_LEGACY_UNVERIFIED` | `0` | `0` skips auto-deletion of legacy v2 `managed_files` lacking fingerprints; `1` allows |
| `LOGS_DIR` / `LOG_FILE` | `.../logs/daily_discovery.log` | Log directory & main log file |
| `LOG_FORMAT` | `text` | `text` or `json` (supported by `read_log_tail`) |
| `STATE_LOCK` | `$STATE_DIR/daily_discovery.lock` | Rotator `flock` file |
| `MB_PREFETCH_LOCK` | `$STATE_DIR/mb_prefetch.lock` | Prefetcher `flock` file |
| `DD_MAINT_LOCK` | `/var/lock/daily_discovery_maint.lock` | Exclusive maintenance lock |
| `ENABLE_OPENAPI_DOCS` | `0` | `1` exposes `/docs`, `/redoc`, `/openapi.json` |
| `AUTH_CACHE_TTL_SEC` | `15` | Positive JWT cache TTL (clamped to JWT `exp`) |
| `REVOKED_TOKEN_MAX_DAYS` | `7` | Max lifetime for revoked JWT hashes in `revoked_tokens` |
| `BLACKLIST_TTL_DAYS` | `30` | Negative cache TTL in `blacklist` |
| `APPLE_ISRC_CACHE_TTL_DAYS` | `90` | Global `apple_isrc_cache` TTL in days (`0` = permanent) |
| `NAVIDROME_URL` | `http://127.0.0.1:4533` | Internal Navidrome URL |
| `NAVIDROME_DB_PATH` | `""` | Optional RO `navidrome.db` path (library hints & migration ID lookup) |
| `NAVIDROME_PUBLIC_URL` | `""` | Optional public shortcut URL override |
| `SUBSONIC_ALLOW_EMPTY_OWNER` | `0` | `0` denies playlists with empty `owner` |
| `NOW_PLAYING_MAX_MINUTES` | `15` | Active playback protection window |
| `SCAN_WAIT_SEC` | `10` | Delay after Navidrome `startScan` |
| `SSO_AUTO_ALLOW` | `0` | `1` auto-admits new Navidrome users (unless `sso_explicitly_blocked=1`) |
| `DEFAULT_USER_QUOTA_GB` | `5.0` | Default `DailyDiscovery` quota (`0` = unlimited) |
| `TOTAL_TRACKS` / `MAX_PER_ARTIST` | `150` / `3` | Default playlist sizing |
| `RETENTION_DAYS` | `30` | Unstarred track retention period |
| `DEDUP_CROSS_USER` | `0` | `0` restricts dedup strictly to user's `user_id` AND `music_root`; `1` allows cross-user library reuse |
| `DEDUP_CROSS_USER_MODE` | `copy` | Cross-user linking mode: `copy`, `hardlink`, or `reflink` (CoW `FICLONE`) |
| `YAMDL_ALLOW_PRIVATE_PROXY` | `0` | `0` blocks private/loopback/link-local proxy targets (SSRF guard); `1` allows |
| `WEB_SESSION_TTL_HOURS` | `168` | Server-side `HttpOnly` web session TTL in full mode (hours) |
| `REVOKED_VERIFIED_TOKEN_MAX_DAYS` | `365` | Maximum revocation retention period for verified Navidrome JWT tokens |
| `CRON_SLEEP_MAX_SEC` | `129600` | Max random cron jitter (36 h) |
| `LISTENBRAINZ_LIMIT` | `150` | CF recommendations fetched per query |
| `MB_PREFETCH_INTERVAL_HOURS` | `12` | Full prefetch cycle interval (`1..168`) |
| `MB_PREFETCH_BATCH_SIZE` / `SLEEP_SEC` | `25` / `1.6` | MusicBrainz batch size & delay |
| `MB_RETRY_DELAY_MINUTES` | `15` | Base backoff after MusicBrainz `503` |
| `WEB_PORT` | `8765` | Local FastAPI port |
| `MAX_QUEUE_TOTAL` / `PER_USER` | `50` / `10` | Queue caps |
| `MAX_AWAITING_CONFIRM_PER_USER` | `5` | Cap on `awaiting_lossy_confirm` jobs |
| `AWAITING_CONFIRM_TTL_HOURS` | `24` | Expiry TTL for lossy confirmation prompts |
| `JOBS_RETENTION_HOURS` / `MAX_HISTORY` | `168` / `500` | `MAX_HISTORY` caps rows; `JOBS_RETENTION_HOURS` applies only if passed explicitly (worker uses DB `30`d OK / `60`d ERR, min `10`d) |
| `ZIP_PART_MAX_MB` / `ZIP_MAX_JOB_MB` | `1800` / `5000` | Per-part and per-job ZIP limits |
| `ZIP_MAX_FILES_PER_JOB` | `500` | Max files per ZIP job |
| `ZIP_TOTAL_BUDGET_MB` / `MIN_FREE_MB` | `10240` / `1024` | Global ZIP budget & disk reserve |
| `ZIP_ALLOW_QUERY_TICKET` | `0` | `0` disables legacy `?ticket=` query param |
| `YAMDL_BACKEND` | `auto` | `auto`, `native`, or `cli` |
| `YAMDL_NATIVE_PLUGIN` | `.../plugins/yamdl-native/yamdl_native.py` | Path to `yamdl_native` plugin |
| `YAMDL_DELAY_MIN_SEC` / `MAX_SEC` | `2.5` / `7.0` | Inter-track pause for Yandex Music |
| `YAMDL_BATCH_SIZE` / `PAUSE_MIN..MAX` | `15` / `25..55` | Batch size & batch pause for Yandex Music |
| `GAMDL_MAX_AUTH_STATE_KB` | `512` | Max `apple-auth.json` upload/state size in KB (`64..4096`) |
| `GAMDL_CONCURRENT_DOWNLOADS` | `1` | Concurrency cap for `gamdl` |
| `GAMDL_DELAY_MIN_SEC` / `MAX_SEC` | `2.0` / `6.0` | Inter-track pause for Apple Music |
| `YTDLP_BIN` | `.../plugins/ytdlp/yt-dlp` | Standalone yt-dlp binary path |
| `YTDLP_MAX_VIDEO_MB` / `AUDIO_MB` | `2000` / `200` | Global max video / audio size limits |
| `YTDLP_MAX_PLAYLIST_ITEMS` | `50` | Max playlist items per yt-dlp job |
| `DEEZER_RIP_BIN` | `.../plugins/streamrip/venv/bin/rip` | streamrip binary path in mini-venv |
| `DEEZER_TIMEOUT_SEC` / `URL_TIMEOUT_SEC` | `180` / `1800` | Deezer track and collection timeouts |
| `QOBUZ_TIMEOUT_SEC` / `URL_TIMEOUT_SEC` | `180` / `1800` | Qobuz track and collection timeouts |
| `APP_VERSION` | `""` | Optional version label override when `version.txt` / git unavailable |
| `MAX_DOWNLOADS_PER_RUN` / `YADAL_MAX_FAILURES` | `20` / `3` | Download cap & circuit breaker threshold |

</details>

---

## 9. Complete REST API Reference

Browser authentication uses opaque server-side `HttpOnly; SameSite=Strict` cookies (`dd_session`) plus `X-CSRF-Token` on mutating requests. Non-browser API/CLI clients may use `Authorization: Bearer <token>` or `X-ND-Token`.

<details>
<summary><b>🔌 Open Full REST API Table</b></summary>

| Endpoint | Method | Access | Behavior in `v3.0.0` |
|---|---|---|---|
| `/` | `GET` | Public | `index.html` |
| `/static/{path}` | `GET` | Public | Static assets (`app.js`, `styles.css`, `footer_link.js`, `favicon.svg`) |
| `/api/auth/login` | `POST` | Public | Rate-limited login; binds `(nd_instance_key, nd_external_id)` |
| `/api/auth/logout` | `POST` | Authed | deletes `web_sessions`, revokes verified ND token up to `exp` (cap 365d), clears `dd_session`/`dd_csrf`/`dd_zip_*` cookies (plus `Clear-Site-Data` if `DD_CLEAR_SITE_DATA=1`) |
| `/api/admin/user/bind-nd-id` | `POST` | Admin | Explicitly binds an unbound user profile to `(nd_instance_key, nd_external_id)` |
| `/api/admin/dedup-settings` | `POST` | Admin | Updates cross-user deduplication & space-saving settings (`copy`, `hardlink`, `reflink`) |
| `/api/admin/dedup-settings/probe` | `POST` | Admin | Forces re-checking of `FICLONE` reflink support across confirmed music mounts |
| `/api/admin/proxy-policy` | `POST` | Admin | Enables or disables private/loopback/LAN proxy URLs for Yandex Music (default disabled) |
| `/api/auth/me` | `GET` | Authed | `{ok, username, is_admin, app_mode, app_version, must_change}` |
| `/api/auth/change-password` | `POST` | User (Standalone) | Password update + revokes old sessions + issues fresh token |
| `/api/config` | `GET` | Authed | Config, quotas, provider states, `provider_priority` (preserves `[]`), `playlist_params`, `playlist_schedule` |
| `/api/settings/{lang,theme}` | `POST` | Authed | Saves UI lang/theme in SQLite |
| `/api/navidrome/reauth` | `POST` | User (`full`) | Regenerates Subsonic token+salt (`POST /rest/ping.view`) |
| `/api/docs/readme` / `/api/docs/file` | `GET` | Authed | Serves allowlisted local docs for `#docs-modal` |
| `/api/user/listenbrainz/verify` | `POST` | User (`full`) | Validates saved ListenBrainz token via `/1/validate-token` and checks `user_name` match |
| `/api/user/profile` | `POST` | Authed | `Form(None)`/`"none"`; validates activation *before* DB commit |
| `/api/user/playlist-settings` | `POST` | User (`full`) | Saves playlist params (`total_tracks`, `max_per_artist`, `local_pct`, `enhance_uniqueness`) with exact integer math |
| `/api/user/activate` / `deactivate` | `POST` | User (`full`) | Sets up folders (1775) / pauses rotations (cancels queued `discovery_run` & `weekly_sync`) |
| `/api/user/storage/{progress,confirm}` | `GET/POST` | Admin | Configures 1775 folders with progress & `ReadWritePaths=` hints |
| `/api/rebuild` | `POST` | User (`full`) | Enqueues `discovery_run` (`init`, `dry_run`, `no_download`) |
| `/api/weekly/sync` | `POST` | User (`full`) | Triggers `--weekly-only` |
| `/api/providers/{p}/search` | `GET` | Authed | Single-service search (`yadal`/`yamdl`/`gamdl`/`deezer`/`qobuz`/`ytdlp`, 30/min) |
| `/api/tidal/download` | `POST` | Authed | Enqueues `provider_download` (with `grant_user_id`/`grant_auth_version`) |
| `/api/tidal/status/{job_id}` | `GET` | Authed | strictly read-only, evaluates all `parts`, omits raw `download_ticket` |
| `/api/tidal/zip/{job_id}/prepare-cookie` | `POST` | Authed | mints fresh `ticket` in path-scoped `HttpOnly; SameSite=Strict` cookie |
| `/api/tidal/zip/{job_id}` | `GET` | Cookie | single-flight (`in_flight`), clears `ticket` on completion |
| `/api/tidal/zip/{job_id}` | `DELETE` | Authed | Deletes part or entire archive |
| `/api/jobs` | `GET` | Authed | Unified task list (`has_zip`, no raw `download_ticket`) |
| `/api/jobs/{id}/confirm-lossy` | `POST` | Authed | Resumes at `resume_from_idx` with `allow_lossy=True` |
| `/api/jobs/{id}/cancel` | `POST` | Authed | Cooperative cancel (`delete_files=0|1`, `remove=0|1`) |
| `/api/jobs/{id}/files/delete` | `POST` | Authed | `dir_fd` + `O_NOFOLLOW`, returns `{deleted, missing, conflict, io_error, skipped}` |
| `/api/providers/yadal/auth/{start,input,status}` | `POST/GET` | Authed | PKCE OAuth (PTY) |
| `/api/providers/yamdl/auth/{start,status}` | `POST/GET` | Authed | Yandex Device Flow OAuth |
| `/api/providers/yamdl/proxy` | `GET/POST` | Authed | Encrypted per-user proxy |
| `/api/providers/yamdl/lossy-policy` | `POST` | Authed | Quality policy (`auto`/`yes`/`no`) |
| `/api/providers/gamdl/auth/session/{start,submit,cancel,status}` | `POST/GET` | Authed | Direct Apple Music API login in RAM |
| `/api/providers/gamdl/auth/pair/start` | `POST` | Authed | Generates single-use pairing command (10 min) |
| `/api/providers/gamdl/auth/import` | `POST` | Token/Session | token reserved before multipart parsing |
| `/api/providers/gamdl/auth/verify` | `POST` | Authed | Verifies saved session & subscription |
| `/api/providers/deezer/auth` | `POST/DELETE` | Authed | Save, verify, or clear Deezer ARL cookie |
| `/api/providers/deezer/auth/verify` | `POST` | Authed | Verifies saved Deezer ARL session |
| `/api/providers/deezer/lossy-policy` | `POST` | Authed | Quality fallback policy (`yes`/`no`) |
| `/api/providers/qobuz/auth` | `POST/DELETE` | Authed | Save, verify, or clear Qobuz `user_id` + `user_auth_token` (+ optional `app_id`/`secrets`) |
| `/api/providers/qobuz/auth/verify` | `POST` | Authed | Verify saved Qobuz credentials (rate-limited) |
| `/api/providers/qobuz/settings` | `POST` | Authed | Save Qobuz max quality (`4..1`) and lossy policy (`auto`/`yes`/`no`) |
| `/api/providers/ytdlp/cookies` | `POST/DELETE` | Authed | Upload or clear cookies.txt (`auto`/`bandcamp`/`soundcloud`/`youtube`) |
| `/api/providers/ytdlp/proxy` | `GET/POST` | Authed | Encrypted per-user proxy with SSRF check |
| `/api/admin/ytdlp/status` | `GET` | Admin | Updater status, SHA-256, GPG, JS runtime, limits |
| `/api/admin/ytdlp/update` | `POST` | Admin | Safely requests update via systemd.path trigger |
| `/api/admin/ytdlp/limits` | `POST` | Admin | Configures global video/audio/playlist limits |
| `/api/lb/warmup/{start,upload,jobs}` | `POST/GET` | User (`full`) | History warm-up (text, file <= 5 MB, list) |
| `/api/lb/warmup/favorites/{src}[/start]` | `GET/POST` | User (`full`) | Preview/import favorites (`navidrome`/`yadal`/`yamdl`) |
| `/api/lb/warmup/jobs/{id}/cancel` | `POST` | User (`full`) | Atomic warm-up cancel |
| `/api/logs` | `GET` | Authed | isolates foreign metadata + filters JSON logs |
| `/api/nextcloud/scan` | `POST` | Authed | Async `occ files:scan` |
| `/api/admin/{overview,user,local-users,prefetch,prefetch/run,playlist-limits,playlist-schedule,zip-limits,jobs-retention,nextcloud/global}` | `GET/POST/DELETE` | Admin | Server management, limits, task retention (`>= 10`d), trusted OCC presets (with runtime OCC warnings) |
| `/api/admin/jobs` | `GET` | Admin | Read-only all-user tasks (`jobs_queue` + `lb_warmup_jobs`) with server-computed `can_stop`/`can_delete` & `conflict_files_count` |
| `/api/admin/jobs/{job_id}` | `DELETE` | Admin | Safely deletes a terminal task record from DB (`409` on active/live ZIP; preserves conflicted `job_files` and never deletes music) |
| `/api/debug/{toggle,diagnostics}` | `POST/GET` | Admin | Debug toggle & diagnostics (`NoNewPrivs`, `sudo` OCC, `music_root` writable, `Apple ISRC cache entries`) |

</details>

---

## 10. Operations, Migration, Backups & Diagnostics

- **Key `install.sh` commands:**
  - `sudo bash install.sh --check` — verifies systemd, timer, cron, SQLite, binaries, port, `reflink_probe`, and `yamdl_native.get_capabilities()`.
  - `sudo bash install.sh --dry-run` — simulates rotation without modifying disk.
  - `sudo bash install.sh --update` — updates from `main` HEAD under `DD_MAINT_LOCK`, encrypted backup (fails closed without TTY unless `--allow-plaintext-backup` or `BACKUP_ENC_PASS_FILE`), interactive `v2 → v3` migration gate.
  - `sudo bash install.sh --update --activate-navidrome` — switches `downloaders_only` to `full`.
  - `sudo bash install.sh --restore` — pre-wipe validation of required files, disk space, SQLite integrity, and master key decryption; restores external `STATE_DIR/users`; runs `pip check` *before* starting `discovery-web.service`. *Note: temporary ZIP archives are intentionally excluded from backups.*
  - `sudo bash install.sh --reset-admin-password`, `--renew-session` (alias `--reniew-session`), `--lang <en|ru>`, `--remove`. **Note:** changing `NAVIDROME_URL` changes `nd_instance_key` and requires explicit admin re-binding for bound users.
- **Manual `v2 → v3` check/migration:**
  - `sudo -u www-data /opt/daily_discovery/venv/bin/python -m discovery_modules.migrate_v3 --check`
  - `sudo -u www-data /opt/daily_discovery/venv/bin/python -m discovery_modules.migrate_v3 --dry-run`
  - `sudo -u www-data /opt/daily_discovery/venv/bin/python -m discovery_modules.migrate_v3 --migrate`
- **GitHub Actions CI:** `release.yml` (syntax check + `SHA256SUMS`), `security-audit.yml` (weekly `pip-audit`), `yadal-debian.yml` (immutable auto-incremented `-rN` tags without `--clobber`).
- **Additional Hardening & Fixes:** `admin_update_user()` only calls `confirm_and_setup_user_storage()` when paths changed, `dirs_confirmed=0`, or `force_setup_storage=1`; `install.sh` collects all distinct `user_storage.music_root` entries into systemd `ReadWritePaths=`; `plugins/ytdlp/update_ytdlp.sh` is generated on host at install time (`root:root 0700`); `local_auth.py:migrate_user_identity()` migrates all `*.enc` files and per-user settings; `ytdlp.py` fixes legacy cookie migration recursion with `flock`, enforces proxy + safe redirects in Bandcamp search, and packs `video_separate` playlists into ZIP with `merge_instructions.txt`; `daily_discovery.py` continues 100% local rotation (`rec_count==0`) even with a broken LB token; `deezer.py` and `qobuz.py` check `verify` results and real `ffprobe` codecs for strict lossless enforcement.
