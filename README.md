# Daily Discovery for Navidrome

A multi-user music discovery and lossless media management platform for **Navidrome**, powered by **ListenBrainz**, **MusicBrainz**, and modular lossless downloaders (**yadal**, **yamdl**, **gamdl**).

## Key Features
- **Multi-User Navidrome SSO:** Any Navidrome user (once enabled by an admin) can sign in, configure their own ListenBrainz account, storage paths, quotas, and downloader credentials.
- **Rotating Discovery Playlists:** Maintains `Daily Discovery 1..3` (50% local library + 50% ListenBrainz recommendations), plus optional `LB Weekly Exploration` and `LB Weekly Jams`.
- **Feedback Loop:** Starred tracks in `DailyDiscovery` are safely moved to `Various`; unstarred tracks expire after `RETENTION_DAYS` or FIFO-evict when `quota_gb` is reached.
- **Modular Lossless Downloaders (with Fallback):**
  - **TIDAL** via [`yadal`](https://codeberg.org/tomkoid/yadal) (with interactive Web UI PKCE auth)
  - **Yandex Music** via [`yamdl`](https://github.com/Stmol/yandex-music-downloader) & [`yandex-music-api`](https://github.com/MarshalX/yandex-music-api) (Web UI OAuth Device Flow)
  - **Apple Music** via [`gamdl`](https://github.com/glomatico/gamdl) (Web UI interactive auth, Widevine/Kotone)
- **Server-Wide Deduplication:** Indexes local libraries in SQLite; creates hardlinks (`os.link`, Nextcloud-compatible) on the same filesystem, or symlinks/copies across partitions.
- **Two-Level Library Protection:** Sticky-bit `1775` permissions + SQLite `managed_files` registry guarantees main library files are never deleted.
- **SQLite & Worker Queue:** Persistent WAL-mode SQLite database (`state/daily_discovery.db`) with automatic migration from legacy JSON files and a non-blocking background job queue.
- **Retro Web Portal:** Multi-tab Windows XP-style control panel (`en`/`ru`), quota progress bar, token expiry alerts, log filtering, live Debug mode, and system diagnostics.

## Recent Highlights
- **Per-User Activation & Pause:** Users (including admins) can activate or stop personal recommendations at any time without deleting files or affecting server-wide tasks.
- **Unified Media Layout (`yadal` / `yamdl` / `gamdl`):** Consistent `Artist - Title.ext` (flat), `Artist - Album/Track` (`Various Albums` / ZIP), `Artist/Artist - Album/Track` (`music`), plus optional custom folder name for playlists/compilations.
- **Zero-Quota Mode (`quota_gb = 0`):** Unlimited discovery storage with live server free-space display.
- **Admin Console Log (`[DL_RAW]`):** Admins see raw downloader stdout/stderr in the Web Log Viewer; regular users see clean status summaries.

## Quick Installation
```bash
git clone https://github.com/jeiwan10/DailyDiscoveryNavidrome.git
cd DailyDiscoveryNavidrome
sudo bash install.sh
```

## Management Commands (`install.sh`)
- `sudo /opt/daily_discovery/install.sh --check` — Check services, SQLite DB, cron, and binaries
- `sudo /opt/daily_discovery/install.sh --dry-run` — Preview playlist rotation without downloading/deleting
- `sudo /opt/daily_discovery/install.sh --update` — Pull latest from GitHub, create backup (keeps 3), and update
- `sudo /opt/daily_discovery/install.sh --localupdate` — Update/migrate from current local directory without cloning GitHub (creates backup)
- `sudo /opt/daily_discovery/install.sh --restore` — Restore from one of the 3 saved backup snapshots
- `sudo /opt/daily_discovery/install.sh --reconfigure` — Re-run interactive configuration
- `sudo /opt/daily_discovery/install.sh --reniew-session` — CLI TIDAL PKCE session setup
- `sudo /opt/daily_discovery/install.sh --lang en|ru` — Switch default UI/service language
- `sudo /opt/daily_discovery/install.sh --remove` — Uninstall service (never deletes music)

## Documentation & Security
- [English Documentation](docs/DOCUMENTATION_EN.md)
- [Документация на русском](docs/DOCUMENTATION_RU.md)
- [Security & Privacy Policy](SECURITY.md)
- [License & Third-Party Credits](LICENSE)