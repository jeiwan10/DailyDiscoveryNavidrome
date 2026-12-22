# Daily Discovery for Navidrome — Полная техническая документация (RU)

> **🤖 Дисклеймер (AI / Вайбкодинг):** Код проекта сгенерирован с помощью нейросети (вайбкоженное производство), но проверен, отлажен и протестирован человеком на живом сервере — всё работает. Перед использованием в продакшене рекомендуется делать бэкапы (в `install.sh` встроены 3 авто-снапшота с отдельным экспортом `.master.key` и `--restore`) и проверять настройки.

---

## 1. Архитектура и структура файлов

**Daily Discovery for Navidrome** — многопользовательская платформа музыкальных рекомендаций, ротации плейлистов и загрузки lossless-музыки для **Navidrome** (Subsonic API). Объединяет рекомендации **ListenBrainz**, кэш **MusicBrainz** и три модульных загрузчика (**yadal**, **yamdl**, **gamdl**).

### Структура каталогов
```text
/opt/daily_discovery/
├── daily_discovery.py            # Основной многопользовательский ротатор и обработчик лайков
├── mb_prefetch.py                # Фоновый прогрев кэша MusicBrainz (systemd timer)
├── web_panel.py                  # Веб-портал и REST API на FastAPI
├── index.html                    # Каркас многотемного веб-интерфейса (EN/RU)
├── static/
│   ├── styles.css                # 5 адаптивных тем (Retro XP, Google Light/Dark, Metro Light, Y2K)
│   └── app.js                    # Безопасный DOM-фронтенд, опрос прогресса, синхронизация темы/языка
├── install.sh                    # Интерактивный установщик, мигратор и система бэкапов
├── requirements.txt              # Python-зависимости
├── .env / .env.example           # Конфигурация окружения (chmod 0600)
├── SECURITY.md / THIRD_PARTY_NOTICES.md / LICENSE / README.md
├── docs/                         # Документация и скриншоты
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
| `discovery_modules/config.py` | Единый парсер `.env` (`_split_env_value_and_comment`, `_unquote_env_value`, `load_env_file`), константы путей (`SCRIPT_DIR`, `STATE_DIR`, `LOGS_DIR`, `LOG_FILE`, `LOCK_FILE`, `DB_FILE`), типизированные геттеры (`env_str`, `env_int`, `env_float`, `env_bool`). |
| `discovery_modules/security.py` | Создание и чтение `state/.master.key` (или `DD_MASTER_KEY_FILE`, `0600`), вывод индивидуальных ключей через `HKDF-SHA256`, функции `encrypt_secret()` / `decrypt_secret()` (`uenc:`/`enc:`), расшифровка во временный `/dev/shm` (`ephemeral_decrypted_file`) и `get_user_state_dir(username)` с защитой от path-traversal и коллизий (`safe_username` с SHA-256). |
| `discovery_modules/db.py` | Работа с SQLite WAL (`get_conn`, `db_tx`), инициализация схемы (`init_db`), автовосстановление и миграция старых JSON (`_repair_and_parse_json`, `migrate_legacy_json_if_needed`), лимитированная очередь (`enqueue_job_with_limits`, `cleanup_old_jobs`, `cleanup_expired_zip_jobs`), транзакционные CRUD-методы для пользователей, хранилища, кэша, очереди, плейлистов, чёрного списка и реестра файлов. |
| `discovery_modules/logger.py` | Логгер с метками времени UTC (`log_msg`, `log_debug`, `is_debug_enabled`), уровнями `INFO`/`WARN`/`ERROR`/`DEBUG`/`DL_RAW` и тегами `[user:<name>]`. |
| `discovery_modules/storage.py` | Чтение `navidrome.db` строго в Read-Only (`discover_navidrome_libraries`), создание папок `1775` с откатом прав и `progress_cb` (`confirm_and_setup_user_storage`), FIFO-очистка по квоте с защитой по `active_song_ids` (`enforce_user_quota`), дедупликация (`index_library_songs`, `find_and_link_from_global_index`), двухступенчатая защита удаления (`safe_handle_managed_file`). |
| `discovery_modules/worker.py` | Фоновый поток-обработчик очереди `jobs_queue` (`discovery_run`, `provider_download`, `nextcloud_scan`), контекст языка пользователя `lang_context`, сборка ZIP с одноразовым тикетом, удаление `dl_logs.txt`, статус `done_scan_failed`, очистка бесхозных папок и вызов `startScan` только для админа. |
| `discovery_modules/i18n.py` | Двуязычный словарь сообщений (`CATALOG`, `en`/`ru`), `lang_context()`, чтение `app_settings["ui_lang"]` для переключения языка логов на лету и функция `tr()`. |
| `discovery_modules/providers/base.py` | Абстрактный класс `BaseProvider`, структуры `TrackQuery`, `DownloadResult`, `AUDIO_EXTS`, `is_valid_audio_file()` и `run_streaming_command()` (построчный потоковый вывод полного лога утилит в `[DL_RAW]`). |
| `discovery_modules/providers/yadal.py` | Поиск в TIDAL API (ISRC + название/артист), авто-обновление OAuth-токенов, изоляция зашифрованной `yadal_session.enc` в `/dev/shm` (системный fallback только для админа), проверка реальных аудиофайлов и `pty`-авторизация PKCE для веб-панели. |
| `discovery_modules/providers/yamdl.py` | Yandex OAuth Device Flow (`yandex-music-api`), нормализованный поиск треков, стейджинг через `yamdl --output`, удаление `dl_logs.txt`, раскладка по папкам на основе тегов `ffprobe` с атомарным резервированием имён (`O_CREAT \| O_EXCL`) и проверкой аудиофайлов. |
| `discovery_modules/providers/gamdl.py` | Apple Music через `isrc:` + iTunes Search API, изоляция `--no-config --no-database`, плоский стейджинг (`_flat` + атомарный `O_CREAT \| O_EXCL`), per-user `flock` для `gamdl_auth.enc` в `/dev/shm`, **Вариант B** (Python API `from_apple_auth`), **Вариант A** (оффлайн-валидация/импорт `apple-auth.json` + одноразовый `X-Pairing-Token`), проверка сессии и legacy PTY. |

</details>

---

## 2. Схема базы данных (SQLite WAL)

Все рабочие данные хранятся в `state/daily_discovery.db` (`PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON;`). При первом запуске старые JSON-файлы (`mb_cache.json`, `mb_retry_queue.json`, `discovery_state.json`, `discovery_blacklist.json`) автоматически мигрируют в SQLite (с попыткой структурного восстановления при обрыве/повреждении) и переименовываются в `*.json.migrated.bak`. Невосстановимые файлы в фоновом режиме остаются нетронутыми (`on_corrupted="keep"`), а при обновлении через `install.sh` могут быть перенесены в `*.json.corrupted.bak` после подтверждения администратором.

<details>
<summary><b>🗄️ Полная DDL-схема SQLite и описание таблиц</b></summary>

```sql
CREATE TABLE app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
); -- Хранит legacy_migrated, debug_logging, ui_lang, yadal_session_idx:<user>

