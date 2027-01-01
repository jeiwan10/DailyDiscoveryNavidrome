# Daily Discovery для Navidrome — Полная техническая документация и архитектура системы (схема v3)

> **🤖 Дисклеймер о разработке:** Проект изначально спроектирован при участии нейросетей, затем прошёл аудит безопасности, переработку схемы идентичности (`v3.0.0` UUID-first) и проверку в реальных Linux-окружениях. Встроен механизм шифрованных резервных копий и восстановления (`install.sh --restore`, AES-256-CBC PBKDF2 200k).

> **⚖️ Правовое уведомление:** Daily Discovery **НЕ является** средством обхода DRM, взлома шифрования или нарушения правил сервисов. Это self-hosted оркестратор медиатеки Navidrome с опциональными адаптерами внешних утилит (`yadal`, `yamdl`, `gamdl` и плагином `yamdl_native v1.3.2`). Репозиторий не содержит DRM-ключей (`.wvd`/`.prd`), защищённого аудиоконтента или зашитых токенов. Использование неофициальных клиентов стриминговых платформ может нарушать их ToS и приводить к блокировке аккаунтов (включая связанный **Yandex ID** или **Apple Account**). По возможности используйте отдельные аккаунты. Подробнее — в [SECURITY.md](../SECURITY.md).

---

## 1. Назначение проекта, состав репозиториев и стек технологий

