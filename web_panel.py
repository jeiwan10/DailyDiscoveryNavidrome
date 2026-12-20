#!/usr/bin/env python3
from __future__ import annotations

import asyncio
import fcntl
import json
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import time
import uuid
import zipfile
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Form, HTTPException, Request, status
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from i18n import SUPPORTED_LANGS, normalize_lang, tr

APP_DIR = Path(__file__).resolve().parent
LOGS_DIR = APP_DIR / "logs"
LOGS_DIR.mkdir(parents=True, exist_ok=True)
LOCK_FILE = Path("/tmp/daily_discovery.lock")
ZIP_WORK_ROOT = Path(tempfile.gettempdir()) / "dd_zip_jobs"
ZIP_WORK_ROOT.mkdir(parents=True, exist_ok=True)

def _split_env_value_and_comment(raw: str) -> str:
    in_single = False
    in_double = False
    escaped = False
    out: list[str] = []

    for ch in raw:
        if escaped:
            out.append(ch)
            escaped = False
            continue
        if ch == "\\" and in_double:
            out.append(ch)
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
            out.append(ch)
            continue
        if ch == '"' and not in_single:
            in_double = not in_double
            out.append(ch)
            continue
        if ch == "#" and not in_single and not in_double:
            # Комментарий вне кавычек (если перед ним пробел/таб или начало строки)
            if not out or out[-1].isspace():
                break
        out.append(ch)

    return "".join(out).strip()


def _unquote_env_value(raw: str) -> str:
    val = _split_env_value_and_comment(raw)
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
        quote = val[0]
        inner = val[1:-1]
        if quote == '"':
            buf: list[str] = []
            i = 0
            while i < len(inner):
                ch = inner[i]
                if ch == "\\" and i + 1 < len(inner):
                    nxt = inner[i + 1]
                    mapping = {'"': '"', "\\": "\\", "$": "$", "`": "`", "n": "\n", "r": "\r", "t": "\t"}
                    if nxt in mapping:
                        buf.append(mapping[nxt])
                        i += 2
                        continue
                buf.append(ch)
                i += 1
            return "".join(buf)
        return inner
    return val


def load_env_file(path: Path, *, override: bool = True) -> None:
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val_raw = line.split("=", 1)
        key = key.strip()
        if not key:
            continue
        val = _unquote_env_value(val_raw)
        if override or key not in os.environ:
            os.environ[key] = val

load_env_file(APP_DIR / ".env")

WEB_USER = os.environ.get("WEB_USER", "").strip()
WEB_PASS = os.environ.get("WEB_PASS", "").strip()
if not WEB_USER or not WEB_PASS or WEB_PASS.lower() in {"changeme", "password", "admin"}:
    raise RuntimeError("Missing or insecure WEB_USER / WEB_PASS in .env; refusing to start")

DEFAULT_LANG = normalize_lang(os.environ.get("UI_LANG", "en"))
NEXTCLOUD_ENABLED = os.environ.get("NEXTCLOUD_ENABLED", "0") == "1"
YADAL_BIN = os.environ.get("YADAL_BIN", "/usr/local/bin/yadal")
TIDAL_COUNTRY = os.environ.get("TIDAL_COUNTRY", "US")

security = HTTPBasic()
app = FastAPI(title="Daily Discovery Web Portal")

JOBS: dict[str, dict[str, Any]] = {}
ACTIVE_PROC_TASK: str = "idle"
ACTIVE_PROC_RUNNING: bool = False


def verify_auth(credentials: HTTPBasicCredentials = Depends(security)) -> str:
    ok_user = secrets.compare_digest(credentials.username, WEB_USER)
    ok_pass = secrets.compare_digest(credentials.password, WEB_PASS)
    if not (ok_user and ok_pass):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, headers={"WWW-Authenticate": "Basic"})
    return credentials.username


def require_same_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    host = request.headers.get("host")
    if origin and host and host not in origin:
        raise HTTPException(status_code=403, detail="Cross-origin request rejected")


def tail_log_lines(path: Path, max_lines: int = 100) -> list[str]:
    if not path.exists():
        return []
    chunk_size = 8192
    data = bytearray()
    with path.open("rb") as fh:
        fh.seek(0, os.SEEK_END)
        pos = fh.tell()
        while pos > 0 and data.count(b"\n") <= max_lines:
            read_size = min(chunk_size, pos)
            pos -= read_size
            fh.seek(pos)
            data[:0] = fh.read(read_size)
    lines = data.decode("utf-8", errors="replace").splitlines()
    return lines[-max_lines:]


def active_log_path() -> Path:
    preferred = LOGS_DIR / "daily_discovery.log"
    if preferred.exists():
        return preferred
    fallback = APP_DIR / "cron.log"
    return fallback


