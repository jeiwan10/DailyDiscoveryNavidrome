# Security & Privacy Policy

## 0. Terms of Service, Account Risks & Legal Responsibility
- **Project Positioning:** Daily Discovery is **NOT** a DRM circumvention tool, protection bypass utility, or Terms-of-Service violator. It is a self-hosted playlist, library, and workflow orchestration portal for Navidrome with optional pluggable adapters for external third-party utilities (`yadal`, `yamdl`, `gamdl`). No DRM keys (`.wvd`/`.prd`), copyrighted audio content, or hardcoded service client tokens are distributed with this software (`TIDAL_TOKEN` defaults to empty `""`).
- **Third-Party Service Risks:** Using optional third-party downloader adapters **may violate** the Terms of Service of TIDAL, Yandex Music, or Apple Music, or applicable local laws. Possible consequences include:

| Provider | Potential ToS / Platform Risk | Relative Account Risk | Possible Impact |
|---|---|---|---|
| **TIDAL (`yadal`)** | Unofficial client access / local file export may violate TIDAL Terms. | Medium | Token revocation, rate limits, IP restriction, or account suspension. |
| **Yandex Music (`yamdl`)** | Automated/unofficial API access (`yandex-music-api`) may violate Yandex Music Terms. | Medium–High *(linked Yandex ID)* | Token revocation, captcha/rate limits, or restrictions affecting linked **Yandex ID** services. |
| **Apple Music (`gamdl`)** | Third-party client usage / DRM licensing may violate Apple Media Services Terms. | High *(highest of the three)* | 90-day device authorization limits (`failureType=3058`), lockouts, or **Apple Account** suspension (affecting iCloud / purchases). |

- **Practical Mitigation:** **Where possible**, consider using separate/secondary accounts (especially for Yandex ID and Apple Account), respect rate limits, and avoid sharing encrypted session files (`*.enc`) or `apple-auth.json`. Users assume sole responsibility for compliance with service terms and local law.
- **GitHub / Third-Party Binaries Notice:** `yadal` (GPL-3.0, upstream `codeberg.org/tomkoid/yadal`), `yamdl` (MIT), `yandex-music-api` (LGPL-3.0), and `gamdl` (MIT) retain their own licenses and notices. Source builds via Cargo are supported directly in `install.sh`.

## 1. Credential Handling & Per-User Encryption at Rest
- **Navidrome Passwords (`APP_MODE=full`):** Plaintext passwords are **never** stored on disk. During login or re-authentication, the password is used once in RAM to compute `MD5(password + salt)` for the Subsonic API (`ND_TOKEN` + `ND_SALT`) and immediately discarded.
- **Built-In Local Auth (`APP_MODE=downloaders_only`):**
  - Used **only** when Navidrome SSO is disabled (standalone mode).
  - Passwords are stored in SQLite `local_auth` exclusively as salted `scrypt` hashes (`n=16384, r=8, p=1, dklen=32`) verified with `hmac.compare_digest` — never in `.env` or plaintext.
  - Session tokens are random 256-bit opaque strings (`secrets.token_urlsafe(32)`); SQLite `local_sessions` stores **only their SHA-256 hash**, with configurable TTL (`LOCAL_SESSION_TTL_HOURS`, default 168h) and immediate revocation on `/api/auth/logout` or password change.
  - Running `install.sh --activate-navidrome` wipes `local_auth`, revokes all `local_sessions`, and switches back exclusively to Navidrome SSO.
- **Per-User Key Derivation (`HKDF-SHA256`):** Each user's tokens and downloader sessions are encrypted using Fernet with a unique key derived via `HKDF-SHA256(master_key, salt=username)` from `state/.master.key` (or `DD_MASTER_KEY_FILE`, `chmod 0600`, owned by `SVC_USER`).
  - When `--activate-navidrome` migrates a standalone admin whose username differs from the Navidrome admin username, `migrate_user_identity()` decrypts with the old username key and re-encrypts with the new username key automatically.
- **Encrypted Storage (`state/users/<username>/`):**
  - `yadal`: `yadal_session.enc` (`0600`, encrypted TIDAL OAuth session)
  - `yamdl`: `yamdl_token.enc` (`0600`, encrypted Yandex Music OAuth token)
  - `gamdl`: `gamdl_auth.enc` (`0600`, encrypted Apple Account device/session state)
  - Legacy plaintext `session.json` / `apple-auth.json` files (including `config*/yadal/session.json`) are automatically encrypted on startup/migration (or force-overwritten via `install.sh --reniew-session`) and deleted from disk.
- **Ephemeral RAM Execution (`/dev/shm`):** When `yadal` or `gamdl` runs, the session is decrypted into a `chmod 0700` temporary directory in `/dev/shm` (RAM-backed `tmpfs`), re-encrypted if refreshed by the CLI, and immediately deleted in `finally`. Both `yadal` and `gamdl` use `security.create_ephemeral_dir()`, which logs `[WARN]` on disk fallback or fails closed when `DD_REQUIRE_SHM=1`.