CREATE TABLE users (
    username TEXT PRIMARY KEY,
    is_admin INTEGER NOT NULL DEFAULT 0,
    sso_enabled INTEGER NOT NULL DEFAULT 0,
    service_active INTEGER NOT NULL DEFAULT 1,
    lb_user TEXT NOT NULL DEFAULT '',
    lb_token_enc TEXT NOT NULL DEFAULT '',      -- Зашифрован HKDF+Fernet
    nd_token_enc TEXT NOT NULL DEFAULT '',      -- Зашифрованный Subsonic MD5(pass+salt)
    nd_salt_enc TEXT NOT NULL DEFAULT '',       -- Зашифрованная соль Subsonic
    quota_gb REAL NOT NULL DEFAULT 5.0,         -- 0 = без лимита
    provider_priority_json TEXT NOT NULL DEFAULT '["yadal","yamdl","gamdl"]',
    weekly_playlists_enabled INTEGER NOT NULL DEFAULT 1,
    ui_lang TEXT NOT NULL DEFAULT '',           -- Персональный язык интерфейса и логов ('en' | 'ru')
    ui_theme TEXT NOT NULL DEFAULT '',          -- Персональная тема интерфейса ('retro'|'light'|'dark'|'metro'|'y2k')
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
    nc_occ_cmd TEXT NOT NULL DEFAULT '',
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

CREATE TABLE mb_retry_queue (
    mbid TEXT PRIMARY KEY,
    retry_after REAL NOT NULL DEFAULT 0.0,
    retry_streak INTEGER NOT NULL DEFAULT 0,
    added_at REAL NOT NULL DEFAULT 0.0
);

CREATE TABLE playlist_state (
    username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
    slot_name TEXT NOT NULL,                    -- "Daily Discovery 1..3"
    playlist_id TEXT NOT NULL DEFAULT '',
    last_updated REAL NOT NULL DEFAULT 0.0,
    track_count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (username, slot_name)
);

CREATE TABLE blacklist (
    username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
    norm TEXT NOT NULL,                         -- Нормализованный ключ "artist title"
    created_at REAL NOT NULL DEFAULT 0.0,
    PRIMARY KEY (username, norm)
);

CREATE TABLE managed_files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
    file_path TEXT NOT NULL UNIQUE,             -- Нормализованный путь внутри discovery_dir (без разыменования симлинка)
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
    dev_id INTEGER NOT NULL DEFAULT 0,          -- st_dev для проверки хардлинка os.link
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
    error TEXT NOT NULL DEFAULT ''
);
```

</details>

---

## 3. Алгоритмы и логика работы

<details>
<summary><b>🔄 Ротация плейлистов, обратная связь, квоты и дедупликация (daily_discovery.py)</b></summary>

1. **Блокировка и чистота `--dry-run`:** `main()` сначала захватывает `LOCK_FILE`. При `dry_run=True` не запускаются миграция JSON, `index_library_songs()` и запись статусов в БД — проверка остаётся полностью безопасной без мутаций.
2. **Проверка активности и языка:** `run_for_user(username)` проверяет `service_active == 1`, `dirs_confirmed == 1` и наличие `nd_token`/`nd_salt`, выполняя логирование внутри `lang_context(user_obj.get("ui_lang"))`.
3. **Проверка воспроизведения:** Запрашивает `getNowPlaying` от имени пользователя. Если API недоступен — завершается без опасных действий. Также разрешает `active_song_ids` через `getSong` и обход `discovery_dir`, защищая играющие треки, даже если `getNowPlaying` не вернул `path` и теги.
4. **Обработка лайков и срока жизни (`process_discovery_feedback`):**
   - `get_all_discovery_songs()` дочитывает `search3` до конца (без ограничения в 20 страниц) с защитой от повторяющихся страниц и возвращает `(songs, incomplete_scan)`.
   - Пропускает играющие сейчас треки. **Лайкнутые (`starred`):** переносятся в `various_dir`.
   - **Устаревшие:** удаляются по истечении `RETENTION_DAYS` (пропускается при `incomplete_scan=True`).
   - **Двухуровневая защита:** файл может быть перемещён/удалён **только** если `is_safe_regular_file_inside(full_path, discovery_dir, allow_symlink=True)` истинно **И** путь зарегистрирован в `managed_files` этого пользователя.
5. **Контроль квоты (`enforce_user_quota`):**
   - Пропускается при `incomplete_scan=True`.
   - Если `quota_gb > 0` и размер `discovery_dir` превышает лимит: удаляет самые старые нелайкнутые файлы из `managed_files` по FIFO (`created_at ASC`), пропуская `active_song_paths`, `active_song_norms` и `active_song_ids`.
   - При `quota_gb <= 0`: безлимит (очистка по квоте отключена).
6. **Индексация и Weekly-плейлисты:**
   - Локальные треки (`getRandomSongs`) индексируются в `global_library_index` (только не в `--dry-run`).
   - При `weekly_playlists_enabled == 1` синхронизируются `LB Weekly Exploration` и `LB Weekly Jams`: сначала по `local_pool`, а для ненайденных треков — через адресный поиск `search3` (`_search_navidrome_track`), с различением ошибок API (не перезаписывать плейлист) и реального отсутствия треков.
7. **Выбор слота и безопасная синхронизация (`choose_targets_for_update`, `sync_playlist`):**
   - При `--init` или отсутствии слотов обновляются все не играющие слоты `Daily Discovery 1..3`. Иначе выбирается самый давно обновлявшийся не играющий слот.
   - Оба этапа (`songIndexToRemove` и `songIdToAdd`) защищены обработкой ошибок: при сбое `getPlaylist` перечитывается — восстанавливаются `old_ids`, если плейлист опустел, не дублируются добавления, если состав остался прежним, и не затираются сторонние изменения.
   - Учитываются `updated_count` и `sync_errors`; при пакетном запуске (`main()` без `--user`) при ошибке хотя бы у одного пользователя скрипт завершается с ненулевым кодом (`sys.exit(1)`).
8. **Сборка треков (`build_playlist_tracks`):**
   - 50% (`TOTAL_TRACKS // 2`) из локальной библиотеки с лимитом `MAX_PER_ARTIST`.
   - 50% из рекомендаций ListenBrainz (`mb_cache`):
     - Есть в библиотеке -> берётся локальный ID.
     - Есть в `global_library_index` -> на одном `st_dev` создаётся **хардлинк (`os.link`)**, на разных разделах — **симлинк** (без Nextcloud) или **копия** (с Nextcloud).
     - Иначе скачивается через `download_with_fallback()` по `provider_priority`. При срабатывании `MAX_DOWNLOADS_PER_RUN` или `YADAL_MAX_FAILURES` внешние загрузки останавливаются, но цикл **продолжает** проверять оставшиеся рекомендации из `recs` по `local_by_norm` в рамках `run_deadline`.

