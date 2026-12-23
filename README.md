<div align="center">

<!-- Custom Logo / Banner Placeholder (600x100 PNG) -->
<p>
  <img src="docs/banner.png" alt="Daily Discovery for Navidrome" width="600" height="100">
</p>

# Daily Discovery for Navidrome 🎵

**A self-hosted Spotify Discover Weekly & Release Radar alternative for [Navidrome](https://www.navidrome.org/) / Subsonic** — powered by **ListenBrainz**, **MusicBrainz**, and optional pluggable media providers (**TIDAL**, **Yandex Music**, **Apple Music**) with a multi-user **Web Control Portal** and standalone **`--downloaders-only`** mode.

<p>
  <a href="docs/DOCUMENTATION_EN.md"><img src="https://img.shields.io/badge/Docs-English-a8c7fa?style=flat-square&labelColor=f3f6fc" alt="English Docs"></a>
  <a href="#-русская-версия"><img src="https://img.shields.io/badge/Русский-в_этом_файле-c2e7ff?style=flat-square&labelColor=f3f6fc" alt="Russian Version"></a>
  <a href="docs/DOCUMENTATION_RU.md"><img src="https://img.shields.io/badge/Документация-RU-d3e3fd?style=flat-square&labelColor=f3f6fc" alt="Документация RU"></a>
  <a href="SECURITY.md"><img src="https://img.shields.io/badge/Security-HKDF--SHA256_%2B_%2Fdev%2Fshm-d6eadf?style=flat-square&labelColor=f3f6fc" alt="Security"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-PolyForm_Noncommercial_1.0.0-eac4d5?style=flat-square&labelColor=f3f6fc" alt="License"></a>
  <img src="https://img.shields.io/badge/Python-3.10%2B-fde2e4?style=flat-square&labelColor=f3f6fc" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/FastAPI_%2B_SQLite_WAL-e2ece9?style=flat-square&labelColor=f3f6fc" alt="FastAPI + SQLite WAL">
  <img src="https://img.shields.io/badge/UI_Themes-5_Responsive-cddafd?style=flat-square&labelColor=f3f6fc" alt="5 Themes">
</p>

[🇬🇧 English](#what-it-does) • [🇷🇺 Русская версия](#-русская-версия) • [📘 Architecture EN](docs/DOCUMENTATION_EN.md) • [📘 Архитектура RU](docs/DOCUMENTATION_RU.md) • [🔐 Security Policy](SECURITY.md)

</div>

> [!NOTE]
> **🤖 AI / Vibe-Coding Disclaimer:** This project was generated with AI assistance (vibe-coded), thoroughly reviewed, debugged, and tested by a human on a live server. It runs reliably in production; keep backups (`--restore` is built in) and review settings before deploying.

> [!WARNING]
> **⚖️ Legal & Service Terms Notice:** Daily Discovery is **NOT** a DRM circumvention tool, protection bypass utility, or Terms-of-Service violator. It is a self-hosted playlist and library orchestration portal with optional adapters for external tools (`yadal`, `yamdl`, `gamdl`). Connecting external services via third-party clients **may violate** their Terms of Service or applicable local laws and may lead to token revocation, rate limits, device-limit locks (Apple), or account suspension (including linked Yandex ID / Apple Account services). **Where possible**, consider using separate/secondary accounts. See [SECURITY.md](SECURITY.md).

---

## ✨ What It Does

1. **Automated Rotating Discovery Playlists (`Daily Discovery 1..3`) & Weekly Sync**:
   - Configurable **per user** right in the Web UI (tracks count, max tracks per artist, and centered **Own Library / Recommendations** slider with server-side non-destructive admin limits) + **`LB Weekly Exploration`** and **`LB Weekly Jams`** (`search3` strict matching).
   - **Two-level library & playlist protection:** files inside `DailyDiscovery` are tracked in SQLite `managed_files` (`1775` permissions), and generated playlists are bound strictly by **`playlist_state.playlist_id` + Subsonic `owner == username`** (explicit `public=false` on creation — never overwrites unrelated user or shared playlists by name!).
   - Starred tracks move to `Various`; unstarred tracks expire after `RETENTION_DAYS` or FIFO-evict by `quota_gb` (`0` = unlimited), guarded against incomplete `search3` scans and active `getNowPlaying` playback.
2. **Configurable MusicBrainz/ListenBrainz Cache Prefetcher**:
   - Global interval (default **12 hours**, editable by Admin in `#tab-admin`, counts only after a completely successful run across all active users) + manual **`Run Now (--force)`** button, smart backoff on transient outages, and automatic immediate first-time prefetch when a user activates recommendations.
3. **Standalone Downloaders-Only Mode (`--downloaders-only`) & Upgrade (`--activate-navidrome`)**:
   - Run **without** Navidrome or ListenBrainz using built-in `scrypt` + SHA-256 session auth (`install.sh --downloaders-only`). Upgrade to full Navidrome SSO anytime (`--update --activate-navidrome`) with automatic HKDF session re-encryption.
4. **Dedicated Media Downloader Window, Single-Service Search & Isolated LB Warm-Up**:
   - Separate window in **Retro XP** and dedicated column block in modern themes, with a collapsible **Advanced: Search in service** table (`| Artist - Album - Track | Year | Link | Download |`), direct/folder/ZIP downloads, and an isolated **ListenBrainz Warm-Up** thread (`.m3u/.m3u8/.txt/.csv/.json`, text list, or Favorites from Navidrome/TIDAL/Yandex).
5. **Unified Persistent Progress & Cross-Device Sync**:
   - Live progress bars in SQLite for **all** queues (`discovery_run`, `provider_download`/ZIP, `nextcloud_scan`, `lb_warmup`, and storage setup) — start on desktop and pick up seamlessly on mobile or after reload.

---

## ⚖️ Mode & Provider Comparison

| Feature / Aspect | Full Mode (`APP_MODE=full`) | Downloaders-Only (`--downloaders-only`) |
|---|---|---|
| **Authentication** | Navidrome SSO + Subsonic MD5(pass+salt) | Built-in local `scrypt` + SHA-256 sessions |
| **Playlists (`Daily Discovery 1..3`, Weekly)** | ✅ Enabled (per-user params + admin limits) | ➖ Disabled (`daily_discovery.py` exits `0`) |
| **ListenBrainz Warm-Up & MB Prefetch** | ✅ Enabled (isolated worker + 12h cycle) | ➖ Disabled (`mb_prefetch.py` exits `0`) |
| **Downloader, Search & ZIP Archives** | ✅ Enabled | ✅ Enabled |
| **Storage Setup (`1775`) & Nextcloud `occ`** | ✅ Enabled | ✅ Enabled |
| **Upgrade Path** | — | ✅ `install.sh --update --activate-navidrome` |

| Provider | Auth Method | Web Search | LB Favorites Import | Lossless | Key Security / ToS Notes |
|---|---|---|---|---|---|
| **TIDAL (`yadal`)** | PKCE OAuth (`pty`) | ✅ TIDAL API | ✅ Favorites API | ✅ FLAC / Hi-Res | `yadal_session.enc` in `/dev/shm`; no hardcoded `TIDAL_TOKEN` |
| **Yandex Music (`yamdl`)** | OAuth Device Flow | ✅ `yandex-music-api` | ✅ Liked Tracks | ✅ FLAC / MP3 | `--token` visible in `/proc/<pid>/cmdline` while running; linked **Yandex ID** risk |
| **Apple Music (`gamdl`)** | Direct API (RAM) or local `apple-auth.json` import | ✅ iTunes Search API | ➖ Upload playlist file | ✅ ALAC / AAC | Highest account/device-limit risk; prefer local `apple-auth.json` import |

---

## 🎨 5 Responsive UI Themes (Screenshots)

All themes persist **per user** in SQLite (`users.ui_theme`) and display the **version + GitHub commit SHA** in the footer/drawer.

<details>
<summary><b>🖥️ 1. Retro XP — Classic Floating Windows</b></summary>

Draggable, minimizable floating windows (`Control`, `Downloader & Search`, `Logs`) with locked desktop wallpaper, desktop shortcuts, and classic bottom taskbar.

| Desktop | Mobile |
|---|---|
| ![Retro XP Desktop](docs/screenshots/retro_desktop.png) | ![Retro XP Mobile](docs/screenshots/retro_mobile.png) |

</details>

<details>
<summary><b>☀️ 2. Material Light — Material You (M3)</b></summary>

Material 3 design tokens, tonal cards (`elevation: 0`), outlined text fields, `8px` status chips, pill buttons, 2-column desktop layout (`Control` left | `Downloader` + `Logs` right), natural page scroll, and mobile slide-out drawer.

| Desktop | Mobile |
|---|---|
| ![Material Light Desktop](docs/screenshots/material_light_desktop.png) | ![Material Light Mobile](docs/screenshots/material_light_mobile.png) |

</details>

<details>
<summary><b>🌙 3. Material Dark — Material You (M3 Tonal Elevation)</b></summary>

Dark Material 3 palette where higher surfaces gain lightness instead of drop shadows, paired with the same 2-column desktop layout, scroll chaining, and mobile navigation drawer.

| Desktop | Mobile |
|---|---|
| ![Material Dark Desktop](docs/screenshots/material_dark_desktop.png) | ![Material Dark Mobile](docs/screenshots/material_dark_mobile.png) |

</details>

<details>
<summary><b>🪟 4. Metro Light — Windows Phone / Windows 8 Hub</b></summary>

Flat `0px`-radius typography-first layout in `Segoe UI Light`, panorama tabs, Start-screen shortcut tiles, animated pulsing live tiles, and mobile slide-out drawer.

| Desktop | Mobile |
|---|---|
| ![Metro Light Desktop](docs/screenshots/metro_desktop.png) | ![Metro Light Mobile](docs/screenshots/metro_mobile.png) |

</details>

<details>
<summary><b>💿 5. Y2K / Aero — Loud Kitsch Parody Edition</b></summary>

Early-2000s Winamp + Frutiger Aero parody with animated glossy gradients, `ridge` neon borders, 3D gel buttons, Winamp CRT log box, and compact bottom footer on mobile — fully readable and functional.

| Desktop | Mobile |
|---|---|
| ![Y2K Aero Desktop](docs/screenshots/y2k_desktop.png) | ![Y2K Aero Mobile](docs/screenshots/y2k_mobile.png) |

</details>

---

## 🚀 Quick Installation & Management

```bash
git clone https://github.com/jeiwan10/DailyDiscoveryNavidrome.git
cd DailyDiscoveryNavidrome
sudo bash install.sh                     # Full mode (Navidrome SSO + ListenBrainz + Downloaders)
# sudo bash install.sh --downloaders-only # Standalone mode without Navidrome / ListenBrainz
```

<details>
<summary><b>🛠️ Useful CLI Commands (install.sh)</b></summary>

| Command | Action |
|---|---|
| `sudo bash install.sh --check` | Check systemd units, timer, cron, SQLite counts, binaries, and port |
| `sudo bash install.sh --update` | Fetch latest GitHub release, create 3-version backup (separate `.master.key`), update |
| `sudo bash install.sh --update --activate-navidrome` | Upgrade standalone mode to full Navidrome SSO (migrates & re-encrypts sessions) |
| `sudo bash install.sh --reset-admin-password` | Reset local admin password in `--downloaders-only` mode |
| `sudo bash install.sh --restore` | Interactive restore from the 3 saved snapshots |
| `sudo bash install.sh --reniew-session` | Interactive CLI TIDAL PKCE login (encrypts to `yadal_session.enc`) |
| `sudo bash install.sh --remove` | Cleanly uninstall app & units (never deletes music or backups) |

</details>

## 📄 License
Licensed for **free non-commercial use** under the **PolyForm Noncommercial License 1.0.0** — see [LICENSE](LICENSE).
Third-party components retain their own licenses: `yadal` (GPL-3.0, [LICENSE-yadal-GPL3.txt](LICENSE-yadal-GPL3.txt), upstream `https://codeberg.org/tomkoid/yadal` commit `683d16b6bd88`), `yandex-music-api` (LGPL-3.0), `yamdl` & `gamdl` (MIT).

---

<a name="-русская-версия"></a>

## 🇷🇺 Русская версия

**Self-hosted аналог Spotify Discover Weekly для [Navidrome](https://www.navidrome.org/) / Subsonic** на базе **ListenBrainz**, **MusicBrainz** и опциональных адаптеров (**TIDAL**, **Яндекс.Музыка**, **Apple Music**) с многопользовательской веб-панелью управления и автономным режимом **`--downloaders-only`**.

> [!NOTE]
> **🤖 Дисклеймер (AI / Вайбкодинг):** Код проекта сгенерирован с помощью нейросети (вайбкоженное производство), проверен, отлажен и протестирован человеком на живом сервере — всё работает. Перед использованием в продакшене рекомендуется делать бэкапы (в `install.sh` встроены 3 авто-снапшота с отдельным `.master.key` и `--restore`).

> [!WARNING]
> **⚖️ Предупреждение о правилах сервисов:** Daily Discovery **НЕ является** средством обхода DRM, систем защиты или нарушителем пользовательских соглашений (ToS). Это self-hosted оркестратор плейлистов и библиотеки с опциональными адаптерами к сторонним утилитам (`yadal`, `yamdl`, `gamdl`). Подключение внешних сервисов через сторонние клиенты **может нарушать** их правила или применимое законодательство и потенциально привести к отзыву токенов, rate-limit, лимитам устройств (Apple) или блокировке аккаунта (включая связанные сервисы Яндекс ID / Apple Account). **По возможности** используйте отдельные/второстепенные аккаунты. Подробнее — в [SECURITY.md](SECURITY.md).

### ✨ Основные возможности
- **Плейлисты `Daily Discovery 1..3`, `LB Weekly Exploration` и `LB Weekly Jams`:**
  - Настраиваемые **каждым пользователем** параметры сборки над кнопками плейлистов (кол-во треков, макс. треков на артиста, центрированный слайдер `Своя музыка / Рекомендации`) с неразрушающими глобальными лимитами админа (без искусственных потолков для админа!).
  - **Двухступенчатая защита файлов и плейлистов:** `managed_files` + `1775` на диске и привязка плейлистов по `playlist_state.playlist_id` + `owner == username` (явный `public=false` при создании — не затирает пользовательские и общие плейлисты по одному имени).
- **Умное автопополнение кэша MusicBrainz / ListenBrainz:** глобальный интервал в админке (по умолчанию **12 ч**, отсчёт только после полного успеха по всем пользователям), кнопка **`Запустить сейчас (--force)`**, экспоненциальные повторы и мгновенный первый запуск при активации сервиса пользователем.
- **Автономный режим `--downloaders-only` и переход `--activate-navidrome`:** встроенная локальная аутентификация (`scrypt` + SHA-256 сессии в SQLite) с последующим бесшовным переходом на Navidrome SSO и перешифровкой сессий.
- **Отдельное окно загрузчика (Retro XP) / блок справа (остальные темы):** сворачиваемый поиск по одному сервису (`| Исполнитель - Альбом - Трек | Год | Ссылка | Скачать |`), скачивание в `music` / `Various` / `Various Albums` / свою папку / `ZIP` и **изолированный прогрев ListenBrainz** (текст, `.m3u/.m3u8/.txt/.csv/.json`, любимое из Navidrome / TIDAL / Яндекс.Музыки).
- **Единый прогресс всех очередей и задач:** не слетает при перезагрузке, подхватывается между ПК и телефоном.
- **5 адаптивных тем** (`Retro XP`, `Material Light`, `Material Dark`, `Metro Light`, китч-пародия `Y2K / Aero`), естественный скролл со scroll chaining, мобильное боковое меню (Material/Metro) и компактный подвал (Retro/Y2K), вывод **версии + SHA коммита GitHub**, шифрование `HKDF-SHA256` + `/dev/shm`.

### 📖 Документация
- 📘 [Полная техническая документация (EN)](docs/DOCUMENTATION_EN.md)
- 📘 [Полная техническая документация (RU)](docs/DOCUMENTATION_RU.md)
- 🔐 [Политика безопасности (SECURITY.md)](SECURITY.md)

<div align="right"><a href="#daily-discovery-for-navidrome-">↑ Back to top</a></div>