# Daily Discovery for Navidrome — Полная техническая документация (RU)

> **🤖 Дисклеймер (AI / Вайбкодинг):** Код проекта сгенерирован с помощью нейросети (вайбкоженное производство), проверен, отлажен и протестирован человеком на живом сервере — всё работает. Перед использованием в продакшене рекомендуется делать бэкапы (в `install.sh` встроены 3 авто-снапшота с отдельным экспортом `.master.key` и `--restore`) и проверять настройки.

> **⚖️ Предупреждение о правилах сервисов:** Daily Discovery **НЕ является** средством обхода DRM, систем защиты или нарушителем пользовательских соглашений (ToS). Это self-hosted портал управления плейлистами и библиотекой для Navidrome с опциональными адаптерами к внешним утилитам (`yadal`, `yamdl`, `gamdl`). В репозитории нет DRM-ключей (`.wvd`/`.prd`), защищённого аудиоконтента и зашитых клиентских токенов (`TIDAL_TOKEN=""`). Подключение внешних сервисов через сторонние клиенты **может нарушать** правила использования сервисов или применимое законодательство и потенциально привести к отзыву токенов, rate-limit, лимитам устройств (Apple) или блокировке аккаунта (включая связанные сервисы Яндекс ID / Apple Account). **По возможности** используйте отдельные/второстепенные аккаунты. Подробнее — в [SECURITY.md](../SECURITY.md).

---

## 1. Архитектура и режимы работы

**Daily Discovery for Navidrome** — многопользовательская платформа музыкальных рекомендаций, ротации плейлистов, поиска, прогрева истории ListenBrainz и управления медиафайлами для **Navidrome** (Subsonic API). Поддерживает два режима (`APP_MODE`):
- **`full` (по умолчанию):** Navidrome SSO, рекомендации и прогрев ListenBrainz, кэш MusicBrainz, ротация `Daily Discovery 1..3` и Weekly-плейлистов, отдельное окно загрузчика и поиска, настройка папок (`1775`), опциональный Nextcloud `occ`.
- **`downloaders_only` (`install.sh --downloaders-only`):** автономный режим без Navidrome и ListenBrainz. Использует встроенную локальную аутентификацию (`scrypt` + SHA-256 opaque-сессии в SQLite), сохраняя логи, авторизацию загрузчиков, поиск по одному сервису, прямые/ZIP-загрузки, настройку папок и опциональное сканирование Nextcloud `occ`. Переключается в `full` командой `install.sh --update --activate-navidrome`.

### Структура каталогов
```text
/opt/daily_discovery/
├── daily_discovery.py            # Многопользовательский ротатор и обработчик лайков (поддерживает --job-id)
├── mb_prefetch.py                # Фоновый прогрев кэша MusicBrainz (systemd timer)
├── web_panel.py                  # Веб-портал и REST API на FastAPI
├── index.html                    # Каркас многотемного веб-интерфейса (3 окна в Retro XP)
├── version.txt                   # Генерируется install.sh из git-коммита (версия + короткий SHA)
├── static/
│   ├── favicon.svg               # Иконка портала
│   ├── styles.css                # 5 адаптивных тем (Retro XP, Material Light/Dark, Metro Light, Y2K/Aero)
│   └── app.js                    # Безопасный DOM-фронтенд, поиск, прогрев LB, единый прогресс задач
├── install.sh                    # Установщик, обновляльщик, мигратор режимов и бэкапы
├── requirements.txt              # Python-зависимости
├── .env / .env.example           # Конфигурация окружения (chmod 0600)
├── SECURITY.md / THIRD_PARTY_NOTICES.md / LICENSE / README.md
├── docs/                         # Подробная документация EN/RU и скриншоты
├── logs/
│   ├── daily_discovery.log       # Общий журнал работы (включая [DL_RAW] для админа)
│   └── install.log               # Лог установки/обновления
├── state/
│   ├── .master.key               # Мастер-ключ Fernet 32 байта (chmod 0600, исключён из архивов БД)
│   ├── daily_discovery.db        # База данных SQLite в режиме WAL
│   ├── dailydiscoveryjobs/       # Временная папка загрузок и сборки ZIP
│   └── users/<username>/         # Изолированные зашифрованные сессии и токены пользователей
│       ├── yadal_session.enc
│       ├── yamdl_token.enc
│       └── gamdl_auth.enc
├── config/                       # Глобальный конфиг yadal (music)
├── config_single/                # Глобальный конфиг yadal (DailyDiscovery / Various)
└── config_album/                 # Глобальный конфиг yadal (Various Albums / ZIP)
```

