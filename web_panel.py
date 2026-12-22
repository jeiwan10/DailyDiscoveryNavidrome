#!/usr/bin/env python3
import base64
import contextlib
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
import uuid
from collections import deque
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Depends, FastAPI, Form, HTTPException, Request, status
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from starlette.background import BackgroundTask

from discovery_modules.config import LOCK_FILE, LOG_FILE, LOGS_DIR, SCRIPT_DIR, STATE_DIR, env_bool, env_str
from discovery_modules.db import (
    cleanup_expired_zip_jobs,
    count_mb_cache,
    db_tx,
    enqueue_job_with_limits,
    ensure_user,
    finish_job,
    get_conn,
    get_job,
    get_playlist_state,
    get_setting,
    get_user,
    get_user_storage,
    list_jobs,
    list_users,
    migrate_legacy_json_if_needed,
    set_setting,
    update_user_profile,
    upsert_user_storage,
)
from discovery_modules.i18n import SUPPORTED_LANGS, UI_LANG, lang_context, normalize_lang, tr
from discovery_modules.logger import is_debug_enabled, log_msg
from discovery_modules.providers import get_all_providers
from discovery_modules.providers import gamdl as gamdl_mod
from discovery_modules.providers import yadal as yadal_mod
from discovery_modules.providers import yamdl as yamdl_mod
from discovery_modules.storage import (
    confirm_and_setup_user_storage,
    detect_nextcloud_public_url,
    discover_navidrome_libraries,
    get_dir_size_bytes,
)
from discovery_modules.worker import (
    ZIP_ROOT,
    detect_provider_from_url,
    ensure_worker_started,
    get_worker_status,
    normalize_media_input,
    wake_worker,
)

NAVIDROME_URL = env_str("NAVIDROME_URL", "http://127.0.0.1:4533").rstrip("/")
INDEX_HTML_PATH = SCRIPT_DIR / "index.html"
STATIC_DIR = (SCRIPT_DIR / "static").resolve()
FORBIDDEN_QUERY_SECRET_KEYS = {"password", "pass", "lb_token", "token", "nd_token", "secret"}
SUPPORTED_THEMES = ("retro", "light", "dark", "metro", "y2k")

_STORAGE_PROGRESS_LOCK = threading.Lock()
_STORAGE_PROGRESS: dict[str, dict] = {}

app = FastAPI(title="Daily Discovery Control")
router = APIRouter()


@app.on_event("startup")
def on_startup() -> None:
    migrate_legacy_json_if_needed()
    ensure_worker_started()


def _decode_jwt_payload(token: str) -> dict:
    try:
        parts = token.split(".")
        if len(parts) < 2:
            return {}
        pad = "=" * (-len(parts[1]) % 4)
        return json.loads(base64.urlsafe_b64decode(parts[1] + pad).decode("utf-8", errors="replace"))
    except Exception:
        return {}


def _verify_navidrome_token(token: str) -> dict | None:
    if not token:
        return None
    payload = _decode_jwt_payload(token)
    req = urllib.request.Request(
        f"{NAVIDROME_URL}/api/keepalive/keepalive",
        headers={"x-nd-authorization": f"Bearer {token}", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=6) as resp:
            if resp.status == 200:
                username = str(payload.get("sub") or "").strip()
                if not username:
                    return None
                return {"username": username, "is_admin": bool(payload.get("adm"))}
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


def _generate_subsonic_creds(password: str) -> tuple[str, str]:
    salt = secrets.token_hex(6)
    token = hashlib.md5((password + salt).encode("utf-8")).hexdigest()
    return token, salt


def _update_env_keys(updates: dict[str, str], drop_keys: set[str] | None = None) -> None:
    env_path = (SCRIPT_DIR / ".env").resolve()
    lines = env_path.read_text(encoding="utf-8", errors="replace").splitlines() if env_path.exists() else []
    drop = drop_keys or set()
    out: list[str] = []
    seen: set[str] = set()
    for line in lines:
        s = line.strip()
        if s and not s.startswith("#") and "=" in s:
            k = s.split("=", 1)[0].strip()
            if k in drop:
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

    for k, v in updates.items():
        os.environ[k] = v
    for k in drop:
        os.environ.pop(k, None)


def _update_env_navidrome_auth(user: str, token: str, salt: str) -> None:
    _update_env_keys({"ND_USER": user, "ND_TOKEN": token, "ND_SALT": salt}, drop_keys={"ND_PASS"})


def check_auth(request: Request) -> dict:
    nd_token = (request.headers.get("x-nd-token") or "").strip()
    if not nd_token:
        auth_hdr = request.headers.get("authorization") or ""
        if auth_hdr.startswith("Bearer "):
            nd_token = auth_hdr[7:].strip()

    nd_info = _verify_navidrome_token(nd_token) if nd_token else None
    if not nd_info:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Navidrome session required")

    u = get_user(nd_info["username"])
    if not u:
        if nd_info["is_admin"] or env_bool("SSO_AUTO_ALLOW", False):
            u = ensure_user(nd_info["username"], is_admin=nd_info["is_admin"], sso_enabled=True)
        else:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=tr("sso_disabled"))
    elif not nd_info["is_admin"] and not u.get("sso_enabled") and not env_bool("SSO_AUTO_ALLOW", False):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=tr("sso_disabled"))

    return {"username": nd_info["username"], "is_admin": bool(nd_info["is_admin"] or u.get("is_admin"))}


