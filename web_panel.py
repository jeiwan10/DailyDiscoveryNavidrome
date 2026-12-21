#!/usr/bin/env python3
import base64
import contextlib
import fcntl
import hashlib
import json
import os
import re
import secrets
import shlex
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
import zipfile
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Iterator
from urllib.parse import quote

from fastapi import APIRouter, Depends, FastAPI, Form, HTTPException, Request, status
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from starlette.background import BackgroundTask

from i18n import UI_LANG, tr

SCRIPT_DIR = Path(__file__).resolve().parent


def load_env(env_path: Path = SCRIPT_DIR / ".env") -> None:
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


load_env()

NAVIDROME_URL = (os.getenv("NAVIDROME_URL") or "http://127.0.0.1:4533").rstrip("/")
YADAL_BIN = os.getenv("YADAL_BIN") or "/usr/local/bin/yadal"
DISCOVERY_SCRIPT = SCRIPT_DIR / "daily_discovery.py"
INDEX_HTML_PATH = SCRIPT_DIR / "index.html"

STATE_DIR = Path(os.getenv("STATE_DIR") or str(SCRIPT_DIR / "state"))
MUSIC_ROOT = Path(os.getenv("MUSIC_ROOT") or "/path/to/music")
VARIOUS_DIR = Path(os.getenv("VARIOUS_DIR") or str(MUSIC_ROOT / "Various"))
VARIOUS_ALBUMS_DIR = Path(os.getenv("VARIOUS_ALBUMS_DIR") or str(MUSIC_ROOT / "Various Albums"))
DAILY_DISCOVERY_DIR = Path(os.getenv("DISCOVERY_DIR") or str(MUSIC_ROOT / "DailyDiscovery"))

YADAL_CONFIG_DIR = Path(os.getenv("YADAL_CONFIG_DIR") or str(SCRIPT_DIR / "config" / "yadal"))
YADAL_SINGLE_CONFIG_HOME = Path(os.getenv("YADAL_SINGLE_CONFIG_HOME") or str(SCRIPT_DIR / "config_single"))
YADAL_ALBUM_CONFIG_HOME = Path(os.getenv("YADAL_ALBUM_CONFIG_HOME") or str(SCRIPT_DIR / "config_album"))

TIDAL_SESSION_FILES = [p.strip() for p in os.getenv("TIDAL_SESSION_FILES", "").split(",") if p.strip()]
FALLBACK_SESSION_FILE = YADAL_CONFIG_DIR / "session.json"
SESSION_INDEX_FILE = STATE_DIR / "web_session_index.json"

NEXTCLOUD_ENABLED = os.getenv("NEXTCLOUD_ENABLED", "1") == "1"
NEXTCLOUD_OCC_CMD = os.getenv("NEXTCLOUD_OCC_CMD", "").strip() if NEXTCLOUD_ENABLED else ""
NEXTCLOUD_USER = os.getenv("NEXTCLOUD_USER") or "your_user"
NC_PATH_MUSIC = (os.getenv("NC_PATH_MUSIC") or "").strip() or f"{NEXTCLOUD_USER}/files/music"
NC_PATH_DISCOVERY = (os.getenv("NC_PATH_DISCOVERY") or "").strip() or f"{NEXTCLOUD_USER}/files/music/DailyDiscovery"
NC_PATH_VARIOUS = (os.getenv("NC_PATH_VARIOUS") or "").strip() or f"{NEXTCLOUD_USER}/files/music/Various"
NC_PATH_VARIOUS_ALBUMS = (os.getenv("NC_PATH_VARIOUS_ALBUMS") or "").strip() or f"{NEXTCLOUD_USER}/files/music/Various Albums"

LOGS_DIR = Path(os.getenv("LOGS_DIR") or str(SCRIPT_DIR / "logs"))
LOG_FILE = Path(os.getenv("LOG_FILE") or str(LOGS_DIR / "daily_discovery.log"))
LOCK_FILE = Path(os.getenv("STATE_LOCK") or "/tmp/daily_discovery.lock")
DISCOVERY_LOCK = LOCK_FILE
YADAL_LOCK = Path("/tmp/daily_discovery_yadal.lock")
SCAN_LOCK = Path("/tmp/nextcloud_scan.lock")

