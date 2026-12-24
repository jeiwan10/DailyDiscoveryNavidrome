#!/usr/bin/env python3
import contextlib
import json
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from discovery_modules.config import SCRIPT_DIR, STATE_DIR, env_int, env_str
from discovery_modules.db import (
    claim_next_job,
    cleanup_expired_zip_jobs,
    cleanup_old_jobs,
    delete_job_files,
    record_job_files,
    finish_job,
    enqueue_job_with_limits,
    get_conn,
    get_playlist_schedule_status,
    get_system_nd_creds,
    get_user,
    get_user_storage,
    list_users,
    mark_playlist_schedule_run,
    init_db,
    mark_interrupted_jobs,
    update_job_progress,
)
from discovery_modules.i18n import lang_context, tr
from discovery_modules.local_auth import is_downloaders_only
from discovery_modules.logger import log_msg
from discovery_modules.providers import get_provider
from discovery_modules.providers.base import (
    clear_job_cancel,
    detect_provider_from_url_shared,
    normalize_media_url_shared,
    redact_secrets,
    register_job_cancel,
)
from discovery_modules.storage import AUDIO_EXTS, is_path_inside, run_nextcloud_scan_for_user

ZIP_ROOT = Path(env_str("YADAL_TMP_DIR", str(STATE_DIR / "dailydiscoveryjobs")))
ZIP_ROOT.mkdir(parents=True, exist_ok=True)

_WORKER_EVENT = threading.Event()
_WORKER_STARTED = False
_WORKER_THREAD: threading.Thread | None = None
_WORKER_LOCK = threading.Lock()
def _mask_sensitive(text: str) -> str:
    return redact_secrets(text)


def _safe_job_error(provider_name: str, detail: str) -> str:
    cleaned = (detail or "").strip()
    if cleaned in ("No audio files were downloaded", "timeout (900s)", "timeout", "cancelled") or re.fullmatch(r"rc=-?\d+", cleaned):
        return f"{provider_name}: {cleaned}"
    if cleaned.startswith("No audio files were downloaded"):
        return f"{provider_name}: {cleaned[:100]}"
    if cleaned.endswith("not configured for this user") or cleaned.endswith("not installed or unavailable") or cleaned.endswith("incompatible"):
        return cleaned[:120]
    return f"Provider '{provider_name}' failed"


def _build_multipart_zips(
    dl_dir: Path,
    job_dir: Path,
    files: list[Path],
    base_name: str,
    part_max_bytes: int,
) -> list[dict]:
    """Splits files across one or more ZIP_STORED archives <= part_max_bytes each."""
    ordered = sorted(files, key=lambda p: str(p.relative_to(dl_dir)))
    buckets: list[list[Path]] = []
    cur_bucket: list[Path] = []
    cur_size = 0
    for f in ordered:
        fsize = f.stat().st_size if f.exists() else 0
        if part_max_bytes > 0 and cur_bucket and (cur_size + fsize) > part_max_bytes:
            buckets.append(cur_bucket)
            cur_bucket = []
            cur_size = 0
        cur_bucket.append(f)
        cur_size += fsize
    if cur_bucket:
        buckets.append(cur_bucket)

    total_parts = len(buckets)
    parts_meta: list[dict] = []
    exp_ts = time.time() + 900
    for idx, bucket in enumerate(buckets, 1):
        zip_name = f"{base_name}.zip" if total_parts == 1 else f"{base_name}_part{idx}_of_{total_parts}.zip"
        zip_path = job_dir / zip_name
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_STORED) as zf:
            for f in bucket:
                zf.write(f, arcname=f.relative_to(dl_dir))
        parts_meta.append({
            "part": idx,
            "total": total_parts,
            "zip_path": str(zip_path),
            "zip_filename": zip_name,
            "size_bytes": zip_path.stat().st_size,
            "ticket": secrets.token_urlsafe(24),
            "ticket_exp": exp_ts,
            "downloaded": False,
            "expired": False,
        })
    return parts_meta
