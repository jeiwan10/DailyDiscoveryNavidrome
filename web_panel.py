#!/usr/bin/env python3
import base64
import collections
import contextlib
import hashlib
import ipaddress
import json
import math
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from urllib.parse import quote, urlsplit

from fastapi import APIRouter, Depends, FastAPI, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from starlette.background import BackgroundTask

from discovery_modules.config import LOCK_FILE, LOG_FILE, LOGS_DIR, SCRIPT_DIR, STATE_DIR, env_bool, env_float, env_str
from discovery_modules.db import (
    cleanup_expired_zip_jobs,
    count_mb_cache,
    db_tx,
    enqueue_job_with_limits,
    ensure_user,
    finish_job,
    get_conn,
    get_global_playlist_limits,
    get_job,
    get_mb_retry_queue,
    get_playlist_state,
    get_setting,
    get_storage_progress as get_storage_progress_db,
    set_storage_progress as set_storage_progress_db,
    get_user,
    get_user_storage,
    list_jobs,
    list_users,
    migrate_legacy_json_if_needed,
    resolve_effective_playlist_params,
    set_global_playlist_limits,
    set_setting,
    update_user_profile,
    upsert_user_storage,
)
from discovery_modules.i18n import SUPPORTED_LANGS, UI_LANG, lang_context, tr
from discovery_modules.lb_warmup import (
    MAX_UPLOAD_BYTES as LB_WARMUP_MAX_BYTES,
    cancel_warmup_job,
    enqueue_warmup_job,
    ensure_warmup_worker_started,
    fetch_favorites as fetch_lb_favorites,
    list_warmup_jobs,
    parse_playlist_bytes,
    parse_text_tracks,
)
from discovery_modules.local_auth import (
    authenticate_local_user,
    create_local_session,
    delete_local_user,
    get_app_mode,
    is_downloaders_only,
    list_local_users,
    revoke_all_local_sessions,
    revoke_local_session,
    upsert_local_user,
    verify_local_session,
    verify_password,
)
from discovery_modules.logger import is_debug_enabled, log_debug, log_msg
from discovery_modules.providers import get_all_providers, get_provider
from discovery_modules.providers import gamdl as gamdl_mod
from discovery_modules.providers import yadal as yadal_mod
from discovery_modules.providers import yamdl as yamdl_mod
from discovery_modules.storage import (
    confirm_and_setup_user_storage,
    detect_nextcloud_public_url,
    discover_navidrome_libraries,
    get_dir_size_bytes,
    get_trusted_occ_profiles,
    invalidate_nc_url_cache,
    is_path_inside,
    validate_nc_path,
    validate_occ_command,
)
from discovery_modules.worker import (
    ZIP_ROOT,
    detect_provider_from_url,
    ensure_worker_started,
    get_worker_status,
    normalize_media_input,
    wake_worker,
)

INDEX_HTML_PATH = SCRIPT_DIR / "index.html"
STATIC_DIR = (SCRIPT_DIR / "static").resolve()
FORBIDDEN_QUERY_SECRET_KEYS = {"password", "pass", "lb_token", "token", "nd_token", "secret"}
SUPPORTED_THEMES = ("retro", "light", "dark", "metro", "y2k")
_PREFIX_RE = re.compile(r"^/[A-Za-z0-9_/-]*$")
_JOB_ID_RE = re.compile(r"^[A-Za-z0-9_-]{4,64}$")
MAX_LOG_SCAN_BYTES = 2 * 1024 * 1024

_ENV_WRITE_LOCK = threading.Lock()
_STORAGE_PROGRESS_LOCK = threading.Lock()

_MAX_RATE_KEYS = 4096
_LOGIN_RATE_LOCK = threading.Lock()
_LOGIN_IP_HITS: dict[str, collections.deque[float]] = {}
_LOGIN_USER_FAILS: dict[tuple[str, str], collections.deque[float]] = {}
_PAIR_RATE_LOCK = threading.Lock()
_PAIR_IP_HITS: dict[str, collections.deque[float]] = {}
_SEARCH_RATE_LOCK = threading.Lock()
_SEARCH_USER_HITS: dict[str, collections.deque[float]] = {}
_ALLOWED_SEARCH_HOSTS = {
    "yadal": {"tidal.com", "listen.tidal.com"},
    "yamdl": {"music.yandex.ru", "music.yandex.com", "music.yandex.by", "music.yandex.kz"},
    "gamdl": {"music.apple.com", "classical.music.apple.com"},
}

app = FastAPI(title="Daily Discovery Control")
router = APIRouter()


_VERSION_CACHE = {"ts": 0.0, "val": ""}
_COMMIT_VER_RE = re.compile(r"\bv?\d+\.\d+(?:\.\d+)?(?:-[A-Za-z0-9._-]+)?\b")