<details>
<summary><b>📦 Внутренние модули Python (discovery_modules/)</b></summary>

| Модуль | Назначение |
|---|---|
| `discovery_modules/config.py` | Единый парсер `.env`, константы путей (`SCRIPT_DIR`, `STATE_DIR`, `LOGS_DIR`, `LOG_FILE`, `LOCK_FILE`, `DB_FILE`), типизированные геттеры (`env_str`, `env_int`, `env_float`, `env_bool`). |
| `discovery_modules/security.py` | `state/.master.key` (или `DD_MASTER_KEY_FILE`, `0600`), вывод ключей `HKDF-SHA256`, `encrypt_secret()`/`decrypt_secret()`, `create_ephemeral_dir()` в `/dev/shm` (`[WARN]` при откате на диск; fail closed при `DD_REQUIRE_SHM=1`), `ephemeral_decrypted_file()` и `safe_username()` без коллизий. |
| `discovery_modules/local_auth.py` | Встроенная аутентификация для `APP_MODE=downloaders_only`: `get_app_mode()`, `is_downloaders_only()`, хеширование `scrypt` со случайной солью (`n=16384, r=8, p=1, dklen=32`) + `hmac.compare_digest`, opaque-токены (в БД только SHA-256), CRUD локальных пользователей, `disable_local_auth()` и `migrate_user_identity(old, new)` (перенос папок/настроек и перешифровка `*.enc` при смене логина админа). |
| `discovery_modules/lb_warmup.py` | Изолированный модуль прогрева ListenBrainz на выделенном потоке (`dd-lb-warmup`) и отдельных таблицах SQLite (`lb_warmup_jobs`, `lb_warmup_items`). Поддерживает вставку текста, загрузку `.m3u/.m3u8/.txt/.csv/.json` (<= 5 МБ), выгрузку избранного (`navidrome` `getStarred2`, `yadal`, `yamdl`), дедупликацию, убывающие таймстемпы, `X-RateLimit-*` / `429 Retry-After`, отмену и восстановление после рестарта. |
| `discovery_modules/db.py` | SQLite WAL (`get_conn`, `db_tx`), схема и миграции (`init_db`), авто-восстановление старых JSON, лимитированная очередь (`enqueue_job_with_limits`, `cleanup_old_jobs`, `cleanup_expired_zip_jobs` с учётом `'downloading'`), хелперы прогресса (`update_job_progress`, авто-100% в `finish_job`) и персистентный `set_storage_progress()`/`get_storage_progress()`. |
| `discovery_modules/logger.py` | UTC-логгер (`log_msg`, `log_debug`, `is_debug_enabled`) с уровнями `INFO`/`WARN`/`ERROR`/`DEBUG`/`DL_RAW`, маскировкой секретов и тегами `[user:<name>]`. |
| `discovery_modules/storage.py` | Чтение `navidrome.db` строго в Read-Only, создание папок `1775` с откатом и `progress_cb`, защита системных и прикладных каталогов (`SCRIPT_DIR`, `STATE_DIR`, `LOGS_DIR`), `resolve_occ_cmd(storage)` (только доверенные настройки/пресеты админа), `detect_nextcloud_public_url(storage)` (`NEXTCLOUD_PUBLIC_URL` → `NEXTCLOUD_URL` → `occ config:system:get`), `invalidate_nc_url_cache()`, FIFO-квоты, дедупликация и двухступенчатая защита удаления. |
| `discovery_modules/worker.py` | Фоновый обработчик `jobs_queue` (`discovery_run`, `provider_download`, `nextcloud_scan`) с записью прогресса (`--job-id` для discovery, пошаговый скан Nextcloud), общим `redact_secrets()`, проверками непустых путей и симлинков/границ `ZIP_ROOT`, упаковкой ZIP с одноразовыми тикетами и проверками standalone-режима. |
| `discovery_modules/i18n.py` | Двуязычный словарь сообщений (`CATALOG`, `en`/`ru`), `lang_context()`, чтение `app_settings["ui_lang"]` и `tr()`. |
| `discovery_modules/providers/base.py` | `BaseProvider` ABC (вкл. опциональный `search()`), `TrackQuery`, `DownloadResult`, общий `normalize_text()`, `AUDIO_EXTS`, `is_valid_audio_file()`, `redact_secrets()` и `run_streaming_command()`. |
| `discovery_modules/providers/yadal.py` | TIDAL API поиск и `search()` (не сдвигает `yadal_session_idx`), лок `_yadal_session_lock` вокруг чтения+рефреша, без зашитого `TIDAL_TOKEN`, изолированный staging в `download_track()`, маскировка токенов в `[DL_RAW]` и `pty` PKCE (`start_new_session=True`, `killpg`, защита `fd`). |
| `discovery_modules/providers/yamdl.py` | `yandex-music-api` OAuth Device Flow, поиск треков и `search()`, очистка ошибок через `redact_secrets()`, стейджинг `yamdl --output`, удаление `dl_logs.txt`, раскладка по тегам `ffprobe` с атомарным `O_CREAT \| O_EXCL`. |
| `discovery_modules/providers/gamdl.py` | Apple Music `isrc:` + iTunes Search API fallback и `search()` (публичный iTunes Search API без запуска CLI), изоляция `--no-config --no-database`, `_flat` стейджинг, per-user `flock` для `gamdl_auth.enc`, `create_ephemeral_dir()`, **Вариант B** (Python API), **Вариант A** (оффлайн-импорт `apple-auth.json` + pairing), проверка сессии и укреплённый legacy PTY (очистка `fd`/`tmp_dir` при `OSError`, килл старой сессии, таймаут 600 с, защита `fd`). |