## 2. Third-Party Downloader Credential Processing
- **TIDAL (`yadal` — https://codeberg.org/tomkoid/yadal):** Official TIDAL PKCE OAuth flow via `pty` (`start_new_session=True`, process-group kill on timeout, thread-safe fd closing). You sign in directly on `login.tidal.com` and paste the redirect URL. Access/refresh tokens are locked (`_yadal_session_lock`) during read/refresh, explicitly redacted from `[DL_RAW]`, and `download_track` runs in an isolated staging folder. No hardcoded `TIDAL_TOKEN` fallback is shipped.
- **Yandex Music (`yamdl` — https://github.com/Stmol/yandex-music-downloader & `yandex-music-api` — https://github.com/MarshalX/yandex-music-api):** Official Yandex OAuth Device Flow. Only the resulting `access_token` is encrypted and stored.
  - **Runtime `--token` limitation:** Upstream `yamdl download` (`Stmol/yandex-music-downloader` v1.15.0) accepts `--token` **only as a command-line argument**. On disk the token is encrypted atomically (`0600`, `HKDF-SHA256`), and logs/tracebacks redact the token to `<REDACTED>`, **but** during execution `/proc/<pid>/cmdline` exposes `--token` to local processes under Linux default `/proc` permissions.
  - **Optional OS hardening:** On multi-user/multi-service hosts, consider mounting `/proc` with `hidepid=2` (or `hidepid=invisible`). Daily Discovery does not modify `/etc/fstab`.
- **Apple Music (`gamdl` — https://github.com/glomatico/gamdl):**
  - **Option B (Direct Python API Auth):** Email, password, and optional 2FA code pass over HTTPS POST body directly to `AppleMusicApi.from_apple_auth(...)` **in server RAM only** (never written to disk, URLs, or logs; queues drained in `finally`). Existing device identity is reused on re-auth to reduce `failureType=3058` risk. Only use on a server you own/trust.
  - **Option A (Local Auth + `apple-auth.json` Import):** Run `gamdl auth` locally so credentials never touch this server, then upload or pair via single-use `X-Pairing-Token` (10-minute TTL, SHA-256 stored in RAM, rate-limited per IP). Snapshots are validated offline (`<= 16 MB`; Nginx `client_max_body_size 20m`) and encrypted immediately to `gamdl_auth.enc`.
  - **Multi-user CLI isolation:** Always invoked with `--no-config --no-database` under a per-user `flock`.
  - **Legacy PTY auth:** Deprecated fallback under `<details>`; cleans up `master_fd`/`slave_fd`/`tmp_dir` on `OSError`, terminates previous PTY session, enforces a 600s timeout, and synchronizes `send_pty_input()` against fd closure.
  - **Search transparency:** Single-service search for `gamdl` uses the public iTunes Search API (no CLI startup, no Apple Account credentials touched).

## 3. Web Portal Security & Hardening
- **Stored XSS Prevention (`DDN-01`):** All tables (admin, local users, search results), progress cards, badges, provider auth cards, and ZIP/scan controls use strict DOM APIs (`document.createElement` + `textContent` + `addEventListener`) — zero unsafe `innerHTML`.
- **Secret-in-URL Protection:** Forms enforce `method="post" action="javascript:void(0);" onsubmit="return false;"`, credential submit buttons stay `disabled` until JS binds, password inputs clear on submit, and `prefix_middleware` rejects query params named `password`, `pass`, `lb_token`, `token`, `nd_token`, or `secret` (`HTTP 400`).
- **Search & Playlist Upload Hygiene:** `GET /api/providers/{provider}/search` validates provider, query length, type, rate limits (30/min/user), and filters returned URLs against a strict HTTPS domain allowlist. ListenBrainz warm-up uploads enforce a 5 MB cap, safe parsing (no code execution), deduplication, and `redact_secrets` on errors.
- **Least-Privilege Filesystem Permissions:** Application code, `index.html`, `static/*`, and `venv/` are owned by `root:<SVC_GROUP>` (`0750` dirs, `0640` files, `0700` `install.sh` `root:root`). `state/`, `logs/`, `.env`, `.master.key` are owned by `SVC_USER:SVC_GROUP` (`0750`/`0600`).
- **Admin vs. User Log Isolation:** `[DL_RAW]` (passed through `redact_secrets()`) is visible only to admins; users see only their own `[user:<name>]` summary entries and brief job errors.
- **Bounded Worker Queue & Isolated Warm-Up:** `MAX_QUEUE_TOTAL`/`MAX_QUEUE_PER_USER` enforce `HTTP 429`. ListenBrainz warm-up runs in a separate thread (`dd-lb-warmup`) with separate tables (`lb_warmup_jobs`/`lb_warmup_items`), capped at 1 active job and 5000 items per job.
- **Concurrency & Rate Limiting:** `_update_env_keys()` uses a `threading.Lock` and `tempfile.mkstemp`. Login and pairing rate-limit maps prune stale keys and cap dictionary size (`_MAX_RATE_KEYS=4096`). `_client_ip()` validates IPs via `ipaddress`, preferring `X-Real-IP` and otherwise taking the **rightmost** valid `X-Forwarded-For` entry. `_resolve_public_base_url()` validates `proto` and `Host`.

## 4. Backup Security & Threat Model (`DDN-02`)
- **Separate Master Key Export:** `install.sh` excludes `state/.master.key*` from snapshot tarballs (`/var/backups/daily_discovery/snapshots/<ts>/app/`) and exports keys separately to `/var/backups/daily_discovery/keys/.master.key.<ts>` (`0600`, `root:root`), pruned strictly in sync with snapshot rotation. `restore_from_snapshot()` protects `tmp_live_key` with a `RETURN` trap cleanup.
- **Host `root` Limitation:** Moving `.master.key` backups off-host protects replicated snapshots; however, an active malicious `root` on the host can still inspect `/proc/<pid>/mem` while services run.

## 5. Library & Filesystem Protection
- **Two-Level Deletion Guard:** `daily_discovery.py` only moves/deletes files inside confirmed `discovery_dir` registered in SQLite `managed_files` for that user.
- **Forbidden Paths:** `_is_forbidden_storage_dir()` rejects symlinks, `SCRIPT_DIR`, `STATE_DIR`, `LOGS_DIR`, and system roots/subtrees.
- **ZIP & Orphan Cleanup Safety:** `cleanup_expired_zip_jobs()` cleans `'ready'` **and `'downloading'`** expired tickets; `_cleanup_orphan_zip_dirs()` and ZIP packaging skip symlinks and verify `is_path_inside(..., dl_dir|ZIP_ROOT)`. `target_map` rejects empty directory strings.
- **Trusted Admin Nextcloud OCC:** Executable `occ` commands live strictly in admin settings (`global_nc_occ_cmd`, `.env NEXTCLOUD_OCC_CMD`, `app_settings["nc_occ_profiles"]`) validated by allowlist. `detect_nextcloud_public_url()` resolves `storage` (supporting `nc_occ_profile` and `NEXTCLOUD_PUBLIC_URL`), and caches invalidate on global/user OCC edits.
- **Verified Navidrome JWT (`check_auth`):** Validates `exp` locally and checks `userName`/`isAdmin` against Navidrome (`/api/user/{uid}` -> `/api/user` -> `keepalive` fallback forcing `is_admin=False`). Failed Subsonic pings clear stale `nd_token_enc`/`nd_salt_enc`.

---

# Политика безопасности и конфиденциальности

## 0. Правила сервисов, риски для аккаунтов и ответственность
- **Позиционирование проекта:** Daily Discovery **НЕ является** средством обхода DRM, систем защиты или нарушителем пользовательских соглашений (ToS). Это self-hosted портал управления плейлистами и библиотекой для Navidrome с опциональными адаптерами к внешним утилитам (`yadal`, `yamdl`, `gamdl`). В репозитории нет DRM-ключей (`.wvd`/`.prd`), защищённого аудиоконтента и зашитых клиентских токенов (`TIDAL_TOKEN` по умолчанию пуст `""`).
- **Риски сторонних сервисов:** Использование опциональных адаптеров сторонних загрузчиков **может нарушать** правила использования TIDAL, Яндекс.Музыки или Apple Music либо применимое законодательство. Возможные последствия:

| Провайдер | Потенциальный риск по ToS | Уровень риска | Возможные последствия |
|---|---|---|---|
| **TIDAL (`yadal`)** | Неофициальный доступ / локальное сохранение может нарушать правила TIDAL. | Средний | Отзыв токена, rate-limit, ограничения по IP или блокировка аккаунта. |
| **Яндекс.Музыка (`yamdl`)** | Работа через неофициальный API (`yandex-music-api`) может нарушать правила сервиса. | Средний–Высокий *(единый Яндекс ID)* | Отзыв токена, капча/ограничения, потенциальное влияние на связанные сервисы **Яндекс ID**. |
| **Apple Music (`gamdl`)** | Сторонние клиенты / DRM-лицензии могут нарушать условия Apple Media Services. | Высокий *(максимальный из трёх)* | Лимиты устройств до 90 дней (`failureType=3058`), блокировка медиасервисов или **Apple Account** (iCloud / покупки). |

- **Практические рекомендации:** **По возможности** используйте отдельные/второстепенные аккаунты (особенно для Яндекс ID и Apple Account), соблюдайте лимиты и не передавайте третьим лицам файлы `*.enc` и `apple-auth.json`. Ответственность за соблюдение правил сервисов и законов лежит на пользователе.
- **Лицензии сторонних утилит:** `yadal` (GPL-3.0, `codeberg.org/tomkoid/yadal`), `yamdl` (MIT), `yandex-music-api` (LGPL-3.0), `gamdl` (MIT) сохраняют собственные лицензии. В `install.sh` предусмотрена сборка `yadal` из исходников через Cargo.

## 1. Обработка учётных данных и шифрование
- **Пароли Navidrome (`APP_MODE=full`):** Пароли не сохраняются на диск; один раз в RAM вычисляется `MD5(password + salt)` (`ND_TOKEN` + `ND_SALT`).
- **Встроенная локальная аутентификация (`APP_MODE=downloaders_only`):**
  - Используется **только** в автономном режиме без Navidrome.
  - Пароли хранятся в SQLite `local_auth` исключительно как `scrypt`-хеши со случайной солью (`n=16384, r=8, p=1, dklen=32`), проверяются через `hmac.compare_digest`.
  - Сессионные токены (`secrets.token_urlsafe(32)`) хранятся в `local_sessions` **только в виде SHA-256 хеша**, с TTL (`LOCAL_SESSION_TTL_HOURS=168`) и отзывом при `/api/auth/logout` или смене пароля.
  - При `install.sh --activate-navidrome` таблицы `local_auth` и `local_sessions` очищаются, а при смене имени админа зашифрованные сессии провайдеров автоматически перешифровываются функцией `migrate_user_identity()`.
- **Шифрование (`HKDF-SHA256`) и RAM (`/dev/shm`):** Пользовательские файлы `yadal_session.enc`, `yamdl_token.enc`, `gamdl_auth.enc` расшифровываются в `/dev/shm` (`0700`) через `security.create_ephemeral_dir()` (поддерживает `DD_REQUIRE_SHM=1` и пишет `[WARN]` при откате на диск).

## 2. Сторонние загрузчики и ограничения
- **TIDAL (`yadal`):** PKCE OAuth через `pty` (`start_new_session=True`, `killpg` по таймауту, защита `fd` при закрытии). Чтение/рефреш под `_yadal_session_lock`, маскировка токенов в `[DL_RAW]`, изолированный staging в `download_track`. Зашитый `TIDAL_TOKEN` убран.
- **Яндекс.Музыка (`yamdl`):** OAuth Device Flow. **Ограничение апстрима:** `yamdl download` принимает `--token` только через аргумент командной строки (кратковременно виден в `/proc/<pid>/cmdline`). Рекомендуется `hidepid=2` на `/proc` на многопользовательских хостах.
- **Apple Music (`gamdl`):** Вариант B (прямой Python API в RAM, пароль/2FA не пишутся на диск/в логи) **+** Вариант A (локальный `apple-auth.json` + одноразовый `X-Pairing-Token` с rate-limit, лимит 16 МБ, Nginx `client_max_body_size 20m`). CLI всегда изолирован `--no-config --no-database` под `flock`. Legacy PTY закрывает `fd`/`tmp_dir` при `OSError` и завершается по таймауту 600 с. Поиск по `gamdl` идёт через публичный iTunes Search API.

## 3. Безопасность веб-портала, поисков, прогрева и бэкапов
- **Защита от XSS (`DDN-01`):** Только DOM API (`createElement`/`textContent`), никаких небезопасных `innerHTML`.
- **Защита секретов и лимиты:** Блокировка секретов в query-параметрах (`HTTP 400`), белый список HTTPS-доменов для результатов поиска, rate-limit поиска (30/мин/пользователь), логина и `X-Pairing-Token` с ограничением размера словарей (`_MAX_RATE_KEYS=4096`), валидация IP (`X-Real-IP` / последний валидный `X-Forwarded-For`), лок и `mkstemp` в `_update_env_keys()`.
- **Прогрев ListenBrainz:** Файлы до 5 МБ без выполнения кода, отдельный поток `dd-lb-warmup` и таблицы `lb_warmup_jobs`/`lb_warmup_items`, маскировка `lb_token`.
- **Очистка и изоляция файлов:** `cleanup_expired_zip_jobs()` чистит и `'downloading'`; упаковка ZIP и очистка сиротских папок запрещают симлинки и проверяют `ZIP_ROOT`; `_is_forbidden_storage_dir()` дополнительно блокирует `STATE_DIR` и `LOGS_DIR`.
- **Бэкапы (`DDN-02`):** `.master.key` экспортируется отдельно от архива БД и ротируется синхронно со снапшотами; `tmp_live_key` защищён `RETURN`-ловушкой. Доверенные пресеты Nextcloud OCC и инвалидация `nc_url_cache:%` работают для всех пользователей.