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
from urllib.parse import urlencode

from discovery_modules.config import SCRIPT_DIR, STATE_DIR, env_str
from discovery_modules.db import (
    claim_next_job,
    cleanup_expired_zip_jobs,
    cleanup_old_jobs,
    finish_job,
    get_conn,
    get_user,
    get_user_storage,
    init_db,
    mark_interrupted_jobs,
)
from discovery_modules.i18n import lang_context, tr
from discovery_modules.logger import log_msg
from discovery_modules.providers import get_provider
from discovery_modules.storage import AUDIO_EXTS, run_nextcloud_scan_for_user

ZIP_ROOT = Path(env_str("YADAL_TMP_DIR", str(STATE_DIR / "dailydiscoveryjobs")))
ZIP_ROOT.mkdir(parents=True, exist_ok=True)

_WORKER_EVENT = threading.Event()
_WORKER_STARTED = False
_WORKER_LOCK = threading.Lock()
_CURRENT_JOB_LOCK = threading.Lock()
_CURRENT_JOB: dict = {"running": False, "job_id": "", "task": "idle", "username": "", "started_at": None}


def get_worker_status() -> dict:
    with _CURRENT_JOB_LOCK:
        return dict(_CURRENT_JOB)


def detect_provider_from_url(url: str) -> str:
    low = url.lower()
    if "music.yandex." in low:
        return "yamdl"
    if "music.apple.com" in low or low.startswith("isrc:"):
        return "gamdl"
    return "yadal"


def normalize_media_input(raw: str) -> str | None:
    val = raw.strip()
    if val.startswith(("https://tidal.com/", "https://listen.tidal.com/")):
        return val
    if val.startswith(("https://music.yandex.ru/", "https://music.yandex.com/")):
        return val
    if val.startswith("https://music.apple.com/") or val.lower().startswith("isrc:"):
        return val
    if val.isdigit():
        return f"https://tidal.com/album/{val}"
    return None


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
    nd_user = env_str("ND_USER", "")
    nd_token = env_str("ND_TOKEN", "")
    nd_salt = env_str("ND_SALT", "")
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
        if p.is_dir() and p.name not in active_ids:
            with contextlib.suppress(OSError):
                if (time.time() - p.stat().st_mtime) > 120:
                    shutil.rmtree(p, ignore_errors=True)