</details>

<details>
<summary><b>📥 Модульные загрузчики и раскладка файлов</b></summary>

- **Приоритет и фоллбэк:** для каждого пользователя задаётся `provider_priority` (по умолчанию `yadal,yamdl,gamdl`). `download_with_fallback()` и каждый провайдер проверяют реальное появление непустых аудиофайлов (`AUDIO_EXTS`, `size > 0`): при коде выхода `0` без аудиофайлов возвращается `failed=True`, чтобы продолжился фоллбэк и трек не попадал в `blacklist`.
- **Единая структура файлов:**
  - `various` / `DailyDiscovery`: плоские файлы `Artist - Title.ext`
  - `various_albums` / `zip`: `Artist - Album/01 Title.ext`
  - `music`: `Artist/Artist - Album/01 Title.ext`
  - Указана `folder_name` в веб-форме: `<outdir>/<folder_name>/...`
- **`yamdl`:** качает во временный стейджинг, удаляет `dl_logs.txt` (не записывая его содержимое в лог), читает теги через `ffprobe` и раскладывает треки по целевой структуре с атомарным резервированием имени (`O_CREAT | O_EXCL` + суффиксы `_1`, `_2`, ...), чтобы треки с одинаковыми тегами никогда не затирали друг друга. Поиск треков идёт через `yandex-music-api` с нормализованной сверкой исполнителя и названия. Токен сохраняется атомарно (`0600`, зашифрован), маскируется в `[DL_RAW]`/traceback, а дочерние процессы завершаются через `os.killpg` при таймауте. **Ограничение апстрима:** `yamdl download` принимает `--token` только аргументом командной строки (виден в `/proc/<pid>/cmdline`). *Опциональная рекомендация на уровне ОС (патчами не применяется):* включить `hidepid=2` (или `hidepid=invisible`) на `/proc`, если на сервере есть другие пользователи/сервисы.
- **`gamdl`:** ищет по `isrc:<ISRC>`, а при отсутствии ISRC использует iTunes Search API. Раскладка задаётся флагами `--album-folder-template` и `--single-disc-file-template`. Всегда передаются `--no-config` (до `rip`) и `--no-database` (после `rip`), чтобы пользователи не делили общий `~/.gamdl/`. Для `various`/`single`/пользовательской папки используется стейджинг с шаблоном `_flat` (в `gamdl` 5.0 пустая строка `""` вызывает `ValueError`), а `gamdl_auth.enc` защищён per-user `flock`. **Предупреждение:** у Apple нет OAuth для ALAC/FairPlay; при прямом входе (Вариант B) пароль и 2FA однократно проходят через RAM сервера, а локальный импорт `apple-auth.json` (Вариант A) не отправляет пароль на сервер.
- **`yadal`:** ищет в TIDAL API (`isrc` -> `search/tracks`), сам обновляет токены, изолирует `yadal_session.enc` по пользователям (системный fallback разрешён только админам).
- **Полный лог для админа:** `run_streaming_command()` построчно в реальном времени пишет весь консольный вывод загрузчиков с тегом `[DL_RAW]` — виден только администраторам в веб-логе и скрыт от обычных пользователей.

