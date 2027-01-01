import contextlib
import contextvars
import os
import sqlite3
import threading
import time
from typing import Any, Iterator

from discovery_modules.config import DB_FILE

SUPPORTED_LANGS = ("en", "ru")

_CONTEXT_LANG: contextvars.ContextVar[str] = contextvars.ContextVar("dd_context_lang", default="")

CATALOG: dict[str, dict[str, str]] = {
    "en": {
        "pf_no_lb_user": "ListenBrainz user not set; skipping CF fetch",
        "pf_empty_lb": "ListenBrainz returned empty recommendations",
        "pf_no_new_mbids": "No new MBIDs to prefetch",
        "pf_source_down": "Source unavailable ({err}); keeping existing queue",
        "pf_paused": "MusicBrainz backoff active for {mins} min ({count} queued)",
        "pf_locked": "Another job holds the lock; skipping prefetch",
        "pf_done": "Prefetch finished: added={added}, total={total}",
        "pf_actual": "Cache is up to date ({count} entries)",
        "pf_start": "Prefetch start: cached={cached}, batch={batch}, pending={total}",
        "pf_lb_empty": "ListenBrainz empty response (status={status}, user={user})",
        "pf_lb_non_json": "ListenBrainz non-JSON response ({ctype})",
        "pf_lb_err": "ListenBrainz fetch error: {err}",
        "pf_503_retry": "MBID {mbid}: global 503 retry {n} in {gap}s",
        "pf_503_defer": "MBID global 503 (streak={streak}): deferred {count} items for {mins}m",
        "pf_conn_timeout": "Connection timeout to MusicBrainz ({mbid}); check internet, access to MusicBrainz, and token ({err})",
        "pf_progress": "Prefetch progress: {done}/{total} ({cached} cached, {errors} errors)",
        "pf_source_summary": "Source [{src}]: fetched={fetched}, queued={queued}, status={status}",
        "pf_stale_warning": "Fetch failed; cache may not be up to date",
        "pf_interval_skip": "Prefetch interval not elapsed yet ({hours}h; next in {mins} min)",
        "pf_user_err": "ListenBrainz user fetch error for {lb_user} (HTTP {code}); skipping user without global backoff",
        "dd_dry_run": "DRY-RUN mode: checks only, no writes or deletions",
        "dd_api_error": "API error ({endpoint}): {err}; skipping destructive actions",
        "dd_path_guard": "Path guard rejected {path}: {reason}",
        "dd_occ_warn": "Downloaded {count} items, but Nextcloud scan failed (rc={rc})",
        "dd_dedup_missing": "Unindexed downloads filled locally: {count}",
        "incomplete_scan_warn": "Discovery scan was incomplete; skipping deletion of unconfirmed tracks",
        "init_all": "Initializing all 3 playlists (--init)",
        "pl_busy": "Playlist {name} is currently playing; skipping",
        "pl_rotate": "Rotating playlist: {name}",
        "pl_all_busy": "All playlists are currently playing; nothing updated",
        "pl_updated": "Updated playlist {name} ({pid}): {count} tracks",
        "pl_create_err": "Failed to create playlist: {name}",
        "np_err": "getNowPlaying error: {err}",
        "lib_empty": "Local library is empty",
        "lb_no_user": "ListenBrainz user not set",
        "lb_empty": "ListenBrainz empty (status={status}, user={user})",
        "lb_non_json": "ListenBrainz non-JSON ({ctype})",
        "lb_mbids": "ListenBrainz MBIDs: {total} (cached: {cached})",
        "lb_err": "ListenBrainz error: {err}",
        "mb_global_503": "MusicBrainz global 503; stopping batch (wait ~{wait}s)",
        "mb_skip_http": "MBID {mbid} HTTP {code}: {reason}",
        "mb_skip_exc": "MBID {mbid} error: {err}",
        "mb_progress": "MusicBrainz progress: {idx}/{total}",
        "extra_local": "Added {added} local tracks ({cur}/{total})",
        "cap_reached": "Download cap reached ({cap}); checking remaining recommendations locally",
        "breaker": "Circuit breaker triggered after {fails} failures; checking remaining recommendations locally",
        "budget": "Run time budget reached",
        "batch_pause": "Batch pause before next downloads",
        "tidal_not_found": "Not found on TIDAL: {artist} - {title}",
        "yadal_dl": "yadal: {artist} - {title} ({url}){sess} -> {outdir}",
        "yadal_timeout": "yadal timeout ({sec}s): {artist} - {title}",
        "yadal_err": "yadal error (rc={code}): {err}",
        "dry_run": "[DRY-RUN] {artist} - {title}: {cmd}{sess}",
        "nc_scan_warn": "Nextcloud scan warning ({rel}): {err}",
        "nc_scan_ok": "Nextcloud scanned: {rel}",
        "nc_scan_exc": "Nextcloud scan exception ({rel}): {exc}",
        "keep_liked": "Moving starred track to Various: {name}",
        "del_old": "Removing track older than {days}d: {name}",
        "job_busy": "Busy: another job holds the lock",
        "job_done": "Job {job_id} finished (rc={rc})",
        "job_zip_ready": "ZIP ready: {name}",
        "job_zip_error": "ZIP failed: {err}",
        "job_missing": "Job not found",
        "lock_released": "Released stale/failed lock: {path} ({reason})",
        "web_nc_busy": "[{tag}] Nextcloud scan is already running",
        "web_nc_start": "[{tag}] Starting Nextcloud scan: {rel}",
        "web_nc_err": "[{tag}] Nextcloud scan failed ({rel}): {err}",
        "web_nc_ok": "[{tag}] Nextcloud scan done: {out}",
        "web_nc_exc": "[{tag}] Nextcloud scan exception ({rel}): {exc}",
        "web_dd_start": "[WEB] Starting {label} (user={user})",
        "web_dd_done": "[WEB] Finished {label} (user={user})",
        "web_yadal_busy": "[DL {job}] Another download is already running",
        "web_yadal_start": "[DL {job}] Downloading {url} -> {outdir} (provider={provider})",
        "web_yadal_err": "[DL {job}] Download failed (rc={code})",
        "web_yadal_nofiles": "[DL {job}] No downloaded files found",
        "web_yadal_done": "[DL {job}] Download finished",
        "web_zip_pack": "[DL {job}] Packing {count} files into {name}",
        "web_zip_ready": "[DL {job}] ZIP ready: {name}",
        "web_scan_start": "[WEB] Nextcloud scan started (scope={scope})",
        "web_scan_done": "[WEB] Nextcloud scan finished",
        "web_scan_bg": "Nextcloud scan started in background (scope={scope})",
        "web_lock_busy": "Busy: another job holds the lock",
        "web_task_busy": "Busy: task '{task}' is already running",
        "web_started_bg": "Task queued in background",
        "queue_limit_total": "Job queue is full (limit: {limit}). Please try again later.",
        "queue_limit_user": "Too many queued/running jobs for your account (limit: {limit}).",
        "quota_evict": "[QUOTA] Removing oldest unstarred track ({mb:.1f} MB): {name}",
        "dedup_hardlink": "[DEDUP] Hardlinked from library: {name}",
        "dedup_symlink": "[DEDUP] Symlinked from library: {name}",
        "dedup_copy": "[DEDUP] Copied across filesystems: {name}",
        "storage_not_confirmed": "Storage directories not confirmed yet; please confirm in Web UI",
        "storage_rollback_existing": "Permissions rolled back. Pre-existing directories were NOT deleted: {dirs}",
        "sso_disabled": "SSO access is not enabled for your user yet. Contact your Navidrome administrator.",
        "weekly_updated": "Updated ListenBrainz {name} ({pid}): {count} tracks",
        "weekly_api_partial": "ListenBrainz {name}: skipped update due to {errors} Navidrome search3 API errors",
        "weekly_none_local": "ListenBrainz {name}: none of the {total} tracks matched your local library",
        "dl_scan_failed": "Files downloaded, but Nextcloud scan failed. Use Retry Scan.",
        "lang_updated": "Log language changed to: {code}",
        "login_rate_limited": "Too many login attempts. Please try again later.",
        "standalone_disabled": "This feature is unavailable in downloaders-only mode. Run install.sh --activate-navidrome to enable Navidrome SSO.",
        "local_auth_invalid": "Invalid username or password.",
        "zip_limit_exceeded": "Server ZIP quota/limit exceeded: {reason}",
        "yamdl_lossy_updated": "Yandex Music lossy fallback policy set to: {policy}",
        "qobuz_lossy_updated": "Qobuz lossy fallback policy set to: {policy}",
        "bandcamp_search_blocked": "Bandcamp blocked text search from this server IP (Fastly Client Challenge). Configure a proxy in yt-dlp settings or paste a direct Bandcamp URL (e.g. artist.bandcamp.com).",
    },
    "ru": {
        "pf_no_lb_user": "Не задан пользователь ListenBrainz; пропуск загрузки CF",
        "pf_empty_lb": "ListenBrainz вернул пустой список рекомендаций",
        "pf_no_new_mbids": "Нет новых MBID для прогрева",
        "pf_source_down": "Источник недоступен ({err}); очередь сохранена",
        "pf_paused": "Пауза MusicBrainz ещё {mins} мин (в очереди {count})",
        "pf_locked": "Блокировка занята другим процессом; прогрев пропущен",
        "pf_done": "Прогрев завершён: добавлено={added}, всего в кэше={total}",
        "pf_actual": "Кэш актуален (записей: {count})",
        "pf_start": "Старт прогрева: в кэше={cached}, пачка={batch}, осталось={total}",
        "pf_lb_empty": "Пустой ответ ListenBrainz (status={status}, user={user})",
        "pf_lb_non_json": "Не-JSON ответ ListenBrainz ({ctype})",
        "pf_lb_err": "Ошибка запроса к ListenBrainz: {err}",
        "pf_503_retry": "MBID {mbid}: глобальный 503, повтор {n} через {gap}с",
        "pf_503_defer": "Глобальный 503 MusicBrainz (серия={streak}): отложено {count} на {mins} мин",
        "pf_conn_timeout": "Таймаут соединения с MusicBrainz ({mbid}): проверьте интернет, доступ к MusicBrainz и токен ({err})",
        "pf_progress": "Прогресс прогрева: {done}/{total} (в кэше={cached}, ошибок={errors})",
        "pf_source_summary": "Источник [{src}]: получено={fetched}, в очереди={queued}, статус={status}",
        "pf_stale_warning": "Запрос сорвался; кэш может быть неактуальным",
        "pf_interval_skip": "Интервал прогрева ещё не истёк ({hours}ч; следующий через {mins} мин)",
        "pf_user_err": "Ошибка ListenBrainz для {lb_user} (HTTP {code}); пользователь пропущен без глобального backoff",
        "dd_dry_run": "Режим DRY-RUN: только проверки, без записи и удаления",
        "dd_api_error": "Ошибка API ({endpoint}): {err}; опасные действия пропущены",
        "dd_path_guard": "Проверка пути отклонила {path}: {reason}",
        "dd_occ_warn": "Скачано {count} объектов, но сканирование Nextcloud завершилось с ошибкой (rc={rc})",
        "dd_dedup_missing": "Непроиндексированных загрузок дообрано локально: {count}",
        "incomplete_scan_warn": "Обход папки Discovery был неполным; удаление неподтверждённых треков пропущено",
        "init_all": "Инициализация всех 3 плейлистов (--init)",
        "pl_busy": "Плейлист {name} сейчас играет; пропуск",
        "pl_rotate": "Обновление плейлиста: {name}",
        "pl_all_busy": "Все плейлисты сейчас играют; обновление отложено",
        "pl_updated": "Плейлист {name} ({pid}) обновлён: {count} треков",
        "pl_create_err": "Не удалось создать плейлист: {name}",
        "np_err": "Ошибка getNowPlaying: {err}",
        "lib_empty": "Локальная библиотека пуста",
        "lb_no_user": "Не задан пользователь ListenBrainz",
        "lb_empty": "Пустой ответ ListenBrainz (status={status}, user={user})",
        "lb_non_json": "Не-JSON ответ ListenBrainz ({ctype})",
        "lb_mbids": "MBID из ListenBrainz: {total} (в кэше: {cached})",
        "lb_err": "Ошибка ListenBrainz: {err}",
        "mb_global_503": "Глобальный 503 MusicBrainz; остановка пачки (ожидание ~{wait}с)",
        "mb_skip_http": "MBID {mbid} HTTP {code}: {reason}",
        "mb_skip_exc": "MBID {mbid} ошибка: {err}",
        "mb_progress": "Прогресс MusicBrainz: {idx}/{total}",
        "extra_local": "Добавлено {added} локальных треков ({cur}/{total})",
        "cap_reached": "Достигнут лимит скачиваний ({cap}); оставшиеся рекомендации проверяются локально",
        "breaker": "Сработал предохранитель после {fails} ошибок; оставшиеся рекомендации проверяются локально",
        "budget": "Исчерпан лимит времени выполнения",
        "batch_pause": "Пауза между пачками загрузок",
        "tidal_not_found": "Не найдено на TIDAL: {artist} - {title}",
        "yadal_dl": "yadal: {artist} - {title} ({url}){sess} -> {outdir}",
        "yadal_timeout": "Таймаут yadal ({sec}с): {artist} - {title}",
        "yadal_err": "Ошибка yadal (rc={code}): {err}",
        "dry_run": "[DRY-RUN] {artist} - {title}: {cmd}{sess}",
        "nc_scan_warn": "Предупреждение сканирования Nextcloud ({rel}): {err}",
        "nc_scan_ok": "Nextcloud просканирован: {rel}",
        "nc_scan_exc": "Исключение при сканировании Nextcloud ({rel}): {exc}",
        "keep_liked": "Перенос избранного трека в Various: {name}",
        "del_old": "Удаление трека старше {days} дн.: {name}",
        "job_busy": "Занято: блокировка удерживается другим заданием",
        "job_done": "Задание {job_id} завершено (rc={rc})",
        "job_zip_ready": "ZIP готов: {name}",
        "job_zip_error": "Ошибка ZIP: {err}",
        "job_missing": "Задание не найдено",
        "lock_released": "Снята зависшая/упавшая блокировка: {path} ({reason})",
        "web_nc_busy": "[{tag}] Сканирование Nextcloud уже выполняется",
        "web_nc_start": "[{tag}] Запуск сканирования Nextcloud: {rel}",
        "web_nc_err": "[{tag}] Ошибка сканирования Nextcloud ({rel}): {err}",
        "web_nc_ok": "[{tag}] Сканирование Nextcloud завершено: {out}",
        "web_nc_exc": "[{tag}] Исключение при сканировании Nextcloud ({rel}): {exc}",
        "web_dd_start": "[WEB] Запуск {label} (пользователь={user})",
        "web_dd_done": "[WEB] Завершено {label} (пользователь={user})",
        "web_yadal_busy": "[DL {job}] Другая загрузка уже выполняется",
        "web_yadal_start": "[DL {job}] Загрузка {url} -> {outdir} (провайдер={provider})",
        "web_yadal_err": "[DL {job}] Ошибка загрузки (rc={code})",
        "web_yadal_nofiles": "[DL {job}] Скачанные файлы не найдены",
        "web_yadal_done": "[DL {job}] Загрузка завершена",
        "web_zip_pack": "[DL {job}] Упаковка {count} файлов в {name}",
        "web_zip_ready": "[DL {job}] ZIP готов: {name}",
        "web_scan_start": "[WEB] Сканирование Nextcloud запущено (scope={scope})",
        "web_scan_done": "[WEB] Сканирование Nextcloud завершено",
        "web_scan_bg": "Сканирование Nextcloud запущено в фоне (scope={scope})",
        "web_lock_busy": "Занято: блокировка удерживается другим процессом",
        "web_task_busy": "Занято: уже выполняется задача «{task}»",
        "web_started_bg": "Задача поставлена в очередь",
        "queue_limit_total": "Очередь задач переполнена (лимит: {limit}). Попробуйте позже.",
        "queue_limit_user": "Слишком много активных/ожидающих задач для вашего аккаунта (лимит: {limit}).",
        "quota_evict": "[QUOTA] Удаление самого старого нелайкнутого трека ({mb:.1f} МБ): {name}",
        "dedup_hardlink": "[DEDUP] Создан хардлинк из библиотеки: {name}",
        "dedup_symlink": "[DEDUP] Создан симлинк из библиотеки: {name}",
        "dedup_copy": "[DEDUP] Скопировано между разделами: {name}",
        "storage_not_confirmed": "Папки хранения ещё не подтверждены; подтвердите их в веб-панели",
        "storage_rollback_existing": "Права откачены. Уже существовавшие папки НЕ удалялись и остались на диске: {dirs}",
        "sso_disabled": "Доступ по SSO для вашей учётной записи пока не активирован. Обратитесь к администратору Navidrome.",
        "weekly_updated": "Обновлён плейлист ListenBrainz {name} ({pid}): {count} треков",
        "weekly_api_partial": "ListenBrainz {name}: обновление пропущено из-за {errors} ошибок поиска Navidrome search3",
        "weekly_none_local": "ListenBrainz {name}: ни один из {total} треков не найден в вашей библиотеке",
        "dl_scan_failed": "Файлы скачаны, но сканирование Nextcloud завершилось с ошибкой. Повторите скан.",
        "lang_updated": "Язык новых логов изменён на: {code}",
        "login_rate_limited": "Слишком много попыток входа. Попробуйте позже.",
        "standalone_disabled": "Эта функция недоступна в режиме «только загрузчики». Выполните install.sh --activate-navidrome для включения Navidrome SSO.",
        "local_auth_invalid": "Неверное имя пользователя или пароль.",
        "zip_limit_exceeded": "Превышен серверный лимит/бюджет ZIP: {reason}",
        "yamdl_lossy_updated": "Политика lossy для Яндекс.Музыки установлена: {policy}",
        "qobuz_lossy_updated": "Политика lossy для Qobuz установлена: {policy}",
        "bandcamp_search_blocked": "Bandcamp заблокировал текстовый поиск с IP этого сервера (проверка Fastly Client Challenge). Укажите прокси в настройках yt-dlp или вставьте прямую ссылку Bandcamp (например artist.bandcamp.com).",
    },
}


