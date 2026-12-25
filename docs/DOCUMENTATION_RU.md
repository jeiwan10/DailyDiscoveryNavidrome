# Daily Discovery для Navidrome — Техническая документация и архитектура системы

> **🤖 Дисклеймер об архитектуре:** Проект изначально спроектирован при участии нейросетей и всесторонне проверен, защищён, доработан и протестирован инженерами на живых серверах Linux. Рекомендуется регулярно делать резервные копии (`--restore` с опциональным шифрованием AES-256-CBC по паролю встроен в `install.sh`).

> **⚖️ Предупреждение о правилах сервисов и DRM:**  
> Daily Discovery **НЕ является** средством обхода DRM, систем защиты авторских прав или нарушителем пользовательских соглашений. Это self-hosted оркестратор медиатеки Navidrome с опциональными адаптерами к внешним утилитам (`yadal`, `yamdl`, `gamdl` и плагину `yamdl_native`). В репозитории нет закрытых DRM-ключей (`.wvd`/`.prd`), защищённого контента и зашитых токенов. Использование сторонних клиентов **может нарушать** правила TIDAL, Яндекс.Музыки или Apple Music и приводить к ограничениям аккаунтов. **По возможности** используйте второстепенные аккаунты. Подробнее — в [SECURITY.md](../SECURITY.md).

---

## 1. Архитектурный обзор и взаимодействие компонентов

Daily Discovery связывает локальную библиотеку Subsonic/Navidrome, алгоритмы коллаборативной фильтрации (CF) ListenBrainz, метаданные MusicBrainz и модульные внешние загрузчики.

```mermaid
flowchart TB
    subgraph ClientLayer ["Клиентский и сетевой уровень"]
        Browser["Браузер (ПК / Смартфон)"]
        Proxy["Обратный прокси Nginx / SSL / Ограничение частоты"]
    end

    subgraph ServiceLayer ["Службы приложения (/opt/daily_discovery)"]
        FastAPI["Веб-портал FastAPI / web_panel.py :8765"]
        WorkerThread["Фоновый воркер задач / dd-worker"]
        WarmupThread["Поток прогрева ListenBrainz / dd-lb-warmup"]
        PrefetchUnit["Служба и таймер / discovery-mb-prefetch"]
        CronUnit["Таймер или Cron / daily_discovery.py --cron"]
    end

    subgraph StorageLayer ["Хранилище и изолированные среды"]
        SQLite[("База SQLite WAL / daily_discovery.db")]
        RAMFS["Изолированная среда RAM / /dev/shm (0700)"]
        MusicStorage["Каталог медиатеки / Sticky bit (1775)"]
    end

    subgraph ExternalServices ["Внешние интеграции"]
        Navidrome["Сервер Navidrome / REST API Subsonic"]
        ListenBrainz["API ListenBrainz / CF и submit-listens"]
        MusicBrainz["Веб-сервис MusicBrainz / WS2"]
        Nextcloud["Экземпляр Nextcloud / occ files:scan"]
        Downloaders["CLI-адаптеры / yadal, yamdl, gamdl, yamdl_native"]
    end

    Browser -->|"HTTPS / Строгий CSP"| Proxy
    Proxy -->|"HTTP (127.0.0.1:8765)"| FastAPI
    FastAPI -->|"SSO / Проверка токена"| Navidrome
    FastAPI -->|"Постановка задач / Состояние"| SQLite
    FastAPI -->|"Пробуждение воркера"| WorkerThread
    FastAPI -->|"Пробуждение прогрева"| WarmupThread
    
    WorkerThread -->|"Выборка задач"| SQLite
    WorkerThread -->|"Запуск ротации"| CronUnit
    CronUnit -->|"daily_discovery.py"| Navidrome
    CronUnit -->|"Связывание / Удаление файлов"| MusicStorage
    PrefetchUnit -->|"mb_prefetch.py (mb_prefetch.lock)"| ListenBrainz
    PrefetchUnit -->|"mb_prefetch.py"| MusicBrainz
    PrefetchUnit -->|"Запись метаданных"| SQLite
    
    WorkerThread -->|"Размеренная загрузка"| Downloaders
    Downloaders -->|"Расшифровка сессии"| RAMFS
    RAMFS -.->|"Шифрование HKDF-SHA256"| SQLite
    WorkerThread -->|"Запуск сканирования OCC"| Nextcloud
    WarmupThread -->|"Пакетный импорт прослушиваний"| ListenBrainz
```

---

## 2. Режимы работы (`full` и `downloaders_only`)

Платформа поддерживает два режима развёртывания, задаваемых переменной `APP_MODE` в `.env`:

| Возможность | Полный режим (`APP_MODE="full"`) | Автономный режим (`--downloaders-only`) |
|---|:---:|:---:|
| **Аутентификация** | Navidrome SSO (проверка JWT через Subsonic API) | Встроенная локальная авторизация (`scrypt` + SHA-256 сессии) |
| **Модель пользователей** | Многопользовательская (привязка к Navidrome) | **Модель одного администратора (Вариант 2)** |
| **Сборка плейлистов (`Daily Discovery 1..3`)** | ✅ Автоматическая с ротацией и очисткой | ➖ Отключена (`daily_discovery.py` завершается с кодом 0) |
| **Рекомендации ListenBrainz и Weekly** | ✅ Включены (`LB Weekly Exploration / Jams`) | ➖ Отключены |
| **Прогрев истории ListenBrainz** | ✅ Отдельный поток-демон и парсер плейлистов | ➖ Отключен |
| **Предзагрузка кэша MusicBrainz** | ✅ Настраиваемый цикл (1..168 ч) + таймер | ➖ Отключена (таймер остановлен) |
| **Прямая загрузка и многочастный ZIP** | ✅ Включены (`music`, `Various`, `Various Albums`, `zip`) | ✅ Включены |
| **Поиск по каталогам сервисов** | ✅ Включен (TIDAL, Яндекс.Музыка, Apple Music) | ✅ Включен |
| **Синхронизация с Nextcloud (`occ`)** | ✅ Включена (пути пользователей и пресеты) | ✅ Включена |
| **5 адаптивных тем оформления** | ✅ Включены | ✅ Включены |