</details>

---

## 4. Полный справочник переменных `.env`

<details>
<summary><b>⚙️ Описание каждой переменной окружения</b></summary>

| Переменная | По умолчанию | Описание |
|---|---|---|
| `SVC_USER` | `navidrome` | Системный пользователь Linux для служб systemd и прав на `state/`, `logs/`, `.env`. |
| `UI_LANG` | `en` | Язык интерфейса и логов по умолчанию (`en` или `ru`). |
| `LANG` / `LC_ALL` | `C.UTF-8` | Системная локаль процессов (`ru_RU.UTF-8` при `UI_LANG=ru`). |
| `STATE_DIR` | `/opt/daily_discovery/state` | Папка состояния: БД SQLite, `.master.key`, профили пользователей. |
| `DB_FILE` | `/opt/daily_discovery/state/daily_discovery.db` | Путь к базе данных SQLite WAL. |
| `DD_MASTER_KEY_FILE` | `STATE_DIR/.master.key` | Опциональный отдельный путь к мастер-ключу Fernet. |
| `STATE_FILE` | `/opt/daily_discovery/state/discovery_state.json` | Устаревший JSON состояния (автоматически мигрирует в SQLite). |
| `BLACKLIST_FILE` | `/opt/daily_discovery/state/discovery_blacklist.json` | Устаревший JSON чёрного списка (мигрирует в SQLite). |
| `MB_CACHE_FILE` | `/opt/daily_discovery/state/mb_cache.json` | Устаревший JSON кэша MusicBrainz (мигрирует в SQLite). |
| `RETRY_QUEUE_FILE` | `/opt/daily_discovery/state/mb_retry_queue.json` | Устаревший JSON очереди повторов (мигрирует в SQLite). |
| `STATE_LOCK` | `/opt/daily_discovery/state/daily_discovery.lock` | Файл блокировки `flock` между `daily_discovery.py` и `mb_prefetch.py`. |
| `LOGS_DIR` | `/opt/daily_discovery/logs` | Папка для логов. |
| `LOG_FILE` | `/opt/daily_discovery/logs/daily_discovery.log` | Основной файл журнала. |
| `NAVIDROME_URL` | `http://127.0.0.1:4533` | URL сервера Navidrome (локальный или проброшенный из Docker). |
| `NAVIDROME_DB_PATH` | `""` | Опциональный путь к `navidrome.db` на хосте (открывается строго Read-Only `?mode=ro`). |
| `ND_USER` | `admin` | Логин системного администратора Navidrome (для `startScan`). |
| `ND_TOKEN` | `""` | Subsonic-токен администратора (`MD5(password+salt)`). |
| `ND_SALT` | `""` | Соль Subsonic-токена администратора. |
| `NOW_PLAYING_MAX_MINUTES` | `15` | Порог `minutesAgo`, при котором трек считается играющим сейчас. |
| `SCAN_WAIT_SEC` | `10` | Пауза (сек) после запуска `startScan` администратора. |
| `SSO_AUTO_ALLOW` | `0` | `1` = пускать всех пользователей Navidrome по SSO сразу; `0` = только после одобрения админом. |
| `DEFAULT_USER_QUOTA_GB` | `5.0` | Квота `discovery_dir` по умолчанию в ГБ для новых пользователей (`0` = без лимита). |
| `LISTENBRAINZ_USER` | `""` | Пользователь ListenBrainz по умолчанию/админа. |
| `LISTENBRAINZ_TOKEN` | `""` | Токен ListenBrainz по умолчанию/админа. |
| `LISTENBRAINZ_LIMIT` | `150` | Максимум рекомендаций CF за один запрос. |
| `SITE_URL` | `https://example.com` | Публичный адрес сайта (для `MB_USER_AGENT` и ссылки в Nginx). |
| `MB_USER_AGENT` | `DailyDiscoveryYadal/1.0 (...)` | Заголовок User-Agent для MusicBrainz API. |
| `MB_CACHE_ONLY` | `1` | `1` = `daily_discovery.py` берёт метаданные только из локального кэша `mb_cache`. |
| `MB_PREFETCH_BATCH_SIZE` | `25` | Размер пачки MBID за один запуск `mb_prefetch.py`. |
| `MB_PREFETCH_SLEEP_SEC` | `1.6` | Пауза между запросами к MusicBrainz (сек). |
| `MB_RETRY_DELAY_MINUTES` | `15` | Базовая задержка при глобальном `503` MusicBrainz. |
| `WEB_PORT` | `8765` | Локальный порт Uvicorn (`web_panel:app`). |
| `YADAL_TMP_DIR` | `""` | Временная папка загрузок/ZIP (по умолчанию `STATE_DIR/dailydiscoveryjobs`). |
| `MAX_QUEUE_TOTAL` | `50` | Максимум активных/ожидающих задач в очереди всего (`HTTP 429` при превышении). |
| `MAX_QUEUE_PER_USER` | `10` | Максимум активных/ожидающих задач на одного пользователя (`HTTP 429` при превышении). |
| `JOBS_RETENTION_HOURS` | `168` | Срок хранения завершённых задач в `jobs_queue` (часов). |
| `JOBS_MAX_HISTORY` | `500` | Максимальное количество хранимых завершённых задач в `jobs_queue`. |
| `YADAL_BIN` | `/usr/local/bin/yadal` | Путь к бинарнику `yadal`. |
| `YADAL_INSTALL_SOURCE` | `repo_jeiwan10` | Источник установки `yadal` (`repo_jeiwan10`, `source_codeberg`, `manual_path`). |
| `YADAL_RELEASE_TAG` | `""` | Тег установленного релиза `yadal` (чтобы не спрашивать обновление повторно). |
| `YADAL_QUALITY` | `hi-res` | Качество аудио для `yadal` (`hi-res`, `lossless`, `high`, `low`). |
| `TIDAL_COUNTRY` | `US` | Резервный код региона TIDAL. |
| `TIDAL_TOKEN` | `CzET4vdadNUFQ5JU` | Резервный токен поиска TIDAL. |
| `TIDAL_SESSION_FILES` | `""` | Список путей `session.json` через запятую для ротации у админа. |
| `YADAL_CONFIG_DIR` | `/opt/daily_discovery/config/yadal` | `HOME` для `yadal` (режим `music`). |
| `YADAL_SINGLE_CONFIG_HOME` | `/opt/daily_discovery/config_single` | `XDG_CONFIG_HOME` для `yadal` (`DailyDiscovery` / `Various`). |
| `YADAL_ALBUM_CONFIG_HOME` | `/opt/daily_discovery/config_album` | `XDG_CONFIG_HOME` для `yadal` (`Various Albums` / `ZIP`). |
| `YADAL_CMD_TEMPLATE` / `SESSION` | `/usr/local/bin/yadal download ...` | Legacy-шаблоны команд CLI. |
| `YADAL_TIMEOUT_SEC` | `120` | Таймаут скачивания одного трека (сек). |
| `YADAL_DELAY_MIN_SEC` / `MAX_SEC` | `5.0` / `20.0` | Random-задержка между треками (сек). |
| `YADAL_BATCH_SIZE` | `6` | Количество треков в пачке до длинной паузы. |
| `YADAL_BATCH_PAUSE_MIN_SEC` / `MAX_SEC` | `60.0` / `79.0` | Случайная пауза между пачками (сек). |
| `YAMDL_BIN` | `/usr/local/bin/yamdl` | Путь к бинарнику `yamdl`. |
| `YAMDL_RELEASE_TAG` | `""` | Тег установленного релиза `yamdl`. |
| `YAMDL_FORMAT` | `flac` | Формат для `yamdl` (`flac` или `mp3`). |
| `YAMDL_PROXY` | `""` | Опциональный прокси (`http://`, `https://`, `socks5://`) для `yamdl`. |
| `GAMDL_BIN` | `/opt/daily_discovery/venv/bin/gamdl` | Путь к `gamdl` в `venv`. |
| `GAMDL_ENABLED` | `0` | `1`, если `gamdl` установлен через `install.sh`. |
| `GAMDL_CODEC_PRIORITY` | `alac,aac` | Приоритет кодеков для `gamdl`. |
| `GAMDL_DRM_FALLBACK` | `auto` | Бэкенд DRM для `gamdl` (`auto`, `widevine`, `playready`). |
| `GAMDL_PLAYREADY_DEVICE` | `""` | Опциональный путь к `.prd` файлу устройства PlayReady. |
| `PROVIDER_PRIORITY` | `yadal,yamdl,gamdl` | Порядок фоллбэка загрузчиков для новых пользователей. |
| `MAX_DOWNLOADS_PER_RUN` | `20` | Максимум новых загрузок на пользователя за один прогон. |
| `YADAL_MAX_FAILURES` | `3` | Порог подряд идущих ошибок для остановки внешних загрузок. |
| `MAX_RUN_MINUTES` | `45` | Бюджет времени на один запуск пользователя (мин). |
| `DRY_RUN_DOWNLOAD` | `0` | `1` = режим предпросмотра без скачивания и удаления. |
| `TOTAL_TRACKS` | `150` | Целевое количество треков в плейлисте `Daily Discovery`. |
| `MAX_PER_ARTIST` | `3` | Максимум треков одного артиста в плейлисте (`0` = без лимита). |
| `RETENTION_DAYS` | `30` | Срок хранения нелайкнутых треков в `DailyDiscovery` (дней). |
| `CRON_SLEEP_MAX_SEC` | `129600` | Максимальная случайная задержка перед `--cron` (36 часов). |
| `MUSIC_ROOT` | `/srv/music` | Корневая папка библиотеки по умолчанию. |
| `DISCOVERY_DIR` | `/srv/music/DailyDiscovery` | Папка `DailyDiscovery` по умолчанию. |
| `VARIOUS_DIR` | `/srv/music/Various` | Папка `Various` по умолчанию. |
| `VARIOUS_ALBUMS_DIR` | `/srv/music/Various Albums` | Папка `Various Albums` по умолчанию. |
| `NEXTCLOUD_ENABLED` | `0` | `1` = включить интеграцию Nextcloud `occ`. |
| `NEXTCLOUD_OCC_CMD` | `""` | Команда `occ` (например `php /var/www/nextcloud/occ` или `docker exec -u www-data nextcloud php /var/www/html/occ`). |
| `NEXTCLOUD_USER` | `""` | Пользователь Nextcloud для путей `NC_PATH_*`. |
| `NC_PATH_MUSIC` / `DISCOVERY` / `VARIOUS` / `VARIOUS_ALBUMS` | `""` | Виртуальные пути Nextcloud для `occ files:scan --path=...`. |

