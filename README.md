# Daily Discovery for Navidrome 🎵

**A self-hosted Spotify Discover Weekly & Release Radar alternative for [Navidrome](https://www.navidrome.org/) / Subsonic** — powered by **ListenBrainz**, **MusicBrainz**, and optional external provider adapters (**TIDAL**, **Yandex Music**, **Apple Music**) with a multi-user **Web Control Portal**, plus an optional **Downloaders-Only (`--downloaders-only`)** standalone mode.

[🇷🇺 Русская версия (Russian Version)](#-русская-версия) • [English Docs](docs/DOCUMENTATION_EN.md) • [Документация RU](docs/DOCUMENTATION_RU.md) • [Security Policy](SECURITY.md) • [License](LICENSE)

> **🤖 AI / Vibe-Coding Disclaimer:** This project was generated with AI assistance (vibe-coded), thoroughly reviewed, debugged, and tested by a human on a live server. It works reliably in production, though you are encouraged to keep backups (`--restore` is built in) and review settings before deploying.

> **⚖️ Legal & Service Terms Notice:** Daily Discovery is **NOT** a DRM circumvention tool, protection bypass utility, or Terms-of-Service violator. It is a self-hosted playlist and library orchestration portal with optional adapters for third-party utilities (`yadal`, `yamdl`, `gamdl`). Connecting external services via third-party clients **may violate** their Terms of Service or applicable local laws and may lead to token revocation, rate limits, device-limit locks (Apple), or account suspension (including linked Yandex ID / Apple Account services). **Where possible**, consider using separate/secondary accounts. See [SECURITY.md](SECURITY.md) for details.

![Daily Discovery Web Portal](docs/screenshot_portal.png)

---

## ✨ What It Does

1. **Automated Rotating Discovery Playlists (`Daily Discovery 1..3`)**:
   - Combines **50% your existing Navidrome library** + **50% fresh ListenBrainz CF recommendations**, plus **`LB Weekly Exploration`** and **`LB Weekly Jams`** (with targeted `search3` matching).
   - Starred tracks in `DailyDiscovery` move to `Various`; unstarred tracks expire after `RETENTION_DAYS` or FIFO-evict when `quota_gb` (`0` = unlimited) is reached — protected against incomplete scans and active playback (including ID-only `getNowPlaying` entries).
   - Even if `MAX_DOWNLOADS_PER_RUN` or the `YADAL_MAX_FAILURES` circuit breaker triggers, remaining recommendations continue matching against your local library.
2. **Standalone Downloaders-Only Mode (`--downloaders-only`) & Seamless Upgrade (`--activate-navidrome`)**:
   - Install **without** Navidrome or ListenBrainz using `sudo bash install.sh --downloaders-only` — keeps the Web Portal, logs, downloader auth, search, folder setup (`1775`), and optional Nextcloud `occ` scan with built-in local authentication (`scrypt` password hashes + SHA-256 opaque session tokens in SQLite).
   - Upgrade to full Navidrome SSO mode anytime with `sudo bash install.sh --update --activate-navidrome` (disables local auth, revokes local sessions, preserves storage & re-encrypts provider sessions if admin usernames differ).
3. **Dedicated Media Downloader Window & Single-Service Search (`TIDAL / Yandex Music / Apple Music`)**:
   - Separate draggable floating window in **Retro XP** and a dedicated panel in all other themes.
   - Collapsible **Advanced: Search in service** block above the standard form: search one selected provider at a time (switching services keeps your query intact), inspect `| Artist - Album - Track | Year | Link | Download |`, and send any result straight into the standard download flow.
   - Download into `music`, `Various`, `Various Albums`, a custom playlist/compilation folder, or a **one-click ZIP archive** with verified audio-file checks and collision-safe atomic naming (`O_CREAT | O_EXCL`).
4. **Isolated ListenBrainz History Warm-Up Module**:
   - Paste a track list (`Artist - Title` / `Artist - Album - Title`), upload `.m3u`, `.m3u8`, `.txt`, `.csv`, `.json`, or import **Favorites** from Navidrome (`getStarred2`), TIDAL, or Yandex Music (Apple Music exports can be uploaded via playlist file).
   - Runs in its own dedicated background thread and SQLite tables — **never blocks** downloads, Nextcloud scans, or playlist rotation — with batch imports, deduplication, and `X-RateLimit-*` / `429` handling.
5. **Unified Persistent Progress Bars & Cross-Device Sync**:
   - Live progress bars in SQLite for **all** queues and jobs (`discovery_run`, `provider_download`/ZIP, `nextcloud_scan`, `lb_warmup`, and storage setup) with queue positions, cancel buttons, and Retry Scan actions — start a task on desktop and seamlessly monitor it on mobile or after reload.
6. **Multi-User Navidrome SSO, 5 Responsive Themes, Version Badge & Encryption**:
   - Five responsive themes saved **per user** in SQLite: **Retro XP**, **Material Light**, **Material Dark** (Material You), **Metro Light** (light Windows 8 hub with animated live tiles), and **Y2K / Aero** (high-contrast readable glass edition).
   - Admin-configurable MusicBrainz/ListenBrainz prefetch interval (default **12h**, starts counting only after a full successful run; immediate first prefetch on user activation with retry/backoff safety).
   - Natural page scroll with scroll chaining, locked Retro XP desktop wallpaper, mobile slide-out drawer (Material/Metro) and compact bottom footer (Retro/Y2K), **Logout** button, dirty-form preservation when switching **EN / RU**, and automatic **version + GitHub commit SHA** display (parsed from commit message or `version.txt`).
   - Per-user HKDF-SHA256 encrypted tokens/sessions (`yadal_session.enc`, `yamdl_token.enc`, `gamdl_auth.enc`), decrypted only in RAM (`/dev/shm`) during execution.
   - **Apple Music (`gamdl` 5.0) transparency:** Direct Python API login (password/2FA only in RAM, never stored) **plus** alternative local `apple-auth.json` import/one-time pairing so credentials never touch the server. See [SECURITY.md](SECURITY.md).
7. **Server-Wide Deduplication, Library Guard & Backups**:
   - Hardlinks (`os.link`, Nextcloud-compatible) on the same filesystem, symlinks/copies across mounts, sticky-bit `1775` + SQLite `managed_files` guard, read-only `--dry-run`, bounded worker queue (`429`), `[DL_RAW]` admin logs, and consistent **3-version SQLite backups** with separate `.master.key` export and `--restore`.

## 🚀 Quick Installation
```bash
git clone https://github.com/jeiwan10/DailyDiscoveryNavidrome.git
cd DailyDiscoveryNavidrome
sudo bash install.sh
# Or standalone mode without Navidrome / ListenBrainz:
sudo bash install.sh --downloaders-only
# Later upgrade standalone -> full Navidrome SSO:
sudo bash /opt/daily_discovery/install.sh --update --activate-navidrome
```

## 📄 License
Licensed for **free non-commercial use** under the **PolyForm Noncommercial License 1.0.0** — see [LICENSE](LICENSE).
Third-party components retain their own licenses: `yadal` (GPL-3.0, see [LICENSE-yadal-GPL3.txt](LICENSE-yadal-GPL3.txt), upstream `https://codeberg.org/tomkoid/yadal` commit `683d16b6bd88`), `yandex-music-api` (LGPL-3.0), `yamdl` & `gamdl` (MIT).

---

<a name="-русская-версия"></a>

## 🇷🇺 Русская версия

**Self-hosted аналог Spotify Discover Weekly для [Navidrome](https://www.navidrome.org/) / Subsonic** на базе **ListenBrainz**, **MusicBrainz** и опциональных внешних адаптеров (**TIDAL**, **Яндекс.Музыка**, **Apple Music**) с многопользовательской веб-панелью управления и автономным режимом **`--downloaders-only`**.

> **🤖 Дисклеймер (AI / Вайбкодинг):** Код проекта сгенерирован с помощью нейросети (вайбкоженное производство), проверен, отлажен и протестирован человеком на живом сервере — всё работает. Перед использованием в продакшене рекомендуется делать бэкапы (в `install.sh` встроены авто-бэкап с отдельным хранением `.master.key` и `--restore`).

> **⚖️ Предупреждение о правилах сервисов:** Daily Discovery **НЕ является** средством обхода DRM, систем защиты или нарушителем пользовательских соглашений (ToS). Это self-hosted оркестратор плейлистов и библиотеки с опциональными адаптерами к сторонним утилитам (`yadal`, `yamdl`, `gamdl`). Подключение внешних сервисов через сторонние клиенты **может нарушать** их правила использования или применимое законодательство и потенциально привести к отзыву токенов, rate-limit, лимитам устройств (Apple) или блокировке аккаунта (включая связанные сервисы Яндекс ID / Apple Account). **По возможности** используйте отдельные аккаунты. Подробнее — в [SECURITY.md](SECURITY.md).

### ✨ Основные возможности
- **Плейлисты `Daily Discovery 1..3`, `LB Weekly Exploration` и `LB Weekly Jams`** с адресным поиском `search3`, переносом лайкнутых треков в `Various`, квотами (`0` = безлимит) и двухступенчатой защитой библиотеки (`1775` + `managed_files`).
- **Режим «только загрузчики» (`--downloaders-only`)** без Navidrome и ListenBrainz (встроенная локальная аутентификация на `scrypt` + SHA-256 сессии в SQLite, сброс пароля `--reset-admin-password`) и плавный переход на полный режим через **`--update --activate-navidrome`** (с перешифровкой сессий при смене имени админа и отзывом локальных токенов).
- **Отдельное окно загрузчика (Retro XP) / отдельный блок (остальные темы)** со сворачиваемым блоком **«Дополнительно: поиск по сервису»** (по одному сервису за запрос, параметры поиска сохраняются при смене сервиса, таблица `Исполнитель - Альбом - Трек | Год | Ссылка | Скачать`).
- **Изолированный модуль прогрева ListenBrainz**: вставка списка треков, загрузка `.m3u/.m3u8/.txt/.csv/.json`, выгрузка любимого из Navidrome / TIDAL / Яндекс.Музыки; работает в отдельном потоке и таблицах SQLite, не тормозя основные очереди.
- **Единые полоски прогресса всех очередей и задач** в SQLite (`discovery_run`, `provider_download`/ZIP, `nextcloud_scan`, `lb_warmup`, настройка папок): не слетают при перезагрузке и подхватываются между ПК и телефоном.
- **Настраиваемый админом интервал автопополнения кэша MusicBrainz/ListenBrainz** (по умолчанию **12 ч**, отсчёт после полного успеха, мгновенный первый запуск при активации пользователя, умные повторы).
- **5 адаптивных тем** (`Retro XP`, `Material Light`, `Material Dark`, `Metro Light` по гайдам WP7/8 с живыми плитками, китч-пародия **Y2K / Aero**), естественный скролл, боковое мобильное меню (Material/Metro) и компактный подвал (Retro/Y2K), кнопка **Выход**, сохранение незавершённого ввода в формах при смене **EN / RU** и вывод **версии + ID коммита GitHub**.
- **Шифрование сессий (`HKDF-SHA256` + `/dev/shm`)**, прозрачный вход Apple Music (прямой Python API в RAM **+** локальный импорт `apple-auth.json`), `[DL_RAW]` только для админов и авто-бэкапы.
- **Подробная документация:** [DOCUMENTATION_RU.md](docs/DOCUMENTATION_RU.md) | [SECURITY.md](SECURITY.md).