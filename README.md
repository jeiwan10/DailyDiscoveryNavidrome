<div align="center">

<p>
  <img src="docs/banner.svg" alt="Daily Discovery for Navidrome" width="600" height="100">
</p>

# Daily Discovery for Navidrome 🎵

**A self-hosted Spotify / Apple Music / Yandex Music / Tidal Discover Weekly & Release Radar alternative for [Navidrome](https://www.navidrome.org/) / Subsonic** — powered by **ListenBrainz**, **MusicBrainz**, and pluggable media providers (**TIDAL**, **Yandex Music**, **Apple Music**, **Deezer**, **Qobuz**, **yt-dlp - YouTube, SoundCloud, Bandcamp**) with a multi-user **Web Control Portal** and standalone **`--downloaders-only`** mode.

<p>
  <a href="docs/DOCUMENTATION_EN.md"><img src="https://img.shields.io/badge/Docs-English-a8c7fa?style=flat-square&labelColor=f3f6fc" alt="English Docs"></a>
  <a href="#-русская-версия"><img src="https://img.shields.io/badge/Русский-в_этом_файле-c2e7ff?style=flat-square&labelColor=f3f6fc" alt="Russian Version"></a>
  <a href="docs/DOCUMENTATION_RU.md"><img src="https://img.shields.io/badge/Документация-RU-d3e3fd?style=flat-square&labelColor=f3f6fc" alt="Документация RU"></a>
  <a href="https://github.com/jeiwan10/DailyDiscoveryNavidrome/releases"><img src="https://img.shields.io/github/v/release/jeiwan10/DailyDiscoveryNavidrome?style=flat-square&labelColor=f3f6fc&color=a8c7fa" alt="Latest Release"></a>
  <a href="https://github.com/jeiwan10/DailyDiscoveryNavidrome/commits/main"><img src="https://img.shields.io/github/last-commit/jeiwan10/DailyDiscoveryNavidrome/main?style=flat-square&labelColor=f3f6fc&color=c2e7ff" alt="Last Commit"></a>
  <a href="SECURITY.md"><img src="https://img.shields.io/badge/Security-UUID--First_%2B_Strict_CSP-d6eadf?style=flat-square&labelColor=f3f6fc" alt="Security"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-GPL--3.0-eac4d5?style=flat-square&labelColor=f3f6fc" alt="License"></a>
  <img src="https://img.shields.io/badge/Python-3.10%2B-fde2e4?style=flat-square&labelColor=f3f6fc" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/FastAPI_%2B_SQLite_WAL-e2ece9?style=flat-square&labelColor=f3f6fc" alt="FastAPI + SQLite WAL">
  <img src="https://img.shields.io/badge/UI_Themes-5_Responsive-cddafd?style=flat-square&labelColor=f3f6fc" alt="5 Themes">
</p>

[🇬🇧 English](#what-it-does-in-plain-words) • [🇷🇺 Русская версия](#-русская-версия) • [📘 Technical Docs EN](docs/DOCUMENTATION_EN.md) • [📘 Техническая документация RU](docs/DOCUMENTATION_RU.md) • [🔐 Security Policy](SECURITY.md)

</div>

> [!NOTE]
> **🤖 Human & AI Co-Engineering Disclaimer:** This project was originally designed with AI assistance and thoroughly audited, hardened, refined, and verified in production Linux environments by human engineers. Always keep backups (`--restore` with optional AES-256-CBC passphrase encryption is built into `install.sh`).

> [!WARNING]
> **⚖️ Legal & Service Terms Notice:** Daily Discovery is **NOT** a DRM circumvention tool, protection bypass utility, or Terms-of-Service violator. It is a self-hosted media orchestration hub for Navidrome with optional adapters for external utilities (`yadal`, `yamdl`, `gamdl`, `streamrip`, `yt-dlp`, and optional `yamdl_native` plugin). Connecting third-party streaming services **may violate** their Terms of Service and could cause token revocation or account restrictions. **Where possible**, use secondary accounts. See [SECURITY.md](SECURITY.md).

---

## 🌟 What It Does in Plain Words

Daily Discovery brings automated discovery playlists to your self-hosted Navidrome server:
1. **Understands your taste:** Connects to **ListenBrainz** and uses Collaborative Filtering to discover tracks matching your listening habits.
2. **Reuses what you already have:** If recommended songs exist in your library, they are instantly reused via Copy-on-Write clones (`reflink`), hardlinks, symlinks, or independent copies without re-downloading.
3. **Pulls missing recommendations:** Missing tracks are downloaded via authenticated lossless adapters (**TIDAL**, **Yandex Music**, **Apple Music**, **Deezer**, **Qobuz**, **yt-dlp - YouTube, SoundCloud, Bandcamp**) directly into your `DailyDiscovery` directory.
4. **Builds rotating playlists:** Automatically updates three rotating discovery slots (`Daily Discovery 1..3`) plus weekly playlists (`LB Weekly Exploration`, `LB Weekly Jams`).
5. **Smart feedback loop:**
   - Star a track in Navidrome (heart icon) — Daily Discovery automatically moves it to your permanent `Various` collection.
   - Leave it unstarred — it expires after retention days or gets evicted FIFO when your personal storage quota is reached.
6. **Nextcloud integration:** Optional automated `occ files:scan` ensures all changes show up in your Nextcloud instance immediately.

---

<details>
<summary><b>📋 What to Prepare Before Installation (Checklist & Requirements)</b></summary>

| Requirement | Full Mode (`APP_MODE="full"`) | Standalone Mode (`--downloaders-only`) | Details & How to Configure |
|---|:---:|:---:|---|
| **Linux OS** | Required (Debian 12+, Ubuntu 22.04+, Arch, Fedora) | Required | Root privileges (`sudo`) via SSH or console |
| **Navidrome Server** | Required | Not required | Existing Navidrome installation (systemd unit or Docker container) |
| **Navidrome Admin** | Required | Not required | User and password used in RAM once to generate Subsonic API token & salt |
| **ListenBrainz Account** | Required for recommendations | Not required | Free account at [listenbrainz.org](https://listenbrainz.org/) -> Profile -> User Token |
| **Music Directory** | Required (e.g. `/srv/music`) | Required | Target directory on disk set to `1775` permissions |
| **TIDAL Account** | Optional | Optional | For FLAC / Hi-Res downloads via official PKCE OAuth (`yadal`) |
| **Yandex Music Account** | Optional | Optional | For FLAC / MP3 downloads via official Device Flow (`yamdl` / `yamdl_native`) |
| **Apple Music Account** | Optional | Optional | For ALAC / AAC downloads via direct API or local `apple-auth.json` pairing (`gamdl`) |
| **Deezer Account (ARL)** | Optional | Optional | For FLAC / MP3 downloads via `streamrip` in isolated mini-venv |
| **Qobuz Account (Token)** | Optional | Optional | For Hi-Res / CD FLAC / MP3 320 via `streamrip` in isolated mini-venv (`user_id` + `user_auth_token`) |
| **yt-dlp** | Optional | Optional | For YouTube Music, SoundCloud, Bandcamp, and YouTube video in ZIP |
| **Nextcloud (occ)** | Optional | Optional | If your music directory is hosted inside Nextcloud (e.g. `php /var/www/nextcloud/occ`) |

</details>

---

## 🚀 Quick Installation

```bash
git clone https://github.com/jeiwan10/DailyDiscoveryNavidrome.git
cd DailyDiscoveryNavidrome

# Full Mode: Navidrome SSO + ListenBrainz + Rotations + Downloaders
sudo bash install.sh

# Or Standalone Mode: Downloader portal, catalog search, ZIP downloads & Nextcloud only
sudo bash install.sh --downloaders-only
```

The interactive installer guides you through:
1. Interface language selection (**en** or **ru**).
2. Unprivileged service user selection (e.g. `navidrome` or `www-data`).
3. Connecting Navidrome Subsonic credentials and ListenBrainz token.
4. Setting up downloaders with integrity verification (`SHA256SUMS`).
5. Configuring the Nginx reverse proxy block with strict **Content-Security-Policy (CSP)** and rate limits.

---

<details>
<summary><b>🖥️ User Interface Overview & Every Button Explained</b></summary>

### Desktop & Taskbar Shortcuts
- **Nextcloud / Navidrome / Streaming links:** Direct shortcuts to your cloud, player, and music providers.
- **Guide:** Opens this comprehensive user manual in an integrated modal window across all 5 themes.
- **(?) Help Tooltips:** Hover on desktop (or tap on mobile) on any `(?)` button to see an explanation of that setting.

---

### Tab 1: Control
- **Discovery Status & Quota:** Shows real-time disk consumption, active quota bar, and API integration badges.
- **Playlist parameters (Collapsible):**
  - `Tracks per playlist`: Target number of songs per playlist (default: 150).
  - `Max per artist`: Maximum tracks from the same artist (0 = unlimited).
  - `Own / Recs ratio`: Centered slider controlling the balance between familiar library tracks and new discoveries.
  - `Increase playlist uniqueness`: Checks the other two `Daily Discovery` playlists before building a slot (scans 100% of your library via paginated `search3(query="")`), keeps local tracks strictly unique where library size allows, and targets at least 50% (rounded up, e.g. 75 own / 38 unique recs / 37 flexible for 150 at 50/50) unique recommendations.
  - `Save parameters`: Saves your custom settings (clamped non-destructively to server admin limits).
- **Playlist Action Buttons:**
  - `Rebuild playlist`: Rotates the oldest idle playlist slot (1, 2, or 3) in the background.
  - `Initialize all 3 (--init)`: Generates all three discovery playlists from scratch.
  - `Preview (--dry-run)`: Simulates playlist rotation and logs decisions without modifying files.
  - `Rebuild (local only)`: Rebuilds playlists strictly from existing library files without downloading new tracks.
  - `Sync LB Weekly`: Forces an immediate sync of `LB Weekly Exploration` and `LB Weekly Jams` (downloading missing tracks if enabled in Profile).
- **Nextcloud Scan:** Triggers asynchronous `occ files:scan` for `all`, `music`, `Various`, `Various Albums`, or `DailyDiscovery`.
- **Active Tasks & Queues:** Live task cards showing queue position, percentage bar, stage detail, and cancellation buttons.

---

### Tab 2: Profile & Storage
- **ListenBrainz User & Token:** Connects your personal ListenBrainz profile for recommendations.
- **Downloader priority:** Dynamic ranked priority dropdowns (up to 6 slots matching installed modules) with an option to set any slot to `Disabled` to completely exclude that provider from automated downloads (uninstalled providers are hidden automatically).
- **Sync Weekly Exploration/Jams:** Automatically creates and updates ListenBrainz weekly playlists.
- **Download missing Weekly tracks:** Downloads missing songs from `LB Weekly Exploration` / `Jams` into `DailyDiscovery`.
- **Recommendation Service Activation:**
  - `Activate Recommendation Service`: Prepares `DailyDiscovery`, `Various`, and `Various Albums` inside your library (`1775` sticky bit) with two-level protection.
  - `Stop Recommendations`: Pauses automated rotations while keeping all your files completely intact.
- **Change Local Password (Standalone Mode):** Allows changing your local account password.
- **Storage Folders (Admin):** Configure absolute root paths and Nextcloud OCC profile presets.

---

### Tab 3: LB Warm-Up
An isolated background engine that teaches ListenBrainz your music taste without blocking downloads:
- **Import Track List:** Paste any text list (`Artist - Title` or `Artist - Album - Title`).
- **Upload Playlist File:** Upload `.m3u`, `.m3u8`, `.txt`, `.csv`, or `.json` playlists (up to 5 MB).
- **Import Favorites (Liked Tracks):** One-click import of liked songs directly from **Navidrome**, **TIDAL**, or **Yandex Music**.

---

### Tab 4: Downloaders Auth
All credentials are encrypted per user with HKDF-SHA256 (bound to immutable UUID `user_id`) and stored in `state/users/id_<user_id>/`:
- **TIDAL (yadal):** Interactive PKCE OAuth login. Click `Start TIDAL PKCE Auth`, sign in on the official TIDAL page, and submit the redirect URL.
- **Yandex Music (yamdl):** Official Device Flow. Click `Start Yandex Device Auth`, visit `ya.ru/device`, and enter the displayed 6-character code.
  - *Optional Proxy:* Expand the proxy block to configure personal `http://`, `https://`, or `socks5://` proxy for Yandex Music.
- **Apple Music (gamdl):**
  - *Option B (Direct API):* Sign in with Apple ID and password (2FA code prompted in UI, processed in server RAM only).
  - *Option A (Local PC import):* Generate a one-time pairing command to log in on your own PC, then import `apple-auth.json`.
  - *Verify session:* Tests your saved session and checks active subscription status.
- **Deezer (streamrip):** ARL cookie authorization. Click `How to get ARL` in UI for browser DevTools guide, save and verify subscription tier (FLAC 16/44.1 or MP3 fallback). Session is encrypted in `deezer_arl.enc` and passed via ephemeral `/dev/shm` `config.toml` (`--no-db`).
- **Qobuz (streamrip):** Token authorization (`user_id` + `user_auth_token`, plus optional custom `app_id`/`secrets`). Click `How to get token` in UI for browser DevTools guide. Choose max quality (`4` = 24/192, `3` = 24/96, `2` = CD 16/44.1, `1` = MP3 320) and lossy policy (`auto`/`yes`/`no`). Fallback from Hi-Res down to CD 16/44.1 happens automatically without prompting. Encrypted in `qobuz_auth.enc` and passed via ephemeral `/dev/shm` `config.toml` (`--no-db`).
- **yt-dlp (YouTube Music / SoundCloud / Bandcamp / YouTube):** Public music and videos work without login. Upload optional `cookies.txt` with auto-domain merge (`bandcamp`, `soundcloud`, `youtube`) without overwriting other services. Optional HTTP/SOCKS5 proxy with SSRF protection.

---

### Window 2: Media Downloader & Search
- **Advanced: Search in service:**
  - Select service (**TIDAL**, **Yandex Music**, **Apple Music**, **Deezer**, **Qobuz**, **yt-dlp - YouTube, SoundCloud, Bandcamp**), choose **Track** or **Album**, type query, and search.
  - Click **Download** on any result to pre-fill the form and start downloading immediately.
- **Direct Download Form:**
  - `Provider`: Auto-detected from URL, or manually selected (TIDAL, Yandex, Apple Music, Deezer, Qobuz, yt-dlp).
  - `Media mode (yt-dlp only)`: Audio only, Video: separate streams (0% CPU; single video streams are downloaded directly without `.zip`, playlists are packed into ZIP with `merge_instructions.txt`), or Video: remuxed single file (`-c copy` into MKV/MP4 downloaded directly without `.zip`).
  - `URL or ID`: Paste album/track link from TIDAL, Yandex, Apple Music, Deezer, Qobuz, YouTube, SoundCloud, Bandcamp, or enter `isrc:...` (resolved to a song URL via Apple Music / `gamdl`).
  - `Folder (optional)`: Custom subfolder name inside your destination.
  - `Destination`: Choose `Various`, `Various Albums`, `music`, or `Download (file for track / ZIP for album)` (single tracks and single remuxed videos download directly without `.zip`; albums, playlists, and multi-track sets pack into multipart ZIP).
- **Multipart ZIP Archives:** Large downloads are automatically split into manageable parts (e.g. 1.8 GB). Each part can be downloaded with a single click via secure temporary cookies and cleaned up afterwards with `Delete archive`.
- **Yandex Music Lossy Policy (`auto` / `yes` / `no`):** In Downloaders Auth -> Yandex Music, choose *Download lossy if no lossless*: `Automatically` (default: scheduled runs download best available without prompting; manual UI downloads ask **once** if lossless is missing (when `yamdl_native` is enabled; pre-submit prompt applies to playlists), resuming via `resume_from_idx`), `Yes` (never asks, falls back to max lossy), or `No` (never asks, strictly skips tracks without lossless).
- **Safe Task Cancellation:** Stopping an active download gives you the option to keep or delete partially downloaded files.

---

### Window 3: Execution Log
Server log viewer with UTC to local timezone conversion, level filtering (ALL, DEBUG, ERROR), strict UUID user log isolation, manual refresh (with optional 30-minute auto-refresh toggle), and one-click copy or download.

</details>

---

<details>
<summary><b>⚙️ Admin Panel Overview & Server Management</b></summary>

The **Admin** tab is available exclusively to administrators:
- **Diagnostics & Debug Mode:** Toggle verbose runtime logging and run environmental checks (`systemctl`, `journalctl`, lock statuses).
- **Global Playlist Limits:** Set server-wide non-destructive boundaries for users:
  - `Max tracks per playlist`: Upper limit on playlist track count.
  - `Max per artist`: Upper limit on tracks per artist.
  - `Max new/recs share (%)`: Ceiling on the recommendations share to guarantee minimum own-library representation.
- **Cache Prefetcher:**
  - `Full run interval`: Interval in hours (`1..168`, default 12h) between complete MusicBrainz cache prefetch cycles across all users.
  - `Run Now (--force)`: Triggers immediate non-blocking prefetch run.
- **Space Saving & Cross-User Libraries:** Configure whether recommendations can reuse matching tracks from other users' libraries, with space-saving link options (Copy-on-Write `reflink` via Linux `FICLONE` on Btrfs/XFS, or `hardlink`, or independent `copy`) and live filesystem compatibility checking.
- **Global Server Nextcloud OCC:** Set default system `occ` command and define named presets (e.g. `nc2=docker exec -u www-data nc2 php /var/www/html/occ`).
- **Users, SSO, Quotas & Storage:** Manage user quotas, enable/disable SSO with queued/running task cancellation, bind unbound Navidrome IDs, review disk usage, and inspect bound Navidrome libraries.
- **Playlist Auto-Build Schedule:** Enable/disable automatic builds, set interval (`1..30` days) and random jitter window (`0..48` hours).
- **Server Download & ZIP Limits:** Configure max ZIP part size, max job size, max files per job, total ZIP budget, and minimum free disk reserve.
- **yt-dlp Updates & Global Limits:** Inspect SHA-256/GPG/JS runtime status, trigger root updater via `systemd.path`, and cap video/audio sizes and playlist items.
- **User Storage Permissions (`1775`):** Saving quota, SSO, or playlist limits does not touch filesystem permissions; use the explicit *Apply/re-apply 1775 folder permissions* toggle when reconfiguring directories (new mounts are auto-added to systemd `ReadWritePaths=` during `install.sh --update`).
- **Downloader Proxy Policy:** Control whether non-admin users may configure private, loopback, or LAN proxies for Yandex Music and `yt-dlp` (blocked by default against SSRF).
- **Jobs Tab & Task Auto-Cleanup:** Filter (by User, Type, Status), sort, safely stop active downloads, or delete terminal task records across all users (via Enter-confirmed UI modal), and configure separate retention days for successful (default 30d, min 10d) vs failed/cancelled tasks (default 60d, min 10d).
- **Local Administrator (Downloaders-Only Mode):** Standalone mode operates as a single-admin appliance (Variant 2). To use multiple users and playlists, upgrade to Navidrome mode via `sudo bash install.sh --update --activate-navidrome`.

</details>

---

<details>
<summary><b>🛠️ CLI Management Commands (install.sh)</b></summary>

| Command | Action |
|---|---|
| `sudo bash install.sh --check` | Verify systemd units, timer, cron, database integrity, binaries, and listening port |
| `sudo bash install.sh --dry-run` | Run rotation simulation without writing or deleting any files |
| `sudo bash install.sh --update` | Fetch latest `main` branch snapshot, stop services under maint lock, create encrypted backup (fail-closed without TTY unless `--allow-plaintext-backup`), update, verify dependencies, reload |
| `sudo bash install.sh --update --activate-navidrome` | Upgrade standalone deployment to full Navidrome SSO (re-encrypts tokens automatically) |
| `sudo bash install.sh --reset-admin-password` | Reset local administrator password in `--downloaders-only` mode |
| `sudo bash install.sh --restore` | Interactive restore from saved snapshots (supports `.tar.gz.enc`, `.tar.gz`, and legacy dirs) |
| `sudo bash install.sh --reconfigure` | Re-run interactive configuration without fetching updates |
| `sudo bash install.sh --localupdate` | Update from the current local directory checkout (with backup & rollback) |
| `sudo bash install.sh --renew-session` | Interactive CLI TIDAL PKCE login (alias: `--reniew-session`; encrypts to `yadal_session.enc`) |
| `sudo bash install.sh --lang ru` | Switch interface and log language (`en` or `ru`) |
| `sudo bash install.sh --remove` | Cleanly uninstall app and units (never deletes music files or backups) |

</details>

---

## ⚖️ Mode & Provider Comparison

| Feature / Aspect | Full Mode (`APP_MODE=full`) | Downloaders-Only (`--downloaders-only`) |
|---|:---:|:---:|
| **Authentication** | Navidrome SSO (UUID `user_id` PK + external ID binding) | Built-in local `scrypt` + SHA-256 sessions (Single Admin) |
| **Playlists (`Daily Discovery 1..3`, Weekly)** | ✅ Enabled (per-user parameters + admin limits) | ➖ Disabled |
| **ListenBrainz Warm-Up & MB Prefetch** | ✅ Enabled (isolated worker + 12h cycle) | ➖ Disabled |
| **Downloader, Search & Multipart ZIP** | ✅ Enabled | ✅ Enabled |
| **Storage Setup (`1775`) & Nextcloud `occ`** | ✅ Enabled | ✅ Enabled |
| **Upgrade Path** | — | ✅ `install.sh --update --activate-navidrome` |

| Provider | Auth Method | Web Search | LB Favorites Import | Lossless | Key Security / ToS Notes |
|---|---|---|---|---|---|
| **TIDAL (`yadal`)** | PKCE OAuth (`pty`) | ✅ TIDAL API | ✅ Favorites API | ✅ FLAC / Hi-Res | Session encrypted in RAM (`/dev/shm`); no hardcoded `TIDAL_TOKEN` |
| **Yandex Music (`yamdl` / `yamdl_native`)** | OAuth Device Flow | ✅ `yandex-music-api` | ✅ Liked Tracks | ✅ FLAC / MP3 | Optional `yamdl_native` plugin downloads in RAM without `--token` in `/proc`; optional HTTP/SOCKS5 proxy |
| **Apple Music (`gamdl`)** | Direct API (RAM) or local `apple-auth.json` | ✅ iTunes Search API | ➖ Upload playlist file | ✅ ALAC / AAC | Paced download (`--concurrent-downloads 1`); prefer local `apple-auth.json` pairing |
| **Deezer (`streamrip`)** | ARL cookie | ✅ Deezer API / ISRC | ➖ Upload playlist file | ✅ FLAC / MP3 | Installed in isolated mini-venv `plugins/streamrip/venv/`; ephemeral `/dev/shm` `config.toml` |
| **Qobuz (`streamrip`)** | `user_id` + `user_auth_token` | ✅ `QobuzClient` API | ➖ Upload playlist file | ✅ Hi-Res / CD FLAC / MP3 320 | Same isolated mini-venv `plugins/streamrip/venv/`; ephemeral `/dev/shm` `config.toml`; auto fallback down to CD 16/44.1 |
| **yt-dlp** | None (public) / `cookies.txt` | ✅ YouTube Music, SoundCloud, Bandcamp | ➖ Upload playlist file | ➖ Lossy (Opus/AAC/MP3) / FLAC on Bandcamp | Standalone binary in `plugins/ytdlp/`; weekly root updater + GPG check; separate video streams (0% CPU) |

---

## 🎨 5 Responsive UI Themes

All themes persist **per user** in SQLite (`users.ui_theme`) and display the **version + commit SHA** in the footer and drawer.

- **Retro XP:** Windows XP desktop with floating, draggable, minimizable windows and bottom taskbar.
- **Material Light:** Clean Google Material You (M3) design tokens, outlined inputs, pill buttons, tonal cards, and 2-column desktop layout.
- **Material Dark:** Dark Material You palette using tonal elevation, paired with natural scroll chaining.
- **Metro Light:** Flat typography-first design inspired by Windows Phone and Windows 8. Live status tiles and panorama layout.
- **Y2K / Aero:** Early-2000s Winamp + Frutiger Aero parody featuring glossy gradients, 3D gel buttons, and CRT log box.

---

## 📄 License
Licensed under the **GPL-3.0** — see [LICENSE](LICENSE).  
Third-party components retain their own licenses: `yadal` (GPL-3.0, [licenses/yadal.txt](licenses/yadal.txt), upstream `codeberg.org/tomkoid/yadal` commit `683d16b6bd88`), `yandex-music-api` (LGPL-3.0, [licenses/yandex-music-api.txt](licenses/yandex-music-api.txt)), `streamrip` (GPL-3.0-only, [licenses/streamrip.txt](licenses/streamrip.txt)), `yt-dlp` (Unlicense, [licenses/yt-dlp.txt](licenses/yt-dlp.txt)), `ytmusicapi` (MIT, [licenses/ytmusicapi.txt](licenses/ytmusicapi.txt)), `DailyDiscoveryNavidrome-yamdl-native` (GPL-3.0, [licenses/yamdl-native.txt](licenses/yamdl-native.txt)), `yamdl` and `gamdl` (MIT).

---

<a name="-русская-версия"></a>

## 🇷🇺 Русская версия

<div align="center">

# Daily Discovery для Navidrome 🎵

**Self-hosted аналог Discover Weekly и Release Radar из Spotify / Apple Music / Яндекс Музыки / Tidal для [Navidrome](https://www.navidrome.org/) / Subsonic** на базе **ListenBrainz**, **MusicBrainz** и подключаемых загрузчиков (**TIDAL**, **Яндекс.Музыка**, **Apple Music**, **Deezer**, **Qobuz**, **yt-dlp - YouTube, SoundCloud, Bandcamp**) с многопользовательской веб-панелью управления и автономным режимом **`--downloaders-only`**.

</div>

> [!NOTE]
> **🤖 Дисклеймер о совместной разработке:** Проект изначально спроектирован при участии нейросетей и тщательно проверен, доработан, защищён и протестирован инженерами на живых серверах Linux. Рекомендуется делать бэкапы (в `install.sh` встроен механизм `--restore` с опциональным шифрованием AES-256-CBC по паролю).

> [!WARNING]
> **⚖️ Предупреждение о правилах сервисов:** Daily Discovery **НЕ является** средством обхода DRM, систем защиты или нарушителем правил сервисов. Это self-hosted оркестратор медиатеки Navidrome с опциональными адаптерами к внешним утилитам (`yadal`, `yamdl`, `gamdl`, `streamrip`, `yt-dlp` и плагину `yamdl_native`). Использование сторонних клиентов **может нарушать** правила стриминговых платформ и привести к отзыву токенов или ограничениям аккаунта. **По возможности** используйте отдельные аккаунты. Подробнее — в [SECURITY.md](SECURITY.md).

---

## 🌟 Как это работает простыми словами

Daily Discovery переносит привычный опыт персональных рекомендаций Spotify в ваш личный музыкальный сервер Navidrome:
1. **Анализирует ваш вкус:** Подключается к **ListenBrainz** и на основе истории ваших прослушиваний строит персональные рекомендации через Collaborative Filtering.
2. **Использует то, что уже есть:** Если рекомендованные треки уже есть в вашей медиатеке, они мгновенно связываются через CoW-клоны (`reflink`), хардлинки, симлинки или копируются без повторного скачивания из сети.
3. **Скачивает недостающее:** Новые треки автоматически загружаются через авторизованные адаптеры (**TIDAL**, **Яндекс.Музыка**, **Apple Music**, **Deezer**, **Qobuz**, **yt-dlp - YouTube, SoundCloud, Bandcamp**) прямо в вашу папку `DailyDiscovery`.
4. **Формирует ротируемые плейлисты:** Создаёт в Navidrome три сменяющих друг друга плейлиста (`Daily Discovery 1..3`) и еженедельные плейлисты (`LB Weekly Exploration`, `LB Weekly Jams`).
5. **Поддерживает порядок в библиотеке (обратная связь):**
   - Песня понравилась? **Поставьте ей лайк в Navidrome** (сердечко) — Daily Discovery автоматически перенесёт файл в постоянную папку `Various`.
   - Не лайкнули? Файл удалится по истечении срока хранения или при исчерпании личной дисковой квоты.
6. **Синхронизация с Nextcloud:** Опциональное автоматическое сканирование через `occ files:scan` гарантирует, что все новые и перемещённые треки сразу появятся в Nextcloud.

---

<details>
<summary><b>📋 Что подготовить перед установкой (Чек-лист и требования)</b></summary>

| Требование | Полный режим (`APP_MODE="full"`) | Автономный режим (`--downloaders-only`) | Где взять / Как настроить |
|---|:---:|:---:|---|
| **ОС Linux** | Обязательно (Debian 12+, Ubuntu 22.04+, Arch, Fedora) | Обязательно | Доступ с правами `sudo` по SSH или в консоли |
| **Сервер Navidrome** | Обязательно | Не требуется | Работающий Navidrome (systemd служба или контейнер Docker) |
| **Администратор Navidrome** | Обязательно | Не требуется | Логин и пароль (используются один раз в RAM для создания токена и соли Subsonic API) |
| **Аккаунт ListenBrainz** | Обязательно для рекомендаций | Не требуется | Бесплатный аккаунт на [listenbrainz.org](https://listenbrainz.org/) -> Profile -> User Token |
| **Папка с музыкой** | Обязательно (например `/srv/music`) | Обязательно | Папка на диске, доступная пользователю службы (права `1775`) |
| **Аккаунт TIDAL** | Опционально | Опционально | Для скачивания FLAC / Hi-Res через официальный вход PKCE (`yadal`) |
| **Аккаунт Яндекс.Музыки** | Опционально | Опционально | Для скачивания FLAC / MP3 через официальный Device Flow (`yamdl` / `yamdl_native`) |
| **Аккаунт Apple Music** | Опционально | Опционально | Для скачивания ALAC / AAC через прямой API или импорт `apple-auth.json` (`gamdl`) |
| **Аккаунт Deezer (ARL)** | Опционально | Опционально | Для скачивания FLAC / MP3 через `streamrip` в изолированном мини-venv |
| **Аккаунт Qobuz (токен)** | Опционально | Опционально | Для Hi-Res / CD FLAC / MP3 320 через `streamrip` в изолированном мини-venv (`user_id` + `user_auth_token`) |
| **yt-dlp** | Опционально | Опционально | Для YouTube Music, SoundCloud, Bandcamp и видео YouTube в ZIP |
| **Nextcloud (occ)** | Опционально | Опционально | Если папка с музыкой подключена к Nextcloud (например `php /var/www/nextcloud/occ`) |

</details>

---

## 🚀 Быстрая установка

```bash
git clone https://github.com/jeiwan10/DailyDiscoveryNavidrome.git
cd DailyDiscoveryNavidrome

# Полный режим: Navidrome SSO + ListenBrainz + Ротации + Загрузчики
sudo bash install.sh

# Автономный режим: только веб-панель загрузчика, поиск, ZIP и Nextcloud
sudo bash install.sh --downloaders-only
```

Интерактивный установщик поэтапно запросит:
1. Выбор языка интерфейса (**ru** или **en**).
2. Выбор системного пользователя службы (например `navidrome` или `www-data`).
3. Подключение к Navidrome и токен ListenBrainz.
4. Настройку загрузчиков с проверкой контрольных сумм (`SHA256SUMS`).
5. Настройку проксирования Nginx со строгим заголовком **CSP** и защитой rate limit.

---

<details>
<summary><b>🖥️ Обзор интерфейса пользователя и описание каждой кнопки</b></summary>

### Ярлыки на рабочем столе и панели задач
- **Ссылки на Nextcloud / Navidrome / Стриминги:** Быстрый переход в облако, плеер и стриминговые сервисы.
- **Инструкция:** Открывает это руководство во встроенном всплывающем окне во всех 5 темах и на мобильных устройствах.
- **Подсказки (?):** Наведите курсор на десктопе (или нажмите на смартфоне) на любой знак `(?)` для получения краткой справки по полю или кнопке.

---

### Вкладка 1: Управление
- **Статус и квота:** Отображает текущее использование диска, полосу квоты и статус интеграций.
- **Параметры сборки плейлистов (Сворачиваемый блок):**
  - `Треков в плейлисте`: Размер каждого ротируемого плейлиста (по умолчанию: 150).
  - `Макс. на артиста`: Ограничение числа песен одного исполнителя в плейлисте (0 = без ограничений).
  - `Своя / Рекомендации`: Центрированный слайдер соотношения знакомых треков из медиатеки и новых открытий.
  - `Повысить уникальность плейлистов`: Перед сборкой слота проверяет два других плейлиста `Daily Discovery` (полный проход библиотеки через `search3(query="")`), выбирает уникальные локальные треки и резервирует не менее 50% (с округлением вверх, например для 150 при 50/50: 75 своих / 38 уник. рек. / 37 гибких) уникальных рекомендаций.
  - `Сохранить параметры`: Сохраняет персональные настройки (мягко ограничиваются лимитами администратора).
- **Кнопки управления плейлистами:**
  - `Пересобрать плейлист`: Запускает фоновое обновление самого старого свободного слота (1, 2 или 3).
  - `Инициализировать все 3 (--init)`: Заполняет все три плейлиста рекомендаций одновременно.
  - `Предпросмотр (--dry-run)`: Симулирует сборку плейлиста и записывает план в лог без скачивания и удаления файлов.
  - `Обновить только из локальных файлов`: Собирает плейлисты строго из имеющихся локальных треков без загрузки из сети.
  - `Обновить LB Weekly`: Принудительная сборка только плейлистов `LB Weekly Exploration` и `LB Weekly Jams` (со скачиванием недостающих треков, если включено в Профиле).
- **Сканирование Nextcloud:** Запуск асинхронного сканирования `occ files:scan` для `all`, `music`, `Various`, `Various Albums` или `DailyDiscovery`.
- **Активные задачи и очереди:** Карточки выполняемых задач с отображением позиции в очереди, процента, этапа и кнопками отмены.

---

### Вкладка 2: Профиль и папки
- **Пользователь и токен ListenBrainz:** Привязка профиля ListenBrainz для получения персональных рекомендаций.
- **Приоритет загрузчиков:** Динамические выпадающие списки приоритета (до 6 слотов под установленные модули) с возможностью выбора «Отключен» для полного исключения сервиса из автоматических загрузок (неустановленные модули скрываются автоматически).
- **Синхронизация Weekly Exploration/Jams:** Включение автоматического создания еженедельных плейлистов ListenBrainz.
- **Скачивать недостающие для Weekly:** Загружает отсутствующие в библиотеке треки из `LB Weekly Exploration` / `Jams` в папку `DailyDiscovery`.
- **Активация рекомендательного сервиса:**
  - `Активировать рекомендательный сервис`: Создаёт и настраивает папки `DailyDiscovery`, `Various` и `Various Albums` с правами `1775` и двухступенчатой защитой.
  - `Остановить рекомендации`: Приостанавливает фоновую ротацию плейлистов без удаления файлов.
- **Смена локального пароля (Автономный режим):** Обновление пароля текущего локального аккаунта.
- **Папки хранения и подтверждение (Админ):** Настройка корневых путей на диске и пресетов Nextcloud OCC.

---

### Вкладка 3: Прогрев LB
Изолированный фоновый модуль для обучения алгоритма ListenBrainz вашему музыкальному вкусу:
- **Импорт списка треков:** Вставка текстового списка (`Исполнитель - Трек` или `Исполнитель - Альбом - Трек`).
- **Загрузить файл плейлиста:** Загрузка файлов `.m3u`, `.m3u8`, `.txt`, `.csv` или `.json` (до 5 МБ).
- **Выгрузить любимое (лайки):** Импорт треков с отметкой «Мне нравится» напрямую из **Navidrome**, **TIDAL** или **Яндекс.Музыки**.

---

### Вкладка 4: Загрузчики
Все токены и сессии шифруются индивидуально ключом HKDF-SHA256 (привязаны к неизменяемому UUID `user_id`) в `state/users/id_<user_id>/`:
- **TIDAL (yadal):** Интерактивная авторизация PKCE OAuth. Нажмите `Авторизация TIDAL (PKCE)`, войдите на сайте TIDAL и вставьте полученную ссылку перенаправления.
- **Яндекс.Музыка (yamdl):** Официальный Device Flow. Нажмите `Авторизация Яндекс.Музыки`, перейдите на `ya.ru/device` и введите отображённый 6-значный код.
  - *Опциональный прокси:* Разверните блок прокси для ввода персонального адреса `http://`, `https://` или `socks5://`.
- **Apple Music (gamdl):**
  - *Вариант B (Прямой API):* Вход по Apple ID и паролю (код 2FA запрашивается прямо в интерфейсе, данные обрабатываются только в RAM).
  - *Вариант A (Импорт с ПК):* Генерация одноразовой команды для авторизации на своём компьютере с последующей загрузкой `apple-auth.json`.
  - *Проверить сессию:* Проверка валидности сохранённой сессии и активности подписки.
- **Deezer (streamrip):** Вход по cookie ARL. Нажмите `Как получить ARL` в UI для пошаговой инструкции, сохраните и проверьте статус тарифа (FLAC 16/44.1 или откат на MP3). Токен шифруется в `deezer_arl.enc` и передаётся через временный `/dev/shm` `config.toml` (`--no-db`).
- **Qobuz (streamrip):** Вход по `user_id` и `user_auth_token` (+ опциональные `app_id`/`secrets`). Нажмите `Как получить токен` в UI для инструкции. Выбор макс. качества (`4` = 24/192, `3` = 24/96, `2` = CD 16/44.1, `1` = MP3 320) и политики lossy (`auto`/`yes`/`no`). Откат от Hi-Res до CD 16/44.1 происходит автоматически без вопросов. Данные шифруются в `qobuz_auth.enc` и передаются через временный `/dev/shm` `config.toml` (`--no-db`).
- **yt-dlp (YouTube Music / SoundCloud / Bandcamp / YouTube):** Публичные треки и видео работают без входа. Доступна загрузка `cookies.txt` с автоматическим объединением по доменам (`bandcamp`, `soundcloud`, `youtube`) без перезаписи других сервисов. Поддерживается персональный HTTP/SOCKS5 прокси.

---

### Окно 2: Загрузчик и поиск
- **Дополнительно: поиск по сервису:**
  - Выберите сервис (**TIDAL**, **Яндекс.Музыка**, **Apple Music**, **Deezer**, **Qobuz**, **yt-dlp - YouTube, SoundCloud, Bandcamp**), тип (**Трек** или **Альбом**), введите запрос и нажмите `Найти`.
  - Нажмите `Скачать` в таблице результатов, чтобы автоматически заполнить форму и начать загрузку.
- **Форма загрузки медиа:**
  - `Провайдер`: Определяется автоматически по ссылке или выбирается вручную (TIDAL, Яндекс.Музыка, Apple Music, Deezer, Qobuz, yt-dlp).
  - `Режим загрузки (только yt-dlp)`: Только аудио, Видео: отдельные потоки (0% CPU; для одного ролика видео и аудио скачиваются напрямую без `.zip`, для плейлиста пакуются в ZIP с `merge_instructions.txt`), или Видео: склейка в один файл (`-c copy` в MKV/MP4, отдаётся напрямую без `.zip`).
  - `Ссылка или ID`: Ссылка на альбом или трек из TIDAL, Яндекс.Музыки, Apple Music, Deezer, Qobuz, YouTube, SoundCloud, Bandcamp, либо код `isrc:...` (резолвится в песню через Apple Music / `gamdl`).
  - `Папка (опционально)`: Имя подпапки в месте назначения.
  - `Назначение`: `Various`, `Various Albums`, `music` или `Скачать (трек файлом / альбом в ZIP)` (одиночный трек или склеенное видео скачивается напрямую файлом без `.zip`; альбомы, плейлисты и сеты пакуются в многочастный ZIP).
- **Многочастные ZIP-архивы:** Большие загрузки автоматически делятся на части (например по 1.8 ГБ). Каждая часть скачивается по защищённой временной cookie и может быть удалена кнопкой `Удалить архив`.
- **Политика качества Яндекс.Музыки (`auto` / `yes` / `no`):** В настройках Яндекс.Музыки (вкладка «Загрузчики») доступен выбор «Качать в lossy, если нет lossless»: `Автоматически` (по умолчанию: автосборка по таймеру качает как получится без вопросов, а ручная загрузка в UI спрашивает **1 раз** при проблемах с lossless (при активном плагине `yamdl_native`; предварительный выбор — для плейлистов) с продолжением по `resume_from_idx`), `Да` (никогда не спрашивает, всегда докачивает макс. доступный lossy) или `Нет` (никогда не спрашивает, строго пропускает треки без lossless).
- **Безопасная отмена загрузки:** При остановке активного скачивания система предложит сохранить или удалить частично скачанные файлы.

---

### Окно 3: Журнал логов
Просмотрщик лога с автоматическим переводом времени из UTC в ваш часовой пояс, фильтрацией по уровням (ALL, DEBUG, ERROR), строгой изоляцией по UUID, ручным обновлением (плюс опция «Авто (30 мин)») и кнопками копирования/скачивания.

</details>

---

<details>
<summary><b>⚙️ Обзор панели администратора и управление сервером</b></summary>

Вкладка **Админ** видна только пользователям с правами администратора:
- **Диагностика и режим отладки:** Включение подробного логирования DEBUG и запуск проверки системного окружения (`systemctl`, `journalctl`, состояние блокировок).
- **Глобальные лимиты плейлистов:** Установка неразрушающих серверных ограничений для пользователей:
  - `Макс. треков в плейлисте`: Максимальный размер плейлиста.
  - `Макс. на артиста`: Верхний предел песен одного исполнителя.
  - `Макс. доля новых песен (%)`: Максимальный процент рекомендаций для гарантии доли знакомой музыки.
- **Автопополнение кэша MusicBrainz / ListenBrainz:**
  - `Интервал полного запуска`: Периодичность полного цикла прогрева кэша в часах (`1..168`, по умолчанию 12 ч).
  - `Запустить сейчас (--force)`: Немедленный фоновый запуск прогрева кэша.
- **Экономия места и чужие библиотеки:** Управление повторным использованием треков из библиотек других пользователей (независимое `copy`, CoW-клоны `reflink` через `FICLONE` для Btrfs/XFS или `hardlink`) с проверкой поддержки файловой системой.
- **Глобальный Nextcloud OCC сервера:** Основная команда `occ` и именованные пресеты (например `nc2=docker exec -u www-data nc2 php /var/www/html/occ`).
- **Пользователи, SSO, квоты и папки:** Назначение квот, безопасное отключение SSO с автоотменой задач, привязка Navidrome ID, мониторинг диска и просмотр привязанных библиотек Navidrome.
- **Расписание автосборки плейлистов:** Включение/выключение, интервал (`1..30` дн.) и окно случайной задержки (`0..48` ч).
- **Серверные квоты и лимиты ZIP:** Макс. размер части, задачи, число файлов, общий бюджет ZIP и мин. резерв свободного диска.
- **yt-dlp: обновления и лимиты:** Статус SHA-256/GPG/JS runtime, запрос root-обновления через `systemd.path` и лимиты размеров видео/аудио и плейлистов.
- **Права папок пользователя (`1775`):** Сохранение квоты, SSO или лимитов не трогает права ФС; для принудительной перенастройки прав используется явный переключатель *Применить/обновить права 1775 на папки* (новые диски автоматически добавляются в `ReadWritePaths=` при `install.sh --update`).
- **Политика прокси загрузчиков:** Разрешение или запрет приватных/локальных прокси Яндекс.Музыки и `yt-dlp` (по умолчанию запрещены для защиты от SSRF).
- **Вкладка «Задачи» и автоочистка истории:** Просмотр, фильтрация (по пользователю, типу и статусу), сортировка, безопасная остановка и удаление завершённых задач всех пользователей (через UI-подтверждение с поддержкой `Enter`), а также настройка сроков автоочистки для успешных (по умолчанию 30 дн., мин. 10) и ошибочных задач (по умолчанию 60 дн., мин. 10).
- **Локальный администратор (Режим «только загрузчики»):** Автономный режим рассчитан на одного администратора (Вариант 2). Для перехода на многопользовательский режим с плейлистами выполните `sudo bash install.sh --update --activate-navidrome`.

</details>

---

<details>
<summary><b>🛠️ Полезные команды CLI (install.sh)</b></summary>

| Команда | Действие |
|---|---|
| `sudo bash install.sh --check` | Проверка служб systemd, таймера, cron, базы SQLite, бинарников и порта |
| `sudo bash install.sh --dry-run` | Симуляция ротации без записи и удаления файлов |
| `sudo bash install.sh --update` | Обновление из ветки `main` с удержанием maint lock, шифрованным бэкапом (без TTY — отказ, если не указан `--allow-plaintext-backup`), проверкой зависимостей и перезапуском |
| `sudo bash install.sh --update --activate-navidrome` | Переход из режима «только загрузчик» в полный режим Navidrome SSO |
| `sudo bash install.sh --reset-admin-password` | Сброс пароля локального администратора в режиме `--downloaders-only` |
| `sudo bash install.sh --restore` | Восстановление из сохранённых бэкапов (`.tar.gz.enc`, `.tar.gz` и старых каталогов) |
| `sudo bash install.sh --reconfigure` | Повторная интерактивная настройка без загрузки обновлений |
| `sudo bash install.sh --localupdate` | Обновление из текущей локальной копии (с бэкапом и откатом) |
| `sudo bash install.sh --renew-session` | Интерактивный вход в TIDAL PKCE через консоль (алиас: `--reniew-session`; сохранение в `yadal_session.enc`) |
| `sudo bash install.sh --lang en` | Смена языка интерфейса и логов (`ru` или `en`) |
| `sudo bash install.sh --remove` | Полное удаление приложения и служб (музыка и бэкапы никогда не удаляются) |

</details>

---

## ⚖️ Сравнение режимов и провайдеров

| Возможность | Полный режим (`APP_MODE=full`) | Только загрузчики (`--downloaders-only`) |
|---|:---:|:---:|
| **Аутентификация** | Navidrome SSO (UUID `user_id` PK + привязка внешнего ID) | Встроенный `scrypt` + SHA-256 сессии (Один админ) |
| **Плейлисты (`Daily Discovery 1..3`, Weekly)** | ✅ Включено (параметры пользователя + лимиты админа) | ➖ Отключено |
| **Прогрев ListenBrainz и кэш MusicBrainz** | ✅ Включено (отдельный воркер + цикл 12 ч) | ➖ Отключено |
| **Загрузчик, поиск и многочастный ZIP** | ✅ Включено | ✅ Включено |
| **Настройка папок (`1775`) и Nextcloud `occ`** | ✅ Включено | ✅ Включено |
| **Обновление до полного режима** | — | ✅ `install.sh --update --activate-navidrome` |

| Провайдер | Авторизация | Поиск | Импорт избранного | Lossless | Особенности безопасности |
|---|---|---|---|---|---|
| **TIDAL (`yadal`)** | PKCE OAuth (`pty`) | ✅ API TIDAL | ✅ API избранного | ✅ FLAC / Hi-Res | Сессия в RAM (`/dev/shm`), без открытого `TIDAL_TOKEN` |
| **Яндекс.Музыка (`yamdl` / `yamdl_native`)** | Device Flow OAuth | ✅ `yandex-music-api` | ✅ Лайкнутые треки | ✅ FLAC / MP3 | Опциональный плагин `yamdl_native` качает в RAM без `--token` в `/proc`; поддержка HTTP/SOCKS5 прокси |
| **Apple Music (`gamdl`)** | Прямой API (RAM) или локальный `apple-auth.json` | ✅ API поиска iTunes | ➖ Загрузка плейлиста | ✅ ALAC / AAC | Загрузка по одному треку (`--concurrent-downloads 1`); рекомендуется локальный импорт |
| **Deezer (`streamrip`)** | Cookie ARL | ✅ Deezer API / ISRC | ➖ Загрузка плейлиста | ✅ FLAC / MP3 | Изолированный мини-venv `plugins/streamrip/venv/`; временный `/dev/shm` `config.toml` |
| **Qobuz (`streamrip`)** | `user_id` + `user_auth_token` | ✅ API `QobuzClient` | ➖ Загрузка плейлиста | ✅ Hi-Res / CD FLAC / MP3 320 | Общий мини-venv `plugins/streamrip/venv/`; временный `/dev/shm` `config.toml`; автооткат до CD 16/44.1 |
| **yt-dlp** | Без входа (публично) / `cookies.txt` | ✅ YouTube Music, SoundCloud, Bandcamp | ➖ Загрузка плейлиста | ➖ Lossy (Opus/AAC/MP3) / FLAC на Bandcamp | Автономный бинарник в `plugins/ytdlp/`; недельный root-апдейтер с GPG; раздельные потоки видео (0% CPU) |

---

## 🎨 5 адаптивных тем интерфейса

Выбранная тема сохраняется **для каждого пользователя** в базе SQLite (`users.ui_theme`).

- **Retro XP:** Рабочий стол Windows XP с перетаскиваемыми окнами, кнопками сворачивания и классической панелью задач.
- **Material Light:** Светлая тема Material You (M3), скруглённые поля ввода, карточки без лишних теней и двухколоночный макет.
- **Material Dark:** Тёмная палитра Material You с тональным повышением высоты поверхностей и естественной прокруткой.
- **Metro Light:** Строгий плоский дизайн в стиле Windows Phone и Windows 8 с живыми плитками и панорамными вкладками.
- **Y2K / Aero:** Пародия на эстетику Winamp и Frutiger Aero начала 2000-х с неоновыми градиентами, гелевыми кнопками и стилизованным экраном логов.

---

## 📄 Лицензия
Проект распространяется на условиях **GPL-3.0** — см. [LICENSE](LICENSE).  
Сторонние компоненты сохраняют свои лицензии: `yadal` (GPL-3.0, [licenses/yadal.txt](licenses/yadal.txt), апстрим `codeberg.org/tomkoid/yadal` коммит `683d16b6bd88`), `yandex-music-api` (LGPL-3.0, [licenses/yandex-music-api.txt](licenses/yandex-music-api.txt)), `streamrip` (GPL-3.0-only, [licenses/streamrip.txt](licenses/streamrip.txt)), `yt-dlp` (Unlicense, [licenses/yt-dlp.txt](licenses/yt-dlp.txt)), `ytmusicapi` (MIT, [licenses/ytmusicapi.txt](licenses/ytmusicapi.txt)), `DailyDiscoveryNavidrome-yamdl-native` (GPL-3.0, [licenses/yamdl-native.txt](licenses/yamdl-native.txt)), `yamdl` и `gamdl` (MIT).