# Daily Discovery

Automated music discovery and TIDAL download portal built around **Navidrome** (Subsonic API), **ListenBrainz** collaborative filtering, **yadal**, and optional **Nextcloud** `occ` scanning.

## Quick Install

```bash
git clone https://github.com/jeiwan10/DailyDiscoveryNavidrome.git /tmp/dd_src && cd /tmp/dd_src && chmod +x install.sh && sudo ./install.sh
```

The installer deploys all application files, configs, and the Python virtual environment into `/opt/daily_discovery`, sets up `systemd` units and `cron`, and optionally configures Nginx + Basic Auth and `yadal` PKCE authentication. Once finished, `/tmp/dd_src` can be removed.

### Other Installer Modes

```bash
sudo ./install.sh --check          # Dry-run diagnostics (no changes)
sudo ./install.sh --update         # Update code & units, keep .env/sessions/caches
sudo ./install.sh --reconfigure    # Re-enter all variables without reinstalling packages
sudo ./install.sh --lang <code>    # Switch global locale (en|de|es|ru|uk|zh|ja)
sudo ./install.sh --remove         # Uninstall this slop (only systemd units created by script, cron, directory, NOT REMOVING ANY MUSIC)
sudo ./install.sh --reniew-session # Re-authentication for yadal 
```

## Full Documentation

| Language | File |
| --- | --- |
| **English** | [README.en.md](docs/README.en.md) |
| **Русский** | [README.ru.md](docs/README.ru.md) |

## Key Features

- **50/50 Rotation:** Maintains three `Daily Discovery` playlists mixing local library tracks with new ListenBrainz / MusicBrainz / TIDAL recommendations.
- **Feedback Loop:** Moves starred tracks from `DailyDiscovery` to `Various` and removes unliked tracks older than `RETENTION_DAYS`.
- **Anti-Ban & Caching:** Random delays, batch pauses, download caps, circuit breaker, multi-account session rotation, and a background MusicBrainz cache prefetcher (`mb_prefetch.py`).
- **Web Control Panel:** Retro desktop-style FastAPI interface with live logs (smart scroll + auto-refresh toggle), 3 `yadal` naming profiles, ZIP export, and 7-language UI + logs.

## Credits & Disclaimers

- Powered by [`yadal`](https://codeberg.org/tomkoid/yadal) by **tomkoid** — huge thanks to the author for the CLI tool and documentation.
- Also integrates with [Navidrome](https://www.navidrome.org/), [ListenBrainz](https://listenbrainz.org/), [MusicBrainz](https://musicbrainz.org/), and [Nextcloud](https://nextcloud.com/).
- **Vibe-coded project:** This repository was largely built with AI assistance (it's a slop sorry I've tried). Please review scripts, permissions, and Nginx changes before deploying in production.
- **Legal notice:** Downloading media from TIDAL may violate TIDAL's Terms of Service or local copyright laws. You are solely responsible for your use of this software.