def check_admin(user: dict = Depends(check_auth)) -> dict:
    if not user.get("is_admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin privileges required")
    return user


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


def read_log_tail(path: Path, n: int = 200, *, username_filter: str = "", level_filter: str = "ALL", include_raw_dl: bool = False) -> str:
    candidates = [path, LOGS_DIR / "cron.log"]
    lines: list[str] = []
    for candidate in candidates:
        if candidate.exists() and candidate.stat().st_size > 0:
            with candidate.open("r", encoding="utf-8", errors="replace") as f:
                lines = [line.rstrip("\r\n") for line in deque(f, maxlen=max(n * 4, 800))]
            break
    if not lines:
        return ""
    out: list[str] = []
    for ln in lines:
        if not include_raw_dl and "[DL_RAW]" in ln:
            continue
        if username_filter and f"[user:{username_filter}]" not in ln:
            continue
        if level_filter != "ALL":
            if level_filter == "ERROR" and "[ERROR]" not in ln and "[WARN]" not in ln:
                continue
            if level_filter == "DEBUG" and "[DEBUG]" not in ln and "[DL_RAW]" not in ln:
                continue
        out.append(ln)
    return "\n".join(out[-n:])


@router.get("/", response_class=HTMLResponse)
def index() -> str:
    if not INDEX_HTML_PATH.exists():
        raise HTTPException(status_code=500, detail=f"Missing UI file: {INDEX_HTML_PATH}")
    return INDEX_HTML_PATH.read_text(encoding="utf-8")


@router.get("/static/{file_path:path}")
def serve_static(file_path: str):
    if not STATIC_DIR.is_dir():
        raise HTTPException(status_code=404, detail="Static directory missing")
    target = (STATIC_DIR / file_path).resolve()
    try:
        target.relative_to(STATIC_DIR)
    except ValueError:
        raise HTTPException(status_code=403, detail="Forbidden")
    if not target.is_file():
        raise HTTPException(status_code=404, detail="Not found")
    return FileResponse(str(target))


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

    uname = str(data.get("username") or username).strip()
    is_admin = bool(data.get("isAdmin"))
    existing = get_user(uname)
    auto_allow = env_bool("SSO_AUTO_ALLOW", False)

    if not is_admin:
        if existing and not existing.get("sso_enabled") and not auto_allow:
            raise HTTPException(status_code=403, detail=tr("sso_disabled"))
        if not existing and not auto_allow:
            ensure_user(uname, is_admin=False, sso_enabled=False)
            raise HTTPException(status_code=403, detail=tr("sso_disabled"))

    sub_tok, sub_salt = _generate_subsonic_creds(password)
    if not _ping_subsonic(uname, sub_tok, sub_salt):
        sub_tok, sub_salt = "", ""
    ensure_user(uname, is_admin=is_admin, sso_enabled=True, nd_token=sub_tok or None, nd_salt=sub_salt or None)
    if is_admin and sub_tok and sub_salt:
        with contextlib.suppress(OSError):
            _update_env_navidrome_auth(uname, sub_tok, sub_salt)

    return JSONResponse({"ok": True, "token": data.get("token"), "username": uname, "is_admin": is_admin})


@router.get("/api/auth/me")
def auth_me(user: dict = Depends(check_auth)) -> JSONResponse:
    return JSONResponse({"ok": True, "username": user["username"], "is_admin": user["is_admin"]})


@router.post("/api/settings/lang")
def set_ui_language(lang: str = Form(...), user: dict = Depends(check_auth)) -> JSONResponse:
    norm = normalize_lang(lang)
    if norm not in SUPPORTED_LANGS:
        raise HTTPException(status_code=400, detail="Unsupported language")
    uname = user["username"]
    update_user_profile(uname, ui_lang=norm)
    if user["is_admin"]:
        set_setting("ui_lang", norm)
        with contextlib.suppress(OSError):
            _update_env_keys({"UI_LANG": norm})
    with lang_context(norm):
        log_msg(tr("lang_updated", lang=norm), user=uname)
    return JSONResponse({"ok": True, "lang": norm})


@router.post("/api/settings/theme")
def set_ui_theme(theme: str = Form(...), user: dict = Depends(check_auth)) -> JSONResponse:
    th = theme.strip().lower()
    if th not in SUPPORTED_THEMES:
        raise HTTPException(status_code=400, detail="Unsupported theme")
    update_user_profile(user["username"], ui_theme=th)
    return JSONResponse({"ok": True, "theme": th})