### 2.1 Встроенная локальная авторизация (`local_auth.py` — Вариант 2)
В режиме `downloaders_only`:
- **Модель одного администратора:** Система работает как персональный комбайн для одного локального администратора. Регистрация дополнительных пользователей заблокирована, что исключает конфликты прав при последующей миграции на Navidrome SSO.
- **Хеширование паролей `scrypt`:** Пароли сохраняются исключительно в виде криптографических хешей `scrypt` (`N=32768, r=8, p=1, dklen=32`) со случайной 16-байтной солью. Устаревшие хеши (`N=16384`) автоматически обновляются при успешном входе.
- **256-битные сессии:** Сессионные токены генерируются криптографически стойким генератором (`secrets.token_urlsafe(32)`). В таблице `local_sessions` сохраняется **только SHA-256 хеш** токена.
- **Немедленный отзыв сессий:** Все активные сессии аннулируются при смене пароля, изменении роли или удалении учётной записи.
- **Защита последнего администратора:** Транзакционные проверки базы данных блокируют удаление или понижение роли единственного администратора.

### 2.2 Переход из автономного режима в полный Navidrome SSO (`--activate-navidrome`)
Для обновления автономной установки до полной интеграции с Navidrome:
```bash
sudo bash /opt/daily_discovery/install.sh --update --activate-navidrome
```
1. Запускается интерактивная проверка учётных данных и токена Subsonic в Navidrome.
2. Файл `.env` переключается на `APP_MODE="full"`.
3. Если имя локального администратора отличается от администратора Navidrome, функция `migrate_user_identity(old_user, new_user)` автоматически расшифровывает сессии загрузчиков (`yadal_session.enc`, `yamdl_token.enc`, `yamdl_proxy.enc`, `gamdl_auth.enc`) старым ключом `HKDF` и перешифровывает их новым ключом `HKDF`, сохраняя настроенные пути к папкам.
4. Выполняется `disable_local_auth()`: все локальные сессии отзываются, таблицы `local_auth` и `local_sessions` очищаются.
5. Активируется таймер `discovery-mb-prefetch.timer` и регистрируется расписание cron для `daily_discovery.py`.

---

## 3. Схема базы данных и описание таблиц

Все данные хранятся в `state/daily_discovery.db` (`PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON; PRAGMA busy_timeout=15000;`).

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
    lb_token_enc TEXT NOT NULL DEFAULT '',      -- Зашифровано Fernet (salt=username)
    nd_token_enc TEXT NOT NULL DEFAULT '',      -- Зашифрованный токен Subsonic
    nd_salt_enc TEXT NOT NULL DEFAULT '',       -- Зашифрованная соль Subsonic
    quota_gb REAL NOT NULL DEFAULT 5.0,         -- 0 = без ограничений
    provider_priority_json TEXT NOT NULL DEFAULT '["yadal","yamdl","gamdl"]',
    weekly_playlists_enabled INTEGER NOT NULL DEFAULT 1,
    ui_lang TEXT NOT NULL DEFAULT '',           -- 'en' | 'ru'
    ui_theme TEXT NOT NULL DEFAULT '',          -- 'retro' | 'light' | 'dark' | 'metro' | 'y2k'
    pl_total_tracks INTEGER,                    -- Персональный размер плейлиста (NULL = дефолт)
    pl_max_per_artist INTEGER,                  -- Персональный лимит на артиста (NULL = дефолт)
    pl_local_pct INTEGER,                       -- Персональная доля своей музыки % (NULL = дефолт)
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
    nc_occ_cmd TEXT NOT NULL DEFAULT '',        -- Устарело; игнорируется resolve_occ_cmd()
    nc_occ_profile TEXT NOT NULL DEFAULT '',    -- Ключ из app_settings["nc_occ_profiles"]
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
    playlist_id TEXT NOT NULL DEFAULT '',       -- Уникальный идентификатор плейлиста в Navidrome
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
    file_path TEXT NOT NULL UNIQUE,             -- Путь внутри discovery_dir
    target_path TEXT NOT NULL DEFAULT '',       -- Исходный путь в случае симлинка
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
    dev_id INTEGER NOT NULL DEFAULT 0,          -- st_dev для совместимости с хардлинками
    size_bytes INTEGER NOT NULL DEFAULT 0,
    updated_at REAL NOT NULL DEFAULT 0.0,
    username TEXT NOT NULL DEFAULT '',          -- Владелец файла
    music_root TEXT NOT NULL DEFAULT ''         -- Граница библиотеки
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
    job_id TEXT NOT NULL,                       -- Привязка к jobs_queue.job_id
    username TEXT NOT NULL,
    file_path TEXT NOT NULL,
    created_at REAL NOT NULL DEFAULT 0.0,
    UNIQUE(job_id, file_path)
);
CREATE INDEX idx_job_files_job ON job_files(job_id);
```

---

## 4. Ключевые рабочие процессы и логика

### 4.1 Сборка плейлистов и двухступенчатая защита
Скрипт `daily_discovery.py` по очереди обновляет плейлисты `Daily Discovery 1`, `Daily Discovery 2` и `Daily Discovery 3`.

```mermaid
sequenceDiagram
    autonumber
    participant D as daily_discovery.py
    participant DB as База SQLite
    participant ND as Navidrome (Subsonic API)
    participant FS as Локальная файловая система

    D->>DB: Проверка активности сервиса и подтверждения папок
    D->>ND: getNowPlaying (проверка играющих треков)
    D->>ND: search3 (постраничный обход discovery_dir)
    D->>FS: Обратная связь: лайки в Various, устаревшие — на удаление
    D->>FS: Контроль квоты (FIFO-очистка нелайкнутых треков с учётом hardlink)
    D->>DB: Чтение playlist_state (получение сохранённого playlist_id)
    D->>ND: getPlaylists (строгая фильтрация owner == username)
    Note over D,ND: Двухступенчатая защита: совпадение ID в базе И владельца
    alt Плейлист отсутствует или чужой
        D->>ND: createPlaylist(name)
        D->>ND: updatePlaylist(public=false)
        D->>DB: Сохранение playlist_id в playlist_state
    end
    D->>DB: resolve_effective_playlist_params(username)
    D->>ND: getRandomSongs (выборка треков из медиатеки)
    D->>ND: Синхронизация плейлистов Weekly Exploration и Jams
    D->>FS: Сборка треков: своя музыка + дедупликация (os.link / os.symlink) + загрузчики
    D->>ND: sync_playlist (пакетное обновление updatePlaylist)
    D->>DB: Обновление playlist_state и jobs_queue (progress_pct=100)
