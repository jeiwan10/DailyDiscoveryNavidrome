# Security, Privacy & Legal Policy / Политика безопасности, конфиденциальности и правовые условия

[English Version](#english-version) • [Русская версия](#-русская-версия)

---

# English Version

## 0. Legal Positioning, Disclaimer of Warranty & Transfer of Liability

### 0.1 Nature of the Software
Daily Discovery for Navidrome (hereinafter referred to as "the Software") is an open-source, self-hosted media orchestration portal, playlist synchronization utility, and personal library manager designed specifically for [Navidrome](https://www.navidrome.org/) and Subsonic-compatible servers. 

The Software is **NOT** a Digital Rights Management (DRM) circumvention utility, protection bypass mechanism, decryption tool, copyright infringement apparatus, or terms-of-service cracking suite. 
- The Software **does not include, ship with, or distribute** any proprietary decryption keys, Widevine Content Decryption Modules (`.wvd`), PlayReady Device Certificates (`.prd`), proprietary reverse-engineered client secrets, or pre-authenticated API credentials.
- The Software does not host, mirror, store, cache, or distribute copyrighted audio recordings, albums, tracks, or artwork.
- All media acquisition and streaming interactions occur through optional, independently developed external third-party command-line utilities and plugins (`yadal`, `yamdl`, `gamdl`, `streamrip`, `yt-dlp`, and optional `yamdl_native` plugin), which are entirely separate software packages developed and maintained by third parties under their own independent licenses.

### 0.2 Absolute Transfer of Legal Responsibility to the End User
**BY INSTALLING, CONFIGURING, OR RUNNING THIS SOFTWARE, THE USER EXPRESSLY ACKNOWLEDGES AND AGREES THAT:**
1. **Sole User Responsibility:** The user assumes sole, exclusive, and unshared legal responsibility for their own compliance with all applicable local, national, and international laws, intellectual property rights, copyright statutes, and contractual agreements, including but not limited to the End User License Agreements (EULA) and Terms of Service (ToS) of any streaming platform or service provider connected to this Software (including TIDAL, Yandex, and Apple).
2. **Third-Party Terms Violation:** Connecting personal or commercial accounts to third-party streaming services via unofficial clients, automated scrapers, or third-party APIs **may violate the Terms of Service, Acceptable Use Policies, or API agreements** of those providers.
3. **No Affiliation or Endorsement:** This Software is an independent project and is neither affiliated with, endorsed by, sponsored by, nor in any way officially connected with Navidrome, ListenBrainz, MusicBrainz, TIDAL, Yandex, Apple, or any of their subsidiaries or affiliates.
4. **Disclaimer of Warranties:** THE SOFTWARE IS PROVIDED "AS IS" AND "AS AVAILABLE", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE, TITLE, AND NON-INFRINGEMENT. IN NO EVENT SHALL THE AUTHORS, COPYRIGHT HOLDERS, OR CONTRIBUTORS BE LIABLE FOR ANY CLAIM, DAMAGES, LOSS OF DATA, ACCOUNT SUSPENSION, DEVICE LIMITATION, FINANCIAL LOSS, OR OTHER LIABILITY ARISING FROM, OUT OF, OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

---

## 1. Third-Party Service Risks & Practical Account Mitigations

Connecting external media accounts through unofficial integrations carries inherent platform risks. The following risk assessment details the potential consequences:

| Provider & Adapter | Potential ToS / Platform Risk | Relative Risk Level | Possible Consequences & Impact |
|---|---|:---:|---|
| **TIDAL**<br>(`yadal` CLI) | Unofficial API access; local export of audio streams; violation of TIDAL Terms of Service. | **Medium** | Revocation of OAuth refresh tokens; IP-based rate limiting; temporary or permanent suspension of TIDAL subscription account. |
| **Yandex Music**<br>(`yamdl` / `yamdl_native`) | Automated scraping and unofficial API calls via `yandex-music-api`; potential terms violation. | **Medium–High**<br>*(Linked Yandex ID)* | Token invalidation; captcha triggers; permanent ban of Yandex Music access; potential restriction or security lockouts affecting the user's primary linked **Yandex ID** (including Yandex Mail, Disk, and ID services). |
| **Apple Music**<br>(`gamdl` API / import) | Third-party client usage; DRM content licensing; reverse-engineered Store protocol. | **High**<br>*(Highest Risk)* | Exhaustion of Apple's 90-day device authorization limits (`failureType=3058`); immediate media subscription revocation; potential investigation, lockout, or permanent termination of the linked **Apple Account / Apple ID** (affecting iCloud data, App Store purchases, and Apple hardware activation). |
| **Deezer**<br>(`streamrip` CLI) | Unofficial API access; master `arl` cookie usage; streaming audio export. | **Medium** | Revocation of `arl` cookie session; IP rate limits; temporary or permanent suspension of Deezer account. |
| **Qobuz**<br>(`streamrip` CLI) | Unofficial API access via `user_id` + `user_auth_token`; streaming audio export. | **Medium** | Token revocation; IP rate limits; temporary or permanent suspension of Qobuz account. |
| **yt-dlp**<br>(YT / SC / Bandcamp) | Web scraping; potential bot-detection on YouTube; account session export via cookies.txt. | **Low–Medium** | YouTube IP bot-check / captcha; avoid uploading cookies from primary Google Account (use disposable account or proxy). |

### Recommended User Safeguards:
- **Dedicated Secondary Accounts:** Users are strongly advised to utilize separate, secondary, or disposable accounts for Yandex Music and Apple Music that are unlinked from primary email accounts, iCloud storage, or purchased hardware devices.
- **Local PC Pairing for Apple Music:** Always favor **Option A (Local Auth + `apple-auth.json` Import)** over server-side direct credential entry. Running `gamdl auth` on your personal local machine guarantees that your raw Apple password and two-factor authentication (2FA) codes never touch the host server.
- **Respect Rate Limits & Batch Pauses:** Never reduce downloader batch pauses below the recommended defaults (`YADAL_BATCH_PAUSE_MIN_SEC`, `YAMDL_BATCH_PAUSE_MIN_SEC`).

---

## 2. Web Portal Security, HTTP Headers & Content-Security-Policy (CSP)

### 2.1 Content-Security-Policy & Zero-Inline Enforcement
The web portal enforces a strict Content-Security-Policy header on every HTTP response:
```http
Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'
```
- **Zero Inline JavaScript:** `index.html` contains no inline event attributes (`onclick`, `onchange`, `onmousedown`, `onsubmit`, `onload`). All UI interactions are registered through delegated DOM `addEventListener` calls within `static/app.js`.
- **External Footer Script:** The Nginx sub-filter injection for the Navidrome integration loads an external static script (`/run/updatedailydiscovery/static/footer_link.js`) rather than injecting inline `<script>` blocks.
- **Safe DOM Rendering (No `innerHTML`):** All dynamic elements—including search results, active task cards, log viewers, and the Markdown Guide viewer—render exclusively via native DOM APIs (`document.createElement`, `textContent`, `appendChild`). Untrusted text is never parsed as raw HTML markup.

### 2.2 Hardened Response Headers
- `X-Frame-Options: DENY` (prevents clickjacking attacks).
- `X-Content-Type-Options: nosniff` (prevents MIME-type sniffing).
- `Referrer-Policy: no-referrer` (prevents leakage of session paths or IDs to external domains).
- `Permissions-Policy: camera=(), microphone=(), geolocation=(), payment=()` (disables browser sensor APIs).
- `Cache-Control: no-store` (prevents browser or intermediate proxy caching of sensitive responses).

### 2.3 Pre-Body ASGI Middleware Guard
To protect against unauthenticated resource exhaustion and denial-of-service via large multipart uploads, the application's pre-body middleware inspects incoming requests *prior* to parsing by FastAPI/Starlette:
- **Strict Streaming Size Caps:** Enforces route-specific ceilings via both `Content-Length` checks and a streaming ASGI `receive` byte counter (covering chunked requests without `Content-Length`): **16 KB** on `/api/auth/login`, **6 MB** on `/api/lb/warmup/upload`, **`max(1 MB, GAMDL_MAX_AUTH_STATE_KB + 256 KB)`** (`1 MB` default) on `/api/providers/gamdl/auth/import`, **3 MB** on `/api/providers/ytdlp/cookies`, **20 MB** on other multipart uploads, and **2 MB** on regular `/api/` writes. Oversized requests return `HTTP 413 Payload Too Large`.
- **Pre-Parsing Authentication Check:** On all non-login multipart endpoints (including `/api/providers/gamdl/auth/import` and `/api/lb/warmup/upload`), the client session token or `X-Pairing-Token` is verified *before* the multipart parser buffers file chunks in memory or disk. Invalid tokens result in an immediate `HTTP 401 Unauthorized` without consuming server I/O.

---

## 3. Credential Storage, Cryptography & Process Isolation

```
[ Master Key: state/.master.key (0600) ]
                   │
                   ▼ (HKDF-SHA256, salt=b"uid:<user_id>")
[ Per-User Fernet Encryption Key (u3enc:) ]
                   │
                   ├──► state/users/id_<user_id>/yadal_session.enc (0600)
                   ├──► state/users/id_<user_id>/yamdl_token.enc   (0600)
                   ├──► state/users/id_<user_id>/yamdl_proxy.enc   (0600)
                   ├──► state/users/id_<user_id>/gamdl_auth.enc    (0600)
                   ├──► state/users/id_<user_id>/deezer_arl.enc    (0600)
                   ├──► state/users/id_<user_id>/qobuz_auth.enc    (0600)
                   ├──► state/users/id_<user_id>/ytdlp_cookies_*.enc (0600)
                   └──► state/users/id_<user_id>/ytdlp_proxy.enc   (0600)
```

### 3.1 Immutable UUID Identity & Per-User Key Derivation (v3)
- **Immutable User Identity:** Accounts are permanently keyed by an immutable 32-character hexadecimal UUIDv4 (`user_id`). In Navidrome mode, accounts are anchored to the tuple `(nd_instance_key, nd_external_id)`. Renaming usernames in Navidrome preserves all tokens, settings, and file history without credential re-encryption. Reusing a username with a different external account is rejected with `HTTP 403 Forbidden`.
- **HKDF-SHA256 Derivation:** Individual user encryption keys (`u3enc:`) are derived on-the-fly using `HKDF-SHA256` with the immutable user UUID:
  ```python
  HKDF(
      algorithm=hashes.SHA256(),
      length=32,
      salt=f"uid:{user_id}".encode("utf-8"),
      info=b"daily-discovery-user-key-v1"
  ).derive(master_key)
  ```
- **Master Key Fail-Closed Protection:** The server verifies `.master.key` integrity against the database sentinel (`master_key_check`) and pre-existing encrypted entries during startup. If the key file is missing, empty, or unreadable, it fails closed with `MasterKeyMissingError`. If a key is present but does not decrypt the sentinel or database secrets, startup aborts immediately with `MasterKeyMismatchError`, and all write operations (`encrypt_user_secret`, `write_encrypted_bytes*`) are strictly blocked to prevent irreversible data corruption.

### 3.2 Collision-Free State Directories
User state directories are derived strictly from the verified immutable UUID:
```
state/users/id_<user_id>/
```
Each state directory contains an immutable `.owner` verification file (`uid:<user_id>`). On directory initialization, ownership is validated to prevent directory reuse or account hijacking.

### 3.3 Ephemeral In-Memory Execution (`/dev/shm`)
When third-party tools require decrypted session files (such as `yadal` or `gamdl`), credentials are decrypted exclusively into temporary subdirectories inside `/dev/shm` (Linux RAM-backed `tmpfs`, mode `0700`):
- Plaintext session files **never touch persistent disk storage**.
- Upon process completion, updated session tokens are re-encrypted back to disk, and the ephemeral RAM directory is securely removed in a mandatory `finally` block.
- By default (`DD_REQUIRE_SHM=0`), if `/dev/shm` is unavailable, the system logs a warning and falls back to a private disk temp directory (`0700`); set `DD_REQUIRE_SHM=1` to fail closed strictly in RAM. Downloaded audio stages temporarily under `outdir` (`.yn_stage_*`, `.yadal_stage_*`, `.gamdl_stage_*`, `.deezer_stage_*`, `.qobuz_stage_*`, `.ytdlp_stage_*`).

### 3.4 Sanitized Subprocess Environments
Plugin binaries reside in `/opt/daily_discovery/plugins/` with strict permissions (`plugins/yadal`, `plugins/yamdl`, and `plugins/ytdlp` owned by `root:<SVC_GROUP> 0750`; `update_ytdlp.sh` owned by `root:root 0700`; `streamrip` isolated in `plugins/streamrip/venv/`). When launching external downloader binaries (`yadal`, `yamdl`, `gamdl`, `streamrip`, `yt-dlp`), the execution wrapper invokes `build_sanitized_subprocess_env()`:
- Sensitive application variables (`ND_TOKEN`, `ND_SALT`, `LISTENBRAINZ_TOKEN`, master keys, and `.env` exports) are **completely stripped** from the child environment.
- Only a minimal, vetted allowlist of environment keys is passed (`PATH`, `LANG`, `LC_ALL`, `TZ`, `SSL_CERT_FILE`, and proxy settings).

### 3.5 Yandex Music Proxy & CLI Token Limitations
- **Per-User Encrypted Proxy:** Users can configure personal HTTP, HTTPS, SOCKS5, or SOCKS5h proxies via the UI. Proxy credentials are encrypted at rest in `yamdl_proxy.enc` and masked in logs (`user:pass@host` becomes `***:***@host`).
- **Runtime `--token` Argument Limitation:** Upstream `yamdl download` accepts tokens only via command-line arguments. While Daily Discovery redacts tokens in logs, the Linux `/proc/<pid>/cmdline` file exposes process arguments to local users under default kernel permissions.
- **Mitigation Options:**
  1. Use the optional `DailyDiscoveryNavidrome-yamdl-native` plugin (`v1.3.2`), which keeps tokens and `encraw` decryption in Python RAM without invoking the `yamdl` CLI binary (both for `download_track` and `download_url`). Temporary audio staging uses `.yn_stage_*` under `outdir`, and `ffprobe`/`ffmpeg` run with sanitized env.
  2. Multi-user systems can mount `/proc` with `hidepid=2` or `hidepid=invisible`.

---

## 4. Local Authentication & Standalone Mode Security (`APP_MODE="downloaders_only"`)

In Standalone mode, Navidrome SSO is disabled, and the application relies on an internal authentication module (`local_auth.py`):
- **Single Administrator Appliance Model (Variant 2):** Standalone mode is architected for a single local administrator account. Additional user registration is disabled to prevent identity synchronization conflicts when migrating to Navidrome.
- **Salted `scrypt` Password Hashing:** Passwords are saved exclusively as cryptographic `scrypt` hashes (`N=32768, r=8, p=1, dklen=32`) with independent 16-byte random salts. Legacy hashes are automatically upgraded upon successful login.
- **Opaque 256-Bit Sessions:** Web sessions utilize random 256-bit cryptographically secure strings (`secrets.token_urlsafe(32)`). SQLite stores **only the SHA-256 hash** of the session token.
- **Immediate Session Revocation:** All active sessions are immediately revoked upon password update, role change, or account deletion.
- **Last Administrator Protection:** Transactional database guards prevent the deletion or demotion of the final administrator account.

---

## 5. Storage Security, Quota Eviction & Multi-Part Archives

- **Two-Level File Deletion Guard:** The automated feedback engine will only unlink or move files that are located inside the confirmed `discovery_dir` **and** registered in the SQLite `managed_files` table. Unmanaged user files in the same directory are strictly ignored.
- **Scoped Library Deduplication:** `global_library_index` uses a composite primary key `(user_id, file_path)` so overlapping roots never overwrite another user's ownership. Cross-user linking is disabled by default (`DEDUP_CROSS_USER=0`), and even when enabled it excludes all confirmed `discovery_dir` directories.
- **Hardlink-Aware Logical Discovery Quotas:** Quota calculations track `(st_dev, st_ino)` strictly within the managed `discovery_dir` scope and decrement usage when the last managed link in that scope is removed (external hardlinks outside `discovery_dir` do not cause extra eviction). Server-wide ZIP budgets (`zip_part_max_mb`, `zip_max_job_mb`, `zip_max_files_per_job`, `zip_total_budget_mb`, `zip_min_free_mb`) are enforced via an active download watchdog and Admin UI.
- **Multipart ZIP Archives with Graceful Cleanup:** Large downloads are split into parts (`ZIP_PART_MAX_MB=1800`) using `ZIP_STORED` (preventing CPU exhaustion). Download tickets are issued via secure `HttpOnly; SameSite=Strict` cookies rather than query parameters, and completed parts are cleaned up after a 120-second transfer grace period.

---

## 6. Backup Security, Encryption & Maintenance Locking

- **AES-256-CBC Encrypted Snapshots:** `install.sh` backups prompt the user for an optional encryption passphrase. The archive is encrypted using OpenSSL:
  ```bash
  openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -salt
  ```
  Passphrases are maintained solely in process RAM during updates and zeroed upon completion.
- **Unencrypted Backup Warning:** If a user bypasses encryption, an explicit warning is displayed requiring manual confirmation (`y/N`), as unencrypted archives contain `.env` and `.master.key`.
- **Maintenance Lock Synchronization:** Prior to executing `--update` or `--restore`, the maintenance routine acquires a non-blocking `flock` on both `daily_discovery.lock` and `mb_prefetch.lock` and halts systemd services to guarantee transactional database consistency.

---

## 7. Systemd Sandboxing & Least-Privilege Execution

The `discovery-web.service` and `discovery-mb-prefetch.service` units enforce the following systemd security directives:
- `ProtectSystem=strict` (mounts `/usr`, `/boot`, `/etc` read-only).
- `ProtectHome=true` (makes `/home`, `/root` inaccessible).
- `PrivateTmp=true` (creates an isolated `/tmp` namespace).
- `PrivateDevices=true` (denies access to hardware devices).
- `ProtectKernelTunables=true`, `ProtectKernelModules=true`, `ProtectControlGroups=true`.
- `RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX`.
- `LockPersonality=true`.
- `NoNewPrivileges=true` (prevents privilege escalation via setuid binaries).
- `CapabilityBoundingSet=` (drops all kernel capabilities).
- `UMask=0027`.
- `ReadWritePaths` is restricted strictly to state, logs, temporary folders, `/dev/shm`, and the configured music root.

---

# 🇷🇺 Русская версия

## 0. Правовой статус, отказ от гарантий и перенос ответственности

### 0.1 Назначение и сущность программного обеспечения
Daily Discovery для Navidrome (далее — «ПО») представляет собой self-hosted медиа-оркестратор с открытым исходным кодом, предназначенный для управления медиатекой и синхронизации ротируемых плейлистов персонального музыкального сервера [Navidrome](https://www.navidrome.org/) (и совместимых Subsonic-серверов).

ПО **НЕ ЯВЛЯЕТСЯ** средством обхода систем защиты авторских прав (DRM), средством взлома алгоритмов шифрования, инструментом нарушения авторских прав или утилитой обхода лицензионных ограничений.
- В составе ПО **полностью отсутствуют** любые закрытые ключи дешифрования, модули Widevine CDM (`.wvd`), сертификаты устройств PlayReady (`.prd`), проприетарные клиентские секреты или встроенные сервисные токены.
- ПО не распространяет, не хранит, не кэширует и не раздаёт аудиозаписи, музыкальные треки, альбомы или обложки, защищённые авторским правом.
- Загрузка аудиопотоков и взаимодействие со сторонними платформами осуществляются исключительно через подключаемые внешние сторонние утилиты и плагины (`yadal`, `yamdl`, `gamdl`, `streamrip`, `yt-dlp` и плагин `yamdl_native`), являющиеся независимыми проектами сторонних разработчиков и распространяемые под их собственными лицензиями.

### 0.2 Безусловный перенос ответственности на конечного пользователя
**УСТАНАВЛИВАЯ, НАСТРАИВАЯ ИЛИ ИСПОЛЬЗУЯ ЭТО ПРОГРАММНОЕ ОБЕСПЕЧЕНИЕ, ПОЛЬЗОВАТЕЛЬ БЕЗОГОВОРОЧНО ПОДТВЕРЖДАЕТ И СОГЛАШАЕТСЯ С ТЕМ, ЧТО:**
1. **Исключительная ответственность пользователя:** Пользователь несёт полную, единоличную и нераздельную юридическую ответственность за соблюдение применимого национального и международного законодательства в сфере авторских и смежных прав, а также за соблюдение условий пользовательских соглашений (Terms of Service, ToS, EULA) платформ и сервисов, подключаемых к данному ПО (включая TIDAL, Яндекс.Музыку и Apple Music).
2. **Риск нарушения правил платформ:** Подключение аккаунтов к серверам стриминговых сервисов через неофициальные клиенты или сторонние API **может являться прямым нарушением правил обслуживания (ToS)** соответствующих платформ.
3. **Отсутствие аффилированности:** Проект является независимой разработкой и никоим образом не связан, не спонсируется, не одобряется и не имеет официального отношения к Navidrome, ListenBrainz, MusicBrainz, TIDAL, Яндексу или Apple.
4. **Отказ от гарантийных обязательств:** ПРОГРАММНОЕ ОБЕСПЕЧЕНИЕ ПРЕДОСТАВЛЯЕТСЯ НА УСЛОВИЯХ «КАК ЕСТЬ» («AS IS»), БЕЗ КАКИХ-ЛИБО ГАРАНТИЙ, ЯВНЫХ ИЛИ ПОДРАЗУМЕВАЕМЫХ. АВТОРЫ, РАЗРАБОТЧИКИ И КОНТРИБЬЮТОРЫ НЕ НЕСУТ ОТВЕТСТВЕННОСТИ ЗА ЛЮБЫЕ ПРЯМЫЕ ИЛИ КОСВЕННЫЕ УБЫТКИ, БЛОКИРОВКИ УЧЁТНЫХ ЗАПИСЕЙ, ОГРАНИЧЕНИЯ УСТРОЙСТВ, ПОТЕРЮ ДАННЫХ ИЛИ ИНЫЕ ПОСЛЕДСТВИЯ, ВОЗНИКШИЕ ВСЛЕДСТВИЕ ИСПОЛЬЗОВАНИЯ ДАННОГО ПО.

---

## 1. Риски сторонних сервисов и практические меры предосторожности

Использование неофициальных адаптеров сторонних музыкальных сервисов сопряжено с рисками блокировки аккаунтов:

| Сервис и адаптер | Характер риска и правил | Уровень риска | Возможные последствия для учётной записи |
|---|---|:---:|---|
| **TIDAL**<br>(`yadal` CLI) | Неофициальное обращение к API; экспорт аудиопотоков в локальные файлы. | **Средний** | Отзыв OAuth токенов; блокировка по IP-адресу; временная или постоянная блокировка подписки TIDAL. |
| **Яндекс.Музыка**<br>(`yamdl` / `yamdl_native`) | Неофициальный API через `yandex-music-api`; превышение лимитов запросов. | **Средний–Высокий**<br>*(Единый Яндекс ID)* | Отзыв токена; появление капчи; блокировка доступа к Яндекс.Музыке; риск принудительной блокировки или сброса безопасности основного аккаунта **Яндекс ID** (включая Яндекс.Почту, Диск и финансовые сервисы). |
| **Apple Music**<br>(`gamdl` API / импорт) | Использование сторонних клиентов; DRM-лицензирование; эмуляция протокола Store. | **Высокий**<br>*(Максимальный)* | Исчерпание лимита привязки устройств на 90 дней (`failureType=3058`); аннулирование медиа-подписки; расследование и перманентная блокировка учётной записи **Apple Account / Apple ID** (потеря доступа к iCloud, покупкам в App Store и привязке устройств Apple). |
| **Deezer**<br>(`streamrip` CLI) | Неофициальный доступ к API; использование cookie `arl`; экспорт аудиопотоков. | **Средний** | Отзыв сессии `arl`; ограничения по IP; временная или постоянная блокировка учётной записи Deezer. |
| **Qobuz**<br>(`streamrip` CLI) | Неофициальный доступ к API по `user_id` + `user_auth_token`; экспорт аудиопотоков. | **Средний** | Отзыв токена; ограничения по IP; временная или постоянная блокировка учётной записи Qobuz. |
| **yt-dlp**<br>(YT / SC / Bandcamp) | Веб-скрейпинг; защита от ботов на YouTube; экспорт сессий через cookies.txt. | **Низкий–Средний** | Проверки капчей на YouTube; избегайте загрузки cookies основного аккаунта Google (используйте прокси или отдельный аккаунт). |

### Рекомендации по снижению рисков:
- **Второстепенные аккаунты:** Настоятельно рекомендуется заводить отдельные второстепенные учётные записи для Яндекс.Музыки и Apple Music, не привязанные к вашей основной почте, личным данным или устройствам Apple.
- **Импорт с домашнего ПК для Apple Music:** Всегда предпочитайте **Вариант A (Импорт `apple-auth.json`)**. Запуск авторизации на собственном компьютере через одноразовую команду гарантирует, что ваш пароль Apple и проверочные коды 2FA никогда не попадут на сервер.
- **Соблюдение задержек между скачиваниями:** Не отключайте и не снижайте паузы между треками ниже рекомендуемых дефолтов (`YADAL_BATCH_PAUSE_MIN_SEC`, `YAMDL_BATCH_PAUSE_MIN_SEC`).

---

## 2. Безопасность веб-панели, HTTP-заголовки и Content-Security-Policy (CSP)

### 2.1 Content-Security-Policy и отказ от inline-скриптов
Веб-портал отдаёт строгий заголовок CSP на каждом ответе:
```http
Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'
```
- **Полное отсутствие inline-обработчиков:** В файле `index.html` полностью удалены атрибуты `onclick`, `onchange`, `onmousedown`, `onsubmit`. Все события привязаны через делегирование `addEventListener` в статическом файле `static/app.js`.
- **Внешний скрипт футера:** Инъекция ссылки перехода в Navidrome через Nginx `sub_filter` подключает внешний статический файл (`/run/updatedailydiscovery/static/footer_link.js`) без использования inline-тегов `<script>`.
- **Безопасная работа с DOM (0 `innerHTML`):** Результаты поиска, карточки задач, очереди и даже просмотрщик документации Markdown генерируются исключительно через DOM API (`createElement`, `textContent`). Пользовательский или сторонний текст никогда не парсится как сырой HTML.

### 2.2 Заголовки защиты браузера
- `X-Frame-Options: DENY` (защита от кликджекинга и встраивания в iframe).
- `X-Content-Type-Options: nosniff` (запрет подмены MIME-типов браузером).
- `Referrer-Policy: no-referrer` (запрет передачи адреса страницы при переходах).
- `Permissions-Policy: camera=(), microphone=(), geolocation=(), payment=()` (отключение доступа к датчикам устройства).
- `Cache-Control: no-store` (запрет кэширования чувствительных данных браузером).

### 2.3 Защитный pre-body ASGI Middleware
Для предотвращения DoS-атак и исчерпания памяти при отправке объёмных форм middleware выполняет валидацию *до* парсинга тела запроса:
- **Потоковый лимит объёма:** Действуют маршрутные ограничения через проверку `Content-Length` и потоковый подсчёт принятых байтов ASGI (защищает и от chunked-запросов без `Content-Length`): **16 КБ** для `/api/auth/login`, **6 МБ** для `/api/lb/warmup/upload`, **`max(1 МБ, GAMDL_MAX_AUTH_STATE_KB + 256 КБ)`** (**1 МБ** по умолчанию) для `/api/providers/gamdl/auth/import`, **3 МБ** для `/api/providers/ytdlp/cookies`, **20 МБ** для прочих multipart-запросов и **2 МБ** для обычных записей к `/api/`. Превышение отклоняется с `HTTP 413 Payload Too Large`.
- **Проверка прав до загрузки:** На всех эндпоинтах загрузки файлов и сессий токены авторизации или одноразовые токены сопряжения проверяются *до* того, как файл начнёт записываться в память или временные каталоги. Неавторизованные запросы отсекаются с `HTTP 401 Unauthorized` без нагрузки на диск.

---

## 3. Хранение учётных данных, шифрование и изоляция процессов

### 3.1 Неизменяемая идентичность UUID и производные ключи HKDF-SHA256 (v3)
- **Неизменяемый ключ идентичности:** В архитектуре v3.0.0 первичным ключом пользователя является 32-символьный hex UUIDv4 (`user_id`). В режиме Navidrome запись привязывается к паре `(nd_instance_key, nd_external_id)`. Переименование пользователя в Navidrome полностью сохраняет все токены, настройки и историю файлов. Повторное использование старого логина новым внешним аккаунтом блокируется с `HTTP 403 Forbidden`.
- **Производные ключи HKDF-SHA256:** Ключи шифрования пользователей (`u3enc:`) вычисляются в оперативной памяти по неизменяемому UUID:
  ```python
  HKDF(
      algorithm=hashes.SHA256(),
      length=32,
      salt=f"uid:{user_id}".encode("utf-8"),
      info=b"daily-discovery-user-key-v1"
  ).derive(master_key)
  ```
- **Защита мастер-ключа от подмены и порчи:** Сервер проверяет соответствие `.master.key` маркеру базы (`master_key_check`) и существующим зашифрованным записям. Если ключ отсутствует или пуст при наличии зашифрованных данных, запуск прерывается с `MasterKeyMissingError`. Если ключ подменён или повреждён, старт останавливается с `MasterKeyMismatchError`, а любые операции шифрования и записи секретов немедленно блокируются во избежание безвозвратной порчи данных.

### 3.2 Изолированные каталоги пользователей
Каталоги пользователей на диске формируются строго по неизменяемому UUID:
```
state/users/id_<user_id>/
```
Каждый каталог содержит маркер `.owner` со значением `uid:<user_id>`. При обращении сервер проверяет совпадение владельца.

### 3.3 Работа в оперативной памяти (`/dev/shm`)
Если стороннему загрузчику (`yadal` или `gamdl`) требуется файл сессии, данные расшифровываются исключительно во временную папку в `/dev/shm` (RAM tmpfs, режим `0700`):
- Расшифрованные сессии **никогда не записываются на постоянный диск**.
- По окончании работы обновлённые токены шифруются обратно, а временный каталог в RAM удаляется в блоке `finally`.
- По умолчанию (`DD_REQUIRE_SHM=0`) при недоступности `/dev/shm` система пишет предупреждение в лог и использует временный каталог на диске (`0700`); для строгого отказа без fallback на диск задайте `DD_REQUIRE_SHM=1`. Загружаемое аудио временно размещается в `.yn_stage_*` / `.yadal_stage_*` / `.gamdl_stage_*` / `.deezer_stage_*` / `.qobuz_stage_*` / `.ytdlp_stage_*` внутри `outdir`.

### 3.4 Очистка окружения дочерних процессов
Бинарники загрузчиков размещены в `/opt/daily_discovery/plugins/` с разделением прав (`plugins/yadal`, `plugins/yamdl` и `plugins/ytdlp` принадлежат `root:<SVC_GROUP> 0750`; скрипт `update_ytdlp.sh` — `root:root 0700`; `streamrip` изолирован в `plugins/streamrip/venv/`). Перед запуском функция `build_sanitized_subprocess_env()` очищает переменные:
- Переменные `ND_TOKEN`, `ND_SALT`, `LISTENBRAINZ_TOKEN`, мастер-ключи и данные из `.env` **полностью удаляются** из окружения дочернего процесса.
- В процесс передаются только базовые переменные (`PATH`, `LANG`, `LC_ALL`, системные сертификаты и параметры прокси).

### 3.5 Прокси и особенности Яндекс.Музыки
- **Персональный зашифрованный прокси:** Пользователь может настроить HTTP/SOCKS5 прокси в веб-панели. Данные шифруются в `yamdl_proxy.enc`, а пароли маскируются в логах.
- **Особенность CLI yamdl:** Бинарник `yamdl` принимает токен через аргумент `--token`. В Linux параметры запущенных процессов видны в `/proc/<pid>/cmdline`.
- **Решение:** Для максимальной изоляции используйте плагин `yamdl_native` v1.3.2 (токены и расшифровка `encraw` выполняются в памяти Python без вызова внешнего CLI; временные медиафайлы `.yn_stage_*` размещаются на диске в `outdir`, а `ffprobe`/`ffmpeg` запускаются с очищенным окружением) либо смонтируйте `/proc` с параметром `hidepid=2`.

---

## 4. Локальная авторизация в режиме «Только загрузчики» (`APP_MODE="downloaders_only"`)

- **Модель одного администратора (Вариант 2):** Автономный режим спроектирован как персональный комбайн для одного локального администратора. Создание дополнительных аккаунтов отключено во избежание конфликтов прав при переходе на Navidrome.
- **Хеширование `scrypt`:** Пароли сохраняются исключительно как хеши `scrypt` (`N=32768, r=8, p=1, dklen=32`) со случайной солью 16 байт. Старые хеши автоматически пересчитываются при успешном входе.
- **256-битные сессии:** Сессионные токены формируются криптографическим генератором (`secrets.token_urlsafe(32)`). В базе SQLite сохраняется **только SHA-256 хеш** токена.
- **Немедленный отзыв сессий:** Смена пароля администратором или пользователем моментально инвалидирует все активные сессии.
- **Защита от случайного удаления:** База данных блокирует удаление или понижение прав последнего администратора.

---

## 5. Защита файлов медиатеки, квоты и архивы ZIP

- **Двухступенчатая защита от удаления:** Ротатор удаляет или перемещает файлы только внутри подтверждённого каталога `discovery_dir` и только если файл зарегистрирован в таблице `managed_files`. Посторонние файлы пользователя никогда не затрагиваются.
- **Изоляция библиотек дедупликации:** Таблица `global_library_index` использует составной первичный ключ `(user_id, file_path)`, чтобы пересекающиеся каталоги не перезаписывали владельца. Кросс-пользовательские ссылки по умолчанию отключены (`DEDUP_CROSS_USER=0`), а при включении исключаются все подтверждённые каталоги `discovery_dir`.
- **Логическая квота `discovery_dir` по inodes:** Квота учитывает уникальные `(st_dev, st_ino)` строго внутри области управляемых файлов `discovery_dir` и уменьшает счётчик при удалении последней управляемой ссылки в этой области (внешние хардлинки в основной библиотеке не вызывают лишнего удаления). Серверные квоты ZIP (`zip_part_max_mb`, `zip_max_job_mb`, `zip_max_files_per_job`, `zip_total_budget_mb`, `zip_min_free_mb`) контролируются watchdog-потоком и задаются в админке.
- **Многочастные ZIP и cookie-авторизация:** Большие архивы делятся на части по 1.8 ГБ без сжатия (`ZIP_STORED`). Скачивание защищено одноразовыми `HttpOnly; SameSite=Strict` cookie (токены не светятся в URL и логах Nginx), а завершённые архивы удаляются после 120-секундного таймера.

---

## 6. Защита резервных копий и блокировки обслуживания

- **Шифрование бэкапов AES-256-CBC:** При создании бэкапа в `install.sh` запрашивается пароль шифрования OpenSSL:
  ```bash
  openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -salt
  ```
  Пароль находится только в оперативной памяти Bash на время обновления и стирается при выходе.
- **Предупреждение при отказе:** При отказе от шифрования установщик выводит предупреждение о наличии ключей и токенов и требует подтверждения `y/N`.
- **Блокировка обслуживания:** Перед обновлением или восстановлением установщик запрашивает блокировки `daily_discovery.lock` и `mb_prefetch.lock`, останавливая службы во избежание повреждения базы данных во время активных задач.

---

## 7. Песочница systemd и принцип наименьших привилегий

Службы `discovery-web.service` и `discovery-mb-prefetch.service` защищены директивами systemd:
- `ProtectSystem=strict` (системные каталоги доступны только для чтения).
- `ProtectHome=true` (папки пользователей и root полностью скрыты).
- `PrivateTmp=true` (изолированный каталог `/tmp`).
- `PrivateDevices=true` (запрет доступа к физическим устройствам).
- `ProtectKernelTunables=true`, `ProtectKernelModules=true`, `ProtectControlGroups=true`.
- `RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX`.
- `LockPersonality=true`.
- `NoNewPrivileges=true` (запрет повышения привилегий через SUID).
- `CapabilityBoundingSet=` (полный сброс привилегий ядра Linux).
- `UMask=0027`.
- Запись разрешена строго в папки состояния, логов, `/dev/shm` и подтверждённую музыкальную папку.


---

## 8. Additional Security Boundaries & Limitations / Дополнительные границы безопасности

- **Server-Side Cookie Sessions & CSRF Protection (EN):** Browser authentication uses opaque 256-bit server-side sessions stored in `web_sessions` and transported via an `HttpOnly; SameSite=Strict` cookie (`dd_session`). Daily Discovery never reads or removes `localStorage["token"]` (shared origin with Navidrome), and `DD_CLEAR_SITE_DATA` must remain `0` when served as a subpath alongside Navidrome. Prefix stripping enforces exact `/` path boundaries, and Nginx templates preserve non-standard ports via `$http_host` for Login CSRF `Origin` checks. All mutating cookie-authenticated requests (`POST`/`PUT`/`PATCH`/`DELETE`) enforce double-submit CSRF verification (`X-CSRF-Token` header matched against `csrf_token_hash`); non-ambient `Bearer` / `X-ND-Token` API requests do not require CSRF. Plaintext Navidrome JWT tokens are encrypted at rest on the server (`u3enc:`) and validated via in-memory cache (`AUTH_CACHE_TTL_SEC=15`). Deploying on a dedicated subdomain/origin is still recommended when exposing to the internet.
- **Secret Redaction, OCC Validation & Plugin Updater (EN):** `FORBIDDEN_QUERY_SECRET_KEYS` and log redaction cover `arl`, `user_auth_token`, `password_or_token`, and `app_secret`. Unauthenticated `/api/auth/logout` only inserts well-formed JWTs into `revoked_tokens` under per-IP rate limiting. Host `occ` commands are verified by Nextcloud root markers (`console.php`, `version.php`, `core/`, `config/config.php`) rather than hardcoded paths, while rejecting temp/app directories. `plugins/ytdlp/update_ytdlp.sh` is generated at install time (`root:root 0700`) only when the user opts into `yt-dlp`.
- **Token Revocation & Global Logout (EN):** Logging out is global across all browser sessions of the user: it bumps `auth_version`, revokes all `web_sessions`, pairing tokens, and `dd_zip_*` cookies, cancels active provider auth flows (OAuth/PTY/2FA API), and records verified Navidrome tokens up to their verified expiry (`REVOKED_VERIFIED_TOKEN_MAX_DAYS=365`; unverified tokens capped to `REVOKED_TOKEN_MAX_DAYS=7`). Transient Navidrome outages (`HTTP 503`) preserve existing `web_sessions` without false logout. Login requests verify `Origin` (scheme + host) and `Sec-Fetch-Site` against Login CSRF. If the server is unreachable during logout, the UI notifies the user that server-side revocation could not be confirmed.
- **Grants & Account Lifecycle (EN):** Pairing tokens and ZIP download grants are bound to immutable `(user_id, auth_version)`. Password resets, role changes, SSO deactivation, or account deletion bump `auth_version`, immediately revoke all active web sessions, and automatically cancel queued background tasks (`discovery_run`, `weekly_sync`, `provider_download`, `lb_warmup_jobs`). Non-empty unbound profiles (`is_profile_non_empty`) require explicit administrator binding (`POST /api/admin/user/bind-nd-id`). Legacy `?ticket=` ZIP query parameters are disabled by default (`ZIP_ALLOW_QUERY_TICKET=0`).
- **Space-Saving Deduplication Modes & Inode Safety (EN):** When cross-user library reuse is enabled (`DEDUP_CROSS_USER=1`), three modes are supported:
  1. `copy`: Makes an independent regular copy. Completely safe across all filesystems.
  2. `hardlink`: Uses `os.link()` (0 extra space on the same filesystem). Unlinking or moving one copy never deletes the other, but in-place tag edits modify the shared inode.
  3. `reflink`: Uses Linux Copy-on-Write `FICLONE` ioctl (0 extra space on Btrfs/XFS `reflink=1`/bcachefs). Fully isolates in-place tag edits and is safe for Nextcloud. Reflink capability is automatically probed and cached by `st_dev`. Cross-mount links automatically fall back to `copy`.
- **Single-Worker Process Model (EN):** Run `uvicorn` strictly with `--workers 1`. `dd-worker` holds an exclusive lock (`state/.web_worker.lock`) to prevent duplicate background workers.
- **Checksum Verification Scope & Remaining Boundaries (EN):** `SHA256SUMS` verification protects against download corruption and transport mismatch, but does not replace upstream source trust. Automated `yadal` Linux builds publish immutable auto-incremented `-rN` release tags without `--clobber`. When `YAMDL_BACKEND="auto"`, a fallback to `yamdl` CLI tries `flac` then `mp3` (when `allow_lossy=True`) and passes `--token` in `/proc` (set `YAMDL_BACKEND="native"` for strict isolation). In `full` mode, accounts bind to immutable `(nd_instance_key, nd_external_id)`: recreating a Navidrome user with the same `username` produces a new ID and is blocked with `HTTP 403` against bound rows, while non-empty unbound rows require explicit administrator binding. Private/loopback/link-local proxies in `yamdl` are blocked by default against SSRF unless enabled by admin (`YAMDL_ALLOW_PRIVATE_PROXY=1`); for strict protection against DNS rebinding, pair with host-level outbound firewall rules (`nftables`). `requirements.txt` uses `>=` lower bounds monitored weekly via `pip-audit`.
- **Job File Identity Guard (EN):** `job_files` stores `(dev_id, inode, size_bytes, mtime_ns, sha256_prefix)` and verifies files with `O_NOFOLLOW` before unlinking. `gamdl` isolates all download modes in private `.gamdl_stage_*` directories.
- **Backups & Maintenance Lock (EN):** Without a controlling TTY, `install.sh` refuses to create plaintext backups unless `--allow-plaintext-backup` or `BACKUP_ENC_PASS_FILE` is explicitly provided. Updates and restores hold an exclusive `flock` on `/var/lock/daily_discovery_maint.lock` (shared `LOCK_SH` respected by `daily_discovery.py`, `mb_prefetch.py`, and `dd-worker`).
- **Серверные cookie-сессии и защита CSRF (RU):** Браузерная авторизация использует серверные непрозрачные 256-битные сессии из таблицы `web_sessions`, передаваемые через `HttpOnly; SameSite=Strict` cookie (`dd_session`). Приложение не читает и не удаляет `localStorage["token"]` (общий origin с Navidrome), а `DD_CLEAR_SITE_DATA` при работе подпутем должен оставаться `0`. Проверка префикса соблюдает точную границу `/`, а шаблон Nginx передаёт `$http_host` для корректной проверки `Origin` на нестандартных портах. Все изменяющие запросы (`POST`/`PUT`/`PATCH`/`DELETE`) защищены проверкой `X-CSRF-Token`. Токены Navidrome хранятся на сервере в зашифрованном виде (`u3enc:`). Для интернет-доступа по-прежнему рекомендуется отдельный домен/поддомен (origin).
- **Редакция секретов, проверка OCC и обновлятор плагинов (RU):** `FORBIDDEN_QUERY_SECRET_KEYS` и маскирование логов покрывают `arl`, `user_auth_token`, `password_or_token` и `app_secret`. Неаутентифицированный `/api/auth/logout` ограничивается rate-limit по IP и записывает в `revoked_tokens` только корректные JWT. Команды `occ` на хосте проверяются по маркерам корня Nextcloud (`console.php`, `version.php`, `core/`, `config/config.php`) без привязки к `/var/www/` и с запретом временных/системных папок приложения. Скрипт `plugins/ytdlp/update_ytdlp.sh` создаётся установщиком (`root:root 0700`) только после согласия на установку `yt-dlp`.
- **Отзыв токенов и глобальный выход (RU):** Выход из системы действует глобально на все устройства пользователя: увеличивает `auth_version`, удаляет все `web_sessions`, pairing-токены и `dd_zip_*` cookies, отменяет активные потоки авторизации провайдеров (OAuth/PTY/2FA API) и вносит проверенный токен в `revoked_tokens` на весь срок его действия (`REVOKED_VERIFIED_TOKEN_MAX_DAYS=365`, для непроверенных — `REVOKED_TOKEN_MAX_DAYS=7`). Кратковременная недоступность Navidrome (`HTTP 503`) сохраняет активные `web_sessions` без сброса входа. Вход на `/api/auth/login` защищён от Login CSRF проверкой `Origin` (схема + хост) и `Sec-Fetch-Site`. При сетевом сбое при выходе интерфейс предупреждает пользователя. Пользовательские прокси по умолчанию блокируют приватные/loopback/link-local IP (`YAMDL_ALLOW_PRIVATE_PROXY=0`); для абсолютной защиты от DNS-rebinding рекомендуется настроить исходящий firewall (`nftables`).
- **Жизненный цикл учётных записей и отмена задач (RU):** Смена пароля, прав или выключение SSO увеличивает `auth_version`, моментально отзывает все активные веб-сессии пользователя, pairing-токены и ZIP-grants (`?ticket=` выключен по умолчанию) и автоматически отменяет стоящие в очереди фоновые задачи (`discovery_run`, `weekly_sync`, `provider_download`, `lb_warmup_jobs`). Непустые непривязанные профили (`is_profile_non_empty`) защищены от случайной автопривязки по имени и требуют подтверждения администратором (`POST /api/admin/user/bind-nd-id`).
- **Режимы экономии места и безопасность хардлинков/рефлинков (RU):** При включённом повторном использовании чужих библиотек (`DEDUP_CROSS_USER=1`) доступны три режима:
  1. `copy`: независимая копия файла (безопасна на любых файловых системах).
  2. `hardlink`: общий `inode` (0 доп. места на одном разделе). Удаление или перенос ссылки не затрагивает оригинал (ядро уменьшает счётчик `st_nlink`), однако правка тегов «на месте» затронет оба файла.
  3. `reflink`: CoW-клонирование через системный вызов Linux `FICLONE` (0 доп. места на Btrfs/XFS `reflink=1`/bcachefs). Полностью изолирует любые правки тегов и безопасно для Nextcloud. Поддержка проверяется системным вызовом и кешируется по `st_dev`; при разных разделах выполняется откат на `copy`.
- **Инфраструктура и сборка (RU):** Запуск `uvicorn` поддерживается строго с `--workers 1`. Проверка `SHA256SUMS` защищает от порчи/подмены при передаче, но не заменяет доверие к upstream-источнику; релизы `yadal` выпускаются с неизменяемыми тегами `-rN` без `--clobber`. При `YAMDL_BACKEND="auto"` откат к CLI `yamdl` передаёт `--token` в `/proc` (для строгой изоляции используйте `YAMDL_BACKEND="native"`). В `requirements.txt` заданы нижние границы `>=`, проверяемые еженедельно в CI через `pip-audit`.