def is_locked() -> bool:
    if not LOCK_FILE.exists():
        return False
    try:
        with LOCK_FILE.open("a+") as fh:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
            return False
    except BlockingIOError:
        return True


def sanitize_tidal_input(raw: str) -> str:
    s = raw.strip()
    if re.fullmatch(r"\d+", s):
        return f"https://tidal.com/track/{s}"
    if re.match(r"^https?://(listen\.)?tidal\.com/(album|track|playlist|video)/[A-Za-z0-9-]+", s):
        return s.split("?", 1)[0]
    raise ValueError("Invalid TIDAL URL or numeric ID")


def build_zip_from_dir(work_dir: Path, job_id: str) -> tuple[Path, str]:
    entries = [p for p in work_dir.iterdir() if not p.is_symlink()]
    top_dirs = [p for p in entries if p.is_dir()]
    if len(top_dirs) == 1 and len(entries) == 1:
        archive_name = f"{top_dirs[0].name}.zip"
    else:
        archive_name = f"tidal_{time.strftime('%Y%m%d_%H%M%S')}.zip"
    zip_path = ZIP_WORK_ROOT / f"{job_id}.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for root_s, dirs, files in os.walk(work_dir, followlinks=False):
            root_p = Path(root_s)
            dirs[:] = [d for d in dirs if not (root_p / d).is_symlink()]
            for fname in files:
                fp = root_p / fname
                if fp.is_symlink():
                    continue
                arcname = fp.relative_to(work_dir)
                zf.write(fp, arcname=str(arcname))
    return zip_path, archive_name


