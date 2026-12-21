# Daily Discovery for Navidrome 🎵

**A self-hosted Spotify Discover Weekly & Release Radar alternative for [Navidrome](https://www.navidrome.org/) / Subsonic** — powered by **ListenBrainz**, **MusicBrainz**, and modular lossless downloaders (**TIDAL**, **Yandex Music**, **Apple Music**) with a multi-user **Web Control Portal**.

[🇷🇺 Русская версия (Russian Version)](#-русская-версия) • [English Docs](docs/DOCUMENTATION_EN.md) • [Документация RU](docs/DOCUMENTATION_RU.md) • [Security Policy](SECURITY.md) • [License](LICENSE)

> **🤖 AI / Vibe-Coding Disclaimer:** This project was generated with AI assistance (vibe-coded), thoroughly reviewed, debugged, and tested by a human on a live server. It works reliably in production, though you are encouraged to keep backups (`--restore` is built in!) and review settings before deploying.

![Daily Discovery Web Portal](docs/screenshot_portal.png)

---

## ✨ What It Does

Looking for automated **Discover Weekly**, **Weekly Exploration**, or **ListenBrainz recommendations** inside **Navidrome**?
**Daily Discovery for Navidrome** automates the entire music discovery loop and gives every user on your server a retro **Windows-style Web UI**:

1. **Automated Rotating Discovery Playlists (`Daily Discovery 1..3`)**:
   - Combines **50% your existing Navidrome library** + **50% fresh ListenBrainz CF recommendations**.
   - Also syncs **ListenBrainz `LB Weekly Exploration`** and **`LB Weekly Jams`** playlists.
   - Smart feedback loop: **starred (liked)** tracks in `DailyDiscovery` are automatically moved to `Various`; unstarred tracks expire after `RETENTION_DAYS` or FIFO-evict when `quota_gb` is reached.
2. **Direct Web UI Media Downloader (TIDAL / Yandex Music / Apple Music)**:
   - Use the same Web Portal to download **any track, album, artist, playlist, compilation, or ISRC** on demand!
   - Choose destination (`music`, `Various`, `Various Albums`, custom playlist/compilation folder, or **one-click ZIP download**).
   - Supports **Auto-detection** by URL or manual provider selection (`yadal`, `yamdl`, `gamdl`).
3. **Multi-User Navidrome SSO & Isolation**:
   - Any Navidrome user (once approved by the admin in the Admin tab) logs in with their Navidrome credentials.
   - Tokens and sessions are isolated per user (`state/users/<user>/`) and encrypted at rest (`Fernet`).
   - Users can **Activate** or **Stop Recommendations** at any time without deleting files or affecting the server.
4. **Modular Lossless Downloaders (with Automatic Fallback)**:
   - **TIDAL** via [`yadal`](https://codeberg.org/tomkoid/yadal) (interactive Web UI PKCE auth)
   - **Yandex Music** via [`yamdl`](https://github.com/Stmol/yandex-music-downloader) & [`yandex-music-api`](https://github.com/MarshalX/yandex-music-api) (Web UI OAuth Device Flow)
   - **Apple Music** via [`gamdl`](https://github.com/glomatico/gamdl) (Web UI interactive auth, Widevine/Kotone, iTunes fallback)
5. **Server-Wide Deduplication & Two-Level Library Protection**:
   - Indexes existing libraries in SQLite; creates Nextcloud-compatible **hardlinks (`os.link`)** on the same filesystem (or symlinks/copies across mounts).
   - Sticky-bit `1775` permissions + SQLite `managed_files` registry guarantee **main library files are never deleted**.
6. **SQLite WAL, Worker Queue, Backups & Debug Tools**:
   - Non-blocking background job queue, live Debug mode toggle, system diagnostics, and automatic **3-version snapshots** with `--restore`.

---

## 🚀 Quick Installation

```bash
git clone https://github.com/jeiwan10/DailyDiscoveryNavidrome.git
cd DailyDiscoveryNavidrome
sudo bash install.sh
```

### Management Commands (`install.sh`)
- `sudo /opt/daily_discovery/install.sh --check` — Inspect services, SQLite DB, cron, and binaries
- `sudo /opt/daily_discovery/install.sh --dry-run` — Preview playlist rotation without downloading/deleting
- `sudo /opt/daily_discovery/install.sh --update` — Pull latest from GitHub, create backup (keeps 3), and update
- `sudo /opt/daily_discovery/install.sh --localupdate` — Update/migrate from current local directory without cloning GitHub
- `sudo /opt/daily_discovery/install.sh --restore` — Restore from one of the 3 saved backup snapshots
- `sudo /opt/daily_discovery/install.sh --reconfigure` — Re-run interactive configuration
- `sudo /opt/daily_discovery/install.sh --reniew-session` — CLI TIDAL PKCE session setup
- `sudo /opt/daily_discovery/install.sh --lang en|ru` — Switch default language
- `sudo /opt/daily_discovery/install.sh --remove` — Uninstall service (never deletes music)

## 📄 License
This project is licensed under the **MIT License** — see [LICENSE](LICENSE).
Third-party downloaders and libraries retain their respective licenses (`yadal`: GPL-3.0; `yandex-music-api`: LGPL-3.0; `yamdl` & `gamdl`: MIT).

---

<a name="-русская-версия"></a>

## 🇷🇺 Русская версия

**Self-hosted аналог Spotify Discover Weekly для [Navidrome](https://www.navidrome.org/) / Subsonic** на базе **ListenBrainz**, **MusicBrainz** и модульных lossless-загрузчиков (**TIDAL**, **Яндекс.Музыка**, **Apple Music**) с многопользовательской веб-панелью управления.

> **🤖 Дисклеймер (AI / Вайбкодинг):** Код этого проекта был сгенерирован с помощью нейросети (вайбкоженное производство), но проверен, отлажен и протестирован человеком на живом сервере — всё работает. Перед установкой в продакшен рекомендуется делать бэкапы (в `install.sh` также встроен авто-бэкап и `--restore`).

### ✨ Основные возможности
1. **Умные ротируемые плейлисты (`Daily Discovery 1..3`):**
   - 50% треков из вашей локальной библиотеки + 50% свежих рекомендаций ListenBrainz.
   - Синхронизация курируемых плейлистов **`LB Weekly Exploration`** и **`LB Weekly Jams`**.
   - Лайкнутые треки (`starred`) из `DailyDiscovery` автоматически переносятся в `Various`, а старые нелайкнутые удаляются по сроку (`RETENTION_DAYS`) или по квоте (`quota_gb`).
2. **Прямое скачивание музыки через веб-панель:**
   - Через ту же веб-морду можно в любой момент скачать трек, альбом, плейлист, сборник или ISRC с помощью подключённых плагинов (`yadal`, `yamdl`, `gamdl`).
   - Выбор назначения: `music`, `Various`, `Various Albums`, произвольная папка для плейлистов/сборников или **скачивание ZIP-архивом**.
3. **Многопользовательский режим (Navidrome SSO) и изоляция:**
   - Доступ для обычных пользователей открывается администратором в админ-вкладке.
   - Все токены зашифрованы (`Fernet`), сессии изолированы в `state/users/<user>/`.
   - Кнопки **«Активировать рекомендательный сервис»** и **«Остановить рекомендации»** позволяют любому пользователю (включая админа) ставить личные рекомендации на паузу без удаления файлов.
4. **Дедупликация и защита библиотеки:**
   - Хардлинки (`os.link`) при совпадении трека на том же разделе (совместимо с Nextcloud), права `1775` и реестр `managed_files` в SQLite гарантируют сохранность основной библиотеки.
5. **Очередь задач, Debug-режим и авто-бэкапы:**
   - SQLite WAL, очередь задач, подробный консольный лог загрузчиков для админа (`[DL_RAW]`), диагностика и хранение 3 бэкапов с откатом (`--restore`).

### Подробная документация
- [Полная документация на русском (docs/DOCUMENTATION_RU.md)](docs/DOCUMENTATION_RU.md)
- [Политика безопасности (SECURITY.md)](SECURITY.md)