_CURRENT_JOB_LOCK = threading.Lock()
_CURRENT_JOB: dict = {"running": False, "job_id": "", "task": "idle", "username": "", "started_at": None}


def get_worker_status() -> dict:
    with _CURRENT_JOB_LOCK:
        return dict(_CURRENT_JOB)


def detect_provider_from_url(url: str) -> str:
    return detect_provider_from_url_shared(url) or "yadal"


def normalize_media_input(raw: str) -> str | None:
    return normalize_media_url_shared(raw)


def _sanitize_filename(name: str, fallback: str = "download") -> str:
    return re.sub(r"\s+", " ", re.sub(r'[\\/:*?"<>|]+', " ", name)).strip(" .")[:180] or fallback


def _build_zip_basename(dl_dir: Path, files: list[Path]) -> str:
    candidates = [p for p in files if p.suffix.lower() in AUDIO_EXTS] or files
    top_dirs, has_root = set(), False
    for f in candidates:
        parts = f.relative_to(dl_dir).parts
        if len(parts) >= 2 and parts[0].strip():
            top_dirs.add(parts[0].strip())
        else:
            has_root = True
    if len(top_dirs) == 1 and not has_root:
        return _sanitize_filename(next(iter(top_dirs)))
    return f"various_{datetime.now().strftime('%Y-%m-%d_%H-%M-%S')}"


def _admin_start_scan() -> None:
    nd_url = env_str("NAVIDROME_URL", "http://127.0.0.1:4533").rstrip("/")
    nd_user, nd_token, nd_salt = get_system_nd_creds()
    if not (nd_user and nd_token and nd_salt):
        return
    params = urlencode([
        ("u", nd_user), ("t", nd_token), ("s", nd_salt),
        ("v", "1.16.1"), ("c", "daily_discovery_worker"), ("f", "json"),
    ])
    with contextlib.suppress(Exception):
        urllib.request.urlopen(f"{nd_url}/rest/startScan?{params}", timeout=15).read()


def _cleanup_orphan_zip_dirs() -> None:
    if not ZIP_ROOT.is_dir():
        return
    conn = get_conn()
    try:
        rows = conn.execute("SELECT job_id, status FROM jobs_queue").fetchall()
        active_ids = {str(r["job_id"]) for r in rows if r["status"] in ("queued", "running", "ready", "downloading")}
    finally:
        conn.close()
    for p in ZIP_ROOT.iterdir():
        if p.is_symlink() or not p.is_dir() or p.name in active_ids:
            continue
        if not is_path_inside(p, ZIP_ROOT) or p.resolve() == ZIP_ROOT.resolve():
            continue
        with contextlib.suppress(OSError):
            if (time.time() - p.stat().st_mtime) > 120:
                shutil.rmtree(p, ignore_errors=True)


def _exec_weekly_sync_job(job: dict, payload: dict) -> dict:
    if is_downloaders_only():
        return {"status": "cancelled", "ok": False}
    username = job["username"]
    venv_py = SCRIPT_DIR / "venv" / "bin" / "python"
    py_bin = str(venv_py) if venv_py.is_file() else sys.executable or "/usr/bin/python3"
    job_id = str(job.get("job_id") or "")
    cmd = [py_bin, str(SCRIPT_DIR / "daily_discovery.py"), f"--user={username}", "--weekly-only"]
    if job_id:
        cmd.append(f"--job-id={job_id}")
    if payload.get("no_download"):
        cmd.append("--no-download")
    update_job_progress(job_id, 5.0, "starting", f"Syncing LB Weekly ({username})")
    log_msg(f"[WEB] Starting LB Weekly sync (user={username})", user=username)
    proc = subprocess.run(cmd, cwd=str(SCRIPT_DIR), capture_output=True, text=True, timeout=3600)
    if proc.returncode not in (0, 3, 4, 5, 6):
        full_err = ((proc.stderr or "") + "\n" + (proc.stdout or "")).strip()
        for line in full_err.splitlines():
            if line.strip():
                log_msg(_mask_sensitive(line.strip()), level="DL_RAW", user=username)
        raise RuntimeError(f"weekly_sync failed (rc={proc.returncode})")
    if proc.returncode == 3:
        return {"status": "skipped_lock_busy", "ok": False}
    if proc.returncode == 5:
        return {"status": "skipped_busy", "ok": True}
    if proc.returncode == 6:
        return {"status": "done_no_tracks", "ok": True}
    return {"status": "done", "ok": True}


