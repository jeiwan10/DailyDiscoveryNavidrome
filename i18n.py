#!/usr/bin/env python3
import os
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent


def _load_ui_lang() -> str:
    env_lang = os.getenv("UI_LANG", "").strip().lower()
    if env_lang:
        return env_lang
    env_path = SCRIPT_DIR / ".env"
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = line.strip()
            if line.startswith("UI_LANG="):
                return line.split("=", 1)[1].strip().strip('"').strip("'").lower()
    return "en"


SUPPORTED_LANGS = ("en", "de", "es", "ru", "uk", "zh", "ja")
UI_LANG = _load_ui_lang()
if UI_LANG not in SUPPORTED_LANGS:
    UI_LANG = "en"

MESSAGES: dict[str, dict[str, str]] = {
    "en": {
        "pl_create_err": "Failed to get ID of created playlist '{name}'",
        "pl_updated": "[ok] Playlist '{name}' (ID: {pid}) updated ({count} tracks).",
        "np_err": "[warn] Failed to check getNowPlaying: {err}",
        "nc_scan_warn": "[warn] occ files:scan ({rel}): {err}",
        "nc_scan_ok": "[nc] Nextcloud index updated: {rel}",
        "nc_scan_exc": "[warn] Error running occ files:scan ({rel}): {exc}",
        "keep_liked": "[keep] Starred -> moving to Various: {name}",
        "del_old": "[del] Not starred after {days} days (st_ctime) -> deleting: {name}",
        "lb_no_user": "[warn] LISTENBRAINZ_USER is not set — skipping ListenBrainz recommendations.",
        "lb_empty": "[info] ListenBrainz returned {status}: no CF recommendations for '{user}' yet.",
        "lb_non_json": "[warn] ListenBrainz returned non-JSON ({ctype}) — skipping CF recommendations.",
        "lb_mbids": "[lb] Received MBIDs: {total} (cached: {cached}).",
        "mb_global_503": "[warn] MusicBrainz global 503 (Retry-After: {wait}s) — stopping MBID resolve for this run.",
        "mb_skip_http": "[warn] Skipping MBID {mbid}: HTTP {code}: {reason}",
        "mb_skip_exc": "[warn] Skipping MBID {mbid}: {err}",
        "mb_progress": "[mb] Processed {idx}/{total} MBIDs...",
        "lb_err": "[warn] Error fetching ListenBrainz recommendations: {err}",
        "tidal_not_found": "[skip] No TIDAL URL/ID found for: {artist} - {title}",
        "dry_run": "[dry-run] {artist} - {title} -> {cmd}{sess}",
        "yadal_dl": "[yadal] Downloading: {artist} - {title} ({url}){sess} -> {outdir}",
        "yadal_timeout": "[timeout] Timeout ({sec}s) while downloading: {artist} - {title}",
        "yadal_err": "[error] yadal exited with code {code}: {err}",
        "cap_reached": "[cap] Reached max downloads per run ({cap}).",
        "breaker": "[breaker] Stop: {fails} consecutive yadal errors — stopping downloads.",
        "budget": "[budget] Run time limit reached — stopping new downloads.",
        "batch_pause": "[pause] Pausing between TIDAL download batches...",
        "extra_local": "[info] Added {added} extra tracks from library ({cur}/{total}).",
        "init_all": "[init] Initial setup: building all 3 playlists.",
        "pl_busy": "[busy] Track from '{name}' is playing — skipping, trying next.",
        "pl_rotate": "[rotate] Selected oldest idle playlist for update: '{name}'.",
        "pl_all_busy": "[skip] All 3 playlists are currently playing — update deferred.",
        "lib_empty": "[error] Local Navidrome library is empty or unreachable via API.",
        # mb_prefetch
        "pf_lb_empty": "[lb] Status {status} (empty) for '{user}'.",
        "pf_lb_non_json": "[warn] ListenBrainz returned non-JSON ({ctype}).",
        "pf_paused": "[skip] MBID queue paused for ~{mins} min ({count} left).",
        "pf_lb_err": "[warn] Failed to refresh list from ListenBrainz: {err}",
        "pf_actual": "[ok] Cache is up to date ({count} entries), no new MBIDs.",
        "pf_start": "[prefetch] Cached: {cached}, processing now: {batch} of {total}.",
        "pf_503_retry": "[warn] MusicBrainz global 503 on {mbid} (attempt {n}/3) — waiting {gap:.1f}s.",
        "pf_503_defer": "[warn] MusicBrainz global 503 (3/3, streak {streak}) — deferred {count} MBIDs for {mins} min.",
        "pf_done": "[done] Added to cache: {added}, total cached: {total}.",
        # web_panel
        "web_nc_busy": "[{tag}] occ files:scan already running — skipping duplicate.",
        "web_nc_start": "[{tag}] Nextcloud files:scan -> {rel}",
        "web_nc_err": "[{tag}] occ files:scan error ({rel}): {err}",
        "web_nc_ok": "[{tag}] Done: {out}",
        "web_nc_exc": "[{tag}] occ files:scan exception ({rel}): {exc}",
        "web_dd_start": "\n=== [WEB] Starting: {label} (config={cfg}) ===",
        "web_dd_done": "=== [WEB] Finished: {label} ===\n",
        "web_yadal_busy": "[YADAL {job}] Skipped: yadal is already busy.",
        "web_yadal_start": "\n=== [YADAL {job}] {url} -> {outdir} (config={cfg}, session={sess}) ===",
        "web_yadal_err": "[YADAL {job}] Error, exit code {code}",
        "web_yadal_nofiles": "[YADAL {job}] No files found after download.",
        "web_zip_pack": "[YADAL {job}] Packing {count} file(s) into {name}...",
        "web_zip_ready": "[YADAL {job}] ZIP ready: {name}",
        "web_yadal_done": "[YADAL {job}] Done.",
        "web_scan_start": "\n=== [NC] Manual scan ({scope}) ===",
        "web_scan_done": "=== [NC] Finished ===\n",
        "web_lock_busy": "Script is already running (lock is held).",
        "web_task_busy": "Already running: {task}",
        "web_started_bg": "Started in background.",
        "web_scan_bg": "Scan ({scope}) started in background.",
    },
    "ru": {
        "pl_create_err": "Не удалось получить ID созданного плейлиста '{name}'",
        "pl_updated": "[ok] Плейлист '{name}' (ID: {pid}) обновлён ({count} треков).",
        "np_err": "[warn] Не удалось проверить getNowPlaying: {err}",
        "nc_scan_warn": "[warn] occ files:scan ({rel}): {err}",
        "nc_scan_ok": "[nc] Обновлён индекс Nextcloud: {rel}",
        "nc_scan_exc": "[warn] Ошибка запуска occ files:scan ({rel}): {exc}",
        "keep_liked": "[keep] Лайкнуто -> переношу в Various: {name}",
        "del_old": "[del] Не лайкнуто за {days} дн. (st_ctime) -> удаляю: {name}",
        "lb_no_user": "[warn] LISTENBRAINZ_USER не задан — пропускаю рекомендации ListenBrainz.",
        "lb_empty": "[info] ListenBrainz вернул {status}: CF-рекомендаций для '{user}' пока нет.",
        "lb_non_json": "[warn] ListenBrainz вернул не-JSON ({ctype}) — пропускаю CF-рекомендации.",
        "lb_mbids": "[lb] Получено MBID: {total} (в кэше: {cached}).",
        "mb_global_503": "[warn] MusicBrainz global 503 (Retry-After: {wait}s) — останавливаю резолв MBID на этот запуск.",
        "mb_skip_http": "[warn] Пропускаю MBID {mbid}: HTTP {code}: {reason}",
        "mb_skip_exc": "[warn] Пропускаю MBID {mbid}: {err}",
        "mb_progress": "[mb] Обработано {idx}/{total} MBID...",
        "lb_err": "[warn] Ошибка получения рекомендаций ListenBrainz: {err}",
        "tidal_not_found": "[skip] Не нашлась ссылка/ID на TIDAL для: {artist} - {title}",
        "dry_run": "[dry-run] {artist} - {title} -> {cmd}{sess}",
        "yadal_dl": "[yadal] Скачиваю: {artist} - {title} ({url}){sess} -> {outdir}",
        "yadal_timeout": "[timeout] Превышен таймаут ({sec}с) при скачивании: {artist} - {title}",
        "yadal_err": "[error] yadal завершился с кодом {code}: {err}",
        "cap_reached": "[cap] Достигнут лимит скачиваний за запуск ({cap}).",
        "breaker": "[breaker] Стоп-кран: {fails} ошибок yadal подряд — прекращаю загрузку.",
        "budget": "[budget] Исчерпан лимит времени на скачивание новых треков — прекращаю загрузку.",
        "batch_pause": "[pause] Пауза между пачками загрузок TIDAL...",
        "extra_local": "[info] Докинул {added} разнообразных треков из библиотеки ({cur}/{total}).",
        "init_all": "[init] Первичная инициализация: формирую все 3 плейлиста.",
        "pl_busy": "[busy] Сейчас играет трек из '{name}' — пропускаю его, пробую следующий.",
        "pl_rotate": "[rotate] Выбран самый старый свободный плейлист для обновления: '{name}'.",
        "pl_all_busy": "[skip] Треки из всех трёх плейлистов сейчас воспроизводятся — обновление отложено.",
        "lib_empty": "[error] Локальная библиотека в Navidrome пуста или недоступна по API.",
        "pf_lb_empty": "[lb] Статус {status} (пусто) для '{user}'.",
        "pf_lb_non_json": "[warn] ListenBrainz вернул не-JSON ({ctype}).",
        "pf_paused": "[skip] Очередь MBID на паузе ещё ~{mins} мин (осталось {count}).",
        "pf_lb_err": "[warn] Не удалось обновить список с ListenBrainz: {err}",
        "pf_actual": "[ok] Кэш актуален ({count} записей), новых MBID нет.",
        "pf_start": "[prefetch] В кэше: {cached}, к разбору сейчас: {batch} из {total}.",
        "pf_503_retry": "[warn] MusicBrainz global 503 на {mbid} (попытка {n}/3) — жду {gap:.1f}с.",
        "pf_503_defer": "[warn] MusicBrainz global 503 (3/3, серия {streak}) — отложил {count} MBID на {mins} мин.",
        "pf_done": "[done] Добавлено в кэш: {added}, всего в кэше: {total}.",
        "web_nc_busy": "[{tag}] occ files:scan уже выполняется — пропускаю дубликат.",
        "web_nc_start": "[{tag}] Nextcloud files:scan -> {rel}",
        "web_nc_err": "[{tag}] Ошибка occ files:scan ({rel}): {err}",
        "web_nc_ok": "[{tag}] Готово: {out}",
        "web_nc_exc": "[{tag}] Исключение occ files:scan ({rel}): {exc}",
        "web_dd_start": "\n=== [WEB] Запуск: {label} (config={cfg}) ===",
        "web_dd_done": "=== [WEB] Завершено: {label} ===\n",
        "web_yadal_busy": "[YADAL {job}] Пропущено: yadal уже занят.",
        "web_yadal_start": "\n=== [YADAL {job}] {url} -> {outdir} (config={cfg}, session={sess}) ===",
        "web_yadal_err": "[YADAL {job}] Ошибка, код {code}",
        "web_yadal_nofiles": "[YADAL {job}] Файлы не найдены после загрузки.",
        "web_zip_pack": "[YADAL {job}] Упаковываю {count} файл(ов) в {name}...",
        "web_zip_ready": "[YADAL {job}] ZIP готов: {name}",
        "web_yadal_done": "[YADAL {job}] Готово.",
        "web_scan_start": "\n=== [NC] Ручное сканирование ({scope}) ===",
        "web_scan_done": "=== [NC] Завершено ===\n",
        "web_lock_busy": "Скрипт уже запущен (lock занят).",
        "web_task_busy": "Уже выполняется: {task}",
        "web_started_bg": "Запущено в фоне.",
        "web_scan_bg": "Сканирование ({scope}) запущено в фоне.",
    },
    "de": {
        "pl_updated": "[ok] Playlist '{name}' (ID: {pid}) aktualisiert ({count} Titel).",
        "keep_liked": "[keep] Favorit -> verschiebe nach Various: {name}",
        "del_old": "[del] Nicht favorisiert nach {days} Tagen -> lösche: {name}",
        "yadal_dl": "[yadal] Lade herunter: {artist} - {title} ({url}){sess} -> {outdir}",
        "yadal_err": "[error] yadal beendet mit Code {code}: {err}",
        "pl_rotate": "[rotate] Älteste freie Playlist gewählt: '{name}'.",
        "web_dd_start": "\n=== [WEB] Start: {label} (config={cfg}) ===",
        "web_dd_done": "=== [WEB] Fertig: {label} ===\n",
        "web_zip_ready": "[YADAL {job}] ZIP bereit: {name}",
        "web_yadal_done": "[YADAL {job}] Fertig.",
        "web_started_bg": "Im Hintergrund gestartet.",
    },
    "es": {
        "pl_updated": "[ok] Lista '{name}' (ID: {pid}) actualizada ({count} pistas).",
        "keep_liked": "[keep] Favorita -> moviendo a Various: {name}",
        "del_old": "[del] Sin favorito tras {days} días -> eliminando: {name}",
        "yadal_dl": "[yadal] Descargando: {artist} - {title} ({url}){sess} -> {outdir}",
        "yadal_err": "[error] yadal terminó con código {code}: {err}",
        "pl_rotate": "[rotate] Lista libre más antigua seleccionada: '{name}'.",
        "web_dd_start": "\n=== [WEB] Inicio: {label} (config={cfg}) ===",
        "web_dd_done": "=== [WEB] Finalizado: {label} ===\n",
        "web_zip_ready": "[YADAL {job}] ZIP listo: {name}",
        "web_yadal_done": "[YADAL {job}] Listo.",
        "web_started_bg": "Iniciado en segundo plano.",
    },
    "uk": {
        "pl_updated": "[ok] Плейлист '{name}' (ID: {pid}) оновлено ({count} треків).",
        "keep_liked": "[keep] Вподобано -> переношу в Various: {name}",
        "del_old": "[del] Не вподобано за {days} дн. -> видаляю: {name}",
        "yadal_dl": "[yadal] Завантажую: {artist} - {title} ({url}){sess} -> {outdir}",
        "yadal_err": "[error] yadal завершився з кодом {code}: {err}",
        "pl_rotate": "[rotate] Обрано найстаріший вільний плейлист: '{name}'.",
        "web_dd_start": "\n=== [WEB] Запуск: {label} (config={cfg}) ===",
        "web_dd_done": "=== [WEB] Завершено: {label} ===\n",
        "web_zip_ready": "[YADAL {job}] ZIP готовий: {name}",
        "web_yadal_done": "[YADAL {job}] Готово.",
        "web_started_bg": "Запущено у фоні.",
    },
    "zh": {
        "pl_updated": "[ok] 播放列表 '{name}' (ID: {pid}) 已更新 ({count} 首)。",
        "keep_liked": "[keep] 已收藏 -> 移动到 Various: {name}",
        "del_old": "[del] 超过 {days} 天未收藏 -> 删除: {name}",
        "yadal_dl": "[yadal] 正在下载: {artist} - {title} ({url}){sess} -> {outdir}",
        "yadal_err": "[error] yadal 退出码 {code}: {err}",
        "pl_rotate": "[rotate] 选择最久未更新的空闲列表: '{name}'。",
        "web_dd_start": "\n=== [WEB] 启动: {label} (config={cfg}) ===",
        "web_dd_done": "=== [WEB] 完成: {label} ===\n",
        "web_zip_ready": "[YADAL {job}] ZIP 已就绪: {name}",
        "web_yadal_done": "[YADAL {job}] 完成。",
        "web_started_bg": "已在后台启动。",
    },
    "ja": {
        "pl_updated": "[ok] プレイリスト '{name}' (ID: {pid}) を更新しました ({count} 曲)。",
        "keep_liked": "[keep] お気に入り -> Various へ移動: {name}",
        "del_old": "[del] {days} 日間お気に入りなし -> 削除: {name}",
        "yadal_dl": "[yadal] ダウンロード中: {artist} - {title} ({url}){sess} -> {outdir}",
        "yadal_err": "[error] yadal 終了コード {code}: {err}",
        "pl_rotate": "[rotate] 最も古い待機中プレイリストを選択: '{name}'。",
        "web_dd_start": "\n=== [WEB] 開始: {label} (config={cfg}) ===",
        "web_dd_done": "=== [WEB] 完了: {label} ===\n",
        "web_zip_ready": "[YADAL {job}] ZIP 準備完了: {name}",
        "web_yadal_done": "[YADAL {job}] 完了。",
        "web_started_bg": "バックグラウンドで開始しました。",
    },
}


def tr(key: str, **kwargs: object) -> str:
    lang_map = MESSAGES.get(UI_LANG) or MESSAGES["en"]
    template = lang_map.get(key) or MESSAGES["en"].get(key, key)
    if kwargs:
        try:
            return template.format(**kwargs)
        except Exception:
            return template
    return template
