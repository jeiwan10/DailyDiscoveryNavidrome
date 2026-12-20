import os
from typing import Any

SUPPORTED_LANGS = ("en", "de", "es", "ru", "uk", "zh", "ja")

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
        "pf_progress": "Prefetch progress: {done}/{total} ({cached} cached, {errors} errors)",
        "pf_source_summary": "Source [{src}]: fetched={fetched}, queued={queued}, status={status}",
        "pf_stale_warning": "Fetch failed; cache may not be up to date",
        "dd_dry_run": "DRY-RUN mode: checks only, no writes or deletions",
        "dd_api_error": "API error ({endpoint}): {err}; skipping destructive actions",
        "dd_path_guard": "Path guard rejected {path}: {reason}",
        "dd_occ_warn": "Downloaded {count} items, but Nextcloud scan failed (rc={rc})",
        "dd_dedup_missing": "Unindexed downloads filled locally: {count}",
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
        "cap_reached": "Download cap reached ({cap})",
        "breaker": "Circuit breaker triggered after {fails} failures",
        "budget": "Run time budget reached",
        "batch_pause": "Batch pause before next TIDAL downloads",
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
        "web_lock_busy": "Lock is busy",
        "web_task_busy": "Task already running: {task}",
        "web_started_bg": "Started in background",
        "web_scan_bg": "Nextcloud scan started ({scope})",
        "web_scan_start": "Nextcloud scan start: {scope}",
        "web_scan_done": "Nextcloud scan finished",
        "web_nc_busy": "[{tag}] Nextcloud scan lock busy",
        "web_nc_start": "[{tag}] Scanning {rel}",
        "web_nc_err": "[{tag}] Scan error ({rel}): {err}",
        "web_nc_ok": "[{tag}] Scan ok: {out}",
        "web_nc_exc": "[{tag}] Scan exception ({rel}): {exc}",
        "web_dd_start": "Starting {label} (config={cfg})",
        "web_dd_done": "Finished {label}",
        "web_yadal_busy": "[{job}] yadal lock busy",
        "web_yadal_start": "[{job}] yadal {url} -> {outdir} (cfg={cfg}, session={sess})",
        "web_yadal_err": "[{job}] yadal failed (rc={code})",
        "web_yadal_nofiles": "[{job}] No files downloaded",
        "web_yadal_done": "[{job}] Download finished",
        "web_zip_pack": "[{job}] Packing {count} files into {name}",
        "web_zip_ready": "[{job}] ZIP ready: {name}",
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
        "pf_progress": "Прогресс прогрева: {done}/{total} (в кэше={cached}, ошибок={errors})",
        "pf_source_summary": "Источник [{src}]: получено={fetched}, в очереди={queued}, статус={status}",
        "pf_stale_warning": "Запрос сорвался; кэш может быть неактуальным",
        "dd_dry_run": "Режим DRY-RUN: только проверки, без записи и удаления",
        "dd_api_error": "Ошибка API ({endpoint}): {err}; опасные действия пропущены",
        "dd_path_guard": "Проверка пути отклонила {path}: {reason}",
        "dd_occ_warn": "Скачано {count} объектов, но сканирование Nextcloud завершилось с ошибкой (rc={rc})",
        "dd_dedup_missing": "Непроиндексированных загрузок дообрано локально: {count}",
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
        "cap_reached": "Достигнут лимит скачиваний за запуск ({cap})",
        "breaker": "Сработал предохранитель после {fails} ошибок",
        "budget": "Исчерпан лимит времени выполнения",
        "batch_pause": "Пауза между пачками загрузок TIDAL",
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
        "web_lock_busy": "Блокировка занята",
        "web_task_busy": "Задача уже выполняется: {task}",
        "web_started_bg": "Запущено в фоне",
        "web_scan_bg": "Сканирование Nextcloud запущено ({scope})",
        "web_scan_start": "Старт сканирования Nextcloud: {scope}",
        "web_scan_done": "Сканирование Nextcloud завершено",
        "web_nc_busy": "[{tag}] Блокировка сканирования Nextcloud занята",
        "web_nc_start": "[{tag}] Сканирование {rel}",
        "web_nc_err": "[{tag}] Ошибка сканирования ({rel}): {err}",
        "web_nc_ok": "[{tag}] Сканирование ок: {out}",
        "web_nc_exc": "[{tag}] Исключение при сканировании ({rel}): {exc}",
        "web_dd_start": "Запуск {label} (config={cfg})",
        "web_dd_done": "Завершено {label}",
        "web_yadal_busy": "[{job}] Блокировка yadal занята",
        "web_yadal_start": "[{job}] yadal {url} -> {outdir} (cfg={cfg}, session={sess})",
        "web_yadal_err": "[{job}] Ошибка yadal (rc={code})",
        "web_yadal_nofiles": "[{job}] Файлы не скачаны",
        "web_yadal_done": "[{job}] Загрузка завершена",
        "web_zip_pack": "[{job}] Упаковка {count} файлов в {name}",
        "web_zip_ready": "[{job}] ZIP готов: {name}",
    },
}

for _lang in ("de", "es", "uk", "zh", "ja"):
    CATALOG[_lang] = dict(CATALOG["en"])


def normalize_lang(lang: str | None) -> str:
    if not lang:
        return "en"
    base = str(lang).strip().lower().replace("_", "-").split("-")[0]
    return base if base in SUPPORTED_LANGS else "en"


def get_lang(explicit: str | None = None) -> str:
    if explicit:
        return normalize_lang(explicit)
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