</details>

---

## 2. Схема базы данных (SQLite WAL)

Все рабочие данные хранятся в `state/daily_discovery.db` (`PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON;`). Старые JSON-файлы автоматически мигрируют с попыткой структурного восстановления (`*.json.migrated.bak`).

<details>
<summary><b>🗄️ Полная DDL-схема SQLite и описание таблиц</b></summary>

```sql
CREATE TABLE app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
); -- legacy_migrated, debug_logging, ui_lang, global_nc_enabled, global_nc_occ_cmd,
   -- nc_occ_profiles, nc_url_cache:*, storage_progress:<user>, yadal_session_idx:<user>

CREATE TABLE users (
    username TEXT PRIMARY KEY,
    is_admin INTEGER NOT NULL DEFAULT 0,
    sso_enabled INTEGER NOT NULL DEFAULT 0,
    service_active INTEGER NOT NULL DEFAULT 1,
    lb_user TEXT NOT NULL DEFAULT '',
    lb_token_enc TEXT NOT NULL DEFAULT '',      -- HKDF+Fernet
    nd_token_enc TEXT NOT NULL DEFAULT '',      -- HKDF+Fernet Subsonic MD5(pass+salt)
    nd_salt_enc TEXT NOT NULL DEFAULT '',       -- HKDF+Fernet Subsonic salt
    quota_gb REAL NOT NULL DEFAULT 5.0,         -- 0 = без лимита
    provider_priority_json TEXT NOT NULL DEFAULT '["yadal","yamdl","gamdl"]',
    weekly_playlists_enabled INTEGER NOT NULL DEFAULT 1,
    ui_lang TEXT NOT NULL DEFAULT '',
    ui_theme TEXT NOT NULL DEFAULT '',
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
    nc_occ_cmd TEXT NOT NULL DEFAULT '',        -- Устаревшее поле; игнорируется resolve_occ_cmd()
    nc_occ_profile TEXT NOT NULL DEFAULT '',    -- Доверенный ключ пресета из app_settings["nc_occ_profiles"]
    nc_path_music TEXT NOT NULL DEFAULT '',
    nc_path_discovery TEXT NOT NULL DEFAULT '',
    nc_path_various TEXT NOT NULL DEFAULT '',
    nc_path_various_albums TEXT NOT NULL DEFAULT '',
    dirs_confirmed INTEGER NOT NULL DEFAULT 0,
    updated_at REAL NOT NULL DEFAULT 0.0
);

CREATE TABLE local_auth (
    username TEXT PRIMARY KEY,
    password_hash TEXT NOT NULL,                -- scrypt$N$r$p$<b64_salt>$<b64_hash>
    is_admin INTEGER NOT NULL DEFAULT 0,
    must_change INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL DEFAULT 0.0,
    updated_at REAL NOT NULL DEFAULT 0.0
); -- Используется только в APP_MODE=downloaders_only; очищается при --activate-navidrome

CREATE TABLE local_sessions (
    token_hash TEXT PRIMARY KEY,                -- SHA-256 hex от opaque-токена сессии
    username TEXT NOT NULL REFERENCES local_auth(username) ON DELETE CASCADE,
    created_at REAL NOT NULL DEFAULT 0.0,
    expires_at REAL NOT NULL DEFAULT 0.0,
    last_seen_at REAL NOT NULL DEFAULT 0.0,
    user_agent TEXT NOT NULL DEFAULT ''
);
CREATE INDEX idx_local_sess_exp ON local_sessions(expires_at);

CREATE TABLE lb_warmup_jobs (
    job_id TEXT PRIMARY KEY,                    -- lbw_<8 hex>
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
    slot_name TEXT NOT NULL,
    playlist_id TEXT NOT NULL DEFAULT '',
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
    file_path TEXT NOT NULL UNIQUE,
    target_path TEXT NOT NULL DEFAULT '',
    norm TEXT NOT NULL DEFAULT '',
    size_bytes INTEGER NOT NULL DEFAULT 0,
    source_provider TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL DEFAULT 0.0
);

CREATE TABLE global_library_index (
    norm TEXT NOT NULL,
    artist_norm TEXT NOT NULL DEFAULT '',
    file_path TEXT NOT NULL PRIMARY KEY,
    dev_id INTEGER NOT NULL DEFAULT 0,
    size_bytes INTEGER NOT NULL DEFAULT 0,
    updated_at REAL NOT NULL DEFAULT 0.0
);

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
```

