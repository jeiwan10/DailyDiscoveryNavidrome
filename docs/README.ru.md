# Daily Discovery

Автоматизированный портал открытия музыки и загрузки с TIDAL поверх Navidrome (Subsonic API), CF-рекомендаций ListenBrainz, `yadal` и опционального сканирования Nextcloud (`occ`).

## Что делает
- Ротирует три плейлиста `Daily Discovery` (`Daily Discovery 1–3`) в пропорции 50/50: локальная библиотека + новые треки через ListenBrainz / MusicBrainz / TIDAL.
- Ограничивает число треков на исполнителя (`MAX_PER_ARTIST`), режет дубли и соблюдает антибан-паузы (`sleep`, паузы между пачками, лимиты, стоп-кран).
- Обрабатывает фидбек: переносит лайкнутые треки из `DailyDiscovery` в `Various` и удаляет нелайкнутые старше `RETENTION_DAYS`.
- Прогревает кэш MusicBrainz в фоне через `mb_prefetch.py` и systemd timer.
- Даёт веб-морду на FastAPI (`web_panel.py` + `index.html`) с живыми логами, ручным сканированием, 3 профилями `yadal` (`config_single`, `config_album`, `config`) и выгрузкой в ZIP.

## Что нужно сделать перед запуском
1. Убедиться, что **Navidrome** (или другой сервер с Subsonic API) установлен, запущен и доступен.
2. Зарегистрироваться на **ListenBrainz** (и при необходимости получить токен).
3. Настроить обратный прокси (например, **Nginx**) с Basic Auth, если планируешь ходить в морду по HTTPS.
4. Проверить права `www-data` на каталоги с музыкой.

## Режимы установщика
- `sudo ./install.sh` — полная интерактивная установка.
- `sudo ./install.sh --check` — dry-run проверка без изменений на диске.
- `sudo ./install.sh --update` — обновление скриптов, морды и юнитов с сохранением `.env`, сессий, состояния и кэшей.
- `sudo ./install.sh --reconfigure` — перепрописывание переменных, антибана, очистки, шаблонов и Nginx.
- `sudo ./install.sh --lang <en|de|es|ru|uk|zh|ja>` — глобальная смена локали, проверка/генерация UTF-8 локали и перезапуск сервиса.
- `sudo ./install.sh --remove` — удаляет этот слоп, все сервисы что он насоздавал, папки, но не трогает музыку.
- `sudo ./install.sh --reniew-session` — можно вручную переавторизоваться в Tidal если при установке что-то не получилось, или по ходу эксплуатации что-то поменялось. Или указать на существущий файл авторизации (session.json).

## Переменные `.env`
- `UI_LANG`, `LANG`, `LC_ALL` — язык логов/веб-морды и системная UTF-8 локаль.
- `NAVIDROME_URL`, `ND_USER`, `ND_PASS` — адрес и учётные данные Subsonic API.
- `LISTENBRAINZ_USER`, `LISTENBRAINZ_TOKEN` — логин и токен ListenBrainz.
- `MB_USER_AGENT` — контактный User-Agent по требованиям API ListenBrainz/MusicBrainz (хранится только локально в `.env`).
- `WEB_USER`, `WEB_PASS`, `WEB_PORT` — логин/пароль и порт веб-морды (синхронизируется с `/etc/nginx/.htpasswd_discovery`).
- `YADAL_BIN`, `YADAL_CMD_TEMPLATE`, `TIDAL_SESSION_FILES`, `TIDAL_COUNTRY` — бинарник `yadal`, шаблон команды, ротация PKCE-сессий и страна каталога.
- `NEXTCLOUD_ENABLED`, `NEXTCLOUD_OCC_CMD`, `NEXTCLOUD_USER` — включение и команда `occ files:scan`.
- `MUSIC_ROOT`, `DISCOVERY_DIR`, `VARIOUS_DIR`, `VARIOUS_ALBUMS_DIR` — пути к музыке.
- `MAX_DOWNLOADS_PER_RUN`, `YADAL_MAX_FAILURES`, `YADAL_DELAY_*`, `YADAL_BATCH_*`, `CRON_SLEEP_MAX_SEC` — антибан-лимиты.
- `RETENTION_DAYS`, `MB_RETRY_DELAY_MINUTES` — срок хранения нелайкнутых треков и пауза при 503 от MusicBrainz.