ZIP_ROOT = Path(os.getenv("YADAL_TMP_DIR") or str(STATE_DIR / "yadal_jobs"))
ZIP_ROOT.mkdir(parents=True, exist_ok=True)
AUDIO_EXTS = {".flac", ".mp3", ".m4a", ".aac", ".ogg", ".opus", ".wav", ".alac"}

app = FastAPI(title="Daily Discovery Control")
router = APIRouter()
task_state = {"running": False, "task": "idle", "started_at": None}
state_lock = threading.Lock()
jobs: dict[str, dict] = {}
jobs_lock = threading.Lock()


def _decode_jwt_payload(token: str) -> dict:
    try:
        parts = token.split(".")
        if len(parts) < 2:
            return {}
        pad = "=" * (-len(parts[1]) % 4)
        return json.loads(base64.urlsafe_b64decode(parts[1] + pad).decode("utf-8", errors="replace"))
    except Exception:
        return {}


def _verify_navidrome_admin_token(token: str) -> str | None:
    if not token:
        return None
    payload = _decode_jwt_payload(token)
    if not payload.get("adm"):
        return None
    req = urllib.request.Request(
        f"{NAVIDROME_URL}/api/keepalive/keepalive",
        headers={"x-nd-authorization": f"Bearer {token}", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=6) as resp:
            if resp.status == 200:
                return str(payload.get("sub") or "nd-admin")
    except Exception:
        return None
    return None


def _ping_subsonic(user: str, token: str, salt: str) -> bool:
    if not (user and token and salt):
        return False
    params = f"u={quote(user)}&t={quote(token)}&s={quote(salt)}&v=1.16.1&c=DailyDiscovery&f=json"
    try:
        with urllib.request.urlopen(f"{NAVIDROME_URL}/rest/ping.view?{params}", timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
            return data.get("subsonic-response", {}).get("status") == "ok"
    except Exception:
        return False


def _update_env_navidrome_auth(user: str, token: str, salt: str) -> None:
    env_path = (SCRIPT_DIR / ".env").resolve()
    lines = env_path.read_text(encoding="utf-8", errors="replace").splitlines() if env_path.exists() else []
    updates = {"ND_USER": user, "ND_TOKEN": token, "ND_SALT": salt}
    out: list[str] = []
    seen: set[str] = set()
    for line in lines:
        s = line.strip()
        if s and not s.startswith("#") and "=" in s:
            k = s.split("=", 1)[0].strip()
            if k == "ND_PASS":
                continue
            if k in updates:
                out.append(f'{k}="{updates[k]}"')
                seen.add(k)
                continue
        out.append(line)
    for k, v in updates.items():
        if k not in seen:
            out.append(f'{k}="{v}"')

    payload = ("\n".join(out).rstrip() + "\n").encode("utf-8")
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    tmp_path = STATE_DIR / f".env.tmp.{os.getpid()}"
    try:
        fd = os.open(str(tmp_path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            os.write(fd, payload)
            os.fsync(fd)
        finally:
            os.close(fd)

        if env_path.parent == STATE_DIR:
            os.replace(tmp_path, env_path)
        else:
            data = tmp_path.read_bytes()
            with env_path.open("r+b" if env_path.exists() else "wb") as dst:
                dst.seek(0)
                dst.write(data)
                dst.truncate()
                dst.flush()
                os.fsync(dst.fileno())
    finally:
        with contextlib.suppress(OSError):
            if tmp_path.exists():
                tmp_path.unlink()

    os.environ["ND_USER"] = user
    os.environ["ND_TOKEN"] = token
    os.environ["ND_SALT"] = salt
    os.environ.pop("ND_PASS", None)


def check_auth(request: Request) -> str:
    nd_token = (request.headers.get("x-nd-token") or "").strip()
    if nd_token:
        nd_user = _verify_navidrome_admin_token(nd_token)
        if nd_user:
            return nd_user

    auth_hdr = request.headers.get("authorization") or ""
    if auth_hdr.startswith("Bearer "):
        nd_user = _verify_navidrome_admin_token(auth_hdr[7:].strip())
        if nd_user:
            return nd_user

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Navidrome admin session required",
    )


def append_log(msg: str) -> None:
    ts = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime())
    line = f"[{ts}] {msg.rstrip()}"
    with contextlib.suppress(OSError):
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        with LOG_FILE.open("a", encoding="utf-8") as f:
            f.write(line + "\n")


def read_log_tail(path: Path, n: int = 200) -> str:
    candidates = [path, LOGS_DIR / "cron.log"]
    for candidate in candidates:
        if candidate.exists() and candidate.stat().st_size > 0:
            with candidate.open("r", encoding="utf-8", errors="replace") as f:
                return "\n".join(line.rstrip("\r\n") for line in deque(f, maxlen=n))
    return ""


def _pid_alive(pid: int) -> bool:
    return pid > 0 and Path(f"/proc/{pid}").exists()


def get_lock_info(lock_path: Path) -> dict:
    if not lock_path.exists():
        return {"held": False, "holder": "", "age_sec": 0}
    try:
        age_sec = max(0, int(time.time() - lock_path.stat().st_mtime))
        content = lock_path.read_text(encoding="utf-8", errors="replace").strip()
        pid = int(content.splitlines()[0].strip()) if content else 0
        if not _pid_alive(pid):
            return {"held": False, "holder": "", "age_sec": 0}
        cmdline = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\x00", b" ").decode("utf-8", "replace")
        if "mb_prefetch.py" in cmdline:
            holder = "mb_prefetch"
        elif "daily_discovery.py" in cmdline:
            holder = "daily_discovery"
        else:
            holder = f"pid {pid}"
        return {"held": True, "holder": holder, "age_sec": age_sec}
    except Exception:
        return {"held": False, "holder": "", "age_sec": 0}


def clear_stale_lock(lock_path: Path, max_age_sec: int = 3600) -> bool:
    if not lock_path.exists():
        return False

    stale_reason = ""
    try:
        age = time.time() - lock_path.stat().st_mtime
        if age > max_age_sec:
            stale_reason = f"age={int(age)}s>{max_age_sec}s"
    except OSError:
        stale_reason = "stat_error"

    if not stale_reason:
        try:
            content = lock_path.read_text(encoding="utf-8", errors="replace").strip()
            first_line = content.splitlines()[0].strip() if content else ""
            if first_line:
                pid = int(first_line)
                if not _pid_alive(pid):
                    stale_reason = f"dead_pid={pid}"
        except Exception:
            stale_reason = "invalid_pid"

    if not stale_reason:
        return False

    with contextlib.suppress(OSError):
        lock_path.unlink()
    append_log(tr("lock_released", path=str(lock_path), reason=stale_reason))
    return True


@contextlib.contextmanager
def try_flock(lock_path: Path, max_age_sec: int = 3600) -> Iterator[bool]:
    clear_stale_lock(lock_path, max_age_sec=max_age_sec)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    old_umask = os.umask(0)
    try:
        fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o660)
    finally:
        os.umask(old_umask)
    acquired = False
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            acquired = True
        except BlockingIOError:
            acquired = False
        if acquired:
            with contextlib.suppress(OSError):
                os.ftruncate(fd, 0)
                os.lseek(fd, 0, os.SEEK_SET)
                os.write(fd, f"{os.getpid()}\n".encode("utf-8"))
        yield acquired
    finally:
        if acquired:
            with contextlib.suppress(OSError):
                fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)
        if acquired:
            with contextlib.suppress(OSError):
                lock_path.unlink()