```

#### Двухступенчатая защита владения плейлистами
Во избежание случайной перезаписи чужих плейлистов с одинаковыми именами:
1. Запрашиваются плейлисты через `getPlaylists` и строго фильтруются по `owner.casefold() == nd_user.casefold()`. Если поле `owner` пустое, директива `SUBSONIC_ALLOW_EMPTY_OWNER=0` блокирует доступ по умолчанию.
2. Проверяется соответствие Subsonic ID значению `playlist_id`, зафиксированному в `playlist_state` для пары `(username, slot_name)`.
3. Если ID отсутствует или плейлист принадлежит другому пользователю, создаётся новый приватный плейлист (`createPlaylist`, затем `updatePlaylist(public=false)`), а его ID записывается в `playlist_state`.

#### Неразрушающее ограничение параметров сборки
Параметры плейлистов вычисляются динамически:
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
- При изменении лимитов администратором персональные настройки пользователей в базе не перезаписываются — эффективные ограничения пересчитываются на лету.
- Если `rec_count == 0` (100% своей музыки), внешние рекомендации и загрузчики не вызываются.
- В интерфейсе шкала слайдера масштабируется: точка `0` соответствует минимальному серверному порогу (`limits["min_local_pct"]`), точка `50` — `50/50`, точка `100` — `100%` локальной музыки.

### 4.2 Конечный автомат предзагрузки MusicBrainz (`mb_prefetch.py`)

Модуль `mb_prefetch.py` кэширует метаданные треков и коды ISRC из веб-сервиса MusicBrainz WS2. Он использует отдельный lock-файл (`state/mb_prefetch.lock`), независимый от блокировки ротации плейлистов.

```mermaid
stateDiagram-v2
    [*] --> IdleTick: Тик таймера systemd (каждые 20 мин)
    IdleTick --> CheckLock: Проверка flock mb_prefetch.lock
    CheckLock --> ExitLocked: Блокировка занята активным процессом
    CheckLock --> CheckMode: Блокировка успешно захвачена
    
    CheckMode --> ExitStandalone: APP_MODE == downloaders_only
    CheckMode --> EvaluateBackoff: APP_MODE == full
    
    EvaluateBackoff --> WaitRetryQueue: Активна пауза повторов MusicBrainz
    EvaluateBackoff --> EvaluateInterval: Очередь повторов пуста
    
    EvaluateInterval --> IntervalActive: Интервал ещё не истёк
    EvaluateInterval --> StartRun: Интервал истёк ИЛИ requested == 1 ИЛИ --force
    
    StartRun --> FetchListenBrainz: Запрос рекомендаций CF для всех пользователей
    FetchListenBrainz --> HandleUserErrors: Ошибки пользователя (400-404) Лог WARN
    FetchListenBrainz --> HandleTransientErrors: Сетевая ошибка или 429 Экспоненциальная пауза
    
    FetchListenBrainz --> QueryMusicBrainz: Запрос отсутствующих MBID пакетами
    QueryMusicBrainz --> Hit503: Получен HTTP 503 (глобальный лимит)
    Hit503 --> RecordBackoff: Запись в retry_queue и увеличение серии ошибок
    
    QueryMusicBrainz --> SaveEntries: Запись успешных данных в mb_cache
    SaveEntries --> CheckFullSuccess: Все MBID обработаны без сетевых сбоев?
    
    CheckFullSuccess --> ResetCycle: Да (last_success_at = now)
    CheckFullSuccess --> KeepPending: Нет (есть отложенные треки или ошибки)
    
    ResetCycle --> [*]
    KeepPending --> [*]
    WaitRetryQueue --> [*]
    IntervalActive --> [*]
```

- **Интервал:** По умолчанию составляет 12 часов (`MB_PREFETCH_INTERVAL_HOURS`), настраивается от 1 до 168 часов через `POST /api/admin/prefetch`.
- **Условие отсчёта:** 12-часовой отсчёт начинается **только тогда**, когда все пакеты, оставшиеся записи и временные сбои полностью разрешены для всех пользователей без ошибок `GLOBAL_503` и сбоев сети.
- **Первый запуск:** При активации рекомендаций пользователем выставляется флаг `mb_prefetch_requested = "1"`, инициирующий немедленный прогрев с соблюдением действующих пауз.
- **Принудительный запуск:** Администратор может запустить немедленный прогрев кнопкой в панели управления или командой `POST /api/admin/prefetch/run` (`mb_prefetch.py --force`).

### 4.3 Размеренное скачивание (`yamdl` и `gamdl`)
Для предотвращения блокировок по частоте запросов (HTTP 429) при скачивании больших плейлистов:
- **По-трековая загрузка Яндекс.Музыки:** При передаче ссылки на плейлист или альбом `yamdl.py` запрашивает список треков через `yandex-music-api` и загружает каждый трек отдельно бинарником с флагом `--timeout`, рандомизированными паузами (`YAMDL_DELAY_MIN_SEC` — `YAMDL_DELAY_MAX_SEC`, по умолчанию 2.5–7.0 с) и паузами между пачками (`YAMDL_BATCH_SIZE`, по умолчанию 15 треков).
- **Архитектура плагина `yamdl_native.py`:** При наличии файла `plugins/yamdl-native/yamdl_native.py` (`YAMDL_BACKEND="auto"` или `"native"`) треки загружаются напрямую в память процесса через `yandex-music-api` (включая расшифровку потоков `encraw` и простановку тегов через ffmpeg) без передачи `--token` в `/proc/<pid>/cmdline`. В случае ошибки плагина происходит прозрачный откат на вызов CLI-утилиты. Поддерживается параметр `lossless_policy` (`ask` | `skip` | `lossy`): для плейлистов перед стартом можно выбрать пропуск треков без lossless или скачивание в максимальном доступном качестве (lossless или lossy); в режиме `ask` при отсутствии lossless на 1-м треке задача переходит в статус `awaiting_lossy_confirm` до подтверждения через `POST /api/jobs/{job_id}/confirm-lossy` или отмены. Поддерживаются ссылки `/users/<owner>/playlists/<kind>` и `/playlists/<uuid>`.
- **Загрузка Apple Music:** Команды `gamdl` rip принудительно ограничиваются параметром `--concurrent-downloads 1` с рандомизированными паузами между треками (`GAMDL_DELAY_MIN_SEC` — `GAMDL_DELAY_MAX_SEC`, по умолчанию 2.0–6.0 с).
- **Безопасная отмена задач:**
  - Активную задачу можно остановить через `POST /api/jobs/{job_id}/cancel`.
  - Процессы получают сигнал `SIGTERM` (поддерживается двухступенчатая отмена `yamdl`), затем через 2.5 с — `SIGKILL`.
  - Временные каталоги (`.yamdl_stage_*`, `.gamdl_stage_*`, `.yadal_stage_*`) удаляются немедленно.
  - Если передан параметр `delete_files=1`, уже финализированные треки задачи, зафиксированные в таблице `job_files`, удаляются с диска.

### 4.4 Многочастные ZIP-архивы и потоковая отдача
Если в форме загрузки выбрано `Назначение: Скачать ZIP`:
- **Разбиение на части:** Если размер файлов превышает `ZIP_PART_MAX_MB` (по умолчанию 1800 МБ), создаётся последовательность архивов (`part1_of_3.zip`, `part2_of_3.zip` и т.д.) в режиме `ZIP_STORED` (без сжатия) для экономии ресурсов процессора.
- **Авторизация через cookie (L-13):** Перед скачиванием клиент запрашивает авторизацию через `POST /api/tidal/zip/{job_id}/prepare-cookie?part={n}`. Сервер устанавливает защищённую временную cookie `HttpOnly; SameSite=Strict`, исключая передачу секретных токенов в URL и логах Nginx.
- **Потоковая передача и автоудаление:** Эндпоинт `GET /api/tidal/zip/{job_id}?part={n}` отдаёт архив блоками по 1 МБ через `StreamingResponse`. При полной передаче (`sent == file_size`) запускается таймер льготного периода на 120 секунд, после чего файл удаляется с диска. Пользователь также может удалить архив вручную кнопкой `Удалить архив` (`DELETE /api/tidal/zip/{job_id}?part={n}`).

---

## 5. Архитектура безопасности и модель угроз

```
[ Мастер-ключ: state/.master.key (0600) ]
                   │
                   ▼ (HKDF-SHA256, salt=username)
