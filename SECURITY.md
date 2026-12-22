# Security & Privacy Policy

## 1. Credential Handling & Per-User Encryption at Rest
- **Navidrome Passwords:** Plaintext passwords are **never** stored on disk. During login or re-authentication, the password is used once in RAM to compute `MD5(password + salt)` for the Subsonic API (`ND_TOKEN` + `ND_SALT`) and immediately discarded.
- **Per-User Key Derivation (`HKDF-SHA256`):** Each user's tokens and downloader sessions are encrypted using Fernet with a unique key derived via `HKDF-SHA256(master_key, salt=username)` from `state/.master.key` (or `DD_MASTER_KEY_FILE`, `chmod 0600`, owned by `SVC_USER`).
- **Encrypted Storage (`state/users/<username>/`):**
  - `yadal`: `yadal_session.enc` (`0600`, encrypted TIDAL OAuth session)
  - `yamdl`: `yamdl_token.enc` (`0600`, encrypted Yandex Music OAuth token)
  - `gamdl`: `gamdl_auth.enc` (`0600`, encrypted Apple Account device/session state)
  - Legacy plaintext `session.json` / `apple-auth.json` files (including `config*/yadal/session.json`) are automatically encrypted on startup/migration (or force-overwritten via `install.sh --reniew-session`) and deleted from disk.
- **Ephemeral RAM Execution (`/dev/shm`):** When `yadal` or `gamdl` runs, the session is decrypted into a `chmod 0700` temporary directory in `/dev/shm` (RAM-backed `tmpfs`), re-encrypted if refreshed by the CLI, and immediately deleted in `finally`.

## 2. Third-Party Downloader Credential Processing
- **TIDAL (`yadal` — https://codeberg.org/tomkoid/yadal):** Official TIDAL PKCE OAuth flow via `pty`. You sign in directly on `login.tidal.com` and paste the redirect URL.
- **Yandex Music (`yamdl` — https://github.com/Stmol/yandex-music-downloader & `yandex-music-api` — https://github.com/MarshalX/yandex-music-api):** Official Yandex OAuth Device Flow. Only the resulting `access_token` is encrypted and stored.
- **Apple Music (`gamdl` — https://github.com/glomatico/gamdl):** Interactive `gamdl auth` via `pty`. Apple password/2FA are passed directly to stdin and never logged or stored.

## 3. Web Portal Security & Hardening
- **Stored XSS Prevention (`DDN-01`):** Admin tables, status badges, provider auth cards, and ZIP/scan controls are built strictly via DOM APIs (`document.createElement` + `textContent` + `addEventListener`), without unsafe `innerHTML` interpolation.
- **Secret-in-URL Protection:** All HTML forms enforce `method="post" action="javascript:void(0);" onsubmit="return false;"`, credential submit buttons remain `disabled` until JS handlers are bound, password fields clear immediately on submission, and FastAPI middleware (`prefix_middleware`) rejects any request carrying `password`, `pass`, `lb_token`, `token`, `nd_token`, or `secret` in URL query parameters (`HTTP 400`).
- **Least-Privilege Filesystem Permissions:** Application code, `index.html`, `static/*`, and `venv/` are owned by `root:<SVC_GROUP>` (`0750` directories, `0640` files, `0700` for `install.sh` owned by `root:root`). `SVC_USER` can read static/code files without modifying them, and other local OS users have zero access (`o=0`).
- **Admin vs. User Log Isolation:** Full downloader console output (`[DL_RAW]`) is visible only to administrators; regular users see only their own (`[user:<name>]`) summarized entries.
- **Bounded Worker Queue:** `MAX_QUEUE_TOTAL` and `MAX_QUEUE_PER_USER` prevent queue flooding (`HTTP 429`), while completed/old jobs and expired/interrupted ZIP staging directories are pruned automatically.

## 4. Backup Security & Threat Model (`DDN-02`)
- **Separate Master Key Export:** `install.sh` excludes `state/.master.key*` from snapshot archives (`/var/backups/daily_discovery/snapshots/<ts>/app/`) and exports the master key separately into `/var/backups/daily_discovery/keys/.master.key.<ts>` (`chmod 0600`, owned by `root:root`).
- **Threat Model & Host `root` Limitation:**
  - If snapshot archives are synced to remote/external storage, keeping `.master.key` out of the snapshot prevents attackers who obtain only the DB snapshot from decrypting user tokens.
  - However, by default both `/var/backups/daily_discovery/snapshots/` and `/var/backups/daily_discovery/keys/` reside on the same host filesystem under `root`. Move key backups off-host (or to a separate encrypted secret store) if you replicate snapshots externally.
  - On Linux, `root` can inspect process memory (`/proc/<pid>/mem`) while unattended `cron`/worker jobs run. Encryption at rest + `/dev/shm` protects against disk/snapshot leaks and non-privileged inspection, not against an active malicious `root` user.
- **Unique User Directories:** `safe_username()` encodes non-ASCII usernames with a SHA-256 suffix so different users never collide on disk.

## 5. Library & Filesystem Protection
- **Two-Level Deletion Guard:** `daily_discovery.py` can only move or delete files inside the user's confirmed `discovery_dir` that are registered in SQLite `managed_files` for that user.
- **Incomplete Scan & Active Playback Guards:** If `search3` encounters API errors (`incomplete_scan=True`), retention and quota deletions are skipped. Active playback checks protect tracks by `path`, normalized `artist title`, and `active_song_ids` (resolved via `getSong` when `getNowPlaying` omits `path`/tags).
- **Symlink Safety:** `managed_files` tracks the symlink path itself (without dereferencing the target), so cross-user symlinks never overwrite the original owner or delete external files.
- **Permissions (`1775`) & Rollback:** Storage setup applies sticky bit `1775` only after confirmation. On error, permissions roll back; pre-existing directories are never deleted.
- **`navidrome.db`:** Opened strictly in Read-Only URI mode (`?mode=ro`).