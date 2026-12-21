# Daily Discovery for Navidrome 🎵

**A self-hosted Spotify Discover Weekly & Release Radar alternative for [Navidrome](https://www.navidrome.org/) / Subsonic** — powered by **ListenBrainz**, **MusicBrainz**, and modular lossless downloaders (**TIDAL**, **Yandex Music**, **Apple Music**) with a multi-user **Web Control Portal**.

[🇷🇺 Русская версия (Russian Version)](#-русская-версия) • [English Docs](docs/DOCUMENTATION_EN.md) • [Документация RU](docs/DOCUMENTATION_RU.md) • [Security Policy](SECURITY.md) • [License](LICENSE)

> **🤖 AI / Vibe-Coding Disclaimer:** This project was generated with AI assistance (vibe-coded), thoroughly reviewed, debugged, and tested by a human on a live server. It works reliably in production, though you are encouraged to keep backups (`--restore` is built in) and review settings before deploying.

![Daily Discovery Web Portal](docs/screenshot_portal.png)

---

## ✨ What It Does

1. **Automated Rotating Discovery Playlists (`Daily Discovery 1..3`)**:
   - Combines **50% your existing Navidrome library** + **50% fresh ListenBrainz CF recommendations**, plus **`LB Weekly Exploration`** and **`LB Weekly Jams`**.
   - Starred tracks in `DailyDiscovery` move to `Various`; unstarred tracks expire after `RETENTION_DAYS` or FIFO-evict when `quota_gb` (`0` = unlimited) is reached.
2. **Direct Web UI Media Downloader (TIDAL / Yandex Music / Apple Music)**:
   - Download **any track, album, artist, playlist, compilation, or ISRC** on demand into `music`, `Various`, `Various Albums`, a custom playlist/compilation folder, or a **one-click ZIP archive**.
   - Choose **Auto** or a specific plugin (`yadal`, `yamdl`, `gamdl`).
3. **Multi-User Navidrome SSO, Themes & Encryption**:
   - Three built-in UI themes in the taskbar: **Retro XP**, **Modern Light**, and **Modern Dark** (plus EN/RU switcher).
   - Per-user HKDF-SHA256 encrypted tokens/sessions (`yadal_session.enc`, `yamdl_token.enc`, `gamdl_auth.enc`), decrypted only in RAM (`/dev/shm`) during execution.
   - Users (including admins) can **Activate** or **Stop Recommendations** at any time without deleting files or affecting the server.
4. **Server-Wide Deduplication & Two-Level Library Protection**:
   - Hardlinks (`os.link`, Nextcloud-compatible) on the same filesystem, symlinks/copies across mounts, sticky-bit `1775` + SQLite `managed_files` guard.
5. **SQLite WAL, Worker Queue, Backups & Debug Tools**:
   - Non-blocking job queue, `[DL_RAW]` console output for admins, system diagnostics, and consistent **3-version SQLite backups** with `--restore`.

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

> **🤖 Дисклеймер (AI / Вайбкодинг):** Код проекта сгенерирован с помощью нейросети (вайбкоженное производство), проверен, отлажен и протестирован человеком на живом сервере — всё работает. Перед использованием в продакшене рекомендуется делать бэкапы (в `install.sh` встроены авто-бэкап и `--restore`).

### ✨ Основные возможности
- **Плейлисты `Daily Discovery 1..3`, `LB Weekly Exploration` и `LB Weekly Jams`** с переносом лайкнутых треков в `Various`, квотами (`0` = безлимит) и защитой основной библиотеки (`1775` + `managed_files`).
- **Прямое скачивание через веб-панель** плагинами `yadal`, `yamdl`, `gamdl` (в `music`, `Various`, `Various Albums`, указанную папку или **ZIP-архив**).
- **3 темы интерфейса** в панели задач (**Retro XP**, **Светлая**, **Тёмная**) и переключатель языка (**EN / RU**).
- **Шифрование сессий на диске (`HKDF-SHA256`)** и расшифровка только в RAM (`/dev/shm`), кнопки **Активировать / Остановить рекомендации** для любого пользователя и админа.
- **Подробная документация:** [DOCUMENTATION_RU.md](docs/DOCUMENTATION_RU.md) | [SECURITY.md](SECURITY.md).