@router.get("/api/config")
def get_config(user: dict = Depends(check_auth)) -> JSONResponse:
    uname = user["username"]
    u = get_user(uname) or {}
    storage = get_user_storage(uname)
    subsonic_ok = _ping_subsonic(uname, u.get("nd_token") or "", u.get("nd_salt") or "")
    quota_val = u.get("quota_gb")
    quota_gb = float(quota_val) if quota_val is not None else 5.0

    disc_dir = Path(storage.get("discovery_dir") or "") if storage.get("discovery_dir") else None
    used_bytes = get_dir_size_bytes(disc_dir) if (disc_dir and disc_dir.exists()) else 0

    providers_info = []
    for p in get_all_providers():
        try:
            st = p.get_auth_status(uname)
        except Exception as exc:
            st = {"authenticated": False, "expired": False, "detail": f"err: {exc}"}
        providers_info.append({
            "name": p.name,
            "display_name": p.display_name,
            "repo_url": p.repo_url,
            "auth_help": p.auth_help,
            "available": p.is_available(),
            "authenticated": bool(st.get("authenticated", False)),
            "expired": bool(st.get("expired", False)),
            "detail": st.get("detail", ""),
        })

    disk = None
    if user["is_admin"] or quota_gb <= 0:
        mr = Path(storage.get("music_root") or env_str("MUSIC_ROOT", "/srv/music"))
        with contextlib.suppress(OSError):
            du = shutil.disk_usage(mr if mr.exists() else Path("/"))
            disk = {"total_gb": round(du.total / (1024**3), 1), "free_gb": round(du.free / (1024**3), 1)}

    default_lang = u.get("ui_lang") or get_setting("ui_lang", "") or UI_LANG
    glob_nc_raw = get_setting("global_nc_enabled", "")
    glob_nc_en = (glob_nc_raw == "1") if glob_nc_raw != "" else env_bool("NEXTCLOUD_ENABLED", False)
    nc_enabled = bool(storage.get("nextcloud_enabled")) if storage.get("dirs_confirmed") else (bool(storage.get("nextcloud_enabled")) or glob_nc_en)
    site_url = env_str("SITE_URL", "")
    nd_pub = env_str("NAVIDROME_PUBLIC_URL", "")
    if not nd_pub and site_url and site_url.rstrip("/") != "https://example.com":
        nd_pub = site_url.rstrip("/")
    if not nd_pub and not any(x in NAVIDROME_URL for x in ("127.0.0.1", "localhost", "::1")):
        nd_pub = NAVIDROME_URL
    nc_pub = detect_nextcloud_public_url(storage) if nc_enabled else ""
    return JSONResponse({
        "nextcloud_enabled": nc_enabled,
        "navidrome_public_url": nd_pub,
        "nextcloud_public_url": nc_pub,
        "default_lang": default_lang,
        "subsonic_ok": subsonic_ok,
        "nd_user": uname,
        "is_admin": user["is_admin"],
        "debug_logging": is_debug_enabled(),
        "providers": providers_info,
        "suggested_libraries": discover_navidrome_libraries() if user["is_admin"] else [],
        "disk": disk,
        "playlist_state": get_playlist_state(uname),
        "user_profile": {
            "service_active": bool(u.get("service_active", 1)),
            "lb_user": u.get("lb_user") or "",
            "has_lb_token": bool(u.get("lb_token")),
            "quota_gb": quota_gb,
            "used_bytes": used_bytes,
            "provider_priority": u.get("provider_priority") or ["yadal", "yamdl", "gamdl"],
            "weekly_playlists_enabled": bool(u.get("weekly_playlists_enabled", 1)),
            "ui_lang": u.get("ui_lang") or "",
            "ui_theme": u.get("ui_theme") or "",
            "last_run_at": float(u.get("last_run_at") or 0.0),
            "last_run_status": u.get("last_run_status") or "",
            "storage": storage if user["is_admin"] else {"dirs_confirmed": bool(storage.get("dirs_confirmed"))},
        },
    })


@router.post("/api/navidrome/reauth")
def navidrome_reauth(username: str = Form(...), password: str = Form(...), user: dict = Depends(check_auth)) -> JSONResponse:
    target_user = username.strip()
    if target_user != user["username"] and not user["is_admin"]:
        raise HTTPException(status_code=403, detail="Cannot update another user's token")
    token, salt = _generate_subsonic_creds(password)
    if not _ping_subsonic(target_user, token, salt):
        raise HTTPException(status_code=400, detail="Invalid Navidrome credentials")
    ensure_user(target_user, nd_token=token, nd_salt=salt)
    if user["is_admin"] and target_user == user["username"]:
        with contextlib.suppress(OSError):
            _update_env_navidrome_auth(target_user, token, salt)
    log_msg("Navidrome Subsonic token updated", user=target_user)
    return JSONResponse({"ok": True})


