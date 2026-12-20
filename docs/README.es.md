# Daily Discovery

Portal automatizado de descubrimiento musical y descargas de TIDAL integrado con Navidrome (API Subsonic), recomendaciones CF de ListenBrainz, `yadal` y escaneo opcional de Nextcloud (`occ`).

## Qué hace
- Rota tres listas `Daily Discovery` (`Daily Discovery 1–3`) con mezcla 50/50 entre biblioteca local y novedades de ListenBrainz / MusicBrainz / TIDAL.
- Aplica límites por artista (`MAX_PER_ARTIST`), deduplicación y control anti-bloqueo (`sleep`, pausas por lote, topes y cortocircuito).
- Procesa comentarios: mueve favoritos de `DailyDiscovery` a `Various` y elimina los no marcados tras `RETENTION_DAYS`.
- Precarga la caché de MusicBrainz en segundo plano con `mb_prefetch.py` y systemd timer.
- Incluye panel web FastAPI (`web_panel.py` + `index.html`) con registros en vivo, 3 perfiles de `yadal` (`config_single`, `config_album`, `config`) y ZIP.

## Antes de empezar
1. Ten **Navidrome** (u otro servidor compatible con Subsonic) instalado y accesible.
2. Regístrate en **ListenBrainz** (y obtén un token si lo necesitas).
3. Configura un proxy inverso (**Nginx**) con Basic Auth si expondrás el panel por HTTPS.
4. Verifica permisos de `www-data` sobre las carpetas de música.

## Modos del instalador
- `sudo ./install.sh` — instalación interactiva completa.
- `sudo ./install.sh --check` — comprobación dry-run sin cambios.
- `sudo ./install.sh --update` — actualiza scripts, UI y unidades conservando `.env`, sesiones, estado y cachés.
- `sudo ./install.sh --reconfigure` — reconfigura variables, anti-bloqueo, retención, plantillas y Nginx.
- `sudo ./install.sh --lang <en|de|es|ru|uk|zh|ja>` — cambia el idioma global, prepara la locale UTF-8 y reinicia el servicio.

## Variables de `.env`
- `UI_LANG`, `LANG`, `LC_ALL` — idioma de registros/panel y locale UTF-8 del sistema.
- `NAVIDROME_URL`, `ND_USER`, `ND_PASS` — URL y credenciales Subsonic.
- `LISTENBRAINZ_USER`, `LISTENBRAINZ_TOKEN` — usuario y token de ListenBrainz.
- `MB_USER_AGENT` — User-Agent de contacto exigido por ListenBrainz/MusicBrainz (solo local en `.env`).
- `WEB_USER`, `WEB_PASS`, `WEB_PORT` — credenciales y puerto local del panel (sincronizado con `/etc/nginx/.htpasswd_discovery`).
- `YADAL_BIN`, `YADAL_CMD_TEMPLATE`, `TIDAL_SESSION_FILES`, `TIDAL_COUNTRY` — binario `yadal`, plantilla, rotación de sesiones y país.
- `NEXTCLOUD_ENABLED`, `NEXTCLOUD_OCC_CMD`, `NEXTCLOUD_USER` — escaneo `occ files:scan`.
- `MUSIC_ROOT`, `DISCOVERY_DIR`, `VARIOUS_DIR`, `VARIOUS_ALBUMS_DIR` — rutas de música.
- `MAX_DOWNLOADS_PER_RUN`, `YADAL_MAX_FAILURES`, `YADAL_DELAY_*`, `YADAL_BATCH_*`, `CRON_SLEEP_MAX_SEC` — límites anti-bloqueo.
- `RETENTION_DAYS`, `MB_RETRY_DELAY_MINUTES` — retención y reintentos ante 503.

## Servicios, rutas, diagnóstico y Nginx

- Servicios: `discovery-web.service`, `discovery-mb-prefetch.service`, `discovery-mb-prefetch.timer`.
- Diagnóstico: `sudo bash install.sh --check`, `sudo -u navidrome /opt/daily_discovery/venv/bin/python /opt/daily_discovery/daily_discovery.py --dry-run`.
- Rutas: `/opt/daily_discovery` (`root:root`), `logs/` y `.env` (usuario del servicio), `/etc/nginx/.htpasswd_discovery`.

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

## Recursos y créditos
- `yadal` por **tomkoid** (Codeberg): https://codeberg.org/tomkoid/yadal — gracias por la herramienta y su documentación.
- Navidrome: https://www.navidrome.org/ | ListenBrainz: https://listenbrainz.org/ | MusicBrainz: https://musicbrainz.org/ | Nextcloud: https://nextcloud.com/

## Avisos legales
- **Proyecto vibe-coded:** Gran parte del código e instalador se construyó con asistencia de IA. Revísalo antes de usar en producción.
- **Responsabilidad:** Descargar de TIDAL puede infringir términos de uso o leyes de derechos de autor. El uso es bajo tu exclusiva responsabilidad.