</details>

---

## 3. Основные рабочие процессы

<details>
<summary><b>🔄 Ротация, обратная связь, квоты и прогресс (daily_discovery.py)</b></summary>

1. При `APP_MODE=downloaders_only` скрипт `daily_discovery.py` завершается с кодом `0` (как и `mb_prefetch.py`).
2. `LOCK_FILE` захватывается до миграций. `--dry-run` пропускает миграции, индексацию и запись статусов.
3. Необязательный аргумент `--job-id <id>` (передаётся из `worker.py`) пишет живой прогресс в `jobs_queue`: `starting` (8%) → `feedback` (15%) → `quota` (25%) → `local_pool` (35%) → `weekly` (45%) → `building` (50–88%) → `syncing` (90–98%) → `done` (100%).
4. `getNowPlaying` защищает играющие треки (безопасный парсинг `minutesAgo` + разрешение `active_song_ids` через `getSong`).
5. Двухступенчатая защита файлов (`discovery_dir` + `managed_files`), **двухступенчатая защита плейлистов** (`playlist_state.playlist_id` + Subsonic `owner == username`, явный `public=false` при создании, никогда не перезаписывает пользовательские плейлисты по одному лишь имени), защита при `incomplete_scan`, FIFO-квоты, дедупликация (`os.link` / симлинк / копия), строгий поиск Weekly (`_artists_match_strict`), безопасное восстановление `sync_playlist` и продолжение локального подбора при срабатывании лимита/предохранителя загрузок.
6. `mb_prefetch.py` объединяет всех соавторов из `artist-credit` с учётом `joinphrase`.

#### Настраиваемый глобальный интервал автопополнения кэша (`mb_prefetch.py`)
- **Таймер-опросник:** `/etc/systemd/system/discovery-mb-prefetch.timer` запускается каждые 20 минут (`OnCalendar=*:0/20`, `RandomizedDelaySec=5m`). Это позволяет менять частоту из веб-панели без выдачи root-прав службе `discovery-web.service` и без переписывания systemd-юнитов.
- **Только для администратора:** интервал по умолчанию — **`12` часов** (`MB_PREFETCH_INTERVAL_HOURS`, ключ SQLite `app_settings["mb_prefetch_interval_hours"]`, диапазон `1..168` ч через `POST /api/admin/prefetch` во вкладке `#tab-admin`). Обычные пользователи не могут менять частоту, что защищает общий IP сервера от глобального лимита MusicBrainz.
- **Ключи состояния в `app_settings`:**
  - `mb_prefetch_interval_hours`: глобальный интервал в часах (`12`).
  - `mb_prefetch_last_run_at`: метка времени последней фактической попытки.
  - `mb_prefetch_last_success_at`: метка времени последнего **полностью успешного** прогона по всем активным пользователям.
  - `mb_prefetch_last_status`: `idle` | `running` | `ok` | `partial_pending` | `retry_backoff` | `lb_error` | `lb_user_error` | `no_lb_user`.
  - `mb_prefetch_retry_after` и `mb_prefetch_lb_streak`: отдельная экспоненциальная пауза повторов при временных сбоях ListenBrainz (`429`, `5xx`, таймаут, DNS, SSL), даже если `mb_retry_queue` пуста.
  - `mb_prefetch_requested`: выставляется в `"1"` при активации рекомендаций пользователем (`0 → 1` через `/api/user/activate`, `/api/user/profile`, `/api/admin/user`) или первом заполнении `lb_user` у активного пользователя.
  - `mb_prefetch_act_ts:<username>`: 15-минутный cooldown на пользователя против спама повторной активацией.