@router.post("/api/user/profile")
def save_user_profile(
    lb_user: str = Form(""),
    lb_token: str = Form(""),
    provider_priority: str = Form("yadal,yamdl,gamdl"),
    weekly_playlists_enabled: str = Form("1"),
    service_active: str = Form("1"),
    user: dict = Depends(check_auth),
) -> JSONResponse:
    prio = [p.strip().lower() for p in provider_priority.split(",") if p.strip() in ("yadal", "yamdl", "gamdl")]
    if not prio:
        prio = ["yadal", "yamdl", "gamdl"]
    kwargs: dict = {
        "lb_user": lb_user,
        "provider_priority": prio,
        "weekly_playlists_enabled": weekly_playlists_enabled in ("1", "true", "on"),
        "service_active": service_active in ("1", "true", "on"),
    }
    if lb_token.strip():
        kwargs["lb_token"] = lb_token.strip()
    update_user_profile(user["username"], **kwargs)
    log_msg("User profile updated", user=user["username"])
    return JSONResponse({"ok": True})


@router.post("/api/user/activate")
def activate_user_service(user: dict = Depends(check_auth)) -> JSONResponse:
    uname = user["username"]
    u = get_user(uname) or {}
    if not u.get("lb_user") or not u.get("lb_token"):
        raise HTTPException(status_code=400, detail="Set ListenBrainz user and token first")
    if not any(p.get_auth_status(uname).get("authenticated") for p in get_all_providers()):
        raise HTTPException(status_code=400, detail="Authenticate at least one music downloader first")

    st = get_user_storage(uname)
    base_root = st.get("music_root") or env_str("MUSIC_ROOT", "/srv/music")
    if st.get("dirs_confirmed") and st.get("discovery_dir"):
        update_user_profile(uname, service_active=True)
        return JSONResponse({"ok": True, "message": "Service activated!"})

    disc = st.get("discovery_dir") or str(Path(base_root) / "DailyDiscovery")
    var = st.get("various_dir") or str(Path(base_root) / "Various")
    var_a = st.get("various_albums_dir") or str(Path(base_root) / "Various Albums")
    ok, msg = confirm_and_setup_user_storage(
        uname,
        music_root=base_root,
        discovery_dir=disc,
        various_dir=var,
        various_albums_dir=var_a,
        nextcloud_enabled=bool(st.get("nextcloud_enabled")),
        nc_occ_cmd=st.get("nc_occ_cmd") or "",
        nc_path_music=st.get("nc_path_music") or "",
        nc_path_discovery=st.get("nc_path_discovery") or "",
        nc_path_various=st.get("nc_path_various") or "",
        nc_path_various_albums=st.get("nc_path_various_albums") or "",
    )
    if not ok:
        return JSONResponse({"ok": False, "detail": msg}, status_code=400)
    update_user_profile(uname, service_active=True)
    return JSONResponse({"ok": True, "message": msg})


@router.post("/api/user/deactivate")
def deactivate_user_service(user: dict = Depends(check_auth)) -> JSONResponse:
    uname = user["username"]
    with db_tx() as conn:
        update_user_profile(uname, service_active=False, conn=conn)
        conn.execute(
            "UPDATE jobs_queue SET status='cancelled' WHERE username=? AND job_type='discovery_run' AND status='queued'",
            (uname,),
        )
    log_msg("Recommendations paused by user (files untouched)", user=uname)
    return JSONResponse({"ok": True, "message": "Recommendations stopped. Your files remain untouched."})


@router.get("/api/user/storage/progress")
def get_storage_progress(user: dict = Depends(check_auth)) -> JSONResponse:
    with _STORAGE_PROGRESS_LOCK:
        entry = _STORAGE_PROGRESS.get(user["username"])
        if not entry:
            return JSONResponse({"status": "idle", "step": "", "percent": 0, "detail": "", "completed": []})
        return JSONResponse(dict(entry))


@router.post("/api/user/storage/confirm")
def confirm_user_storage(
    music_root: str = Form(...),
    discovery_dir: str = Form(...),
    various_dir: str = Form(...),
    various_albums_dir: str = Form(...),
    nextcloud_enabled: str = Form("0"),
    nc_occ_cmd: str = Form(""),
    nc_path_music: str = Form(""),
    nc_path_discovery: str = Form(""),
    nc_path_various: str = Form(""),
    nc_path_various_albums: str = Form(""),
    user: dict = Depends(check_admin),
) -> JSONResponse:
    uname = user["username"]
    completed_steps: list[str] = []

    def on_progress(step: str, pct: int, detail: str) -> None:
        with _STORAGE_PROGRESS_LOCK:
            prev = _STORAGE_PROGRESS.get(uname, {}).get("step", "")
            if prev and prev != step and prev not in ("done", "error") and prev not in completed_steps:
                completed_steps.append(prev)
            st_flag = "done" if step == "done" else ("error" if step == "error" else "running")
            _STORAGE_PROGRESS[uname] = {
                "status": st_flag,
                "step": step,
                "percent": pct,
                "detail": detail,
                "completed": list(completed_steps),
                "updated_at": time.time(),
            }

    on_progress("validating", 10, "Starting storage verification...")
    ok, msg = confirm_and_setup_user_storage(
        uname,
        music_root=music_root.strip(),
        discovery_dir=discovery_dir.strip(),
        various_dir=various_dir.strip(),
        various_albums_dir=various_albums_dir.strip(),
        nextcloud_enabled=nextcloud_enabled in ("1", "true", "on"),
        nc_occ_cmd=nc_occ_cmd.strip(),
        nc_path_music=nc_path_music.strip(),
        nc_path_discovery=nc_path_discovery.strip(),
        nc_path_various=nc_path_various.strip(),
        nc_path_various_albums=nc_path_various_albums.strip(),
        progress_cb=on_progress,
    )
    if not ok:
        return JSONResponse({"ok": False, "detail": msg}, status_code=400)
    return JSONResponse({"ok": True, "message": msg})