</details>

---

## 5. Справочник REST API веб-панели

<details>
<summary><b>🌐 Все HTTP-эндпоинты (web_panel.py)</b></summary>

| Метод и путь | Доступ | Описание |
|---|---|---|
| `GET /` | Все | Отдаёт `index.html`. |
| `GET /static/{file_path}` | Все | Отдаёт `static/styles.css` и `static/app.js` с проверкой `relative_to(STATIC_DIR)`. |
| `POST /api/auth/login` | Все | Авторизация через `NAVIDROME_URL/auth/login`, проверка SSO, генерация и шифрование `nd_token`/`nd_salt`, возврат JWT. |
| `GET /api/auth/me` | Польз. | Проверка JWT через `/api/keepalive/keepalive`, возвращает `{username, is_admin}`. |
| `GET /api/config` | Польз. | Профиль (`ui_lang`, `ui_theme`), квота/место на диске, статусы провайдеров, Nextcloud, а для админа — `suggested_libraries` и `debug_logging`. |
| `POST /api/settings/lang` | Польз. | Сохраняет `users.ui_lang`; для админа также обновляет глобальный `app_settings["ui_lang"]` и `UI_LANG` в `.env`, переключая язык новых логов. |
| `POST /api/settings/theme` | Польз. | Сохраняет выбранную тему пользователя (`users.ui_theme`: `retro`, `light`, `dark`, `metro`, `y2k`) в SQLite. |
| `POST /api/navidrome/reauth` | Польз. | Перегенерация Subsonic `nd_token`/`nd_salt` (и обновление `.env` для админа). |
| `POST /api/user/profile` | Польз. | Сохранение `lb_user`, `lb_token` (шифруется), `provider_priority`, `weekly_playlists_enabled`, `service_active`. |
| `POST /api/user/activate` | Польз. | Проверка LB + >=1 авторизованного загрузчика, создание/подключение `DailyDiscovery`, `Various`, `Various Albums` (`1775`), `dirs_confirmed=1`, `service_active=1`. |
| `POST /api/user/deactivate` | Польз. | Ставит `service_active=0` и отменяет `queued` задачи `discovery_run` пользователя без удаления файлов. |
| `POST /api/user/storage/confirm` | Админ | Настройка папок и Nextcloud `occ` с правами `1775`, откатом и записью пошагового прогресса. |
| `GET /api/user/storage/progress` | Польз. | Потоковый опрос прогресса настройки папок (`validating` -> `creating_dirs` -> `setting_perms` -> `scanning_nc` -> `saving_db` -> `done`/`error`). |
| `POST/GET /api/providers/yadal/auth/{start,input,status}` | Польз. | Интерактивный `pty` TIDAL PKCE в веб-UI. |
| `POST/GET /api/providers/yamdl/auth/{start,status}` | Польз. | Yandex Music OAuth Device Flow (`verification_url` + `user_code`). |
| `POST/GET /api/providers/gamdl/auth/{start,input,status}` | Польз. | Интерактивный `pty` Apple Music `gamdl auth`. |
| `POST/GET /api/providers/gamdl/auth/session/{start,submit,cancel,status}` | Польз. | Прямая авторизация Apple Music через Python API (Вариант B, email/пароль/2FA, сохраняет ID устройства). |
| `POST /api/providers/gamdl/auth/pair/start` | Польз. | Выдаёт одноразовый `X-Pairing-Token` (TTL 10 мин) и команду `gamdl auth` + `curl` (Вариант A). |
| `POST /api/providers/gamdl/auth/import` | Польз. или `X-Pairing-Token` | Оффлайн-проверка `apple-auth.json` (`<= 16 МБ`) и шифрование в `gamdl_auth.enc`. |
| `POST /api/providers/gamdl/auth/verify` | Польз. | Проверка сохранённого `gamdl_auth.enc` без паролей (storefront и статус подписки). |
| `GET /api/logs` | Польз. | Хвост лога с фильтрами `mine`, `level` и скрытием `[DL_RAW]` от не-админов + состояние воркера/блокировки. |
| `POST /api/rebuild` | Польз. | Постановка `discovery_run` в ограниченную очередь (`init=0\|1`, `dry_run=0\|1`, `no_download=0\|1`); `HTTP 429` при переполнении. |
| `POST /api/nextcloud/scan` | Польз. | Постановка `nextcloud_scan` в ограниченную очередь (`scope`); `HTTP 429` при переполнении. |
| `POST /api/tidal/download` | Польз. | Постановка `provider_download` в ограниченную очередь (`url`, `target`, `provider=auto\|yadal\|yamdl\|gamdl`, `folder_name`); `HTTP 429` при переполнении. |
| `GET /api/tidal/status/{job_id}` | Польз. | Статус задачи (`queued`, `running`, `ready`, `done`, `done_scan_failed`, `interrupted`, `cancelled`, `error`, `expired`, `downloaded`), `error`, `scope` и одноразовый `download_ticket`. |
| `GET /api/tidal/zip/{job_id}?ticket=...` | Тикет | Отдача ZIP-архива и удаление временной папки после скачивания. |
| `GET /api/admin/overview` | Админ | Синхронизация всех пользователей из Navidrome `/api/user`, список пользователей, очередь задач, место на диске, размер кэша MB. |
| `POST /api/admin/user` | Админ | Сначала валидирует пути и Nextcloud, и **только при успехе** сохраняет `sso_enabled`, `service_active`, `quota_gb` и пути в единой транзакции (`HTTP 400` не меняет БД). |
| `POST /api/debug/toggle` | Админ | Переключение `debug_logging` (`0`/`1`) в SQLite. |
| `GET /api/debug/diagnostics` | Админ | Диагностика: Python, SQLite, блокировки, провайдеры, `systemctl`, `journalctl`. |