def get_app_version_info() -> str:
    now = time.monotonic()
    if _VERSION_CACHE["val"] and (now - _VERSION_CACHE["ts"]) < 60.0:
        return _VERSION_CACHE["val"]
    ver_file = SCRIPT_DIR / "version.txt"
    val = ""
    if ver_file.is_file():
        with contextlib.suppress(OSError):
            raw = ver_file.read_text(encoding="utf-8", errors="replace").strip().splitlines()
            if raw and raw[0].strip():
                val = raw[0].strip()[:64]
    if not val:
        sha = ""
        subj = ""
        with contextlib.suppress(Exception):
            r_sha = subprocess.run(["git", "-C", str(SCRIPT_DIR), "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=2)
            if r_sha.returncode == 0:
                sha = r_sha.stdout.strip()
        with contextlib.suppress(Exception):
            r_sub = subprocess.run(["git", "-C", str(SCRIPT_DIR), "log", "-1", "--format=%s"], capture_output=True, text=True, timeout=2)
            if r_sub.returncode == 0:
                subj = r_sub.stdout.strip()
        if subj:
            m = _COMMIT_VER_RE.search(subj)
            if m:
                vtag = m.group(0)
                if not vtag.startswith("v"):
                    vtag = "v" + vtag
                val = f"{vtag} ({sha})" if sha else vtag
        if not val:
            val = sha or env_str("APP_VERSION", "dev")
    _VERSION_CACHE["ts"] = now
    _VERSION_CACHE["val"] = val
    return val

def _navidrome_url() -> str:
    return env_str("NAVIDROME_URL", "http://127.0.0.1:4533").rstrip("/")


@app.on_event("startup")
def on_startup() -> None:
    migrate_legacy_json_if_needed()
    ensure_worker_started()
    ensure_warmup_worker_started()


def _decode_jwt_payload(token: str) -> dict:
    try:
        parts = token.split(".")
        if len(parts) < 2:
            return {}
        pad = "=" * (-len(parts[1]) % 4)
        data = json.loads(base64.urlsafe_b64decode(parts[1] + pad).decode("utf-8", errors="replace"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _nd_api_json(path: str, token: str, timeout: int = 6) -> tuple[int, object]:
    req = urllib.request.Request(
        f"{_navidrome_url()}{path}",
        headers={"x-nd-authorization": f"Bearer {token}", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return resp.status, (json.loads(raw) if raw.strip() else {})
    except urllib.error.HTTPError as exc:
        return exc.code, {}
    except Exception as exc:
        log_debug(f"Navidrome API request {path} failed: {exc}")
        return 0, {}


def _verify_navidrome_token(token: str) -> dict | None:
    if not token:
        return None
    payload = _decode_jwt_payload(token)
    if not payload:
        log_debug("JWT decode returned empty payload")
        return None

    exp = payload.get("exp")
    if exp is not None:
        try:
            if float(exp) <= time.time():
                log_debug("JWT expired locally")
                return None
        except (TypeError, ValueError):
            return None

    uid = str(payload.get("uid") or payload.get("id") or "").strip()
    sub = str(payload.get("sub") or "").strip()

    if uid:
        code, body = _nd_api_json(f"/api/user/{quote(uid, safe='')}", token)
        if code == 200 and isinstance(body, dict):
            uname = str(body.get("userName") or "").strip()
            if not uname or (sub and uname != sub):
                log_debug(f"JWT sub mismatch: payload={sub!r}, navidrome={uname!r}")
                return None
            return {"username": uname, "is_admin": bool(body.get("isAdmin")), "token": token}
        if code == 401:
            return None

    code_list, body_list = _nd_api_json("/api/user", token)
    if code_list == 200:
        matched: dict | None = None
        if isinstance(body_list, dict):
            matched = body_list
        elif isinstance(body_list, list):
            for it in body_list:
                if isinstance(it, dict) and ((uid and str(it.get("id") or "") == uid) or (sub and str(it.get("userName") or "") == sub)):
                    matched = it
                    break
        if matched:
            uname = str(matched.get("userName") or "").strip()
            if uname and (not sub or uname == sub):
                return {"username": uname, "is_admin": bool(matched.get("isAdmin")), "token": token}
    elif code_list == 401:
        return None

    # Fallback for Navidrome configurations blocking /api/user for non-admins:
    # verify session via keepalive, require non-empty sub, and NEVER grant admin from JWT payload.
    ka_code, _ = _nd_api_json("/api/keepalive/keepalive", token)
    if ka_code == 200 and sub:
        log_debug(f"Verified non-admin session for '{sub}' via keepalive fallback (is_admin forced False)")
        return {"username": sub, "is_admin": False, "token": token}
    return None


def _ping_subsonic(user: str, token: str, salt: str) -> bool:
    if not (user and token and salt):
        return False
    params = f"u={quote(user)}&t={quote(token)}&s={quote(salt)}&v=1.16.1&c=DailyDiscovery&f=json"
    try:
        with urllib.request.urlopen(f"{_navidrome_url()}/rest/ping.view?{params}", timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
            return data.get("subsonic-response", {}).get("status") == "ok"
    except Exception:
        return False


def _generate_subsonic_creds(password: str) -> tuple[str, str]:
    salt = secrets.token_hex(6)
    token = hashlib.md5((password + salt).encode("utf-8")).hexdigest()
    return token, salt


def _escape_env_double(val: str) -> str:
    return (
        val.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("$", "\\$")
        .replace("`", "\\`")
        .replace("\r", "\\r")
        .replace("\n", "\\n")
    )


def _update_env_keys(updates: dict[str, str], drop_keys: set[str] | None = None) -> None:
    with _ENV_WRITE_LOCK:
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
                    out.append(f'{k}="{_escape_env_double(updates[k])}"')
                    seen.add(k)
                    continue
            out.append(line)
        for k, v in updates.items():
            if k not in seen:
                out.append(f'{k}="{_escape_env_double(v)}"')

        payload = ("\n".join(out).rstrip() + "\n").encode("utf-8")
        fd, tmp_name = tempfile.mkstemp(prefix=".env.tmp.", dir=str(env_path.parent))
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(payload)
                fh.flush()
                os.fsync(fh.fileno())
            os.chmod(tmp_path, 0o600)
            os.replace(tmp_path, env_path)
            with contextlib.suppress(OSError):
                os.chmod(env_path, 0o600)
        except OSError:
            with contextlib.suppress(OSError):
                tmp_path.unlink(missing_ok=True)
            raise

        for k, v in updates.items():
            os.environ[k] = v
        for k in drop:
            os.environ.pop(k, None)


def _update_env_navidrome_auth(user: str, token: str, salt: str) -> None:
    _update_env_keys({"ND_USER": user, "ND_TOKEN": token, "ND_SALT": salt}, drop_keys={"ND_PASS"})


def _extract_bearer_token(request: Request) -> str:
    nd_token = (request.headers.get("x-nd-token") or "").strip()
    if not nd_token:
        auth_hdr = request.headers.get("authorization") or ""
        if auth_hdr.startswith("Bearer "):
            nd_token = auth_hdr[7:].strip()
    return nd_token


def require_full_mode() -> None:
    if is_downloaders_only():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=tr("standalone_disabled"))


def check_auth(request: Request) -> dict:
    nd_token = _extract_bearer_token(request)
    if is_downloaders_only():
        local_info = verify_local_session(nd_token) if nd_token else None
        if not local_info:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
        uname = local_info["username"]
        ensure_user(uname, is_admin=bool(local_info["is_admin"]), sso_enabled=True)
        return {"username": uname, "is_admin": bool(local_info["is_admin"]), "nd_token": nd_token, "auth_type": "local"}

    nd_info = _verify_navidrome_token(nd_token) if nd_token else None
    if not nd_info:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Navidrome session required")

    uname = nd_info["username"]
    nd_is_admin = bool(nd_info["is_admin"])
    u = get_user(uname)
    if not u:
        if nd_is_admin or env_bool("SSO_AUTO_ALLOW", False):
            ensure_user(uname, is_admin=nd_is_admin, sso_enabled=True)
        else:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=tr("sso_disabled"))
    else:
        if bool(u.get("is_admin")) != nd_is_admin:
            ensure_user(uname, is_admin=nd_is_admin)
        if not nd_is_admin and not u.get("sso_enabled") and not env_bool("SSO_AUTO_ALLOW", False):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=tr("sso_disabled"))

    return {"username": uname, "is_admin": nd_is_admin, "nd_token": nd_token}


def check_admin(user: dict = Depends(check_auth)) -> dict:
    if not user.get("is_admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin privileges required")
    return user


def _normalize_ip(raw: str) -> str:
    cand = (raw or "").strip()
    if not cand:
        return ""
    try:
        return str(ipaddress.ip_address(cand))
    except ValueError:
        return ""


def _client_ip(request: Request) -> str:
    peer = request.client.host if request.client else "unknown"
    if peer in ("127.0.0.1", "::1"):
        real_ip = _normalize_ip(request.headers.get("x-real-ip") or "")
        if real_ip:
            return real_ip
        xff = request.headers.get("x-forwarded-for") or ""
        if xff:
            parts = [_normalize_ip(p) for p in xff.split(",")]
            parts = [p for p in parts if p]
            if parts:
                return parts[-1]
    return _normalize_ip(peer) or peer


def _prune_rate_map(mapping: dict, now: float, window_sec: float) -> None:
    stale = [k for k, dq in mapping.items() if not dq or (now - dq[-1]) > window_sec]
    for k in stale:
        mapping.pop(k, None)
    if len(mapping) >= _MAX_RATE_KEYS:
        oldest = sorted(mapping.items(), key=lambda kv: kv[1][-1] if kv[1] else 0.0)[: max(1, len(mapping) - _MAX_RATE_KEYS + 1)]
        for k, _ in oldest:
            mapping.pop(k, None)


def _check_login_rate_limit(ip: str, username: str) -> None:
    now = time.monotonic()
    with _LOGIN_RATE_LOCK:
        _prune_rate_map(_LOGIN_IP_HITS, now, 60.0)
        _prune_rate_map(_LOGIN_USER_FAILS, now, 300.0)
        dq_ip = _LOGIN_IP_HITS.setdefault(ip, collections.deque())
        while dq_ip and now - dq_ip[0] > 60.0:
            dq_ip.popleft()
        if len(dq_ip) >= 12:
            raise HTTPException(status_code=429, detail=tr("login_rate_limited"))

        dq_user = _LOGIN_USER_FAILS.setdefault((ip, username.casefold()), collections.deque())
        while dq_user and now - dq_user[0] > 300.0:
            dq_user.popleft()
        if len(dq_user) >= 5:
            raise HTTPException(status_code=429, detail=tr("login_rate_limited"))

        dq_ip.append(now)


def _check_pairing_rate_limit(ip: str) -> None:
    now = time.monotonic()
    with _PAIR_RATE_LOCK:
        _prune_rate_map(_PAIR_IP_HITS, now, 300.0)
        dq = _PAIR_IP_HITS.setdefault(ip, collections.deque())
        while dq and now - dq[0] > 300.0:
            dq.popleft()
        if len(dq) >= 10:
            raise HTTPException(status_code=429, detail="Too many pairing attempts. Please try again later.")
        dq.append(now)


def _record_login_failure(ip: str, username: str) -> None:
    now = time.monotonic()
    with _LOGIN_RATE_LOCK:
        dq_user = _LOGIN_USER_FAILS.setdefault((ip, username.casefold()), collections.deque())
        dq_user.append(now)


def _clear_login_failures(ip: str, username: str) -> None:
    with _LOGIN_RATE_LOCK:
        _LOGIN_USER_FAILS.pop((ip, username.casefold()), None)


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def get_lock_info(lock_path: Path) -> dict:
    if not lock_path.exists():
        return {"held": False, "holder": "", "age_sec": 0}
    try:
        age_sec = max(0, int(time.time() - lock_path.stat().st_mtime))
        content = lock_path.read_text(encoding="utf-8", errors="replace").strip()
        pid = int(content.splitlines()[0].strip()) if content else 0
        if not _pid_alive(pid):
            return {"held": False, "holder": "", "age_sec": 0}
        holder = f"pid {pid}"
        proc_cmd = Path(f"/proc/{pid}/cmdline")
        if proc_cmd.is_file():
            cmdline = proc_cmd.read_bytes().replace(b"\x00", b" ").decode("utf-8", "replace")
            if "mb_prefetch.py" in cmdline:
                holder = "mb_prefetch"
            elif "daily_discovery.py" in cmdline:
                holder = "daily_discovery"
        return {"held": True, "holder": holder, "age_sec": age_sec}
    except Exception:
        return {"held": False, "holder": "", "age_sec": 0}


def read_log_tail(
    path: Path,
    n: int = 200,
    *,
    username_filter: str = "",
    level_filter: str = "ALL",
    include_raw_dl: bool = False,
) -> tuple[str, bool]:
    """Reads log backwards in binary chunks, filtering until n matching lines are collected."""
    candidates = [path, LOGS_DIR / "cron.log"]
    target: Path | None = None
    for candidate in candidates:
        if candidate.exists() and candidate.stat().st_size > 0:
            target = candidate
            break
    if not target:
        return "", False

    chunk_size = 65536
    matched_rev: list[str] = []
    truncated = False
    scanned = 0
    partial = b""

    with target.open("rb") as fh:
        fh.seek(0, os.SEEK_END)
        pos = fh.tell()
        while pos > 0 and len(matched_rev) < n:
            if scanned >= MAX_LOG_SCAN_BYTES:
                truncated = True
                break
            to_read = min(chunk_size, pos, MAX_LOG_SCAN_BYTES - scanned)
            pos -= to_read
            fh.seek(pos)
            buf = fh.read(to_read) + partial
            scanned += to_read
            lines = buf.split(b"\n")
            if pos > 0:
                partial = lines[0]
                lines = lines[1:]
            else:
                partial = b""

            for raw_ln in reversed(lines):
                ln = raw_ln.decode("utf-8", errors="replace").rstrip("\r")
                if not ln:
                    continue
                if not include_raw_dl and "[DL_RAW]" in ln:
                    continue
                if username_filter and f"[user:{username_filter}]" not in ln:
                    continue
                if level_filter != "ALL":
                    if level_filter == "ERROR" and "[ERROR]" not in ln and "[WARN]" not in ln:
                        continue
                    if level_filter == "DEBUG" and "[DEBUG]" not in ln and "[DL_RAW]" not in ln:
                        continue
                matched_rev.append(ln)
                if len(matched_rev) >= n:
                    break

        if pos == 0 and partial and len(matched_rev) < n:
            ln = partial.decode("utf-8", errors="replace").rstrip("\r")
            if ln:
                ok_line = True
                if not include_raw_dl and "[DL_RAW]" in ln:
                    ok_line = False
                elif username_filter and f"[user:{username_filter}]" not in ln:
                    ok_line = False
                elif level_filter == "ERROR" and "[ERROR]" not in ln and "[WARN]" not in ln:
                    ok_line = False
                elif level_filter == "DEBUG" and "[DEBUG]" not in ln and "[DL_RAW]" not in ln:
                    ok_line = False
                if ok_line:
                    matched_rev.append(ln)

    matched_rev.reverse()
    return "\n".join(matched_rev), truncated


def _get_prefetch_status() -> dict:
    raw_h = get_setting("mb_prefetch_interval_hours", "")
    try:
        interval_hours = float(raw_h) if raw_h else env_float("MB_PREFETCH_INTERVAL_HOURS", 12.0)
    except ValueError:
        interval_hours = 12.0
    interval_hours = max(1.0, min(168.0, interval_hours))

    def _f(key: str) -> float:
        try:
            return float(get_setting(key, "0") or 0.0)
        except ValueError:
            return 0.0

    last_run_at = _f("mb_prefetch_last_run_at")
    last_success_at = _f("mb_prefetch_last_success_at")
    lb_retry_after = _f("mb_prefetch_retry_after")
    last_status = get_setting("mb_prefetch_last_status", "") or "idle"
    requested = get_setting("mb_prefetch_requested", "0") == "1"
    queue = get_mb_retry_queue()
    q_count = len(queue.get("mbids") or [])
    q_retry_after = float(queue.get("retry_after") or 0.0)
    now = time.time()
    effective_retry = max(q_retry_after, lb_retry_after)

    if requested:
        next_run_at = now
    elif effective_retry > now:
        next_run_at = effective_retry
    elif q_count > 0:
        next_run_at = 0.0
    elif last_success_at > 0:
        next_run_at = last_success_at + interval_hours * 3600.0
    else:
        next_run_at = 0.0

    return {
        "interval_hours": round(interval_hours, 1),
        "last_run_at": last_run_at,
        "last_success_at": last_success_at,
        "last_status": last_status,
        "retry_after": effective_retry if effective_retry > now else 0.0,
        "queue_count": q_count,
        "requested": requested,
        "next_run_at": next_run_at,
    }


def _request_mb_prefetch_for_user(username: str) -> bool:
    if is_downloaders_only():
        return False
    u = get_user(username) or {}
    if not u.get("lb_user"):
        return False
    now = time.time()
    cooldown_key = f"mb_prefetch_act_ts:{username}"
    try:
        last_req = float(get_setting(cooldown_key, "0") or 0.0)
    except ValueError:
        last_req = 0.0
    if last_req > 0 and (now - last_req) < 900.0:
        return False
    set_setting(cooldown_key, str(now))
    set_setting("mb_prefetch_requested", "1")
    venv_py = SCRIPT_DIR / "venv" / "bin" / "python"
    py_bin = str(venv_py) if venv_py.is_file() else os.sys.executable
    with contextlib.suppress(Exception):
        subprocess.Popen(
            [py_bin, "-u", str(SCRIPT_DIR / "mb_prefetch.py")],
            cwd=str(SCRIPT_DIR),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    log_msg("Requested initial MusicBrainz prefetch after activation", user=username)
    return True

def _set_user_service_state(
    username: str,
    active: bool,
    *,
    is_admin_actor: bool = False,
) -> tuple[bool, str]:
    """Unified state change for profile save, Activate button, and Stop button."""
    u = get_user(username) or {}
    if not active:
        with db_tx() as conn:
            update_user_profile(username, service_active=False, conn=conn)
            conn.execute(
                "UPDATE jobs_queue SET status='cancelled' WHERE username=? AND job_type='discovery_run' AND status='queued'",
                (username,),
            )
        log_msg("Recommendations paused (files untouched)", user=username)
        return True, "Recommendations stopped. Your files remain untouched."

    if not is_admin_actor:
        if not u.get("lb_user") or not u.get("lb_token"):
            return False, "Set ListenBrainz user and token first"
        if not any(p.get_auth_status(username).get("authenticated") for p in get_all_providers()):
            return False, "Authenticate at least one music downloader first"

    was_active = bool(u.get("service_active"))
    st = get_user_storage(username)
    if st.get("dirs_confirmed") and st.get("discovery_dir"):
        update_user_profile(username, service_active=True)
        if not was_active:
            _request_mb_prefetch_for_user(username)
        return True, "Service activated!"

    if not (is_admin_actor or u.get("is_admin")) and not (st.get("music_root") or "").strip():
        return False, "Storage folders are not assigned for your account yet. Contact your administrator."
    base_root = (st.get("music_root") or env_str("MUSIC_ROOT", "/srv/music")).strip()
    disc = st.get("discovery_dir") or str(Path(base_root) / "DailyDiscovery")
    var = st.get("various_dir") or str(Path(base_root) / "Various")
    var_a = st.get("various_albums_dir") or str(Path(base_root) / "Various Albums")
    ok, msg = confirm_and_setup_user_storage(
        username,
        music_root=base_root,
        discovery_dir=disc,
        various_dir=var,
        various_albums_dir=var_a,
        nextcloud_enabled=bool(st.get("nextcloud_enabled")),
        nc_occ_profile=str(st.get("nc_occ_profile") or ""),
        nc_path_music=st.get("nc_path_music") or "",
        nc_path_discovery=st.get("nc_path_discovery") or "",
        nc_path_various=st.get("nc_path_various") or "",
        nc_path_various_albums=st.get("nc_path_various_albums") or "",
    )
    if not ok:
        return False, msg
    update_user_profile(username, service_active=True)
    if not was_active:
        _request_mb_prefetch_for_user(username)
    return True, msg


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
def navidrome_login(request: Request, username: str = Form(...), password: str = Form(...)) -> JSONResponse:
    ip = _client_ip(request)
    uname_in = username.strip()
    _check_login_rate_limit(ip, uname_in)

    if is_downloaders_only():
        local_u = authenticate_local_user(uname_in, password)
        if not local_u:
            _record_login_failure(ip, uname_in)
            raise HTTPException(status_code=401, detail=tr("local_auth_invalid"))
        _clear_login_failures(ip, uname_in)
        uname = local_u["username"]
        is_admin = bool(local_u["is_admin"])
        ensure_user(uname, is_admin=is_admin, sso_enabled=True)
        ua = request.headers.get("user-agent") or ""
        tok, exp = create_local_session(uname, ua)
        return JSONResponse({
            "ok": True,
            "token": tok,
            "username": uname,
            "is_admin": is_admin,
            "app_mode": "downloaders_only",
            "expires_at": exp,
        })

    req = urllib.request.Request(
        f"{_navidrome_url()}/auth/login",
        data=json.dumps({"username": uname_in, "password": password}).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError:
        _record_login_failure(ip, uname_in)
        raise HTTPException(status_code=401, detail="Invalid Navidrome credentials")
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Navidrome unreachable: {exc}")

    _clear_login_failures(ip, uname_in)
    uname = str(data.get("username") or uname_in).strip()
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
    sub_ok = _ping_subsonic(uname, sub_tok, sub_salt)
    ensure_user(
        uname,
        is_admin=is_admin,
        sso_enabled=True,
        nd_token=sub_tok if sub_ok else None,
        nd_salt=sub_salt if sub_ok else None,
        clear_nd_creds=not sub_ok,
    )
    if is_admin and sub_ok:
        with contextlib.suppress(OSError):
            _update_env_navidrome_auth(uname, sub_tok, sub_salt)

    return JSONResponse({"ok": True, "token": data.get("token"), "username": uname, "is_admin": is_admin, "app_mode": "full"})


@router.get("/api/auth/me")
def auth_me(user: dict = Depends(check_auth)) -> JSONResponse:
    return JSONResponse({"ok": True, "username": user["username"], "is_admin": user["is_admin"], "app_mode": get_app_mode(), "app_version": get_app_version_info()})


@router.post("/api/auth/logout")
def auth_logout(request: Request) -> JSONResponse:
    tok = _extract_bearer_token(request)
    if is_downloaders_only() and tok:
        revoke_local_session(tok)
    return JSONResponse({"ok": True})


@router.post("/api/auth/change-password")
def auth_change_password(
    old_password: str = Form(...),
    new_password: str = Form(...),
    request: Request = None,
    user: dict = Depends(check_auth),
) -> JSONResponse:
    if not is_downloaders_only():
        raise HTTPException(status_code=409, detail="Password change is managed by Navidrome in full mode.")
    uname = user["username"]
    if not authenticate_local_user(uname, old_password):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    try:
        upsert_local_user(uname, new_password, must_change=False)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    revoke_all_local_sessions(uname)
    ua = request.headers.get("user-agent") if request else ""
    new_tok, exp = create_local_session(uname, ua or "")
    log_msg("Local password changed", user=uname)
    return JSONResponse({"ok": True, "token": new_tok, "expires_at": exp})


@router.get("/api/admin/local-users")
def admin_get_local_users(_: dict = Depends(check_admin)) -> JSONResponse:
    if not is_downloaders_only():
        raise HTTPException(status_code=409, detail="Local users are used only in downloaders-only mode.")
    return JSONResponse({"users": list_local_users()})


@router.post("/api/admin/local-users")
def admin_upsert_local_user(
    username: str = Form(...),
    password: str = Form(""),
    is_admin: str = Form("0"),
    _: dict = Depends(check_admin),
) -> JSONResponse:
    if not is_downloaders_only():
        raise HTTPException(status_code=409, detail="Local users are used only in downloaders-only mode.")
    try:
        upsert_local_user(
            username.strip(),
            password if password != "" else None,
            is_admin=is_admin in ("1", "true", "on"),
            must_change=False,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    log_msg(f"Admin updated local user '{username.strip()}'")
    return JSONResponse({"ok": True})


@router.delete("/api/admin/local-users/{target_username}")
def admin_delete_local_user(target_username: str, admin: dict = Depends(check_admin)) -> JSONResponse:
    if not is_downloaders_only():
        raise HTTPException(status_code=409, detail="Local users are used only in downloaders-only mode.")
    target = target_username.strip()
    if target == admin["username"]:
        raise HTTPException(status_code=400, detail="Cannot delete your own active admin account.")
    if not delete_local_user(target):
        raise HTTPException(status_code=404, detail="Local user not found.")
    log_msg(f"Admin deleted local user '{target}'")
    return JSONResponse({"ok": True})


@router.post("/api/settings/lang")
def set_ui_language(lang: str = Form(...), user: dict = Depends(check_auth)) -> JSONResponse:
    raw = lang.strip().lower()
    if raw not in SUPPORTED_LANGS:
        raise HTTPException(status_code=400, detail="Unsupported language")
    uname = user["username"]
    update_user_profile(uname, ui_lang=raw)
    if user["is_admin"]:
        set_setting("ui_lang", raw)
        with contextlib.suppress(OSError):
            _update_env_keys({"UI_LANG": raw})
    with lang_context(raw):
        log_msg(tr("lang_updated", code=raw), user=uname)
    return JSONResponse({"ok": True, "lang": raw})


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
    standalone = is_downloaders_only()
    subsonic_ok = None if standalone else _ping_subsonic(uname, u.get("nd_token") or "", u.get("nd_salt") or "")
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
        p_item = {
            "name": p.name,
            "display_name": p.display_name,
            "repo_url": p.repo_url,
            "auth_help": p.auth_help,
            "available": p.is_available(),
            "authenticated": bool(st.get("authenticated", False)),
            "expired": bool(st.get("expired", False)),
            "detail": st.get("detail", ""),
        }
        if p.name == "gamdl":
            from discovery_modules.providers.gamdl import get_user_gamdl_storefront
            p_item["storefront"] = get_user_gamdl_storefront(uname)
        providers_info.append(p_item)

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

    nd_pub = ""
    if not standalone:
        nd_url = _navidrome_url()
        site_url = env_str("SITE_URL", "")
        nd_pub = env_str("NAVIDROME_PUBLIC_URL", "")
        if not nd_pub and site_url and site_url.rstrip("/") != "https://example.com":
            nd_pub = site_url.rstrip("/")
        if not nd_pub and not any(x in nd_url for x in ("127.0.0.1", "localhost", "::1")):
            nd_pub = nd_url
    nc_pub = detect_nextcloud_public_url(storage) if nc_enabled else ""

    safe_storage = {
        "dirs_confirmed": bool(storage.get("dirs_confirmed")),
        "nextcloud_enabled": bool(storage.get("nextcloud_enabled")),
        "nc_occ_profile": storage.get("nc_occ_profile") or "",
    }
    if user["is_admin"]:
        safe_storage = dict(storage)
        safe_storage.pop("nc_occ_cmd", None)

    occ_profile_names = sorted(get_trusted_occ_profiles().keys())
    return JSONResponse({
        "app_mode": get_app_mode(),
        "app_version": get_app_version_info(),
        "nextcloud_enabled": nc_enabled,
        "navidrome_public_url": nd_pub,
        "nextcloud_public_url": nc_pub,
        "occ_profile_names": occ_profile_names,
        "default_lang": default_lang,
        "subsonic_ok": subsonic_ok,
        "nd_user": uname,
        "is_admin": user["is_admin"],
        "debug_logging": is_debug_enabled(),
        "providers": providers_info,
        "suggested_libraries": discover_navidrome_libraries() if (user["is_admin"] and not standalone) else [],
        "disk": disk,
        "playlist_state": get_playlist_state(uname),
        "playlist_params": None if standalone else resolve_effective_playlist_params(u),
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
            "storage": safe_storage,
        },
    })


@router.post("/api/navidrome/reauth")
def navidrome_reauth(username: str = Form(...), password: str = Form(...), user: dict = Depends(check_auth)) -> JSONResponse:
    require_full_mode()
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
    service_active: str | None = Form(None),
    user: dict = Depends(check_auth),
) -> JSONResponse:
    uname = user["username"]
    prio = [p.strip().lower() for p in provider_priority.split(",") if p.strip() in ("yadal", "yamdl", "gamdl")]
    if not prio:
        prio = ["yadal", "yamdl", "gamdl"]
    kwargs: dict = {
        "lb_user": lb_user,
        "provider_priority": prio,
        "weekly_playlists_enabled": weekly_playlists_enabled in ("1", "true", "on"),
    }
    prev_u = get_user(uname) or {}
    if lb_token.strip():
        kwargs["lb_token"] = lb_token.strip()
    update_user_profile(uname, **kwargs)
    if not is_downloaders_only() and lb_user.strip() and not prev_u.get("lb_user") and prev_u.get("service_active"):
        _request_mb_prefetch_for_user(uname)

    if service_active is not None and not is_downloaders_only():
        want_active = service_active in ("1", "true", "on")
        ok, msg = _set_user_service_state(uname, want_active, is_admin_actor=user["is_admin"])
        if not ok:
            raise HTTPException(status_code=400, detail=msg)

    log_msg("User profile updated", user=uname)
    return JSONResponse({"ok": True})


@router.post("/api/user/playlist-settings")
def save_user_playlist_settings(
    total_tracks: int = Form(...),
    max_per_artist: int = Form(...),
    local_pct: int = Form(...),
    user: dict = Depends(check_auth),
) -> JSONResponse:
    require_full_mode()
    limits = get_global_playlist_limits()
    if total_tracks < 1 or total_tracks > limits["max_total"]:
        raise HTTPException(status_code=400, detail=f"Tracks per playlist must be 1..{limits['max_total']}")
    if max_per_artist < 0:
        raise HTTPException(status_code=400, detail="Max tracks per artist must be >= 0")
    if limits["max_per_artist"] > 0 and (max_per_artist == 0 or max_per_artist > limits["max_per_artist"]):
        raise HTTPException(status_code=400, detail=f"Max tracks per artist must be 1..{limits['max_per_artist']}")
    if local_pct < limits["min_local_pct"] or local_pct > 100:
        raise HTTPException(
            status_code=400,
            detail=f"Own library share must be {limits['min_local_pct']}..100% (max recommendations: {limits['max_rec_pct']}%)",
        )
    uname = user["username"]
    update_user_profile(
        uname,
        pl_total_tracks=int(total_tracks),
        pl_max_per_artist=int(max_per_artist),
        pl_local_pct=int(local_pct),
    )
    log_msg(f"Updated playlist settings: total={total_tracks}, max_per_artist={max_per_artist}, own={local_pct}%", user=uname)
    return JSONResponse({"ok": True, "playlist_params": resolve_effective_playlist_params(get_user(uname))})


@router.post("/api/admin/playlist-limits")
def admin_save_playlist_limits(
    max_total: int = Form(...),
    max_per_artist: int = Form(...),
    max_rec_pct: int = Form(...),
    _: dict = Depends(check_admin),
) -> JSONResponse:
    require_full_mode()
    try:
        limits = set_global_playlist_limits(
            max_total=int(max_total),
            max_per_artist=int(max_per_artist),
            max_rec_pct=int(max_rec_pct),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    log_msg(
        f"Admin updated global playlist limits: max_total={limits['max_total']}, max_per_artist={limits['max_per_artist']}, max_rec_pct={limits['max_rec_pct']}%"
    )
    return JSONResponse({"ok": True, "playlist_limits": limits})


@router.post("/api/user/activate")
def activate_user_service(user: dict = Depends(check_auth)) -> JSONResponse:
    require_full_mode()
    ok, msg = _set_user_service_state(user["username"], True, is_admin_actor=False)
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    return JSONResponse({"ok": True, "message": msg})


@router.post("/api/user/deactivate")
def deactivate_user_service(user: dict = Depends(check_auth)) -> JSONResponse:
    require_full_mode()
    _, msg = _set_user_service_state(user["username"], False, is_admin_actor=user["is_admin"])
    return JSONResponse({"ok": True, "message": msg})


@router.get("/api/user/storage/progress")
def get_storage_progress(user: dict = Depends(check_auth)) -> JSONResponse:
    return JSONResponse(get_storage_progress_db(user["username"]))


@router.post("/api/user/storage/confirm")
def confirm_user_storage(
    music_root: str = Form(...),
    discovery_dir: str = Form(...),
    various_dir: str = Form(...),
    various_albums_dir: str = Form(...),
    nextcloud_enabled: str = Form("0"),
    nc_occ_profile: str = Form(""),
    nc_path_music: str = Form(""),
    nc_path_discovery: str = Form(""),
    nc_path_various: str = Form(""),
    nc_path_various_albums: str = Form(""),
    user: dict = Depends(check_admin),
) -> JSONResponse:
    uname = user["username"]
    prof_name = nc_occ_profile.strip()
    if prof_name and prof_name not in get_trusted_occ_profiles():
        raise HTTPException(status_code=400, detail=f"Unknown trusted OCC profile: {prof_name}")

    completed_steps: list[str] = []

    def on_progress(step: str, pct: int, detail: str) -> None:
        with _STORAGE_PROGRESS_LOCK:
            prev = str(get_storage_progress_db(uname).get("step") or "")
            if prev and prev != step and prev not in ("done", "error") and prev not in completed_steps:
                completed_steps.append(prev)
            st_flag = "done" if step == "done" else ("error" if step == "error" else "running")
            set_storage_progress_db(uname, {
                "status": st_flag,
                "step": step,
                "percent": pct,
                "detail": detail,
                "completed": list(completed_steps),
                "updated_at": time.time(),
            })

    on_progress("validating", 10, "Starting storage verification...")
    ok, msg = confirm_and_setup_user_storage(
        uname,
        music_root=music_root.strip(),
        discovery_dir=discovery_dir.strip(),
        various_dir=various_dir.strip(),
        various_albums_dir=various_albums_dir.strip(),
        nextcloud_enabled=nextcloud_enabled in ("1", "true", "on"),
        nc_occ_profile=prof_name,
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

def _check_search_rate_limit(username: str) -> None:
    now = time.monotonic()
    with _SEARCH_RATE_LOCK:
        _prune_rate_map(_SEARCH_USER_HITS, now, 60.0)
        dq = _SEARCH_USER_HITS.setdefault(username, collections.deque())
        while dq and now - dq[0] > 60.0:
            dq.popleft()
        if len(dq) >= 30:
            raise HTTPException(status_code=429, detail="Too many search requests. Please wait a moment.")
        dq.append(now)


@router.get("/api/providers/{provider}/search")
def provider_search(
    provider: str,
    q: str = "",
    type: str = "track",
    limit: int = 20,
    storefront: str = "",
    user: dict = Depends(check_auth),
) -> JSONResponse:
    pname = (provider or "").strip().lower()
    if pname not in ("yadal", "yamdl", "gamdl"):
        raise HTTPException(status_code=400, detail="Unknown provider")
    q_clean = (q or "").strip()
    if len(q_clean) < 2 or len(q_clean) > 200:
        raise HTTPException(status_code=400, detail="Search query must be 2..200 characters")
    stype = (type or "track").strip().lower()
    if stype not in ("track", "album"):
        raise HTTPException(status_code=400, detail="Search type must be 'track' or 'album'")
    lim = max(1, min(int(limit), 50))
    _check_search_rate_limit(user["username"])

    prov = get_provider(pname)
    if not prov:
        raise HTTPException(status_code=404, detail="Provider not found")
    try:
        if pname == "gamdl":
            raw_results = prov.search(q_clean, user["username"], search_type=stype, limit=lim, storefront=storefront.strip())
        else:
            raw_results = prov.search(q_clean, user["username"], search_type=stype, limit=lim)
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail=str(exc))
    except Exception as exc:
        log_msg(f"Search failed ({pname}): {exc}", level="WARN", user=user["username"])
        raise HTTPException(status_code=502, detail=f"{pname} search failed")

    allowed_hosts = _ALLOWED_SEARCH_HOSTS[pname]
    safe_results: list[dict] = []
    for item in raw_results:
        url = str(item.get("url") or "").strip()
        sp = urlsplit(url)
        if sp.scheme != "https" or (sp.hostname or "").lower() not in allowed_hosts:
            continue
        safe_results.append({
            "provider": pname,
            "kind": stype,
            "artist": str(item.get("artist") or "")[:200],
            "album": str(item.get("album") or "")[:200],
            "title": str(item.get("title") or "")[:200],
            "year": str(item.get("year") or "")[:4],
            "url": url,
        })
    return JSONResponse({
        "ok": True,
        "provider": pname,
        "type": stype,
        "query": q_clean,
        "results": safe_results,
    })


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


def _resolve_public_base_url(request: Request) -> str:
    site = env_str("SITE_URL", "").rstrip("/")
    prefix = (request.headers.get("x-forwarded-prefix") or "").strip().rstrip("/")
    if prefix and not _PREFIX_RE.fullmatch(prefix):
        prefix = ""
    if site and site != "https://example.com":
        return f"{site}{prefix}" if prefix and not site.endswith(prefix) else site
    proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "https").split(",")[0].strip().lower()
    if proto not in ("http", "https"):
        proto = "https"
    host = (request.headers.get("host") or request.url.netloc).strip()
    if not re.fullmatch(r"[A-Za-z0-9._:\[\]-]+", host):
        host = request.url.netloc
    return f"{proto}://{host}{prefix}"


@router.post("/api/providers/gamdl/auth/session/start")
def gamdl_api_auth_start(
    email: str = Form(""),
    password: str = Form(""),
    reset_device: str = Form("0"),
    user: dict = Depends(check_auth),
) -> JSONResponse:
    return JSONResponse(
        gamdl_mod.start_api_auth(
            user["username"],
            email=email,
            password=password,
            reset_device=reset_device in ("1", "true", "on"),
        )
    )


@router.post("/api/providers/gamdl/auth/session/submit")
def gamdl_api_auth_submit(
    email: str = Form(""),
    password: str = Form(""),
    code: str = Form(""),
    user: dict = Depends(check_auth),
) -> JSONResponse:
    return JSONResponse(
        gamdl_mod.submit_api_auth(user["username"], email=email, password=password, code=code)
    )


@router.post("/api/providers/gamdl/auth/session/cancel")
def gamdl_api_auth_cancel(user: dict = Depends(check_auth)) -> JSONResponse:
    return JSONResponse(gamdl_mod.cancel_api_auth(user["username"]))


@router.get("/api/providers/gamdl/auth/session/status")
def gamdl_api_auth_status(user: dict = Depends(check_auth)) -> JSONResponse:
    return JSONResponse(gamdl_mod.get_api_auth_status(user["username"]))


@router.post("/api/providers/gamdl/auth/pair/start")
def gamdl_pair_start(request: Request, user: dict = Depends(check_auth)) -> JSONResponse:
    import_url = f"{_resolve_public_base_url(request)}/api/providers/gamdl/auth/import"
    return JSONResponse(gamdl_mod.create_pairing_token(user["username"], import_url))


@router.post("/api/providers/gamdl/auth/import")
async def gamdl_auth_import(request: Request, file: UploadFile = File(...)) -> JSONResponse:
    pair_tok = (request.headers.get("x-pairing-token") or "").strip()
    if pair_tok:
        _check_pairing_rate_limit(_client_ip(request))
        target_user = gamdl_mod.consume_pairing_token(pair_tok)
        if not target_user:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired pairing token")
    else:
        auth_info = check_auth(request)
        target_user = auth_info["username"]

    raw = await file.read(gamdl_mod.MAX_AUTH_STATE_BYTES + 1)
    if len(raw) > gamdl_mod.MAX_AUTH_STATE_BYTES:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="apple-auth.json exceeds 16 MB limit")
    res = gamdl_mod.import_auth_snapshot(target_user, raw)
    if not res.get("ok"):
        return JSONResponse(res, status_code=400)
    return JSONResponse(res)


@router.post("/api/providers/gamdl/auth/verify")
def gamdl_auth_verify(user: dict = Depends(check_auth)) -> JSONResponse:
    res = gamdl_mod.verify_auth_snapshot(user["username"])
    return JSONResponse(res, status_code=200 if res.get("ok") else 400)


# --- ListenBrainz Warm-Up (isolated background thread) ---

@router.post("/api/lb/warmup/start")
def lb_warmup_start(
    text: str = Form(""),
    source: str = Form("text"),
    user: dict = Depends(check_auth),
) -> JSONResponse:
    require_full_mode()
    items = parse_text_tracks(text)
    if not items:
        raise HTTPException(status_code=400, detail="No valid 'Artist - Title' lines found.")
    try:
        job = enqueue_warmup_job(user["username"], source.strip() or "text", items)
    except PermissionError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return JSONResponse({"ok": True, "job": job})


@router.post("/api/lb/warmup/upload")
async def lb_warmup_upload(
    file: UploadFile = File(...),
    user: dict = Depends(check_auth),
) -> JSONResponse:
    require_full_mode()
    raw = await file.read(LB_WARMUP_MAX_BYTES + 1)
    if len(raw) > LB_WARMUP_MAX_BYTES:
        raise HTTPException(status_code=413, detail="Playlist file exceeds 5 MB limit.")
    try:
        items = parse_playlist_bytes(file.filename or "playlist.txt", raw)
        job = enqueue_warmup_job(user["username"], "file", items)
    except PermissionError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return JSONResponse({"ok": True, "job": job})


@router.get("/api/lb/warmup/favorites/{source}")
def lb_warmup_preview_favorites(source: str, user: dict = Depends(check_auth)) -> JSONResponse:
    require_full_mode()
    try:
        items = fetch_lb_favorites(source, user["username"])
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail=str(exc))
    except NotImplementedError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        log_msg(f"LB warm-up favorites fetch failed ({source}): {exc}", level="WARN", user=user["username"])
        raise HTTPException(status_code=502, detail=f"Failed to fetch favorites from {source}")
    return JSONResponse({"ok": True, "source": source, "count": len(items), "items": items[:500]})


@router.post("/api/lb/warmup/favorites/{source}/start")
def lb_warmup_start_favorites(source: str, user: dict = Depends(check_auth)) -> JSONResponse:
    require_full_mode()
    try:
        items = fetch_lb_favorites(source, user["username"])
        job = enqueue_warmup_job(user["username"], f"fav:{source}", items)
    except PermissionError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except NotImplementedError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return JSONResponse({"ok": True, "job": job})


@router.get("/api/lb/warmup/jobs")
def lb_warmup_jobs(all: int = 0, user: dict = Depends(check_auth)) -> JSONResponse:
    require_full_mode()
    uname = None if (all == 1 and user["is_admin"]) else user["username"]
    return JSONResponse({"jobs": list_warmup_jobs(username=uname, limit=20)})


@router.post("/api/lb/warmup/jobs/{job_id}/cancel")
def lb_warmup_cancel(job_id: str, user: dict = Depends(check_auth)) -> JSONResponse:
    require_full_mode()
    try:
        ok = cancel_warmup_job(job_id, user["username"], is_admin=bool(user["is_admin"]))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    if not ok:
        raise HTTPException(status_code=404, detail="Warm-up job not found or already finished")
    return JSONResponse({"ok": True})


# --- Logs & Queue ---

@router.get("/api/logs")
def get_logs(lines: int = 200, mine: int = 0, level: str = "ALL", user: dict = Depends(check_auth)) -> JSONResponse:
    n = max(1, min(lines, 1000))
    uname_filter = user["username"] if (mine == 1 or not user["is_admin"]) else ""
    text, truncated_scan = read_log_tail(
        LOG_FILE,
        n,
        username_filter=uname_filter,
        level_filter=level.upper(),
        include_raw_dl=bool(user["is_admin"]),
    )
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
        "truncated_scan": truncated_scan,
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
    require_full_mode()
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


@router.get("/api/jobs")
def unified_jobs_list(all: int = 0, limit: int = 30, user: dict = Depends(check_auth)) -> JSONResponse:
    cleanup_expired_zip_jobs(ZIP_ROOT)
    lim = max(1, min(int(limit), 100))
    show_all = (all == 1 and bool(user.get("is_admin")))
    uname = user["username"]
    now = time.time()

    conn = get_conn()
    try:
        q_rows = conn.execute(
            "SELECT job_id FROM jobs_queue WHERE status='queued' ORDER BY created_at ASC"
        ).fetchall()
        queue_pos_map = {str(r["job_id"]): idx + 1 for idx, r in enumerate(q_rows)}
        queue_total = len(q_rows)
    finally:
        conn.close()

    rows = list_jobs(username=None if show_all else uname, limit=lim)
    out: list[dict] = []
    for r in rows:
        st = str(r.get("status") or "")
        payload = json.loads(r.get("payload_json") or "{}")
        res = json.loads(r.get("result_json") or "{}")
        jtype = str(r.get("job_type") or "")
        created_at = float(r.get("created_at") or 0.0)
        finished_at = float(r.get("finished_at") or 0.0)
        is_active = st in ("queued", "running", "ready", "downloading", "done_scan_failed")
        is_recent = (now - (finished_at or created_at)) < (900 if payload.get("target") == "zip" else 1800)
        if not (is_active or is_recent):
            continue

        jid = str(r["job_id"])
        pct = float(r.get("progress_pct") or 0.0)
        if st in ("done", "ready", "downloaded", "done_scan_failed"):
            pct = 100.0
        can_ticket = st in ("ready", "downloading") and (str(r.get("username")) == uname or bool(user.get("is_admin")))
        out.append({
            "job_id": jid,
            "username": str(r.get("username") or ""),
            "job_type": jtype,
            "provider": str(payload.get("provider") or ""),
            "target": str(payload.get("target") or payload.get("scope") or ""),
            "status": st,
            "progress_pct": round(max(0.0, min(100.0, pct)), 1),
            "progress_stage": str(r.get("progress_stage") or st),
            "progress_detail": str(r.get("progress_detail") or ""),
            "queue_pos": queue_pos_map.get(jid, 0),
            "queue_total": queue_total,
            "zip_filename": res.get("zip_filename"),
            "download_ticket": res.get("ticket") if can_ticket else None,
            "error": str(r.get("error") or ""),
            "scan_failed": bool(res.get("scan_failed")),
            "scope": str(res.get("scope") or payload.get("scope") or ""),
            "can_cancel": st == "queued",
            "created_at": created_at,
            "started_at": float(r.get("started_at") or 0.0),
            "finished_at": finished_at,
        })

    if not is_downloaders_only():
        for wj in list_warmup_jobs(username=None if show_all else uname, limit=10):
            w_active = wj["status"] in ("queued", "running")
            w_recent = (now - (wj.get("finished_at") or wj.get("created_at") or 0.0)) < 1800
            if not (w_active or w_recent):
                continue
            wj["queue_pos"] = 0
            wj["queue_total"] = 0
            wj["target"] = wj.get("source") or ""
            wj["provider"] = "listenbrainz"
            wj["can_cancel"] = wj["status"] in ("queued", "running")
            out.append(wj)

    out.sort(key=lambda x: float(x.get("created_at") or 0.0), reverse=True)
    return JSONResponse({"jobs": out[:lim], "queue_len": queue_total})


@router.post("/api/jobs/{job_id}/cancel")
def cancel_any_job(job_id: str, user: dict = Depends(check_auth)) -> JSONResponse:
    jid = (job_id or "").strip()
    if jid.startswith("lbw_"):
        if is_downloaders_only():
            raise HTTPException(status_code=409, detail=tr("standalone_disabled"))
        try:
            ok = cancel_warmup_job(jid, user["username"], is_admin=bool(user["is_admin"]))
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc))
        if not ok:
            raise HTTPException(status_code=404, detail="Warm-up job not found or already finished")
        return JSONResponse({"ok": True})

    if not _JOB_ID_RE.match(jid):
        raise HTTPException(status_code=400, detail="Invalid job_id")
    with db_tx() as conn:
        row = conn.execute("SELECT username, status FROM jobs_queue WHERE job_id=?", (jid,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Job not found")
        if str(row["username"]) != user["username"] and not user["is_admin"]:
            raise HTTPException(status_code=403, detail="Cannot cancel another user's job")
        st = str(row["status"])
        if st == "running":
            raise HTTPException(status_code=409, detail="Running main-queue job cannot be cancelled mid-operation")
        if st != "queued":
            raise HTTPException(status_code=409, detail=f"Job is already '{st}'")
        conn.execute(
            "UPDATE jobs_queue SET status='cancelled', progress_stage='cancelled', finished_at=? WHERE job_id=?",
            (time.time(), jid),
        )
    return JSONResponse({"ok": True})


@router.get("/api/tidal/jobs")
def tidal_jobs_list(user: dict = Depends(check_auth)) -> JSONResponse:
    cleanup_expired_zip_jobs(ZIP_ROOT)
    rows = list_jobs(username=user["username"], limit=20)
    out = []
    for r in rows:
        if r.get("job_type") != "provider_download":
            continue
        payload = json.loads(r.get("payload_json") or "{}")
        res = json.loads(r.get("result_json") or "{}")
        st = r["status"]
        if st in ("queued", "running", "ready", "downloading", "done_scan_failed") or (
            payload.get("target") == "zip" and (time.time() - float(r.get("created_at") or 0.0)) < 900
        ):
            out.append({
                "job_id": r["job_id"],
                "target": payload.get("target", ""),
                "provider": payload.get("provider", ""),
                "status": st,
                "zip_filename": res.get("zip_filename"),
                "download_ticket": res.get("ticket") if st in ("ready", "downloading") else None,
                "error": r.get("error") or "",
                "scan_failed": bool(res.get("scan_failed")),
                "scope": res.get("scope") or "",
            })
    return JSONResponse({"jobs": out})


def _safe_rmtree_job_dir(jdir_str: str) -> None:
    if not jdir_str:
        return
    jdir = Path(jdir_str)
    if is_path_inside(jdir, ZIP_ROOT) and jdir.resolve() != ZIP_ROOT.resolve():
        shutil.rmtree(jdir, ignore_errors=True)
    else:
        log_msg(f"Rejected unsafe job_dir cleanup outside ZIP_ROOT: {jdir_str}", level="WARN")


@router.get("/api/tidal/status/{job_id}")
def tidal_status(job_id: str, user: dict = Depends(check_auth)) -> JSONResponse:
    if not _JOB_ID_RE.match(job_id):
        raise HTTPException(status_code=400, detail="Invalid job_id")
    cleanup_expired_zip_jobs(ZIP_ROOT)
    job = get_job(job_id)
    if not job or (job["username"] != user["username"] and not user["is_admin"]):
        raise HTTPException(status_code=404, detail="Job not found")
    res = json.loads(job.get("result_json") or "{}")
    st = job["status"]
    if st in ("ready", "downloading"):
        zp = res.get("zip_path")
        exp = float(res.get("ticket_exp") or 0.0)
        if not zp or not Path(zp).is_file() or (exp and time.time() > exp):
            _safe_rmtree_job_dir(str(res.get("job_dir") or ""))
            finish_job(job_id, "expired", result={"status": "expired"}, error="ZIP expired")
            st = "expired"
    return JSONResponse({
        "status": st,
        "zip_filename": res.get("zip_filename"),
        "download_ticket": res.get("ticket") if st in ("ready", "downloading") else None,
        "error": job.get("error") or "",
        "scan_failed": bool(res.get("scan_failed")),
        "scope": res.get("scope") or "",
    })


def _mark_zip_grace_ttl(job_id: str) -> None:
    """Keeps ZIP valid briefly after streaming starts so dropped downloads can retry within 120s."""
    with db_tx() as conn:
        row = conn.execute("SELECT result_json FROM jobs_queue WHERE job_id=?", (job_id,)).fetchone()
        if not row:
            return
        res = json.loads(row["result_json"] or "{}")
        orig_exp = float(res.get("ticket_exp") or (time.time() + 120))
        res["ticket_exp"] = min(orig_exp, time.time() + 120)
        conn.execute(
            "UPDATE jobs_queue SET result_json=?, finished_at=? WHERE job_id=?",
            (json.dumps(res, ensure_ascii=False), time.time(), job_id),
        )


@router.get("/api/tidal/zip/{job_id}")
def tidal_zip(job_id: str, ticket: str = ""):
    if not _JOB_ID_RE.match(job_id):
        raise HTTPException(status_code=400, detail="Invalid job_id")
    cleanup_expired_zip_jobs(ZIP_ROOT)
    with db_tx() as conn:
        row = conn.execute("SELECT * FROM jobs_queue WHERE job_id=?", (job_id,)).fetchone()
        if not row or row["status"] not in ("ready", "downloading"):
            raise HTTPException(status_code=404, detail="ZIP is not ready or expired")
        res = json.loads(row["result_json"] or "{}")
        expected = res.get("ticket") or ""
        exp = float(res.get("ticket_exp") or 0.0)
        if not ticket or not expected or not secrets.compare_digest(ticket, expected) or time.time() > exp:
            if exp and time.time() > exp:
                _safe_rmtree_job_dir(str(res.get("job_dir") or ""))
                conn.execute("UPDATE jobs_queue SET status='expired', finished_at=? WHERE job_id=?", (time.time(), job_id))
            raise HTTPException(status_code=401, detail="Invalid or expired download ticket")
        zip_path = Path(res["zip_path"])
        if not zip_path.is_file() or not is_path_inside(zip_path, ZIP_ROOT):
            conn.execute("UPDATE jobs_queue SET status='expired', finished_at=? WHERE job_id=?", (time.time(), job_id))
            raise HTTPException(status_code=404, detail="ZIP file missing")
        conn.execute("UPDATE jobs_queue SET status='downloading' WHERE job_id=?", (job_id,))

    zip_filename = res.get("zip_filename") or zip_path.name
    ascii_fallback = re.sub(r"[^\x20-\x7E]+", "_", zip_filename)
    return FileResponse(
        path=str(zip_path),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{ascii_fallback}"; filename*=UTF-8\'\'{quote(zip_filename)}'},
        background=BackgroundTask(_mark_zip_grace_ttl, job_id),
    )


# --- Admin & Debug ---

def _sync_navidrome_users_into_db(nd_token: str) -> None:
    if not nd_token:
        return
    code, items = _nd_api_json("/api/user", nd_token, timeout=5)
    if code == 200 and isinstance(items, list):
        for it in items:
            un = str(it.get("userName") or "").strip()
            if un:
                ensure_user(un, is_admin=bool(it.get("isAdmin")))


@router.get("/api/admin/overview")
def admin_overview(admin: dict = Depends(check_admin)) -> JSONResponse:
    if not is_downloaders_only():
        _sync_navidrome_users_into_db(admin.get("nd_token") or "")

    users_list = []
    for u in list_users():
        st = get_user_storage(u["username"])
        st.pop("nc_occ_cmd", None)
        users_list.append({
            "username": u["username"],
            "is_admin": bool(u["is_admin"]),
            "sso_enabled": bool(u["sso_enabled"]),
            "service_active": bool(u["service_active"]),
            "quota_gb": float(u["quota_gb"]) if u.get("quota_gb") is not None else 5.0,
            "last_run_at": float(u["last_run_at"]),
            "last_run_status": u["last_run_status"],
            "playlist_params": resolve_effective_playlist_params(u),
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
        "app_mode": get_app_mode(),
        "mb_prefetch": _get_prefetch_status(),
        "playlist_limits": get_global_playlist_limits(),
        "users": users_list,
        "jobs": list_jobs(limit=25),
        "disk": disk,
        "mb_cache_count": count_mb_cache(),
        "debug_logging": is_debug_enabled(),
        "global_nextcloud": {
            "enabled": glob_nc_en,
            "occ_cmd": glob_occ_cmd,
            "profiles": get_trusted_occ_profiles(),
        },
    })


@router.post("/api/admin/prefetch")
def admin_save_prefetch(
    interval_hours: float = Form(...),
    _: dict = Depends(check_admin),
) -> JSONResponse:
    require_full_mode()
    if not math.isfinite(interval_hours) or interval_hours < 1.0 or interval_hours > 168.0:
        raise HTTPException(status_code=400, detail="interval_hours must be between 1 and 168")
    val_str = str(int(interval_hours)) if interval_hours.is_integer() else f"{interval_hours:.1f}"
    set_setting("mb_prefetch_interval_hours", val_str)
    with contextlib.suppress(OSError):
        _update_env_keys({"MB_PREFETCH_INTERVAL_HOURS": val_str})
    log_msg(f"Admin updated MusicBrainz prefetch interval to {val_str}h")
    return JSONResponse({"ok": True, "mb_prefetch": _get_prefetch_status()})


@router.post("/api/admin/prefetch/run")
def admin_run_prefetch_now(_: dict = Depends(check_admin)) -> JSONResponse:
    require_full_mode()
    lock_info = get_lock_info(LOCK_FILE)
    if lock_info.get("held"):
        raise HTTPException(
            status_code=409,
            detail=f"Lock is busy ({lock_info.get('holder') or 'another job'}). Try again shortly.",
        )
    now = time.time()
    try:
        last_force = float(get_setting("mb_prefetch_force_ts", "0") or 0.0)
    except ValueError:
        last_force = 0.0
    if last_force > 0 and (now - last_force) < 30.0:
        raise HTTPException(status_code=429, detail="Please wait 30 seconds before forcing prefetch again.")
    set_setting("mb_prefetch_force_ts", str(now))
    set_setting("mb_prefetch_last_status", "running")
    venv_py = SCRIPT_DIR / "venv" / "bin" / "python"
    py_bin = str(venv_py) if venv_py.is_file() else os.sys.executable
    try:
        subprocess.Popen(
            [py_bin, "-u", str(SCRIPT_DIR / "mb_prefetch.py"), "--force"],
            cwd=str(SCRIPT_DIR),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"Failed to start mb_prefetch.py: {exc}")
    log_msg("Admin triggered manual MusicBrainz prefetch (--force)")
    return JSONResponse({"ok": True, "mb_prefetch": _get_prefetch_status()})


@router.post("/api/admin/nextcloud/global")
def admin_save_global_nextcloud(
    enabled: str = Form("0"),
    occ_cmd: str = Form(""),
    profiles_json: str = Form("{}"),
    _: dict = Depends(check_admin),
) -> JSONResponse:
    en_val = "1" if enabled in ("1", "true", "on") else "0"
    cmd_val = occ_cmd.strip()
    try:
        raw_profs = json.loads(profiles_json or "{}")
        if not isinstance(raw_profs, dict):
            raise ValueError("profiles_json must be a JSON object")
        clean_profs = {
            str(k).strip(): str(v).strip()
            for k, v in raw_profs.items()
            if str(k).strip() and str(v).strip()
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid OCC profiles JSON: {exc}")

    ok_cmd, cmd_err = validate_occ_command(cmd_val)
    if not ok_cmd:
        raise HTTPException(status_code=400, detail=cmd_err)
    for prof_name, prof_cmd in clean_profs.items():
        ok_p, p_err = validate_occ_command(prof_cmd)
        if not ok_p:
            raise HTTPException(status_code=400, detail=f"OCC profile '{prof_name}': {p_err}")

    set_setting("global_nc_enabled", en_val)
    set_setting("global_nc_occ_cmd", cmd_val)
    set_setting("nc_occ_profiles", json.dumps(clean_profs, ensure_ascii=False))
    invalidate_nc_url_cache()
    with contextlib.suppress(OSError):
        _update_env_keys({"NEXTCLOUD_ENABLED": en_val, "NEXTCLOUD_OCC_CMD": cmd_val})
    log_msg(f"Admin updated global Nextcloud OCC (enabled={en_val}, profiles={len(clean_profs)})")
    return JSONResponse({"ok": True, "enabled": en_val == "1", "occ_cmd": cmd_val, "profiles": clean_profs})


@router.post("/api/admin/user")
def admin_update_user(
    username: str = Form(...),
    sso_enabled: str | None = Form(None),
    service_active: str | None = Form(None),
    quota_gb: float | None = Form(None),
    pl_total_tracks: str | None = Form(None),
    pl_max_per_artist: str | None = Form(None),
    pl_local_pct: str | None = Form(None),
    music_root: str | None = Form(None),
    discovery_dir: str | None = Form(None),
    various_dir: str | None = Form(None),
    various_albums_dir: str | None = Form(None),
    nextcloud_enabled: str | None = Form(None),
    nc_occ_profile: str | None = Form(None),
    nc_path_music: str | None = Form(None),
    nc_path_discovery: str | None = Form(None),
    nc_path_various: str | None = Form(None),
    nc_path_various_albums: str | None = Form(None),
    _: dict = Depends(check_admin),
) -> JSONResponse:
    target = username.strip()
    if not target:
        raise HTTPException(status_code=400, detail="Username required")
    if quota_gb is not None and quota_gb < 0:
        raise HTTPException(status_code=400, detail="quota_gb must be >= 0")
    for nc_val in (nc_path_music, nc_path_discovery, nc_path_various, nc_path_various_albums):
        if nc_val is not None:
            ok_np, np_err = validate_nc_path(nc_val.strip())
            if not ok_np:
                raise HTTPException(status_code=400, detail=np_err)

    trusted_profiles = get_trusted_occ_profiles()
    if nc_occ_profile is not None and nc_occ_profile.strip() and nc_occ_profile.strip() not in trusted_profiles:
        raise HTTPException(status_code=400, detail=f"Unknown trusted OCC profile: {nc_occ_profile.strip()}")

    cur_st = get_user_storage(target)
    path_fields_given = any(x is not None and x.strip() != "" for x in (music_root, discovery_dir, various_dir, various_albums_dir))
    nc_fields_given = any(x is not None for x in (nextcloud_enabled, nc_occ_profile, nc_path_music, nc_path_discovery, nc_path_various, nc_path_various_albums))

    validated_storage: dict | None = None
    if path_fields_given:
        mr = (music_root if music_root is not None else cur_st.get("music_root", "")).strip()
        dd = (discovery_dir if discovery_dir is not None else cur_st.get("discovery_dir", "")).strip()
        vd = (various_dir if various_dir is not None else cur_st.get("various_dir", "")).strip()
        vad = (various_albums_dir if various_albums_dir is not None else cur_st.get("various_albums_dir", "")).strip()
        nc_en = (nextcloud_enabled in ("1", "true", "on")) if nextcloud_enabled is not None else bool(cur_st.get("nextcloud_enabled"))
        nc_prof = (nc_occ_profile if nc_occ_profile is not None else cur_st.get("nc_occ_profile", "")).strip()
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
            nc_occ_profile=nc_prof,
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
            "nc_occ_profile": nc_prof,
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
    if pl_total_tracks is not None and pl_total_tracks.strip() != "":
        try:
            v_tot = int(pl_total_tracks.strip())
        except ValueError:
            raise HTTPException(status_code=400, detail="pl_total_tracks must be an integer")
        if v_tot < 1:
            raise HTTPException(status_code=400, detail="pl_total_tracks must be >= 1")
        prof_kwargs["pl_total_tracks"] = v_tot
    if pl_max_per_artist is not None and pl_max_per_artist.strip() != "":
        try:
            v_art = int(pl_max_per_artist.strip())
        except ValueError:
            raise HTTPException(status_code=400, detail="pl_max_per_artist must be an integer")
        if v_art < 0:
            raise HTTPException(status_code=400, detail="pl_max_per_artist must be >= 0")
        prof_kwargs["pl_max_per_artist"] = v_art
    if pl_local_pct is not None and pl_local_pct.strip() != "":
        try:
            v_loc = int(pl_local_pct.strip())
        except ValueError:
            raise HTTPException(status_code=400, detail="pl_local_pct must be an integer")
        if v_loc < 0 or v_loc > 100:
            raise HTTPException(status_code=400, detail="pl_local_pct must be 0..100")
        prof_kwargs["pl_local_pct"] = v_loc

    prev_target = get_user(target) or {}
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
                ("nc_occ_profile", nc_occ_profile),
                ("nc_path_music", nc_path_music),
                ("nc_path_discovery", nc_path_discovery),
                ("nc_path_various", nc_path_various),
                ("nc_path_various_albums", nc_path_various_albums),
            ):
                if val is not None:
                    nc_updates[key] = val.strip()
            if nc_updates:
                upsert_user_storage(target, conn=conn, **nc_updates)

    if nc_fields_given or validated_storage is not None:
        invalidate_nc_url_cache()
    if not is_downloaders_only() and prof_kwargs.get("service_active") is True and not prev_target.get("service_active"):
        _request_mb_prefetch_for_user(target)
    log_msg(f"Admin updated user config for '{target}'")
    return JSONResponse({"ok": True})


@router.post("/api/debug/toggle")
def toggle_debug(enabled: str = Form(...), _: dict = Depends(check_admin)) -> JSONResponse:
    val = "1" if enabled in ("1", "true", "on") else "0"
    set_setting("debug_logging", val)
    log_msg(f"Debug logging {'enabled' if val == '1' else 'disabled'} by admin")
    return JSONResponse({"ok": True, "debug_logging": val == "1"})


@router.get("/api/debug/diagnostics")
def debug_diagnostics(admin: dict = Depends(check_admin)) -> JSONResponse:
    adm_st = get_user_storage(admin["username"])
    nc_diag_url = detect_nextcloud_public_url(adm_st, force_refresh=True) if adm_st.get("nextcloud_enabled") else "(disabled)"
    lines = [
        f"=== Daily Discovery Diagnostics ({time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime())}) ===",
        f"App version: {get_app_version_info()}",
        f"App mode: {get_app_mode()}",
        f"Python: {os.sys.version.split()[0]}",
        f"Debug logging: {is_debug_enabled()}",
        f"MB cache entries: {count_mb_cache()}",
        f"MB prefetch: {_get_prefetch_status()}",
        f"Lock state: {get_lock_info(LOCK_FILE)}",
        f"Worker state: {get_worker_status()}",
        f"Nextcloud public URL (admin): {nc_diag_url or '(not detected)'}",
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
    prefix = (request.headers.get("x-forwarded-prefix") or "").strip().rstrip("/")
    if prefix and _PREFIX_RE.fullmatch(prefix):
        request.scope["root_path"] = prefix
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    return response