def _exec_discovery_job(job: dict, payload: dict) -> dict:
    username = job["username"]
    is_init = bool(payload.get("init"))
    dry_run = bool(payload.get("dry_run"))
    venv_py = SCRIPT_DIR / "venv" / "bin" / "python"
    py_bin = str(venv_py) if venv_py.is_file() else sys.executable or "/usr/bin/python3"
    cmd = [py_bin, str(SCRIPT_DIR / "daily_discovery.py"), "--user", username]
    if is_init:
        cmd.append("--init")
    if dry_run:
        cmd.append("--dry-run")
    if payload.get("no_download"):
        cmd.append("--no-download")
    log_msg(tr("web_dd_start", label="daily_discovery --init" if is_init else "daily_discovery", user=username), user=username)
    proc = subprocess.run(cmd, cwd=str(SCRIPT_DIR), capture_output=True, text=True, timeout=3600)
    if proc.returncode != 0:
        full_err = ((proc.stderr or "") + "\n" + (proc.stdout or "")).strip()
        for line in full_err.splitlines():
            if line.strip():
                log_msg(line.strip(), level="DL_RAW", user=username)
        raise RuntimeError(f"daily_discovery exited with code {proc.returncode}")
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
            "music": (Path(storage.get("music_root") or ""), storage.get("nc_path_music") or ""),
            "various": (Path(storage.get("various_dir") or ""), storage.get("nc_path_various") or ""),
            "various_albums": (Path(storage.get("various_albums_dir") or ""), storage.get("nc_path_various_albums") or ""),
        }
        outdir, nc_rel = target_map[target] if target in target_map else (dl_dir, "")
        outdir.mkdir(parents=True, exist_ok=True)

        log_msg(tr("web_yadal_start", job=job_id, url=url, outdir=outdir, provider=provider_name), user=username)
        ok, detail = prov.download_url(url, outdir, username, target_mode=target, folder_name=payload.get("folder_name", ""))
        if not ok:
            raise RuntimeError(detail)

        if target == "zip":
            files = [p for p in dl_dir.rglob("*") if p.is_file() and p.name != "dl_logs.txt"]
            if not files:
                raise RuntimeError(tr("web_yadal_nofiles", job=job_id))
            zip_filename = f"{_build_zip_basename(dl_dir, files)}.zip"
            zip_path = job_dir / zip_filename
            log_msg(tr("web_zip_pack", job=job_id, count=len(files), name=zip_filename), user=username)
            with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_STORED) as zf:
                for f in files:
                    zf.write(f, arcname=f.relative_to(dl_dir))
            shutil.rmtree(dl_dir, ignore_errors=True)
            keep_dir = True
            ticket = secrets.token_urlsafe(24)
            log_msg(tr("web_zip_ready", job=job_id, name=zip_filename), user=username)
            return {
                "status": "ready",
                "zip_path": str(zip_path),
                "zip_filename": zip_filename,
                "job_dir": str(job_dir),
                "ticket": ticket,
                "ticket_exp": time.time() + 600,
            }

        scan_ok = True
        if storage.get("nextcloud_enabled") and nc_rel:
            scan_ok = run_nextcloud_scan_for_user(storage, [nc_rel], tag=f"DL {job_id}", username=username)

        u = get_user(username)
        if u and u.get("is_admin"):
            _admin_start_scan()

        if not scan_ok:
            log_msg(tr("dl_scan_failed"), level="WARN", user=username)
            return {
                "status": "done_scan_failed",
                "scan_failed": True,
                "scope": target,
                "nc_paths": [nc_rel],
            }

        log_msg(tr("web_yadal_done", job=job_id), user=username)
        return {"status": "done"}
    finally:
        if not keep_dir and job_dir.exists():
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
    log_msg(tr("web_scan_start", scope=scope), user=username)
    ok = run_nextcloud_scan_for_user(storage, paths, tag="NC", username=username)
    if not ok:
        raise RuntimeError(f"Nextcloud scan finished with warnings (scope={scope})")
    log_msg(tr("web_scan_done"), user=username)
    return {"status": "done"}


def _worker_loop() -> None:
    init_db()
    last_cleanup = 0.0
    while True:
        if time.time() - last_cleanup > 60.0:
            cleanup_expired_zip_jobs(ZIP_ROOT)
            cleanup_old_jobs()
            _cleanup_orphan_zip_dirs()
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
                elif job_type == "provider_download":
                    res = _exec_provider_download(job, payload)
                elif job_type == "nextcloud_scan":
                    res = _exec_nextcloud_scan(job, payload)
                else:
                    raise RuntimeError(f"Unknown job_type: {job_type}")
                finish_job(job_id, res.get("status", "done"), result=res)
        except Exception as exc:
            with lang_context(user_lang):
                log_msg(f"[JOB {job_id}] Failed: {exc}", level="ERROR", user=username, exc=exc)
            finish_job(job_id, "error", error=str(exc))
        finally:
            with _CURRENT_JOB_LOCK:
                _CURRENT_JOB.update({
                    "running": False,
                    "job_id": "",
                    "task": "idle",
                    "username": "",
                    "started_at": None,
                })


def ensure_worker_started() -> None:
    global _WORKER_STARTED
    with _WORKER_LOCK:
        if not _WORKER_STARTED:
            init_db()
            mark_interrupted_jobs()
            cleanup_expired_zip_jobs(ZIP_ROOT)
            _cleanup_orphan_zip_dirs()
            threading.Thread(target=_worker_loop, daemon=True, name="dd-worker").start()
            _WORKER_STARTED = True


def wake_worker() -> None:
    ensure_worker_started()
    _WORKER_EVENT.set()