# --- Provider Web Auth ---

@router.post("/api/providers/yadal/auth/start")
def yadal_auth_start(user: dict = Depends(check_auth)) -> JSONResponse:
    return JSONResponse(yadal_mod.start_pty_auth(user["username"]))


@router.post("/api/providers/yadal/auth/input")
def yadal_auth_input(text: str = Form(...), user: dict = Depends(check_auth)) -> JSONResponse:
    return JSONResponse(yadal_mod.send_pty_input(user["username"], text))


@router.get("/api/providers/yadal/auth/status")
def yadal_auth_status(user: dict = Depends(check_auth)) -> JSONResponse:
    return JSONResponse(yadal_mod.get_pty_status(user["username"]))


@router.post("/api/providers/yamdl/auth/start")
def yamdl_auth_start(user: dict = Depends(check_auth)) -> JSONResponse:
    return JSONResponse(yamdl_mod.start_device_auth(user["username"]))


@router.get("/api/providers/yamdl/auth/status")
def yamdl_auth_status(user: dict = Depends(check_auth)) -> JSONResponse:
    return JSONResponse(yamdl_mod.get_device_auth_status(user["username"]))


@router.post("/api/providers/gamdl/auth/start")
def gamdl_auth_start(user: dict = Depends(check_auth)) -> JSONResponse:
    return JSONResponse(gamdl_mod.start_pty_auth(user["username"]))


@router.post("/api/providers/gamdl/auth/input")
def gamdl_auth_input(text: str = Form(...), user: dict = Depends(check_auth)) -> JSONResponse:
    return JSONResponse(gamdl_mod.send_pty_input(user["username"], text))


@router.get("/api/providers/gamdl/auth/status")
def gamdl_auth_status(user: dict = Depends(check_auth)) -> JSONResponse:
    return JSONResponse(gamdl_mod.get_pty_status(user["username"]))


# --- Logs & Queue ---

@router.get("/api/logs")
def get_logs(lines: int = 200, mine: int = 0, level: str = "ALL", user: dict = Depends(check_auth)) -> JSONResponse:
    n = max(1, min(lines, 1000))
    uname_filter = user["username"] if (mine == 1 or not user["is_admin"]) else ""
    text = read_log_tail(LOG_FILE, n, username_filter=uname_filter, level_filter=level.upper(), include_raw_dl=bool(user["is_admin"]))
    lock_info = get_lock_info(LOCK_FILE)
    worker_st = get_worker_status()
    conn = get_conn()
    try:
        q_row = conn.execute("SELECT COUNT(*) AS c FROM jobs_queue WHERE status='queued'").fetchone()
        q_len = int(q_row["c"]) if q_row else 0
    finally:
        conn.close()
    return JSONResponse({
        "running": worker_st["running"],
        "task": worker_st["task"],
        "started_at": worker_st["started_at"],
        "queue_len": q_len,
        "lock_held": lock_info["held"],
        "lock_holder": lock_info["holder"],
        "lock_age_sec": lock_info["age_sec"],
        "logs": text,
    })


def _enqueue_checked(username: str, job_type: str, payload: dict) -> str:
    job_id = uuid.uuid4().hex[:8]
    ok, kind, lim = enqueue_job_with_limits(job_id, username, job_type, payload)
    if not ok:
        u_obj = get_user(username) or {}
        with lang_context(u_obj.get("ui_lang") or None):
            detail = tr("queue_limit_total" if kind == "total" else "queue_limit_user", limit=lim)
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=detail)
    wake_worker()
    return job_id


@router.post("/api/rebuild")
def rebuild(init: int = 0, dry_run: int = 0, no_download: int = 0, user: dict = Depends(check_auth)) -> JSONResponse:
    job_id = _enqueue_checked(user["username"], "discovery_run", {"init": init == 1, "dry_run": dry_run == 1, "no_download": no_download == 1})
    u_obj = get_user(user["username"]) or {}
    with lang_context(u_obj.get("ui_lang") or None):
        msg = tr("web_started_bg")
    return JSONResponse({"ok": True, "job_id": job_id, "message": msg})


@router.post("/api/nextcloud/scan")
def nextcloud_scan(scope: str = "all", user: dict = Depends(check_auth)) -> JSONResponse:
    storage = get_user_storage(user["username"])
    if not storage.get("nextcloud_enabled"):
        raise HTTPException(status_code=400, detail="Nextcloud integration is disabled for your account.")
    if scope not in ("all", "music", "various", "various_albums", "discovery"):
        raise HTTPException(status_code=400, detail="Unknown scope")
    job_id = _enqueue_checked(user["username"], "nextcloud_scan", {"scope": scope})
    u_obj = get_user(user["username"]) or {}
    with lang_context(u_obj.get("ui_lang") or None):
        msg = tr("web_scan_bg", scope=scope)
    return JSONResponse({"ok": True, "job_id": job_id, "message": msg})