[ Индивидуальный ключ Fernet пользователя ]
                   │
                   ├──► state/users/u_<хэш>/yadal_session.enc (0600)
                   ├──► state/users/u_<хэш>/yamdl_token.enc   (0600)
                   ├──► state/users/u_<хэш>/yamdl_proxy.enc   (0600)
                   └──► state/users/u_<хэш>/gamdl_auth.enc    (0600)
```

### 5.1 Эшелонированная защита системы
- **Строгий Content-Security-Policy (CSP):** `default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'`.
- **Защитный pre-body ASGI Middleware:** Запросы более 20 МБ отсекаются с кодом `HTTP 413`, а авторизация и токены сопряжения проверяются *до* того, как тело запроса начнёт парситься и сохраняться во временные файлы.
- **Коллизионно-стойкие каталоги пользователей:** Пути формируются по алгоритму `u_<sha256(username)[:24]>` с проверкой маркера `.owner`, что исключает конфликты имён в разных кодировках и регистрах.
- **Очистка переменных окружения процессов:** Функция `build_sanitized_subprocess_env()` удаляет секреты (`ND_TOKEN`, `ND_SALT`, `LISTENBRAINZ_TOKEN`, мастер-ключи) перед вызовом внешних утилит.
- **Работа с сессиями в RAM (`/dev/shm`):** Файлы сессий расшифровываются исключительно во временные папки в `/dev/shm` (режим `0700`) под защитой `flock` и удаляются в обязательном блоке `finally`.
- **Шифрование прокси Яндекс.Музыки:** Персональные прокси шифруются в `yamdl_proxy.enc` и передаются через переменную окружения `YAMDL_PROXY`, а не через аргументы командной строки.
- **Шифрование бэкапов:** Полные архивы (включая `.master.key` и `.env`) поддерживают шифрование OpenSSL AES-256-CBC (`-pbkdf2 -iter 200000 -salt`) с запросом пароля в консоли.
- **Песочница systemd:** Службы `discovery-web.service` и `discovery-mb-prefetch.service` защищены директивами `ProtectSystem=strict`, `ProtectHome=true`, `PrivateTmp=true`, `PrivateDevices=true`, `ProtectKernelTunables=true`, `ProtectKernelModules=true`, `ProtectControlGroups=true`, `RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX`, `LockPersonality=true`, `CapabilityBoundingSet=` и `UMask=0027`.

---

## 6. Полный справочник переменных окружения (`.env`)

