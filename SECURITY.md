# Security & Privacy Policy

## 1. Credential Handling & Per-User Encryption at Rest
- **Navidrome Passwords:** Plaintext passwords are **never** stored on disk. During login or re-authentication, the password is used once in RAM to compute `MD5(password + salt)` for the Subsonic API (`ND_TOKEN` + `ND_SALT`) and immediately discarded.
- **Per-User Key Derivation (`HKDF-SHA256`):** Each user's tokens and downloader sessions are encrypted using Fernet with a unique key derived via `HKDF-SHA256(master_key, salt=username)` from `state/.master.key` (`chmod 0600`, owned by `SVC_USER`).
- **Encrypted Storage (`state/users/<username>/`):**
  - `yadal`: `yadal_session.enc` (`0600`, encrypted TIDAL OAuth session)
  - `yamdl`: `yamdl_token.enc` (`0600`, encrypted Yandex Music OAuth token)
  - `gamdl`: `gamdl_auth.enc` (`0600`, encrypted Apple Account device/session state)
  - Legacy plaintext `session.json` / `apple-auth.json` files (including `config*/yadal/session.json`) are automatically encrypted on startup/migration and deleted from disk.
- **Ephemeral RAM Execution (`/dev/shm`):** When `yadal` or `gamdl` runs, the session is decrypted into a `chmod 0700` temporary directory in `/dev/shm` (RAM-backed `tmpfs`), re-encrypted if refreshed by the CLI, and immediately deleted in `finally`.

## 2. Third-Party Downloader Credential Processing
- **TIDAL (`yadal` — https://codeberg.org/tomkoid/yadal):** Official TIDAL PKCE OAuth flow via `pty`. You sign in directly on `login.tidal.com` and paste the redirect URL.
- **Yandex Music (`yamdl` — https://github.com/Stmol/yandex-music-downloader & `yandex-music-api` — https://github.com/MarshalX/yandex-music-api):** Official Yandex OAuth Device Flow. Only the resulting `access_token` is encrypted and stored.
- **Apple Music (`gamdl` — https://github.com/glomatico/gamdl):** Interactive `gamdl auth` via `pty`. Apple password/2FA are passed directly to stdin and never logged or stored.

## 3. Threat Model & Host Root Limitation
- **Host `root` Access:** On Linux, `root` can inspect process memory (`/proc/<pid>/mem`) while a background `cron` or worker job is running. Because scheduled rotation runs unattended, the service must be able to decrypt sessions at runtime using `state/.master.key`. Encrypting sessions at rest + using `/dev/shm` protects against disk/backup leaks and casual inspection, not against an active malicious `root` user.
- **Unique User Directories:** `safe_username()` encodes non-ASCII usernames with a SHA-256 suffix so different users never collide on disk.

## 4. Library & Filesystem Protection
- **Two-Level Deletion Guard:** `daily_discovery.py` can only move or delete files inside the user's confirmed `discovery_dir` that are registered in SQLite `managed_files` for that user.
- **Symlink Safety:** `managed_files` tracks the symlink path itself (without dereferencing the target), so cross-user symlinks never overwrite the original owner or delete external files.
- **Permissions (`1775`) & Rollback:** Storage setup applies sticky bit `1775` only after confirmation. On error, permissions roll back; pre-existing directories are never deleted.
- **`navidrome.db`:** Opened strictly in Read-Only URI mode (`?mode=ro`).