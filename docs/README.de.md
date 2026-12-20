# Daily Discovery

Automatisierte Musik-Discovery- und TIDAL-Download-Oberfläche rund um Navidrome (Subsonic-API), ListenBrainz-CF-Empfehlungen, `yadal` und optionale Nextcloud-`occ`-Integration.

## Funktionsweise
- Rotiert drei `Daily Discovery`-Playlists (`Daily Discovery 1–3`) im 50/50-Mix aus lokaler Bibliothek und neuen Titeln über ListenBrainz / MusicBrainz / TIDAL.
- Begrenzt Titel pro Interpret (`MAX_PER_ARTIST`), dedupliciert Einträge und nutzt Anti-Ban-Pausen (`sleep`, Batch-Pausen, Limits, Circuit Breaker).
- Wertet Feedback aus: Verschiebt markierte Favoriten aus `DailyDiscovery` nach `Various` und löscht unmarkierte Dateien nach `RETENTION_DAYS`.
- Wärmt den MusicBrainz-Cache per systemd-Timer (`mb_prefetch.py`) im Hintergrund vor.
- Bietet ein FastAPI-Webpanel (`web_panel.py` + `index.html`) mit Live-Logs, Scans, drei `yadal`-Profilen (`config_single`, `config_album`, `config`) und ZIP-Export.

## Vor dem Start
1. **Navidrome** (oder einen anderen Subsonic-kompatiblen Server) installieren, starten und erreichbar machen.
2. Ein **ListenBrainz**-Konto (inkl. Token bei Bedarf) anlegen.
3. Bei HTTPS-Betrieb einen Reverse Proxy (z. B. **Nginx**) mit Basic Auth einrichten.
4. Schreib-/Leserechte für den Dienstbenutzer (`www-data`) auf die Musikordner prüfen.

## Installer-Modi
- `sudo ./install.sh` — vollständige interaktive Installation.
- `sudo ./install.sh --check` — Dry-Run ohne Änderungen.
- `sudo ./install.sh --update` — Code, UI und Units aktualisieren (`.env`, Sessions, State und Caches bleiben erhalten).
- `sudo ./install.sh --reconfigure` — Variablen, Anti-Ban-/Retention-Werte, Templates und Proxy-Blöcke neu setzen.
- `sudo ./install.sh --lang <en|de|es|ru|uk|zh|ja>` — globale Sprache setzen, UTF-8-Locale prüfen und Webdienst neu starten.

## `.env`-Variablen
- `UI_LANG`, `LANG`, `LC_ALL` — Sprache der App/Logs und UTF-8-System-Locale.
- `NAVIDROME_URL`, `ND_USER`, `ND_PASS` — Subsonic-Endpunkt und Zugangsdaten.
- `LISTENBRAINZ_USER`, `LISTENBRAINZ_TOKEN` — ListenBrainz-Nutzer und optionales Token.
- `MB_USER_AGENT` — erforderlicher Kontakt-User-Agent für ListenBrainz/MusicBrainz (nur lokal in `.env`).
- `WEB_USER`, `WEB_PASS`, `WEB_PORT` — Basic-Auth-Zugang und lokaler Port (auch für `/etc/nginx/.htpasswd_discovery`).
- `YADAL_BIN`, `YADAL_CMD_TEMPLATE`, `TIDAL_SESSION_FILES`, `TIDAL_COUNTRY` — `yadal`-Pfad, Befehlsvorlage, Session-Rotation und Katalogland.
- `NEXTCLOUD_ENABLED`, `NEXTCLOUD_OCC_CMD`, `NEXTCLOUD_USER` — Aktivierung und Befehl für `occ files:scan`.
- `MUSIC_ROOT`, `DISCOVERY_DIR`, `VARIOUS_DIR`, `VARIOUS_ALBUMS_DIR` — Zielverzeichnisse.
- `MAX_DOWNLOADS_PER_RUN`, `YADAL_MAX_FAILURES`, `YADAL_DELAY_*`, `YADAL_BATCH_*`, `CRON_SLEEP_MAX_SEC` — Anti-Ban-Limits.
- `RETENTION_DAYS`, `MB_RETRY_DELAY_MINUTES` — Aufbewahrungsdauer und Backoff bei 503.

## Dienste, Pfade, Diagnose & Nginx

- Dienste: `discovery-web.service`, `discovery-mb-prefetch.service`, `discovery-mb-prefetch.timer`.
- Diagnose: `sudo bash install.sh --check`, `sudo -u navidrome /opt/daily_discovery/venv/bin/python /opt/daily_discovery/daily_discovery.py --dry-run`.
- Pfade: `/opt/daily_discovery` (`root:root`), `logs/` & `.env` (Dienstbenutzer), `/etc/nginx/.htpasswd_discovery`.

```bash
sudo systemctl restart discovery-web.service
sudo systemctl start discovery-mb-prefetch.service
```

```nginx
location ^~ /run/updatedailydiscovery/ {
    auth_basic "Restricted";
    auth_basic_user_file /etc/nginx/.htpasswd_discovery;
    proxy_pass http://127.0.0.1:8765/;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Prefix /run/updatedailydiscovery;
    proxy_buffering off;
}
location = /run/updatedailydiscovery { return 301 /run/updatedailydiscovery/; }
```

## Ressourcen & Dank
- `yadal` von **tomkoid** (Codeberg): https://codeberg.org/tomkoid/yadal — vielen Dank für Tool und Doku.
- Navidrome: https://www.navidrome.org/ | ListenBrainz: https://listenbrainz.org/ | MusicBrainz: https://musicbrainz.org/ | Nextcloud: https://nextcloud.com/

## Hinweise & Haftungsausschluss
- **Vibe-Coding:** Dieses Projekt entstand überwiegend mit KI-Unterstützung. Prüfe Skripte, Rechte und Nginx-Änderungen vor dem Produktiveinsatz.
- **Rechtliches:** Downloads von TIDAL können gegen Nutzungsbedingungen oder Urheberrecht verstoßen. Die Verantwortung liegt allein bei dir.
