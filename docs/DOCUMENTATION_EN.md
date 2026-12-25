# Daily Discovery for Navidrome — Technical Architecture & Engineering Documentation

> **🤖 Engineering & System Disclaimer:** This project was originally designed with AI assistance and subsequently audited, hardened, refined, and verified in production Linux environments by human systems engineers. Backups are strongly encouraged (`--restore` with optional AES-256-CBC passphrase encryption is built into `install.sh`).

> **⚖️ Legal Notice regarding Third-Party Services & DRM:**  
> Daily Discovery is **NOT** a DRM circumvention tool, protection bypass utility, or Terms-of-Service violator. It is a self-hosted media orchestration hub for Navidrome with optional pluggable adapters for external utilities (`yadal`, `yamdl`, `gamdl`, and optional `yamdl_native` plugin). No DRM keys (`.wvd`/`.prd`), copyrighted audio content, or hardcoded client tokens are distributed with this software. Using third-party downloader adapters **may violate** the Terms of Service of TIDAL, Yandex Music, or Apple Music, potentially causing account restrictions. **Where possible**, use secondary accounts. See [SECURITY.md](../SECURITY.md).

---

## 1. Architectural Overview & Component Interaction

Daily Discovery orchestrates local Subsonic/Navidrome libraries, ListenBrainz collaborative filtering (CF), MusicBrainz recording metadata, and pluggable external media providers.

```mermaid
flowchart TB
    subgraph ClientLayer ["Client & Network Layer"]
        Browser["Desktop / Mobile Browser"]
        Proxy["Nginx Reverse Proxy / SSL Termination / Rate Limits"]
    end

    subgraph ServiceLayer ["Application Runtime (/opt/daily_discovery)"]
        FastAPI["FastAPI Web Portal / web_panel.py :8765"]
        WorkerThread["Background Task Worker / dd-worker"]
        WarmupThread["ListenBrainz Warm-Up Thread / dd-lb-warmup"]
        PrefetchUnit["Systemd Service & Timer / discovery-mb-prefetch"]
        CronUnit["Systemd Timer or Cron / daily_discovery.py --cron"]
    end

    subgraph StorageLayer ["Persistence & Execution Enclaves"]
        SQLite[("SQLite WAL Database / daily_discovery.db")]
        RAMFS["Ephemeral Encrypted Enclave / /dev/shm (0700)"]
        MusicStorage["Music Library Storage / Sticky Bit (1775)"]
    end

    subgraph ExternalServices ["External Integrations"]
        Navidrome["Navidrome Server / Subsonic REST API"]
        ListenBrainz["ListenBrainz API / CF & submit-listens"]
        MusicBrainz["MusicBrainz Web Service / WS2"]
        Nextcloud["Nextcloud Instance / occ files:scan"]
        Downloaders["CLI Adapters / yadal, yamdl, gamdl, yamdl_native"]
    end

    Browser -->|"HTTPS / Strict CSP"| Proxy
    Proxy -->|"HTTP (127.0.0.1:8765)"| FastAPI
    FastAPI -->|"SSO / Subsonic Ping"| Navidrome
    FastAPI -->|"Enqueue Jobs / App State"| SQLite
    FastAPI -->|"Wake Worker"| WorkerThread
    FastAPI -->|"Wake Warm-Up"| WarmupThread
    
    WorkerThread -->|"Consume Jobs"| SQLite
    WorkerThread -->|"Execute Rotations"| CronUnit
    CronUnit -->|"daily_discovery.py"| Navidrome
    CronUnit -->|"Link / Evict Files"| MusicStorage
    PrefetchUnit -->|"mb_prefetch.py (mb_prefetch.lock)"| ListenBrainz
    PrefetchUnit -->|"mb_prefetch.py"| MusicBrainz
    PrefetchUnit -->|"Write Metadata"| SQLite
    
    WorkerThread -->|"Paced Downloads"| Downloaders
    Downloaders -->|"Decrypt Session"| RAMFS
    RAMFS -.->|"HKDF-SHA256 Encrypted"| SQLite
    WorkerThread -->|"Trigger OCC Scan"| Nextcloud
    WarmupThread -->|"Submit Listens Batches"| ListenBrainz
```

---

## 2. Operating Modes (`full` vs `downloaders_only`)

The platform supports two deployment profiles selected via `APP_MODE` in `.env`:

| Capability | Full Mode (`APP_MODE="full"`) | Standalone Mode (`APP_MODE="downloaders_only"`) |
|---|:---:|:---:|
| **Authentication** | Navidrome SSO (JWT verification via Subsonic API) | Built-in local auth (`scrypt` password hashing + SHA-256 tokens) |
| **User Model** | Multi-user mapped to Navidrome accounts | **Single Administrator Appliance Model (Variant 2)** |
| **Playlist Generation (`Daily Discovery 1..3`)** | ✅ Fully automated with rotation & feedback | ➖ Disabled (`daily_discovery.py` exits 0) |
| **ListenBrainz CF Recommendations & Weekly** | ✅ Enabled (`LB Weekly Exploration / Jams`) | ➖ Disabled |
| **ListenBrainz History Warm-Up** | ✅ Dedicated daemon thread & history importer | ➖ Disabled |
| **MusicBrainz Cache Prefetcher** | ✅ Configurable interval (1..168h) + timer | ➖ Disabled (`systemd.timer` stopped) |
| **Direct & Multipart ZIP Media Download** | ✅ Enabled (`music`, `Various`, `Various Albums`, `zip`) | ✅ Enabled |
| **Single-Service Catalog Search** | ✅ Enabled (TIDAL, Yandex Music, Apple Music) | ✅ Enabled |
| **Nextcloud `occ files:scan` Integration** | ✅ Enabled (per-user paths & presets) | ✅ Enabled |
| **5 Responsive UI Themes** | ✅ Enabled | ✅ Enabled |

### 2.1 Built-in Local Authentication (`local_auth.py` — Variant 2)
In `downloaders_only` mode:
- **Single Administrator Appliance Model:** The system enforces a single administrator account. Additional user creation is blocked to eliminate identity synchronization conflicts when migrating to Navidrome SSO.
- **Salted `scrypt` Password Hashing:** Passwords are saved exclusively as cryptographic `scrypt` hashes (`N=32768, r=8, p=1, dklen=32`) with independent 16-byte random salts. Legacy hashes (`N=16384`) are automatically rehashed upon successful login.
- **Opaque 256-Bit Sessions:** Web sessions utilize random 256-bit cryptographically secure strings (`secrets.token_urlsafe(32)`). SQLite `local_sessions` stores **only the SHA-256 hash** of the session token.
- **Immediate Session Revocation:** All active sessions are immediately revoked upon password update, role change, or account deletion.
- **Last Administrator Protection:** Transactional database guards prevent the deletion or demotion of the final administrator account.