Daily Discovery — это self-hosted альтернатива Discover Weekly / Release Radar для серверов **[Navidrome](https://www.navidrome.org/)** (Subsonic API). Система объединяет:
1. Коллаборативную фильтрацию (CF) **ListenBrainz** (ежедневные рекомендации + `LB Weekly Exploration` и `LB Weekly Jams`).
2. Кэширование метаданных и ISRC из **MusicBrainz WS2**.
3. Повторное использование уже имеющейся локальной музыки через хардлинки/симлинки без повторного скачивания.
4. Подключаемых провайдеров загрузки (**TIDAL**, **Яндекс.Музыка**, **Apple Music**) с обязательной проверкой целостности аудиопотока.
5. Ротируемые плейлисты (`Daily Discovery 1..3`) с обратной связью по лайкам (лайкнутые треки переносятся в постоянную папку `Various`, нелайкнутые удаляются по сроку хранения или квоте FIFO).
6. Многопользовательский веб-портал (5 адаптивных тем, RU/EN) с автономным режимом `--downloaders-only` и интеграцией **Nextcloud `occ files:scan`**.

### 1.1 Два связанных репозитория
| Репозиторий | Путь развёртывания | Версия | Назначение |
|---|---|---|---|
| `DailyDiscoveryNavidrome` | `/opt/daily_discovery/` | Динамически (`version.txt` / GitHub Releases, `schema_version = 3`) | Веб-портал, SQLite, воркеры, ротатор, префетчер, провайдеры, `install.sh` |
| `DailyDiscoveryNavidrome-yamdl-native` | `/opt/daily_discovery/plugins/yamdl-native/` | `releases/latest` (`PLUGIN_API_VERSION = 1`, GPL-3.0) | Опциональный нативный плагин загрузки Яндекс.Музыки в RAM без передачи `--token` в `/proc/<pid>/cmdline` |
| `yadal` | `/opt/daily_discovery/plugins/yadal/yadal` | Закреплённый rev `683d16b6` (GPL-3.0) | Автономный бинарник TIDAL |
| `yamdl` | `/opt/daily_discovery/plugins/yamdl/yamdl` | Релизы GitHub (MIT) | Автономный бинарник CLI Яндекс.Музыки |
| `yt-dlp` | `/opt/daily_discovery/plugins/ytdlp/yt-dlp` | Генерируемый `plugins/ytdlp/update_ytdlp.sh` (Unlicense) | Автономный бинарник, устанавливается/обновляется локально (папка `plugins/` в git отсутствует) |
| `streamrip` (Deezer и Qobuz) | `/opt/daily_discovery/plugins/streamrip/venv/` | Изолированный мини-venv `>=2.2,<3` (GPL-3.0-only) | Общий CLI/API-раннер для Python < 3.14 |

### 1.2 Используемые библиотеки и внешние бинарники
- **Python `>= 3.10`** (`requirements.txt`):
  - `fastapi>=0.115.8` и `starlette>=0.45.3` — REST API, потоковые ответы (`StreamingResponse`), pre-body ASGI middleware.
  - `uvicorn>=0.34.0` — ASGI-сервер (строго **`--workers 1`**, чтобы не дублировать фоновые потоки).
  - `python-multipart>=0.0.21` — разбор форм и загрузки файлов (плейлисты до 5 МБ, `apple-auth.json` до 512 КБ по умолч. через `GAMDL_MAX_AUTH_STATE_KB`, макс. 4 МБ; лимит тела маршрута 1 МБ по умолч.).
  - `cryptography>=44.0.0` — `Fernet` + `HKDF-SHA256` для по-пользовательского шифрования токенов, прокси и сессий.
  - `yandex-music[crypto]>=3.2.0` — API Яндекс.Музыки, Device Flow OAuth, поиск, лайки и расшифровка `encraw`-потоков в памяти (LGPL-3.0).
  - `ytmusicapi>=1.12.0` — клиент поиска YouTube Music (MIT; входит в основной `requirements.txt`).
  - Стандартная библиотека Python: `sqlite3` (WAL + Backup API), `hashlib.scrypt`, `fcntl.flock`, `pty`/`select`, `zipfile` (`ZIP_STORED`), `urllib.request`, `subprocess`.
- **Опциональные пакеты:** `gamdl[widevine]>=5,<6` (MIT) в основном venv; `streamrip>=2.2,<3` (GPL-3.0-only) в изолированном мини-venv `plugins/streamrip/venv/` (общий для Deezer и Qobuz).
- **Системные бинарники и службы:**
  - `ffprobe` и `ffmpeg` — обязательная верификация реального аудиопотока (плюс 0.25 с декодирования `ffmpeg -xerror`) и lossless-ремукс с тегами/обложками (`-c copy`).
  - `yadal` (`/opt/daily_discovery/plugins/yadal/yadal`, Rust, закреплённый коммит `683d16b6bd88c45bc3493411ee384a6fc9ea8b72`, GPL-3.0) — загрузчик TIDAL.
  - `yamdl` (`/opt/daily_discovery/plugins/yamdl/yamdl`, Go CLI, MIT) — резервный CLI-загрузчик Яндекс.Музыки при `YAMDL_BACKEND="auto"` или `"cli"`.
  - `curl` — ставится через `ensure_curl_installed()` для `install.sh` и проксируемого поиска Bandcamp в `ytdlp.py`.
  - `nginx` — reverse proxy, TLS, rate limiting, строгий CSP, инъекция ссылки `footer_link.js` в Navidrome.
  - `openssl` — шифрование полных резервных копий (`AES-256-CBC`, `PBKDF2`, `200000` итераций).
  - `systemd` (песочница и таймер), `cron`, `logrotate`.

---

## 2. Общая архитектура и взаимодействие компонентов

Внутри Linux-хоста система разделена на несколько процессов и изолированных потоков, обменивающихся состоянием через **SQLite в режиме WAL** и персистентные файлы блокировок `flock`.

- **`discovery-web.service`** (`web_panel.py`, порт `127.0.0.1:8765`, `--workers 1`) обслуживает HTTP API и статический фронтенд. Внутри него работают три фоновых потока-демона (`dd-worker-batch`, `dd-worker-interactive` и `dd-lb-warmup`):
  - `dd-worker` (`discovery_modules/worker.py`) — удерживает эксклюзивный `state/.web_worker.lock`, разбирает очередь `jobs_queue`, выполняет `provider_download`, `nextcloud_scan`, запускает `daily_discovery.py` для `discovery_run` и `weekly_sync`, чистит просроченные ZIP и старые записи истории, обслуживает планировщик автосборки (`playlist_schedule_batches`).
  - `dd-lb-warmup` (`discovery_modules/lb_warmup.py`) — полностью изолированный поток отправки истории прослушиваний в ListenBrainz (`/1/submit-listens`), чтобы массовый прогрев никогда не блокировал скачивания и ротации.
- **`discovery-mb-prefetch.service` + `.timer`** (`mb_prefetch.py`) запускается по таймеру каждые 20 минут, удерживает собственный `state/mb_prefetch.lock`, ходит в ListenBrainz CF и MusicBrainz WS2 и наполняет `mb_cache`.
- **Недельный `cron`** запускает `daily_discovery.py --cron` с рандомизированным джиттером (с проверкой `playlist_sync_auto_enabled` и интервала `interval_days`).
- **Блокировка обслуживания (`DD_MAINT_LOCK`, `/var/lock/daily_discovery_maint.lock`):** `install.sh --update/--restore` берёт эксклюзивный `LOCK_EX`, а `daily_discovery.py`, `mb_prefetch.py` и `dd-worker` уважают разделяемый `LOCK_SH` — во время обновления или бэкапа фоновые задачи не пишут в БД и не ломают состояние.

<details>
<summary><b>📐 Схема архитектуры и потоков данных (Mermaid)</b></summary>

```mermaid
flowchart TB
    subgraph Client ["Клиент и прокси"]
        Browser["Браузер (5 тем, Zero-Inline JS)"]
        Nginx["Nginx (TLS / Rate-Limit / CSP / footer_link.js)"]
    end

    subgraph WebProc ["discovery-web.service (--workers 1)"]
        ASGI["_StrictBodyLimitASGI + prefix_middleware"]
        API["FastAPI Роутер (web_panel.py)"]
        Worker["dd-worker (.web_worker.lock)"]
        Warmup["dd-lb-warmup (изолированный поток)"]
    end

    subgraph Sched ["Отдельные процессы"]
        Prefetch["mb_prefetch.py (mb_prefetch.lock)"]
        Rotator["daily_discovery.py (daily_discovery.lock)"]
    end

    subgraph Storage ["Хранилище и изоляция"]
        DB[("SQLite WAL v3 (user_id UUID PK)")]
        Enc["state/users/id_<user_id>/*.enc (u3enc:)"]
        RAM["/dev/shm (0700) — расшифровка сессий"]
        Music["Медиатека (1775 sticky bit)"]
    end

    subgraph Ext ["Внешние сервисы и утилиты"]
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

## 3. Режимы работы (`full` и `downloaders_only`)

Выбирается через `APP_MODE` в `.env`:

| Возможность | `full` (Navidrome SSO) | `downloaders_only` (`--downloaders-only`) |
|---|:---:|:---:|
| Аутентификация | Navidrome JWT + привязка `(nd_instance_key, nd_external_id)` | Локальный `scrypt` (`N=32768`, `maxmem`) + 256-битные сессии (`SHA-256` в БД) |
| Модель пользователей | Многопользовательская | Один локальный администратор (Вариант 2) |
| `Daily Discovery 1..3` и `LB Weekly` | Включено | Отключено (`daily_discovery.py` сразу завершается) |
| Прогрев LB и префетчер MB | Включено | Отключено (таймер остановлен) |
| Загрузчик, поиск, многочастный ZIP | Включено | Включено |
| Папки (`1775`) и Nextcloud `occ` | Включено | Включено |
| 5 тем и RU/EN локализация | Включено | Включено |

### 3.1 Автономная аутентификация (`discovery_modules/local_auth.py`)
- Пароли никогда не хранятся в открытом виде: только `scrypt$N$r$p$salt_b64$dk_b64` с явным `maxmem`. При логине старые хеши с меньшим `N` автоматически перехешируются.
- В `local_sessions` хранится только `SHA-256` от случайного `secrets.token_urlsafe(32)`.
- При смене пароля или роли увеличивается `local_auth.auth_version`, все старые сессии мгновенно удаляются, а параллельный вход с устаревшим `expected_auth_version` отклоняется.
- Если у локального пользователя выставлен `must_change=1`, бэкенд блокирует всё кроме `/api/auth/change-password`, `/api/auth/logout`, `/api/auth/me`, а фронтенд показывает **изолированный экран смены пароля** без запросов к `/api/config`, `/api/jobs` и `/api/logs`.
- Переход в полный режим выполняется командой `sudo bash install.sh --update --activate-navidrome` (перепривязывает хранилище, перешифровывает `.enc`-файлы при смене `user_id`, вызывает `disable_local_auth()`, включает таймер и cron).

---

## 4. Модель идентичности `v3.0.0`, схема БД и миграция `v2 → v3`

### 4.1 Почему `v3.0.0` перешёл на неизменяемый UUID (`user_id`)
В `v2` первичным ключом был `username`. Если администратор Navidrome удалял пользователя `alice` и создавал *другого* человека с тем же именем `alice`, новый владелец наследовал старые настройки, историю, прокси и подключённые сервисы. Кроме того, переименование логина разрывало связь с каталогом и ключом HKDF.

В **`v3.0.0` (`schema_version = 3`)**:
- Единственный неизменяемый ключ во всех таблицах — `user_id` (32-символьный hex UUIDv4).
- `username` — изменяемый атрибут (`UNIQUE COLLATE NOCASE`), хранится в `users` и как snapshot для отображения в логах/карточках задач.
- При входе через Navidrome пара **`(nd_instance_key, nd_external_id)`** однозначно связывает внешний аккаунт с `user_id` (где `nd_instance_key = sha256(normalized NAVIDROME_URL)[:16]`).
  - Если `(inst, nd_uid)` найден и `username` изменился — выполняется **бесшовное переименование** без потери токенов, прокси, папок и плейлистов!
  - Если по `username` найдена строка с **другим** `nd_external_id` — **жёсткий отказ `HTTP 403`** (`external_identity_mismatch`).
  - Если `/api/user` недоступен и сработал `keepalive`-fallback (`nd_uid == ""`), привязать такую сессию к строке с уже заполненным `nd_external_id` **запрещено** (`HTTP 403`).
- Контекст ключей `HKDF-SHA256` переведён на `salt = f"uid:{user_id}".encode("utf-8")` с префиксом шифротекста **`u3enc:`**.
- Каталоги пользователей на диске: `state/users/id_<user_id>/` с маркером `.owner = uid:<user_id>`.
- Персональные ключи в `app_settings` используют `:user_id`: `yadal_session_idx:<uid>`, `gamdl_storefront:<uid>`, `gamdl_storefront_manual:<uid>`, `storage_progress:<uid>`, `mb_prefetch_act_ts:<uid>`.

### 4.2 Теневая миграция `discovery_modules/migrate_v3.py`
Если `db.py` встречает старую базу `v2` (`schema_version < 3`), `init_db()` отказывается стартовать (`LegacySchemaError`), чтобы никогда не повредить старые данные.
- `--check` — read-only проверка версии схемы, числа пользователей, БД-секретов, `.enc`-файлов, пригодности `.master.key` и совпадений с RO `navidrome.db`.
- `--dry-run` — собирает теневую БД `daily_discovery.db.v3.tmp.<ts>` и staging-каталог `state/users/.v3_stage_<ts>/`, перешифровывает каждый секрет из `uenc:` в `u3enc:`, выполняет **побайтовую проверку расшифровки (round-trip)**, прогоняет `PRAGMA integrity_check` и `PRAGMA foreign_key_check`, затем удаляет временные файлы.
- `--migrate` — выполняет те же шаги и **атомарно переключает** комплект только после успеха всех проверок:
  - старая БД сохраняется через SQLite Backup API в `daily_discovery.db.v2.bak.<ts>`;
  - старые каталоги пользователей переносятся в `state/users/_legacy_v2_bak_<ts>/` (ничего не удаляется);
  - старые строки `managed_files` помечаются `identity_status='legacy_unverified'`;
  - записывается контрольный маркер `master_key_check`.
- В `install.sh --update` встроен интерактивный запрос перед миграцией: при ответе **`n`** обновление безопасно откатывается с сохранением рабочей `v2`.

<details>
<summary><b>🗄️ Полный DDL схемы SQLite v3.0.0 (единый источник истины: <code>create_v3_schema()</code> в <code>discovery_modules/db.py</code>)</b></summary>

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
    quota_gb REAL NOT NULL DEFAULT 5.0,         -- 0 = без лимита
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
    nc_occ_cmd TEXT NOT NULL DEFAULT '',        -- устарело, игнорируется resolve_occ_cmd()
    nc_occ_profile TEXT NOT NULL DEFAULT '',    -- имя доверенного пресета из app_settings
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

## 5. Ключевые алгоритмы и рабочие процессы

### 5.1 Ротация плейлистов (`daily_discovery.py`)
1. **Полное сканирование библиотеки и обратная связь:** загружает 100% не-`missing` библиотеки одним детерминированным проходом `search3(query="", songCount=500, songOffset=...)` (fallback на `getRandomSongs` только если сторонний Subsonic-сервер вернул пустой ответ для `query=""`). При неполном скане удаления отключаются. Очистка Missing Files пока оставлена на стороне PID-матчинга / `ND_SCANNER_PURGEMISSING` в Navidrome; Daily Discovery запускает обычный `startScan` после feedback-переносов/удалений, очистки по квоте и удаления файлов задачи в UI.
   - Лайкнутые треки (если не играют прямо сейчас) переносятся в `Various` и снимаются с учёта в `managed_files`.
   - Нелайкнутые треки старше `RETENTION_DAYS` удаляются только при успешной проверке отпечатка.
2. **Контроль логической квоты (`enforce_user_quota`):** считает уникальные `(st_dev, st_ino)` строго внутри управляемого `discovery_dir`. При превышении `quota_gb` удаляет самые старые нелайкнутые и неиграющие файлы FIFO. Внешние хардлинки в основной библиотеке не вызывают лишних удалений.
3. **Двухступенчатая защита плейлистов:** целевой плейлист `Daily Discovery 1..3` или `LB Weekly ...` обновляется только если его Subsonic `id` записан в `playlist_state` для этого `user_id` **и** поле `owner` совпадает с логином пользователя (при пустом `owner` доступ блокируется, если `SUBSONIC_ALLOW_EMPTY_OWNER=0`).
4. **Точная целочисленная математика долей:** чтобы гарантировать потолок рекомендаций `max_rec_pct` без расхождений банковского `round()` Python и `Math.round()` JS, используется строгая целочисленная формула (и на сервере в `resolve_effective_playlist_params`, и в слайдере `static/app.js`):
   - `max_rec_count = (eff_total * max_rec_pct) // 100`
   - `min_local_count = eff_total - max_rec_count`
   - `local_count = max(min_local_count, min(eff_total, (eff_total * eff_local + 99) // 100))`
   - `rec_count = eff_total - local_count`
   - При нехватке локальных треков в конце `build_playlist_tracks()` доля рекомендаций повторно подрезается по фактической длине `existing_ids`!
5. **Раздельные ключи и резервирование артистов:**
   - `dedup_norm` (`normalize_dedup_text`) сохраняет маркеры `live`, `remix`, `acoustic`, `demo`, `instrumental` для точного сопоставления файлов в индексе дедупликации.
   - `norm` (`normalize_track`) используется для разнообразия слота.
   - Во время скачивания/линковки слоты хранятся в локальных `pending_norms`/`pending_artists`. В общие `shared_picked_norms`/`shared_artist_counts` переносятся **только** треки, реально получившие `song_id` после сканирования Navidrome!
6. **Безопасное обновление `sync_playlist()` — Append-Then-Remove:**
   - Сначала новые `song_ids` дописываются порциями по 50 **после** старых треков (плейлист никогда не бывает пустым даже при обрыве связи или `SIGKILL`).
   - Старые индексы `0..old_len-1` удаляются одним запросом только после успеха всех добавлений.
   - При исключении во время добавления код сверяет префикс `cur_ids[:old_len] == old_ids` и удаляет **только** реально дописанный нами хвост `old_len..len(cur_ids)-1`.
7. **Типизированный отказ по качеству:** `DownloadResult.reason` разделяет `not_in_catalog`, `policy_rejected`, `temp_error`, `provider_unavailable`, `auth_error`. Отказ `lossless_unavailable` при строгой политике (`yamdl_lossy_policy="no"`) возвращает `reason="policy_rejected"` — он **не** ломает circuit breaker и **не** попадает в `blacklist`. Настоящие `not_in_catalog` хранятся в `blacklist` с TTL (`BLACKLIST_TTL_DAYS=30`).
8. **Повышение уникальности плейлистов (`users.pl_enhance_uniqueness`):** при включении галочки в Управление → Плейлисты → Параметры сборки `_load_other_slots_tracks()` проверяет два других слота `Daily Discovery` (плюс уже собранные слоты при `--init`). Локальные треки выбираются с приоритетом нулевого пересечения (мягкий добор `1 → 2` только если уникальной библиотеки не хватает). Для рекомендаций резервируется минимум `ceil(rec_target / 2)` уникальных треков (например 150 при 50/50 → 75 своих / 38 уник. рек. / 37 гибких; 200 при 25/75 → 50 своих / 75 уник. рек. / 75 гибких), `max_per_artist` применяется на каждый плейлист отдельно, в лог пишется `[UNIQUENESS]`. `daily_discovery.py --cron` также учитывает `next_run_at` при `last_run_at == 0`.

### 5.2 Предзагрузка MusicBrainz (`mb_prefetch.py`)
Работает под отдельным `state/mb_prefetch.lock`. Расшифровывает `lb_token_enc` через `decrypt_user_secret(..., user_id, legacy_username=username)`.
- 12-часовой отсчёт (`MB_PREFETCH_INTERVAL_HOURS`) сбрасывается (`mb_prefetch_last_success_at`) **только** при полном успехе по всем пользователям без `GLOBAL_503` и сетевых ошибок.
- Ошибки одного пользователя ListenBrainz (HTTP 400–404) пропускаются с `WARN`, не запуская глобальный backoff.
- Активация рекомендаций выставляет `mb_prefetch_requested=1` (немедленный запуск с уважением активного backoff).

<details>
<summary><b>🔁 Конечный автомат <code>mb_prefetch.py</code> (Mermaid)</b></summary>

```mermaid
stateDiagram-v2
    [*] --> Tick: systemd timer (каждые 20 мин)
    Tick --> Lock: flock mb_prefetch.lock
    Lock --> [*]: занято или APP_MODE=downloaders_only
    Lock --> Backoff: свободно
    Backoff --> [*]: активен retry_after
    Backoff --> Interval: очередь пуста
    Interval --> [*]: интервал не истёк и нет --force/requested
    Interval --> FetchLB: запуск цикла
    FetchLB --> QueryMB: собрать MBID всех активных пользователей
    QueryMB --> Defer503: GLOBAL_503 -> экспоненциальная пауза
    QueryMB --> Save: запись в mb_cache
    Save --> Reset: всё успешно без ошибок сети
    Save --> Keep: остались хвосты/ошибки
    Reset --> [*]
    Keep --> [*]
    Defer503 --> [*]
```

</details>

### 5.3 Прогрев ListenBrainz (`discovery_modules/lb_warmup.py`)
- Принимает текст (`Artist - Title`), файлы `.m3u/.m3u8/.txt/.csv/.json` (до 5 МБ, семафор парсинга `2`) и избранное из `navidrome` (`POST /rest/getStarred2`), `yadal`, `yamdl`.
- Ограничение: максимум 1 активная задача на `user_id` (уникальный частичный индекс `idx_lb_warmup_one_active`).
- **Атомарная отмена:** повторная проверка `_is_cancelled(job_id)` выполняется прямо перед `_submit_lb_batch()`, а финальный `UPDATE` использует `WHERE job_id=? AND status='running'` с проверкой `rowcount`, чтобы отмена не затиралась статусом `done`.

### 5.4 Провайдеры загрузки, верификация и отмена
Каждый скачанный файл во всех провайдерах проходит `verify_audio_file()` (`ffprobe` + 0.25 с декодирования `ffmpeg -xerror` с очищенным окружением `build_sanitized_media_env()`). Повреждённые/поддельные файлы отклоняются.
- **TIDAL (`yadal`):** PKCE OAuth через PTY, сессия шифруется в `yadal_session.enc` (`u3enc:`), расшифровывается во временный каталог `/dev/shm` под `RLock` + `flock`. Поиск по ISRC + title.
- **Яндекс.Музыка (`yamdl` / `yamdl_native v1.3.2`):** OAuth Device Flow. В режиме `YAMDL_BACKEND="auto"` используется `yamdl_native.py` (расшифровка `encraw` и токены в RAM, без `--token` в `/proc/<pid>/cmdline`, обязательный `ffprobe`, теги и обложки через `ffmpeg -c copy`). Временный staging медиафайлов `.yn_stage_*` размещается в `outdir` на диске. При `policy="auto"` плановые прогоны качают лучшее доступное без вопросов, а ручная загрузка в UI спрашивает **1 раз** на любом индексе трека (`awaiting_lossy_confirm` + `resume_from_idx`). `yes` — всегда макс. lossy, `no` — строго lossless. Персональный HTTP/HTTPS/SOCKS5 прокси хранится в `yamdl_proxy.enc`.
- **Apple Music (`gamdl`):** приоритетный способ — **Вариант A** (локальный вход на ПК + импорт `apple-auth.json` до 512 КБ по умолч. (`GAMDL_MAX_AUTH_STATE_KB`, макс. 4 МБ; лимит тела маршрута 1 МБ по умолч.) по одноразовому pairing-токену). Вариант B — прямой Python API в RAM (2FA в UI, пароль не сохраняется). Всегда `--no-config --no-database --concurrent-downloads 1` в приватном `.gamdl_stage_*`. Для `isrc:...` (в автосборке и при ручном вводе) вместо CLI-резолвера `gamdl` (который падает с `Media selection requires an interactive terminal` при наличии клипа и песни) используется `_resolve_isrc_to_song_url()`: сначала проверяет глобальный кэш `apple_isrc_cache` по `(isrc, storefront)`, при промахе вызывает `AppleMusicApi.get_songs_by_isrc()` (только `songs`, без `music-videos`), выбирает лучший вариант (`playParams`, `hi-res-lossless` > `lossless`, точное совпадение `artist`/`title`, студийный альбом приоритетнее сборников/Greatest Hits, самый ранний `releaseDate`), сохраняет в общий кэш (TTL `APPLE_ISRC_CACHE_TTL_DAYS=90`) и передаёт прямой URL в `gamdl rip` (при `404` устаревшая запись кэша удаляется).
- **Deezer (`streamrip`):** работает в изолированном мини-venv `plugins/streamrip/venv/bin/rip` (общий с Qobuz, Python `< 3.14`, `streamrip>=2.1,<3`). Cookie `arl` (`32..512` символов) шифруется в `state/users/id_<uid>/deezer_arl.enc` (`u3enc:`) и передаётся только через временный `/dev/shm/dd_srip_*/config.toml` с `--no-db` (не попадает в `/proc/<pid>/cmdline`). Перед загрузкой вызывается `verify_arl()` (`deezer.getUserData`) с проверкой `ok_acc` (разделяются `auth_error` и `temp_error`) и флага подписки `lossless` (FLAC 16-bit/44.1 kHz или MP3). Временный staging — `.deezer_stage_*` внутри `outdir`. При политике `lossy_policy="no"` реальный кодек проверяется через `ffprobe` по списку `_LOSSLESS_CODECS`; при наличии только lossy возвращается `policy_rejected` (не попадает в `blacklist` и не срывает circuit breaker), а ошибки верификации/пустой выгрузки честно помечаются `failed=True`. Публичный поиск работает без входа через `api.deezer.com` (при подборе трека сначала проверяются валидные ISRC).
- **Qobuz (`streamrip`):** использует тот же изолированный мини-venv `plugins/streamrip/venv/` (`rip` и `python`-хелпер на базе `streamrip.client.QobuzClient`). Авторизация по `user_id` (на практике в `play.qobuz.com` подходит заголовок **`X-App-Id`** из DevTools, так как Qobuz API v0.2 проверяет сессию по `user_auth_token` и сам возвращает реальный `user.id`; также подходит `user.id` из `user/login`) + **`user_auth_token`** (`X-User-Auth-Token`) + опциональные пользовательские `app_id` и `secrets`. Прямой вход по логину/паролю отключён Qobuz в пользу OAuth + reCAPTCHA, публичного PKCE `client_id` для self-hosted приложений нет. Данные шифруются в `state/users/id_<uid>/qobuz_auth.enc` (`u3enc:`) и передаются через временный `/dev/shm` `config.toml` (`--no-db`). Staging — `.qobuz_stage_*`. Максимальное качество (`qobuz_quality:<uid>`, по умолчанию `4`): `4` (Hi-Res FLAC 24-bit/до 192 кГц), `3` (24-bit/до 96 кГц), `2` (CD Lossless 16-bit/44.1 кГц), `1` (MP3 320 kbps) — действует и на ручную, и на автоматическую загрузку; откат от Hi-Res вниз до CD 16/44.1 идёт автоматически без подтверждения. Политика lossy (`qobuz_lossy_policy:<uid>`, по умолчанию `auto`): `auto` (автосборка качает лучшее доступное без вопросов; ручная загрузка спрашивает подтверждение `awaiting_lossy_confirm`, если `ffprobe` обнаружил MP3 320, кроме случая, когда пользователь сам выбрал потолок `1`; уже сохранённые lossless-треки в том же задании пропускаются по точному совпадению размера без дублирования `_1.flac`), `yes` (разрешает MP3 320 без вопросов), `no` (строго требует `quality >= 2` и lossless-кодек, возвращая `policy_rejected`).
- **yt-dlp (YouTube Music / SoundCloud / Bandcamp / YouTube):** автономный бинарник `plugins/ytdlp/yt-dlp` (`0750 root:<SVC_GROUP>`). Папка `plugins/` в git не хранится: скрипт `plugins/ytdlp/update_ytdlp.sh` (`root:root 0700`) генерируется установщиком `install.sh` только после согласия на установку `yt-dlp` и обслуживается недельным `discovery-ytdlp-update.timer` и UI-триггером `discovery-ytdlp-update.path`. Обновления проверяют `SHA2-256SUMS` + опциональный закреплённый GPG-ключ `ytdlp.gpg` (`SHA2-256SUMS.sig`), тест нового бинарника выполняется от `nobody` (`chmod 0755` на временный каталог), а чтение установленной версии — от `$SVC_USER`. Публичные релизы работают без входа; опциональные Netscape `cookies.txt` (до `2 МБ`, pre-body лимит маршрута `3 МБ`) сливаются под по-пользовательским `flock` (`.ytdlp_cookies.lock`) в отдельные зашифрованные файлы `ytdlp_cookies_bandcamp.enc`, `ytdlp_cookies_soundcloud.enc`, `ytdlp_cookies_youtube.enc` (legacy `ytdlp_cookies.enc` мигрирует безопасно без потери данных); в `/dev/shm` расшифровываются только cookies целевого сервиса. Поддерживается персональный HTTP/HTTPS/SOCKS5/SOCKS5h прокси (`ytdlp_proxy.enc`, подчиняется той же SSRF-политике админа, что и `yamdl`): при поиске Bandcamp прокси передаётся в `curl` (fail-closed при отсутствии `curl`), проверяются редиректы (до 3 шагов, запрет не-Bandcamp и приватных IP), выполняется `html.unescape` заголовков и строгая валидация домена `*.bandcamp.com`; в `ytmusicapi` прокси передаётся через `requests.Session` (либо fallback на `yt-dlp --proxy`). Автодетект JS-рантайма (`deno` или `node >= 20`), флаги `--ignore-config --no-exec`, `--` перед URL, 3 профиля fallback для YouTube HTTP 403, серверные лимиты `max_video_mb`, `max_audio_mb`, `max_playlist_items`. Режимы: `audio` (в `download_track` неберущиеся/несовпавшие результаты отклоняются как `not_in_catalog` вместо слепого выбора `hits[0]`), `video_separate` (отдельные потоки без перекодирования; одиночное видео отдаётся напрямую, плейлист пакуется в ZIP с `merge_instructions.txt`) и `video_remux` (`-c copy` в MKV/MP4). Staging — `.ytdlp_stage_*` / `.ytdlp_track_*`.
- **Отмена и удаление файлов задачи:** `SIGTERM` по process group (`killpg`), grace period 2.5 с, затем `SIGKILL`. При отмене проверяется полный реестр `count_job_files(job_id) > 0` (работает и после `resume_from_idx`). Удаление использует `os.open` родительского каталога (`O_DIRECTORY|O_NOFOLLOW`) + `os.unlink(..., dir_fd=p_fd)` со сверкой `(dev_id, inode, size_bytes, mtime_ns, sha256_prefix)`. Спорные/изменённые записи **остаются** в `job_files` со статусом `conflict`/`io_error`, а API и UI выводят `{deleted, missing, conflict, io_error, skipped}`.

### 5.5 Многочастные ZIP-архивы
- Файлы упаковываются без сжатия (`ZIP_STORED`) в части до `ZIP_PART_MAX_MB` (1800 МБ), **за исключением** одиночных треков и одиночных видеороликов у всех провайдеров (если URL распознан `_is_single_item_url()` и получен 1 медиафайл, либо выбран `target="direct"` для `video_separate`) — они отдаются в браузер напрямую файлом (`.flac`/`.m4a`/`.mp3`/`.opus`/`.mkv`/`.mp4`) без обёртки в `.zip`. Альбомы, плейлисты и сеты всегда пакуются в многочастный ZIP.
- До старта, каждые 3 секунды watchdog-потоком и перед каждым файлом проверяются серверные лимиты: `zip_max_job_mb`, `zip_max_files_per_job`, `zip_total_budget_mb`, `zip_min_free_mb` (резерв диска действует и для прямых загрузок).
- **Cookie-авторизация:** `POST /api/tidal/zip/{job_id}/prepare-cookie?part=N` выпускает **свежий** однократный `ticket` в `HttpOnly; SameSite=Strict` cookie с точным путём `{prefix}/api/tidal/zip/{job_id}` (`Secure` на HTTPS). Сырой `download_ticket` в JSON-ответах не возвращается (используется флаг `has_zip`).
- **Single-flight:** параллельная выгрузка одной части блокируется флагом `in_flight` (`HTTP 409`). После полной передачи (`sent == file_size`) `ticket` стирается, а TTL части сокращается до 120 с.
- **`_verify_zip_job_grant` (fail-closed):** требует совпадения `grant_user_id` и `grant_auth_version` (устаревшие задачи без гранта отклоняются).
- **`GET /api/tidal/status/{job_id}`:** строго read-only — ничего не удаляет и не меняет в БД, проверяя живость **всех** частей массива `parts`.

---

## 6. Механизмы безопасности: зачем и как реализованы

<details>
<summary><b>🛡️ Сводка мер защиты архитектуры v3.0.0</b></summary>

| Проблема (почему опасно) | Реализация защиты в `v3.0.0` |
|---|---|
| Удаление и повторное создание имени в Navidrome связывало нового человека со старой строкой `users` | `user_id` (UUIDv4) PK во всех таблицах, `(nd_instance_key, nd_external_id)` привязка, `403` на конфликт, запрет keepalive-привязки к привязанной строке |
| Отключение доступа и фоновые задачи расходились; `SSO_AUTO_ALLOW=1` мог вернуть заблокированного | `auth_version` растёт при смене роли/SSO/пароля; флаг `sso_explicitly_blocked=1`; TTL `_AUTH_CACHE` ограничен JWT `exp`; `_verify_job_grant()` в воркере до старта и до финала; отмена `queued` `weekly_sync` |
| Выход в `full`-режиме повышал `auth_version` по неподтверждённому JWT `sub`; чужой `exp` раздувал `revoked_tokens` | `auth_logout` меняет состояние аккаунта **только** после серверной проверки токена в Navidrome; потолок TTL `REVOKED_TOKEN_MAX_DAYS=7` |
| Pairing-токен импорта `apple-auth.json` проверялся после разбора multipart (до 18 МиБ) | `reserve_pairing_token()` атомарно резервирует токен в `prefix_middleware` **до** разбора формы; повторная проверка `auth_version` внутри лока записи |
| `GET /api/logs` раскрывал чужой `task`/`lock_holder`/`queue_len` и терял `LOG_FORMAT=json` | Обезличивание чужих метаданных для не-админов; структурный разбор JSON-строк в `read_log_tail()` |
| «Отключить все загрузчики» возвращалось как все 3 провайдера | Клиент отправляет `"none"`, сервер принимает `Form(None)` и проверяет `is not None` в `/api/config` |
| Ошибка активации профиля возвращала `400` уже после сохранения части полей | Валидация `_check_activation_preconditions()` **до** `update_user_profile()`; при `local_pct=100` LB и загрузчик не требуются |
| `must_change=1` не имел отдельного сценария в UI | `checkAuthAndBoot()` изолирует пользователя на форме смены пароля без лишних запросов до смены |
| Ранние `400/401/429` и `500` уходили без CSP; открытый Swagger | Простановка security-заголовков во внешнем `_StrictBodyLimitASGI` на всех ответах; `ENABLE_OPENAPI_DOCS=0` по умолчанию |
| Секреты Subsonic (`u`, `t`, `s`) попадали в query string URL; ошибки скана Navidrome терялись | Все Subsonic-вызовы (`ping`, `getPlaylists`, `updatePlaylist`, `search3`, `startScan`, `getStarred2`) переведены на `POST` form body; отдельный `nd_scan_failed` |
| Повторное/параллельное скачивание ZIP; несовпадение пути cookie при выходе; `ticket` в JSON | Single-flight `in_flight`, очистка `ticket` после передачи, `has_zip` вместо `download_ticket`, удаление cookie по точным путям, fail-closed грант |
| `GET /api/tidal/status` удалял весь каталог ZIP при истечении 1-й части | Полностью read-only `GET`, проверка всех частей массива `parts` |
| Удаление в `managed_files` опиралось только на путь (риск удалить замену пользователя) | Отпечаток `(dev_id, inode, mtime_ns, sha256_prefix, symlink_target, generation, identity_status)`; конфликты сохраняются; `MANAGED_ALLOW_LEGACY_UNVERIFIED=0` |
| `delete_job_files` удалял спорные строки; отмена после resume не видела старых файлов | `dir_fd` + `O_NOFOLLOW`, сохранение `conflict`/`io_error` в `job_files`, проверка `count_job_files(job_id)`, вывод итогов в UI |
| Сбой на 2-й порции `sync_playlist` оставлял обрезанный плейлист | **Append-then-remove** с откатом только добавленного хвоста |
| `round()` vs `Math.round()` нарушали потолок `max_rec_pct` | Единая целочисленная формула `(N * max_rec_pct) // 100` и `(N * own_pct + 99) // 100` + подрезка по финальной длине |
| Слоты артистов бронировались до индексации; смешаны ключи версий и разнообразия | Раздельные `dedup_norm`/`norm` и перенос резервов в `shared_*` только для финальных `song_id` |
| Отмена прогрева LB перезаписывалась статусом `done` | Перепроверка отмены перед батчем + `UPDATE ... WHERE job_id=? AND status='running'` |
| Отказ `lossless_unavailable` при `policy="no"` навсегда попадал в `blacklist` | Типизированный `DownloadResult.reason="policy_rejected"` не попадает в `blacklist`; TTL отрицательного кэша `BLACKLIST_TTL_DAYS=30` |
| Обещание «только в RAM» при дефолтном `DD_REQUIRE_SHM=0` и дисковом staging | Честные тексты в `privacy_notice` (EN/RU), `README.md`, `SECURITY.md` и этой документации |
| Потеря/пустота `.master.key` молча генерировала новый ключ | Проверка существующего зашифрованного состояния + `MasterKeyMissingError` + маркер `master_key_check` |
| `restore` очищал `$APP_DIR` до проверок и запускал службу при провале `pip` | Копия внешнего `STATE_DIR/users`, `manifest.json`, pre-wipe проверка файлов/места/расшифровки ключа, `pip check` строго до старта службы |
| `sudo -u` OCC не работает под `NoNewPrivileges=true`; не диагностировались внешние диски | Детектор `NoNewPrivs` из `/proc/self/status`, предупреждения в API/UI и проверка прав записи `music_root` в диагностике |

</details>

- **Схема ключей `v3.0.0`:** `state/.master.key` (`0600`) → `HKDF-SHA256(salt=b"uid:<user_id>", info=b"daily-discovery-user-key-v1")` → `u3enc:` и `state/users/id_<user_id>/*.enc` (`0600`).
- **Границы `/dev/shm` и диска:** расшифрованные сессии создаются с правами `0700`/`0600` в `/dev/shm`. При недоступности `/dev/shm` и `DD_REQUIRE_SHM=0` возможен fallback на диск с предупреждением в лог; при `DD_REQUIRE_SHM=1` операция отклоняется (fail-closed). Аудиофайлы во время скачивания временно лежат в `.yn_stage_*` / `.yadal_stage_*` / `.gamdl_stage_*` внутри `outdir`.
- **Чистое окружение подпроцессов:** `build_sanitized_subprocess_env()` полностью вырезает `ND_TOKEN`, `ND_SALT`, `LISTENBRAINZ_TOKEN` и ключи `.env`. Для `ffmpeg`/`ffprobe` используется ещё более узкий `build_sanitized_media_env()` (без прокси).
- **Доверенные команды `occ`:** `resolve_occ_cmd()` полностью игнорирует старую колонку `user_storage.nc_occ_cmd` и берёт команды только из глобальных настроек/пресетов администратора (`app_settings`), проверяемых по реальным маркерам корня Nextcloud (`console.php`, `version.php`, `core/`, `config/config.php`) вне временных/системных папок приложения (работает для любого пути установки, например `/mnt/hdd/.../nextcloud/occ`).
- **Systemd sandboxing:** `ProtectSystem=strict`, `ProtectHome=true`, `PrivateTmp=true`, `PrivateDevices=true`, `ProtectKernelTunables=true`, `ProtectKernelModules=true`, `ProtectControlGroups=true`, `RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX`, `LockPersonality=true`, `NoNewPrivileges=true`, `CapabilityBoundingSet=`, `UMask=0027`, явный `ReadWritePaths=`.
- **Фронтенд и CSP:** `default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'`. Ноль inline-обработчиков и ноль `innerHTML`. Браузерные сессии используют `HttpOnly; SameSite=Strict` cookie (`dd_session`) + `X-CSRF-Token` (в `localStorage` токены не хранятся); для публикации в интернет рекомендуется выделенный домен/поддомен.
- **Читаемые и изолированные логи (`logger.py` + `web_panel.py`):** `log_msg()` кэширует таблицу `users` в RO-режиме (TTL 10 с) и автоматически форматирует тег `[user:<username> (<uid[:8]>)]` (и отдельные поля `"user"` + `"user_id"` в JSON), чтобы администратор сразу видел имя исполнителя даже в `[DL_RAW]`. `read_log_tail()` фильтрует по `(username_filter, user_id_filter)` во всех форматах (новом, raw UUID, legacy и JSON).
- **Раздельная автоочистка истории задач (`cleanup_old_jobs()`):** терминальные статусы разделены на успешные (`OK_TERMINAL_JOB_STATUSES`: `done`, `downloaded`, `done_no_tracks`, `skipped_busy`, `skipped_lock_busy`, по умолчанию `30` дн.) и ошибочные/отменённые (`ERR_TERMINAL_JOB_STATUSES`: `error`, `partial_error`, `done_partial_error`, `done_scan_failed`, `cancelled`, `expired`, `interrupted`, по умолчанию `60` дн.); нетерминальный `awaiting_lossy_confirm` истекает через `AWAITING_CONFIRM_TTL_HOURS` (`24` ч); минимум — `10` дн. для обоих. Проверка выполняется каждые 60 с в `dd-worker` (музыкальные файлы на диске никогда не удаляются).

---

## 7. Взаимодействие пользователя с веб-интерфейсом

Фронтенд (`index.html`, `static/app.js`, `static/styles.css`) реализует 5 адаптивных тем (**Retro XP**, **Material Light**, **Material Dark**, **Metro Light**, **Y2K / Aero**), сохраняемых в `users.ui_theme`.
- Все действия привязаны делегированием событий (`data-action`, `data-tab`, `data-change`, `data-win-focus`).
- Логи обновляются вручную (чекбокс «Авто (30 мин)» снят по умолчанию и сам отключается через 30 минут), а `/api/jobs` опрашивается адаптивно (`5с` при активной задаче / `69с` в простое) с паузой на скрытой вкладке (`document.hidden`). Метки времени UTC автоматически переводятся в часовой пояс браузера.
- **Фиксированная строка шапки:** всегда отображает `Navidrome • ListenBrainz • yadal / yamdl / gamdl / ytdlp / deezer / qobuz` (без динамической подмены).
- Приоритет загрузчиков настроен динамическими выпадающими списками (до 6 слотов под установленные модули) с защитой от дублирования и опцией «Отключен» (если отключены все — в API отправляется `provider_priority="none"` и в БД сохраняется `[]`, **W07**).
- В параметры сборки плейлистов добавлен переключатель **«Повысить уникальность плейлистов»** (`#pl-enhance-uniq`) с наглядным расчётом долей в реальном времени; кнопка `#btn-activate-svc` разблокируется автоматически при `100%` своей библиотеки (`rec_count === 0`); очистка персональных лимитов админом корректно отправляет `"default"`. Фронтенд никогда не читает и не удаляет `localStorage["token"]` (Navidrome).
- Встроенное окно справки (`#docs-modal`) безопасно рендерит Markdown (`/api/docs/file`) через DOM API (`createElement`/`textContent`) со стеком истории («← Назад») и переходами между `README.md`, `SECURITY.md`, `docs/DOCUMENTATION_*.md` и лицензиями.
- **Встроенные toast-уведомления и скрытие карточек:** все системные `alert()` заменены на стек `#dd-toast-container` / `showToast()` (`ok`, `info`, `warn`, `err`, до 4 тостов, автоскрытие с паузой по наведению, адаптация под все 5 тем и мобильные). Нажатие `✕` на карточке задачи (включая прогрев LB) сохраняет скрытие в `localStorage` (`dd_dismissed_jobs`, до 200 ID) без удаления записей из БД.
- **Админская вкладка «Задачи» (`tab-admin-jobs`) и автоочистка:** выводит задачи всех пользователей (таблица `Пользователь — Задача со скроллом — Статус — Остановить — Удалить`), фильтры по пользователю, типу (`discovery_run`, `weekly_sync`, `provider_download`, `nextcloud_scan`, `lb_warmup`) и статусу, сортировку, **`(?)`**-подсказку с логикой безопасности кнопок и встроенное модальное окно подтверждения `#dd-confirm-modal` (поддерживает `Enter` и `Escape`). На вкладке «Админ» добавлен блок настройки сроков автоочистки (`ok_days` / `err_days`, мин. 10 дн.) с **`(?)`**-подсказкой.

---

## 8. Полный справочник переменных окружения (`.env`)

<details>
<summary><b>⚙️ Открыть таблицу всех переменных <code>.env</code></b></summary>

| Переменная | По умолчанию | Назначение |
|---|---|---|
| `APP_MODE` | `full` | `full` или `downloaders_only` |
| `SVC_USER` | `navidrome` | Непривилегированный пользователь служб (например `www-data`) |
| `LOCAL_SESSION_TTL_HOURS` | `168` | TTL локальных сессий (автономный режим) |
| `LOCAL_SCRYPT_N` | `32768` | Параметр стоимости `scrypt` (`16384..262144`) |
| `UI_LANG` | `en` | Язык интерфейса и логов по умолчанию (`en`/`ru`) |
| `STATE_DIR` | `/opt/daily_discovery/state` | Корень БД, ключей и `users/id_<uid>/` |
| `DB_FILE` | `$STATE_DIR/daily_discovery.db` | Путь к SQLite БД |
| `DD_MASTER_KEY_FILE` | `$STATE_DIR/.master.key` | Путь к мастер-ключу Fernet (`0600`) |
| `DD_REQUIRE_SHM` | `0` | `1` — запретить fallback на диск при недоступности `/dev/shm` |
| `MANAGED_ALLOW_LEGACY_UNVERIFIED` | `0` | `0` — не удалять старые v2-строки `managed_files` без отпечатка; `1` — разрешить |
| `LOGS_DIR` / `LOG_FILE` | `.../logs/daily_discovery.log` | Каталог и основной файл логов |
| `LOG_FORMAT` | `text` | `text` или `json` (поддерживается в `read_log_tail`) |
| `STATE_LOCK` | `$STATE_DIR/daily_discovery.lock` | `flock` ротатора плейлистов |
| `MB_PREFETCH_LOCK` | `$STATE_DIR/mb_prefetch.lock` | `flock` префетчера MusicBrainz |
| `DD_MAINT_LOCK` | `/var/lock/daily_discovery_maint.lock` | Эксклюзивная блокировка обслуживания |
| `ENABLE_OPENAPI_DOCS` | `0` | `1` — включить `/docs`, `/redoc`, `/openapi.json` |
| `AUTH_CACHE_TTL_SEC` | `15` | TTL положительного кэша JWT (обрезается по JWT `exp`) |
| `REVOKED_TOKEN_MAX_DAYS` | `7` | Потолок срока хранения отозванных JWT в `revoked_tokens` |
| `BLACKLIST_TTL_DAYS` | `30` | TTL отрицательного кэша `blacklist` |
| `APPLE_ISRC_CACHE_TTL_DAYS` | `90` | TTL глобального кэша `apple_isrc_cache` (дней, `0` = бессрочно) |
| `NAVIDROME_URL` | `http://127.0.0.1:4533` | Внутренний адрес Navidrome |
| `NAVIDROME_DB_PATH` | `""` | Опциональный RO путь к `navidrome.db` (подсказка папок и ID при миграции) |
| `NAVIDROME_PUBLIC_URL` | `""` | Переопределение публичного URL ярлыка Navidrome |
| `SUBSONIC_ALLOW_EMPTY_OWNER` | `0` | `0` — отклонять плейлисты без владельца |
| `NOW_PLAYING_MAX_MINUTES` | `15` | Окно защиты играющих треков от удаления/ротации |
| `SCAN_WAIT_SEC` | `10` | Пауза после `startScan` в Navidrome |
| `SSO_AUTO_ALLOW` | `0` | `1` — автодопуск новых пользователей Navidrome (кроме `sso_explicitly_blocked=1`) |
| `DEFAULT_USER_QUOTA_GB` | `5.0` | Квота `DailyDiscovery` по умолчанию (`0` = без лимита) |
| `TOTAL_TRACKS` / `MAX_PER_ARTIST` | `150` / `3` | Базовые параметры плейлистов |
| `RETENTION_DAYS` | `30` | Срок хранения нелайкнутых треков |
| `DEDUP_CROSS_USER` | `0` | `0` — дедупликация строго внутри `user_id`/`music_root`; `1` — разрешить чужие библиотеки |
| `DEDUP_CROSS_USER_MODE` | `copy` | Режим ссылок между библиотеками: `copy`, `hardlink`, `reflink` |
| `YAMDL_ALLOW_PRIVATE_PROXY` | `0` | `0` — блокировать приватные/loopback/link-local прокси (защита от SSRF) |
| `WEB_SESSION_TTL_HOURS` | `168` | TTL серверной `HttpOnly`-сессии в полном режиме (часы) |
| `REVOKED_VERIFIED_TOKEN_MAX_DAYS` | `365` | Макс. срок хранения отозванных проверенных JWT |
| `CRON_SLEEP_MAX_SEC` | `129600` | Максимальный джиттер перед cron (36 ч) |
| `LISTENBRAINZ_LIMIT` | `150` | Число CF-рекомендаций на запрос |
| `MB_PREFETCH_INTERVAL_HOURS` | `12` | Период полного цикла префетча (`1..168`) |
| `MB_PREFETCH_BATCH_SIZE` / `SLEEP_SEC` | `25` / `1.6` | Размер пачки и задержка MusicBrainz |
| `MB_RETRY_DELAY_MINUTES` | `15` | Базовая пауза после `503` MusicBrainz |
| `WEB_PORT` | `8765` | Локальный порт FastAPI |
| `MAX_QUEUE_TOTAL` / `PER_USER` | `50` / `10` | Лимиты очереди задач |
| `MAX_AWAITING_CONFIRM_PER_USER` | `5` | Лимит задач в ожидании подтверждения lossy |
| `AWAITING_CONFIRM_TTL_HOURS` | `24` | TTL ожидания подтверждения lossy |
| `JOBS_RETENTION_HOURS` / `MAX_HISTORY` | `168` / `500` | `MAX_HISTORY` ограничивает число строк; `JOBS_RETENTION_HOURS` применяется только при явной передаче (воркер использует настройки БД `30` дн. / `60` дн., мин. `10` дн.) |
| `ZIP_PART_MAX_MB` / `ZIP_MAX_JOB_MB` | `1800` / `5000` | Макс. размер части и всей ZIP-задачи |
| `ZIP_MAX_FILES_PER_JOB` | `500` | Макс. файлов в ZIP-задаче |
| `ZIP_TOTAL_BUDGET_MB` / `MIN_FREE_MB` | `10240` / `1024` | Бюджет ZIP и резерв диска |
| `ZIP_ALLOW_QUERY_TICKET` | `0` | `0` — запретить `?ticket=` в URL ZIP |
| `YAMDL_BACKEND` | `auto` | `auto`, `native` или `cli` |
| `YAMDL_NATIVE_PLUGIN` | `.../plugins/yamdl-native/yamdl_native.py` | Путь к плагину `yamdl_native` |
| `YAMDL_DELAY_MIN_SEC` / `MAX_SEC` | `2.5` / `7.0` | Пауза между треками Яндекс.Музыки |
| `YAMDL_BATCH_SIZE` / `PAUSE_MIN..MAX` | `15` / `25..55` | Пачка и пауза между пачками Яндекса |
| `GAMDL_MAX_AUTH_STATE_KB` | `512` | Макс. размер `apple-auth.json` в КБ (`64..4096`) |
| `GAMDL_CONCURRENT_DOWNLOADS` | `1` | Ограничение параллелизма `gamdl` |
| `GAMDL_DELAY_MIN_SEC` / `MAX_SEC` | `2.0` / `6.0` | Пауза между треками Apple Music |
| `YTDLP_BIN` | `.../plugins/ytdlp/yt-dlp` | Путь к бинарнику yt-dlp |
| `YTDLP_MAX_VIDEO_MB` / `AUDIO_MB` | `2000` / `200` | Глобальные лимиты размера видео / аудио |
| `YTDLP_MAX_PLAYLIST_ITEMS` | `50` | Макс. число треков в плейлисте yt-dlp |
| `DEEZER_RIP_BIN` | `.../plugins/streamrip/venv/bin/rip` | Путь к бинарнику rip в мини-venv |
| `DEEZER_TIMEOUT_SEC` / `URL_TIMEOUT_SEC` | `180` / `1800` | Таймауты для треков и коллекций Deezer |
| `QOBUZ_TIMEOUT_SEC` / `URL_TIMEOUT_SEC` | `180` / `1800` | Таймауты для треков и коллекций Qobuz |
| `APP_VERSION` | `""` | Опциональная строка версии при отсутствии `version.txt`/git |
| `MAX_DOWNLOADS_PER_RUN` / `YADAL_MAX_FAILURES` | `20` / `3` | Лимит загрузок и circuit breaker за ротацию |

</details>

---

## 9. Полный справочник REST API

Браузерная авторизация использует серверные `HttpOnly; SameSite=Strict` cookie (`dd_session`) и заголовок `X-CSRF-Token` на изменяющих запросах; для API/CLI поддерживается `Authorization: Bearer <токен>` или `X-ND-Token`.

<details>
<summary><b>🔌 Открыть полную таблицу REST API</b></summary>

| Эндпоинт | Метод | Доступ | Поведение в `v3.0.0` |
|---|---|---|---|
| `/` | `GET` | Публичный | `index.html` |
| `/static/{path}` | `GET` | Публичный | Статика (`app.js`, `styles.css`, `footer_link.js`, `favicon.svg`) |
| `/api/auth/login` | `POST` | Публичный | Вход (rate-limit), привязка `(nd_instance_key, nd_external_id)` |
| `/api/auth/logout` | `POST` | Авторизован | проверка токена в ND до отзыва прав; удаление `dd_session`/`dd_csrf`/`dd_zip_*` cookie по точным путям (плюс `Clear-Site-Data` при `DD_CLEAR_SITE_DATA=1`) |
| `/api/auth/me` | `GET` | Авторизован | `{ok, username, is_admin, app_mode, app_version, must_change}` |
| `/api/auth/change-password` | `POST` | Пользователь (Standalone) | Смена пароля + отзыв всех старых сессий + новый токен |
| `/api/config` | `GET` | Авторизован | Конфигурация, квоты, статусы провайдеров, `provider_priority` (сохраняет `[]`), `playlist_params`, `playlist_schedule` |
| `/api/settings/{lang,theme}` | `POST` | Авторизован | Сохранение языка/темы в SQLite |
| `/api/navidrome/reauth` | `POST` | Пользователь (`full`) | Перегенерация Subsonic token+salt (проверка через `POST /rest/ping.view`) |
| `/api/docs/readme` / `/api/docs/file` | `GET` | Авторизован | Безопасная выдача локальной документации для `#docs-modal` |
| `/api/user/listenbrainz/verify` | `POST` | Пользователь (`full`) | Проверка токена ListenBrainz через `/1/validate-token` и сверка `user_name` |
| `/api/admin/user/bind-nd-id` | `POST` | Админ | Явная привязка профиля к `(nd_instance_key, nd_external_id)` |
| `/api/admin/dedup-settings` | `POST` | Админ | Настройка режимов экономии места (`copy`, `hardlink`, `reflink`) |
| `/api/admin/dedup-settings/probe` | `POST` | Админ | Принудительная проверка поддержки `FICLONE` |
| `/api/admin/proxy-policy` | `POST` | Админ | Разрешение или запрет приватных/локальных прокси Яндекс.Музыки |
| `/api/user/profile` | `POST` | Авторизован | `provider_priority` `Form(None)`/`"none"`; валидация активации **до** записи в БД |
| `/api/user/playlist-settings` | `POST` | Пользователь (`full`) | Сохранение персональных параметров (`total_tracks`, `max_per_artist`, `local_pct`, `enhance_uniqueness`) с целочисленным ограничением |
| `/api/user/activate` / `deactivate` | `POST` | Пользователь (`full`) | Активация (1775) / пауза рекомендаций (отменяет `queued` `discovery_run` и `weekly_sync`) |
| `/api/user/storage/{progress,confirm}` | `GET/POST` | Админ | Настройка папок 1775 с прогрессом и подсказками `ReadWritePaths=` |
| `/api/rebuild` | `POST` | Пользователь (`full`) | Постановка `discovery_run` (`init`, `dry_run`, `no_download`) |
| `/api/weekly/sync` | `POST` | Пользователь (`full`) | Принудительный запуск `--weekly-only` |
| `/api/providers/{p}/search` | `GET` | Авторизован | Поиск в одном сервисе (`yadal`/`yamdl`/`gamdl`/`deezer`/`qobuz`/`ytdlp`, 30/мин) |
| `/api/tidal/download` | `POST` | Авторизован | Постановка `provider_download` (с привязкой `grant_user_id`/`grant_auth_version`) |
| `/api/tidal/status/{job_id}` | `GET` | Авторизован | строго read-only, проверяет все `parts`, без сырого `download_ticket` |
| `/api/tidal/zip/{job_id}/prepare-cookie` | `POST` | Авторизован | свежий `ticket` в path-scoped `HttpOnly; SameSite=Strict` cookie |
| `/api/tidal/zip/{job_id}` | `GET` | Cookie | single-flight (`in_flight`), сброс `ticket` после передачи |
| `/api/tidal/zip/{job_id}` | `DELETE` | Авторизован | Удаление части или всего архива |
| `/api/jobs` | `GET` | Авторизован | Единый список задач (`has_zip`, без сырого `download_ticket`) |
| `/api/jobs/{id}/confirm-lossy` | `POST` | Авторизован | Продолжение задачи по `resume_from_idx` с `allow_lossy=True` |
| `/api/jobs/{id}/cancel` | `POST` | Авторизован | Кооперативная отмена (`delete_files=0|1`, `remove=0|1`) |
| `/api/jobs/{id}/files/delete` | `POST` | Авторизован | `dir_fd` + `O_NOFOLLOW`, возвращает `{deleted, missing, conflict, io_error, skipped}` |
| `/api/providers/yadal/auth/{start,input,status}` | `POST/GET` | Авторизован | PKCE OAuth (PTY) |
| `/api/providers/yamdl/auth/{start,status}` | `POST/GET` | Авторизован | Yandex Device Flow OAuth |
| `/api/providers/yamdl/proxy` | `GET/POST` | Авторизован | Зашифрованный персональный прокси |
| `/api/providers/yamdl/lossy-policy` | `POST` | Авторизован | Политика качества (`auto`/`yes`/`no`) |
| `/api/providers/gamdl/auth/session/{start,submit,cancel,status}` | `POST/GET` | Авторизован | Прямой API-вход Apple Music в RAM |
| `/api/providers/gamdl/auth/pair/start` | `POST` | Авторизован | Генерация одноразовой команды (10 мин) |
| `/api/providers/gamdl/auth/import` | `POST` | Токен/Сессия | токен зарезервирован до разбора multipart |
| `/api/providers/gamdl/auth/verify` | `POST` | Авторизован | Проверка сохранённой сессии и подписки |
| `/api/providers/deezer/auth` | `POST/DELETE` | Авторизован | Сохранение, проверка или очистка ARL Deezer |
| `/api/providers/deezer/auth/verify` | `POST` | Авторизован | Проверка сохранённой сессии Deezer |
| `/api/providers/deezer/lossy-policy` | `POST` | Авторизован | Политика качества Deezer (`yes`/`no`) |
| `/api/providers/qobuz/auth` | `POST/DELETE` | Авторизован | Сохранение, проверка или очистка Qobuz `user_id` + `user_auth_token` (+ опциональные `app_id`/`secrets`) |
| `/api/providers/qobuz/auth/verify` | `POST` | Авторизован | Проверка сохранённой сессии Qobuz (с rate-limit) |
| `/api/providers/qobuz/settings` | `POST` | Авторизован | Сохранение макс. качества (`4..1`) и политики lossy (`auto`/`yes`/`no`) Qobuz |
| `/api/providers/ytdlp/cookies` | `POST/DELETE` | Авторизован | Загрузка или очистка cookies.txt (`auto`/`bandcamp`/`soundcloud`/`youtube`) |
| `/api/providers/ytdlp/proxy` | `GET/POST` | Авторизован | Зашифрованный персональный прокси с защитой SSRF |
| `/api/admin/ytdlp/status` | `GET` | Админ | Статус обновления, SHA-256, GPG, JS runtime, лимиты |
| `/api/admin/ytdlp/update` | `POST` | Админ | Запрос обновления через триггер systemd.path |
| `/api/admin/ytdlp/limits` | `POST` | Админ | Настройка серверных лимитов видео/аудио/плейлистов |
| `/api/lb/warmup/{start,upload,jobs}` | `POST/GET` | Пользователь (`full`) | Прогрев истории (текст, файл <= 5 МБ, список) |
| `/api/lb/warmup/favorites/{src}[/start]` | `GET/POST` | Пользователь (`full`) | Предпросмотр и импорт лайков (`navidrome`/`yadal`/`yamdl`) |
| `/api/lb/warmup/jobs/{id}/cancel` | `POST` | Пользователь (`full`) | Атомарная отмена прогрева |
| `/api/logs` | `GET` | Авторизован | изоляция чужих метаданных + фильтрация JSON-логов |
| `/api/nextcloud/scan` | `POST` | Авторизован | Асинхронный `occ files:scan` |
| `/api/admin/{overview,user,local-users,prefetch,prefetch/run,playlist-limits,playlist-schedule,zip-limits,jobs-retention,nextcloud/global}` | `GET/POST/DELETE` | Админ | Администрирование сервера, лимитов, сроков автоочистки задач (`>= 10` дн.), пресетов OCC (с предупреждениями времени выполнения) |
| `/api/admin/jobs` | `GET` | Админ | Список задач всех пользователей (`jobs_queue` + `lb_warmup_jobs`) с серверными флагами `can_stop`/`can_delete` и `conflict_files_count` |
| `/api/admin/jobs/{job_id}` | `DELETE` | Админ | Безопасное удаление терминальной записи задачи из БД (`409` для активных/живых ZIP; сохраняет конфликтные `job_files` и никогда не трогает музыку) |
| `/api/debug/{toggle,diagnostics}` | `POST/GET` | Админ | DEBUG-режим и диагностика (`NoNewPrivs`, `sudo` OCC, `music_root` writable, `Apple ISRC cache entries`) |

</details>

---

## 10. Обслуживание, миграция, резервное копирование и диагностика

- **Основные команды `install.sh`:**
  - `sudo bash install.sh --check` — проверка systemd, таймера, cron, SQLite, бинарников, порта, `reflink_probe`, расшифровки `lb_token_enc` и `yamdl_native.get_capabilities()`.
  - `sudo bash install.sh --dry-run` — симуляция ротации без изменений на диске.
  - `sudo bash install.sh --update` — обновление с `main` HEAD под `DD_MAINT_LOCK`, шифрованный бэкап (без TTY — fail-closed, если не задан `--allow-plaintext-backup` или `BACKUP_ENC_PASS_FILE`), интерактивный gate миграции `v2 → v3`.
  - `sudo bash install.sh --update --activate-navidrome` — миграция из `downloaders_only` в `full`.
  - `sudo bash install.sh --restore` — восстановление с **предварительной проверкой** обязательных файлов, свободного места, целостности SQLite и пробной расшифровки БД ключом из бэкапа; поддержка внешнего `STATE_DIR/users`; `pip check` строго **до** запуска службы. *Примечание: временные ZIP-архивы намеренно исключаются из бэкапов.*
  - `sudo bash install.sh --reset-admin-password`, `--renew-session` (алиас `--reniew-session`), `--lang <en|ru>`, `--remove`. **Примечание:** смена `NAVIDROME_URL` меняет `nd_instance_key` и требует явной перепривязки привязанных пользователей администратором.
- **Ручная проверка/миграция v2 → v3:**
  - `sudo -u www-data /opt/daily_discovery/venv/bin/python -m discovery_modules.migrate_v3 --check`
  - `sudo -u www-data /opt/daily_discovery/venv/bin/python -m discovery_modules.migrate_v3 --dry-run`
  - `sudo -u www-data /opt/daily_discovery/venv/bin/python -m discovery_modules.migrate_v3 --migrate`
- **Конвейеры GitHub Actions:** `release.yml` (проверка синтаксиса + `SHA256SUMS`), `security-audit.yml` (еженедельный `pip-audit`), `yadal-debian.yml` (неизменяемые теги `-rN` без `--clobber`).

---

## 11. Обновления безопасности, квот и файловой логики (`v3.0.0`)

### 11.1 Серверные `HttpOnly` cookie-сессии и защита CSRF
- Браузерная аутентификация переведена с `localStorage` на непрозрачные 256-битные серверные сессии в таблице `web_sessions`:
  - Cookie сессии `dd_session` (`HttpOnly; SameSite=Strict; Secure` при HTTPS, `Path` с учётом `X-Forwarded-Prefix`). Фронтенд не читает и не удаляет `localStorage["token"]` (принадлежит Navidrome на общем origin); `DD_CLEAR_SITE_DATA` при работе подпутем должен оставаться `0`.
  - Токены Navidrome хранятся исключительно на сервере в зашифрованном виде (`u3enc:`).
  - Все изменяющие запросы (`POST`/`PUT`/`PATCH`/`DELETE`) проверяются заголовком `X-CSRF-Token` (сверка с `csrf_token_hash` через `secrets.compare_digest`, включая pre-body проверку до загрузки multipart-файлов).
- **Честный выход:** `POST /api/auth/logout` сразу удаляет сессию в `web_sessions` и заносит проверенный Navidrome JWT в `revoked_tokens` на весь срок его действия (`REVOKED_VERIFIED_TOKEN_MAX_DAYS=365`, для непроверенных — `REVOKED_TOKEN_MAX_DAYS=7`). При сетевом сбое интерфейс предупреждает о возможном неполном выходе.

### 11.2 Целостность `.master.key`, привязка профилей и отключение SSO
- **Fail-closed защита мастер-ключа:** при несовпадении `.master.key` с `master_key_check` или зашифрованными записями в БД запуск прерывается (`MasterKeyMismatchError`), а любые операции шифрования/записи секретов блокируются.
- **Логи и непривязанные профили:** фильтр журнала `read_log_tail()` при наличии UUID/префикса проверяет строго его; строки без достоверного владельца видны только администратору. Непустые непривязанные профили (`is_profile_non_empty`) защищены от автоматической привязки и требуют явного подтверждения администратора (`POST /api/admin/user/bind-nd-id`).
- **Отключение SSO:** перед выключением SSO в админке выводится окно подтверждения последствий, увеличивается `auth_version`, отзываются `web_sessions`, pairing-токены и ZIP-grants, автоматически отменяются стоящие в очереди фоновые задачи (`cancel_user_background_jobs`), а в лог пишется детальный отчёт. Настройки, файлы и токены загрузчиков сохраняются.
- **Валидация профиля и подтверждение lossy:** активация проверяет все условия (включая хранилище) до записи в БД; подтверждение `awaiting_lossy_confirm` доступно строго владельцу задачи.

### 11.3 Экономия места и границы библиотек
- При `DEDUP_CROSS_USER=0` поиск локальных совпадений ограничен строго `AND user_id=? AND music_root=?`.
- При `DEDUP_CROSS_USER=1` в Админке («Экономия места и чужие библиотеки») выбирается режим:
  - `copy` — независимая копия файла (безопасна на любых ФС).
  - `hardlink` — общий `inode` (0 доп. места на одном разделе). Удаление/перенос одной ссылки не затрагивает оригинал, но правка тегов «на месте» изменит оба файла.
  - `reflink` — CoW-клонирование через системный вызов Linux `FICLONE` (`0x40049409` на Btrfs / XFS `reflink=1` / bcachefs). Полностью изолирует правки тегов и безопасно для Nextcloud. Поддержка проверяется пробой `FICLONE` с кешированием по `st_dev`; на неподходящих ФС выбор `reflink` блокируется.
- В режиме чтения (`?mode=ro`) панель администратора подтягивает привязанные библиотеки пользователя из `navidrome.db` (`library` + `user_library`).

### 11.4 Плейлисты, квоты, ZIP, загрузчики и обслуживание
- **Недельный плейлист и доля рекомендаций:** при любой ошибке `search3` перезапись `LB Weekly` пропускается (`partial_error`). Ограничение `max_rec_pct` применяется даже при `0` локальных треков, а `shared_picked_norms`/`shared_artist_counts` учитывают только итоговые принятые треки.
- **Квоты и ZIP:** индикатор квоты в `/api/config` соответствует `managed_files`; `awaiting_lossy_confirm` выведен из терминальных статусов (TTL 24 ч); нерешённые `conflict`/`io_error` в `job_files` сохраняются при автоочистке; упаковка ZIP учитывает точный размер заголовков/CD/EOCD; `dry_run` не меняет статус `managed_files`; выключение расписания останавливает активную партию.
- **Загрузчики:** обязательная проверка `ffprobe` (`require_probe=True`) во всех загрузчиках; немедленная фиксация перенесённых файлов при отмене; корректное возобновление `yamdl_native` без повторного скачивания с 1-го трека; защищённая очистка временного каталога в `gamdl`.
- **Бэкапы и миграция:** явная проверка каждого шага и содержимого архива в `install.sh` до ротации старых копий, безопасный переход `downloaders_only -> full`, проверка ключа через `venv/bin/python` и журнал с автооткатом каталогов при сбое `migrate_v3.py`.

### 11.5 Обновления защиты, UI и производительности
- **Устойчивость сессий и защита от Login CSRF:** при временной недоступности Navidrome (`HTTP 503`) активные `web_sessions` сохраняются; на `/api/auth/login` проверяются `Origin` (схема + хост/порт — шаблон Nginx использует `$http_host`) и `Sec-Fetch-Site`. Выход действует глобально на все сессии/устройства пользователя (`auth_version`, удаление `web_sessions` и всех `dd_zip_*` cookies, отмена активных OAuth/PTY/2FA потоков провайдеров).
- **Политика приватных прокси (SSRF):** в `yamdl` и `yt-dlp` приватные, loopback и link-local адреса запрещены по умолчанию (`YAMDL_ALLOW_PRIVATE_PROXY=0`); администратор может включать/выключать их в Админке (`POST /api/admin/proxy-policy`), а при блокировке старого личного прокси UI выводит предупреждение.
- **Файловая изоляция и права:** в `copy` и `reflink` выставляется `os.fchmod(0o644)` (обход `UMask=0027` systemd), используется полная запись `memoryview`, передача проверенного `src_res`, fail-closed проверка `allowed_cross_roots`, фильтрация симлинков в `index_library_songs()`, очистка окружения `occ` через `build_sanitized_subprocess_env()`, а отключение SSO останавливает активные задачи и циклы скачивания `daily_discovery.py`.
- **Улучшения UI и `install.sh`:** кнопка привязки `nd_external_id` в Админке, замена нативных `confirm()` на `openUiConfirm()`, фильтрация тегов `yadal-*` и сверка `manifest.json["plugin_version"]` с тегом GitHub в `install.sh`.
- **Оптимизации:** логи в UI обновляются вручную (чекбокс «Авто (30 мин)» снят по умолчанию и сам выключается через 30 минут), поллинг `/api/jobs` адаптирован (`5с` при активной задаче / `69с` в простое) и ставится на паузу при скрытой вкладке (`document.hidden`), добавлены `count_job_files_bulk()`, `_LOG_TAIL_CACHE`, `_NATIVE_PLUGIN_CACHE` и лимит Nginx `v3` (`300r/m`, `burst=120`).

### 11.6 Дополнительные исправления безопасности, Qobuz и прав ФС
- **Права папок и systemd `ReadWritePaths=`:** `admin_update_user()` вызывает `confirm_and_setup_user_storage()` только при реальном изменении путей, `dirs_confirmed=0` или явном включении `force_setup_storage=1` — изменение квоты/SSO/лимитов не падает с `[Errno 30] Read-only file system`. При `EROFS` выводится готовая команда drop-in для `systemctl edit discovery-web.service`, а `install.sh` автоматически собирает все уникальные `user_storage.music_root` в `ReadWritePaths=`.
- **Qobuz (`streamrip`):** добавлен адаптер `discovery_modules/providers/qobuz.py` (общий мини-venv с Deezer) с входом по `user_id` + `user_auth_token`, выбором макс. качества (`4..1`, по умолчанию `4` — 24/192), автооткатом вниз до CD (`16/44.1`) без подтверждения и политикой `auto`/`yes`/`no` для lossy (MP3 320).
- **Исправления провайдеров и безопасности:** устранена рекурсия и потеря legacy cookies в `ytdlp.py` (добавлен `flock`), обеспечен fail-closed прокси и проверка редиректов в поиске Bandcamp, плейлисты `video_separate` пакуются в ZIP с `merge_instructions.txt`, исправлена проверка `verify_arl()` и строгий lossless-контроль кодека в `deezer.py`/`qobuz.py`, полная миграция всех `*.enc` и настроек в `local_auth.py:migrate_user_identity()`, локальная сборка `daily_discovery.py` при `rec_count==0` не блокируется битым токеном ListenBrainz, усилена защита `/api/auth/logout` (`revoked_tokens`), лимит `3 МБ` на `/api/providers/ytdlp/cookies`, rate-limit на верификаторах и редакция `arl`/`user_auth_token`/`password_or_token`/`app_secret`.