| Переменная | По умолчанию | Описание и требования безопасности |
|---|---|---|
| `APP_MODE` | `full` | `full` (Navidrome SSO + плейлисты + ротация) или `downloaders_only` (автономный режим). |
| `SVC_USER` | `navidrome` | Системный пользователь службы без привилегий root. |
| `LOCAL_SESSION_TTL_HOURS` | `168` | Время жизни сессии (в часах) в автономном режиме. |
| `LOCAL_SCRYPT_N` | `32768` | Параметр сложности $N$ алгоритма `scrypt` ($16384 \le N \le 262144$). |
| `UI_LANG` | `en` | Язык интерфейса и логов по умолчанию (`en` или `ru`). |
| `LANG` / `LC_ALL` | `C.UTF-8` | Системная локаль (`ru_RU.UTF-8` при выборе русского языка). |
| `STATE_DIR` | `/opt/daily_discovery/state` | Папка базы данных SQLite, временных файлов задач и сессий. |
| `DB_FILE` | `$STATE_DIR/daily_discovery.db` | Путь к файлу базы данных SQLite. |
| `DD_MASTER_KEY_FILE` | `$STATE_DIR/.master.key` | Путь к 32-байтному мастер-ключу шифрования Fernet (`0600`). |
| `DD_REQUIRE_SHM` | `0` | При значении `1` запрещает откат на диск при недоступности `/dev/shm`. |
| `LOGS_DIR` | `/opt/daily_discovery/logs` | Каталог с файлами логов приложения. |
| `LOG_FILE` | `$LOGS_DIR/daily_discovery.log` | Основной файл логов приложения и вывода загрузчиков. |
| `LOG_FORMAT` | `text` | Формат логов: `text` (текстовый) или `json` (структурированный JSON). |
| `STATE_LOCK` | `$STATE_DIR/daily_discovery.lock` | Блокировка `flock` для ротации плейлистов. |
| `MB_PREFETCH_LOCK` | `$STATE_DIR/mb_prefetch.lock` | Отдельная блокировка `flock` для предзагрузки MusicBrainz. |
| `NAVIDROME_URL` | `http://127.0.0.1:4533` | Внутренний сетевой адрес сервера Navidrome. |
| `NAVIDROME_DB_PATH` | `""` | Путь к `navidrome.db` на хосте (открывается строго в режиме `?mode=ro`). |
| `NAVIDROME_PUBLIC_URL` | `""` | Внешний URL для ярлыка Navidrome на рабочем столе. |
| `ND_USER` / `ND_TOKEN` / `ND_SALT` | `admin` / `""` / `""` | Системные данные Subsonic для запуска сканирования (хранятся в SQLite `app_settings`). |
| `SUBSONIC_ALLOW_EMPTY_OWNER`| `0` | При `0` запрещает изменение плейлистов без указания владельца. |
| `NOW_PLAYING_MAX_MINUTES` | `15` | Интервал активности трека для защиты от ротации играющей музыки. |
| `SCAN_WAIT_SEC` | `10` | Пауза (в секундах) после вызова сканирования библиотеки Navidrome. |
| `SSO_AUTO_ALLOW` | `0` | При `1` автоматически разрешает вход всем пользователям Navidrome. |
| `DEFAULT_USER_QUOTA_GB` | `5.0` | Квота на папку рекомендаций для новых пользователей (`0` = без ограничений). |
| `TOTAL_TRACKS` | `150` | Базовое количество треков в плейлистах рекомендаций. |
| `MAX_PER_ARTIST` | `3` | Базовое ограничение треков одного исполнителя (`0` = без ограничений). |
| `RETENTION_DAYS` | `30` | Срок хранения нелайкнутых треков в `DailyDiscovery` до удаления. |
| `DEDUP_CROSS_USER` | `0` | При `0` разрешает дедупликацию только в рамках папки пользователя. |
| `CRON_SLEEP_MAX_SEC` | `129600` | Максимальная рандомизированная задержка (до 36 ч) перед недельным cron. |
| `LISTENBRAINZ_USER` | `""` | Имя пользователя ListenBrainz администратора. |
| `LISTENBRAINZ_TOKEN` | `""` | Токен ListenBrainz администратора. |
| `LISTENBRAINZ_LIMIT` | `150` | Количество треков, запрашиваемых у ListenBrainz за один раз. |
| `SITE_URL` | `https://example.com` | Публичный адрес сайта для заголовка User-Agent. |
| `MB_USER_AGENT` | `DailyDiscoveryYadal/1.0 (...)` | Заголовок User-Agent для соблюдения правил MusicBrainz API. |
| `MB_PREFETCH_INTERVAL_HOURS`| `12` | Период полного цикла прогрева MusicBrainz в часах (`1..168`). |
| `MB_PREFETCH_BATCH_SIZE` | `25` | Количество треков, обрабатываемых за один прогон префетчера. |
| `MB_PREFETCH_SLEEP_SEC` | `1.6` | Пауза между запросами к API MusicBrainz. |
| `MB_RETRY_DELAY_MINUTES` | `15` | Базовое время ожидания после ошибки 503 от MusicBrainz. |
| `WEB_PORT` | `8765` | Локальный TCP-порт демона FastAPI/Uvicorn. |
| `YADAL_TMP_DIR` | `""` | Временный каталог для сборки ZIP (по умолчанию `$STATE_DIR/dailydiscoveryjobs`). |
| `MAX_QUEUE_TOTAL` | `50` | Максимальное количество активных и ожидающих задач в очереди. |
| `MAX_QUEUE_PER_USER` | `10` | Лимит одновременных задач для одного пользователя. |
| `JOBS_RETENTION_HOURS` | `168` | Время хранения завершённых задач в базе данных (в часах). |
| `JOBS_MAX_HISTORY` | `500` | Максимальное количество строк истории задач. |
| `ZIP_PART_MAX_MB` | `1800` | Максимальный размер части ZIP-архива в мегабайтах. |
| `YADAL_BIN` | `/usr/local/bin/yadal` | Путь к бинарнику `yadal`. |
| `YADAL_QUALITY` | `hi-res` | Целевое качество аудио для TIDAL (`hi-res`, `lossless`, `high`, `low`). |
| `TIDAL_COUNTRY` | `US` | Региональный код витрины по умолчанию для TIDAL. |
| `TIDAL_TOKEN` | `""` | Опциональный токен поиска TIDAL (по умолчанию пустой). |
| `YADAL_TIMEOUT_SEC` | `120` | Таймаут скачивания одного трека через `yadal`. |
| `YADAL_URL_TIMEOUT_SEC` | `1800` | Таймаут загрузки альбома или плейлиста через `yadal`. |
| `YAMDL_BIN` | `/usr/local/bin/yamdl` | Путь к бинарнику `yamdl`. |
| `YAMDL_BACKEND` | `auto` | Бэкенд Яндекс.Музыки: `auto` (плагин с автооткатом на CLI), `native` или `cli`. |
| `YAMDL_NATIVE_PLUGIN` | `/opt/daily_discovery/plugins/yamdl-native/yamdl_native.py` | Путь к плагину нативной загрузки в памяти. |
| `YAMDL_TRACK_TIMEOUT_SEC` | `120` | Таймаут загрузки одного трека в размеренном режиме `yamdl`. |
| `YAMDL_URL_TIMEOUT_SEC` | `900` | Таймаут прямого вызова CLI `yamdl`. |
| `YAMDL_DELAY_MIN_SEC` / `MAX_SEC` | `2.5` / `7.0` | Рандомизированная пауза между треками Яндекс.Музыки. |
| `YAMDL_BATCH_SIZE` | `15` | Количество треков между длинными паузами Яндекс.Музыки. |
| `YAMDL_BATCH_PAUSE_MIN_SEC` / `MAX_SEC` | `25.0` / `55.0` | Длительность паузы между пачками треков Яндекс.Музыки. |
| `YAMDL_FORMAT` | `flac` | Целевой формат файлов Яндекс.Музыки (`flac` или `mp3`). |
| `YAMDL_PROXY` | `""` | Системный прокси HTTP/HTTPS/SOCKS5 для Яндекс.Музыки. |
| `GAMDL_BIN` | `.../venv/bin/gamdl` | Путь к утилите `gamdl`. |
| `GAMDL_ENABLED` | `0` | Флаг доступности модуля Apple Music. |
| `GAMDL_CONCURRENT_DOWNLOADS` | `1` | Лимит параллельных потоков `gamdl` для защиты от троттлинга. |
| `GAMDL_URL_TIMEOUT_SEC` | `1800` | Таймаут пакетного скачивания через `gamdl`. |
| `GAMDL_DELAY_MIN_SEC` / `MAX_SEC` | `2.0` / `6.0` | Рандомизированная пауза между треками Apple Music. |
| `GAMDL_CODEC_PRIORITY` | `alac,aac` | Приоритет кодеков аудиопотока Apple Music. |
| `GAMDL_DRM_FALLBACK` | `auto` | Режим работы DRM (`auto`, `widevine`, `playready`). |
| `GAMDL_STOREFRONT` | `""` | Регион каталога Apple Music (по умолчанию совпадает с `TIDAL_COUNTRY`). |
| `PROVIDER_PRIORITY` | `yadal,yamdl,gamdl` | Приоритет выбора сервисов (настраивается 3 выпадающими списками в веб-панели; при отключении всех слотов загрузка отключается). |
| `MAX_DOWNLOADS_PER_RUN` | `20` | Лимит скачиваемых новых треков за одну ротацию. |
| `YADAL_MAX_FAILURES` | `3` | Порог ошибок подряд для отключения загрузок до конца ротации. |
| `MUSIC_ROOT` | `/srv/music` | Корневой каталог основной музыкальной библиотеки. |
| `DISCOVERY_DIR` | `/srv/music/DailyDiscovery`| Каталог для ротируемых треков рекомендаций. |
| `VARIOUS_DIR` | `/srv/music/Various` | Каталог для постоянного хранения лайкнутых треков. |
| `VARIOUS_ALBUMS_DIR` | `/srv/music/Various Albums`| Каталог для скачиваемых альбомов. |
| `NEXTCLOUD_ENABLED` | `0` | Включение вызова `occ files:scan`. |
| `NEXTCLOUD_OCC_CMD` | `""` | Шаблон команды для запуска утилиты `occ` Nextcloud. |
| `NEXTCLOUD_PUBLIC_URL` | `""` | Внешний URL для ярлыка Nextcloud на рабочем столе. |

