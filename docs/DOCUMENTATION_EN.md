# Daily Discovery for Navidrome — Technical Documentation (EN)

> **🤖 AI / Vibe-Coding Notice:** This project was originally scaffolded with AI assistance (vibe-coding) and subsequently engineered, debugged, and tested on production Linux systems by humans. Backups are strongly encouraged (`--restore` is built in).

> **⚖️ Legal Notice regarding Third-Party Services & DRM:**  
> Daily Discovery is **NOT** a DRM circumvention tool, protection bypass utility, or Terms-of-Service violator. It is a self-hosted media orchestrator for Navidrome with optional adapters for external utilities (`yadal`, `yamdl`, `gamdl`). No DRM keys (`.wvd`/`.prd`), copyrighted audio content, or hardcoded client tokens are distributed with this software. Using third-party downloader adapters **may violate** the Terms of Service of TIDAL, Yandex Music, or Apple Music, potentially causing account restrictions. **Where possible**, use separate/secondary accounts. See [SECURITY.md](../SECURITY.md).

---

## 1. Architectural Overview & System Components

Daily Discovery orchestrates local Subsonic/Navidrome libraries, ListenBrainz collaborative filtering (CF), MusicBrainz recording metadata, and pluggable external downloaders.

```mermaid
flowchart TB
    subgraph ClientLayer [Client & Network Layer]
        Browser[Desktop / Mobile Browser]
        Proxy[Nginx Reverse Proxy / SSL Termination]
    end

    subgraph ServiceLayer [Application Runtime (/opt/daily_discovery)]
        FastAPI[FastAPI Web Portal / web_panel.py :8765]
        WorkerThread[Background Task Worker / dd-worker]
        WarmupThread[ListenBrainz Warm-Up Thread / dd-lb-warmup]
        TimerCron[Systemd Timer *:0/20 & Weekly Cron]
    end

    subgraph StorageLayer [Persistence & Execution Enclaves]
        SQLite[(SQLite WAL Database / daily_discovery.db)]
        RAMFS[Ephemeral Encrypted Enclave / /dev/shm 0700]
        MusicStorage[Music Library Storage / 1775 Sticky Bit]
    end

    subgraph ExternalServices [External Integrations]
        Navidrome[Navidrome Server / Subsonic REST API]
        ListenBrainz[ListenBrainz API / cf & submit-listens]
        MusicBrainz[MusicBrainz Web Service / WS2]
        Nextcloud[Nextcloud Instance / occ files:scan]
        Downloaders[CLI Adapters / yadal, yamdl, gamdl]
    end

    Browser -->|HTTPS| Proxy
    Proxy -->|HTTP + Rate Limits| FastAPI
    FastAPI -->|SSO / JWT Verify| Navidrome
    FastAPI -->|Enqueue Jobs / Queries| SQLite
    FastAPI -->|Wake Worker| WorkerThread
    FastAPI -->|Wake Warm-Up| WarmupThread
    
    WorkerThread -->|Consume Jobs| SQLite
    WorkerThread -->|Execute Python Scripts| TimerCron
    TimerCron -->|daily_discovery.py| Navidrome
    TimerCron -->|daily_discovery.py| MusicStorage
    TimerCron -->|mb_prefetch.py| ListenBrainz
    TimerCron -->|mb_prefetch.py| MusicBrainz
    
    WorkerThread -->|Run Downloads| Downloaders
    Downloaders -->|Decrypt Auth Token| RAMFS
    RAMFS -.->|HKDF-SHA256 Encrypted| SQLite
    WorkerThread -->|Trigger OCC Scan| Nextcloud
    WarmupThread -->|Import Listens Batch| ListenBrainz
```

---

## 2. Operating Modes (`full` vs `downloaders_only`)

The platform supports two deployment profiles selected via `APP_MODE` in `.env`:

| Capability | Full Mode (`APP_MODE="full"`) | Standalone Mode (`APP_MODE="downloaders_only"`) |
|---|:---:|:---:|
| **Authentication** | Navidrome SSO (JWT verification via Subsonic API) | Built-in local auth (`scrypt` password hashing + SHA-256 tokens) |
| **Playlist Generation (`Daily Discovery 1..3`)** | ✅ Fully automated with rotation & feedback | ❌ Disabled (API returns HTTP 409) |
| **ListenBrainz CF Recommendations & Weekly** | ✅ Enabled (`LB Weekly Exploration / Jams`) | ❌ Disabled |
| **ListenBrainz History Warm-Up** | ✅ Dedicated daemon thread & history importer | ❌ Disabled |
| **MusicBrainz Cache Prefetcher** | ✅ Configurable 12h interval + timer | ❌ Disabled (`systemd.timer` stopped) |
| **Direct & One-Click ZIP Media Download** | ✅ Yes (`music`, `Various`, `Various Albums`, `zip`) | ✅ Yes |
| **Single-Service Catalog Search** | ✅ Yes (TIDAL, Yandex Music, Apple Music) | ✅ Yes |
| **Nextcloud `occ files:scan` Integration** | ✅ Yes (per-user paths & presets) | ✅ Yes |
| **Multi-User Profiles & 5 Responsive Themes** | ✅ Yes | ✅ Yes (local accounts managed by admin) |

### Built-in Local Authentication (`local_auth.py`)
In `downloaders_only` mode, users are authenticated locally:
- **Password Hashes:** Computed using `hashlib.scrypt(password, salt=16_bytes, n=16384, r=8, p=1, dklen=32)` and verified using constant-time `hmac.compare_digest`. Hashes are stored in SQLite `local_auth`. Plaintext passwords never touch disk.
- **Session Tokens:** When logging in, the server generates a 256-bit cryptographic token (`secrets.token_urlsafe(32)`). Only the **SHA-256 hash** of this token is stored in `local_sessions`, bound to an expiration timestamp (`LOCAL_SESSION_TTL_HOURS`, default 168h).
- **Password Management & Reset:** Users can change their password in the Web UI via `POST /api/auth/change-password` (revoking all other sessions). Administrators can reset passwords via CLI (`sudo bash install.sh --reset-admin-password`) or create/delete local accounts via `/api/admin/local-users`.

### Upgrading Standalone to Full Navidrome SSO (`--activate-navidrome`)
To migrate an existing standalone installation to full Navidrome mode:
```bash
sudo bash /opt/daily_discovery/install.sh --update --activate-navidrome
```
1. Initiates interactive Navidrome credentials and Subsonic token verification.
2. Updates `.env` (`APP_MODE="full"`).
3. If the local administrator username differs from the Navidrome admin username, `migrate_user_identity(old_user, new_user)` automatically decrypts provider session files (`yadal_session.enc`, `yamdl_token.enc`, `gamdl_auth.enc`) with the old user's `HKDF` key and re-encrypts them using the new user's `HKDF` key, while preserving configured storage directories.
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
    job_id TEXT PRIMARY KEY,                    -- lbw_<8_hex>
    username TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'text',        -- text | file | fav:navidrome | fav:yadal | fav:yamdl
    status TEXT NOT NULL DEFAULT 'queued',      -- queued | running | done | error | cancelled | interrupted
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
    playlist_id TEXT NOT NULL DEFAULT '',       -- Navidrome unique playlist UUID/ID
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

CREATE TABLE global_library_index (
    norm TEXT NOT NULL,
    artist_norm TEXT NOT NULL DEFAULT '',
    file_path TEXT NOT NULL PRIMARY KEY,
    dev_id INTEGER NOT NULL DEFAULT 0,          -- st_dev for hardlink compatibility
    size_bytes INTEGER NOT NULL DEFAULT 0,
    updated_at REAL NOT NULL DEFAULT 0.0
);
CREATE INDEX idx_global_norm ON global_library_index(norm);