- **Точная логика отсчёта и повторов:**
  1. Активный backoff в `mb_retry_queue` (`now < retry_after` после `GLOBAL_503` / `deferred_transient`) **всегда** соблюдается (даже при `mb_prefetch_requested="1"`).
  2. Если `mb_retry_queue` не пуста и backoff истёк, следующая пачка обрабатывается сразу на ближайшем 20-минутном тике (не ждёт 12 часов).
  3. При пустой очереди сначала проверяется `mb_prefetch_retry_after`, затем `interval_hours`. Пропуски по интервалу пишутся только в `DEBUG` (не засоряют лог).
  4. Постоянные ошибки конкретного пользователя ListenBrainz (`HTTP 400/401/403/404`) пишутся в `[WARN]` для этого пользователя и **не** ломают глобальный цикл для остальных. Если постоянная ошибка у *всех* активных пользователей и очередь пуста, ставится `lb_user_error` и скрипт ждёт `interval_hours` до исправления/повторной активации.
  5. Отсчёт новых **`interval_hours` начинается ТОЛЬКО** когда `lb_pairs` не пуст, `lb_fetch_failed=False`, `hit_backoff=False`, `rest` пуст и `deferred_transient` пуст.
  6. При активации сервиса `web_panel.py` ставит `mb_prefetch_requested="1"` и запускает неблокирующий `mb_prefetch.py`. Если `LOCK_FILE` занят или активен `GLOBAL_503` backoff, флаг остаётся `"1"` и выполнится на ближайшем доступном тике таймера (без ожидания 12 ч). Флаг `--force` обходит и интервал, и backoff.

</details>

<details>
<summary><b>🔎 Поиск по сервису, окно загрузчика и прогрев ListenBrainz</b></summary>

- **Отдельное окно/блок загрузчика:** в теме **Retro XP** `#downloader-window` — отдельное перетаскиваемое/сворачиваемое окно со своей кнопкой в панели задач (`#tb-downloader-window`). В темах **Material Light/Dark**, **Metro Light** и **Y2K / Aero** — отдельный полноширинный блок под панелями управления и лога.
- **Сворачиваемый блок «Дополнительно: поиск по сервису»:** за один запрос ищет только в одном выбранном сервисе (`yadal`, `yamdl`, `gamdl`, тип `track` или `album`). При смене сервиса **запрос и параметры поиска не сбрасываются**. Таблица результатов: `| Исполнитель - Альбом - Трек | Год | Ссылка | Скачать |`. Кнопка **«Скачать»** подставляет провайдера и ссылку в основную форму (не затирая выбранную папку и назначение) и запускает стандартную загрузку.
- **Примечание про поиск `gamdl`:** использует публичный iTunes Search API (`https://itunes.apple.com/search`) с регионом `GAMDL_STOREFRONT` / `TIDAL_COUNTRY` — быстро и без обращений к Apple Account / запуска CLI.
- **Изолированный прогрев ListenBrainz (`discovery_modules/lb_warmup.py`):**
  - Вставка текста (`Artist - Title` / `Artist - Album - Title`), загрузка файла плейлиста (`.m3u`, `.m3u8`, `.txt`, `.csv`, `.json` до 5 МБ) или выгрузка любимого из **Navidrome** (`getStarred2`), **TIDAL** (`/users/{id}/favorites/tracks`), **Яндекс.Музыки** (`users_likes_tracks`).
  - Для **Apple Music (`gamdl`)** автоматическая выгрузка избранного через текущий токен не поддерживается — можно экспортировать плейлист и загрузить файлом.
  - Отправка пачками по 50 треков в `/1/submit-listens` (`listen_type: "import"`) с уникальными убывающими таймстемпами, учётом `X-RateLimit-Remaining`, `X-RateLimit-Reset-In` и `429 Retry-After`.
  - Работает в отдельном потоке `dd-lb-warmup` и собственных таблицах SQLite — **не влияет** на `LOCK_FILE` и `jobs_queue`.

</details>

<details>
<summary><b>🔁 Единые полоски прогресса и синхронизация между устройствами</b></summary>

- `GET /api/jobs` отдаёт все активные и недавние задачи из `jobs_queue` (`discovery_run`, `provider_download`/ZIP, `nextcloud_scan`) **и** `lb_warmup_jobs` с `progress_pct`, `progress_stage`, `progress_detail`, `queue_pos`, `zip_filename`, `download_ticket`, `scan_failed` и `can_cancel`.
- Прогресс настройки хранилища хранится в SQLite (`app_settings["storage_progress:<user>"]`), а не в RAM.
- Запустив задачу на компьютере и открыв портал на телефоне (или перезагрузив страницу), вы сразу увидите актуальные полоски прогресса всех очередей.