@router.post("/api/tidal/download")
def media_download(
    url: str = Form(...),
    target: str = Form("various"),
    provider: str = Form("auto"),
    folder_name: str = Form(""),
    user: dict = Depends(check_auth),
) -> JSONResponse:
    normalized_url = normalize_media_input(url)
    if not normalized_url:
        raise HTTPException(status_code=400, detail="Provide a valid TIDAL, Yandex Music, Apple Music URL, isrc:... or numeric TIDAL ID")
    if target not in ("music", "various", "various_albums", "zip"):
        raise HTTPException(status_code=400, detail="Unknown destination.")
    chosen_prov = provider.strip().lower()
    if chosen_prov not in ("yadal", "yamdl", "gamdl"):
        chosen_prov = detect_provider_from_url(normalized_url)
    job_id = _enqueue_checked(
        user["username"],
        "provider_download",
        {"url": normalized_url, "target": target, "provider": chosen_prov, "folder_name": folder_name.strip()},
    )
    return JSONResponse({"ok": True, "job_id": job_id, "target": target, "provider": chosen_prov})


@router.get("/api/tidal/status/{job_id}")
def tidal_status(job_id: str, user: dict = Depends(check_auth)) -> JSONResponse:
    cleanup_expired_zip_jobs(ZIP_ROOT)
    job = get_job(job_id)
    if not job or (job["username"] != user["username"] and not user["is_admin"]):
        raise HTTPException(status_code=404, detail="Job not found")
    res = json.loads(job.get("result_json") or "{}")
    st = job["status"]
    if st == "ready":
        zp = res.get("zip_path")
        exp = float(res.get("ticket_exp") or 0.0)
        if not zp or not Path(zp).is_file() or (exp and time.time() > exp):
            if res.get("job_dir"):
                shutil.rmtree(res["job_dir"], ignore_errors=True)
            finish_job(job_id, "expired", result={"status": "expired"}, error="ZIP expired")
            st = "expired"
    return JSONResponse({
        "status": st,
        "zip_filename": res.get("zip_filename"),
        "download_ticket": res.get("ticket") if st == "ready" else None,
        "error": job.get("error") or "",
        "scan_failed": bool(res.get("scan_failed")),
        "scope": res.get("scope") or "",
    })


def _cleanup_zip_job(job_dir: Path, job_id: str) -> None:
    shutil.rmtree(job_dir, ignore_errors=True)
    finish_job(job_id, "downloaded", result={"status": "downloaded"})


@router.get("/api/tidal/zip/{job_id}")
def tidal_zip(job_id: str, ticket: str = ""):
    cleanup_expired_zip_jobs(ZIP_ROOT)
    with db_tx() as conn:
        row = conn.execute("SELECT * FROM jobs_queue WHERE job_id=?", (job_id,)).fetchone()
        if not row or row["status"] != "ready":
            raise HTTPException(status_code=404, detail="ZIP is not ready or expired")
        res = json.loads(row["result_json"] or "{}")
        expected = res.get("ticket") or ""
        exp = float(res.get("ticket_exp") or 0.0)
        if not ticket or not expected or not secrets.compare_digest(ticket, expected) or time.time() > exp:
            if exp and time.time() > exp:
                if res.get("job_dir"):
                    shutil.rmtree(res["job_dir"], ignore_errors=True)
                conn.execute("UPDATE jobs_queue SET status='expired', finished_at=? WHERE job_id=?", (time.time(), job_id))
            raise HTTPException(status_code=401, detail="Invalid or expired download ticket")
        zip_path = Path(res["zip_path"])
        if not zip_path.is_file():
            conn.execute("UPDATE jobs_queue SET status='expired', finished_at=? WHERE job_id=?", (time.time(), job_id))
            raise HTTPException(status_code=404, detail="ZIP file missing")
        res["ticket"] = ""
        conn.execute(
            "UPDATE jobs_queue SET status='downloading', result_json=? WHERE job_id=?",
            (json.dumps(res, ensure_ascii=False), job_id),
        )

    zip_filename = res.get("zip_filename") or zip_path.name
    job_dir = Path(res["job_dir"])
    ascii_fallback = re.sub(r"[^\x20-\x7E]+", "_", zip_filename)
    return FileResponse(
        path=str(zip_path),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{ascii_fallback}"; filename*=UTF-8\'\'{quote(zip_filename)}'},
        background=BackgroundTask(_cleanup_zip_job, job_dir, job_id),
    )


# --- Admin & Debug ---