def normalize_lang(lang: str | None) -> str:
    if not lang:
        return "en"
    base = str(lang).strip().lower().replace("_", "-").split("-")[0]
    return base if base in SUPPORTED_LANGS else "en"


_LANG_CACHE_LOCK = threading.Lock()
_LANG_CACHE_VAL = ""
_LANG_CACHE_TS = 0.0
_LANG_CACHE_TTL = 3.0


def _read_db_ui_lang() -> str:
    global _LANG_CACHE_VAL, _LANG_CACHE_TS
    if not DB_FILE.is_file():
        return ""
    now = time.monotonic()
    with _LANG_CACHE_LOCK:
        if (now - _LANG_CACHE_TS) < _LANG_CACHE_TTL:
            return _LANG_CACHE_VAL
    val = ""
    try:
        conn = sqlite3.connect(f"file:{DB_FILE}?mode=ro", uri=True, timeout=2.0)
        try:
            row = conn.execute("SELECT value FROM app_settings WHERE key='ui_lang'").fetchone()
            if row and row[0]:
                val = normalize_lang(str(row[0]))
        finally:
            conn.close()
    except Exception:
        val = ""
    with _LANG_CACHE_LOCK:
        _LANG_CACHE_VAL = val
        _LANG_CACHE_TS = now
    return val


@contextlib.contextmanager
def lang_context(lang: str | None) -> Iterator[None]:
    if not lang:
        yield
        return
    token = _CONTEXT_LANG.set(normalize_lang(lang))
    try:
        yield
    finally:
        _CONTEXT_LANG.reset(token)


def get_lang(explicit: str | None = None) -> str:
    if explicit:
        return normalize_lang(explicit)
    ctx_lang = _CONTEXT_LANG.get("")
    if ctx_lang:
        return normalize_lang(ctx_lang)
    db_lang = _read_db_ui_lang()
    if db_lang:
        return db_lang
    for env_key in ("UI_LANG", "LC_ALL", "LANG"):
        val = os.environ.get(env_key)
        if val:
            norm = normalize_lang(val)
            if norm != "en" or env_key == "UI_LANG":
                return norm
    return "en"


def tr(key: str, lang: str | None = None, **kwargs: Any) -> str:
    code = get_lang(lang)
    template = CATALOG.get(code, CATALOG["en"]).get(key) or CATALOG["en"].get(key) or key
    try:
        return template.format(**kwargs)
    except Exception:
        return template


UI_LANG = os.getenv("UI_LANG", "en")