</details>

---

## 4. Справочник переменных `.env` (основные и новые)

| Переменная | По умолчанию | Описание |
|---|---|---|
| `APP_MODE` | `full` | `full` (Navidrome SSO + ListenBrainz + плейлисты + загрузчики) или `downloaders_only` (автономная локальная аутентификация). |
| `LOCAL_SESSION_TTL_HOURS` | `168` | Срок жизни локальной сессии (часов) в режиме `downloaders_only`. |
| `NEXTCLOUD_PUBLIC_URL` | `""` | Опциональный явный публичный URL Nextcloud для ярлыка (приоритетнее автоопределения через `occ`). |
| `TIDAL_TOKEN` | `""` | По умолчанию пуст (зашитый токен убран); опциональный резервный токен поиска. |
| `DD_REQUIRE_SHM` | `0` | `1` = завершать с ошибкой вместо отката на диск, если `/dev/shm` недоступен. |
| `GAMDL_STOREFRONT` | `""` | Опциональный 2-буквенный код региона для поиска Apple Music (iTunes Search API); fallback `TIDAL_COUNTRY` / `US`. |
| `SVC_USER` / `UI_LANG` / `LANG` / `LC_ALL` | `navidrome` / `en` / `C.UTF-8` | Системный пользователь и локаль. |
| `STATE_DIR` / `DB_FILE` / `LOGS_DIR` / `LOG_FILE` / `STATE_LOCK` | `/opt/daily_discovery/...` | Пути состояния, SQLite WAL, логов и `flock`. |
| `DD_MASTER_KEY_FILE` | `STATE_DIR/.master.key` | Опциональный путь к мастер-ключу Fernet. |
| `NAVIDROME_URL` / `NAVIDROME_DB_PATH` / `ND_USER` / `ND_TOKEN` / `ND_SALT` | `http://127.0.0.1:4533` / `""` | Настройки Navidrome API и SSO (режим `full`). |
| `SSO_AUTO_ALLOW` / `DEFAULT_USER_QUOTA_GB` | `0` / `5.0` | Автодоступ SSO и квота `DailyDiscovery` (`0` = безлимит). |
| `LISTENBRAINZ_USER` / `LISTENBRAINZ_TOKEN` / `LISTENBRAINZ_LIMIT` | `""` / `""` / `150` | Настройки ListenBrainz (режим `full`). |
| `MB_PREFETCH_INTERVAL_HOURS` | `12` | Глобальный интервал (часы, `1..168`) между полными успешными прогонами прогрева (переопределяется из админки в `app_settings["mb_prefetch_interval_hours"]`). |
| `SITE_URL` / `MB_USER_AGENT` / `MB_CACHE_ONLY` / `MB_PREFETCH_*` / `MB_RETRY_DELAY_MINUTES` | см. `.env.example` | Параметры прогрева MusicBrainz. |
| `WEB_PORT` / `YADAL_TMP_DIR` / `MAX_QUEUE_*` / `JOBS_*` | `8765` / `""` / `50` / `10` | Параметры веб-панели и ограниченной очереди. |
| `YADAL_*` / `YAMDL_*` / `GAMDL_*` / `PROVIDER_PRIORITY` | см. `.env.example` | Пути к бинарникам, качество/формат, прокси, кодеки, таймауты и паузы. |
| `MAX_DOWNLOADS_PER_RUN` / `YADAL_MAX_FAILURES` / `MAX_RUN_MINUTES` / `DRY_RUN_DOWNLOAD` / `TOTAL_TRACKS` / `MAX_PER_ARTIST` / `RETENTION_DAYS` / `CRON_SLEEP_MAX_SEC` | см. `.env.example` | Лимиты ротации и хранения. |
| `MUSIC_ROOT` / `DISCOVERY_DIR` / `VARIOUS_DIR` / `VARIOUS_ALBUMS_DIR` | `/srv/music...` | Папки библиотеки по умолчанию. |
| `NEXTCLOUD_ENABLED` / `NEXTCLOUD_OCC_CMD` / `NEXTCLOUD_USER` / `NC_PATH_*` | `0` / `""` | Опциональная интеграция Nextcloud `occ`. |

---

## 5. Справочник REST API