def _check_scheduled_playlist_runs() -> None:
    if is_downloaders_only():
        return
    sched = get_playlist_schedule_status()
    if not sched.get("auto_enabled"):
        return
    next_at = float(sched.get("next_run_at") or 0.0)
    now = time.time()
    if next_at <= 0.0 or now < next_at:
        return
    mark_playlist_schedule_run(when=now)
    enqueued = 0
    conn = get_conn()
    try:
        active_rows = conn.execute(
            "SELECT DISTINCT username FROM jobs_queue WHERE job_type='discovery_run' AND status IN ('queued', 'running')"
        ).fetchall()
        already_active = {str(r["username"]) for r in active_rows}
    finally:
        conn.close()
    for u in list_users():
        uname = str(u.get("username") or "")
        st = get_user_storage(uname)
        if u.get("service_active") and st.get("dirs_confirmed") and uname not in already_active:
            jid = secrets.token_hex(16)
            ok, _, _ = enqueue_job_with_limits(jid, uname, "discovery_run", {"init": False, "dry_run": False, "no_download": False})
            if ok:
                enqueued += 1
    if enqueued > 0:
        log_msg(f"[SCHEDULER] Queued automatic playlist build for {enqueued} user(s) (interval={sched['interval_days']}d)")


def _exec_discovery_job(job: dict, payload: dict) -> dict:
    if is_downloaders_only():
        return {"status": "cancelled", "ok": False}
    username = job["username"]
    is_init = bool(payload.get("init"))
    dry_run = bool(payload.get("dry_run"))
    venv_py = SCRIPT_DIR / "venv" / "bin" / "python"
    py_bin = str(venv_py) if venv_py.is_file() else sys.executable or "/usr/bin/python3"
    job_id = str(job.get("job_id") or "")
    cmd = [py_bin, str(SCRIPT_DIR / "daily_discovery.py"), f"--user={username}"]
    if job_id:
        cmd.append(f"--job-id={job_id}")
    update_job_progress(job_id, 5.0, "starting", f"Starting discovery ({username})")
    if is_init:
        cmd.append("--init")
    if dry_run:
        cmd.append("--dry-run")
    if payload.get("no_download"):
        cmd.append("--no-download")
    log_msg(tr("web_dd_start", label="daily_discovery --init" if is_init else "daily_discovery", user=username), user=username)
    proc = subprocess.run(cmd, cwd=str(SCRIPT_DIR), capture_output=True, text=True, timeout=3600)
    if proc.returncode not in (0, 3, 4, 5, 6):
        full_err = ((proc.stderr or "") + "\n" + (proc.stdout or "")).strip()
        for line in full_err.splitlines():
            if line.strip():
                log_msg(_mask_sensitive(line.strip()), level="DL_RAW", user=username)
        raise RuntimeError(f"daily_discovery failed (rc={proc.returncode})")
    if proc.returncode == 3:
        log_msg(tr("job_busy"), level="WARN", user=username)
        return {"status": "skipped_lock_busy", "ok": False}
    if proc.returncode == 4:
        log_msg("daily_discovery finished with partial errors", level="WARN", user=username)
        return {"status": "done_partial_error", "ok": True}
    if proc.returncode == 5:
        log_msg(tr("pl_all_busy"), user=username)
        return {"status": "skipped_busy", "ok": True}
    if proc.returncode == 6:
        log_msg(tr("lib_empty"), level="WARN", user=username)
        return {"status": "done_no_tracks", "ok": True}
    log_msg(tr("web_dd_done", label="daily_discovery --init" if is_init else "daily_discovery", user=username), user=username)
    return {"status": "done", "ok": True}