## Где лежат файлы

- `/opt/daily_discovery/*.py`, `index.html`, `requirements.txt`, `venv/` — владелец `root:root` (защита от записи службой).
- `/opt/daily_discovery/.env`, `config/`, `config_single/`, `config_album/`, `logs/` — владелец пользователь службы; логи и архивы прошлых недель лежат в `logs/`.
- `/etc/nginx/.htpasswd_discovery` — файл паролей Basic Auth.

## Сервисы и перезапуск

- `discovery-web.service` — веб-панель FastAPI.
- `discovery-mb-prefetch.service` и `discovery-mb-prefetch.timer` — прогрев кэша MusicBrainz.

```bash
sudo systemctl restart discovery-web.service
sudo systemctl start discovery-mb-prefetch.service
```

## Диагностика

```bash
sudo bash install.sh --check
sudo -u navidrome /opt/daily_discovery/venv/bin/python /opt/daily_discovery/daily_discovery.py --dry-run
journalctl -u discovery-mb-prefetch.service -n 100 --no-pager
```

## Nginx Example

```nginx
# --- Daily Discovery BEGIN ---
sub_filter_once on;
sub_filter_types text/html;
sub_filter '</body>' '<script>(function(){if(document.getElementById("dd-footer-link"))return;var a=document.createElement("a");a.id="dd-footer-link";a.href="https://m.jeiwan.eu.cc/run/updatedailydiscovery/";a.target="_blank";a.rel="noopener noreferrer";a.textContent="daily update";a.style.cssText="position:fixed;right:10px;bottom:6px;z-index:9999;font-size:11px;opacity:.65;color:inherit;text-decoration:underline;";document.body.appendChild(a);})();</script></body>';

location = /run/updatedailydiscovery/api/auth/login {
    limit_req zone=discovery_login burst=5 nodelay;
    limit_conn discovery_conn 5;
    limit_req_status 429;
    add_header X-Robots-Tag "noindex, nofollow, noarchive" always;
    add_header X-Content-Type-Options "nosniff" always;
    add_header X-Frame-Options "DENY" always;
    add_header Referrer-Policy "no-referrer" always;
    add_header Cache-Control "no-store" always;

    proxy_pass http://127.0.0.1:8765/api/auth/login;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header X-Forwarded-Prefix /run/updatedailydiscovery;
}

location ^~ /run/updatedailydiscovery/ {
    limit_req zone=discovery_auth burst=60 nodelay;
    limit_conn discovery_conn 15;
    limit_req_status 429;
    add_header X-Robots-Tag "noindex, nofollow, noarchive" always;
    add_header X-Content-Type-Options "nosniff" always;
    add_header X-Frame-Options "DENY" always;
    add_header Referrer-Policy "no-referrer" always;
    add_header Cache-Control "no-store" always;

    proxy_pass http://127.0.0.1:8765/;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header X-Forwarded-Prefix /run/updatedailydiscovery;

    proxy_read_timeout 1600s;
    proxy_send_timeout 1600s;
    proxy_buffering off;
}
location = /run/updatedailydiscovery { return 301 /run/updatedailydiscovery/; }
# --- Daily Discovery END ---
```

## Nginx conf.d/discovery-ratelimit.conf
```discovery-ratelimit.conf
# /etc/nginx/conf.d/discovery-ratelimit.conf
limit_req_zone $binary_remote_addr zone=discovery_auth:10m rate=120r/m;
limit_req_zone $binary_remote_addr zone=discovery_login:10m rate=10r/m;
limit_conn_zone $binary_remote_addr zone=discovery_conn:10m;
```

## Ресурсы и благодарности
- `yadal` от **tomkoid** (Codeberg): https://codeberg.org/tomkoid/yadal — спасибо автору за утилиту и документацию.
- Navidrome: https://www.navidrome.org/ | ListenBrainz: https://listenbrainz.org/ | MusicBrainz: https://musicbrainz.org/ | Nextcloud: https://nextcloud.com/

## Дисклеймеры
- **Вайбкод:** Этот стек и установщик собраны в значительной степени с помощью ИИ. Перед боем обязательно проверь скрипты, права и правки Nginx.
- **Легальность:** Скачивание контента с TIDAL может нарушать правила сервиса или законы об авторском праве. Вся ответственность лежит на пользователе.