async def run_background_job(job_id: str, task_name: str, cmd: list[str], env_extra: dict[str, str], target: str, work_dir: Path | None) -> None:
    global ACTIVE_PROC_RUNNING, ACTIVE_PROC_TASK
    ACTIVE_PROC_RUNNING = True
    ACTIVE_PROC_TASK = task_name
    JOBS[job_id]["status"] = "running"
    env = os.environ.copy()
    env.update(env_extra)
    try:
        proc = await asyncio.create_subprocess_exec(*cmd, cwd=str(APP_DIR), env=env, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        out, _ = await proc.communicate()
        log_file = active_log_path()
        log_file.parent.mkdir(parents=True, exist_ok=True)
        with log_file.open("a", encoding="utf-8") as fh:
            fh.write(out.decode("utf-8", errors="replace"))
        if proc.returncode != 0:
            JOBS[job_id]["status"] = "error"
            JOBS[job_id]["error"] = f"exit {proc.returncode}"
            return
        if target == "zip" and work_dir is not None:
            zip_path, zip_name = build_zip_from_dir(work_dir, job_id)
            JOBS[job_id]["zip_path"] = str(zip_path)
            JOBS[job_id]["zip_filename"] = zip_name
            JOBS[job_id]["status"] = "ready"
        else:
            JOBS[job_id]["status"] = "done"
    except Exception as exc:
        JOBS[job_id]["status"] = "error"
        JOBS[job_id]["error"] = str(exc)
    finally:
        if work_dir and work_dir.exists():
            shutil.rmtree(work_dir, ignore_errors=True)
        ACTIVE_PROC_RUNNING = False
        ACTIVE_PROC_TASK = "idle"


@app.get("/", response_class=HTMLResponse)
def index(_: str = Depends(verify_auth)) -> HTMLResponse:
    return HTMLResponse((APP_DIR / "index.html").read_text(encoding="utf-8"))


@app.get("/api/config")
def api_config(_: str = Depends(verify_auth)) -> dict[str, Any]:
    return {
        "default_lang": DEFAULT_LANG,
        "supported_langs": list(SUPPORTED_LANGS),
        "nextcloud_enabled": NEXTCLOUD_ENABLED,
        "log_lines_limit": 100,
    }


@app.get("/api/diagnostics")
def api_diagnostics(_: str = Depends(verify_auth)) -> dict[str, Any]:
    cache_path = APP_DIR / "mb_cache.json"
    cache_exists = cache_path.exists()
    cache_mtime = cache_path.stat().st_mtime if cache_exists else None
    log_file = active_log_path()
    return {
        "process_running": ACTIVE_PROC_RUNNING,
        "process_task": ACTIVE_PROC_TASK,
        "lock_busy": is_locked(),
        "log_path": str(log_file),
        "cache_exists": cache_exists,
        "cache_mtime": cache_mtime,
        "yadal_present": Path(YADAL_BIN).exists(),
        "jobs_count": len(JOBS),
    }


@app.get("/api/logs")
def api_logs(full: int = 0, _: str = Depends(verify_auth)) -> Any:
    log_file = active_log_path()
    if full == 1 and log_file.exists():
        return FileResponse(path=str(log_file), filename="daily_discovery.log", media_type="text/plain; charset=utf-8")
    lines = tail_log_lines(log_file, max_lines=100)
    return {
        "running": ACTIVE_PROC_RUNNING or is_locked(),
        "task": ACTIVE_PROC_TASK,
        "logs": "\n".join(lines),
        "log_path": str(log_file),
    }


@app.post("/api/rebuild")
async def api_rebuild(request: Request, init: int = 0, _: str = Depends(verify_auth)) -> JSONResponse:
    require_same_origin(request)
    if is_locked():
        return JSONResponse(status_code=409, content={"ok": False, "message": tr("job_busy", DEFAULT_LANG)})
    job_id = uuid.uuid4().hex[:8]
    JOBS[job_id] = {"status": "queued", "target": "rebuild"}
    cmd = ["flock", "-n", str(LOCK_FILE), "python3", "-u", str(APP_DIR / "daily_discovery.py")]
    if init == 1:
        cmd.append("--init")
    asyncio.create_task(run_background_job(job_id, "rebuild", cmd, {}, "rebuild", None))
    return JSONResponse({"ok": True, "job_id": job_id, "message": tr("job_done", DEFAULT_LANG, job_id=job_id, rc=0)})


@app.post("/api/nextcloud/scan")
async def api_nc_scan(request: Request, scope: str = "all", _: str = Depends(verify_auth)) -> JSONResponse:
    require_same_origin(request)
    if not NEXTCLOUD_ENABLED:
        return JSONResponse(status_code=400, content={"ok": False, "message": "Nextcloud disabled"})
    job_id = uuid.uuid4().hex[:8]
    JOBS[job_id] = {"status": "queued", "target": f"nc:{scope}"}
    cmd = ["python3", "-c", f"import sys; from daily_discovery import run_nextcloud_scan; ok, rc = run_nextcloud_scan({scope!r}); sys.exit(0 if ok else (rc or 1))"]
    asyncio.create_task(run_background_job(job_id, f"nc:{scope}", cmd, {}, f"nc:{scope}", None))
    return JSONResponse({"ok": True, "job_id": job_id})


@app.post("/api/tidal/download")
async def api_tidal_download(request: Request, url: str = Form(...), target: str = Form("various"), _: str = Depends(verify_auth)) -> JSONResponse:
    require_same_origin(request)
    try:
        clean_url = sanitize_tidal_input(url)
    except ValueError as exc:
        return JSONResponse(status_code=400, content={"ok": False, "message": str(exc)})
    job_id = uuid.uuid4().hex[:8]
    profile_map = {
        "various": (APP_DIR / "config_single", Path(os.environ.get("VARIOUS_DIR", str(APP_DIR / "config_single"))), None),
        "various_albums": (APP_DIR / "config_album", Path(os.environ.get("VARIOUS_ALBUMS_DIR", str(APP_DIR / "config_album"))), None),
        "music": (APP_DIR / "config", Path(os.environ.get("MUSIC_ROOT", str(APP_DIR / "config"))), None),
        "zip": (APP_DIR / "config_album", ZIP_WORK_ROOT / job_id, ZIP_WORK_ROOT / job_id),
    }
    if target not in profile_map:
        return JSONResponse(status_code=400, content={"ok": False, "message": "Invalid target"})
    cfg_dir, out_dir, work_dir = profile_map[target]
    out_dir.mkdir(parents=True, exist_ok=True)
    JOBS[job_id] = {"status": "queued", "target": target}
    cmd = [YADAL_BIN, "download", "--output", str(out_dir), clean_url]
    env_extra = {"XDG_CONFIG_HOME": str(cfg_dir), "TIDAL_COUNTRY": TIDAL_COUNTRY}
    asyncio.create_task(run_background_job(job_id, f"yadal:{target}", cmd, env_extra, target, work_dir))
    return JSONResponse({"ok": True, "job_id": job_id, "target": target})


@app.get("/api/tidal/status/{job_id}")
def api_tidal_status(job_id: str, _: str = Depends(verify_auth)) -> JSONResponse:
    job = JOBS.get(job_id)
    if not job:
        return JSONResponse(status_code=404, content={"status": "not_found", "message": tr("job_missing", DEFAULT_LANG)})
    return JSONResponse({"status": job["status"], "zip_filename": job.get("zip_filename"), "error": job.get("error")})


@app.get("/api/tidal/zip/{job_id}")
def api_tidal_zip(job_id: str, _: str = Depends(verify_auth)) -> FileResponse:
    job = JOBS.get(job_id)
    if not job or not job.get("zip_path"):
        raise HTTPException(status_code=404, detail="ZIP not available")
    zip_path = Path(job["zip_path"]).resolve()
    if ZIP_WORK_ROOT.resolve() not in zip_path.parents or not zip_path.exists():
        raise HTTPException(status_code=404, detail="ZIP missing")
    return FileResponse(path=str(zip_path), filename=job.get("zip_filename", "tidal_download.zip"), media_type="application/zip")