CREATE TABLE jobs_queue (
    job_id TEXT PRIMARY KEY,
    username TEXT NOT NULL,
    job_type TEXT NOT NULL,                     -- discovery_run | provider_download | nextcloud_scan
    payload_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'queued',      -- queued | running | done | done_scan_failed | ready | downloading | downloaded | expired | interrupted | error | cancelled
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
```

---

## 4. Core Workflows & Logic

### 4.1. Discovery Playlist Generation & Two-Level Playlist Guard
`daily_discovery.py` rotates `Daily Discovery 1`, `Daily Discovery 2`, and `Daily Discovery 3`.

```mermaid
sequenceDiagram
    autonumber
    participant D as daily_discovery.py
    participant DB as SQLite DB
    participant ND as Navidrome (Subsonic API)
    participant FS as Local Filesystem

    D->>DB: Check service_active & dirs_confirmed
    D->>ND: getNowPlaying (check active tracks)
    D->>ND: search3 (page all discovery_dir songs)
    D->>FS: Feedback Loop: move starred -> Various, unlink expired -> delete
    D->>FS: Enforce Quota (FIFO eviction of unstarred files)
    D->>DB: Read playlist_state (resolve saved playlist_id)
    D->>ND: getPlaylists (filter owner == username)
    Note over D,ND: Two-Level Guard: verify ID matches playlist_state AND owner
    alt Playlist missing or not owned
        D->>ND: createPlaylist(name, public=false)
        D->>ND: updatePlaylist(public=false)
        D->>DB: Save playlist_id in playlist_state
    end
    D->>DB: resolve_effective_playlist_params(username)
    D->>ND: getRandomSongs (pool local tracks)
    D->>ND: Sync Weekly Exploration & Jams (search3 strict match)
    D->>FS: Fill tracks: Local pool + Deduplication (os.link) + Downloaders
    D->>ND: sync_playlist (updatePlaylist chunked)
    D->>DB: Update playlist_state & jobs_queue (progress_pct=100)
```

#### Two-Level Playlist Ownership Guard
To prevent administrators from inadvertently modifying other users' playlists with matching names (e.g., `Daily Discovery 1`), `daily_discovery.py`:
1. Fetches playlists via `getPlaylists` and strictly filters by `owner.casefold() == nd_user.casefold()`.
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

### 4.2. MusicBrainz / ListenBrainz Prefetch State Machine (`mb_prefetch.py`)

`mb_prefetch.py` caches recording metadata and ISRCs from MusicBrainz WS2.

```mermaid
stateDiagram-v2
    [*] --> IdleTick: Systemd Timer (*:0/20)
    IdleTick --> CheckLock: Evaluate flock(LOCK_FILE)
    CheckLock --> ExitLocked: Lock held by daily_discovery.py
    CheckLock --> CheckMode: Acquired lock
    
    CheckMode --> ExitStandalone: APP_MODE == downloaders_only
    CheckMode --> EvaluateBackoff: APP_MODE == full
    
    EvaluateBackoff --> WaitRetryQueue: now < retry_after (GLOBAL_503 active)
    EvaluateBackoff --> EvaluateInterval: retry_queue empty
    
    EvaluateInterval --> IntervalActive: elapsed < interval_hours & not requested
    EvaluateInterval --> StartRun: elapsed >= interval_hours OR requested == 1
    
    StartRun --> FetchListenBrainz: Query CF recommendations per user
    FetchListenBrainz --> HandleUserErrors: Permanent errors (400/401/403/404) -> Log WARN, continue other users
    FetchListenBrainz --> HandleTransientErrors: Network/Rate limit -> Set lb_retry_after (exponential backoff)
    
    FetchListenBrainz --> QueryMusicBrainz: Resolve missing MBIDs (batch_size=25)
    QueryMusicBrainz --> Hit503: HTTP 503 x-ratelimit-who == global
    Hit503 --> RecordBackoff: Set retry_queue & streak backoff
    
    QueryMusicBrainz --> SaveEntries: Write resolved entries to mb_cache
    SaveEntries --> CheckFullSuccess: All MBIDs resolved & no transient errors?
    
    CheckFullSuccess --> ResetCycle: Yes -> Set last_success_at = now, clear requested, reset streaks
    CheckFullSuccess --> KeepPending: No (remaining queue or transient failure) -> Keep interval timer intact
    
    ResetCycle --> [*]
    KeepPending --> [*]
    WaitRetryQueue --> [*]
    IntervalActive --> [*]
```

- **Interval:** Defaults to 12 hours (`MB_PREFETCH_INTERVAL_HOURS`), configurable between 1 and 168 hours via `POST /api/admin/prefetch`.
- **Full-Success Gating:** The 12-hour interval begins **only** when all batches, rest items, and deferred transient errors have been completely resolved without MusicBrainz `GLOBAL_503` or ListenBrainz network failures.
- **Immediate First Run:** Activating recommendations triggers an immediate non-blocking execution (`mb_prefetch_requested = "1"`), respecting active backoffs.
- **Forced Run:** Administrators can execute an immediate run via `POST /api/admin/prefetch/run` (`mb_prefetch.py --force`).

### 4.3. Single-Service Search Workflow
Accessible in the collapsible **Advanced: Search in service** block above the media download form:
1. User selects provider (`yadal`, `yamdl`, or `gamdl`) and item type (`track` or `album`).
2. Input query is submitted to `GET /api/providers/{provider}/search?q=...&type=...`.
3. Client-side search requests are rate-limited to 30 requests/minute/user.
4. Provider executes search:
   - **`yadal`:** Direct TIDAL API (`search/tracks` or `search/albums`) using user's encrypted session without rotating the background session index.
   - **`yamdl`:** `Client(token).search(query, type_=...)` via `yandex-music-api`.
   - **`gamdl`:** Public iTunes Search API (`https://itunes.apple.com/search?media=music&entity=...`), using `GAMDL_STOREFRONT` (or `TIDAL_COUNTRY` fallback).
5. Output URLs are sanitized against a domain allowlist.
6. Clicking **Download** in the results table populates `#dl-provider` and `#tidal-url` and triggers the standard atomic download flow.

### 4.4. ListenBrainz History Warm-Up (`lb_warmup.py`)
Runs on a dedicated daemon thread (`dd-lb-warmup`) and separate SQLite tables (`lb_warmup_jobs`, `lb_warmup_items`):
1. **Inputs:** Text list, playlist file (`.m3u`, `.m3u8`, `.txt`, `.csv`, `.json` <= 5 MB), or user favorites from Navidrome (`getStarred2`), TIDAL (`/favorites/tracks`), or Yandex Music (`users_likes_tracks`).
2. **Deduplication:** Normalizes `Artist - Title` strings; duplicates are discarded before database insertion.
3. **Transmission:** Submits listens in batches of 50 to `https://api.listenbrainz.org/1/submit-listens` with `listen_type: "import"`, generating unique, descending historical timestamps.
4. **Rate Limits & Fault Tolerance:** Evaluates `X-RateLimit-Remaining` and `X-RateLimit-Reset-In`, sleeps on backoff, and tracks progress per item. Supports live cancellation via `POST /api/lb/warmup/jobs/{job_id}/cancel`.

---

## 5. Security Architecture & Credential Isolation

```mermaid
flowchart LR
    subgraph MasterKeyStorage [Filesystem 0600]
        MKFile[.master.key / DD_MASTER_KEY_FILE]
    end

    subgraph Derivation [RAM Key Derivation]
        HKDF[HKDF-SHA256 Salt = Username]
        FernetKey[Per-User Fernet Key]
    end

    subgraph UserEncryptedFiles [state/users/username/ 0600]
        YadalEnc[yadal_session.enc]
        YamdlEnc[yamdl_token.enc]
        GamdlEnc[gamdl_auth.enc]
    end

    subgraph RAMExecution [Enclave /dev/shm 0700]
        SessionTmp[Decrypted session.json / apple-auth.json]
        Process[Downloader CLI Process / start_new_session]
    end

    MKFile -->|Master Secret| HKDF
    HKDF --> FernetKey
    FernetKey -->|Decrypt on demand| SessionTmp
    UserEncryptedFiles -->|Ciphertext| FernetKey
    SessionTmp -->|Passed via CLI flag| Process
    Process -->|Write-back refreshed token| SessionTmp
    SessionTmp -->|Re-encrypt on exit| FernetKey
    FernetKey -->|Save Ciphertext| UserEncryptedFiles
    RAMExecution -.->|shutil.rmtree in finally| Destroyed((Purged))
```

- **Per-User Encryption at Rest:** Every secret is encrypted using Fernet with keys derived via `HKDF-SHA256(master_key, salt=username.encode())`.
- **Ephemeral RAM Execution:** Decrypted credentials exist exclusively in `/dev/shm` temporary directories (`0700`), locked per user with `flock`. If `/dev/shm` is unavailable, disk fallback issues a warning (or fails closed if `DD_REQUIRE_SHM=1`).
- **Secret Redaction:** `redact_secrets()` masks bearer tokens, Subsonic salts, passwords, and URLs across all logs and CLI streams.
- **Process Group Isolation:** Downloader processes are launched with `start_new_session=True` and terminated via `os.killpg(proc.pid, signal.SIGKILL)` on timeouts.
- **Separated Master Key Backups:** `install.sh` excludes `.master.key*` from snapshot tarballs and exports keys independently to `/var/backups/daily_discovery/keys/` (`0600`, `root:root`).

---

## 6. Complete Environment Variables Reference (`.env`)

| Variable | Default | Purpose & Constraints |
|---|---|---|
| `APP_MODE` | `full` | `full` (Navidrome SSO + Playlists + Discovery) or `downloaders_only` (standalone local auth). |
| `SVC_USER` | `navidrome` | Unprivileged system user running systemd services and owning state directories. |
| `LOCAL_SESSION_TTL_HOURS` | `168` | Session duration (hours) for local authentication tokens in standalone mode. |
| `UI_LANG` | `en` | Default UI & backend log language (`en` or `ru`). |
| `LANG` / `LC_ALL` | `C.UTF-8` | System locale (`ru_RU.UTF-8` when Russian is selected). |
| `STATE_DIR` | `/opt/daily_discovery/state` | Directory containing SQLite DB, job directories, and per-user state. |
| `DB_FILE` | `$STATE_DIR/daily_discovery.db` | Path to the SQLite database file. |
| `DD_MASTER_KEY_FILE` | `$STATE_DIR/.master.key` | Custom path to the 32-byte Fernet master encryption key. |
| `DD_REQUIRE_SHM` | `0` | If `1`, fails closed instead of falling back to disk temp when `/dev/shm` is unavailable. |
| `LOGS_DIR` | `/opt/daily_discovery/logs` | Directory containing application logs. |
| `LOG_FILE` | `$LOGS_DIR/daily_discovery.log` | Primary operational and `[DL_RAW]` log file. |
| `STATE_LOCK` | `$STATE_DIR/daily_discovery.lock` | Inter-process `flock` file for rotation and prefetch operations. |
| `NAVIDROME_URL` | `http://127.0.0.1:4533` | Internal URL for the Navidrome server. |
| `NAVIDROME_DB_PATH` | `""` | Optional host path to `navidrome.db` (opened strictly read-only `?mode=ro`). |
| `NAVIDROME_PUBLIC_URL` | `""` | Optional public URL override for the Navidrome desktop shortcut. |
| `ND_USER` / `ND_TOKEN` / `ND_SALT` | `admin` / `""` / `""` | System Subsonic credentials for admin-level `startScan` operations. |
| `NOW_PLAYING_MAX_MINUTES` | `15` | Window for considering tracks actively playing in Navidrome. |
| `SCAN_WAIT_SEC` | `10` | Grace period (seconds) following a Navidrome scan trigger. |
| `SSO_AUTO_ALLOW` | `0` | If `1`, auto-provisions non-admin Navidrome SSO accounts; if `0`, requires admin approval. |
| `DEFAULT_USER_QUOTA_GB` | `5.0` | Default discovery directory quota for newly registered users (`0` = unlimited). |
| `TOTAL_TRACKS` | `150` | Fallback default track count for discovery playlists. |
| `MAX_PER_ARTIST` | `3` | Fallback default maximum tracks per artist in playlists (`0` = unlimited). |
| `RETENTION_DAYS` | `30` | Days unstarred tracks remain in `DailyDiscovery` before eviction. |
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
| `YADAL_BIN` | `/usr/local/bin/yadal` | Path to the `yadal` executable. |
| `YADAL_QUALITY` | `hi-res` | TIDAL target quality (`hi-res`, `lossless`, `high`, `low`). |
| `TIDAL_COUNTRY` | `US` | Storefront country code fallback for TIDAL. |
| `TIDAL_TOKEN` | `""` | Optional user-supplied fallback search token (empty by default). |
| `YADAL_TIMEOUT_SEC` | `120` | Timeout per track download operation. |
| `YADAL_BATCH_SIZE` | `6` | Tracks downloaded before initiating a batch pause. |
| `YAMDL_BIN` | `/usr/local/bin/yamdl` | Path to the `yamdl` executable. |
| `YAMDL_FORMAT` | `flac` | Target format for Yandex Music downloads (`flac` or `mp3`). |
| `YAMDL_PROXY` | `""` | Optional HTTP/HTTPS/SOCKS5 proxy for Yandex Music queries. |
| `GAMDL_BIN` | `.../venv/bin/gamdl` | Path to the `gamdl` executable. |
| `GAMDL_ENABLED` | `0` | Flag indicating whether Apple Music support is enabled. |
| `GAMDL_CODEC_PRIORITY` | `alac,aac` | Preferred audio stream codec priority for Apple Music downloads. |
| `GAMDL_DRM_FALLBACK` | `auto` | DRM decryption engine preference (`auto`, `widevine`, `playready`). |
| `GAMDL_STOREFRONT` | `""` | Storefront country code for Apple Music searches (falls back to `TIDAL_COUNTRY`). |
| `PROVIDER_PRIORITY` | `yadal,yamdl,gamdl` | Default fallback order for music providers. |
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

## 7. REST API Reference

All requests requiring authentication must pass the Bearer token in the `X-ND-Token` or `Authorization: Bearer <token>` header.

### 7.1. Authentication & System Core
| Endpoint | Method | Access | Description |
|---|---|---|---|
| `/` | `GET` | Public | Serves `index.html`. |
| `/static/{file_path}` | `GET` | Public | Serves static assets (`styles.css`, `app.js`, `favicon.svg`). |
| `/api/auth/login` | `POST` | Public | Form login. Returns `{ok, token, username, is_admin, app_mode}`. Rate-limited. |
| `/api/auth/logout` | `POST` | Authenticated | Revokes local session token hash (standalone mode). |
| `/api/auth/me` | `GET` | Authenticated | Returns `{ok, username, is_admin, app_mode, app_version}`. |
| `/api/auth/change-password` | `POST` | User (Standalone) | Updates local password, revoking older active sessions. |
| `/api/config` | `GET` | Authenticated | System configuration, disk space, quotas, provider statuses, and effective playlist parameters. |
| `/api/settings/lang` | `POST` | Authenticated | Updates UI language preference (`en` or `ru`). |
| `/api/settings/theme` | `POST` | Authenticated | Updates UI theme preference (`retro`, `light`, `dark`, `metro`, `y2k`). |
| `/api/navidrome/reauth` | `POST` | User (Full) | Regenerates user's Subsonic API token and salt using submitted password. |

### 7.2. Playlist Management & Parameters
| Endpoint | Method | Access | Description |
|---|---|---|---|
| `/api/user/playlist-settings` | `POST` | User (Full) | Saves custom parameters (`total_tracks`, `max_per_artist`, `local_pct`). Clamped to server limits. |
| `/api/admin/playlist-limits` | `POST` | Admin (Full) | Sets global server limits (`max_total`, `max_per_artist`, `max_rec_pct`). |
| `/api/user/profile` | `POST` | Authenticated | Updates ListenBrainz username, token, and provider priority list. |
| `/api/user/activate` | `POST` | User (Full) | Creates storage directories (`1775`), confirms permissions, and enables discovery service. |
| `/api/user/deactivate` | `POST` | User (Full) | Pauses discovery runs without deleting existing media files. |
| `/api/rebuild` | `POST` | User (Full) | Enqueues background discovery playlist rotation (`init=0\|1`, `dry_run=0\|1`, `no_download=0\|1`). |

### 7.3. Media Search & Downloader
| Endpoint | Method | Access | Description |
|---|---|---|---|
| `/api/providers/{provider}/search` | `GET` | Authenticated | Searches selected provider (`yadal`, `yamdl`, `gamdl`) for `track` or `album`. Rate-limited (30/min). |
| `/api/tidal/download` | `POST` | Authenticated | Enqueues download (`url`, `target`, `provider`, `folder_name`). |
| `/api/tidal/jobs` | `GET` | Authenticated | Lists recent provider download jobs for user. |
| `/api/tidal/status/{job_id}` | `GET` | Authenticated | Returns state and one-time download ticket for completed ZIP packaging. |
| `/api/tidal/zip/{job_id}` | `GET` | Ticket | Streams generated ZIP archive with 120s grace period. |

### 7.4. Provider Authentication Workflows
| Endpoint | Method | Access | Description |
|---|---|---|---|
| `/api/providers/yadal/auth/{start,input,status}` | `POST/GET`| Authenticated | Manages interactive TIDAL PKCE OAuth terminal session. |
| `/api/providers/yamdl/auth/{start,status}` | `POST/GET`| Authenticated | Initiates and polls Yandex Music Device Flow. |
| `/api/providers/gamdl/auth/session/{start,submit,cancel,status}` | `POST/GET`| Authenticated | Direct Apple Account API sign-in (Option B: RAM-only 2FA flow). |
| `/api/providers/gamdl/auth/pair/start` | `POST` | Authenticated | Generates single-use 10-minute pairing token for local authentication (Option A). |
| `/api/providers/gamdl/auth/import` | `POST` | Authenticated / Token | Validates and encrypts an uploaded `apple-auth.json` snapshot (<= 16 MB). |
| `/api/providers/gamdl/auth/verify` | `POST` | Authenticated | Checks validity and active subscription status of saved `gamdl` session without prompting. |
| `/api/providers/gamdl/auth/{start,input,status}` | `POST/GET`| Authenticated | Deprecated legacy PTY terminal flow for `gamdl`. |

### 7.5. ListenBrainz Warm-Up & Prefetch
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

### 7.6. System Diagnostics & Jobs Monitoring
| Endpoint | Method | Access | Description |
|---|---|---|---|
| `/api/jobs` | `GET` | Authenticated | Unified list of all tasks (`discovery_run`, `provider_download`, `nextcloud_scan`, `lb_warmup`). |
| `/api/jobs/{job_id}/cancel` | `POST` | Authenticated | Cancels a queued job in the main queue or an active warm-up job. |
| `/api/logs` | `GET` | Authenticated | Streams backwards-scanned application logs (redacted for non-admins). |
| `/api/nextcloud/scan` | `POST` | Authenticated | Triggers an asynchronous Nextcloud `occ files:scan` job. |
| `/api/admin/overview` | `GET` | Admin | Comprehensive status: users, jobs, disk stats, prefetch metrics, OCC presets. |
| `/api/admin/user` | `POST` | Admin | Updates user flags, quotas, custom storage paths, and playlist overrides. |
| `/api/admin/local-users` | `GET/POST`| Admin (Standalone) | Manages local user accounts. |
| `/api/admin/local-users/{target}` | `DELETE` | Admin (Standalone) | Deletes a local user account. |
| `/api/debug/toggle` | `POST` | Admin | Toggles verbose debug logging. |
| `/api/debug/diagnostics` | `GET` | Admin | Runs an environmental diagnostic check (`Python`, `systemd`, `git`, locks). |

---

## 8. Frontend Layout & Theme System

### 8.1. Responsive Desktop & Mobile Design
- **Desktop Grid (Modern Themes):** Two-column layout with natural page scrolling. The left column houses the primary **Control Portal** (`#main-window`), while the right column stacks the dedicated **Downloader & Search Window** (`#downloader-window`) directly above the **Execution Log** (`#logs-window`).
- **Mobile Navigation Drawer (`<= 720px`):** On Material and Metro themes, the bottom taskbar is replaced with a top bar and a slide-out navigation drawer (`☰`). Retro XP and Y2K themes maintain compact, non-overlapping bottom footers.
- **Scroll Chaining:** Log boxes scroll internally while allowing natural touch and mouse-wheel scroll propagation to the parent viewport (`overscroll-behavior: auto`).

### 8.2. Theme Specifications
1. **Retro XP (`theme-retro`):** Windows XP desktop recreation. On viewports `> 720px`, the desktop wallpaper remains locked (`overflow: hidden`) with floating, draggable, minimizable windows.
2. **Material Light (`theme-light`):** Google Material You (M3) design tokens with outlined inputs, pill buttons, filled containers, and assist chips.
3. **Material Dark (`theme-dark`):** Dark M3 implementation utilizing tonal elevation (higher Z-index layers use progressively lighter container surfaces rather than shadows).
4. **Metro Light (`theme-metro`):** Flat typography-centric design inspired by Windows Phone and Windows 8. 0px corner radii, Segoe WP typography, live status tiles with subtle tilt/pulse animations, and clean monochrome borders.
5. **Y2K / Frutiger Aero (`theme-y2k`):** Playful retro-futuristic aesthetic featuring animated neon gradients, chrome borders, gel buttons, and a bottom Winamp-inspired CRT-LCD log panel.

---

## 9. Management, Backups & Maintenance

### 9.1. Maintenance CLI Commands
All operational flags are handled via `install.sh`:
```bash
# Verify systemd units, timers, cron, database integrity, and binaries
sudo bash install.sh --check

# Execute a safe, non-mutating rotation simulation
sudo bash install.sh --dry-run

# Update to latest GitHub release with automated rollback on failure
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

### 9.2. Snapshot Backups & Restore
Daily Discovery automatically retains the **3 most recent snapshots** in `/var/backups/daily_discovery/snapshots/`.
- **Database Backup:** Uses the online SQLite Backup API to generate consistent `db.sqlite` snapshots without locking the operational database.
- **Master Key Isolation (`DDN-02`):** Encryption keys are strictly excluded from snapshot archives and written to `/var/backups/daily_discovery/keys/.master.key.<timestamp>` (`0600`, `root:root`).
- **Restore:** Run `sudo bash install.sh --restore` to select and restore a previous snapshot. The procedure verifies SQLite integrity, verifies and restores dependency packages via `pip check`, safely manages temporary keys with `RETURN` traps, and restarts systemd services.