def _sync_navidrome_users_into_db(nd_token: str) -> None:
    if not nd_token:
        return
    try:
        req = urllib.request.Request(
            f"{NAVIDROME_URL}/api/user",
            headers={"x-nd-authorization": f"Bearer {nd_token}", "Accept": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            items = json.loads(resp.read().decode("utf-8", errors="replace"))
            if isinstance(items, list):
                for it in items:
                    un = (it.get("userName") or "").strip()
                    if un:
                        ensure_user(un, is_admin=bool(it.get("isAdmin")))
    except Exception:
        pass


@router.get("/api/admin/overview")
def admin_overview(request: Request, _: dict = Depends(check_admin)) -> JSONResponse:
    tok = (request.headers.get("x-nd-token") or "").strip()
    _sync_navidrome_users_into_db(tok)

    users_list = []
    for u in list_users():
        st = get_user_storage(u["username"])
        users_list.append({
            "username": u["username"],
            "is_admin": bool(u["is_admin"]),
            "sso_enabled": bool(u["sso_enabled"]),
            "service_active": bool(u["service_active"]),
            "quota_gb": float(u["quota_gb"]) if u.get("quota_gb") is not None else 5.0,
            "last_run_at": float(u["last_run_at"]),
            "last_run_status": u["last_run_status"],
            "storage": st,
        })
    music_root = Path(env_str("MUSIC_ROOT", "/srv/music"))
    disk = {}
    with contextlib.suppress(OSError):
        du = shutil.disk_usage(music_root if music_root.exists() else Path("/"))
        disk = {"total_gb": round(du.total / (1024**3), 1), "free_gb": round(du.free / (1024**3), 1)}
    glob_nc_raw = get_setting("global_nc_enabled", "")
    glob_nc_en = (glob_nc_raw == "1") if glob_nc_raw != "" else env_bool("NEXTCLOUD_ENABLED", False)
    glob_occ_cmd = get_setting("global_nc_occ_cmd", "") or env_str("NEXTCLOUD_OCC_CMD", "")
    return JSONResponse({
        "users": users_list,
        "jobs": list_jobs(limit=25),
        "disk": disk,
        "mb_cache_count": count_mb_cache(),
        "debug_logging": is_debug_enabled(),
        "global_nextcloud": {"enabled": glob_nc_en, "occ_cmd": glob_occ_cmd},
    })


@router.post("/api/admin/nextcloud/global")
def admin_save_global_nextcloud(
    enabled: str = Form("0"),
    occ_cmd: str = Form(""),
    _: dict = Depends(check_admin),
) -> JSONResponse:
    en_val = "1" if enabled in ("1", "true", "on") else "0"
    cmd_val = occ_cmd.strip()
    set_setting("global_nc_enabled", en_val)
    set_setting("global_nc_occ_cmd", cmd_val)
    with contextlib.suppress(OSError):
        _update_env_keys({"NEXTCLOUD_ENABLED": en_val, "NEXTCLOUD_OCC_CMD": cmd_val})
    log_msg(f"Admin updated global Nextcloud OCC (enabled={en_val})")
    return JSONResponse({"ok": True, "enabled": en_val == "1", "occ_cmd": cmd_val})


@router.post("/api/admin/user")
def admin_update_user(
    username: str = Form(...),
    sso_enabled: str | None = Form(None),
    service_active: str | None = Form(None),
    quota_gb: float | None = Form(None),
    music_root: str | None = Form(None),
    discovery_dir: str | None = Form(None),
    various_dir: str | None = Form(None),
    various_albums_dir: str | None = Form(None),
    nextcloud_enabled: str | None = Form(None),
    nc_occ_cmd: str | None = Form(None),
    nc_path_music: str | None = Form(None),
    nc_path_discovery: str | None = Form(None),
    nc_path_various: str | None = Form(None),
    nc_path_various_albums: str | None = Form(None),
    _: dict = Depends(check_admin),
) -> JSONResponse:
    target = username.strip()
    if not target:
        raise HTTPException(status_code=400, detail="Username required")

    cur_st = get_user_storage(target)
    path_fields_given = any(x is not None and x.strip() != "" for x in (music_root, discovery_dir, various_dir, various_albums_dir))
    nc_fields_given = any(x is not None for x in (nextcloud_enabled, nc_occ_cmd, nc_path_music, nc_path_discovery, nc_path_various, nc_path_various_albums))

    validated_storage: dict | None = None
    if path_fields_given:
        mr = (music_root if music_root is not None else cur_st.get("music_root", "")).strip()
        dd = (discovery_dir if discovery_dir is not None else cur_st.get("discovery_dir", "")).strip()
        vd = (various_dir if various_dir is not None else cur_st.get("various_dir", "")).strip()
        vad = (various_albums_dir if various_albums_dir is not None else cur_st.get("various_albums_dir", "")).strip()
        nc_en = (nextcloud_enabled in ("1", "true", "on")) if nextcloud_enabled is not None else bool(cur_st.get("nextcloud_enabled"))
        nc_cmd = (nc_occ_cmd if nc_occ_cmd is not None else cur_st.get("nc_occ_cmd", "")).strip()
        nc_m = (nc_path_music if nc_path_music is not None else cur_st.get("nc_path_music", "")).strip()
        nc_d = (nc_path_discovery if nc_path_discovery is not None else cur_st.get("nc_path_discovery", "")).strip()
        nc_v = (nc_path_various if nc_path_various is not None else cur_st.get("nc_path_various", "")).strip()
        nc_va = (nc_path_various_albums if nc_path_various_albums is not None else cur_st.get("nc_path_various_albums", "")).strip()

        ok, msg = confirm_and_setup_user_storage(
            target,
            music_root=mr,
            discovery_dir=dd,
            various_dir=vd,
            various_albums_dir=vad,
            nextcloud_enabled=nc_en,
            nc_occ_cmd=nc_cmd,
            nc_path_music=nc_m,
            nc_path_discovery=nc_d,
            nc_path_various=nc_v,
            nc_path_various_albums=nc_va,
            persist_db=False,
        )
        if not ok:
            raise HTTPException(status_code=400, detail=msg)
        validated_storage = {
            "music_root": mr,
            "discovery_dir": dd,
            "various_dir": vd,
            "various_albums_dir": vad,
            "nextcloud_enabled": 1 if nc_en else 0,
            "nc_occ_cmd": nc_cmd,
            "nc_path_music": nc_m,
            "nc_path_discovery": nc_d,
            "nc_path_various": nc_v,
            "nc_path_various_albums": nc_va,
            "dirs_confirmed": 1,
        }

    prof_kwargs: dict = {}
    if sso_enabled is not None:
        prof_kwargs["sso_enabled"] = sso_enabled in ("1", "true", "on")
    if service_active is not None:
        prof_kwargs["service_active"] = service_active in ("1", "true", "on")
    if quota_gb is not None:
        prof_kwargs["quota_gb"] = quota_gb

    with db_tx() as conn:
        ensure_user(target, conn=conn)
        update_user_profile(target, conn=conn, **prof_kwargs)
        if prof_kwargs.get("service_active") is False:
            conn.execute(
                "UPDATE jobs_queue SET status='cancelled' WHERE username=? AND job_type='discovery_run' AND status='queued'",
                (target,),
            )
        if validated_storage is not None:
            upsert_user_storage(target, conn=conn, **validated_storage)
        elif nc_fields_given:
            nc_updates: dict = {}
            if nextcloud_enabled is not None:
                nc_updates["nextcloud_enabled"] = 1 if nextcloud_enabled in ("1", "true", "on") else 0
            for key, val in (
                ("nc_occ_cmd", nc_occ_cmd),
                ("nc_path_music", nc_path_music),
                ("nc_path_discovery", nc_path_discovery),
                ("nc_path_various", nc_path_various),
                ("nc_path_various_albums", nc_path_various_albums),
            ):
                if val is not None:
                    nc_updates[key] = val.strip()
            if nc_updates:
                upsert_user_storage(target, conn=conn, **nc_updates)

    log_msg(f"Admin updated user config for '{target}'")
    return JSONResponse({"ok": True})


@router.post("/api/debug/toggle")
def toggle_debug(enabled: str = Form(...), _: dict = Depends(check_admin)) -> JSONResponse:
    val = "1" if enabled in ("1", "true", "on") else "0"
    set_setting("debug_logging", val)
    log_msg(f"Debug logging {'enabled' if val == '1' else 'disabled'} by admin")
    return JSONResponse({"ok": True, "debug_logging": val == "1"})


@router.get("/api/debug/diagnostics")
def debug_diagnostics(_: dict = Depends(check_admin)) -> JSONResponse:
    lines = [
        f"=== Daily Discovery Diagnostics ({time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime())}) ===",
        f"Python: {os.sys.version.split()[0]}",
        f"Debug logging: {is_debug_enabled()}",
        f"MB cache entries: {count_mb_cache()}",
        f"Lock state: {get_lock_info(LOCK_FILE)}",
        f"Worker state: {get_worker_status()}",
    ]
    for p in get_all_providers():
        lines.append(f"Provider {p.name}: available={p.is_available()}")
    for unit in ("discovery-web.service", "discovery-mb-prefetch.timer"):
        with contextlib.suppress(Exception):
            r = subprocess.run(["systemctl", "is-active", unit], capture_output=True, text=True, timeout=3)
            lines.append(f"{unit}: {r.stdout.strip() or r.stderr.strip()}")
    with contextlib.suppress(Exception):
        j = subprocess.run(
            ["journalctl", "-u", "discovery-web", "-u", "discovery-mb-prefetch", "-n", "30", "--no-pager"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if j.returncode == 0 and j.stdout.strip():
            lines.append("\n--- journalctl (last 30 lines) ---")
            lines.append(j.stdout.strip())
    return JSONResponse({"ok": True, "report": "\n".join(lines)})


app.include_router(router)


@app.middleware("http")
async def prefix_middleware(request: Request, call_next):
    if any(k.lower() in FORBIDDEN_QUERY_SECRET_KEYS for k in request.query_params.keys()):
        return JSONResponse({"detail": "Secrets must never be passed in URL query parameters"}, status_code=400)
    prefix = request.headers.get("x-forwarded-prefix", "").rstrip("/")
    if prefix:
        request.scope["root_path"] = prefix
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    return response