### 2.2 Upgrading Standalone to Full Navidrome SSO (`--activate-navidrome`)
To migrate an existing standalone installation to full Navidrome mode:
```bash
sudo bash /opt/daily_discovery/install.sh --update --activate-navidrome
```
1. Initiates interactive Navidrome credentials and Subsonic token verification.
2. Updates `.env` (`APP_MODE="full"`).
3. If the local administrator username differs from the Navidrome admin username, `migrate_user_identity(old_user, new_user)` automatically decrypts provider session files (`yadal_session.enc`, `yamdl_token.enc`, `yamdl_proxy.enc`, `gamdl_auth.enc`) with the old user's `HKDF` key and re-encrypts them using the new user's `HKDF` key, while preserving configured storage directories.
4. Executes `disable_local_auth()`: revokes all local session tokens and truncates `local_auth` and `local_sessions`.
5. Enables `discovery-mb-prefetch.timer` and registers the weekly cron job for `daily_discovery.py`.

---

## 3. Database Schema & Data Dictionary

All state resides in `state/daily_discovery.db` (`PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON; PRAGMA busy_timeout=15000;`).

```sql
CREATE TABLE app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE users (
    username TEXT PRIMARY KEY,
    is_admin INTEGER NOT NULL DEFAULT 0,
    sso_enabled INTEGER NOT NULL DEFAULT 0,
    service_active INTEGER NOT NULL DEFAULT 1,
    lb_user TEXT NOT NULL DEFAULT '',
    lb_token_enc TEXT NOT NULL DEFAULT '',      -- Fernet encrypted (salt=username)
    nd_token_enc TEXT NOT NULL DEFAULT '',      -- Fernet encrypted Subsonic token
    nd_salt_enc TEXT NOT NULL DEFAULT '',       -- Fernet encrypted Subsonic salt
    quota_gb REAL NOT NULL DEFAULT 5.0,         -- 0 = unlimited
    provider_priority_json TEXT NOT NULL DEFAULT '["yadal","yamdl","gamdl"]',
    weekly_playlists_enabled INTEGER NOT NULL DEFAULT 1,
    ui_lang TEXT NOT NULL DEFAULT '',           -- 'en' | 'ru'
    ui_theme TEXT NOT NULL DEFAULT '',          -- 'retro' | 'light' | 'dark' | 'metro' | 'y2k'
    pl_total_tracks INTEGER,                    -- Custom total tracks (NULL = default)
    pl_max_per_artist INTEGER,                  -- Custom max tracks per artist (NULL = default)
    pl_local_pct INTEGER,                       -- Custom own library share % (NULL = default)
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
    nc_occ_cmd TEXT NOT NULL DEFAULT '',        -- Deprecated; ignored by resolve_occ_cmd()
    nc_occ_profile TEXT NOT NULL DEFAULT '',    -- Key matching app_settings["nc_occ_profiles"]
    nc_path_music TEXT NOT NULL DEFAULT '',
    nc_path_discovery TEXT NOT NULL DEFAULT '',
    nc_path_various TEXT NOT NULL DEFAULT '',
    nc_path_various_albums TEXT NOT NULL DEFAULT '',
    dirs_confirmed INTEGER NOT NULL DEFAULT 0,
    updated_at REAL NOT NULL DEFAULT 0.0
);

CREATE TABLE local_auth (
    username TEXT PRIMARY KEY,
    password_hash TEXT NOT NULL,
    is_admin INTEGER NOT NULL DEFAULT 0,
    must_change INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL DEFAULT 0.0,
    updated_at REAL NOT NULL DEFAULT 0.0
);

CREATE TABLE local_sessions (
    token_hash TEXT PRIMARY KEY,
    username TEXT NOT NULL REFERENCES local_auth(username) ON DELETE CASCADE,
    created_at REAL NOT NULL DEFAULT 0.0,
    expires_at REAL NOT NULL DEFAULT 0.0,
    last_seen_at REAL NOT NULL DEFAULT 0.0,
    user_agent TEXT NOT NULL DEFAULT ''
);
CREATE INDEX idx_local_sess_exp ON local_sessions(expires_at);

CREATE TABLE lb_warmup_jobs (
    job_id TEXT PRIMARY KEY,                    -- lbw_<12_hex>
    username TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'text',        -- text | file | fav:navidrome | fav:yadal | fav:yamdl
    status TEXT NOT NULL DEFAULT 'queued',      -- queued | running | done | partial_error | error | cancelled | interrupted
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
CREATE UNIQUE INDEX idx_lb_warmup_one_active ON lb_warmup_jobs(username) WHERE status IN ('queued', 'running');

CREATE TABLE lb_warmup_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL REFERENCES lb_warmup_jobs(job_id) ON DELETE CASCADE,
    artist TEXT NOT NULL,
    title TEXT NOT NULL,
    album TEXT NOT NULL DEFAULT '',
    dedup_key TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',     -- pending | submitted | failed
    created_at REAL NOT NULL DEFAULT 0.0
);
CREATE UNIQUE INDEX idx_lb_warmup_item_dedup ON lb_warmup_items(job_id, dedup_key);
CREATE INDEX idx_lb_warmup_item_status ON lb_warmup_items(job_id, status);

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
    slot_name TEXT NOT NULL,                    -- Daily Discovery 1..3 | LB Weekly ...
    playlist_id TEXT NOT NULL DEFAULT '',       -- Navidrome unique playlist ID
    last_updated REAL NOT NULL DEFAULT 0.0,
    track_count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (username, slot_name)
);

CREATE TABLE blacklist (
    username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
    norm TEXT NOT NULL,
    created_at REAL NOT NULL DEFAULT 0.0,
    PRIMARY KEY (username, norm)
);

CREATE TABLE managed_files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
    file_path TEXT NOT NULL UNIQUE,             -- Path inside discovery_dir
    target_path TEXT NOT NULL DEFAULT '',       -- Target path if symlinked
    norm TEXT NOT NULL DEFAULT '',
    size_bytes INTEGER NOT NULL DEFAULT 0,
    source_provider TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL DEFAULT 0.0
);
CREATE INDEX idx_managed_user ON managed_files(username, created_at);

CREATE TABLE global_library_index (
    norm TEXT NOT NULL,
    artist_norm TEXT NOT NULL DEFAULT '',
    file_path TEXT NOT NULL PRIMARY KEY,
    dev_id INTEGER NOT NULL DEFAULT 0,          -- st_dev for hardlink compatibility
    size_bytes INTEGER NOT NULL DEFAULT 0,
    updated_at REAL NOT NULL DEFAULT 0.0,
    username TEXT NOT NULL DEFAULT '',          -- Bound user owner
    music_root TEXT NOT NULL DEFAULT ''         -- Library root boundary
);
CREATE INDEX idx_global_norm ON global_library_index(norm);
CREATE INDEX idx_global_user_norm ON global_library_index(username, norm);

CREATE TABLE jobs_queue (
    job_id TEXT PRIMARY KEY,
    username TEXT NOT NULL,
    job_type TEXT NOT NULL,                     -- discovery_run | provider_download | nextcloud_scan
    payload_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'queued',      -- queued | running | done | done_partial_error | done_scan_failed | done_no_tracks | skipped_lock_busy | skipped_busy | ready | downloading | downloaded | expired | interrupted | error | cancelled
    created_at REAL NOT NULL DEFAULT 0.0,
    started_at REAL NOT NULL DEFAULT 0.0,
    finished_at REAL NOT NULL DEFAULT 0.0,
    result_json TEXT NOT NULL DEFAULT '{}',
    error TEXT NOT NULL DEFAULT '',
    progress_pct REAL NOT NULL DEFAULT 0.0,
    progress_stage TEXT NOT NULL DEFAULT '',
    progress_detail TEXT NOT NULL DEFAULT ''
);
CREATE INDEX idx_jobs_status ON jobs_queue(status, created_at);

CREATE TABLE job_files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL,                       -- Matching jobs_queue.job_id
    username TEXT NOT NULL,
    file_path TEXT NOT NULL,
    created_at REAL NOT NULL DEFAULT 0.0,
    UNIQUE(job_id, file_path)
);
CREATE INDEX idx_job_files_job ON job_files(job_id);
```