</details>

---

## 6. Установщик (`install.sh`), бэкапы, Docker и отладка

<details>
<summary><b>🛠️ Флаги install.sh, права доступа, бэкапы (3 версии), Docker и команды отладки</b></summary>

- `--check`: проверка `systemd`, таймера, `cron`, таблиц SQLite, бинарников и порта.
- `--dry-run`: тестовый прогон `daily_discovery.py --dry-run`.
- `--update`: скачивание обновлений с GitHub, создание снапшота (хранятся 3 последних в `/var/backups/daily_discovery/snapshots/`, причём `.master.key` исключён из архива и вынесен отдельно в `/var/backups/daily_discovery/keys/`), обновление `venv`/бинарников, миграция SQLite (с авто-восстановлением или интерактивным запросом по битым кэшам) и рестарт служб. При ошибке — автооткат через `set -E` ERR trap.
- `--localupdate`: то же самое, но из текущей локальной папки без клонирования GitHub.
- `--restore`: интерактивное восстановление любого из 3 сохранённых бэкапов с сохранением живого `.master.key` (или восстановлением из `keys/`), заменой **только** строки `daily_discovery.py` в `crontab` (с сохранением остальных заданий пользователя) и строгой проверкой `pip install` + `pip check`.
- `--reconfigure` / `--reniew-session` / `--lang en|ru` / `--remove`: перенастройка, CLI-вход в TIDAL (с принудительной перезаписью `yadal_session.enc` и перезапуском `discovery-web.service`), смена языка, удаление (музыка и бэкапы не удаляются).

