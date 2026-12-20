# Daily Discovery

Автоматизований портал відкриття музики та завантаження з TIDAL поверх Navidrome (Subsonic API), CF-рекомендацій ListenBrainz, `yadal` та опціонального сканування Nextcloud (`occ`).

## Що робить
- Ротує три плейлисти `Daily Discovery` (`Daily Discovery 1–3`) у пропорції 50/50: локальна бібліотека + нові треки через ListenBrainz / MusicBrainz / TIDAL.
- Обмежує кількість треків на виконавця (`MAX_PER_ARTIST`), прибирає дублі та дотримується антибан-пауз.
- Обробляє відгуки: переносить вподобані треки з `DailyDiscovery` у `Various` і видаляє невподобані після `RETENTION_DAYS`.
- Прогріває кеш MusicBrainz у фоні через `mb_prefetch.py` і systemd timer.
- Надає вебінтерфейс FastAPI (`web_panel.py` + `index.html`) із логами, 3 профілями `yadal` (`config_single`, `config_album`, `config`) та ZIP.

## Перед запуском
1. Переконайтеся, що **Navidrome** (або інший сервер із Subsonic API) запущений і доступний.
2. Зареєструйтеся на **ListenBrainz** (за потреби отримайте токен).
3. Налаштуйте зворотний проксі (**Nginx**) із Basic Auth для HTTPS.
4. Перевірте права `www-data` на папки з музикою.

## Режими інсталятора
- `sudo ./install.sh` — повна інтерактивна установка.
- `sudo ./install.sh --check` — dry-run перевірка без змін.
- `sudo ./install.sh --update` — оновлення коду, UI та юнітів зі збереженням `.env`, сесій, стану й кешів.
- `sudo ./install.sh --reconfigure` — перезапис змінних, антибану, очищення, шаблонів і Nginx.
- `sudo ./install.sh --lang <en|de|es|ru|uk|zh|ja>` — глобальна зміна локалі, UTF-8 і перезапуск сервісу.

## Змінні `.env`
- `UI_LANG`, `LANG`, `LC_ALL` — мова логів/інтерфейсу та системна UTF-8 локаль.
- `NAVIDROME_URL`, `ND_USER`, `ND_PASS` — адреса й облікові дані Subsonic API.
- `LISTENBRAINZ_USER`, `LISTENBRAINZ_TOKEN` — логін і токен ListenBrainz.
- `MB_USER_AGENT` — контактний User-Agent за вимогами API ListenBrainz/MusicBrainz (лише локально в `.env`).
- `WEB_USER`, `WEB_PASS`, `WEB_PORT` — доступ і порт панелі (`/etc/nginx/.htpasswd_discovery`).
- `YADAL_BIN`, `YADAL_CMD_TEMPLATE`, `TIDAL_SESSION_FILES`, `TIDAL_COUNTRY` — бінарник `yadal`, шаблон, ротація сесій і країна.
- `NEXTCLOUD_ENABLED`, `NEXTCLOUD_OCC_CMD`, `NEXTCLOUD_USER` — інтеграція `occ files:scan`.
- `MUSIC_ROOT`, `DISCOVERY_DIR`, `VARIOUS_DIR`, `VARIOUS_ALBUMS_DIR` — каталоги музики.
- `MAX_DOWNLOADS_PER_RUN`, `YADAL_MAX_FAILURES`, `YADAL_DELAY_*`, `YADAL_BATCH_*`, `CRON_SLEEP_MAX_SEC` — антибан-ліміти.
- `RETENTION_DAYS`, `MB_RETRY_DELAY_MINUTES` — ретеншн і пауза при 503.

## Сервіси, шляхи, діагностика та Nginx

- Сервіси: `discovery-web.service`, `discovery-mb-prefetch.service`, `discovery-mb-prefetch.timer`.
- Діагностика: `sudo bash install.sh --check`, `sudo -u navidrome /opt/daily_discovery/venv/bin/python /opt/daily_discovery/daily_discovery.py --dry-run`.
- Шляхи: `/opt/daily_discovery` (`root:root`), `logs/` і `.env` (користувач служби), `/etc/nginx/.htpasswd_discovery`.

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

## Ресурси та подяки
- `yadal` від **tomkoid** (Codeberg): https://codeberg.org/tomkoid/yadal — подяка автору за утиліту й документацію.
- Navidrome: https://www.navidrome.org/ | ListenBrainz: https://listenbrainz.org/ | MusicBrainz: https://musicbrainz.org/ | Nextcloud: https://nextcloud.com/

## Застереження
- **Вайбкод:** Проєкт значною мірою зібрано за допомогою ШІ. Перевіряйте скрипти, права та конфіги Nginx перед продом.
- **Правовий аспект:** Завантаження з TIDAL може порушувати умови сервісу або авторське право. Відповідальність несе користувач.