def normalize_tidal_input(raw: str) -> str | None:
    val = raw.strip()
    if val.startswith(("https://tidal.com/", "https://listen.tidal.com/")):
        return val
    return f"https://tidal.com/album/{val}" if val.isdigit() else None


def pick_yadal_config_home(url: str, target: str) -> Path:
    if target == "music":
        return YADAL_CONFIG_DIR.parent
    if target == "various":
        return YADAL_SINGLE_CONFIG_HOME
    is_album_url = "/album/" in url.lower() and "/track/" not in url.lower()
    return YADAL_ALBUM_CONFIG_HOME if (target in ("various_albums", "zip") or is_album_url) else YADAL_SINGLE_CONFIG_HOME


def build_yadal_env(url: str | None = None, target: str = "various") -> dict[str, str]:
    yadal_cache = YADAL_CONFIG_DIR / ".cache"
    yadal_cache.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["HOME"] = str(YADAL_CONFIG_DIR)
    env["XDG_CONFIG_HOME"] = str(pick_yadal_config_home(url, target) if url else YADAL_SINGLE_CONFIG_HOME)
    env["XDG_CACHE_HOME"] = str(yadal_cache)
    return env


def pick_tidal_session_file() -> Path | None:
    existing = [Path(p) for p in TIDAL_SESSION_FILES if Path(p).exists()]
    if existing:
        idx = 0
        if SESSION_INDEX_FILE.exists():
            try:
                idx = int(json.loads(SESSION_INDEX_FILE.read_text(encoding="utf-8")).get("index", 0))
            except Exception:
                idx = 0
        chosen = existing[idx % len(existing)]
        with contextlib.suppress(OSError):
            SESSION_INDEX_FILE.parent.mkdir(parents=True, exist_ok=True)
            SESSION_INDEX_FILE.write_text(json.dumps({"index": (idx + 1) % len(existing)}), encoding="utf-8")
        return chosen
    for cand in (FALLBACK_SESSION_FILE, YADAL_CONFIG_DIR / ".local" / "share" / "yadal" / "session.json"):
        if cand.exists():
            return cand
    return None