---

## 4. Core Workflows & Logic

### 4.1 Discovery Playlist Generation & Two-Level Playlist Guard
`daily_discovery.py` rotates `Daily Discovery 1`, `Daily Discovery 2`, and `Daily Discovery 3`.

```mermaid
sequenceDiagram
    autonumber
    participant D as daily_discovery.py
    participant DB as SQLite DB
    participant ND as Navidrome (Subsonic API)
    participant FS as Local Filesystem

    D->>DB: Check service_active and dirs_confirmed
    D->>ND: getNowPlaying (check active tracks)
    D->>ND: search3 (page all discovery_dir songs)
    D->>FS: Feedback Loop: move starred to Various, unlink expired
    D->>FS: Enforce Quota (inode-deduplicated FIFO eviction of unstarred files)
    D->>DB: Read playlist_state (resolve saved playlist_id)
    D->>ND: getPlaylists (strictly filter owner == username)
    Note over D,ND: Two-Level Guard: verify ID matches playlist_state AND owner
    alt Playlist missing or not owned
        D->>ND: createPlaylist(name)
        D->>ND: updatePlaylist(public=false)
        D->>DB: Save playlist_id in playlist_state
    end
    D->>DB: resolve_effective_playlist_params(username)
    D->>ND: getRandomSongs (pool local tracks)
    D->>ND: Sync Weekly Exploration and Jams (search3 strict match)
    D->>FS: Fill tracks: Local pool + Deduplication (os.link / os.symlink) + Downloaders
    D->>ND: sync_playlist (chunked updatePlaylist)
    D->>DB: Update playlist_state & jobs_queue (progress_pct=100)
```

#### Two-Level Playlist Ownership Guard
To prevent administrators from inadvertently modifying other users' playlists with matching names (e.g. `Daily Discovery 1`), `daily_discovery.py`:
1. Fetches playlists via `getPlaylists` and strictly filters by `owner.casefold() == nd_user.casefold()`. If `owner` is missing, `SUBSONIC_ALLOW_EMPTY_OWNER=0` blocks access by default.
2. Validates that the target playlist's unique Subsonic ID matches the `playlist_id` stored in `playlist_state` for `(username, slot_name)`.
3. If an ID is missing or points to a playlist not owned by the user, a new private playlist is created (`createPlaylist` followed immediately by `updatePlaylist(public=false)`), and its ID is bound in `playlist_state`.

#### Effective Clamping for Playlist Parameters
Playlist parameters are calculated non-destructively:
```python
eff_total = min(saved_total, limits["max_total"])
eff_local = max(saved_local, limits["min_local_pct"])
if limits["max_per_artist"] > 0:
    eff_artist = (
        limits["max_per_artist"]
        if (saved_artist <= 0 or saved_artist > limits["max_per_artist"])
        else saved_artist
    )
else:
    eff_artist = saved_artist

local_count = max(0, min(eff_total, round(eff_total * eff_local / 100.0)))
rec_count = eff_total - local_count
```
- If an administrator adjusts server limits, user records in SQLite are untouched. The effective runtime constraints are recomputed on every run.
- When `rec_count == 0` (`100%` local music), external recommendations and downloaders are bypassed entirely.
- In the UI, the ratio slider uses a mapped scale: position `0` represents the minimum allowed server threshold (`limits["min_local_pct"]`), position `50` represents `50/50`, and position `100` represents `100%` local library tracks.

### 4.2 MusicBrainz / ListenBrainz Prefetch State Machine (`mb_prefetch.py`)

`mb_prefetch.py` caches recording metadata and ISRCs from MusicBrainz WS2. It operates under a dedicated lock file (`state/mb_prefetch.lock`) completely separated from the discovery rotation lock.

```mermaid
stateDiagram-v2
    [*] --> IdleTick: Systemd Timer tick (every 20 min)
    IdleTick --> CheckLock: Evaluate flock mb_prefetch.lock
    CheckLock --> ExitLocked: Lock held by active prefetch
    CheckLock --> CheckMode: Acquired lock
    
    CheckMode --> ExitStandalone: APP_MODE == downloaders_only
    CheckMode --> EvaluateBackoff: APP_MODE == full
    
    EvaluateBackoff --> WaitRetryQueue: Active MusicBrainz retry backoff
    EvaluateBackoff --> EvaluateInterval: Retry queue is empty
    
    EvaluateInterval --> IntervalActive: Interval active and not requested
    EvaluateInterval --> StartRun: Interval elapsed OR requested == 1 OR --force
    
    StartRun --> FetchListenBrainz: Query CF recommendations per user
    FetchListenBrainz --> HandleUserErrors: User errors (400-404) Log WARN
    FetchListenBrainz --> HandleTransientErrors: Network or 429 error Exponential backoff
    
    FetchListenBrainz --> QueryMusicBrainz: Resolve missing MBIDs in batches
    QueryMusicBrainz --> Hit503: HTTP 503 global rate limit
    Hit503 --> RecordBackoff: Set retry_queue and backoff streak
    
    QueryMusicBrainz --> SaveEntries: Write resolved entries to mb_cache
    SaveEntries --> CheckFullSuccess: All MBIDs resolved without network errors?
    
    CheckFullSuccess --> ResetCycle: Yes (last_success_at = now)
    CheckFullSuccess --> KeepPending: No (pending items or transient errors)
    
    ResetCycle --> [*]
    KeepPending --> [*]
    WaitRetryQueue --> [*]
    IntervalActive --> [*]
```