def _exec_provider_download(job: dict, payload: dict) -> dict:
    job_id = job["job_id"]
    username = job["username"]
    url = payload["url"]
    target = payload.get("target", "various")
    provider_name = payload.get("provider") or detect_provider_from_url(url)
    prov = get_provider(provider_name)
    if not prov or not prov.is_available():
        raise RuntimeError(f"Provider '{provider_name}' is not installed or unavailable")

    storage = get_user_storage(username)
    if not storage or not storage.get("dirs_confirmed"):
        if target != "zip":
            raise RuntimeError(tr("storage_not_confirmed"))

    job_dir = ZIP_ROOT / job_id
    dl_dir = job_dir / "files"
    keep_dir = False

    try:
        dl_dir.mkdir(parents=True, exist_ok=True)
        target_map = {
            "music": (str(storage.get("music_root") or "").strip(), storage.get("nc_path_music") or ""),
            "various": (str(storage.get("various_dir") or "").strip(), storage.get("nc_path_various") or ""),
            "various_albums": (str(storage.get("various_albums_dir") or "").strip(), storage.get("nc_path_various_albums") or ""),
        }
        if target in target_map:
            raw_outdir, nc_rel = target_map[target]
            if not raw_outdir:
                raise RuntimeError(f"Storage directory for target '{target}' is not configured")
            outdir = Path(raw_outdir)
        else:
            outdir, nc_rel = dl_dir, ""
        outdir.mkdir(parents=True, exist_ok=True)

        if target == "zip":
            min_free_mb = max(0, env_int("ZIP_MIN_FREE_MB", 512))
            if min_free_mb > 0 and shutil.disk_usage(ZIP_ROOT).free < min_free_mb * 1024 * 1024:
                raise RuntimeError(f"Insufficient free disk space for ZIP (need >= {min_free_mb} MB)")

        cancel_ev = register_job_cancel(job_id)
        created_files: list[Path] = []
        def _dl_progress(pct: float, stage: str, detail_txt: str = "") -> None:
            update_job_progress(job_id, pct, stage, detail_txt)

        try:
            update_job_progress(job_id, 15.0, "downloading", f"{provider_name} → {target}")
            log_msg(tr("web_yadal_start", job=job_id, url=url, outdir=outdir, provider=provider_name), user=username)
            ok, detail = prov.download_url(
                url,
                outdir,
                username,
                target_mode=target,
                folder_name=payload.get("folder_name", ""),
                job_id=job_id,
                cancel_event=cancel_ev,
                progress_cb=_dl_progress,
                created_files_out=created_files,
                allow_lossy=bool(payload.get("allow_lossy")),
                skip_non_lossless=bool(payload.get("skip_non_lossless")),
            )
        finally:
            clear_job_cancel(job_id)

        if target != "zip" and created_files:
            record_job_files(job_id, username, created_files)

        if detail == "cancelled" or cancel_ev.is_set():
            deleted_cnt = 0
            if target != "zip" and created_files:
                conn_c = get_conn()
                try:
                    crow = conn_c.execute("SELECT result_json FROM jobs_queue WHERE job_id=?", (job_id,)).fetchone()
                finally:
                    conn_c.close()
                want_del = False
                if crow:
                    with contextlib.suppress(Exception):
                        want_del = bool(json.loads(crow["result_json"] or "{}").get("delete_on_cancel"))
                if want_del:
                    allowed = [Path(p) for p in (storage.get("music_root"), storage.get("discovery_dir"), storage.get("various_dir"), storage.get("various_albums_dir")) if p]
                    deleted_cnt, _ = delete_job_files(job_id, allowed)
                    log_msg(f"[DL {job_id}] Cancelled and deleted {deleted_cnt} downloaded file(s)", level="WARN", user=username)
            log_msg(f"[DL {job_id}] Cancelled by user (files_kept={max(0, len(created_files) - deleted_cnt)}, deleted={deleted_cnt})", level="WARN", user=username)
            return {
                "status": "cancelled",
                "cancelled": True,
                "created_files_count": max(0, len(created_files) - deleted_cnt),
                "deleted_files_count": deleted_cnt,
            }

        if not ok and str(detail).startswith("lossless_unavailable_confirm:"):
            reason = str(detail).split(":", 1)[1].strip()[:200]
            log_msg(f"[DL {job_id}] Awaiting user confirmation for lossy fallback: {reason}", level="WARN", user=username)
            return {
                "status": "awaiting_lossy_confirm",
                "lossless_reason": reason,
                "created_files_count": len(created_files),
            }

        update_job_progress(job_id, 80.0, "organizing", f"Verifying downloaded files ({provider_name})")
        if not ok:
            raise RuntimeError(_safe_job_error(provider_name, detail))

        partial_summary = detail[8:] if detail.startswith("partial:") else ""

        if target == "zip":
            files = [
                p for p in dl_dir.rglob("*")
                if not p.is_symlink() and p.is_file() and p.name != "dl_logs.txt" and is_path_inside(p, dl_dir)
            ]
            if not files:
                raise RuntimeError(tr("web_yadal_nofiles", job=job_id))
            part_max_mb = max(50, env_int("ZIP_PART_MAX_MB", env_int("ZIP_MAX_MB", 1800)))
            base_name = _build_zip_basename(dl_dir, files)
            update_job_progress(job_id, 86.0, "packing_zip", f"Packing {len(files)} files (max {part_max_mb} MB/part)")
            parts_meta = _build_multipart_zips(dl_dir, job_dir, files, base_name, part_max_mb * 1024 * 1024)
            shutil.rmtree(dl_dir, ignore_errors=True)
            keep_dir = True
            first = parts_meta[0]
            log_msg(f"[DL {job_id}] ZIP ready: {len(parts_meta)} part(s), base={base_name}", user=username)
            return {
                "status": "ready",
                "zip_path": first["zip_path"],
                "zip_filename": first["zip_filename"],
                "job_dir": str(job_dir),
                "ticket": first["ticket"],
                "ticket_exp": first["ticket_exp"],
                "parts": parts_meta,
                "partial_summary": partial_summary,
            }

        scan_ok = True
        if storage.get("nextcloud_enabled") and nc_rel:
            update_job_progress(job_id, 90.0, "scanning_nc", f"Nextcloud scan: {nc_rel}")
            scan_ok = run_nextcloud_scan_for_user(storage, [nc_rel], tag=f"DL {job_id}", username=username)

        u = get_user(username)
        if not is_downloaders_only() and u and u.get("is_admin"):
            _admin_start_scan()

        if not scan_ok:
            log_msg(tr("dl_scan_failed"), level="WARN", user=username)
            return {
                "status": "done_scan_failed",
                "scan_failed": True,
                "scope": target,
                "nc_paths": [nc_rel],
                "created_files_count": len(created_files),
                "partial_summary": partial_summary,
            }

        final_st = "done_partial_error" if partial_summary else "done"
        log_msg(tr("web_yadal_done", job=job_id), user=username)
        return {
            "status": final_st,
            "created_files_count": len(created_files),
            "partial_summary": partial_summary,
        }
    finally:
        if not keep_dir and job_dir.exists() and is_path_inside(job_dir, ZIP_ROOT) and job_dir.resolve() != ZIP_ROOT.resolve():
            shutil.rmtree(job_dir, ignore_errors=True)