def sanitize_filename(name: str, fallback: str = "tidal_download") -> str:
    return re.sub(r"\s+", " ", re.sub(r'[\\/:*?"<>|]+', " ", name)).strip(" .")[:180] or fallback


def build_zip_basename(dl_dir: Path, files: list[Path]) -> str:
    candidates = [p for p in files if p.suffix.lower() in AUDIO_EXTS] or files
    top_dirs, has_root = set(), False
    for f in candidates:
        parts = f.relative_to(dl_dir).parts
        if len(parts) >= 2 and parts[0].strip():
            top_dirs.add(parts[0].strip())
        else:
            has_root = True
    if len(top_dirs) == 1 and not has_root:
        return sanitize_filename(next(iter(top_dirs)))
    return f"various_{datetime.now().strftime('%Y-%m-%d_%H-%M-%S')}"


def run_nextcloud_scan(rel_paths: list[str], tag: str = "NC") -> bool:
    if not NEXTCLOUD_ENABLED or not NEXTCLOUD_OCC_CMD:
        return True
    with try_flock(SCAN_LOCK) as acquired:
        if not acquired:
            append_log(tr("web_nc_busy", tag=tag))
            return False
        base_cmd, ok_all = shlex.split(NEXTCLOUD_OCC_CMD), True
        for rel in rel_paths:
            append_log(tr("web_nc_start", tag=tag, rel=rel))
            try:
                proc = subprocess.run(base_cmd + ["files:scan", f"--path={rel}"], capture_output=True, text=True, timeout=600)
                if proc.returncode != 0:
                    append_log(tr("web_nc_err", tag=tag, rel=rel, err=(proc.stderr or proc.stdout).strip()))
                    ok_all = False
                else:
                    append_log(tr("web_nc_ok", tag=tag, out=(proc.stdout or "").strip() or rel))
            except Exception as exc:
                append_log(tr("web_nc_exc", tag=tag, rel=rel, exc=exc))
                ok_all = False
        return ok_all


def start_bg_worker(task_name: str, fn) -> bool:
    with state_lock:
        if task_state["running"]:
            return False
        task_state["running"] = True
        task_state["task"] = task_name
        task_state["started_at"] = time.time()

    def wrapper() -> None:
        try:
            fn()
        except Exception as exc:
            append_log(f"[ERROR] {task_name}: {exc}")
        finally:
            with state_lock:
                task_state["running"] = False
                task_state["task"] = "idle"
                task_state["started_at"] = None

    threading.Thread(target=wrapper, daemon=True).start()
    return True


