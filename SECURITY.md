# Security & Privacy Policy

## 1. Credential Handling & Storage
- **Navidrome Passwords:** Plaintext passwords are **never** stored on disk. During login or re-authentication, the password is used once in RAM to compute `MD5(password + salt)` for the Subsonic API (`ND_TOKEN` + `ND_SALT`) and immediately discarded.
- **Encryption at Rest:** User tokens (`nd_token`, `nd_salt`, `lb_token`, `yamdl` OAuth token) are encrypted using symmetric Fernet (`cryptography`) with an auto-generated master key at `state/.master.key` (`chmod 0600`, owned by `SVC_USER`).
- **Configuration File (`.env`):** Stored with `chmod 0600`, owned by `SVC_USER`. Anyone with `root` or `SVC_USER` privileges on the host can read `.env` and `state/.master.key`.
- **Per-User Isolation:** Downloader sessions and tokens are isolated in `state/users/<username>/`:
  - `yadal`: `session.json` (`0600`)
  - `yamdl`: `yamdl_token.enc` (`0600`, encrypted)
  - `gamdl`: `apple-auth.json` (`0600`, Apple device/session token only; Apple password is never saved)

## 2. Third-Party Downloader Credential Processing
When authenticating via the Web UI (`Downloaders Auth` tab), credentials are processed strictly by the respective upstream tools:
- **TIDAL (`yadal` — https://codeberg.org/tomkoid/yadal):** Official TIDAL PKCE OAuth flow. You sign in directly on `login.tidal.com` and paste the redirect URL into the local `yadal` process via `pty`.
- **Yandex Music (`yamdl` — https://github.com/Stmol/yandex-music-downloader & `yandex-music-api` — https://github.com/MarshalX/yandex-music-api):** Official Yandex OAuth Device Flow. You enter a one-time code on Yandex's verification page; only the resulting OAuth `access_token` is encrypted and stored.
- **Apple Music (`gamdl` — https://github.com/glomatico/gamdl):** Interactive `gamdl auth` via `pty`. Your Apple ID/password/2FA code are passed directly to `gamdl` stdin and never logged or persisted; `gamdl` stores only the Apple Account device session (`apple-auth.json`).

## 3. Confidentiality & Operational Risks
- **Host Access:** Users with `root` or `SVC_USER` shell access can inspect process memory, `.env`, and `state/.master.key`. Do not share `state/`, `.env`, or `logs/` publicly.
- **CLI Arguments:** When `yamdl` is invoked with `--token` or `--proxy`, arguments may briefly appear in `ps` output on the host.
- **Debug Mode (`LOG_LEVEL=DEBUG`):** Debug logs may include API response details and subprocess output. Disable Debug mode in production after troubleshooting.

## 4. Library & Filesystem Protection
- **Two-Level Deletion Guard:** `daily_discovery.py` can **only** move or delete files that are:
  1. Regular files inside the user's confirmed `discovery_dir` (no symlinks escaping root), **AND**
  2. Explicitly registered in the SQLite `managed_files` table for that user.
- **Main Library Safety:** Files in `music_root`, `various_dir`, and `various_albums_dir` are never deleted by the rotator.
- **Permissions (`1775`) & Rollback:** Storage setup applies sticky bit `1775` only after user confirmation. On error, permissions roll back; pre-existing directories are never deleted.
- **`navidrome.db`:** Opened strictly in Read-Only URI mode (`?mode=ro`) solely to suggest library paths.