---

## 7. Полный справочник REST API

Все запросы, требующие авторизации, должны содержать токен в заголовке `X-ND-Token` или `Authorization: Bearer <токен>`.

### 7.1 Аутентификация и системные настройки
| Эндпоинт | Метод | Доступ | Описание |
|---|---|---|---|
| `/` | `GET` | Публичный | Отдаёт страницу `index.html`. |
| `/static/{file_path}` | `GET` | Публичный | Статические файлы (`styles.css`, `app.js`, `favicon.svg`, `footer_link.js`). |
| `/api/auth/login` | `POST` | Публичный | Вход по форме (`username`, `password`). Защищён rate-limit. |
| `/api/auth/logout` | `POST` | Авторизован | Отзыв токена локальной сессии (автономный режим). |
| `/api/auth/me` | `GET` | Авторизован | Возвращает `{ok, username, is_admin, app_mode, app_version, must_change}`. |
| `/api/auth/change-password` | `POST` | Пользователь | Смена пароля локального аккаунта с отзывом остальных сессий. |
| `/api/config` | `GET` | Авторизован | Конфигурация системы, диск, квоты, статус провайдеров и лимиты плейлистов. |
| `/api/settings/lang` | `POST` | Авторизован | Переключение языка интерфейса (`en` или `ru`). |
| `/api/settings/theme` | `POST` | Авторизован | Переключение темы оформления (`retro`, `light`, `dark`, `metro`, `y2k`). |
| `/api/navidrome/reauth` | `POST` | Пользователь | Обновление токена и соли Subsonic API по введённому паролю. |
| `/api/docs/readme` | `GET` | Авторизован | Отдаёт языковой раздел `README.md` для встроенного окна справки. |

### 7.2 Управление плейлистами и параметры
| Эндпоинт | Метод | Доступ | Описание |
|---|---|---|---|
| `/api/user/playlist-settings` | `POST` | Пользователь | Сохранение настроек (`total_tracks`, `max_per_artist`, `local_pct`). |
| `/api/admin/playlist-limits` | `POST` | Админ | Установка глобальных лимитов сервера (`max_total`, `max_per_artist`, `max_rec_pct`). |
| `/api/user/profile` | `POST` | Авторизован | Сохранение имени и токена ListenBrainz, приоритета загрузчиков. |
| `/api/user/activate` | `POST` | Пользователь | Подготовка каталогов (`1775`), проверка прав и включение рекомендаций. |
| `/api/user/deactivate` | `POST` | Пользователь | Остановка фоновой ротации без удаления файлов с диска. |
| `/api/rebuild` | `POST` | Пользователь | Запуск ротации (`init=0\|1`, `dry_run=0\|1`, `no_download=0\|1`). |
| `/api/weekly/sync` | `POST` | Пользователь | Принудительная сборка только `LB Weekly Exploration` и `Jams` (`--weekly-only`, `no_download=0\|1`). |
| `/api/admin/playlist-schedule` | `POST` | Админ | Настройка расписания автосборки (`auto_enabled`, `interval_days` 1..30, `jitter_hours` 0..48). |

### 7.3 Поиск, загрузка и многочастные ZIP-архивы
| Эндпоинт | Метод | Доступ | Описание |
|---|---|---|---|
| `/api/providers/{provider}/search` | `GET` | Авторизован | Поиск в каталоге (`yadal`, `yamdl`, `gamdl`) по трекам или альбомам. |
| `/api/tidal/download` | `POST` | Авторизован | Постановка загрузки в очередь (`url`, `target`, `provider`, `folder_name`, `lossless_policy`). |
| `/api/jobs/{job_id}/confirm-lossy` | `POST` | Авторизован | Переводит задачу из `awaiting_lossy_confirm` обратно в очередь с `allow_lossy=True`. |
| `/api/tidal/jobs` | `GET` | Авторизован | Список недавних задач скачивания текущего пользователя. |
| `/api/tidal/status/{job_id}` | `GET` | Авторизован | Статус задачи и получение метаданных готового архива. |
| `/api/tidal/zip/{job_id}/prepare-cookie` | `POST` | Авторизован | Установка защищённой cookie `HttpOnly; SameSite=Strict` для скачивания части `part`. |
| `/api/tidal/zip/{job_id}` | `GET` | Cookie / Тикет | Потоковая отдача части ZIP блоками по 1 МБ (`StreamingResponse`). |
| `/api/tidal/zip/{job_id}` | `DELETE` | Авторизован | Немедленное удаление завершённых частей ZIP-архива с диска. |
| `/api/jobs/{job_id}/files/delete` | `POST` | Авторизован | Удаление с диска треков, скачанных конкретной задачей. |

