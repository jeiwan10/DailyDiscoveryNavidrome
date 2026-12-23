# Daily Discovery for Navidrome — Полная техническая документация (RU)

> **🤖 Дисклеймер (AI / Вайбкодинг):** Код проекта изначально сгенерирован с помощью нейросети (вайбкодинг), после чего тщательно проверен, доработан, отлажен и протестирован человеком на живых серверах под управлением Linux. Перед эксплуатацией рекомендуется делать регулярные резервные копии (в `install.sh` встроен режим `--restore`).

> **⚖️ Юридическое предупреждение о правилах сервисов и защите контента (DRM):**  
> Daily Discovery **НЕ является** средством обхода DRM, систем защиты или нарушителем пользовательских соглашений (ToS). Это self-hosted оркестратор медиатеки и плейлистов для Navidrome с опциональными адаптерами к внешним утилитам (`yadal`, `yamdl`, `gamdl`). В репозитории отсутствуют ключи DRM (`.wvd`/`.prd`), защищённый аудиоконтент и зашитые клиентские токены сервисов. Использование сторонних загрузчиков **может нарушать** пользовательские соглашения TIDAL, Яндекс.Музыки или Apple Music и потенциально привести к ограничениям или блокировке аккаунтов. **По возможности** используйте отдельные/второстепенные учётные записи. Подробнее — в [SECURITY.md](../SECURITY.md).

---

## 1. Архитектура и компоненты системы

Daily Discovery объединяет локальные библиотеки Subsonic/Navidrome, совместную фильтрацию рекомендаций ListenBrainz (CF), метаданные записей MusicBrainz и подключаемые внешние загрузчики.

```mermaid
flowchart TB
    subgraph ClientLayer [Клиентский и сетевой уровень]
        Browser[Десктопный / мобильный браузер]
        Proxy[Nginx Reverse Proxy / SSL-терминация]
    end

    subgraph ServiceLayer [Среда выполнения приложения (/opt/daily_discovery)]
        FastAPI[FastAPI Веб-портал / web_panel.py :8765]
        WorkerThread[Фоновый воркер задач / dd-worker]
        WarmupThread[Поток прогрева ListenBrainz / dd-lb-warmup]
        TimerCron[Таймер Systemd *:0/20 и еженедельный Cron]
    end

    subgraph StorageLayer [Хранение данных и безопасность]
        SQLite[(База данных SQLite WAL / daily_discovery.db)]
        RAMFS[Эфемерный анклав в памяти / /dev/shm 0700]
        MusicStorage[Хранилище музыки / Права 1775 Sticky Bit]
    end

    subgraph ExternalServices [Внешние сервисы и утилиты]
        Navidrome[Сервер Navidrome / Subsonic REST API]
        ListenBrainz[ListenBrainz API / cf и submit-listens]
        MusicBrainz[MusicBrainz Web Service / WS2]
        Nextcloud[Экземпляр Nextcloud / occ files:scan]
        Downloaders[CLI-адаптеры / yadal, yamdl, gamdl]
    end

    Browser -->|HTTPS| Proxy
    Proxy -->|HTTP + Rate-limiting| FastAPI
    FastAPI -->|SSO / Проверка JWT| Navidrome
    FastAPI -->|Очередь задач / Запросы| SQLite
    FastAPI -->|Пробуждение воркера| WorkerThread
    FastAPI -->|Пробуждение прогрева| WarmupThread
    
    WorkerThread -->|Обработка задач| SQLite
    WorkerThread -->|Вызов скриптов Python| TimerCron
    TimerCron -->|daily_discovery.py| Navidrome
    TimerCron -->|daily_discovery.py| MusicStorage
    TimerCron -->|mb_prefetch.py| ListenBrainz
    TimerCron -->|mb_prefetch.py| MusicBrainz
    
    WorkerThread -->|Запуск загрузок| Downloaders
    Downloaders -->|Расшифровка токена| RAMFS
    RAMFS -.->|HKDF-SHA256 Шифрование| SQLite
    WorkerThread -->|Вызов occ scan| Nextcloud
    WarmupThread -->|Импорт истории прослушиваний| ListenBrainz
```

---

## 2. Режимы работы (`full` vs `downloaders_only`)

Платформа поддерживает два профиля развёртывания, управляемых переменной `APP_MODE` в файле `.env`:

| Возможность | Полный режим (`APP_MODE="full"`) | Автономный режим (`APP_MODE="downloaders_only"`) |
|---|:---:|:---:|
| **Аутентификация** | Navidrome SSO (валидация JWT через Subsonic API) | Встроенная локальная аутентификация (`scrypt` + SHA-256 токены) |
| **Генерация плейлистов (`Daily Discovery 1..3`)** | ✅ Автоматическая ротация и обратная связь | ❌ Отключено (API возвращает HTTP 409) |
| **Рекомендации ListenBrainz и Weekly** | ✅ Включено (`LB Weekly Exploration / Jams`) | ❌ Отключено |
| **Прогрев истории ListenBrainz** | ✅ Выделенный поток и импорт истории | ❌ Отключено |
| **Автопополнение кэша MusicBrainz** | ✅ Настраиваемый интервал 12 ч + таймер | ❌ Отключено (`systemd.timer` остановлен) |
| **Прямое скачивание и сборка ZIP** | ✅ Да (`music`, `Various`, `Various Albums`, `zip`) | ✅ Да |
| **Поиск по одному сервису** | ✅ Да (TIDAL, Яндекс Музыка, Apple Music) | ✅ Да |
| **Интеграция с Nextcloud `occ files:scan`** | ✅ Да (пользовательские пути и пресеты) | ✅ Да |
| **Профили пользователей и 5 тем оформления** | ✅ Да | ✅ Да (локальные аккаунты под управлением админа) |