def run_discovery_job(is_init: bool) -> None:
    label = "daily_discovery --init" if is_init else "daily_discovery"
    venv_py = SCRIPT_DIR / "venv" / "bin" / "python"
    py_bin = str(venv_py) if venv_py.exists() else sys.executable or "/usr/bin/python3"
    cmd = [py_bin, str(DISCOVERY_SCRIPT)] + (["--init"] if is_init else [])
    env = build_yadal_env(target="single")
    append_log(tr("web_dd_start", label=label, cfg=env["XDG_CONFIG_HOME"]))
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with LOG_FILE.open("a", encoding="utf-8") as logf:
        proc = subprocess.run(cmd, cwd=str(SCRIPT_DIR), env=env, stdout=subprocess.DEVNULL, stderr=logf)
    if proc.returncode != 0:
        append_log(f"[ERROR] {label} exited with code {proc.returncode}")
    else:
        append_log(tr("web_dd_done", label=label))


def run_tidal_job(job_id: str, url: str, target: str) -> None:
    job_dir = ZIP_ROOT / job_id
    dl_dir = job_dir / "files"
    keep_dir = False
    try:
        with try_flock(YADAL_LOCK) as acquired:
            if not acquired:
                append_log(tr("web_yadal_busy", job=job_id))
                with jobs_lock:
                    jobs[job_id] = {"status": "error"}
                return
            dl_dir.mkdir(parents=True, exist_ok=True)
            target_map = {
                "music": (MUSIC_ROOT, NC_PATH_MUSIC),
                "various": (VARIOUS_DIR, NC_PATH_VARIOUS),
                "various_albums": (VARIOUS_ALBUMS_DIR, NC_PATH_VARIOUS_ALBUMS),
            }
            outdir, rel_path = target_map[target] if target in target_map else (dl_dir, "")
            outdir.mkdir(parents=True, exist_ok=True)
            env, session_file = build_yadal_env(url=url, target=target), pick_tidal_session_file()
            cmd = [YADAL_BIN, "download"] + (["--session-file", str(session_file)] if session_file else []) + ["--output", str(outdir), url]
            append_log(tr("web_yadal_start", job=job_id, url=url, outdir=outdir, cfg=env["XDG_CONFIG_HOME"], sess=session_file.name if session_file else "none"))
            LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
            with LOG_FILE.open("a", encoding="utf-8") as logf:
                proc = subprocess.run(cmd, cwd=str(outdir), env=env, stdout=logf, stderr=subprocess.STDOUT, timeout=900)
            if proc.returncode != 0:
                append_log(tr("web_yadal_err", job=job_id, code=proc.returncode))
                with jobs_lock:
                    jobs[job_id] = {"status": "error"}
                return
            if target == "zip":
                files = [p for p in dl_dir.rglob("*") if p.is_file()]
                if not files:
                    append_log(tr("web_yadal_nofiles", job=job_id))
                    with jobs_lock:
                        jobs[job_id] = {"status": "error"}
                    return
                zip_filename = f"{build_zip_basename(dl_dir, files)}.zip"
                zip_path = job_dir / zip_filename
                append_log(tr("web_zip_pack", job=job_id, count=len(files), name=zip_filename))
                with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_STORED) as zf:
                    for f in files:
                        zf.write(f, arcname=f.relative_to(dl_dir))
                with contextlib.suppress(OSError):
                    shutil.rmtree(dl_dir, ignore_errors=True)
                keep_dir = True
                ticket = secrets.token_urlsafe(24)
                with jobs_lock:
                    jobs[job_id] = {
                        "status": "ready",
                        "zip_path": zip_path,
                        "zip_filename": zip_filename,
                        "job_dir": job_dir,
                        "ticket": ticket,
                        "ticket_exp": time.time() + 600,
                    }
                append_log(tr("web_zip_ready", job=job_id, name=zip_filename))
            else:
                scan_ok = True
                if NEXTCLOUD_ENABLED and rel_path:
                    scan_ok = run_nextcloud_scan([rel_path], tag=f"YADAL {job_id}")
                with jobs_lock:
                    jobs[job_id] = {"status": "done" if scan_ok else "done_scan_failed"}
                append_log(tr("web_yadal_done", job=job_id) + ("" if scan_ok else " (Nextcloud scan failed)"))
    except subprocess.TimeoutExpired:
        append_log(f"[YADAL {job_id}] Timeout (900s)")
        with jobs_lock:
            jobs[job_id] = {"status": "error"}
    except Exception as exc:
        append_log(f"[YADAL {job_id}] Error: {exc}")
        with jobs_lock:
            jobs[job_id] = {"status": "error"}
    finally:
        if not keep_dir and job_dir.exists():
            shutil.rmtree(job_dir, ignore_errors=True)