### 7.4 Авторизация провайдеров и персональный прокси
| Эндпоинт | Метод | Доступ | Описание |
|---|---|---|---|
| `/api/providers/yadal/auth/{start,input,status}` | `POST/GET`| Авторизован | Управление терминальной сессией PKCE OAuth для TIDAL. |
| `/api/providers/yamdl/auth/{start,status}` | `POST/GET`| Авторизован | Запуск и проверка статуса авторизации Яндекс.Музыки через код устройства. |
| `/api/providers/yamdl/proxy` | `GET` | Авторизован | Получение статуса и маскированного адреса прокси Яндекс.Музыки. |
| `/api/providers/yamdl/proxy` | `POST` | Авторизован | Сохранение и шифрование HTTP/SOCKS5 прокси в `yamdl_proxy.enc`. |
| `/api/providers/gamdl/auth/session/{start,submit,cancel,status}` | `POST/GET`| Авторизован | Прямой вход в Apple Music через API в RAM (Вариант B: форма с 2FA). |
| `/api/providers/gamdl/auth/pair/start` | `POST` | Авторизован | Создание одноразового токена сопряжения для локального входа (Вариант A). |
| `/api/providers/gamdl/auth/import` | `POST` | Токен / Сессия | Проверка и сохранение файла `apple-auth.json` (до 16 МБ). |
| `/api/providers/gamdl/auth/verify` | `POST` | Авторизован | Проверка валидности сессии Apple Music и наличия активной подписки. |
| `/api/providers/gamdl/auth/{start,input,status}` | `POST/GET`| Авторизован | Устаревший PTY-вход для Apple Music (deprecated). |

### 7.5 Прогрев ListenBrainz и кэш MusicBrainz
| Эндпоинт | Метод | Доступ | Описание |
|---|---|---|---|
| `/api/lb/warmup/start` | `POST` | Пользователь | Запуск прогрева из текстового списка треков. |
| `/api/lb/warmup/upload` | `POST` | Пользователь | Запуск прогрева из файла плейлиста (`.m3u`, `.m3u8`, `.txt`, `.csv`, `.json`). |
| `/api/lb/warmup/favorites/{source}` | `GET` | Пользователь | Предпросмотр лайков из `navidrome`, `yadal` или `yamdl`. |
| `/api/lb/warmup/favorites/{source}/start` | `POST` | Пользователь | Прямой запуск прогрева по списку лайков. |
| `/api/lb/warmup/jobs` | `GET` | Пользователь | Список задач прогрева и детальная статистика обработки. |
| `/api/lb/warmup/jobs/{job_id}/cancel` | `POST` | Пользователь | Остановка выполняющейся задачи прогрева. |
| `/api/admin/prefetch` | `POST` | Админ | Настройка периода прогрева `mb_prefetch_interval_hours` (`1..168`). |
| `/api/admin/prefetch/run` | `POST` | Админ | Немедленный фоновый запуск прогрева MusicBrainz (`--force`). |

### 7.6 Диагностика и мониторинг очередей
| Эндпоинт | Метод | Доступ | Описание |
|---|---|---|---|
| `/api/jobs` | `GET` | Авторизован | Единый список всех задач (`discovery_run`, `provider_download`, `nextcloud_scan`, `lb_warmup`). |
| `/api/jobs/{job_id}/cancel` | `POST` | Авторизован | Отмена задачи в очереди или активного скачивания (`delete_files=0\|1`). |
| `/api/logs` | `GET` | Авторизован | Просмотр логов с фильтрацией (для пользователей чужие логи маскируются). |
| `/api/nextcloud/scan` | `POST` | Авторизован | Запуск асинхронного сканирования Nextcloud `occ files:scan`. |
| `/api/admin/overview` | `GET` | Админ | Полная сводка: пользователи, задачи, диск, префетчер, пресеты OCC. |
| `/api/admin/user` | `POST` | Админ | Управление правами, квотами, путями и лимитами пользователей. |
| `/api/admin/local-users` | `GET/POST`| Админ | Управление локальным администратором в автономном режиме (Вариант 2). |
| `/api/admin/local-users/{target}` | `DELETE` | Админ | Удаление учётной записи локального администратора (`purge_data=0\|1`). |
| `/api/debug/toggle` | `POST` | Админ | Переключение подробного режима логирования DEBUG. |
| `/api/debug/diagnostics` | `GET` | Админ | Комплексная диагностика окружения (`Python`, `systemd`, `git`, блокировки). |

---

## 8. Архитектура фронтенда и система тем

### 8.1 Отказ от inline-скриптов и строгий CSP
В исходном коде страниц отсутствуют inline-атрибуты событий (`onclick`, `onchange`, `onsubmit` и др.). Обработка действий реализована централизованно в `static/app.js` через делегирование событий DOM:
- Атрибуты `data-action="..."` вызывают функции кнопок (`rebuild`, `scan`, `logout`, `open-docs` и др.).
- Атрибуты `data-tab="..."` переключают вкладки панели управления.
- Атрибуты `data-change="..."` обрабатывают изменение селектов и чекбоксов.
- Атрибуты `data-win-focus="..."` управляют активностью окон в теме Retro XP.

### 8.2 Всплывающие подсказки (?) и просмотрщик справки
- **Глобальный поповер подсказок (`#dd-help-popover`):** Единственный плавающий блок, прикреплённый к `<body>`, отображает подсказки при наведении курсора на десктопе или нажатии на смартфоне. Координаты вычисляются через `getBoundingClientRect()` с автоматической подгонкой в границы экрана.
- **Встроенное окно инструкции (`#docs-modal`):** При нажатии на ярлык **Инструкция** загружается текст `/api/docs/readme?lang={текущий_язык}` и безопасно отрисовывается исключительно через DOM API (`createElement`, `textContent`, `appendChild`) без использования `innerHTML`. Окно адаптировано под все 5 тем оформления.

---

## 9. Консольные команды обслуживания и цепочка релизов