### Встроенная локальная аутентификация (`local_auth.py`)
В режиме `downloaders_only` пользователи авторизуются локально:
- **Хеширование паролей:** вычисляется через `hashlib.scrypt(password, salt=16_bytes, n=16384, r=8, p=1, dklen=32)` и проверяется через безопасный `hmac.compare_digest`. Хеши хранятся в таблице SQLite `local_auth`. Открытые пароли никогда не сохраняются на диске.
- **Токены сессий:** при авторизации генерируется 256-битный криптографический токен (`secrets.token_urlsafe(32)`). В таблице `local_sessions` сохраняется **только SHA-256 хеш** этого токена с ограничением по времени жизни (`LOCAL_SESSION_TTL_HOURS`, по умолчанию 168 ч).
- **Управление паролями и сброс:** пользователи могут сменить пароль в веб-панели через `POST /api/auth/change-password` (при этом все старые сессии отзываются). Администратор может сбросить пароль через терминал (`sudo bash install.sh --reset-admin-password`) или управлять локальными пользователями через `/api/admin/local-users`.

### Миграция из автономного режима в полный Navidrome SSO (`--activate-navidrome`)
Для обновления автономной установки до полноценного режима Navidrome SSO:
```bash
sudo bash /opt/daily_discovery/install.sh --update --activate-navidrome
```
1. Запускается интерактивный ввод данных Navidrome и проверка токена Subsonic.
2. В файле `.env` выставляется `APP_MODE="full"`.
3. Если имя локального администратора отличается от имени администратора Navidrome, функция `migrate_user_identity(old_user, new_user)` автоматически расшифровывает файлы сессий загрузчиков (`yadal_session.enc`, `yamdl_token.enc`, `gamdl_auth.enc`) ключом старого пользователя и перешифровывает их ключом `HKDF` нового пользователя, сохраняя все настроенные каталоги библиотеки.
4. Выполняется `disable_local_auth()`: отзываются все локальные сессии, таблицы `local_auth` и `local_sessions` очищаются.
5. Активируется таймер `discovery-mb-prefetch.timer` и настраивается задание `cron` для регулярного запуска `daily_discovery.py`.

---

## 3. Схема базы данных SQLite WAL

Все данные хранятся в файле `state/daily_discovery.db` (`PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON; PRAGMA busy_timeout=15000;`).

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
    pl_total_tracks INTEGER,                    -- Желаемое число треков в плейлисте (NULL = дефолт)
    pl_max_per_artist INTEGER,                  -- Макс. треков на одного артиста (NULL = дефолт)
    pl_local_pct INTEGER,                       -- Доля своей музыки в % (NULL = дефолт)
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
    nc_occ_profile TEXT NOT NULL DEFAULT '',    -- Ключ пресета из app_settings["nc_occ_profiles"]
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
    playlist_id TEXT NOT NULL DEFAULT '',       -- Системный ID плейлиста в Navidrome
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
    target_path TEXT NOT NULL DEFAULT '',       -- Путь цели при создании симлинка
    norm TEXT NOT NULL DEFAULT '',
    size_bytes INTEGER NOT NULL DEFAULT 0,
    source_provider TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL DEFAULT 0.0
);