def _exec_nextcloud_scan(job: dict, payload: dict) -> dict:
    username = job["username"]
    scope = payload.get("scope", "all")
    storage = get_user_storage(username)
    if not storage or not storage.get("nextcloud_enabled"):
        raise RuntimeError("Nextcloud is disabled for this user")
    scope_map = {
        "music": [storage.get("nc_path_music", "")],
        "various": [storage.get("nc_path_various", "")],
        "various_albums": [storage.get("nc_path_various_albums", "")],
        "discovery": [storage.get("nc_path_discovery", "")],
        "all": [
            storage.get("nc_path_music", ""),
            storage.get("nc_path_various", ""),
            storage.get("nc_path_various_albums", ""),
            storage.get("nc_path_discovery", ""),
        ],
    }
    paths = [p for p in scope_map.get(scope, []) if p]
    job_id = str(job.get("job_id") or "")
    log_msg(tr("web_scan_start", scope=scope), user=username)
    ok = True
    total_p = max(1, len(paths))
    for idx_p, rel_p in enumerate(paths):
        pct = 10.0 + (idx_p / total_p) * 80.0
        update_job_progress(job_id, pct, "scanning_nc", f"{idx_p + 1}/{total_p}: {rel_p}")
        if not run_nextcloud_scan_for_user(storage, [rel_p], tag="NC", username=username):
            ok = False
    if not ok:
        raise RuntimeError(f"Nextcloud scan finished with warnings (scope={scope})")
    log_msg(tr("web_scan_done"), user=username)
    return {"status": "done"}