### 9.1 Команды установщика (`install.sh`)
```bash
# Проверка служб systemd, таймера, cron, базы данных, бинарников и порта
sudo bash install.sh --check

# Симуляция ротации без записи и удаления файлов
sudo bash install.sh --dry-run

# Обновление до свежей версии GitHub с запросом пароля шифрования бэкапа
sudo bash install.sh --update

# Переход из автономного режима в полный режим с Navidrome SSO
sudo bash install.sh --update --activate-navidrome

# Сброс пароля локального администратора в автономном режиме
sudo bash install.sh --reset-admin-password

# Повторная интерактивная авторизация TIDAL PKCE в консоли
sudo bash install.sh --reniew-session

# Переключение языка интерфейса и логов
sudo bash install.sh --lang ru

# Полное удаление приложения и служб (музыка и бэкапы сохраняются)
sudo bash install.sh --remove
```

### 9.2 Безопасность сборки и контроль целостности
- **Проверка контрольных сумм (`SHA256SUMS`):** Утилиты `yadal`, `yamdl` и плагин `yamdl_native` проверяются по официальным файлам `SHA256SUMS` перед установкой на сервер.
- **Фиксация ревизий Cargo:** Сборка `yadal` из исходников по умолчанию использует проверенный коммит `$YADAL_PINNED_REV` (`683d16b6bd88...`) с возможностью интерактивного выбора тега или SHA.
- **Регулярный аудит зависимостей:** GitHub Actions еженедельно запускает автоматическую проверку `pip-audit -r requirements.txt` для выявления и устранения уязвимостей в библиотеках.


---

## 10. Актуализация архитектуры безопасности, квот и `yamdl_native` v1.3.1

- **Нативный плагин Яндекс.Музыки (`yamdl_native` v1.3.1):** Полностью интегрирован как в `download_track` (регулярные плейлисты), так и в `download_url` (ручные загрузки из веб-панели). `YamdlProvider.is_available()` учитывает готовность плагина даже без установленного CLI `yamdl`. Для проверки потока строго обязателен `ffprobe` (`probe_ready=True`) как для lossless, так и для lossy. Вызовы `ffprobe`/`ffmpeg` работают с очищенным `env`, ограниченным буфером вывода и прерываются по `cancel_event`. Токены и расшифровка `encraw` выполняются в RAM, а временные медиафайлы (`.yn_stage_*`) размещаются на диске в `outdir`.
- **Персональная политика lossy (`users.yamdl_lossy_policy`):**
  - `auto` (по умолчанию): при автосборке по таймеру качает как получится (lossless или макс. lossy) без вопросов; при ручной загрузке в UI спрашивает **1 раз** на первом встретившемся треке без lossless (на любом индексе) с продолжением по `resume_from_idx`.
  - `yes`: никогда не спрашивает; при отсутствии lossless докачивает макс. доступный lossy и по таймеру, и вручную.
  - `no`: никогда не спрашивает; строго пропускает треки без lossless.
  - Эндпоинт: `POST /api/providers/yamdl/lossy-policy` (`policy=auto|yes|no`).
- **Серверные квоты и лимиты ZIP (панель администратора):** Хранятся в SQLite (`POST /api/admin/zip-limits`, отображаются в `GET /api/admin/overview`): `zip_part_max_mb` (`1800`), `zip_max_job_mb` (`5000`, для ZIP-задач), `zip_max_files_per_job` (`500`, для ZIP-задач), `zip_total_budget_mb` (`10240`, бюджет ZIP), `zip_min_free_mb` (`1024`, резерв диска для ZIP и прямых загрузок). Контролируются до старта, watchdog-потоком раз в 1 с и перед каждым файлом при упаковке `ZIP_STORED`. Также проверка `ffprobe` + 0.25с декодирования `ffmpeg -xerror` применяется во всех провайдерах (`yadal`, `gamdl`, `yamdl`, `yamdl_native`), а `ffmpeg`/`ffprobe` устанавливается автоматически при первичной установке и обновлении.
- **Изменения схемы БД:**
  - `users`: `user_id` (неизменяемый UUIDv4), `auth_version`, `yamdl_lossy_policy` (`'auto'`).
  - `local_auth`: `auth_version` (защита от гонки логина при сбросе пароля; явный `maxmem` для `hashlib.scrypt`).
  - `jobs_queue`: `cancel_requested` (персистентный флаг отмены, проверяемый между стадиями и при упаковке ZIP).
  - `job_files`: `dev_id`, `inode`, `size_bytes`, `mtime_ns`, `sha256_prefix` (сверка с `O_NOFOLLOW` перед удалением; сиротские записи очищаются в `cleanup_old_jobs()`).
  - `revoked_tokens`: SHA-256 хэши отозванных Navidrome JWT до `exp`.
  - `playlist_schedule_batches`: устойчивое состояние батча планировщика при переполнении очереди.
- **Изоляция и квоты файлов:** `gamdl` всегда использует приватный staging `.gamdl_stage_*` во всех режимах. Логическая квота `discovery_dir` уменьшается при удалении последней управляемой ссылки на inode в этой области (внешние хардлинки не вызывают лишнего удаления).
- **Новые переменные `.env`:** `DD_MAINT_LOCK`, `ZIP_MAX_JOB_MB`, `ZIP_MAX_FILES_PER_JOB`, `ZIP_TOTAL_BUDGET_MB`, `ZIP_MIN_FREE_MB`, `ZIP_ALLOW_QUERY_TICKET` (`0`), `AUTH_CACHE_TTL_SEC` (`15`), `AWAITING_CONFIRM_TTL_HOURS` (`24`), `MAX_AWAITING_CONFIRM_PER_USER` (`5`). В allowlist `install.sh` добавлены `STATE_DIR`, `LOGS_DIR`, `MB_PREFETCH_LOCK`.
- **Обслуживание и релизы:** `install.sh --update` клонирует ветку `main` HEAD, останавливает службы под эксклюзивным `/var/lock/daily_discovery_maint.lock` до создания снапшота, копирует `version.txt` даже без `.git`, проверяет обе записи в `SHA256SUMS` и зависимости для `yamdl_native`, и отказывает в создании незашифрованного бэкапа без controlling TTY (если не передан `--allow-plaintext-backup` или `BACKUP_ENC_PASS_FILE`). Релизы `yadal` выпускаются с неизменяемыми автонумеруемыми тегами `-rN` без `--clobber`. Запуск `uvicorn` выполняется строго с `--workers 1`.