CREATE TABLE global_library_index (
    norm TEXT NOT NULL,
    artist_norm TEXT NOT NULL DEFAULT '',
    file_path TEXT NOT NULL PRIMARY KEY,
    dev_id INTEGER NOT NULL DEFAULT 0,          -- st_dev для проверки создания хардлинков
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

## 4. Ключевые рабочие процессы и алгоритмы

### 4.1. Генерация плейлистов и двухуровневая защита плейлистов
Скрипт `daily_discovery.py` выполняет циклическую ротацию слотов `Daily Discovery 1`, `Daily Discovery 2` и `Daily Discovery 3`.

```mermaid
sequenceDiagram
    autonumber
    participant D as daily_discovery.py
    participant DB as База данных SQLite
    participant ND as Navidrome (Subsonic API)
    participant FS as Файловая система

    D->>DB: Проверка service_active и dirs_confirmed
    D->>ND: getNowPlaying (проверка активных треков)
    D->>ND: search3 (сканирование папки discovery_dir)
    D->>FS: Цикл обработки: лайки -> в Various, устаревшие -> удаление
    D->>FS: Проверка квоты (удаление нелайкнутых файлов по FIFO)
    D->>DB: Чтение playlist_state (получение сохранённого playlist_id)
    D->>ND: getPlaylists (фильтрация owner == username)
    Note over D,ND: Двухуровневая защита: проверка совпадения ID с БД И владельца owner
    alt Плейлист отсутствует или принадлежит другому
        D->>ND: createPlaylist(name, public=false)
        D->>ND: updatePlaylist(public=false)
        D->>DB: Сохранение playlist_id в playlist_state
    end
    D->>DB: resolve_effective_playlist_params(username)
    D->>ND: getRandomSongs (выборка локальных треков)
    D->>ND: Синхронизация Weekly Exploration и Jams (поиск через search3)
    D->>FS: Сборка треков: локальные + дедупликация (os.link) + загрузчики
    D->>ND: sync_playlist (построчное обновление updatePlaylist)
    D->>DB: Обновление playlist_state и jobs_queue (progress_pct=100)
```

#### Двухуровневая защита владения плейлистами
Чтобы администратор случайно не перезаписал плейлисты других пользователей с совпадающими именами (например, `Daily Discovery 1`):
1. Плейлисты запрашиваются через `getPlaylists` и строго фильтруются по условию `owner.casefold() == nd_user.casefold()`.
2. Проверяется, что системный ID плейлиста в ответе Navidrome строго совпадает со значением `playlist_id`, сохранённым в таблице `playlist_state` для пары `(username, slot_name)`.
3. Если плейлист отсутствует или принадлежит другому пользователю, создаётся новый приватный плейлист (`createPlaylist`, за которым сразу следует `updatePlaylist(public=false)`), а его уникальный ID фиксируется в `playlist_state`.

#### Неразрушающий расчёт параметров сборки плейлистов
Параметры плейлиста вычисляются динамически без перезаписи настроек пользователя:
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
- Если администратор ужесточает глобальные лимиты сервера, настройки пользователя в базе данных сохраняются. При каждом запуске вычисляются эффективные ограничения.
- Если `rec_count == 0` (выбрано `100%` своей музыки), обращение к ListenBrainz и внешним загрузчикам полностью пропускается.
- В интерфейсе шкала слайдера мапится кусочно-линейно: позиция `0` соответствует минимально разрешённому серверному порогу (`limits["min_local_pct"]`), позиция `50` соответствует `50/50`, а позиция `100` — `100%` своей музыки.

### 4.2. Автопополнение кэша MusicBrainz / ListenBrainz (`mb_prefetch.py`)

Скрипт `mb_prefetch.py` выполняет фоновое кэширование метаданных треков и кодов ISRC из MusicBrainz WS2.

```mermaid
stateDiagram-v2
    [*] --> IdleTick: Срабатывание таймера systemd (*:0/20)
    IdleTick --> CheckLock: Проверка flock(LOCK_FILE)
    CheckLock --> ExitLocked: Блокировка занята daily_discovery.py
    CheckLock --> CheckMode: Блокировка успешно захвачена
    
    CheckMode --> ExitStandalone: APP_MODE == downloaders_only
    CheckMode --> EvaluateBackoff: APP_MODE == full
    
    EvaluateBackoff --> WaitRetryQueue: now < retry_after (активен GLOBAL_503)
    EvaluateBackoff --> EvaluateInterval: retry_queue пуста
    
    EvaluateInterval --> IntervalActive: прошло < interval_hours и нет флага requested
    EvaluateInterval --> StartRun: прошло >= interval_hours ИЛИ requested == 1
    
    StartRun --> FetchListenBrainz: Запрос рекомендаций CF для каждого пользователя
    FetchListenBrainz --> HandleUserErrors: Постоянные ошибки (400/401/403/404) -> Лог WARN, продолжение для остальных
    FetchListenBrainz --> HandleTransientErrors: Ошибки сети / лимитов -> Установка lb_retry_after (экспоненциальный backoff)
    
    FetchListenBrainz --> QueryMusicBrainz: Разрешение недостающих MBID (пачками по 25)
    QueryMusicBrainz --> Hit503: Получен HTTP 503 x-ratelimit-who == global
    Hit503 --> RecordBackoff: Запись паузы в retry_queue и увеличение серии
    
    QueryMusicBrainz --> SaveEntries: Запись успешных результатов в mb_cache
    SaveEntries --> CheckFullSuccess: Все MBID разрешены и не было сетевых сбоев?
    
    CheckFullSuccess --> ResetCycle: Да -> last_success_at = now, сброс флага requested и серий ошибок
    CheckFullSuccess --> KeepPending: Нет (хвост очереди или сбой) -> Таймер интервала не обновляется
    
    ResetCycle --> [*]
    KeepPending --> [*]
    WaitRetryQueue --> [*]
    IntervalActive --> [*]
```

- **Интервал:** по умолчанию составляет 12 часов (`MB_PREFETCH_INTERVAL_HOURS`), настраивается администратором в веб-интерфейсе в диапазоне от 1 до 168 часов через `POST /api/admin/prefetch`.
- **Условие полного успеха:** отсчёт 12 часов начинается **только** тогда, когда все пачки, остатки очереди и отложенные временные сбои полностью разрешены без ошибок `GLOBAL_503` и сбоев сети ListenBrainz.
- **Мгновенный запуск при активации:** при включении рекомендаций пользователем выставляется флаг `mb_prefetch_requested = "1"` и запускается неблокирующий прогон с соблюдением активных пауз.
- **Принудительный запуск:** администратор может запустить немедленный прогрев через кнопку `Run Now (--force)` (`POST /api/admin/prefetch/run`).

### 4.3. Поиск по одному сервису
Доступен в сворачиваемом блоке **«Дополнительно: поиск по сервису»** над формой загрузки:
1. Пользователь выбирает провайдер (`yadal`, `yamdl` или `gamdl`) и тип (`track` или `album`).
2. Запрос отправляется на эндпоинт `GET /api/providers/{provider}/search?q=...&type=...`.
3. Запросы ограничиваются rate-limit (30 запросов в минуту на пользователя).
4. Провайдер производит поиск:
   - **`yadal`:** напрямую через TIDAL API (`search/tracks` или `search/albums`) по сессии пользователя без сдвига ротации рабочих сессий.
   - **`yamdl`:** через `Client(token).search(query, type_=...)` библиотеки `yandex-music-api`.
   - **`gamdl`:** через публичный iTunes Search API (`https://itunes.apple.com/search?media=music&entity=...`) с учётом региона `GAMDL_STOREFRONT` (или `TIDAL_COUNTRY`).
5. Полученные ссылки проверяются по белому списку доверенных доменов HTTPS.
6. Нажатие кнопки **«Скачать»** в таблице результатов автоматически подставляет провайдера и ссылку в основную форму скачивания.

### 4.4. Прогрев истории ListenBrainz (`lb_warmup.py`)
Выполняется на выделенном фоновом потоке (`dd-lb-warmup`) и использует отдельные таблицы SQLite (`lb_warmup_jobs`, `lb_warmup_items`):
1. **Источники данных:** текстовый список, файл плейлиста (`.m3u`, `.m3u8`, `.txt`, `.csv`, `.json` объёмом до 5 МБ) или избранные треки из Navidrome (`getStarred2`), TIDAL (`/favorites/tracks`) или Яндекс.Музыки (`users_likes_tracks`).
2. **Дедупликация:** строки вида `Исполнитель - Трек` нормализуются; повторы отсеиваются до записи в базу.
3. **Отправка:** данные отправляются пачками по 50 треков на URL `https://api.listenbrainz.org/1/submit-listens` с типом `listen_type: "import"` и уникальными убывающими историческими метками времени.
4. **Контроль частоты:** оцениваются заголовки `X-RateLimit-Remaining` и `X-RateLimit-Reset-In`. Поддерживается отмена задачи на лету через `POST /api/lb/warmup/jobs/{job_id}/cancel`.

---

## 5. Модель безопасности и изоляция учётных данных

```mermaid
flowchart LR
    subgraph MasterKeyStorage [Файловая система 0600]
        MKFile[.master.key / DD_MASTER_KEY_FILE]
    end

    subgraph Derivation [Вывод ключей в памяти]
        HKDF[HKDF-SHA256 Соль = Username]
        FernetKey[Индивидуальный ключ Fernet]
    end

    subgraph UserEncryptedFiles [Каталог state/users/username/ 0600]
        YadalEnc[yadal_session.enc]
        YamdlEnc[yamdl_token.enc]
        GamdlEnc[gamdl_auth.enc]
    end

    subgraph RAMExecution [Анклав в памяти /dev/shm 0700]
        SessionTmp[Расшифрованные session.json / apple-auth.json]
        Process[Процесс CLI-загрузчика / start_new_session]
    end

    MKFile -->|Мастер-секрет| HKDF
    HKDF --> FernetKey
    FernetKey -->|Расшифровка по требованию| SessionTmp
    UserEncryptedFiles -->|Зашифрованные данные| FernetKey
    SessionTmp -->|Передача аргументом CLI| Process
    Process -->|Запись обновлённого токена| SessionTmp
    SessionTmp -->|Повторное шифрование при выходе| FernetKey
    FernetKey -->|Сохранение на диск| UserEncryptedFiles
    RAMExecution -.->|shutil.rmtree в блоке finally| Destroyed((Удалено из памяти))
```

- **Шифрование данных для каждого пользователя:** каждый секрет шифруется алгоритмом Fernet с ключом, выведенным через `HKDF-SHA256(master_key, salt=username.encode())`.
- **Эфемерное выполнение в памяти:** расшифрованные сессии находятся исключительно во временных папках `/dev/shm` (`0700`), защищённых пользовательской блокировкой `flock`. Если `/dev/shm` недоступен, выдаётся предупреждение в лог (или операция прерывается при `DD_REQUIRE_SHM=1`).
- **Маскирование секретов:** функция `redact_secrets()` скрывает токены, пароли, соли Subsonic и ссылки авторизации во всех логах и выводах консоли.
- **Изоляция групп процессов:** загрузчики запускаются с параметром `start_new_session=True` и принудительно завершаются через `os.killpg(proc.pid, signal.SIGKILL)` при таймаутах.
- **Раздельные бэкапы мастер-ключа:** скрипт `install.sh` исключает файлы `.master.key*` из основных архивов снапшотов и экспортирует их отдельно в каталог `/var/backups/daily_discovery/keys/` (`0600`, `root:root`).

---

## 6. Полный справочник переменных окружения (`.env`)

| Переменная | По умолчанию | Назначение и ограничения |
|---|---|---|
| `APP_MODE` | `full` | `full` (Navidrome SSO + плейлисты + рекомендации) или `downloaders_only` (автономный режим). |
| `SVC_USER` | `navidrome` | Системный пользователь для служб systemd и прав доступа. |
| `LOCAL_SESSION_TTL_HOURS` | `168` | Время жизни токенов локальных сессий (в часах) для автономного режима. |
| `UI_LANG` | `en` | Язык веб-интерфейса и журнала по умолчанию (`en` или `ru`). |
| `LANG` / `LC_ALL` | `C.UTF-8` | Системная локаль (`ru_RU.UTF-8` при выборе русского языка). |
| `STATE_DIR` | `/opt/daily_discovery/state` | Папка состояния: база данных SQLite, задачи, профили пользователей. |
| `DB_FILE` | `$STATE_DIR/daily_discovery.db` | Путь к файлу базы данных SQLite. |
| `DD_MASTER_KEY_FILE` | `$STATE_DIR/.master.key` | Пользовательский путь к 32-байтному мастер-ключу шифрования. |
| `DD_REQUIRE_SHM` | `0` | При `1` запрещает откат на диск при недоступности `/dev/shm`. |
| `LOGS_DIR` | `/opt/daily_discovery/logs` | Папка для хранения файлов журнала. |
| `LOG_FILE` | `$LOGS_DIR/daily_discovery.log` | Основной лог-файл (включая вывод `[DL_RAW]`). |
| `STATE_LOCK` | `$STATE_DIR/daily_discovery.lock` | Файл межпроцессной блокировки `flock`. |
| `NAVIDROME_URL` | `http://127.0.0.1:4533` | Внутренний адрес сервера Navidrome. |
| `NAVIDROME_DB_PATH` | `""` | Путь к файлу `navidrome.db` на хосте (открывается строго Read-Only `?mode=ro`). |
| `NAVIDROME_PUBLIC_URL` | `""` | Явный публичный адрес Navidrome для ярлыка на рабочем столе. |
| `ND_USER` / `ND_TOKEN` / `ND_SALT` | `admin` / `""` / `""` | Системные реквизиты Subsonic для запуска `startScan`. |
| `NOW_PLAYING_MAX_MINUTES` | `15` | Порог времени для определения играющего трека в Navidrome. |
| `SCAN_WAIT_SEC` | `10` | Время ожидания (в секундах) после вызова сканирования библиотеки. |
| `SSO_AUTO_ALLOW` | `0` | При `1` разрешает вход всем пользователям Navidrome; при `0` требует активации админом. |
| `DEFAULT_USER_QUOTA_GB` | `5.0` | Квота папки `DailyDiscovery` по умолчанию (`0` = без ограничений). |
| `TOTAL_TRACKS` | `150` | Базовое количество треков в плейлистах по умолчанию. |
| `MAX_PER_ARTIST` | `3` | Базовый лимит треков одного исполнителя по умолчанию (`0` = без лимита). |
| `RETENTION_DAYS` | `30` | Срок хранения нелайкнутых треков в днях до их удаления. |
| `CRON_SLEEP_MAX_SEC` | `129600` | Максимальная случайная задержка (36 часов) перед запуском cron. |
| `LISTENBRAINZ_USER` | `""` | Имя пользователя ListenBrainz администратора. |
| `LISTENBRAINZ_TOKEN` | `""` | Токен пользователя ListenBrainz администратора. |
| `LISTENBRAINZ_LIMIT` | `150` | Количество рекомендаций CF, запрашиваемых за один прогон. |
| `SITE_URL` | `https://example.com` | Публичный адрес сайта для заголовков User-Agent. |
| `MB_USER_AGENT` | `DailyDiscoveryYadal/1.0 (...)` | Заголовок User-Agent для соблюдения правил MusicBrainz API. |
| `MB_PREFETCH_INTERVAL_HOURS`| `12` | Интервал между полными циклами прогрева MusicBrainz в часах (`1..168`). |
| `MB_PREFETCH_BATCH_SIZE` | `25` | Количество треков, обрабатываемых за одну итерацию прогрева. |
| `MB_PREFETCH_SLEEP_SEC` | `1.6` | Задержка между последовательными запросами к MusicBrainz. |
| `MB_RETRY_DELAY_MINUTES` | `15` | Базовое время ожидания при срабатывании ошибки 503 MusicBrainz. |
| `WEB_PORT` | `8765` | Локальный TCP-порт для веб-сервера FastAPI/Uvicorn. |
| `YADAL_TMP_DIR` | `""` | Папка временных файлов для сборки ZIP (дефолт: `$STATE_DIR/dailydiscoveryjobs`). |
| `MAX_QUEUE_TOTAL` | `50` | Максимальное число активных задач в очереди `jobs_queue`. |
| `MAX_QUEUE_PER_USER` | `10` | Максимальное число активных задач на одного пользователя. |
| `JOBS_RETENTION_HOURS` | `168` | Время хранения завершённых задач в очереди (часы). |
| `JOBS_MAX_HISTORY` | `500` | Максимальное количество строк истории задач в базе данных. |
| `YADAL_BIN` | `/usr/local/bin/yadal` | Путь к исполняемому файлу `yadal`. |
| `YADAL_QUALITY` | `hi-res` | Качество аудио для TIDAL (`hi-res`, `lossless`, `high`, `low`). |
| `TIDAL_COUNTRY` | `US` | Код региона по умолчанию для запросов к TIDAL. |
| `TIDAL_TOKEN` | `""` | Резервный токен поиска TIDAL (по умолчанию пуст). |
| `YADAL_TIMEOUT_SEC` | `120` | Таймаут на загрузку одного трека в секундах. |
| `YADAL_BATCH_SIZE` | `6` | Число треков в пачке до запуска паузы. |
| `YAMDL_BIN` | `/usr/local/bin/yamdl` | Путь к исполняемому файлу `yamdl`. |
| `YAMDL_FORMAT` | `flac` | Формат аудио для Яндекс.Музыки (`flac` или `mp3`). |
| `YAMDL_PROXY` | `""` | Опциональный прокси для загрузки из Яндекс.Музыки. |
| `GAMDL_BIN` | `.../venv/bin/gamdl` | Путь к исполняемому файлу `gamdl`. |
| `GAMDL_ENABLED` | `0` | Флаг доступности загрузчика Apple Music. |
| `GAMDL_CODEC_PRIORITY` | `alac,aac` | Приоритет кодеков аудиопотока для Apple Music. |
| `GAMDL_DRM_FALLBACK` | `auto` | Движок расшифровки DRM для Apple Music (`auto`, `widevine`, `playready`). |
| `GAMDL_STOREFRONT` | `""` | Код региона для поиска в Apple Music (fallback: `TIDAL_COUNTRY`). |
| `PROVIDER_PRIORITY` | `yadal,yamdl,gamdl` | Очерёдность перебора провайдеров по умолчанию. |
| `MAX_DOWNLOADS_PER_RUN` | `20` | Лимит скачивания новых треков за один прогон ротации. |
| `YADAL_MAX_FAILURES` | `3` | Порог ошибок до срабатывания предохранителя загрузок. |
| `MUSIC_ROOT` | `/srv/music` | Корневая директория основной музыкальной библиотеки. |
| `DISCOVERY_DIR` | `/srv/music/DailyDiscovery`| Каталог для ротации треков плейлистов Discovery. |
| `VARIOUS_DIR` | `/srv/music/Various` | Каталог для сохранения треков, отмеченных звёздочкой. |
| `VARIOUS_ALBUMS_DIR` | `/srv/music/Various Albums`| Каталог для сохранения полных альбомов. |
| `NEXTCLOUD_ENABLED` | `0` | Включение интеграции со сканированием через Nextcloud `occ`. |
| `NEXTCLOUD_OCC_CMD` | `""` | Шаблон команды запуска Nextcloud `occ`. |
| `NEXTCLOUD_PUBLIC_URL` | `""` | Публичный адрес Nextcloud для ярлыка на рабочем столе. |

---

## 7. Полный справочник REST API

Все запросы, требующие авторизации, должны передавать токен в заголовке `X-ND-Token` или `Authorization: Bearer <token>`.

### 7.1. Аутентификация и системное ядро
| Эндпоинт | Метод | Доступ | Описание |
|---|---|---|---|
| `/` | `GET` | Все | Отдаёт файл `index.html`. |
| `/static/{file_path}` | `GET` | Все | Отдаёт статические файлы (`styles.css`, `app.js`, `favicon.svg`). |
| `/api/auth/login` | `POST` | Все | Форма входа. Возвращает `{ok, token, username, is_admin, app_mode}`. Ограничена rate-limit. |
| `/api/auth/logout` | `POST` | Авториз. | Отзывает хеш локальной сессии (в автономном режиме). |
| `/api/auth/me` | `GET` | Авториз. | Возвращает `{ok, username, is_admin, app_mode, app_version}`. |
| `/api/auth/change-password` | `POST` | Польз. (Standalone)| Обновляет локальный пароль и сбрасывает другие активные сессии. |
| `/api/config` | `GET` | Авториз. | Настройки системы, место на диске, квоты, статусы провайдеров, параметры плейлистов. |
| `/api/settings/lang` | `POST` | Авториз. | Устанавливает язык интерфейса пользователя (`en` или `ru`). |
| `/api/settings/theme` | `POST` | Авториз. | Устанавливает тему интерфейса (`retro`, `light`, `dark`, `metro`, `y2k`). |
| `/api/navidrome/reauth` | `POST` | Польз. (Full) | Перевыпускает Subsonic-токен и соль пользователя по паролю. |

### 7.2. Управление плейлистами и параметры
| Эндпоинт | Метод | Доступ | Описание |
|---|---|---|---|
| `/api/user/playlist-settings` | `POST` | Польз. (Full) | Сохраняет параметры (`total_tracks`, `max_per_artist`, `local_pct`). Ограничивается лимитами сервера. |
| `/api/admin/playlist-limits` | `POST` | Админ (Full) | Задаёт глобальные лимиты сервера (`max_total`, `max_per_artist`, `max_rec_pct`). |
| `/api/user/profile` | `POST` | Авториз. | Обновляет логин/токен ListenBrainz и приоритет загрузчиков. |
| `/api/user/activate` | `POST` | Польз. (Full) | Создаёт директории (`1775`), подтверждает права и активирует службу рекомендаций. |
| `/api/user/deactivate` | `POST` | Польз. (Full) | Останавливает ротацию плейлистов без удаления файлов с диска. |
| `/api/rebuild` | `POST` | Польз. (Full) | Ставит в очередь задачу ротации плейлистов (`init=0\|1`, `dry_run=0\|1`, `no_download=0\|1`). |

### 7.3. Поиск музыки и загрузчик
| Эндпоинт | Метод | Доступ | Описание |
|---|---|---|---|
| `/api/providers/{provider}/search` | `GET` | Авториз. | Ищет треки или альбомы в выбранном сервисе (`yadal`, `yamdl`, `gamdl`). Rate-limit (30/мин). |
| `/api/tidal/download` | `POST` | Авториз. | Ставит в очередь скачивание (`url`, `target`, `provider`, `folder_name`). |
| `/api/tidal/jobs` | `GET` | Авториз. | Список последних задач скачивания пользователя. |
| `/api/tidal/status/{job_id}` | `GET` | Авториз. | Статус задачи и одноразовый тикет на скачивание архива ZIP. |
| `/api/tidal/zip/{job_id}` | `GET` | По тикету | Отдаёт сгенерированный ZIP-архив (тикет действует ещё 120 с после старта скачивания). |

### 7.4. Авторизация в сервисах загрузки
| Эндпоинт | Метод | Доступ | Описание |
|---|---|---|---|
| `/api/providers/yadal/auth/{start,input,status}` | `POST/GET`| Авториз. | Управление терминальной сессией TIDAL PKCE OAuth. |
| `/api/providers/yamdl/auth/{start,status}` | `POST/GET`| Авториз. | Запуск и опрос статуса Yandex Music Device Flow. |
| `/api/providers/gamdl/auth/session/{start,submit,cancel,status}` | `POST/GET`| Авториз. | Прямая авторизация в Apple Account через Python API (Вариант B: 2FA только в памяти). |
| `/api/providers/gamdl/auth/pair/start` | `POST` | Авториз. | Генерация одноразового 10-минутного токена для локальной привязки (Вариант A). |
| `/api/providers/gamdl/auth/import` | `POST` | Авториз. / Токен| Проверка и шифрование загруженного файла `apple-auth.json` (<= 16 МБ). |
| `/api/providers/gamdl/auth/verify` | `POST` | Авториз. | Проверка валидности и подписки сохранённой сессии `gamdl` без ввода паролей. |
| `/api/providers/gamdl/auth/{start,input,status}` | `POST/GET`| Авториз. | Устаревший терминальный PTY-поток авторизации для `gamdl`. |

### 7.5. Прогрев ListenBrainz и кэш MusicBrainz
| Эндпоинт | Метод | Доступ | Описание |
|---|---|---|---|
| `/api/lb/warmup/start` | `POST` | Польз. (Full) | Ставит в очередь прогрев из текстового списка треков. |
| `/api/lb/warmup/upload` | `POST` | Польз. (Full) | Ставит в очередь прогрев из файла плейлиста (`.m3u`, `.m3u8`, `.txt`, `.csv`, `.json` <= 5 МБ). |
| `/api/lb/warmup/favorites/{source}` | `GET` | Польз. (Full) | Предпросмотр любимых треков из `navidrome`, `yadal` или `yamdl`. |
| `/api/lb/warmup/favorites/{source}/start` | `POST` | Польз. (Full) | Запуск прогрева напрямую из любимых треков. |
| `/api/lb/warmup/jobs` | `GET` | Польз. (Full) | Список задач прогрева и прогресс их выполнения. |
| `/api/lb/warmup/jobs/{job_id}/cancel` | `POST` | Польз. (Full) | Остановка активной задачи прогрева. |
| `/api/admin/prefetch` | `POST` | Админ (Full) | Изменение глобального интервала `mb_prefetch_interval_hours` (`1..168`). |
| `/api/admin/prefetch/run` | `POST` | Админ (Full) | Немедленный запуск фонового прогрева MusicBrainz (`--force`). |

### 7.6. Диагностика и мониторинг очередей
| Эндпоинт | Метод | Доступ | Описание |
|---|---|---|---|
| `/api/jobs` | `GET` | Авториз. | Единый список всех задач (`discovery_run`, `provider_download`, `nextcloud_scan`, `lb_warmup`). |
| `/api/jobs/{job_id}/cancel` | `POST` | Авториз. | Отмена задачи в основной очереди или активного задания прогрева `lbw_*`. |
| `/api/logs` | `GET` | Авториз. | Хвост журнала работы (вывод `[DL_RAW]` доступен только админу). |
| `/api/nextcloud/scan` | `POST` | Авториз. | Запуск асинхронного сканирования Nextcloud `occ files:scan`. |
| `/api/admin/overview` | `GET` | Админ | Сводка: пользователи, задачи, место на диске, метрики префетча, пресеты OCC. |
| `/api/admin/user` | `POST` | Админ | Обновление флагов пользователей, квот, каталогов и параметров плейлистов. |
| `/api/admin/local-users` | `GET/POST`| Админ (Standalone)| Управление локальными учётными записями пользователей. |
| `/api/admin/local-users/{target}` | `DELETE` | Админ (Standalone)| Удаление локального пользователя. |
| `/api/debug/toggle` | `POST` | Админ | Включение/выключение подробного режима отладки. |
| `/api/debug/diagnostics` | `GET` | Админ | Диагностический отчёт окружения (`Python`, `systemd`, `git`, блокировки). |

---

## 8. Оформление интерфейса и адаптивность

### 8.1. Адаптивная десктопная и мобильная сетка
- **Десктопная сетка (современные темы):** двухколоночный лейаут с естественным скроллом страницы. Левая колонка содержит основную **Панель управления** (`#main-window`), правая колонка объединяет **Загрузчик и поиск** (`#downloader-window`) и расположенный прямо под ним блок **Журнала логов** (`#logs-window`).
- **Мобильное боковое меню (`<= 720px`):** в темах Material и Metro нижний подвал на мобильных устройствах заменён на верхнюю панель с кнопкой вызова выдвижного бокового меню (`☰`). В темах Retro XP и Y2K сохранён компактный нижний подвал.
- **Свободный скролл:** блоки логов прокручиваются внутри себя и свободно передают скролл на глобальную страницу при достижении границ (`overscroll-behavior: auto`).

### 8.2. Спецификации тем оформления
1. **Retro XP (`theme-retro`):** воссоздание рабочего стола Windows XP. На экранах `> 720px` фоновые обои зафиксированы (`overflow: hidden`), а окна можно перетаскивать, сворачивать и менять их порядок.
2. **Material Light (`theme-light`):** дизайн-система Google Material You (M3): контурные поля ввода, пилюльные кнопки, чипы 8px и залитые карточки без лишних теней.
3. **Material Dark (`theme-dark`):** тёмная тема по официальным гайдлайнам Material 3 с тональным повышением яркости поверхностей по оси Z вместо теней.
4. **Metro Light (`theme-metro`):** плоский типографический дизайн по мотивам Windows Phone и Windows 8. Радиусы скругления 0px, шрифты Segoe WP, живые плитки статусов с эффектом наклона и пульсации.
5. **Y2K / Frutiger Aero (`theme-y2k`):** ироничная ретро-футуристическая эстетика начала 2000-х: неоновый анимированный градиент, хромированные рамки, гелевые 3D-кнопки и полноширинный лог в стиле Winamp CRT-LCD.

---

## 9. Управление, резервное копирование и обслуживание

### 9.1. Консольные команды обслуживания
Все операции выполняются через скрипт `install.sh`:
```bash
# Проверка служб systemd, таймеров, cron, целостности базы данных и бинарников
sudo bash install.sh --check

# Безопасный прогон симуляции ротации без внесения изменений
sudo bash install.sh --dry-run

# Обновление до актуального релиза GitHub с автоматическим откатом при ошибках
sudo bash install.sh --update

# Обновление автономного сервера до полного режима Navidrome SSO
sudo bash install.sh --update --activate-navidrome

# Сброс пароля локального администратора в автономном режиме
sudo bash install.sh --reset-admin-password

# Повторный запуск авторизации TIDAL PKCE через консоль
sudo bash install.sh --reniew-session

# Смена языка системных логов и интерфейса
sudo bash install.sh --lang ru

# Полное удаление программы (музыкальные файлы и внешние бэкапы не удаляются)
sudo bash install.sh --remove
```

### 9.2. Снапшоты и процедура восстановления
Daily Discovery автоматически хранит **3 последних снапшота** в директории `/var/backups/daily_discovery/snapshots/`.
- **Бэкап базы данных:** использует онлайн-механизм SQLite Backup API, создавая консистентный файл `db.sqlite` без блокировки работающей базы данных.
- **Изоляция мастер-ключа (`DDN-02`):** ключи шифрования исключены из архивов со снапшотами базы и экспортируются отдельно в папку `/var/backups/daily_discovery/keys/.master.key.<timestamp>` (`0600`, `root:root`).
- **Восстановление:** команда `sudo bash install.sh --restore` позволяет выбрать любой из сохранённых снапшотов. Процедура проверяет целостность SQLite, запускает проверку зависимостей через `pip check`, восстанавливает ключи и перезапускает службы systemd.