# Daily Discovery for Navidrome 🎵

**A self-hosted Spotify Discover Weekly & Release Radar alternative for [Navidrome](https://www.navidrome.org/) / Subsonic** — powered by **ListenBrainz**, **MusicBrainz**, and modular lossless downloaders (**TIDAL**, **Yandex Music**, **Apple Music**) with a multi-user **Web Control Portal**.

[🇷🇺 Русская версия (Russian Version)](#-русская-версия) • [English Docs](docs/DOCUMENTATION_EN.md) • [Документация RU](docs/DOCUMENTATION_RU.md) • [Security Policy](SECURITY.md) • [License](LICENSE)

> **🤖 AI / Vibe-Coding Disclaimer:** This project was generated with AI assistance (vibe-coded), thoroughly reviewed, debugged, and tested by a human on a live server. It works reliably in production, though you are encouraged to keep backups (`--restore` is built in) and review settings before deploying.

![Daily Discovery Web Portal](docs/screenshot_portal.png)

---

## ✨ What It Does

1. **Automated Rotating Discovery Playlists (`Daily Discovery 1..3`)**:
   - Combines **50% your existing Navidrome library** + **50% fresh ListenBrainz CF recommendations**, plus **`LB Weekly Exploration`** and **`LB Weekly Jams`** (with targeted `search3` matching).
   - Starred tracks in `DailyDiscovery` move to `Various`; unstarred tracks expire after `RETENTION_DAYS` or FIFO-evict when `quota_gb` (`0` = unlimited) is reached — protected against incomplete scans and active playback (including ID-only `getNowPlaying` entries).
   - Even if `MAX_DOWNLOADS_PER_RUN` or the `YADAL_MAX_FAILURES` circuit breaker triggers, remaining recommendations continue matching against your local library.
2. **Direct Web UI Media Downloader (TIDAL / Yandex Music / Apple Music)**:
   - Download **any track, album, artist, playlist, compilation, or ISRC** on demand into `music`, `Various`, `Various Albums`, a custom playlist/compilation folder, or a **one-click ZIP archive**.
   - Choose **Auto** or a specific plugin (`yadal`, `yamdl`, `gamdl`) with verified audio-file output checks and collision-safe atomic file naming (`O_CREAT | O_EXCL`).
3. **Multi-User Navidrome SSO, 5 Responsive Themes & Encryption**:
   - Five built-in responsive themes (desktop & mobile) saved **per user** in SQLite: **Retro XP** (floating windows), **Google Light**, **Google Dark** (Material You), **Metro Light** (light Windows 8 hub with animated live tiles), and **Y2K / Aero**.
   - Bilingual **EN / RU** switcher that updates both the UI and **new backend log output language** (`users.ui_lang` & global `ui_lang`).
   - Per-user HKDF-SHA256 encrypted tokens/sessions (`yadal_session.enc`, `yamdl_token.enc`, `gamdl_auth.enc`), decrypted only in RAM (`/dev/shm`) during execution.
   - **Apple Music (`gamdl` 5.0) transparency:** Direct Python API login (no PTY/TUI glitches, password/2FA only in RAM, never stored) **plus** alternative local `apple-auth.json` import/one-time pairing so credentials never touch the server. Note: Apple provides no public OAuth flow for lossless ALAC/FairPlay; see [SECURITY.md](SECURITY.md) before enabling for untrusted multi-user deployments.
   - Real-time storage setup progress bar (`folders -> 1775 perms -> Nextcloud occ scan -> DB`) with Nextcloud path auto-prefill.
4. **Server-Wide Deduplication & Two-Level Library Protection**:
   - Hardlinks (`os.link`, Nextcloud-compatible) on the same filesystem, symlinks/copies across mounts, sticky-bit `1775` + SQLite `managed_files` guard, and read-only `--dry-run` mode.
5. **SQLite WAL, Bounded Worker Queue, Backups & Debug Tools**:
   - Bounded job queue (`MAX_QUEUE_TOTAL`, `MAX_QUEUE_PER_USER` with HTTP `429`), automatic history/ZIP cleanup, full `[DL_RAW]` downloader console logs for admins, system diagnostics, and consistent **3-version SQLite backups** with separate `.master.key` export and `--restore`.

## 🚀 Quick Installation
```bash
git clone https://github.com/jeiwan10/DailyDiscoveryNavidrome.git
cd DailyDiscoveryNavidrome
sudo bash install.sh
```

## 📄 License
Licensed for **free non-commercial use** under the **PolyForm Noncommercial License 1.0.0** — see [LICENSE](LICENSE).
Third-party components retain their own licenses: `yadal` (GPL-3.0, see [LICENSE-yadal-GPL3.txt](LICENSE-yadal-GPL3.txt), upstream `https://codeberg.org/tomkoid/yadal` commit `683d16b6bd88`), `yandex-music-api` (LGPL-3.0), `yamdl` & `gamdl` (MIT).

---

<a name="-русская-версия"></a>

## 🇷🇺 Русская версия

**Self-hosted аналог Spotify Discover Weekly для [Navidrome](https://www.navidrome.org/) / Subsonic** на базе **ListenBrainz**, **MusicBrainz** и модульных lossless-загрузчиков (**TIDAL**, **Яндекс.Музыка**, **Apple Music**) с многопользовательской веб-панелью управления.

> **🤖 Дисклеймер (AI / Вайбкодинг):** Код проекта сгенерирован с помощью нейросети (вайбкоженное производство), проверен, отлажен и протестирован человеком на живом сервере — всё работает. Перед использованием в продакшене рекомендуется делать бэкапы (в `install.sh` встроены авто-бэкап с отдельным хранением `.master.key` и `--restore`).

### ✨ Основные возможности
- **Плейлисты `Daily Discovery 1..3`, `LB Weekly Exploration` и `LB Weekly Jams`** с адресным поиском `search3`, переносом лайкнутых треков в `Various`, квотами (`0` = безлимит), проверкой реального появления аудиофайлов и двухступенчатой защитой библиотеки (`1775` + `managed_files`).
- **Прямое скачивание через веб-панель** плагинами `yadal`, `yamdl`, `gamdl` (в `music`, `Various`, `Various Albums`, указанную папку или **ZIP-архив**) с ограничением очереди (`429`), авто-подстановкой путей Nextcloud и пошаговым прогресс-баром настройки папок.
- **5 адаптивных тем интерфейса** (сохраняются для каждого пользователя в SQLite): **Retro XP** (плавающие окна), **Google Light**, **Google Dark** (Material You), **Metro Light** (светлый Metro с живыми плитками и логом слева) и **Y2K / Aero**.
- **Переключатель языка (`EN / RU`)** меняет язык как интерфейса, так и новых записей в журнале логов. Админы видят полные сырые выводы загрузчиков (`[DL_RAW]`), обычные пользователи — только свои сокращённые логи.
- **Шифрование сессий на диске (`HKDF-SHA256`)** и расшифровка только в RAM (`/dev/shm`), кнопки **Активировать / Остановить рекомендации** для любого пользователя и админа.
- **Прозрачная авторизация Apple Music (`gamdl` 5.0):** прямой Python API (без багов PTY/TUI, пароль и 2FA только в RAM и не сохраняются) **+** альтернативный локальный импорт `apple-auth.json` по файлу или одноразовой команде с `X-Pairing-Token`. У Apple нет OAuth для lossless ALAC/FairPlay — см. предупреждения в [SECURITY.md](SECURITY.md).
- **Подробная документация:** [DOCUMENTATION_RU.md](docs/DOCUMENTATION_RU.md) | [SECURITY.md](SECURITY.md).