- **Interval:** Defaults to 12 hours (`MB_PREFETCH_INTERVAL_HOURS`), configurable between 1 and 168 hours via `POST /api/admin/prefetch`.
- **Full-Success Gating:** The 12-hour countdown begins **only** when all batches, rest items, and deferred transient errors have been completely resolved across all users without MusicBrainz `GLOBAL_503` or ListenBrainz network failures.
- **Immediate First Run:** Activating recommendations triggers an immediate non-blocking execution (`mb_prefetch_requested = "1"`), respecting active backoffs.
- **Forced Run:** Administrators can execute an immediate run via `POST /api/admin/prefetch/run` (`mb_prefetch.py --force`).

### 4.3 Paced & Resilient Downloading (`yamdl` & `gamdl`)
To eliminate rate-limiting and HTTP 429 failures when downloading large playlists:
- **Track-by-Track Pacing:** For Yandex Music playlists or albums, `yamdl.py` pre-resolves tracks via `yandex-music-api` and downloads each track individually using `--timeout <sec>` with randomized delays (`YAMDL_DELAY_MIN_SEC` to `YAMDL_DELAY_MAX_SEC`, default 2.5–7.0s) and batch pauses (`YAMDL_BATCH_SIZE`, default 15).
- **Native Plugin Architecture (`yamdl_native.py`):** If installed in `plugins/yamdl-native/yamdl_native.py` (`YAMDL_BACKEND="auto"` or `"native"`), Yandex Music tracks are downloaded directly in RAM using `yandex-music-api` (including `encraw` stream decryption and tagging via ffmpeg) without ever exposing `--token` via `/proc/<pid>/cmdline`. If the plugin fails or is missing, the system falls back seamlessly to the CLI binary. Supports `lossless_policy` (`ask` | `skip` | `lossy`): playlists can pre-select skipping non-lossless tracks or downloading max available quality; in `ask` mode, failing on Track 1 pauses the job in `awaiting_lossy_confirm` until confirmed via `POST /api/jobs/{job_id}/confirm-lossy` or cancelled. Supports both `/users/<owner>/playlists/<kind>` and `/playlists/<uuid>` links.
- **Apple Music Pacing:** `gamdl` rip commands enforce `--concurrent-downloads 1` along with randomized jitter pauses (`GAMDL_DELAY_MIN_SEC` to `GAMDL_DELAY_MAX_SEC`, default 2.0–6.0s) and timeout bounds.
- **Safe Task Cancellation:**
  - Active tasks can be halted cooperatively via `POST /api/jobs/{job_id}/cancel`.
  - Process groups are signaled with `SIGTERM` (supporting `yamdl`'s two-stage cancellation), followed by a 2.5s grace period before `SIGKILL`.
  - Staging directories (`.yamdl_stage_*`, `.gamdl_stage_*`, `.yadal_stage_*`) are immediately cleaned up.
  - If `delete_files=1` is passed, already finalized files registered in `job_files` are safely unlinked from disk.

### 4.4 Multipart ZIP Archives & Streaming Delivery
When users select `Destination: Download ZIP`:
- **Multipart Chunking:** If total content exceeds `ZIP_PART_MAX_MB` (default 1800 MB), the archive is split into sequential zip files (`part1_of_3.zip`, `part2_of_3.zip`, etc.) using `ZIP_STORED` (no compression) to minimize CPU overhead.
- **Cookie-Based Authentication (L-13):** The frontend requests a temporary download authorization via `POST /api/tidal/zip/{job_id}/prepare-cookie?part={n}`. The backend returns a short-lived `HttpOnly; SameSite=Strict` cookie bound to the specific path, completely removing authentication tickets from URL query parameters and Nginx access logs.
- **Streaming Transfer & Automatic Cleanup:** `GET /api/tidal/zip/{job_id}?part={n}` streams data in 1 MB chunks using `StreamingResponse`. When the transfer completes successfully (`sent == file_size`), a 120-second grace timer is initiated, after which the ZIP file is automatically pruned from disk. Users can also trigger immediate deletion via `DELETE /api/tidal/zip/{job_id}?part={n}`.

---

## 5. Security Architecture & Threat Model

```
[ Master Key: state/.master.key (0600) ]
                   │
                   ▼ (HKDF-SHA256, salt=username)
[ Per-User Fernet Encryption Key ]
                   │
                   ├──► state/users/u_<hash>/yadal_session.enc (0600)
                   ├──► state/users/u_<hash>/yamdl_token.enc   (0600)
                   ├──► state/users/u_<hash>/yamdl_proxy.enc   (0600)
                   └──► state/users/u_<hash>/gamdl_auth.enc    (0600)
```

### 5.1 Defense-in-Depth Measures
- **Strict Content-Security-Policy (CSP):** `default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'`.
- **Pre-Body ASGI Middleware Guard:** Rejects requests exceeding 20 MB with `HTTP 413` and verifies authentication tokens *before* Starlette/FastAPI parses multipart bodies into memory or temporary files.
- **Collision-Free State Directories:** User state paths are derived strictly from `u_<sha256(username)[:24]>` containing verified `.owner` markers, eliminating ASCII transliteration collisions.
- **Sanitized Subprocess Environments:** `build_sanitized_subprocess_env()` strips application secrets (`ND_TOKEN`, `ND_SALT`, `LISTENBRAINZ_TOKEN`, master keys) before launching downloader CLIs.
- **RAM-Backed Credential Execution (`/dev/shm`):** Decrypted session files exist exclusively in RAM-backed `tmpfs` directories (`0700`), locked per user with `flock`, and are purged in mandatory `finally` blocks.
- **Yandex Music Proxy Encryption:** Personal HTTP/HTTPS/SOCKS5 proxies are encrypted at rest in `yamdl_proxy.enc` and passed via the `YAMDL_PROXY` environment variable rather than the `--proxy` command-line argument.
- **Encrypted Backups:** Full snapshots (including `.master.key` and `.env`) support OpenSSL AES-256-CBC encryption (`-pbkdf2 -iter 200000 -salt`) with interactive passphrase prompts.
- **Systemd Sandboxing:** Both `discovery-web.service` and `discovery-mb-prefetch.service` enforce `ProtectSystem=strict`, `ProtectHome=true`, `PrivateTmp=true`, `PrivateDevices=true`, `ProtectKernelTunables=true`, `ProtectKernelModules=true`, `ProtectControlGroups=true`, `RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX`, `LockPersonality=true`, `CapabilityBoundingSet=`, and `UMask=0027`.

---

## 6. Complete Environment Variables Reference (`.env`)

| Variable | Default | Description & Security Constraints |
|---|---|---|
| `APP_MODE` | `full` | `full` (Navidrome SSO + Playlists + Discovery) or `downloaders_only` (standalone local auth). |
| `SVC_USER` | `navidrome` | Unprivileged system user running systemd services and owning state directories. |
| `LOCAL_SESSION_TTL_HOURS` | `168` | Session duration (hours) for local authentication tokens in standalone mode. |
| `LOCAL_SCRYPT_N` | `32768` | Cost parameter $N$ for `scrypt` password hashing ($16384 \le N \le 262144$). |
| `UI_LANG` | `en` | Default UI and backend log language (`en` or `ru`). |
| `LANG` / `LC_ALL` | `C.UTF-8` | System locale (`ru_RU.UTF-8` when Russian is selected). |
| `STATE_DIR` | `/opt/daily_discovery/state` | Directory containing SQLite DB, job scratchpads, and per-user state. |
| `DB_FILE` | `$STATE_DIR/daily_discovery.db` | Path to the SQLite database file. |
| `DD_MASTER_KEY_FILE` | `$STATE_DIR/.master.key` | Path to the 32-byte Fernet master encryption key (`0600`). |
| `DD_REQUIRE_SHM` | `0` | If `1`, fails closed instead of falling back to disk temp when `/dev/shm` is unavailable. |
| `LOGS_DIR` | `/opt/daily_discovery/logs` | Directory containing application logs. |
| `LOG_FILE` | `$LOGS_DIR/daily_discovery.log` | Primary operational and `[DL_RAW]` log file. |
| `LOG_FORMAT` | `text` | Log format: `text` (standard formatted text) or `json` (structured JSON records). |
| `STATE_LOCK` | `$STATE_DIR/daily_discovery.lock` | Inter-process `flock` file for playlist rotation. |
| `MB_PREFETCH_LOCK` | `$STATE_DIR/mb_prefetch.lock` | Dedicated `flock` file for MusicBrainz prefetching. |
| `NAVIDROME_URL` | `http://127.0.0.1:4533` | Internal URL for the Navidrome server. |
| `NAVIDROME_DB_PATH` | `""` | Optional host path to `navidrome.db` (opened strictly read-only `?mode=ro`). |
| `NAVIDROME_PUBLIC_URL` | `""` | Optional public URL override for the Navidrome desktop shortcut. |
| `ND_USER` / `ND_TOKEN` / `ND_SALT` | `admin` / `""` / `""` | Fallback system Subsonic credentials (stored encrypted in SQLite `app_settings`). |
| `SUBSONIC_ALLOW_EMPTY_OWNER`| `0` | If `0`, rejects playlists with empty `owner` to prevent modifying shared playlists. |
| `NOW_PLAYING_MAX_MINUTES` | `15` | Window for considering tracks actively playing in Navidrome. |
| `SCAN_WAIT_SEC` | `10` | Grace period (seconds) following a Navidrome scan trigger. |
| `SSO_AUTO_ALLOW` | `0` | If `1`, auto-provisions non-admin Navidrome SSO accounts; if `0`, requires admin approval. |
| `DEFAULT_USER_QUOTA_GB` | `5.0` | Default discovery directory quota for newly registered users (`0` = unlimited). |
| `TOTAL_TRACKS` | `150` | Fallback default track count for discovery playlists. |
| `MAX_PER_ARTIST` | `3` | Fallback default maximum tracks per artist in playlists (`0` = unlimited). |
| `RETENTION_DAYS` | `30` | Days unstarred tracks remain in `DailyDiscovery` before eviction. |
| `DEDUP_CROSS_USER` | `0` | If `0`, restricts library deduplication to the active user's `music_root`. |
| `CRON_SLEEP_MAX_SEC` | `129600` | Maximum randomized delay (36 hours) before scheduled weekly cron executions. |
| `LISTENBRAINZ_USER` | `""` | Default administrator ListenBrainz username. |
| `LISTENBRAINZ_TOKEN` | `""` | Default administrator ListenBrainz user token. |
| `LISTENBRAINZ_LIMIT` | `150` | Maximum CF recording recommendations requested per query. |
| `SITE_URL` | `https://example.com` | Base public URL used in User-Agent headers. |
| `MB_USER_AGENT` | `DailyDiscoveryYadal/1.0 (...)` | Contact User-Agent for MusicBrainz API compliance. |
| `MB_PREFETCH_INTERVAL_HOURS`| `12` | Hours between full MusicBrainz prefetch cycles (`1..168`). |
| `MB_PREFETCH_BATCH_SIZE` | `25` | Recordings resolved per prefetch iteration. |
| `MB_PREFETCH_SLEEP_SEC` | `1.6` | Delay between consecutive MusicBrainz API queries. |
| `MB_RETRY_DELAY_MINUTES` | `15` | Base backoff interval following MusicBrainz `503` rate limits. |
| `WEB_PORT` | `8765` | Local TCP port for the FastAPI/Uvicorn daemon. |
| `YADAL_TMP_DIR` | `""` | Custom scratchpad for ZIP staging (defaults to `$STATE_DIR/dailydiscoveryjobs`). |
| `MAX_QUEUE_TOTAL` | `50` | Maximum concurrent and queued jobs in `jobs_queue`. |
| `MAX_QUEUE_PER_USER` | `10` | Maximum active jobs permitted per individual user account. |
| `JOBS_RETENTION_HOURS` | `168` | Retention duration for finished job records. |
| `JOBS_MAX_HISTORY` | `500` | Maximum historical job rows retained in the database. |
| `ZIP_PART_MAX_MB` | `1800` | Maximum size in MB per ZIP part before splitting into multipart archives. |
| `YADAL_BIN` | `/usr/local/bin/yadal` | Path to the `yadal` executable. |
| `YADAL_QUALITY` | `hi-res` | TIDAL target quality (`hi-res`, `lossless`, `high`, `low`). |
| `TIDAL_COUNTRY` | `US` | Storefront country code fallback for TIDAL. |
| `TIDAL_TOKEN` | `""` | Optional user-supplied fallback search token (empty by default). |
| `YADAL_TIMEOUT_SEC` | `120` | Timeout per track download operation. |
| `YADAL_URL_TIMEOUT_SEC` | `1800` | Timeout for batch or album URL downloads. |
| `YAMDL_BIN` | `/usr/local/bin/yamdl` | Path to the `yamdl` executable. |
| `YAMDL_BACKEND` | `auto` | Backend for Yandex Music: `auto` (native plugin with CLI fallback), `native`, or `cli`. |
| `YAMDL_NATIVE_PLUGIN` | `/opt/daily_discovery/plugins/yamdl-native/yamdl_native.py` | Path to the optional native in-memory Yandex Music plugin. |
| `YAMDL_TRACK_TIMEOUT_SEC` | `120` | Timeout per track in paced Yandex Music downloads. |
| `YAMDL_URL_TIMEOUT_SEC` | `900` | Timeout for direct CLI Yandex Music downloads. |
| `YAMDL_DELAY_MIN_SEC` / `MAX_SEC` | `2.5` / `7.0` | Randomized delay between consecutive Yandex Music track downloads. |
| `YAMDL_BATCH_SIZE` | `15` | Number of tracks downloaded before initiating a batch pause. |
| `YAMDL_BATCH_PAUSE_MIN_SEC` / `MAX_SEC` | `25.0` / `55.0` | Duration of batch pause for Yandex Music. |
| `YAMDL_FORMAT` | `flac` | Target format for Yandex Music downloads (`flac` or `mp3`). |
| `YAMDL_PROXY` | `""` | System-wide fallback HTTP/HTTPS/SOCKS5 proxy for Yandex Music. |
| `GAMDL_BIN` | `.../venv/bin/gamdl` | Path to the `gamdl` executable. |
| `GAMDL_ENABLED` | `0` | Flag indicating whether Apple Music support is enabled. |
| `GAMDL_CONCURRENT_DOWNLOADS` | `1` | Concurrency limit passed to `gamdl` to prevent platform throttling. |
| `GAMDL_URL_TIMEOUT_SEC` | `1800` | Timeout for Apple Music batch downloads. |
| `GAMDL_DELAY_MIN_SEC` / `MAX_SEC` | `2.0` / `6.0` | Randomized delay between consecutive Apple Music downloads. |
| `GAMDL_CODEC_PRIORITY` | `alac,aac` | Preferred audio stream codec priority for Apple Music downloads. |
| `GAMDL_DRM_FALLBACK` | `auto` | DRM decryption engine preference (`auto`, `widevine`, `playready`). |
| `GAMDL_STOREFRONT` | `""` | Storefront country code for Apple Music searches (falls back to `TIDAL_COUNTRY`). |
| `PROVIDER_PRIORITY` | `yadal,yamdl,gamdl` | Default fallback order for music providers (configured via 3 ranked dropdowns in UI; empty list disables all downloads). |
| `MAX_DOWNLOADS_PER_RUN` | `20` | Cap on new tracks downloaded during a single rotation run. |
| `YADAL_MAX_FAILURES` | `3` | Circuit-breaker failure threshold before halting external downloads. |
| `MUSIC_ROOT` | `/srv/music` | Root folder of the primary music library. |
| `DISCOVERY_DIR` | `/srv/music/DailyDiscovery`| Destination folder for rotating discovery tracks. |
| `VARIOUS_DIR` | `/srv/music/Various` | Destination folder for permanent starred discovery tracks. |
| `VARIOUS_ALBUMS_DIR` | `/srv/music/Various Albums`| Destination folder for completed album downloads. |
| `NEXTCLOUD_ENABLED` | `0` | Enables Nextcloud command-line scanning integration. |
| `NEXTCLOUD_OCC_CMD` | `""` | Command line template for invoking Nextcloud's `occ` tool. |
| `NEXTCLOUD_PUBLIC_URL` | `""` | Explicit URL override for the Nextcloud desktop shortcut. |

---

## 7. Complete REST API Reference

All requests requiring authentication must pass the Bearer token in the `X-ND-Token` or `Authorization: Bearer <token>` header.

### 7.1 Authentication & System Core
| Endpoint | Method | Access | Description |
|---|---|---|---|
| `/` | `GET` | Public | Serves `index.html`. |
| `/static/{file_path}` | `GET` | Public | Serves static assets (`styles.css`, `app.js`, `favicon.svg`, `footer_link.js`). |
| `/api/auth/login` | `POST` | Public | Form login (`username`, `password`). Rate-limited. |
| `/api/auth/logout` | `POST` | Authenticated | Revokes local session token hash (standalone mode). |
| `/api/auth/me` | `GET` | Authenticated | Returns `{ok, username, is_admin, app_mode, app_version, must_change}`. |
| `/api/auth/change-password` | `POST` | User (Standalone) | Updates local password, revoking all existing sessions. |
| `/api/config` | `GET` | Authenticated | System configuration, disk space, quotas, provider statuses, and effective playlist parameters. |
| `/api/settings/lang` | `POST` | Authenticated | Updates UI language preference (`en` or `ru`). |
| `/api/settings/theme` | `POST` | Authenticated | Updates UI theme preference (`retro`, `light`, `dark`, `metro`, `y2k`). |
| `/api/navidrome/reauth` | `POST` | User (Full) | Regenerates user's Subsonic API token and salt using submitted password. |
| `/api/docs/readme` | `GET` | Authenticated | Returns language-specific section of `README.md` for the modal Guide viewer. |

### 7.2 Playlist Management & Parameters
| Endpoint | Method | Access | Description |
|---|---|---|---|
| `/api/user/playlist-settings` | `POST` | User (Full) | Saves custom parameters (`total_tracks`, `max_per_artist`, `local_pct`). Clamped to server limits. |
| `/api/admin/playlist-limits` | `POST` | Admin (Full) | Sets global server limits (`max_total`, `max_per_artist`, `max_rec_pct`). |
| `/api/user/profile` | `POST` | Authenticated | Updates ListenBrainz username, token, and provider priority list. |
| `/api/user/activate` | `POST` | User (Full) | Creates storage directories (`1775`), confirms permissions, and enables discovery service. |
| `/api/user/deactivate` | `POST` | User (Full) | Pauses discovery runs without deleting existing media files. |
| `/api/rebuild` | `POST` | User (Full) | Enqueues background discovery playlist rotation (`init=0\|1`, `dry_run=0\|1`, `no_download=0\|1`). |
| `/api/weekly/sync` | `POST` | User (Full) | Forces immediate `LB Weekly Exploration` & `Jams` sync (`--weekly-only`, `no_download=0\|1`). |
| `/api/admin/playlist-schedule` | `POST` | Admin (Full) | Configures auto-build schedule (`auto_enabled`, `interval_days` 1..30, `jitter_hours` 0..48). |

### 7.3 Media Search, Downloader & Multi-Part ZIP
| Endpoint | Method | Access | Description |
|---|---|---|---|
| `/api/providers/{provider}/search` | `GET` | Authenticated | Searches provider (`yadal`, `yamdl`, `gamdl`) for `track` or `album`. Rate-limited (30/min). |
| `/api/tidal/download` | `POST` | Authenticated | Enqueues download (`url`, `target`, `provider`, `folder_name`, `lossless_policy`). |
| `/api/jobs/{job_id}/confirm-lossy` | `POST` | Authenticated | Re-queues an `awaiting_lossy_confirm` job with `allow_lossy=True`. |
| `/api/tidal/jobs` | `GET` | Authenticated | Lists recent provider download jobs for user. |
| `/api/tidal/status/{job_id}` | `GET` | Authenticated | Returns state and one-time download ticket for completed ZIP packaging. |
| `/api/tidal/zip/{job_id}/prepare-cookie` | `POST` | Authenticated | Sets temporary `HttpOnly; SameSite=Strict` cookie for downloading multipart ZIP part `part`. |
| `/api/tidal/zip/{job_id}` | `GET` | Cookie / Ticket | Streams multipart ZIP part in 1 MB chunks using `StreamingResponse`. |
| `/api/tidal/zip/{job_id}` | `DELETE` | Authenticated | Deletes completed or expired ZIP archive parts from disk. |
| `/api/jobs/{job_id}/files/delete` | `POST` | Authenticated | Unlinks finalized downloaded files registered in `job_files` for this task. |

### 7.4 Provider Authentication & Personal Proxy
| Endpoint | Method | Access | Description |
|---|---|---|---|
| `/api/providers/yadal/auth/{start,input,status}` | `POST/GET`| Authenticated | Manages interactive TIDAL PKCE OAuth terminal session. |
| `/api/providers/yamdl/auth/{start,status}` | `POST/GET`| Authenticated | Initiates and polls Yandex Music Device Flow. |
| `/api/providers/yamdl/proxy` | `GET` | Authenticated | Returns status and masked URL of user's personal Yandex Music proxy. |
| `/api/providers/yamdl/proxy` | `POST` | Authenticated | Validates and encrypts personal HTTP/SOCKS5 proxy (`proxy_url`) to `yamdl_proxy.enc`. |
| `/api/providers/gamdl/auth/session/{start,submit,cancel,status}` | `POST/GET`| Authenticated | Direct Apple Account API sign-in (Option B: RAM-only 2FA flow). |
| `/api/providers/gamdl/auth/pair/start` | `POST` | Authenticated | Generates single-use 10-minute pairing token for local authentication (Option A). |
| `/api/providers/gamdl/auth/import` | `POST` | Authenticated / Token | Validates and encrypts an uploaded `apple-auth.json` snapshot (<= 16 MB). |
| `/api/providers/gamdl/auth/verify` | `POST` | Authenticated | Checks validity and active subscription status of saved `gamdl` session without prompting. |
| `/api/providers/gamdl/auth/{start,input,status}` | `POST/GET`| Authenticated | Deprecated legacy PTY terminal flow for `gamdl`. |

### 7.5 ListenBrainz Warm-Up & Prefetch
| Endpoint | Method | Access | Description |
|---|---|---|---|
| `/api/lb/warmup/start` | `POST` | User (Full) | Enqueues warm-up from text track list. |
| `/api/lb/warmup/upload` | `POST` | User (Full) | Enqueues warm-up from playlist file (`.m3u`, `.m3u8`, `.txt`, `.csv`, `.json` <= 5 MB). |
| `/api/lb/warmup/favorites/{source}` | `GET` | User (Full) | Previews liked songs from `navidrome`, `yadal`, or `yamdl`. |
| `/api/lb/warmup/favorites/{source}/start` | `POST` | User (Full) | Enqueues warm-up directly from liked songs. |
| `/api/lb/warmup/jobs` | `GET` | User (Full) | Lists warm-up jobs and progress stats. |
| `/api/lb/warmup/jobs/{job_id}/cancel` | `POST` | User (Full) | Cooperatively halts an active warm-up job. |
| `/api/admin/prefetch` | `POST` | Admin (Full) | Updates global `mb_prefetch_interval_hours` (`1..168`). |
| `/api/admin/prefetch/run` | `POST` | Admin (Full) | Triggers an immediate MusicBrainz prefetch (`--force`) in the background. |

### 7.6 System Diagnostics & Jobs Monitoring
| Endpoint | Method | Access | Description |
|---|---|---|---|
| `/api/jobs` | `GET` | Authenticated | Unified list of all tasks (`discovery_run`, `provider_download`, `nextcloud_scan`, `lb_warmup`). |
| `/api/jobs/{job_id}/cancel` | `POST` | Authenticated | Cancels a queued or running task (`delete_files=0\|1`). |
| `/api/logs` | `GET` | Authenticated | Streams backwards-scanned application logs (redacted for non-admins). |
| `/api/nextcloud/scan` | `POST` | Authenticated | Triggers an asynchronous Nextcloud `occ files:scan` job. |
| `/api/admin/overview` | `GET` | Admin | Comprehensive status: users, jobs, disk stats, prefetch metrics, OCC presets. |
| `/api/admin/user` | `POST` | Admin | Updates user flags, quotas, custom storage paths, and playlist overrides. |
| `/api/admin/local-users` | `GET/POST`| Admin (Standalone) | Manages single local administrator account (Variant 2). |
| `/api/admin/local-users/{target}` | `DELETE` | Admin (Standalone) | Deletes local administrator account (`purge_data=0\|1`). |
| `/api/debug/toggle` | `POST` | Admin | Toggles verbose debug logging. |
| `/api/debug/diagnostics` | `GET` | Admin | Runs an environmental diagnostic check (`Python`, `systemd`, `git`, locks). |

---

## 8. Frontend Architecture & Theme System

### 8.1 Zero-Inline Event Binding (Strict CSP)
The frontend contains zero inline JavaScript attributes (`onclick`, `onchange`, `onsubmit`, etc.). All event dispatching is handled centrally in `static/app.js` using delegated DOM event listeners:
- `data-action="..."` attributes trigger button actions (`rebuild`, `scan`, `logout`, `open-docs`, etc.).
- `data-tab="..."` attributes manage pane switching.
- `data-change="..."` attributes bind select/input change events.
- `data-win-focus="..."` handles window z-index layering in Retro XP.

### 8.2 Floating (?) Help Popovers & Markdown Guide Viewer
- **Global Help Popover (`#dd-help-popover`):** A single floating container attached to `<body>` renders localized tooltips on desktop hover/focus and mobile tap. Positioning is computed dynamically using `getBoundingClientRect()` to prevent viewport overflow.
- **Integrated Guide Viewer (`#docs-modal`):** Clicking the **Guide** shortcut fetches `/api/docs/readme?lang={currentLang}` and renders the Markdown content entirely via native DOM APIs (`createElement`, `textContent`, `appendChild`) with zero `innerHTML` usage. The modal dynamically conforms to all 5 responsive themes.

---

## 9. Maintenance CLI & Release Workflow

### 9.1 Maintenance Commands (`install.sh`)
```bash
# Verify systemd units, timers, cron, database integrity, and binaries
sudo bash install.sh --check

# Execute a safe, non-mutating rotation simulation
sudo bash install.sh --dry-run

# Update to latest main branch snapshot with automated rollback on failure (add --allow-plaintext-backup if non-interactive)
sudo bash install.sh --update

# Upgrade a standalone deployment to full Navidrome SSO
sudo bash install.sh --update --activate-navidrome

# Reset local administrator password in standalone mode
sudo bash install.sh --reset-admin-password

# Force re-authentication of TIDAL PKCE CLI session
sudo bash install.sh --reniew-session

# Switch system interface and log language
sudo bash install.sh --lang ru

# Perform complete uninstallation (preserves music and external backups)
sudo bash install.sh --remove
```

### 9.2 Release & Integrity Pipeline
- **Cryptographic Checksums (`SHA256SUMS`):** Downloader binaries (`yadal`, `yamdl`) and the optional `yamdl_native` plugin release are verified against published `SHA256SUMS` files before installation.
- **Cargo Pinned Revisions:** Building `yadal` from source defaults to verified commit `$YADAL_PINNED_REV` (`683d16b6bd88...`) or allows interactive tag/SHA selection, eliminating unpinned supply-chain risks.
- **Automated Dependency Auditing:** GitHub Actions executes weekly `pip-audit -r requirements.txt` workflows to detect and prevent vulnerable dependencies.


---

## 10. Security Hardening & Architecture Addendum (`v1.3.1` plugin / audit fixes)

- **Native Yandex Music Plugin (`yamdl_native` v1.3.1):** Integrated into both `download_track` (automated playlists) and `download_url` (manual UI downloads). `YamdlProvider.is_available()` detects plugin readiness even without the CLI binary. `ffprobe` is strictly required (`probe_ready=True`); both lossless and lossy streams are verified via `ffprobe`. Auxiliary `ffprobe`/`ffmpeg` calls use sanitized environments and cancellable `Popen` process groups. Temporary media staging uses `.yn_stage_*` under `outdir`; only credentials and `encraw` decryption stay strictly in RAM.
- **Per-User Lossy Policy (`users.yamdl_lossy_policy`):**
  - `auto` (default): scheduled runs download best available without prompting; manual UI downloads ask **once** on any track index where lossless is unavailable (`resume_from_idx`).
  - `yes`: never asks; falls back to max available lossy in both scheduled and manual runs.
  - `no`: never asks; strictly skips tracks without lossless.
  - API: `POST /api/providers/yamdl/lossy-policy` (`policy=auto|yes|no`).
- **Server-Wide Download & ZIP Limits (Admin UI):** Stored in SQLite `app_settings` (`POST /api/admin/zip-limits`, exposed in `GET /api/admin/overview`): `zip_part_max_mb` (default `1800`), `zip_max_job_mb` (`5000`, ZIP jobs), `zip_max_files_per_job` (`500`, ZIP jobs), `zip_total_budget_mb` (`10240`, ZIP storage), `zip_min_free_mb` (`1024`, enforced for both ZIP and direct downloads). Enforced prior to download, continuously via a 1s watchdog thread during download, and per-file during `ZIP_STORED` packing.
- **Database Schema Additions:**
  - `users`: `user_id` (immutable UUIDv4), `auth_version` (integer), `yamdl_lossy_policy` (`'auto'`).
  - `local_auth`: `auth_version` (integer, incremented on password/role changes to prevent login-vs-reset races; `hashlib.scrypt` uses explicit `maxmem`).
  - `jobs_queue`: `cancel_requested` (persistent cooperative cancellation flag checked across all stages and ZIP packing).
  - `job_files`: `dev_id`, `inode`, `size_bytes`, `mtime_ns`, `sha256_prefix` (verified with `O_NOFOLLOW` before unlink; orphans pruned in `cleanup_old_jobs()`).
  - `revoked_tokens`: SHA-256 hashes of revoked bearer JWTs until `exp`.
  - `playlist_schedule_batches`: persistent batch state so full queues do not skip users for an entire interval.
- **New `.env` Keys:** `DD_MAINT_LOCK`, `ZIP_MAX_JOB_MB`, `ZIP_MAX_FILES_PER_JOB`, `ZIP_TOTAL_BUDGET_MB`, `ZIP_MIN_FREE_MB`, `ZIP_ALLOW_QUERY_TICKET` (`0` default), `AUTH_CACHE_TTL_SEC` (`15` default), `AWAITING_CONFIRM_TTL_HOURS` (`24`), `MAX_AWAITING_CONFIRM_PER_USER` (`5`). Installer allowlist now also preserves `STATE_DIR`, `LOGS_DIR`, and `MB_PREFETCH_LOCK`.
- **Operations & Releases:** `install.sh --update` clones `main` HEAD (not a GitHub release tag), stops services and acquires exclusive `/var/lock/daily_discovery_maint.lock` before taking the backup snapshot, copies `version.txt` even without `.git`, enforces `yandex-music[crypto]>=3.2.0` and both `SHA256SUMS` entries for `yamdl_native`, and fails closed without a controlling TTY unless `--allow-plaintext-backup` or `BACKUP_ENC_PASS_FILE` is set. `yadal-debian.yml` publishes immutable auto-incremented `-rN` tags without `--clobber`.