| Метод и путь | Доступ | Описание |
|---|---|---|
| `GET /` / `GET /static/{file_path}` | Все | Отдача `index.html` и статики с защитой от path-traversal. |
| `POST /api/auth/login` | Все | Вход через Navidrome SSO (`full`) или локальный `scrypt` (`downloaders_only`), rate-limit (`429`). |
| `POST /api/auth/logout` | Все/Польз. | Отзыв SHA-256 токена локальной сессии. |
| `POST /api/auth/change-password` | Польз. (`downloaders_only`) | Смена локального пароля с отзывом старых сессий. |
| `GET /api/auth/me` | Польз. | Возвращает `{ok, username, is_admin, app_mode, app_version}`. |
| `GET /api/config` | Польз. | `app_mode`, `app_version`, `subsonic_ok` (`null` в standalone), `nextcloud_public_url`, провайдеры, квота, `occ_profile_names`, профиль. |
| `POST /api/settings/lang` / `POST /api/settings/theme` | Польз. | Сохранение языка (`en`/`ru`) и темы (`retro`/`light`/`dark`/`metro`/`y2k`). |
| `POST /api/navidrome/reauth` | Польз. (`full`) | Перевыпуск Subsonic token+salt (`409` в standalone). |
| `POST /api/user/profile` | Польз. | Настройки ListenBrainz/приоритетов/weekly (`service_active` игнорируется в standalone). |
| `POST /api/user/activate` / `POST /api/user/deactivate` | Польз. (`full`) | Активация/остановка рекомендаций (`409` в standalone). |
| `POST /api/user/storage/confirm` / `GET /api/user/storage/progress` | Админ / Польз. | Настройка папок `1775` с откатом и персистентным прогрессом в SQLite. |
| `GET /api/providers/{provider}/search` | Польз. | Поиск по одному сервису (`q`, `type=track\|album`, `limit<=50`), лимит 30/мин, белый список HTTPS-доменов. |
| `POST/GET /api/providers/yadal/auth/{start,input,status}` | Польз. | Интерактивный `pty` TIDAL PKCE. |
| `POST/GET /api/providers/yamdl/auth/{start,status}` | Польз. | Yandex Music OAuth Device Flow. |
| `POST/GET /api/providers/gamdl/auth/{start,input,status}` | Польз. | Legacy `pty` Apple Music. |
| `POST/GET /api/providers/gamdl/auth/session/{start,submit,cancel,status}` | Польз. | Прямой Python API вход Apple Music (Вариант B). |
| `POST /api/providers/gamdl/auth/pair/start` / `POST .../import` / `POST .../verify` | Польз. / Pairing | Оффлайн-импорт `apple-auth.json` (<= 16 МБ, rate-limit pairing) и проверка сессии. |
| `POST /api/lb/warmup/start` / `POST /api/lb/warmup/upload` | Польз. (`full`) | Запуск изолированного прогрева LB из текста или файла (<= 5 МБ). |
| `GET /api/lb/warmup/favorites/{source}` / `POST .../start` | Польз. (`full`) | Просмотр/запуск прогрева из избранного `navidrome`, `yadal`, `yamdl`. |
| `GET /api/lb/warmup/jobs` / `POST /api/lb/warmup/jobs/{job_id}/cancel` | Польз. (`full`) | Список и отмена задач прогрева. |
| `GET /api/jobs` | Польз. | Единый список активных/недавних задач (`jobs_queue` + `lb_warmup_jobs`, `?all=1` для админа) с прогрессом и `queue_pos`. |
| `POST /api/jobs/{job_id}/cancel` | Польз. | Отмена ожидающей задачи в основной очереди или `queued`/`running` задачи `lbw_*`. |
| `GET /api/logs` | Польз. | Чтение хвоста лога с конца (`[DL_RAW]` только для админа). |
| `POST /api/rebuild` | Польз. (`full`) | Постановка `discovery_run` (`init`, `dry_run`, `no_download`). |
| `POST /api/nextcloud/scan` | Польз. | Постановка `nextcloud_scan`. |
| `POST /api/tidal/download` / `GET /api/tidal/jobs` / `GET /api/tidal/status/{job_id}` / `GET /api/tidal/zip/{job_id}` | Польз. / Тикет | Загрузки, список загрузок, статус и скачивание ZIP. |
| `GET /api/admin/overview` / `POST /api/admin/user` / `POST /api/admin/nextcloud/global` | Админ | Управление пользователями/SSO/папками/пресетами OCC (сбрасывает `nc_url_cache:%`). |
| `GET/POST/DELETE /api/admin/local-users` | Админ (`downloaders_only`) | Управление локальными учётными записями. |
| `POST /api/admin/prefetch/run` | Админ (`full`) | Запускает `mb_prefetch.py --force` в фоне (проверка `LOCK_FILE`, cooldown 30 с). |
| `POST /api/admin/prefetch` | Админ (`full`) | Задаёт глобальный `mb_prefetch_interval_hours` (`1..168`), зеркалирует в `.env`, возвращает статус (`interval_hours`, `last_success_at`, `last_status`, `retry_after`, `queue_count`, `next_run_at`). |
| `POST /api/debug/toggle` / `GET /api/debug/diagnostics` | Админ | Режим отладки и диагностика (вкл. `App version`, `App mode`, `Nextcloud public URL`, `MB prefetch`). |