**Права доступа (`apply_app_permissions`):**
- Код, `index.html`, `static/*` и `venv/` принадлежат `root:$SVC_GROUP` (`0750` папки / `0640` файлы, `0750` исполняемые `.py`, `0700` `root:root` для `install.sh`), доступ посторонним пользователям закрыт (`o=0`).
- `state/`, `logs/`, `config*/`, `.env`, `.master.key` принадлежат `$SVC_USER:$SVC_GROUP` (`0750`/`0600`).

**Работа с Docker:**
- **Navidrome в Docker:** `NAVIDROME_URL=http://127.0.0.1:4533`, `MUSIC_ROOT` — **хостовая** папка bind-mount, `NAVIDROME_DB_PATH` — путь к `navidrome.db` на хосте (или пусто). Совместите `UID:GID` `SVC_USER` с `PUID:PGID` контейнера.
- **Nextcloud in Docker:** `NEXTCLOUD_OCC_CMD="docker exec -u www-data <контейнер> php /var/www/html/occ"` + добавьте `SVC_USER` в группу `docker`.

**Консольная отладка:**
```bash
sudo -u navidrome /opt/daily_discovery/venv/bin/python /opt/daily_discovery/daily_discovery.py --dry-run --debug
sudo -u navidrome /opt/daily_discovery/venv/bin/python /opt/daily_discovery/mb_prefetch.py --debug
sudo journalctl -u discovery-web -u discovery-mb-prefetch -n 100 --no-pager
```

</details>

## 7. Шифрование сессий (`/dev/shm`), 5 адаптивных тем и лицензия
- **Шифрование сессий:** `yadal_session.enc`, `yamdl_token.enc` и `gamdl_auth.enc` шифруются индивидуальным ключом `HKDF-SHA256(master_key, username)` и расшифровываются только в RAM (`/dev/shm`, `0700`) на время работы загрузчика.
- **5 адаптивных тем интерфейса (сохраняются для каждого пользователя в `users.ui_theme`):**
  1. **Retro XP (`retro`)**: оригинальные перетаскиваемые плавающие окна, ярлыки рабочего стола и панель задач.
  2. **Google Light (`light`) и Google Dark (`dark`)**: нативный стиль Google Web / Material You (тональные контейнеры, пилюльные вкладки, переключатели-тумблеры, залитые поля ввода, выровненная по экрану высота панелей управления и лога с внутренней прокруткой).
  3. **Metro Light (`metro`)**: светлый стиль Windows 8 / WP8 (`0px` скругления, инвертированное расположение — лог-панель слева и 2-колоночная сетка управления справа, анимированные цветные живые плитки статусов, панорамные вкладки Segoe UI Light).
  4. **Y2K / Aero (`y2k`)**: полупрозрачные глянцевые акриловые панели, асимметричные скругления, стиль Winamp LCD для лога.