def _worker_loop() -> None:
    last_cleanup = 0.0
    while True:
        try:
            if time.time() - last_cleanup > 60.0:
                init_db()
                cleanup_expired_zip_jobs(ZIP_ROOT)
                cleanup_old_jobs()
                _cleanup_orphan_zip_dirs()
                _check_scheduled_playlist_runs()
                last_cleanup = time.time()

            job = claim_next_job()
            if not job:
                _WORKER_EVENT.wait(timeout=3.0)
                _WORKER_EVENT.clear()
                continue

            job_id = job["job_id"]
            username = job["username"]
            job_type = job["job_type"]
            payload = json.loads(job.get("payload_json") or "{}")
            user_obj = get_user(username) or {}
            user_lang = user_obj.get("ui_lang") or None

            with _CURRENT_JOB_LOCK:
                _CURRENT_JOB.update({
                    "running": True,
                    "job_id": job_id,
                    "task": f"{job_type} ({username})",
                    "username": username,
                    "started_at": time.time(),
                })
            try:
                with lang_context(user_lang):
                    if job_type == "discovery_run":
                        res = _exec_discovery_job(job, payload)
                    elif job_type == "weekly_sync":
                        res = _exec_weekly_sync_job(job, payload)
                    elif job_type == "provider_download":
                        res = _exec_provider_download(job, payload)
                    elif job_type == "nextcloud_scan":
                        res = _exec_nextcloud_scan(job, payload)
                    else:
                        raise RuntimeError(f"Unknown job_type: {job_type}")
                    finish_job(job_id, res.get("status", "done"), result=res)
            except Exception as exc:
                safe_err = _mask_sensitive(str(exc)).splitlines()[0][:180] if str(exc).strip() else "Job failed"
                with lang_context(user_lang):
                    log_msg(f"[JOB {job_id}] Failed: {safe_err}", level="ERROR", user=username)
                with contextlib.suppress(Exception):
                    finish_job(job_id, "error", error=safe_err)
            finally:
                with _CURRENT_JOB_LOCK:
                    _CURRENT_JOB.update({
                        "running": False,
                        "job_id": "",
                        "task": "idle",
                        "username": "",
                        "started_at": None,
                    })
        except Exception as loop_exc:
            log_msg(f"[WORKER] Recovered from loop exception: {loop_exc}", level="ERROR")
            time.sleep(2.0)


def ensure_worker_started() -> None:
    global _WORKER_STARTED, _WORKER_THREAD
    with _WORKER_LOCK:
        if not _WORKER_STARTED or _WORKER_THREAD is None or not _WORKER_THREAD.is_alive():
            if not _WORKER_STARTED:
                init_db()
                mark_interrupted_jobs()
                cleanup_expired_zip_jobs(ZIP_ROOT)
                _cleanup_orphan_zip_dirs()
            _WORKER_THREAD = threading.Thread(target=_worker_loop, daemon=True, name="dd-worker")
            _WORKER_THREAD.start()
            _WORKER_STARTED = True


def wake_worker() -> None:
    ensure_worker_started()
    _WORKER_EVENT.set()