---

## 6. Установщик (`install.sh`), режимы, бэкапы и версия

- **`--downloaders-only`:** установка без Navidrome и ListenBrainz, запрос логина/пароля локального админа (`scrypt` в SQLite), отключение `discovery-mb-prefetch.timer` и `cron` для `daily_discovery.py`, мягкий дисклеймер о рисках с подтверждением `[y/N]` перед настройкой загрузчиков.
- **`--activate-navidrome` (отдельно или с `--update`):** пробрасывается при git-самообновлении, запускает настройку Navidrome и ListenBrainz, переводит `APP_MODE="full"`, переносит папки и перешифровывает `*.enc` сессии при смене логина админа, очищает `local_auth`/`local_sessions`, включает таймер и еженедельный `cron`.
- **`--reset-admin-password`:** сброс пароля локального админа в режиме `downloaders_only`.
- **Версия в UI:** `install.sh` записывает `version.txt` из сообщения последнего коммита (например, `v2.0.3: Security and bug fix` → `v2.0.3 (<short-sha>)`). `web_panel.py` читает `version.txt` (или живой `git`) и отдаёт в статусбар и диагностику.
- **Бэкапы и Nginx:** хранятся 3 последних снапшота и синхронно ротируемые отдельные ключи `.master.key.<ts>`; `tmp_live_key` при `--restore` защищён `RETURN`-ловушкой; в Nginx `client_max_body_size 20m` для 16 МБ `apple-auth.json`.
- **Остальные флаги:** `--check`, `--dry-run`, `--update`, `--localupdate`, `--restore`, `--reconfigure`, `--reniew-session`, `--lang en|ru`, `--remove`.

---

## 7. Темы, UX-улучшения и лицензия
- **5 адаптивных тем (`users.ui_theme`):** **Retro XP** (3 плавающих окна: Управление, Загрузчик и поиск, Лог), **Material Light**, **Material Dark**, **Metro Light** (живые плитки с анимацией `metroTilePulse`, загрузчик отдельным блоком снизу), **Y2K / Aero** (высококонтрастное читаемое стекло).
- **Раскладка, скролл и мобильное меню:** темы Material Light/Dark (система токенов M3 с tonal elevation) и Y2K/Aero (китч-пародия) используют плотную 2-колоночную раскладку на десктопе: Панель управления (`#main-window`) слева, а справа — Загрузчик и поиск (`#downloader-window`) над блоком Логов (`#logs-window`), который плавно сдвигается вниз при раскрытии «Дополнительно». На мобильных (`<= 1080px`) порядок остаётся `Управление → Загрузчик → Логи`. Современные темы и все мобильные версии используют естественный скролл страницы со свободным переходом с лог-блока на глобальный скролл (`overscroll-behavior: auto`); в десктопном Retro XP обои зафиксированы (`background-attachment: fixed; overflow: hidden`). На мобильных (`<= 720px`) в Material и Metro вместо подвала работает верхняя панель и боковое меню (автозакрывается при смене темы); в Retro XP и Y2K остаётся компактный нижний подвал. Видимость `.full-only`/`.standalone-only` управляется строго классами `body.mode-full`/`body.mode-standalone`, поэтому `#reauth-banner` больше не всплывает ложно на мобильных.
- **Мобильный UX и мелочи:** компактный не-фиксированный подвал `.taskbar` на `<= 720px` (не раздувается по ширине и не перекрывает поля ввода), кнопка **Выход**, глобальный редирект на логин при `401`, сохранение незавершённого ввода в формах при смене **EN / RU**, единые полоски прогресса задач с синхронизацией ПК ↔ телефон.
- **Лицензия:** PolyForm Noncommercial License 1.0.0 (`yadal` GPL-3.0, `yandex-music-api` LGPL-3.0, `yamdl`/`gamdl` MIT).