- **UX настройки хранилища и защита фронтенда:** при включении `Nextcloud occ:` пути предзаполняются из директорий библиотеки, а при сохранении отображается пошаговый прогресс-бар. Фронтенд не использует небезопасный `innerHTML` (`DDN-01`), блокирует GET-отправку паролей в URL и скрывает инъекцию `dd-footer-link`.
- **Лицензия:** код проекта распространяется по **PolyForm Noncommercial License 1.0.0**; бинарник `yadal` — по **GPL-3.0** (`LICENSE-yadal-GPL3.txt`).

## 8. Доработки безопасности и поведения по итогам аудита
- **Авторизация, SSO и rate-limit:** `check_auth` проверяет `exp` и сверяет `userName`/`isAdmin` напрямую с Navidrome (`/api/user/{uid}` -> `/api/user` -> fallback `keepalive` с принудительным `is_admin=False`). `_sync_navidrome_users_into_db` принимает и `x-nd-token`, и `Authorization: Bearer`. `POST /api/auth/login` ограничен по частоте (`HTTP 429`) и очищает старые `nd_token_enc`/`nd_salt_enc` при неудачном `_ping_subsonic`.
- **Единая активация/пауза:** `_set_user_service_state()` используется в `/api/user/activate`, `/api/user/deactivate` и `/api/user/profile` (если `service_active` не передан, текущий статус не меняется).
- **Доверенные пресеты OCC и строгая проверка:** админ управляет глобальной `NEXTCLOUD_OCC_CMD` и именованными `nc_occ_profiles` (`POST /api/admin/nextcloud/global`). В формах хранилища и пользователя выбирается только `nc_occ_profile`; старые значения `user_storage.nc_occ_cmd` игнорируются. При `nextcloud_enabled=1` без доверенной команды или путей `run_nextcloud_scan_for_user()` возвращает `False`. `sync_admin_from_env()` проверяет папки через `confirm_and_setup_user_storage()`, а не ставит `dirs_confirmed=1` вслепую.
- **Безопасные логи, мульти-ZIP и устойчивый воркер:** `read_log_tail()` читает лог с конца блоками по 64 КБ (лимит 2 МБ, флаг `truncated_scan`) и фильтрует до набора `n` строк. Поле `error` у заданий пользователя содержит только краткую причину без сырого вывода; `[DL_RAW]` маскирует секреты и доступен только админам. `_worker_loop()` перехватывает ошибки цикла, а `ensure_worker_started()` проверяет `is_alive()`. `GET /api/tidal/jobs` восстанавливает несколько активных/готовых ZIP после перезагрузки; тикет живёт ещё 120 с после старта скачивания, а перед `rmtree` проверяется принадлежность `ZIP_ROOT`.
- **Изоляция провайдеров и заметки:** `yadal.download_url` и `gamdl.download_url` качают в изолированный staging и переносят только свои файлы (без эвристики `mtime - 2s`). `yamdl` перемещает файлы атомарно через `os.link` (без 0-байтных заглушек). В `gamdl` режим `target_mode="music"` использует раскладку альбома (как в `yamdl`). `yamdl.start_device_auth` ждёт код до 5 с, далее клиент опрашивает `/status`. `start_pty_auth()` закрывает `fd` и чистит `tmp_dir` при `OSError`.
- **Ротация, нормализация, Weekly, префетч и бэкапы:**
  - `normalize_artist()` / `normalize_title()` сохраняют значимые слова (`Live`, `Mix`, `Version`), отрезая только явные суффиксы версии/feat.
  - Поиск в Weekly (`_artists_match_strict`) требует точного совпадения исполнителя или отдельного участника совместной записи (без ложных совпадений вроде `AB` в `ABBA`).
  - Повтор полной страницы `search3` на `offset > 0` выставляет `incomplete_scan=True`.
  - Коды выхода `daily_discovery.py --user`: `0=ok`, `2=error`, `3=lock_busy`, `4=partial_error`, `5=skipped_busy`, `6=no_tracks/empty_library` — корректно отображаются в `worker.py`.
  - `mb_prefetch.py` переносит `deferred_transient` в конец очереди за `rest` (пауза повторов ставится только при `not rest`) и учитывает `Retry-After` при `GLOBAL_503`.
  - `POST /api/settings/lang` проверяет код языка до нормализации (`fr` -> `HTTP 400`), использует `{code}` в `lang_updated`, а `install.sh --lang` синхронизирует `app_settings["ui_lang"]` в SQLite.
  - `install.sh` бэкапит и восстанавливает фактический `$DB_FILE` (`db.sqlite` + `db_file.path`, с очисткой `-wal`/`-shm`) и хранит `crontab.status` (`ok`/`empty`/`error`), чтобы при откате удалять `daily_discovery.py`, если в снимке его не было.
  - Исправлено горизонтальное переполнение темы `Metro Light` на экранах 390 px (`min-width: 0`, `overflow-x: clip`, адаптивные живые плитки).
