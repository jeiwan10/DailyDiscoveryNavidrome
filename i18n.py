import os
from typing import Any

SUPPORTED_LANGS = ("en", "de", "es", "ru", "uk", "zh", "ja")

CATALOG: dict[str, dict[str, str]] = {
    "en": {
        "pf_no_lb_user": "ListenBrainz user not set; skipping CF fetch",
        "pf_empty_lb": "ListenBrainz returned empty recommendations",
        "pf_no_new_mbids": "No new MBIDs to prefetch",
        "pf_source_down": "Source unavailable ({err}); keeping existing queue",
        "pf_paused": "MusicBrainz backoff active until {until}",
        "pf_locked": "Another job holds the lock; skipping prefetch",
        "pf_done": "Prefetch finished: cached={cached}, with_isrc={with_isrc}, pending={pending}, retries={retries}",
        "pf_progress": "Prefetch progress: {done}/{total} ({cached} cached, {errors} errors)",
        "pf_source_summary": "Source [{src}]: fetched={fetched}, queued={queued}, status={status}",
        "pf_stale_warning": "Fetch failed; cache may not be up to date",
        "dd_dry_run": "DRY-RUN mode: checks only, no writes or deletions",
        "dd_api_error": "API error ({endpoint}): {err}; skipping destructive actions",
        "dd_path_guard": "Path guard rejected {path}: {reason}",
        "dd_occ_warn": "Downloaded {count} items, but Nextcloud scan failed (rc={rc})",
        "dd_dedup_missing": "Unindexed downloads filled locally: {count}",
        "job_busy": "Busy: another job holds the lock",
        "job_done": "Job {job_id} finished (rc={rc})",
        "job_zip_ready": "ZIP ready: {name}",
        "job_zip_error": "ZIP failed: {err}",
        "job_missing": "Job not found",
    },
    "ru": {
        "pf_no_lb_user": "Не задан пользователь ListenBrainz; пропуск загрузки CF",
        "pf_empty_lb": "ListenBrainz вернул пустой список рекомендаций",
        "pf_no_new_mbids": "Нет новых MBID для прогрева",
        "pf_source_down": "Источник недоступен ({err}); очередь сохранена",
        "pf_paused": "Пауза MusicBrainz до {until}",
        "pf_locked": "Блокировка занята другим процессом; прогрев пропущен",
        "pf_done": "Прогрев завершён: в кэше={cached}, с ISRC={with_isrc}, в очереди={pending}, повторов={retries}",
        "pf_progress": "Прогресс прогрева: {done}/{total} (в кэше={cached}, ошибок={errors})",
        "pf_source_summary": "Источник [{src}]: получено={fetched}, в очереди={queued}, статус={status}",
        "pf_stale_warning": "Запрос сорвался; кэш может быть неактуальным",
        "dd_dry_run": "Режим DRY-RUN: только проверки, без записи и удаления",
        "dd_api_error": "Ошибка API ({endpoint}): {err}; опасные действия пропущены",
        "dd_path_guard": "Проверка пути отклонила {path}: {reason}",
        "dd_occ_warn": "Скачано {count} объектов, но сканирование Nextcloud завершилось с ошибкой (rc={rc})",
        "dd_dedup_missing": "Непроиндексированных загрузок дообрано локально: {count}",
        "job_busy": "Занято: блокировка удерживается другим заданием",
        "job_done": "Задание {job_id} завершено (rc={rc})",
        "job_zip_ready": "ZIP готов: {name}",
        "job_zip_error": "Ошибка ZIP: {err}",
        "job_missing": "Задание не найдено",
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