def run_scan_job(scope: str) -> None:
    scope_map = {
        "music": [NC_PATH_MUSIC],
        "various": [NC_PATH_VARIOUS],
        "various_albums": [NC_PATH_VARIOUS_ALBUMS],
        "discovery": [NC_PATH_DISCOVERY],
        "all": [NC_PATH_MUSIC, NC_PATH_VARIOUS, NC_PATH_VARIOUS_ALBUMS, NC_PATH_DISCOVERY],
    }
    append_log(tr("web_scan_start", scope=scope))
    ok = run_nextcloud_scan(scope_map[scope], tag="NC")
    if ok:
        append_log(tr("web_scan_done"))
    else:
        append_log(f"[ERROR] Nextcloud scan finished with errors (scope={scope})")


@router.get("/", response_class=HTMLResponse)
def index() -> str:
    if not INDEX_HTML_PATH.exists():
        raise HTTPException(status_code=500, detail=f"Missing UI file: {INDEX_HTML_PATH}")
    return INDEX_HTML_PATH.read_text(encoding="utf-8")


@router.post("/api/auth/login")
def navidrome_login(username: str = Form(...), password: str = Form(...)) -> JSONResponse:
    req = urllib.request.Request(
        f"{NAVIDROME_URL}/auth/login",
        data=json.dumps({"username": username, "password": password}).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError:
        raise HTTPException(status_code=401, detail="Invalid Navidrome credentials")
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Navidrome unreachable: {exc}")

    if not data.get("isAdmin"):
        raise HTTPException(status_code=403, detail="Admin privileges required")
    return JSONResponse({"ok": True, "token": data.get("token"), "username": data.get("username")})


@router.get("/api/auth/me")
def auth_me(user: str = Depends(check_auth)) -> JSONResponse:
    return JSONResponse({"ok": True, "username": user})


@router.get("/api/config")
def get_config(_: str = Depends(check_auth)) -> JSONResponse:
    subsonic_ok = _ping_subsonic(
        os.getenv("ND_USER", ""),
        os.getenv("ND_TOKEN", ""),
        os.getenv("ND_SALT", ""),
    )
    return JSONResponse({
        "nextcloud_enabled": NEXTCLOUD_ENABLED,
        "default_lang": UI_LANG,
        "subsonic_ok": subsonic_ok,
        "nd_user": os.getenv("ND_USER", ""),
    })


@router.post("/api/navidrome/reauth")
def navidrome_reauth(
    username: str = Form(...),
    password: str = Form(...),
    _: str = Depends(check_auth),
) -> JSONResponse:
    user = username.strip()
    salt = secrets.token_hex(6)
    token = hashlib.md5((password + salt).encode("utf-8")).hexdigest()
    if not _ping_subsonic(user, token, salt):
        raise HTTPException(status_code=400, detail="Invalid Navidrome credentials")
    _update_env_navidrome_auth(user, token, salt)
    append_log(f"[WEB] Navidrome Subsonic token updated for user '{user}'")
    return JSONResponse({"ok": True})


@router.get("/api/logs")
def get_logs(lines: int = 200, _: str = Depends(check_auth)) -> JSONResponse:
    n = max(1, min(lines, 1000))
    text = read_log_tail(LOG_FILE, n)
    lock_info = get_lock_info(DISCOVERY_LOCK)
    return JSONResponse({
        "running": task_state["running"],
        "task": task_state["task"],
        "started_at": task_state["started_at"],
        "lock_held": lock_info["held"],
        "lock_holder": lock_info["holder"],
        "lock_age_sec": lock_info["age_sec"],
        "logs": text,
    })


@router.post("/api/rebuild")
def rebuild(init: int = 0, _: str = Depends(check_auth)) -> JSONResponse:
    is_init = init == 1
    clear_stale_lock(DISCOVERY_LOCK)
    if not start_bg_worker("daily_discovery --init" if is_init else "daily_discovery", lambda: run_discovery_job(is_init)):
        return JSONResponse({"ok": False, "message": tr("web_task_busy", task=task_state["task"])}, status_code=409)
    return JSONResponse({"ok": True, "message": tr("web_started_bg")})


@router.post("/api/nextcloud/scan")
def nextcloud_scan(scope: str = "all", _: str = Depends(check_auth)) -> JSONResponse:
    if not NEXTCLOUD_ENABLED:
        raise HTTPException(status_code=400, detail="Nextcloud integration is disabled.")
    if scope not in ("all", "music", "various", "various_albums", "discovery"):
        raise HTTPException(status_code=400, detail="Unknown scope")
    clear_stale_lock(SCAN_LOCK)
    if not start_bg_worker(f"occ files:scan ({scope})", lambda: run_scan_job(scope)):
        return JSONResponse({"ok": False, "message": tr("web_task_busy", task=task_state["task"])}, status_code=409)
    return JSONResponse({"ok": True, "message": tr("web_scan_bg", scope=scope)})


@router.post("/api/tidal/download")
def tidal_download(url: str = Form(...), target: str = Form("various"), _: str = Depends(check_auth)) -> JSONResponse:
    normalized_url = normalize_tidal_input(url)
    if not normalized_url:
        raise HTTPException(status_code=400, detail="Provide a https://tidal.com/... URL or numeric ID")
    if target not in ("music", "various", "various_albums", "zip"):
        raise HTTPException(status_code=400, detail="Unknown destination.")
    clear_stale_lock(YADAL_LOCK)
    job_id = uuid.uuid4().hex[:8]
    with jobs_lock:
        jobs[job_id] = {"status": "running"}
    if not start_bg_worker(f"yadal ({target})", lambda: run_tidal_job(job_id, normalized_url, target)):
        with jobs_lock:
            jobs.pop(job_id, None)
        return JSONResponse({"ok": False, "message": tr("web_task_busy", task=task_state["task"])}, status_code=409)
    return JSONResponse({"ok": True, "job_id": job_id, "target": target})


@router.get("/api/tidal/status/{job_id}")
def tidal_status(job_id: str, _: str = Depends(check_auth)) -> JSONResponse:
    with jobs_lock:
        job = jobs.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Job not found")
        if job.get("status") == "ready":
            zp = job.get("zip_path")
            if not zp or not Path(zp).is_file():
                job["status"] = "expired"
        return JSONResponse({
            "status": job["status"],
            "zip_filename": job.get("zip_filename"),
            "download_ticket": job.get("ticket") if job.get("status") == "ready" else None,
        })


def _cleanup_zip_job(job_id: str, job_dir: Path) -> None:
    shutil.rmtree(job_dir, ignore_errors=True)
    with jobs_lock:
        if job_id in jobs:
            jobs[job_id]["status"] = "downloaded"


@router.get("/api/tidal/zip/{job_id}")
def tidal_zip(job_id: str, ticket: str = ""):
    with jobs_lock:
        job = jobs.get(job_id)
        if not job or job.get("status") != "ready":
            raise HTTPException(status_code=404, detail="ZIP is not ready")
        expected = job.get("ticket") or ""
        exp = float(job.get("ticket_exp") or 0.0)
        if not ticket or not expected or not secrets.compare_digest(ticket, expected) or time.time() > exp:
            raise HTTPException(status_code=401, detail="Invalid or expired download ticket")
        job["ticket"] = ""
    zip_path = Path(job["zip_path"])
    if not zip_path.is_file():
        with jobs_lock:
            job["status"] = "expired"
        raise HTTPException(status_code=404, detail="ZIP file missing")
    zip_filename = job.get("zip_filename") or zip_path.name
    job_dir = Path(job["job_dir"])
    ascii_fallback = re.sub(r"[^\x20-\x7E]+", "_", zip_filename)
    return FileResponse(
        path=str(zip_path),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{ascii_fallback}"; filename*=UTF-8\'\'{quote(zip_filename)}'},
        background=BackgroundTask(_cleanup_zip_job, job_id, job_dir),
    )


app.include_router(router)


@app.middleware("http")
async def prefix_middleware(request: Request, call_next):
    prefix = request.headers.get("x-forwarded-prefix", "").rstrip("/")
    if prefix:
        request.scope["root_path"] = prefix
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    return response