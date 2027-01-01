#!/usr/bin/env python3
import base64
import collections
import contextlib
import errno
import fcntl
import hashlib
import ipaddress
import json
import math
import os
import re
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from urllib.parse import quote, urlsplit

from fastapi import APIRouter, Depends, FastAPI, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from discovery_modules.config import LOCK_FILE, LOG_FILE, LOGS_DIR, SCRIPT_DIR, STATE_DIR, env_bool, env_float, env_str
from discovery_modules.db import (
    admin_bind_user_nd_identity,
    cancel_user_background_jobs,
    cleanup_expired_zip_jobs,
    create_web_session,
    count_apple_isrc_cache,
    count_job_files,
    count_job_files_bulk,
    count_mb_cache,
    delete_job_files_detailed,
    db_tx,
    enqueue_job_with_limits,
    ensure_user,
    finish_job,
    get_conn,
    get_global_playlist_limits,
    get_jobs_retention_settings,
    get_job,
    get_mb_retry_queue,
    get_nd_instance_key,
    get_playlist_schedule_status,
    get_playlist_state,
    get_server_zip_limits,
    get_setting,
    get_storage_progress as get_storage_progress_db,
    get_system_nd_creds,
    get_user,
    get_user_by_nd_identity,
    get_user_identity,
    get_user_storage,
    get_ytdlp_limits,
    increment_user_auth_version,
    is_bearer_token_revoked,
    is_user_background_allowed,
    list_active_zip_job_ids_for_user,
    list_jobs,
    list_users,
    TERMINAL_JOB_STATUSES,
    resolve_user_id,
    mark_job_cancel_requested,
    migrate_legacy_json_if_needed,
    requeue_job_with_limits,
    resolve_effective_playlist_params,
    revoke_all_web_sessions,
    revoke_bearer_token,
    revoke_web_session,
    set_global_playlist_limits,
    set_jobs_retention_settings,
    set_playlist_schedule_settings,
    set_server_zip_limits,
    set_setting,
    set_storage_progress as set_storage_progress_db,
    set_system_nd_creds,
    set_ytdlp_limits,
    update_user_profile,
    upsert_user_storage,
    verify_web_session,
    verify_web_session_csrf,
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
    validate_listenbrainz_token,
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
from discovery_modules.providers.base import KNOWN_PROVIDERS, PROVIDER_ALLOWED_HOSTS, detect_provider_from_url_shared, is_host_allowed_for_provider, redact_secrets, request_job_cancel
from discovery_modules.providers import gamdl as gamdl_mod
from discovery_modules.providers import yadal as yadal_mod
from discovery_modules.providers import yamdl as yamdl_mod
from discovery_modules.providers import deezer as deezer_mod
from discovery_modules.providers import qobuz as qobuz_mod
from discovery_modules.providers import ytdlp as ytdlp_mod
from discovery_modules.storage import (
    confirm_and_setup_user_storage,
    detect_nextcloud_public_url,
    discover_navidrome_libraries,
    discover_navidrome_user_libraries,
    get_dedup_settings,
    get_dir_size_bytes,
    probe_music_reflink_support,
    set_dedup_settings,
    get_discovery_usage_summary,
    get_managed_discovery_usage_bytes,
    get_trusted_occ_profiles,
    invalidate_nc_url_cache,
    is_path_inside,
    validate_nc_path,
    check_occ_runtime_compatibility,
    is_no_new_privs_active,
    run_nextcloud_scan_for_user,
    validate_occ_command,
)
from discovery_modules.worker import (
    ZIP_ROOT,
    _admin_start_scan,
    _dir_usage_stats,
    detect_provider_from_url,
    ensure_worker_started,
    get_worker_status,
    normalize_media_input,
    wake_worker,
)

INDEX_HTML_PATH = SCRIPT_DIR / "index.html"
STATIC_DIR = (SCRIPT_DIR / "static").resolve()
FORBIDDEN_QUERY_SECRET_KEYS = {
    "password", "pass", "lb_token", "token", "nd_token", "secret",
    "csrf_token", "access_token", "refresh_token", "api_key",
    "arl", "user_auth_token", "password_or_token", "app_secret",
}
SUPPORTED_THEMES = ("retro", "light", "dark", "metro", "y2k")
_PREFIX_RE = re.compile(r"^/[A-Za-z0-9_/-]*$")
_JOB_ID_RE = re.compile(r"^[A-Za-z0-9_-]{4,64}$")
MAX_LOG_SCAN_BYTES = 2 * 1024 * 1024


def _safe_json_dict(raw: object) -> dict:
    if not raw:
        return {}
    try:
        parsed = json.loads(str(raw))
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}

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
_VERIFY_RATE_LOCK = threading.Lock()
_VERIFY_USER_HITS: dict[str, collections.deque[float]] = {}
_LOGOUT_RATE_LOCK = threading.Lock()
_LOGOUT_IP_HITS: dict[str, collections.deque[float]] = {}
_DISK_USAGE_CACHE_LOCK = threading.Lock()
_DISK_USAGE_CACHE: dict[tuple[str, str], tuple[float, int, int]] = {}
_ZIP_CLEANUP_LOCK = threading.Lock()
_ZIP_CLEANUP_LAST = 0.0
_ALLOWED_SEARCH_HOSTS = PROVIDER_ALLOWED_HOSTS
_LOG_TAIL_CACHE_LOCK = threading.Lock()
_LOG_TAIL_CACHE: dict[tuple, tuple[float, str, bool]] = {}
_LOG_TAIL_CACHE_TTL = 1.5
_LOG_TAIL_CACHE_MAX = 64

_LOG_HEADER_RE = re.compile(
    r"^\[\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} UTC\](?: \[(?P<lvl>[A-Z_]+)\])?(?: \[user:(?P<user>[^\]]+)\])? "
)

@contextlib.asynccontextmanager
async def _app_lifespan(_: FastAPI):
    migrate_legacy_json_if_needed()
    ensure_worker_started()
    ensure_warmup_worker_started()
    yield


_ENABLE_OPENAPI_DOCS = env_bool("ENABLE_OPENAPI_DOCS", False)
app = FastAPI(
    title="Daily Discovery Control",
    lifespan=_app_lifespan,
    docs_url="/docs" if _ENABLE_OPENAPI_DOCS else None,
    redoc_url="/redoc" if _ENABLE_OPENAPI_DOCS else None,
    openapi_url="/openapi.json" if _ENABLE_OPENAPI_DOCS else None,
)
router = APIRouter()

_AUTH_CACHE_LOCK = threading.Lock()
_AUTH_CACHE: dict[str, tuple[float, dict | None]] = {}
_AUTH_CACHE_MAX = 2048
_AUTH_CACHE_POS_TTL = max(1.0, min(60.0, env_float("AUTH_CACHE_TTL_SEC", 15.0)))
_AUTH_CACHE_NEG_TTL = 10.0
_WARMUP_PARSE_SEM = threading.BoundedSemaphore(2)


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


def _evict_auth_cache(token: str) -> None:
    if not token:
        return
    tok_key = hashlib.sha256(token.encode("utf-8", errors="ignore")).hexdigest()
    with _AUTH_CACHE_LOCK:
        _AUTH_CACHE.pop(tok_key, None)


def _verify_navidrome_token_detailed(token: str) -> tuple[str, dict | None]:
    """Returns ('ok', info) | ('unauthorized', None) | ('unreachable', None) without revoking on outage."""
    if not token:
        return "unauthorized", None
    if is_bearer_token_revoked(token):
        _evict_auth_cache(token)
        return "unauthorized", None
    now_m = time.monotonic()
    tok_key = hashlib.sha256(token.encode("utf-8", errors="ignore")).hexdigest()
    with _AUTH_CACHE_LOCK:
        cached = _AUTH_CACHE.get(tok_key)
        if cached and now_m < cached[0]:
            if cached[1] is not None:
                return "ok", dict(cached[1])
            return "unauthorized", None
        if len(_AUTH_CACHE) >= _AUTH_CACHE_MAX:
            expired_k = [k for k, v in _AUTH_CACHE.items() if now_m >= v[0]]
            for k in expired_k:
                _AUTH_CACHE.pop(k, None)
            if len(_AUTH_CACHE) >= _AUTH_CACHE_MAX:
                _AUTH_CACHE.clear()

    st_v, res = _verify_navidrome_token_uncached_detailed(token)
    if st_v == "unreachable":
        return "unreachable", None
    if st_v == "ok" and res is not None:
        ttl = _AUTH_CACHE_POS_TTL
        exp_ts = res.get("exp")
        if exp_ts:
            rem = float(exp_ts) - time.time()
            if rem <= 0:
                return "unauthorized", None
            ttl = min(ttl, rem)
        with _AUTH_CACHE_LOCK:
            _AUTH_CACHE[tok_key] = (time.monotonic() + ttl, dict(res))
        return "ok", res
    with _AUTH_CACHE_LOCK:
        _AUTH_CACHE[tok_key] = (time.monotonic() + _AUTH_CACHE_NEG_TTL, None)
    return "unauthorized", None


def _verify_navidrome_token(token: str) -> dict | None:
    st_v, info = _verify_navidrome_token_detailed(token)
    return info if st_v == "ok" else None


def _verify_navidrome_token_uncached_detailed(token: str) -> tuple[str, dict | None]:
    payload = _decode_jwt_payload(token)
    if not payload:
        log_debug("JWT decode returned empty payload")
        return "unauthorized", None

    exp = payload.get("exp")
    if exp is not None:
        try:
            if float(exp) <= time.time():
                log_debug("JWT expired locally")
                return "unauthorized", None
        except (TypeError, ValueError):
            return "unauthorized", None

    uid = str(payload.get("uid") or payload.get("id") or "").strip()
    sub = str(payload.get("sub") or "").strip()

    exp_float: float | None = None
    if exp is not None:
        with contextlib.suppress(TypeError, ValueError):
            exp_float = float(exp)

    saw_unreachable = False
    if uid:
        code, body = _nd_api_json(f"/api/user/{quote(uid, safe='')}", token)
        if code == 200 and isinstance(body, dict):
            uname = str(body.get("userName") or "").strip()
            ext_id = str(body.get("id") or uid).strip()
            if not uname or (sub and uname != sub):
                log_debug(f"JWT sub mismatch: payload={sub!r}, navidrome={uname!r}")
                return "unauthorized", None
            return "ok", {"username": uname, "nd_uid": ext_id, "is_admin": bool(body.get("isAdmin")), "token": token, "exp": exp_float}
        if code == 401:
            return "unauthorized", None
        if code == 0 or code >= 500:
            saw_unreachable = True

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
            ext_id = str(matched.get("id") or uid).strip()
            if uname and (not sub or uname == sub):
                return "ok", {"username": uname, "nd_uid": ext_id, "is_admin": bool(matched.get("isAdmin")), "token": token, "exp": exp_float}
    elif code_list == 401:
        return "unauthorized", None
    elif code_list == 0 or code_list >= 500:
        saw_unreachable = True

    ka_code, _ = _nd_api_json("/api/keepalive/keepalive", token)
    if ka_code == 200 and sub:
        log_debug(f"Verified non-admin session for '{sub}' via keepalive fallback (is_admin forced False, nd_uid empty)")
        return "ok", {"username": sub, "nd_uid": "", "is_admin": False, "token": token, "exp": exp_float}
    if ka_code == 401:
        return "unauthorized", None
    if saw_unreachable or ka_code == 0 or ka_code >= 500:
        return "unreachable", None
    return "unauthorized", None


def _verify_navidrome_token_uncached(token: str) -> dict | None:
    st_v, info = _verify_navidrome_token_uncached_detailed(token)
    return info if st_v == "ok" else None


def _ping_subsonic_detailed(user: str, token: str, salt: str) -> str:
    """Returns 'ok' | 'auth_error' | 'unreachable'."""
    if not (user and token and salt):
        return "auth_error"
    from urllib.parse import urlencode
    body = urlencode([("u", user), ("t", token), ("s", salt), ("v", "1.16.1"), ("c", "DailyDiscovery"), ("f", "json")]).encode("utf-8")
    req = urllib.request.Request(
        f"{_navidrome_url()}/rest/ping.view",
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
            sr = data.get("subsonic-response", {})
            if sr.get("status") == "ok":
                return "ok"
            code = int((sr.get("error") or {}).get("code") or 0)
            return "auth_error" if code in (40, 41, 50) else "unreachable"
    except urllib.error.HTTPError as exc:
        return "auth_error" if exc.code in (401, 403) else "unreachable"
    except Exception:
        return "unreachable"


_PING_SUB_LOCK = threading.Lock()
_PING_SUB_CACHE: dict[tuple[str, str], float] = {}


def _ping_subsonic(user: str, token: str, salt: str) -> bool:
    if not (user and token and salt):
        return False
    cred_h = hashlib.sha256(f"{token}:{salt}".encode("utf-8", errors="ignore")).hexdigest()[:16]
    ckey = (user.casefold(), cred_h)
    now_m = time.monotonic()
    with _PING_SUB_LOCK:
        exp = _PING_SUB_CACHE.get(ckey)
        if exp is not None and now_m < exp:
            return True
    ok = (_ping_subsonic_detailed(user, token, salt) == "ok")
    with _PING_SUB_LOCK:
        if len(_PING_SUB_CACHE) > 256:
            _PING_SUB_CACHE.clear()
        if ok:
            _PING_SUB_CACHE[ckey] = time.monotonic() + 10.0
        else:
            _PING_SUB_CACHE.pop(ckey, None)
    return ok 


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


def _try_update_env_keys(updates: dict[str, str], drop_keys: set[str] | None = None) -> None:
    env_parent = (SCRIPT_DIR / ".env").resolve().parent
    if not os.access(env_parent, os.W_OK):
        log_debug("Skipping .env write (directory read-only under systemd sandbox; SQLite remains authoritative)")
        return
    try:
        _update_env_keys(updates, drop_keys=drop_keys)
    except OSError as exc:
        if exc.errno in (errno.EROFS, errno.EACCES, errno.EPERM):
            log_debug(f"Skipping .env write under read-only/restricted filesystem (SQLite remains authoritative): {exc}")
        else:
            log_msg(f"Could not persist settings to .env (SQLite remains authoritative): {exc}", level="WARN")


def _update_env_navidrome_auth(user: str, token: str, salt: str, *, only_if_unset_or_same: bool = False) -> None:
    updated_sys = set_system_nd_creds(user, token, salt, only_if_unset_or_same=only_if_unset_or_same)
    if updated_sys:
        _try_update_env_keys({"ND_USER": user, "ND_TOKEN": token, "ND_SALT": salt}, drop_keys={"ND_PASS"})


SESSION_COOKIE_NAME = "dd_session"
CSRF_COOKIE_NAME = "dd_csrf"
_MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def _cookie_ctx(request: Request | None) -> tuple[str, bool]:
    prefix = ""
    is_https = False
    if request is not None:
        raw_p = (request.headers.get("x-forwarded-prefix") or "").strip().rstrip("/")
        if raw_p and _PREFIX_RE.fullmatch(raw_p):
            prefix = raw_p
        proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
        is_https = (proto == "https" or request.url.scheme == "https")
    return (f"{prefix}/" if prefix else "/"), is_https


def _set_auth_cookies(resp: JSONResponse, request: Request | None, sess_tok: str, csrf_tok: str, exp_ts: float) -> None:
    c_path, is_https = _cookie_ctx(request)
    max_age = max(60, int(exp_ts - time.time()))
    resp.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=sess_tok,
        max_age=max_age,
        httponly=True,
        samesite="strict",
        secure=is_https,
        path=c_path,
    )
    resp.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_tok,
        max_age=max_age,
        httponly=False,
        samesite="strict",
        secure=is_https,
        path=c_path,
    )


def _clear_auth_cookies(resp: JSONResponse, request: Request | None) -> None:
    c_path, is_https = _cookie_ctx(request)
    paths = {c_path, "/"}
    if request is not None:
        raw_p = (request.headers.get("x-forwarded-prefix") or "").strip().rstrip("/")
        if raw_p and _PREFIX_RE.fullmatch(raw_p):
            paths.add(raw_p)
    for p in paths:
        resp.delete_cookie(SESSION_COOKIE_NAME, path=p, samesite="strict", secure=is_https, httponly=True)
        resp.delete_cookie(CSRF_COOKIE_NAME, path=p, samesite="strict", secure=is_https, httponly=False)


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


def _check_csrf_for_cookie(request: Request, sess_info: dict) -> None:
    if request.method.upper() not in _MUTATING_METHODS:
        return
    supplied = (request.headers.get("x-csrf-token") or "").strip()
    if not verify_web_session_csrf(supplied, str(sess_info.get("csrf_token_hash") or "")):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid or missing CSRF token")


def check_auth(request: Request) -> dict:
    # 1. Preferred browser auth: opaque HttpOnly cookie session + CSRF enforcement
    cookie_tok = (request.cookies.get(SESSION_COOKIE_NAME) or "").strip()
    if cookie_tok:
        sess = verify_web_session(cookie_tok)
        if not sess:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired or invalid")
        _check_csrf_for_cookie(request, sess)
        if sess.get("auth_type") == "local":
            if not is_downloaders_only():
                raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Local session invalid in full mode")
            if sess.get("must_change"):
                req_path = request.url.path.rstrip("/")
                if not req_path.endswith(("/api/auth/change-password", "/api/auth/logout", "/api/auth/me")):
                    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Password change required before continuing.")
            return {
                "user_id": str(sess["user_id"]),
                "username": str(sess["username"]),
                "is_admin": bool(sess["is_admin"]),
                "nd_token": "",
                "auth_type": "local_cookie",
                "must_change": bool(sess.get("must_change")),
            }
        # full mode cookie session: re-verify server-held Navidrome token via short cache (15s)
        if is_downloaders_only():
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session invalid in standalone mode")
        nd_tok_s = str(sess.get("nd_token") or "")
        if not nd_tok_s:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Navidrome session expired")
        nd_st, nd_info = _verify_navidrome_token_detailed(nd_tok_s)
        if nd_st == "unreachable":
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Navidrome is temporarily unreachable; your session was preserved",
            )
        if nd_st != "ok" or not nd_info:
            revoke_web_session(cookie_tok)
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Navidrome session expired")
        nd_is_admin = bool(nd_info["is_admin"])
        u_cur = get_user(str(sess["user_id"])) or {}
        if not nd_is_admin and (u_cur.get("sso_explicitly_blocked") or not u_cur.get("sso_enabled")):
            revoke_web_session(cookie_tok)
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=tr("sso_disabled"))
        if bool(u_cur.get("is_admin")) != nd_is_admin or (nd_info.get("username") and str(u_cur.get("username")) != str(nd_info["username"])):
            try:
                ensure_user(
                    str(nd_info["username"] or u_cur.get("username") or sess["username"]),
                    user_id=str(sess["user_id"]),
                    is_admin=nd_is_admin,
                )
            except PermissionError as exc:
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
            except ValueError as exc:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
        return {
            "user_id": str(sess["user_id"]),
            "username": str(nd_info.get("username") or sess["username"]),
            "is_admin": nd_is_admin,
            "nd_token": nd_tok_s,
            "auth_type": "navidrome_cookie",
        }

    # 2. Non-browser API/CLI fallback: Bearer / X-ND-Token header (not ambient, no CSRF needed)
    nd_token = _extract_bearer_token(request)
    if is_downloaders_only():
        local_info = verify_local_session(nd_token) if nd_token else None
        if not local_info:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
        if local_info.get("must_change"):
            req_path = request.url.path.rstrip("/")
            if not req_path.endswith(("/api/auth/change-password", "/api/auth/logout", "/api/auth/me")):
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Password change required before continuing.")
        uname = local_info["username"]
        uid = str(local_info["user_id"])
        ensure_user(uname, user_id=uid, is_admin=bool(local_info["is_admin"]), sso_enabled=True)
        return {
            "user_id": uid,
            "username": uname,
            "is_admin": bool(local_info["is_admin"]),
            "nd_token": nd_token,
            "auth_type": "local",
            "must_change": bool(local_info.get("must_change")),
        }

    nd_info = _verify_navidrome_token(nd_token) if nd_token else None
    if not nd_info:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Navidrome session required")

    uname = nd_info["username"]
    nd_uid = str(nd_info.get("nd_uid") or "").strip()
    nd_is_admin = bool(nd_info["is_admin"])
    inst_key = get_nd_instance_key()
    auto_allow = env_bool("SSO_AUTO_ALLOW", False)

    u = get_user_by_nd_identity(inst_key, nd_uid) if nd_uid else None
    if u is None:
        cand = get_user(uname)
        if cand is not None:
            bound_ext = str(cand.get("nd_external_id") or "").strip()
            bound_inst = str(cand.get("nd_instance_key") or "").strip()
            if nd_uid:
                if bound_ext and (bound_ext != nd_uid or (bound_inst and bound_inst != inst_key)):
                    log_msg(f"[W01] Blocked username reuse mismatch for '{uname}'", level="ERROR")
                    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account identity mismatch. Contact administrator.")
                u = cand
            else:
                if bound_ext:
                    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Verified Navidrome user ID required for this account.")
                u = cand

    if not u:
        if nd_is_admin or auto_allow:
            try:
                u_row = ensure_user(
                    uname, nd_instance_key=inst_key if nd_uid else "",
                    nd_external_id=nd_uid, allow_legacy_bind=bool(nd_uid),
                    is_admin=nd_is_admin, sso_enabled=True,
                )
            except (PermissionError, ValueError) as exc:
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
            return {"user_id": str(u_row["user_id"]), "username": str(u_row["username"]), "is_admin": nd_is_admin, "nd_token": nd_token}
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=tr("sso_disabled"))

    if not nd_is_admin and (u.get("sso_explicitly_blocked") or (not u.get("sso_enabled") and not auto_allow)):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=tr("sso_disabled"))

    need_sync = (
        bool(u.get("is_admin")) != nd_is_admin
        or str(u.get("username")) != uname
        or (nd_uid and not str(u.get("nd_external_id") or "").strip())
    )
    if need_sync:
        try:
            u_row = ensure_user(
                uname, user_id=str(u["user_id"]),
                nd_instance_key=inst_key if nd_uid else "",
                nd_external_id=nd_uid, allow_legacy_bind=bool(nd_uid),
                is_admin=nd_is_admin,
            )
            u = dict(u_row)
        except PermissionError as exc:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))

    return {
        "user_id": str(u["user_id"]),
        "username": str(u["username"]),
        "is_admin": nd_is_admin,
        "nd_token": nd_token,
    }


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


def _check_verify_rate_limit(uid: str) -> None:
    now = time.monotonic()
    with _VERIFY_RATE_LOCK:
        _prune_rate_map(_VERIFY_USER_HITS, now, 60.0)
        dq = _VERIFY_USER_HITS.setdefault(uid, collections.deque())
        while dq and now - dq[0] > 60.0:
            dq.popleft()
        if len(dq) >= 10:
            raise HTTPException(status_code=429, detail="Too many verification requests. Please wait a moment.")
        dq.append(now)


def _check_logout_rate_limit(ip: str) -> None:
    now = time.monotonic()
    with _LOGOUT_RATE_LOCK:
        _prune_rate_map(_LOGOUT_IP_HITS, now, 60.0)
        dq = _LOGOUT_IP_HITS.setdefault(ip, collections.deque())
        while dq and now - dq[0] > 60.0:
            dq.popleft()
        if len(dq) >= 20:
            raise HTTPException(status_code=429, detail="Too many logout requests.")
        dq.append(now)


def _maybe_cleanup_expired_zip_jobs() -> None:
    global _ZIP_CLEANUP_LAST
    now_m = time.monotonic()
    with _ZIP_CLEANUP_LOCK:
        if (now_m - _ZIP_CLEANUP_LAST) < 15.0:
            return
        _ZIP_CLEANUP_LAST = now_m
    cleanup_expired_zip_jobs(ZIP_ROOT)


def _get_cached_discovery_usage(uid: str, disc_dir: Path) -> tuple[int, int]:
    key = (uid, str(disc_dir))
    now_m = time.monotonic()
    with _DISK_USAGE_CACHE_LOCK:
        hit = _DISK_USAGE_CACHE.get(key)
        if hit is not None and (now_m - hit[0]) < 10.0:
            return hit[1], hit[2]
    used_b, total_b = get_discovery_usage_summary(uid, disc_dir)
    with _DISK_USAGE_CACHE_LOCK:
        if len(_DISK_USAGE_CACHE) > 256:
            _DISK_USAGE_CACHE.clear()
        _DISK_USAGE_CACHE[key] = (time.monotonic(), used_b, total_b)
    return used_b, total_b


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


def _cancel_provider_auth_flows(uid: str) -> None:
    if not uid:
        return
    for fn in (
        gamdl_mod.cancel_api_auth,
        gamdl_mod.cancel_pty_auth,
        yadal_mod.cancel_pty_auth,
        yamdl_mod.cancel_device_auth,
    ):
        with contextlib.suppress(Exception):
            fn(uid)


def get_lock_info(lock_path: Path) -> dict:
    if not lock_path.exists() or lock_path.is_symlink():
        return {"held": False, "holder": "", "age_sec": 0}
    fd = -1
    try:
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(str(lock_path), flags)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(fd, fcntl.LOCK_UN)
            return {"held": False, "holder": "", "age_sec": 0}
        except BlockingIOError:
            pass
        age_sec = max(0, int(time.time() - os.fstat(fd).st_mtime))
        content = lock_path.read_text(encoding="utf-8", errors="replace").strip()
        pid = int(content.splitlines()[0].strip()) if content else 0
        holder = f"pid {pid}" if pid > 0 else "locked"
        if pid > 0 and _pid_alive(pid):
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
    finally:
        if fd >= 0:
            with contextlib.suppress(OSError):
                os.close(fd)


def read_log_tail(
    path: Path,
    n: int = 200,
    *,
    username_filter: str = "",
    user_id_filter: str = "",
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

    cache_key = None
    with contextlib.suppress(OSError):
        tst = target.stat()
        cache_key = (
            int(tst.st_ino), int(tst.st_size), int(tst.st_mtime_ns),
            int(n), username_filter, user_id_filter, level_filter, bool(include_raw_dl),
        )
    if cache_key is not None:
        now_m = time.monotonic()
        with _LOG_TAIL_CACHE_LOCK:
            hit = _LOG_TAIL_CACHE.get(cache_key)
            if hit is not None and now_m < hit[0]:
                return hit[1], hit[2]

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

            def _user_matches(usr_val: str, uid_val: str) -> bool:
                if not username_filter and not user_id_filter:
                    return True
                eff_uid_f = user_id_filter.lower()
                if uid_val:
                    return bool(eff_uid_f and uid_val.lower() == eff_uid_f)
                if usr_val and re.fullmatch(r"[0-9a-f]{32}", usr_val.lower()):
                    return bool(eff_uid_f and usr_val.lower() == eff_uid_f)
                if usr_val and re.search(r" \([0-9a-f]{8}\)$", usr_val.lower()):
                    return bool(eff_uid_f and usr_val.lower().endswith(f" ({eff_uid_f[:8]})"))
                # Lines without an authoritative user_id are visible only to admins.
                return False

            def _match_log_line(ln_txt: str) -> bool:
                if not ln_txt:
                    return False
                if ln_txt.startswith("  | "):
                    return include_raw_dl and not (username_filter or user_id_filter) and level_filter in ("ALL", "ERROR", "DEBUG")
                lvl_val = ""
                usr_val = ""
                uid_val = ""
                if ln_txt.startswith("{"):
                    try:
                        rec = json.loads(ln_txt)
                        if not isinstance(rec, dict) or "msg" not in rec:
                            return False
                        lvl_val = str(rec.get("level") or "INFO").upper()
                        usr_val = str(rec.get("user") or "")
                        uid_val = str(rec.get("user_id") or "")
                    except Exception:
                        return False
                else:
                    m_hdr = _LOG_HEADER_RE.match(ln_txt)
                    if not m_hdr:
                        return False
                    lvl_val = (m_hdr.group("lvl") or "INFO").upper()
                    usr_val = m_hdr.group("user") or ""
                if not include_raw_dl and lvl_val == "DL_RAW":
                    return False
                if not _user_matches(usr_val, uid_val):
                    return False
                if level_filter != "ALL":
                    if level_filter == "ERROR" and lvl_val not in ("ERROR", "WARN"):
                        return False
                    if level_filter == "DEBUG" and lvl_val not in ("DEBUG", "DL_RAW"):
                        return False
                return True

            for raw_ln in reversed(lines):
                ln = raw_ln.decode("utf-8", errors="replace").rstrip("\r")
                if _match_log_line(ln):
                    matched_rev.append(ln)
                    if len(matched_rev) >= n:
                        break

        if pos == 0 and partial and len(matched_rev) < n:
            ln = partial.decode("utf-8", errors="replace").rstrip("\r")
            if _match_log_line(ln):
                matched_rev.append(ln)

    matched_rev.reverse()
    out_txt = "\n".join(matched_rev)
    if cache_key is not None:
        with _LOG_TAIL_CACHE_LOCK:
            if len(_LOG_TAIL_CACHE) >= _LOG_TAIL_CACHE_MAX:
                _LOG_TAIL_CACHE.clear()
            _LOG_TAIL_CACHE[cache_key] = (time.monotonic() + _LOG_TAIL_CACHE_TTL, out_txt, truncated)
    return out_txt, truncated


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
    py_bin = str(venv_py) if venv_py.is_file() else sys.executable
    with contextlib.suppress(Exception):
        proc = subprocess.Popen(
            [py_bin, "-u", str(SCRIPT_DIR / "mb_prefetch.py")],
            cwd=str(SCRIPT_DIR),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        threading.Thread(target=proc.wait, daemon=True).start()
    log_msg("Requested initial MusicBrainz prefetch after activation", user=username)
    return True

def _check_activation_preconditions(
    user_id: str,
    u_projected: dict,
    *,
    is_admin_actor: bool = False,
    require_storage: bool = False,
) -> tuple[bool, str]:
    """W08: Unified activation guard evaluated BEFORE mutating DB."""
    if not is_admin_actor:
        if require_storage:
            st = get_user_storage(user_id)
            has_confirmed = bool(st.get("dirs_confirmed") and st.get("discovery_dir"))
            has_assigned = bool((st.get("music_root") or "").strip())
            if not has_confirmed and not has_assigned:
                return False, "Storage folders are not assigned for your account yet. Contact your administrator."
        pl_eff = resolve_effective_playlist_params(u_projected)["effective"]
        if pl_eff.get("rec_count", 0) == 0:
            return True, ""
        if not str(u_projected.get("lb_user") or "").strip() or not str(u_projected.get("lb_token") or "").strip():
            return False, "Set ListenBrainz user and token first (or set own library share to 100%)."
        any_auth = False
        for p in get_all_providers():
            try:
                if p.get_auth_status(user_id).get("authenticated"):
                    any_auth = True
                    break
            except Exception as exc:
                log_msg(f"Provider auth status check failed ({p.name}): {exc}", level="WARN", user=user_id)
        if not any_auth:
            return False, "Authenticate at least one music downloader first (or set own library share to 100%)."
    return True, ""


def _set_user_service_state(
    identifier: str,
    active: bool,
    *,
    is_admin_actor: bool = False,
    skip_precheck: bool = False,
) -> tuple[bool, str]:
    """Unified state change for profile save, Activate button, and Stop button."""
    u = get_user(identifier) or {}
    uid = str(u.get("user_id") or "")
    uname = str(u.get("username") or identifier)
    if not uid:
        return False, "User not found."
    if not active:
        with db_tx() as conn:
            update_user_profile(uid, service_active=False, conn=conn)
            cancel_user_background_jobs(
                uid,
                reason="Recommendations paused by user",
                job_types=("discovery_run", "weekly_sync"),
                conn=conn,
            )
        log_msg("Recommendations paused (files untouched)", user=uname)
        return True, "Recommendations stopped. Your files remain untouched."

    if not skip_precheck:
        ok_pre, err_pre = _check_activation_preconditions(uid, u, is_admin_actor=is_admin_actor)
        if not ok_pre:
            return False, err_pre

    was_active = bool(u.get("service_active"))
    st = get_user_storage(uid)
    if st.get("dirs_confirmed") and st.get("discovery_dir"):
        update_user_profile(uid, service_active=True)
        if not was_active:
            _request_mb_prefetch_for_user(uid)
        return True, "Service activated!"

    if not (is_admin_actor or u.get("is_admin")) and not (st.get("music_root") or "").strip():
        return False, "Storage folders are not assigned for your account yet. Contact your administrator."
    base_root = (st.get("music_root") or env_str("MUSIC_ROOT", "/srv/music")).strip()
    disc = st.get("discovery_dir") or str(Path(base_root) / "DailyDiscovery")
    var = st.get("various_dir") or str(Path(base_root) / "Various")
    var_a = st.get("various_albums_dir") or str(Path(base_root) / "Various Albums")
    ok, msg = confirm_and_setup_user_storage(
        uid,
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
    update_user_profile(uid, service_active=True)
    if not was_active:
        _request_mb_prefetch_for_user(uid)
    return True, msg


@router.get("/", response_class=HTMLResponse)
def index() -> str:
    if not INDEX_HTML_PATH.exists():
        raise HTTPException(status_code=500, detail=f"Missing UI file: {INDEX_HTML_PATH}")
    return INDEX_HTML_PATH.read_text(encoding="utf-8")


@router.get("/static/{file_path:path}")
def serve_static(file_path: str, request: Request):
    if not STATIC_DIR.is_dir():
        raise HTTPException(status_code=404, detail="Static directory missing")
    raw_rel = Path(file_path)
    if raw_rel.is_absolute() or ".." in raw_rel.parts or (STATIC_DIR / raw_rel).is_symlink():
        raise HTTPException(status_code=403, detail="Forbidden")
    target = (STATIC_DIR / raw_rel).resolve()
    try:
        target.relative_to(STATIC_DIR)
    except ValueError:
        raise HTTPException(status_code=403, detail="Forbidden")
    if not target.is_file():
        raise HTTPException(status_code=404, detail="Not found")
    cc = "public, max-age=86400" if request.query_params.get("v") else "public, max-age=3600"
    return FileResponse(str(target), headers={"Cache-Control": cc})


def _check_login_csrf_origin(request: Request) -> None:
    sfs = (request.headers.get("sec-fetch-site") or "").strip().lower()
    if sfs == "cross-site":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-site login request rejected")
    origin = (request.headers.get("origin") or "").strip()
    if not origin or origin.lower() == "null":
        if origin.lower() == "null":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid Origin header")
        return
    sp_o = urlsplit(origin)
    o_scheme = (sp_o.scheme or "").strip().lower()
    o_host = (sp_o.netloc or "").strip().lower()
    eff_proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "").split(",")[0].strip().lower()
    allowed_origins: set[tuple[str, str]] = set()
    host_val = (request.headers.get("host") or "").split(",")[0].strip().lower()
    if host_val and eff_proto in ("http", "https"):
        allowed_origins.add((eff_proto, host_val))
    site_u = env_str("SITE_URL", "").strip()
    if site_u and site_u.rstrip("/") != "https://example.com":
        sp_s = urlsplit(site_u)
        if sp_s.scheme and sp_s.netloc:
            allowed_origins.add((sp_s.scheme.lower(), sp_s.netloc.lower()))
    if allowed_origins and (o_scheme, o_host) not in allowed_origins:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-origin login request rejected")


@router.post("/api/auth/login")
def navidrome_login(request: Request, username: str = Form(...), password: str = Form(...)) -> JSONResponse:
    _check_login_csrf_origin(request)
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
        try:
            sess_tok, csrf_tok, exp = create_web_session(
                uname,
                auth_type="local",
                user_agent=ua,
                expected_auth_version=local_u.get("auth_version"),
            )
        except PermissionError as exc:
            raise HTTPException(status_code=409, detail=str(exc))
        resp = JSONResponse({
            "ok": True,
            "csrf_token": csrf_tok,
            "username": uname,
            "is_admin": is_admin,
            "app_mode": "downloaders_only",
            "expires_at": exp,
        })
        _set_auth_cookies(resp, request, sess_tok, csrf_tok, exp)
        return resp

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
        log_msg(f"Navidrome login unreachable: {exc}", level="WARN")
        raise HTTPException(status_code=502, detail="Navidrome is currently unreachable.")

    _clear_login_failures(ip, uname_in)
    nd_tok_jwt = str(data.get("token") or "")
    uname = str(data.get("username") or uname_in).strip()
    is_admin = bool(data.get("isAdmin"))
    nd_uid = str(data.get("id") or "").strip()
    if not nd_uid and nd_tok_jwt:
        v_info = _verify_navidrome_token_uncached(nd_tok_jwt)
        if v_info:
            nd_uid = str(v_info.get("nd_uid") or "").strip()
            uname = str(v_info.get("username") or uname).strip()
    inst_key = get_nd_instance_key()
    auto_allow = env_bool("SSO_AUTO_ALLOW", False)

    existing = get_user_by_nd_identity(inst_key, nd_uid) if nd_uid else None
    if existing is None:
        cand = get_user(uname)
        if cand is not None:
            bound_ext = str(cand.get("nd_external_id") or "").strip()
            bound_inst = str(cand.get("nd_instance_key") or "").strip()
            if bound_ext and (not nd_uid or bound_ext != nd_uid or (bound_inst and bound_inst != inst_key)):
                log_msg(f"[W01] Blocked login username reuse mismatch for '{uname}'", level="ERROR")
                raise HTTPException(status_code=403, detail="Account identity mismatch. Contact administrator.")
            existing = cand

    if not is_admin:
        if existing and (existing.get("sso_explicitly_blocked") or (not existing.get("sso_enabled") and not auto_allow)):
            raise HTTPException(status_code=403, detail=tr("sso_disabled"))
        if not existing and not auto_allow:
            ensure_user(
                uname, nd_instance_key=inst_key if nd_uid else "",
                nd_external_id=nd_uid, allow_legacy_bind=bool(nd_uid),
                is_admin=False, sso_enabled=False,
            )
            raise HTTPException(status_code=403, detail=tr("sso_disabled"))

    sub_tok, sub_salt = _generate_subsonic_creds(password)
    sub_st = _ping_subsonic_detailed(uname, sub_tok, sub_salt)
    sub_ok = (sub_st == "ok")
    try:
        u_row = ensure_user(
            uname,
            user_id=str(existing["user_id"]) if existing else None,
            nd_instance_key=inst_key if nd_uid else "",
            nd_external_id=nd_uid,
            allow_legacy_bind=bool(nd_uid),
            is_admin=is_admin,
            sso_enabled=True if (is_admin or (existing and existing.get("sso_enabled")) or auto_allow) else False,
            nd_token=sub_tok if sub_ok else None,
            nd_salt=sub_salt if sub_ok else None,
            clear_nd_creds=(sub_st == "auth_error"),
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    if is_admin and sub_ok:
        _update_env_navidrome_auth(str(u_row["username"]), sub_tok, sub_salt, only_if_unset_or_same=True)

    payload_jwt = _decode_jwt_payload(nd_tok_jwt)
    jwt_exp = 0.0
    with contextlib.suppress(TypeError, ValueError):
        jwt_exp = float(payload_jwt.get("exp") or 0.0)
    ua = request.headers.get("user-agent") or ""
    try:
        sess_tok, csrf_tok, exp = create_web_session(
            str(u_row["user_id"]),
            auth_type="navidrome",
            nd_token=nd_tok_jwt,
            user_agent=ua,
            max_expires_at=jwt_exp,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    resp = JSONResponse({
        "ok": True,
        "csrf_token": csrf_tok,
        "user_id": str(u_row["user_id"]),
        "username": str(u_row["username"]),
        "is_admin": is_admin,
        "app_mode": "full",
        "expires_at": exp,
    })
    _set_auth_cookies(resp, request, sess_tok, csrf_tok, exp)
    return resp


@router.get("/api/auth/me")
def auth_me(user: dict = Depends(check_auth)) -> JSONResponse:
    return JSONResponse({
        "ok": True,
        "username": user["username"],
        "is_admin": user["is_admin"],
        "app_mode": get_app_mode(),
        "app_version": get_app_version_info(),
        "must_change": bool(user.get("must_change")),
    })


@router.post("/api/auth/logout")
def auth_logout(request: Request) -> JSONResponse:
    cookie_tok = (request.cookies.get(SESSION_COOKIE_NAME) or "").strip()
    tok = _extract_bearer_token(request)
    verified_uid = ""
    cookie_handled = False
    if cookie_tok:
        sess = verify_web_session(cookie_tok)
        if sess:
            _check_csrf_for_cookie(request, sess)
            cookie_handled = True
            verified_uid = str(sess["user_id"])
            nd_tok_s = str(sess.get("nd_token") or "")
            revoke_web_session(cookie_tok)
            if sess.get("auth_type") == "local":
                revoke_all_local_sessions(verified_uid)
            elif nd_tok_s:
                v_info = _verify_navidrome_token_uncached(nd_tok_s)
                ver_exp = (v_info or {}).get("exp")
                if ver_exp is None:
                    p_jwt = _decode_jwt_payload(nd_tok_s)
                    with contextlib.suppress(TypeError, ValueError):
                        ver_exp = float(p_jwt.get("exp") or 0.0)
                # Server-stored nd_token inside web_sessions was verified at login; preserve full exp.
                revoke_bearer_token(nd_tok_s, float(ver_exp or 0.0), verified=True)
                _evict_auth_cache(nd_tok_s)
            increment_user_auth_version(verified_uid)
            revoke_all_web_sessions(verified_uid)
            gamdl_mod.revoke_pairing_tokens(verified_uid)
            _cancel_provider_auth_flows(verified_uid)

    if not cookie_handled and tok:
        _check_logout_rate_limit(_client_ip(request))
        if is_downloaders_only():
            linfo = verify_local_session(tok)
            if linfo and linfo.get("user_id"):
                verified_uid = str(linfo["user_id"])
                increment_user_auth_version(verified_uid)
                revoke_all_web_sessions(verified_uid)
                revoke_all_local_sessions(verified_uid)
                gamdl_mod.revoke_pairing_tokens(verified_uid)
                _cancel_provider_auth_flows(verified_uid)
            revoke_local_session(tok)
        else:
            # W03: Never mutate account state from an unverified JWT payload!
            payload = _decode_jwt_payload(tok)
            exp_val = 0.0
            with contextlib.suppress(TypeError, ValueError):
                exp_val = float(payload.get("exp") or 0.0)
            v_info = _verify_navidrome_token_uncached(tok)
            if v_info:
                ver_exp = v_info.get("exp")
                revoke_bearer_token(tok, float(ver_exp) if ver_exp else exp_val, verified=True)
            elif tok.count(".") == 2 and len(tok) <= 4096 and (payload.get("sub") or payload.get("uid")):
                revoke_bearer_token(tok, exp_val, verified=False)
            _evict_auth_cache(tok)
            if v_info:
                nd_uid = str(v_info.get("nd_uid") or "").strip()
                u_obj = (get_user_by_nd_identity(get_nd_instance_key(), nd_uid) if nd_uid else None) or get_user(str(v_info.get("username") or ""))
                if u_obj:
                    verified_uid = str(u_obj["user_id"])
                    increment_user_auth_version(verified_uid)
                    revoke_all_web_sessions(verified_uid)
                    gamdl_mod.revoke_pairing_tokens(verified_uid)
                    _cancel_provider_auth_flows(verified_uid)

    resp = JSONResponse({"ok": True})
    if env_bool("DD_CLEAR_SITE_DATA", False):
        resp.headers["Clear-Site-Data"] = '"cookies"'
    _clear_auth_cookies(resp, request)
    _, is_https = _cookie_ctx(request)
    prefix = (request.headers.get("x-forwarded-prefix") or "").strip().rstrip("/")
    if prefix and not _PREFIX_RE.fullmatch(prefix):
        prefix = ""
    zip_cookie_names = {c for c in request.cookies.keys() if c.startswith("dd_zip_")}
    zip_cookie_names.update(f"dd_zip_{i}" for i in range(1, 21))
    if verified_uid:
        for zjid in list_active_zip_job_ids_for_user(verified_uid):
            zpath = f"{prefix}/api/tidal/zip/{zjid}"
            j_obj = get_job(zjid)
            if j_obj:
                with contextlib.suppress(Exception):
                    parts_j = json.loads(j_obj.get("result_json") or "{}").get("parts") or []
                    for pt in parts_j:
                        if isinstance(pt, dict) and pt.get("part"):
                            zip_cookie_names.add(f"dd_zip_{int(pt['part'])}")
            for cname in sorted(zip_cookie_names):
                resp.delete_cookie(cname, path=zpath, httponly=True, samesite="strict", secure=is_https)
    for cname in list(request.cookies.keys()):
        if cname.startswith("dd_zip_"):
            resp.delete_cookie(cname, path="/", httponly=True, samesite="strict", secure=is_https)
            if prefix:
                resp.delete_cookie(cname, path=prefix, httponly=True, samesite="strict", secure=is_https)
                resp.delete_cookie(cname, path=f"{prefix}/", httponly=True, samesite="strict", secure=is_https)
    return resp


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
    ip = _client_ip(request) if request is not None else "local"
    _check_login_rate_limit(ip, uname)
    if not authenticate_local_user(uname, old_password):
        _record_login_failure(ip, uname)
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    _clear_login_failures(ip, uname)
    try:
        upsert_local_user(uname, new_password, must_change=False)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    revoke_all_local_sessions(uname)
    revoke_all_web_sessions(uname)
    gamdl_mod.revoke_pairing_tokens(uname)
    ua = request.headers.get("user-agent") if request else ""
    ident_after = get_user_identity(uname)
    sess_tok, csrf_tok, exp = create_web_session(
        uname,
        auth_type="local",
        user_agent=ua or "",
        expected_auth_version=ident_after.get("local_auth_version"),
    )
    log_msg("Local password changed", user=uname)
    resp = JSONResponse({"ok": True, "csrf_token": csrf_tok, "expires_at": exp})
    _set_auth_cookies(resp, request, sess_tok, csrf_tok, exp)
    return resp


@router.get("/api/admin/local-users")
def admin_get_local_users(_: dict = Depends(check_admin)) -> JSONResponse:
    if not is_downloaders_only():
        raise HTTPException(status_code=409, detail="Local users are used only in downloaders-only mode.")
    return JSONResponse({"users": list_local_users(), "single_admin_mode": True})


@router.post("/api/admin/local-users")
def admin_upsert_local_user(
    username: str = Form(...),
    password: str = Form(""),
    is_admin: str | None = Form(None),
    must_change: str | None = Form(None),
    _: dict = Depends(check_admin),
) -> JSONResponse:
    if not is_downloaders_only():
        raise HTTPException(status_code=409, detail="Local users are used only in downloaders-only mode.")
    adm_val = (is_admin in ("1", "true", "on")) if is_admin is not None else None
    mc_val = (must_change in ("1", "true", "on")) if must_change is not None else None
    try:
        upsert_local_user(
            username.strip(),
            password if password != "" else None,
            is_admin=adm_val,
            must_change=mc_val,
            single_admin_mode=True,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if password != "" or adm_val is not None:
        revoke_all_web_sessions(username.strip())
        gamdl_mod.revoke_pairing_tokens(username.strip())
    log_msg(f"Admin updated local account '{username.strip()}'")
    return JSONResponse({"ok": True})


@router.delete("/api/admin/local-users/{target_username}")
def admin_delete_local_user(
    target_username: str,
    purge_data: int = 0,
    admin: dict = Depends(check_admin),
) -> JSONResponse:
    if not is_downloaders_only():
        raise HTTPException(status_code=409, detail="Local users are used only in downloaders-only mode.")
    target = target_username.strip()
    if target == admin["username"]:
        raise HTTPException(status_code=400, detail="Cannot delete your own active admin account.")
    try:
        deleted = delete_local_user(target, purge_data=(purge_data == 1))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not deleted:
        raise HTTPException(status_code=404, detail="Local user not found.")
    gamdl_mod.revoke_pairing_tokens(target)
    log_msg(f"Admin deleted local user '{target}' (purge_data={purge_data == 1})")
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
        _try_update_env_keys({"UI_LANG": raw})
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
    uid = user["user_id"]
    uname = user["username"]
    u = get_user(uid) or {}
    storage = get_user_storage(uid)
    standalone = is_downloaders_only()
    subsonic_ok = None if standalone else _ping_subsonic(uname, u.get("nd_token") or "", u.get("nd_salt") or "")
    quota_val = u.get("quota_gb")
    quota_gb = float(quota_val) if quota_val is not None else 5.0

    disc_dir = Path(storage.get("discovery_dir") or "") if storage.get("discovery_dir") else None
    if disc_dir and disc_dir.exists():
        used_bytes, total_dir_bytes = _get_cached_discovery_usage(uid, disc_dir)
    else:
        used_bytes, total_dir_bytes = 0, 0

    providers_info = []
    for p in get_all_providers():
        try:
            st = p.get_auth_status(uid)
        except Exception as exc:
            log_msg(f"Provider status check error ({p.name}): {exc}", level="WARN", user=uid)
            st = {"authenticated": False, "expired": False, "detail": "status check error"}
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
            p_item["storefront"] = get_user_gamdl_storefront(uid)
        elif p.name == "yamdl":
            has_pers = yamdl_mod.has_personal_proxy(uid)
            eff_proxy = yamdl_mod.get_user_proxy(uid)
            p_item["has_proxy"] = bool(eff_proxy)
            p_item["has_personal_proxy"] = has_pers
            p_item["proxy_blocked_by_policy"] = (has_pers and not eff_proxy and yamdl_mod.is_personal_proxy_blocked_by_policy(uid))
            p_item["proxy_masked"] = yamdl_mod.mask_proxy_url(eff_proxy) if eff_proxy else ""
            p_item["lossy_policy"] = yamdl_mod.get_user_lossy_policy(uid)
            backend_mode = env_str("YAMDL_BACKEND", "auto").strip().lower()
            plug = yamdl_mod.YamdlProvider()._load_native_plugin() if backend_mode in ("auto", "native") else None
            p_item["native_ready"] = bool(plug is not None)
            if plug is not None and hasattr(plug, "get_capabilities"):
                caps = plug.get_capabilities()
                p_item["probe_ready"] = bool(caps.get("probe_ready"))
                p_item["tag_ready"] = bool(caps.get("tag_ready"))
            else:
                p_item["probe_ready"] = shutil.which("ffprobe") is not None
                p_item["tag_ready"] = shutil.which("ffmpeg") is not None
        elif p.name == "ytdlp":
            has_pers = ytdlp_mod.has_personal_proxy(uid)
            eff_proxy = ytdlp_mod.get_user_proxy(uid)
            js_rt, _ = ytdlp_mod.detect_js_runtime()
            p_item["has_proxy"] = bool(eff_proxy)
            p_item["has_personal_proxy"] = has_pers
            p_item["proxy_blocked_by_policy"] = (has_pers and not eff_proxy and ytdlp_mod.is_personal_proxy_blocked_by_policy(uid))
            p_item["proxy_masked"] = ytdlp_mod.mask_proxy_url(eff_proxy) if eff_proxy else ""
            ck_sum = ytdlp_mod.get_cookies_summary(uid)
            p_item["cookies_summary"] = ck_sum
            p_item["has_cookies"] = any(v["present"] for v in ck_sum.values())
            p_item["js_runtime"] = js_rt
            p_item["ytmusicapi_ready"] = ytdlp_mod._ytmusicapi_available()
        elif p.name == "deezer":
            p_item["has_arl"] = bool(deezer_mod.get_user_arl(uid))
            p_item["lossy_policy"] = deezer_mod.get_user_lossy_policy(uid)
        elif p.name == "qobuz":
            q_creds = qobuz_mod.get_user_qobuz_creds(uid)
            p_item["has_auth"] = bool(q_creds)
            p_item["user_id_masked"] = qobuz_mod.mask_qobuz_user_id(q_creds.get("user_id") or "")
            p_item["quality"] = qobuz_mod.get_user_qobuz_quality(uid)
            p_item["lossy_policy"] = qobuz_mod.get_user_lossy_policy(uid)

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
        "playlist_schedule": None if standalone else get_playlist_schedule_status(),
        "user_profile": {
            "service_active": bool(u.get("service_active", 1)),
            "lb_user": u.get("lb_user") or "",
            "has_lb_token": bool(u.get("lb_token")),
            "lb_token_decrypt_status": str(u.get("lb_token_decrypt_status") or "empty"),
            "lb_token_status": (
                "decrypt_error"
                if str(u.get("lb_token_decrypt_status") or "empty") not in ("ok", "ok_legacy_plain", "empty")
                else ("set" if u.get("lb_token") else "missing")
            ),
            "quota_gb": quota_gb,
            "used_bytes": used_bytes,
            "total_dir_bytes": total_dir_bytes,
            "provider_priority": u["provider_priority"] if u.get("provider_priority") is not None else ["yadal", "yamdl", "gamdl"],
            "weekly_playlists_enabled": bool(u.get("weekly_playlists_enabled", 1)),
            "weekly_download_missing": bool(u.get("weekly_download_missing", 1)),
            "ui_lang": u.get("ui_lang") or "",
            "ui_theme": u.get("ui_theme") or "",
            "last_run_at": float(u.get("last_run_at") or 0.0),
            "last_run_status": u.get("last_run_status") or "",
            "storage": safe_storage,
        },
    })


@router.post("/api/navidrome/reauth")
def navidrome_reauth(request: Request, username: str = Form(...), password: str = Form(...), user: dict = Depends(check_auth)) -> JSONResponse:
    require_full_mode()
    target_user = username.strip()
    if not user["is_admin"] and target_user.casefold() != user["username"].casefold():
        raise HTTPException(status_code=403, detail="Cannot update another user's token")
    target_row = get_user(user["user_id"] if not user["is_admin"] else target_user)
    if not target_row:
        raise HTTPException(status_code=404, detail="Target user not found")
    ip = _client_ip(request)
    _check_login_rate_limit(ip, str(target_row["username"]))
    token, salt = _generate_subsonic_creds(password)
    if _ping_subsonic_detailed(str(target_row["username"]), token, salt) != "ok":
        _record_login_failure(ip, str(target_row["username"]))
        raise HTTPException(status_code=400, detail="Invalid Navidrome credentials")
    _clear_login_failures(ip, str(target_row["username"]))
    ensure_user(str(target_row["username"]), user_id=str(target_row["user_id"]), nd_token=token, nd_salt=salt)
    if user["is_admin"] and str(target_row["user_id"]) == str(user["user_id"]):
        _update_env_navidrome_auth(str(target_row["username"]), token, salt, only_if_unset_or_same=True)
    log_msg("Navidrome Subsonic token updated", user=str(target_row["username"]))
    return JSONResponse({"ok": True})


@router.post("/api/user/profile")
def save_user_profile(
    lb_user: str = Form(""),
    lb_token: str = Form(""),
    provider_priority: str | None = Form(None),
    weekly_playlists_enabled: str | None = Form(None),
    weekly_download_missing: str | None = Form(None),
    service_active: str | None = Form(None),
    user: dict = Depends(check_auth),
) -> JSONResponse:
    uid = user["user_id"]
    uname = user["username"]
    prev_u = get_user(uid) or {}
    kwargs: dict = {
        "lb_user": lb_user,
    }
    if weekly_playlists_enabled is not None:
        kwargs["weekly_playlists_enabled"] = weekly_playlists_enabled in ("1", "true", "on")
    if provider_priority is not None:
        clean_raw = provider_priority.strip().lower()
        if clean_raw in ("", "none"):
            kwargs["provider_priority"] = []
        else:
            seen_p: set[str] = set()
            dedup_p: list[str] = []
            for raw_p in clean_raw.split(","):
                cand_p = raw_p.strip().lower()
                if cand_p in KNOWN_PROVIDERS and cand_p not in seen_p:
                    seen_p.add(cand_p)
                    dedup_p.append(cand_p)
            kwargs["provider_priority"] = dedup_p
    if weekly_download_missing is not None:
        kwargs["weekly_download_missing"] = weekly_download_missing in ("1", "true", "on")
    if lb_token.strip():
        kwargs["lb_token"] = lb_token.strip()

    want_active_opt: bool | None = None
    needs_storage_setup = False
    if service_active is not None and not is_downloaders_only():
        want_active_opt = service_active in ("1", "true", "on")
        if want_active_opt:
            projected = dict(prev_u)
            projected["lb_user"] = lb_user
            if lb_token.strip():
                projected["lb_token"] = lb_token.strip()
            ok_pre, err_pre = _check_activation_preconditions(
                uid, projected, is_admin_actor=bool(user["is_admin"]), require_storage=True
            )
            if not ok_pre:
                raise HTTPException(status_code=400, detail=err_pre)
            st_cur = get_user_storage(uid)
            needs_storage_setup = not (st_cur.get("dirs_confirmed") and st_cur.get("discovery_dir"))

    with db_tx() as conn:
        if want_active_opt is not None and not (want_active_opt is True and needs_storage_setup):
            kwargs["service_active"] = want_active_opt
        update_user_profile(uid, conn=conn, **kwargs)
        if want_active_opt is False:
            cancel_user_background_jobs(
                uid,
                reason="Recommendations paused by user",
                job_types=("discovery_run", "weekly_sync"),
                conn=conn,
            )

    if want_active_opt is True and needs_storage_setup:
        ok_st, msg_st = _set_user_service_state(uid, True, is_admin_actor=bool(user["is_admin"]), skip_precheck=True)
        if not ok_st:
            raise HTTPException(status_code=400, detail=msg_st)
    elif not is_downloaders_only():
        if want_active_opt is True and not bool(prev_u.get("service_active")):
            _request_mb_prefetch_for_user(uid)
        elif lb_user.strip() and not prev_u.get("lb_user") and prev_u.get("service_active"):
            _request_mb_prefetch_for_user(uid)

    log_msg("User profile updated", user=uname)
    return JSONResponse({"ok": True})


@router.post("/api/user/listenbrainz/verify")
def verify_user_listenbrainz(user: dict = Depends(check_auth)) -> JSONResponse:
    require_full_mode()
    uid = user["user_id"]
    _check_verify_rate_limit(uid)
    u = get_user(uid) or {}
    res = validate_listenbrainz_token(
        u.get("lb_token") or "",
        lb_user=u.get("lb_user") or "",
        user_id=uid,
        decrypt_status=str(u.get("lb_token_decrypt_status") or "empty"),
        force=True,
    )
    if res["ok"]:
        return JSONResponse(res)
    if res["status"] == "unreachable":
        return JSONResponse(res, status_code=502)
    return JSONResponse(res, status_code=400)


@router.post("/api/user/playlist-settings")
def save_user_playlist_settings(
    total_tracks: int = Form(...),
    max_per_artist: int = Form(...),
    local_pct: int = Form(...),
    enhance_uniqueness: str | None = Form(None),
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
    uid = user["user_id"]
    uname = user["username"]
    uniq_opt = (enhance_uniqueness in ("1", "true", "on")) if enhance_uniqueness is not None else None
    update_user_profile(
        uid,
        pl_total_tracks=int(total_tracks),
        pl_max_per_artist=int(max_per_artist),
        pl_local_pct=int(local_pct),
        pl_enhance_uniqueness=uniq_opt,
    )
    eff_uniq_val = uniq_opt if uniq_opt is not None else bool((get_user(uid) or {}).get("pl_enhance_uniqueness"))
    log_msg(
        f"Updated playlist settings: total={total_tracks}, max_per_artist={max_per_artist}, own={local_pct}%, enhance_uniqueness={eff_uniq_val}",
        user=uname,
    )
    return JSONResponse({"ok": True, "playlist_params": resolve_effective_playlist_params(get_user(uid))})


@router.post("/api/admin/playlist-schedule")
def admin_save_playlist_schedule(
    auto_enabled: str = Form("1"),
    interval_days: int = Form(7),
    jitter_hours: int = Form(36),
    _: dict = Depends(check_admin),
) -> JSONResponse:
    require_full_mode()
    try:
        sched = set_playlist_schedule_settings(
            auto_enabled=(auto_enabled in ("1", "true", "on")),
            interval_days=int(interval_days),
            jitter_hours=int(jitter_hours),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    log_msg(
        f"Admin updated playlist auto-build schedule: enabled={sched['auto_enabled']}, interval={sched['interval_days']}d, jitter={sched['jitter_hours']}h"
    )
    return JSONResponse({"ok": True, "playlist_schedule": sched})


@router.post("/api/admin/dedup-settings")
def admin_save_dedup_settings(
    dedup_cross_user: str = Form("0"),
    space_saving_links: str = Form("0"),
    mode: str = Form("copy"),
    admin: dict = Depends(check_admin),
) -> JSONResponse:
    try:
        saved = set_dedup_settings(
            dedup_cross_user=(dedup_cross_user in ("1", "true", "on")),
            space_saving_links=(space_saving_links in ("1", "true", "on")),
            mode=mode,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    log_msg(
        f"Admin '{admin['username']}' updated space-saving dedup settings: "
        f"cross_user={saved['dedup_cross_user']}, mode={saved['mode']}"
    )
    return JSONResponse({"ok": True, "dedup_settings": saved})


@router.post("/api/admin/proxy-policy")
def admin_save_proxy_policy(
    allow_private: str = Form("0"),
    admin: dict = Depends(check_admin),
) -> JSONResponse:
    en = allow_private in ("1", "true", "on")
    saved = yamdl_mod.set_private_proxy_allowed(en)
    log_msg(f"Admin '{admin['username']}' set yamdl_allow_private_proxy={saved}", level="WARN")
    return JSONResponse({"ok": True, "yamdl_allow_private_proxy": saved})


@router.post("/api/admin/dedup-settings/probe")
def admin_probe_dedup_fs(_: dict = Depends(check_admin)) -> JSONResponse:
    return JSONResponse({"ok": True, "dedup_settings": get_dedup_settings(probe_fs=True, force_probe=True)})


@router.post("/api/admin/jobs-retention")
def admin_save_jobs_retention(
    ok_days: int = Form(...),
    err_days: int = Form(...),
    _: dict = Depends(check_admin),
) -> JSONResponse:
    try:
        saved = set_jobs_retention_settings(ok_days=int(ok_days), err_days=int(err_days))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    log_msg(f"Admin updated job auto-cleanup retention: ok={saved['ok_days']}d, error={saved['err_days']}d")
    return JSONResponse({"ok": True, "jobs_retention": saved})


def _read_ytdlp_status() -> dict:
    pdir = SCRIPT_DIR / "plugins" / "ytdlp"
    bin_p = pdir / "yt-dlp"
    st_p = pdir / "ytdlp_update_status.json"
    gpg_p = pdir / "ytdlp.gpg"
    trig_p = pdir / "trigger" / ".update.trigger"
    st_data = _safe_json_dict(st_p.read_text(encoding="utf-8", errors="replace")) if st_p.is_file() else {}
    import importlib.util
    js_rt = "deno" if shutil.which("deno") else ("node" if shutil.which("node") else "")
    return {
        "installed": bin_p.is_file(),
        "binary_path": str(bin_p),
        "status": str(st_data.get("status") or ("ready" if bin_p.is_file() else "not_installed")),
        "current_version": str(st_data.get("current_version") or ""),
        "latest_version": str(st_data.get("latest_version") or ""),
        "sha256": str(st_data.get("sha256") or ""),
        "gpg_key_installed": gpg_p.is_file(),
        "gpg_verified": bool(st_data.get("gpg_verified")),
        "gpg_note": str(st_data.get("gpg_note") or ("key configured" if gpg_p.is_file() else "key not configured")),
        "error": str(st_data.get("error") or ""),
        "checked_at": float(st_data.get("checked_at") or 0.0),
        "trigger_pending": trig_p.exists(),
        "js_runtime": js_rt,
        "ytmusicapi_ready": importlib.util.find_spec("ytmusicapi") is not None,
    }


@router.get("/api/admin/ytdlp/status")
def admin_get_ytdlp_status(_: dict = Depends(check_admin)) -> JSONResponse:
    return JSONResponse({"ok": True, "status": _read_ytdlp_status(), "limits": get_ytdlp_limits()})


@router.post("/api/admin/ytdlp/update")
def admin_trigger_ytdlp_update(admin: dict = Depends(check_admin)) -> JSONResponse:
    tdir = SCRIPT_DIR / "plugins" / "ytdlp" / "trigger"
    if tdir.is_symlink():
        raise HTTPException(status_code=500, detail="Unsafe symlink on trigger directory")
    tdir.mkdir(parents=True, exist_ok=True)
    trig_p = tdir / ".update.trigger"
    if trig_p.exists():
        return JSONResponse({"ok": True, "already_pending": True, "status": _read_ytdlp_status()})
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(str(trig_p), flags, 0o640)
        os.close(fd)
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"Failed to create update trigger: {exc}")
    log_msg(f"Admin '{admin['username']}' requested yt-dlp update check", user=admin["username"])
    return JSONResponse({"ok": True, "triggered": True, "status": _read_ytdlp_status()})


@router.post("/api/admin/ytdlp/limits")
def admin_save_ytdlp_limits(
    max_video_mb: int = Form(...),
    max_audio_mb: int = Form(...),
    max_playlist_items: int = Form(...),
    admin: dict = Depends(check_admin),
) -> JSONResponse:
    try:
        limits = set_ytdlp_limits(
            max_video_mb=int(max_video_mb),
            max_audio_mb=int(max_audio_mb),
            max_playlist_items=int(max_playlist_items),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    log_msg(
        f"Admin '{admin['username']}' updated yt-dlp limits: video={limits['max_video_mb']}MB, "
        f"audio={limits['max_audio_mb']}MB, playlist_items={limits['max_playlist_items']}"
    )
    return JSONResponse({"ok": True, "limits": limits})


@router.post("/api/admin/zip-limits")
def admin_save_zip_limits(
    zip_part_max_mb: int = Form(...),
    zip_max_job_mb: int = Form(...),
    zip_max_files_per_job: int = Form(...),
    zip_total_budget_mb: int = Form(...),
    zip_min_free_mb: int = Form(...),
    _: dict = Depends(check_admin),
) -> JSONResponse:
    try:
        limits = set_server_zip_limits(
            zip_part_max_mb=int(zip_part_max_mb),
            zip_max_job_mb=int(zip_max_job_mb),
            zip_max_files_per_job=int(zip_max_files_per_job),
            zip_total_budget_mb=int(zip_total_budget_mb),
            zip_min_free_mb=int(zip_min_free_mb),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    log_msg(
        f"Admin updated server ZIP limits: part={limits['zip_part_max_mb']}MB, job={limits['zip_max_job_mb']}MB, "
        f"files={limits['zip_max_files_per_job']}, budget={limits['zip_total_budget_mb']}MB, min_free={limits['zip_min_free_mb']}MB"
    )
    return JSONResponse({"ok": True, "zip_limits": limits})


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
    ok, msg = _set_user_service_state(user["user_id"], True, is_admin_actor=bool(user["is_admin"]))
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
    source: str = "",
    artist: str = "",
    album: str = "",
    title: str = "",
    user: dict = Depends(check_auth),
) -> JSONResponse:
    pname = (provider or "").strip().lower()
    if pname not in KNOWN_PROVIDERS:
        raise HTTPException(status_code=400, detail="Unknown provider")
    a_clean = (artist or "").strip()[:120]
    al_clean = (album or "").strip()[:120]
    t_clean = (title or "").strip()[:120]
    q_clean = (q or "").strip()
    if pname == "gamdl" and (a_clean or al_clean or t_clean):
        combined = " ".join(p for p in (a_clean, al_clean, t_clean) if p).strip()
        if len(combined) < 2 or len(combined) > 300:
            raise HTTPException(status_code=400, detail="Enter at least 2 characters in Artist, Album, or Song title")
        q_clean = combined
    elif len(q_clean) < 2 or len(q_clean) > 200:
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
            raw_results = prov.search(
                q_clean,
                user["username"],
                search_type=stype,
                limit=lim,
                storefront=storefront.strip(),
                artist=a_clean,
                album=al_clean,
                title=t_clean,
            )
        elif pname == "ytdlp":
            raw_results = prov.search(
                q_clean,
                user["username"],
                search_type=stype,
                limit=lim,
                source=(source or "ytmusic").strip().lower(),
            )
        else:
            raw_results = prov.search(q_clean, user["username"], search_type=stype, limit=lim)
    except PermissionError as exc:
        raise HTTPException(status_code=424, detail=str(exc))
    except Exception as exc:
        log_msg(f"Search failed ({pname}): {exc}", level="WARN", user=user["username"])
        err_s = str(exc).strip()
        if "Bandcamp blocked" in err_s or "Fastly Client Challenge" in err_s or "bot challenge" in err_s.lower():
            u_obj = get_user(user["username"]) or {}
            with lang_context(u_obj.get("ui_lang") or None):
                raise HTTPException(status_code=502, detail=tr("bandcamp_search_blocked"))
        raise HTTPException(status_code=502, detail=f"{pname} search failed")

    safe_results: list[dict] = []
    for item in raw_results:
        url = str(item.get("url") or "").strip()
        sp = urlsplit(url)
        if sp.scheme != "https" or not is_host_allowed_for_provider(sp.hostname or "", pname):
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
    clean = (text or "").strip()
    if len(clean) > 2048 or any(ord(c) < 32 or ord(c) == 127 for c in clean):
        raise HTTPException(status_code=400, detail="Invalid redirect URL input")
    return JSONResponse(yadal_mod.send_pty_input(user["username"], clean))


@router.get("/api/providers/yadal/auth/status")
def yadal_auth_status(user: dict = Depends(check_auth)) -> JSONResponse:
    return JSONResponse(yadal_mod.get_pty_status(user["username"]))


@router.post("/api/providers/yamdl/auth/start")
def yamdl_auth_start(user: dict = Depends(check_auth)) -> JSONResponse:
    return JSONResponse(yamdl_mod.start_device_auth(user["username"]))


@router.get("/api/providers/yamdl/auth/status")
def yamdl_auth_status(user: dict = Depends(check_auth)) -> JSONResponse:
    return JSONResponse(yamdl_mod.get_device_auth_status(user["username"]))


@router.get("/api/providers/yamdl/proxy")
def yamdl_proxy_get(user: dict = Depends(check_auth)) -> JSONResponse:
    uname = user["username"]
    eff_proxy = yamdl_mod.get_user_proxy(uname)
    return JSONResponse({
        "ok": True,
        "has_proxy": bool(eff_proxy),
        "has_personal_proxy": yamdl_mod.has_personal_proxy(uname),
        "proxy_blocked_by_policy": yamdl_mod.is_personal_proxy_blocked_by_policy(uname),
        "proxy_masked": yamdl_mod.mask_proxy_url(eff_proxy) if eff_proxy else "",
    })


@router.post("/api/providers/yamdl/proxy")
def yamdl_proxy_save(proxy_url: str = Form(""), user: dict = Depends(check_auth)) -> JSONResponse:
    uname = user["username"]
    ok, res_or_err = yamdl_mod.save_user_proxy(uname, proxy_url)
    if not ok:
        raise HTTPException(status_code=400, detail=res_or_err)
    log_msg(f"Updated Yandex Music proxy ({'set: ' + res_or_err if res_or_err else 'cleared'})", user=uname)
    eff_proxy = yamdl_mod.get_user_proxy(uname)
    return JSONResponse({
        "ok": True,
        "has_proxy": bool(eff_proxy),
        "has_personal_proxy": yamdl_mod.has_personal_proxy(uname),
        "proxy_blocked_by_policy": yamdl_mod.is_personal_proxy_blocked_by_policy(uname),
        "proxy_masked": yamdl_mod.mask_proxy_url(eff_proxy) if eff_proxy else "",
    })


@router.get("/api/providers/ytdlp/proxy")
def ytdlp_proxy_get(user: dict = Depends(check_auth)) -> JSONResponse:
    uname = user["username"]
    eff_proxy = ytdlp_mod.get_user_proxy(uname)
    return JSONResponse({
        "ok": True,
        "has_proxy": bool(eff_proxy),
        "has_personal_proxy": ytdlp_mod.has_personal_proxy(uname),
        "proxy_blocked_by_policy": ytdlp_mod.is_personal_proxy_blocked_by_policy(uname),
        "proxy_masked": ytdlp_mod.mask_proxy_url(eff_proxy) if eff_proxy else "",
    })


@router.post("/api/providers/ytdlp/proxy")
def ytdlp_proxy_save(proxy_url: str = Form(""), user: dict = Depends(check_auth)) -> JSONResponse:
    uname = user["username"]
    ok, res_or_err = ytdlp_mod.save_user_proxy(uname, proxy_url)
    if not ok:
        raise HTTPException(status_code=400, detail=res_or_err)
    log_msg(f"Updated yt-dlp proxy ({'set: ' + res_or_err if res_or_err else 'cleared'})", user=uname)
    eff_proxy = ytdlp_mod.get_user_proxy(uname)
    return JSONResponse({
        "ok": True,
        "has_proxy": bool(eff_proxy),
        "has_personal_proxy": ytdlp_mod.has_personal_proxy(uname),
        "proxy_blocked_by_policy": ytdlp_mod.is_personal_proxy_blocked_by_policy(uname),
        "proxy_masked": ytdlp_mod.mask_proxy_url(eff_proxy) if eff_proxy else "",
    })


@router.post("/api/providers/ytdlp/cookies")
async def ytdlp_cookies_upload(
    file: UploadFile = File(...),
    service: str = Form("auto"),
    user: dict = Depends(check_auth),
) -> JSONResponse:
    svc_clean = (service or "auto").strip().lower()
    if svc_clean not in ("auto", "bandcamp", "soundcloud", "youtube"):
        raise HTTPException(status_code=400, detail="Invalid cookie service")
    raw = await file.read(ytdlp_mod.MAX_COOKIES_BYTES + 1)
    if len(raw) > ytdlp_mod.MAX_COOKIES_BYTES:
        raise HTTPException(status_code=413, detail="cookies.txt exceeds 2 MB limit")
    ok, msg = await run_in_threadpool(lambda: ytdlp_mod.save_user_cookies(user["username"], raw, service=svc_clean))
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    ck_sum = ytdlp_mod.get_cookies_summary(user["username"])
    log_msg(f"Updated yt-dlp cookies.txt (service={svc_clean}, {msg})", user=user["username"])
    return JSONResponse({
        "ok": True,
        "cookies_summary": ck_sum,
        "has_cookies": any(v["present"] for v in ck_sum.values()),
        "message": msg,
    })


@router.delete("/api/providers/ytdlp/cookies")
def ytdlp_cookies_delete(service: str = "all", user: dict = Depends(check_auth)) -> JSONResponse:
    svc_clean = (service or "all").strip().lower()
    if svc_clean not in ("all", "bandcamp", "soundcloud", "youtube"):
        raise HTTPException(status_code=400, detail="Invalid cookie service")
    ytdlp_mod.clear_user_cookies(user["username"], service=svc_clean)
    ck_sum = ytdlp_mod.get_cookies_summary(user["username"])
    log_msg(f"Cleared yt-dlp cookies.txt (service={svc_clean})", user=user["username"])
    return JSONResponse({
        "ok": True,
        "cookies_summary": ck_sum,
        "has_cookies": any(v["present"] for v in ck_sum.values()),
    })


@router.post("/api/providers/deezer/auth")
def deezer_auth_save(arl: str = Form(""), user: dict = Depends(check_auth)) -> JSONResponse:
    uid = user["user_id"]
    if arl.strip():
        _check_verify_rate_limit(uid)
    ok, info_or_err = deezer_mod.save_user_arl(uid, arl)
    if not ok:
        raise HTTPException(status_code=400, detail=str(info_or_err))
    if isinstance(info_or_err, dict) and info_or_err.get("cleared"):
        log_msg("Cleared Deezer ARL cookie", user=uid)
        return JSONResponse({"ok": True, "authenticated": False})
    info = info_or_err if isinstance(info_or_err, dict) else {}
    log_msg(f"Verified & saved Deezer ARL (country={info.get('country', '?')}, lossless={info.get('lossless')})", user=uid)
    return JSONResponse({"ok": True, "authenticated": True, **info})


@router.post("/api/providers/deezer/auth/verify")
def deezer_auth_verify(user: dict = Depends(check_auth)) -> JSONResponse:
    uid = user["user_id"]
    _check_verify_rate_limit(uid)
    arl = deezer_mod.get_user_arl(uid)
    ok, info_or_err = deezer_mod.verify_arl(arl)
    if not ok:
        return JSONResponse({"ok": False, "error": str(info_or_err)}, status_code=400)
    return JSONResponse({"ok": True, **(info_or_err if isinstance(info_or_err, dict) else {})})


@router.delete("/api/providers/deezer/auth")
def deezer_auth_delete(user: dict = Depends(check_auth)) -> JSONResponse:
    deezer_mod.clear_user_arl(user["username"])
    log_msg("Deleted Deezer ARL cookie", user=user["username"])
    return JSONResponse({"ok": True, "authenticated": False})


@router.post("/api/providers/deezer/lossy-policy")
def deezer_lossy_policy_save(policy: str = Form("yes"), user: dict = Depends(check_auth)) -> JSONResponse:
    try:
        saved = deezer_mod.set_user_lossy_policy(user["user_id"], policy)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    log_msg(f"Updated Deezer lossy policy: {saved}", user=user["user_id"])
    return JSONResponse({"ok": True, "policy": saved})


@router.post("/api/providers/qobuz/auth")
def qobuz_auth_save(
    qobuz_user_id: str = Form(""),
    user_auth_token: str = Form(""),
    app_id: str = Form(""),
    secrets_str: str = Form(""),
    user: dict = Depends(check_auth),
) -> JSONResponse:
    uid = user["user_id"]
    if qobuz_user_id.strip() or user_auth_token.strip():
        _check_verify_rate_limit(uid)
    ok, info_or_err = qobuz_mod.save_user_qobuz_creds(
        uid,
        qobuz_user_id,
        user_auth_token,
        raw_app_id=app_id,
        raw_secrets=secrets_str,
    )
    if not ok:
        raise HTTPException(status_code=400, detail=str(info_or_err))
    if isinstance(info_or_err, dict) and info_or_err.get("cleared"):
        log_msg("Cleared Qobuz credentials", user=uid)
        return JSONResponse({"ok": True, "authenticated": False})
    info = info_or_err if isinstance(info_or_err, dict) else {}
    log_msg(f"Verified & saved Qobuz auth (ID={info.get('user_id_masked', '?')})", user=uid)
    return JSONResponse({"ok": True, "authenticated": True, **info})


@router.post("/api/providers/qobuz/auth/verify")
def qobuz_auth_verify(user: dict = Depends(check_auth)) -> JSONResponse:
    uid = user["user_id"]
    _check_verify_rate_limit(uid)
    creds = qobuz_mod.get_user_qobuz_creds(uid)
    ok, info_or_err = qobuz_mod.verify_qobuz_creds(creds)
    if not ok:
        return JSONResponse({"ok": False, "error": str(info_or_err)}, status_code=400)
    return JSONResponse({"ok": True, **(info_or_err if isinstance(info_or_err, dict) else {})})


@router.delete("/api/providers/qobuz/auth")
def qobuz_auth_delete(user: dict = Depends(check_auth)) -> JSONResponse:
    uid = user["user_id"]
    qobuz_mod.clear_user_qobuz_creds(uid)
    log_msg("Deleted Qobuz credentials", user=uid)
    return JSONResponse({"ok": True, "authenticated": False})


@router.post("/api/providers/qobuz/settings")
def qobuz_settings_save(
    quality: int = Form(4),
    lossy_policy: str = Form("auto"),
    user: dict = Depends(check_auth),
) -> JSONResponse:
    uid = user["user_id"]
    try:
        saved_q = qobuz_mod.set_user_qobuz_quality(uid, int(quality))
        saved_p = qobuz_mod.set_user_lossy_policy(uid, lossy_policy)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    log_msg(f"Updated Qobuz settings (quality={saved_q}, lossy_policy={saved_p})", user=uid)
    return JSONResponse({"ok": True, "quality": saved_q, "lossy_policy": saved_p})


@router.post("/api/providers/yamdl/lossy-policy")
def yamdl_lossy_policy_save(policy: str = Form("auto"), user: dict = Depends(check_auth)) -> JSONResponse:
    try:
        saved = yamdl_mod.set_user_lossy_policy(user["username"], policy)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    log_msg(f"Updated Yandex Music lossy fallback policy: {saved}", user=user["username"])
    return JSONResponse({"ok": True, "policy": saved})


@router.post("/api/providers/gamdl/auth/start")
def gamdl_auth_start(user: dict = Depends(check_auth)) -> JSONResponse:
    return JSONResponse(gamdl_mod.start_pty_auth(user["username"]))


@router.post("/api/providers/gamdl/auth/input")
def gamdl_auth_input(text: str = Form(...), user: dict = Depends(check_auth)) -> JSONResponse:
    clean = (text or "").strip()
    if len(clean) > 512 or any(ord(c) < 32 or ord(c) == 127 for c in clean):
        raise HTTPException(status_code=400, detail="Invalid PTY input")
    return JSONResponse(gamdl_mod.send_pty_input(user["username"], clean))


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
    pair_res = getattr(request.state, "pairing_reservation", None)
    exp_uid = ""
    exp_av = None
    if pair_res is not None:
        target_user = str(pair_res["user_id"])
        exp_uid = target_user
        exp_av = int(pair_res["auth_version"])
    else:
        pair_tok = (request.headers.get("x-pairing-token") or "").strip()
        if pair_tok:
            if not getattr(request.state, "pairing_rl_checked", False):
                _check_pairing_rate_limit(_client_ip(request))
            res_p, err_p = await run_in_threadpool(gamdl_mod.reserve_pairing_token, pair_tok)
            if not res_p:
                raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=f"Invalid or expired pairing token ({err_p})")
            pair_res = res_p
            target_user = str(res_p["user_id"])
            exp_uid = target_user
            exp_av = int(res_p["auth_version"])
        else:
            auth_info = await run_in_threadpool(check_auth, request)
            target_user = str(auth_info["user_id"])

    try:
        raw = await file.read(gamdl_mod.MAX_AUTH_STATE_BYTES + 1)
        if len(raw) > gamdl_mod.MAX_AUTH_STATE_BYTES:
            raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail=f"apple-auth.json exceeds {gamdl_mod.MAX_AUTH_STATE_BYTES // 1024} KB limit")
        res = await run_in_threadpool(
            gamdl_mod.import_auth_snapshot,
            target_user,
            raw,
            expected_user_id=exp_uid,
            expected_auth_version=exp_av,
        )
        if not res.get("ok"):
            code = 423 if res.get("busy") else 400
            return JSONResponse(res, status_code=code)
        return JSONResponse(res)
    finally:
        if pair_res is not None:
            gamdl_mod.finalize_pairing_token(pair_res["digest"], consume=True)


@router.post("/api/providers/gamdl/auth/verify")
def gamdl_auth_verify(user: dict = Depends(check_auth)) -> JSONResponse:
    _check_verify_rate_limit(user["user_id"])
    res = gamdl_mod.verify_auth_snapshot(user["user_id"])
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


def _parse_and_enqueue_warmup(username: str, filename: str, raw: bytes) -> dict:
    if not _WARMUP_PARSE_SEM.acquire(timeout=10):
        raise RuntimeError("Server is busy parsing playlist uploads. Please retry shortly.")
    try:
        items = parse_playlist_bytes(filename, raw)
        return enqueue_warmup_job(username, "file", items)
    finally:
        _WARMUP_PARSE_SEM.release()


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
        job = await run_in_threadpool(
            _parse_and_enqueue_warmup,
            user["username"],
            file.filename or "playlist.txt",
            raw,
        )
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
        raise HTTPException(status_code=424, detail=str(exc))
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
    show_mine = (mine == 1 or not user["is_admin"])
    uname_filter = user["username"] if show_mine else ""
    uid_filter = str(user["user_id"]) if show_mine else ""
    text, truncated_scan = read_log_tail(
        LOG_FILE,
        n,
        username_filter=uname_filter,
        user_id_filter=uid_filter,
        level_filter=level.upper(),
        include_raw_dl=bool(user["is_admin"]),
    )
    lock_info = get_lock_info(LOCK_FILE)
    worker_st = get_worker_status()
    is_adm = bool(user.get("is_admin"))
    conn = get_conn()
    try:
        if is_adm:
            q_row = conn.execute("SELECT COUNT(*) AS c FROM jobs_queue WHERE status='queued'").fetchone()
        else:
            q_row = conn.execute(
                "SELECT COUNT(*) AS c FROM jobs_queue WHERE status='queued' AND user_id=?",
                (user["user_id"],),
            ).fetchone()
        q_len = int(q_row["c"]) if q_row else 0
    finally:
        conn.close()
    own_running = is_adm or (str(worker_st.get("user_id") or "") == str(user["user_id"]))
    safe_task = worker_st["task"] if own_running else ("busy" if worker_st["running"] else "idle")
    return JSONResponse({
        "running": bool(worker_st["running"]),
        "task": safe_task,
        "started_at": worker_st["started_at"] if own_running else None,
        "queue_len": q_len,
        "lock_held": bool(lock_info["held"]),
        "lock_holder": lock_info["holder"] if is_adm else "",
        "lock_age_sec": lock_info["age_sec"] if is_adm else 0,
        "logs": text,
        "truncated_scan": truncated_scan,
    })


def _enqueue_checked(username: str, job_type: str, payload: dict) -> str:
    job_id = uuid.uuid4().hex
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
    job_id = _enqueue_checked(user["user_id"], "discovery_run", {"init": init == 1, "dry_run": dry_run == 1, "no_download": no_download == 1})
    u_obj = get_user(user["username"]) or {}
    with lang_context(u_obj.get("ui_lang") or None):
        msg = tr("web_started_bg")
    return JSONResponse({"ok": True, "job_id": job_id, "message": msg})


@router.post("/api/weekly/sync")
def trigger_weekly_sync(no_download: int = 0, user: dict = Depends(check_auth)) -> JSONResponse:
    require_full_mode()
    job_id = _enqueue_checked(user["user_id"], "weekly_sync", {"no_download": no_download == 1})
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
    job_id = _enqueue_checked(user["user_id"], "nextcloud_scan", {"scope": scope})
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
    lossless_policy: str = Form("ask"),
    media_mode: str = Form("audio"),
    video_container: str = Form("mkv"),
    user: dict = Depends(check_auth),
) -> JSONResponse:
    normalized_url = normalize_media_input(url)
    if not normalized_url:
        raise HTTPException(status_code=400, detail="Provide a valid TIDAL, Yandex Music, Apple Music, Deezer, Qobuz, YouTube, SoundCloud, or Bandcamp URL, isrc:... or numeric TIDAL ID")
    if target not in ("music", "various", "various_albums", "zip", "direct"):
        raise HTTPException(status_code=400, detail="Unknown destination.")
    detected_prov = detect_provider_from_url_shared(normalized_url)
    chosen_prov = provider.strip().lower()
    if chosen_prov not in KNOWN_PROVIDERS:
        chosen_prov = detected_prov or detect_provider_from_url(normalized_url)
    elif detected_prov and chosen_prov != detected_prov:
        raise HTTPException(
            status_code=400,
            detail=f"Selected provider '{chosen_prov}' does not match URL service '{detected_prov}'.",
        )
    m_mode = (media_mode or "audio").strip().lower()
    if m_mode not in ("audio", "video_separate", "video_remux"):
        raise HTTPException(status_code=400, detail="Invalid media_mode")
    v_cont = "mp4" if (video_container or "").strip().lower() == "mp4" else "mkv"
    if m_mode == "audio" and target == "direct":
        raise HTTPException(status_code=400, detail="Direct separate file destination is only for video mode")
    if m_mode != "audio":
        if chosen_prov != "ytdlp":
            raise HTTPException(status_code=400, detail="Video download mode is supported only for yt-dlp")
        if target not in ("zip", "direct"):
            raise HTTPException(status_code=400, detail="Video downloads must use Destination = Download file(s) or Download ZIP")
    pol = (lossless_policy or "ask").strip().lower()
    if pol not in ("ask", "skip", "lossy"):
        pol = "ask"
    if chosen_prov == "yamdl":
        user_pol = yamdl_mod.get_user_lossy_policy(user["user_id"])
        if user_pol == "yes":
            pol = "lossy"
        elif user_pol == "no":
            pol = "skip"
    elif chosen_prov == "qobuz":
        user_pol = qobuz_mod.get_user_lossy_policy(user["user_id"])
        if user_pol == "yes":
            pol = "lossy"
        elif user_pol == "no":
            pol = "skip"
    ident = get_user_identity(user["user_id"])
    job_id = _enqueue_checked(
        user["user_id"],
        "provider_download",
        {
            "url": normalized_url,
            "target": target,
            "provider": chosen_prov,
            "folder_name": folder_name.strip()[:140],
            "lossless_policy": pol,
            "allow_lossy": (pol == "lossy"),
            "skip_non_lossless": (pol == "skip"),
            "media_mode": m_mode,
            "video_container": v_cont,
            "grant_user_id": ident.get("user_id") or "",
            "grant_auth_version": int(ident.get("auth_version") or 1),
        },
    )
    return JSONResponse({"ok": True, "job_id": job_id, "target": target, "provider": chosen_prov})


@router.get("/api/jobs")
def unified_jobs_list(all: int = 0, limit: int = 30, user: dict = Depends(check_auth)) -> JSONResponse:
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

    rows = list_jobs(identifier=None if show_all else user["user_id"], limit=lim)
    dl_job_ids = [str(r["job_id"]) for r in rows if str(r.get("job_type") or "") == "provider_download"]
    files_cnt_map = count_job_files_bulk(dl_job_ids)
    out: list[dict] = []
    for r in rows:
        st = str(r.get("status") or "")
        payload = _safe_json_dict(r.get("payload_json"))
        res = _safe_json_dict(r.get("result_json"))
        jtype = str(r.get("job_type") or "")
        created_at = float(r.get("created_at") or 0.0)
        finished_at = float(r.get("finished_at") or 0.0)
        is_active = st in ("queued", "running", "ready", "downloading", "done_scan_failed", "awaiting_lossy_confirm")
        is_recent = (now - (finished_at or created_at)) < (900 if payload.get("target") in ("zip", "direct") else 1800)
        if not (is_active or is_recent):
            continue

        jid = str(r["job_id"])
        pct = float(r.get("progress_pct") or 0.0)
        if st in ("done", "ready", "downloaded", "done_scan_failed"):
            pct = 100.0
        can_ticket = st in ("ready", "downloading") and (str(r.get("user_id") or "") == str(user["user_id"]) or bool(user.get("is_admin")))
        raw_parts = res.get("parts") if isinstance(res.get("parts"), list) else []
        zip_parts = []
        if can_ticket and raw_parts:
            for pt in raw_parts:
                if not isinstance(pt, dict):
                    continue
                zp_s = str(pt.get("zip_path") or "")
                p_exp = float(pt.get("ticket_exp") or 0.0)
                is_exp = (
                    bool(pt.get("expired"))
                    or not zp_s
                    or not Path(zp_s).is_file()
                    or not is_path_inside(Path(zp_s), ZIP_ROOT)
                    or (p_exp > 0 and now > p_exp)
                )
                zip_parts.append({
                    "part": int(pt.get("part") or 1),
                    "total": int(pt.get("total") or len(raw_parts)),
                    "zip_filename": str(pt.get("zip_filename") or ""),
                    "size_bytes": int(pt.get("size_bytes") or 0),
                    "downloaded": bool(pt.get("downloaded")),
                    "expired": is_exp,
                })
        single_zp = str(res.get("zip_path") or "")
        single_exp = float(res.get("ticket_exp") or 0.0)
        single_alive = bool(
            single_zp
            and Path(single_zp).is_file()
            and is_path_inside(Path(single_zp), ZIP_ROOT)
            and (single_exp <= 0 or now <= single_exp)
        )
        files_cnt = files_cnt_map.get(jid, 0) if jtype == "provider_download" else 0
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
            "zip_parts": zip_parts,
            "download_ticket": None,
            "has_zip": bool(can_ticket and (any(not x["expired"] for x in zip_parts) if zip_parts else single_alive)),
            "created_files_count": files_cnt,
            "partial_summary": str(res.get("partial_summary") or ""),
            "lossless_reason": str(res.get("lossless_reason") or ""),
            "error": str(r.get("error") or ""),
            "scan_failed": bool(res.get("scan_failed")),
            "scope": str(res.get("scope") or payload.get("scope") or ""),
            "can_cancel": (st in ("queued", "awaiting_lossy_confirm")) or (st == "running" and jtype == "provider_download"),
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


def _allowed_delete_roots(username: str) -> list[Path]:
    st = get_user_storage(username)
    return [Path(p) for p in (st.get("music_root"), st.get("discovery_dir"), st.get("various_dir"), st.get("various_albums_dir")) if p and str(p).strip()]


@router.post("/api/jobs/{job_id}/confirm-lossy")
def confirm_lossy_download(job_id: str, user: dict = Depends(check_auth)) -> JSONResponse:
    jid = (job_id or "").strip()
    if not _JOB_ID_RE.match(jid):
        raise HTTPException(status_code=400, detail="Invalid job_id")
    job = get_job(jid)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if str(job.get("user_id") or "") != str(user["user_id"]):
        raise HTTPException(status_code=403, detail="Only the job owner can confirm lossy fallback")
    res = _safe_json_dict(job.get("result_json"))
    resume_idx = max(1, int(res.get("resume_from_idx") or 1))
    ident = get_user_identity(user["username"])
    requeue_updates = {
        "allow_lossy": True,
        "lossless_policy": "lossy",
        "resume_from_idx": resume_idx,
    }
    if ident.get("exists"):
        requeue_updates["grant_user_id"] = ident.get("user_id") or ""
        requeue_updates["grant_auth_version"] = int(ident.get("auth_version") or 1)
    ok, kind, lim = requeue_job_with_limits(jid, requeue_updates)
    if not ok:
        if kind == "not_found":
            raise HTTPException(status_code=404, detail="Job not found")
        if kind.startswith("wrong_status:"):
            raise HTTPException(status_code=409, detail=f"Job is not awaiting lossy confirmation ({kind})")
        u_obj = get_user(user["username"]) or {}
        with lang_context(u_obj.get("ui_lang") or None):
            detail = tr("queue_limit_total" if kind == "total" else "queue_limit_user", limit=lim)
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=detail)
    wake_worker()
    log_msg(f"[DL {jid}] User confirmed max available lossy fallback (resume_from_idx={resume_idx})", user=user["username"])
    return JSONResponse({"ok": True, "job_id": jid, "resume_from_idx": resume_idx})


@router.post("/api/jobs/{job_id}/cancel")
def cancel_any_job(job_id: str, delete_files: int = 0, remove: int = 0, user: dict = Depends(check_auth)) -> JSONResponse:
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
    want_del = (delete_files == 1)
    rm_job_dir = ""
    rm_prov = ""
    with db_tx() as conn:
        row = conn.execute(
            "SELECT user_id, username, job_type, status, progress_stage, payload_json, result_json FROM jobs_queue WHERE job_id=?",
            (jid,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Job not found")
        owner = str(row["username"])
        if str(row["user_id"] or "") != str(user["user_id"]) and not user["is_admin"]:
            raise HTTPException(status_code=403, detail="Cannot cancel another user's job")
        st = str(row["status"])
        jtype = str(row["job_type"])
        stage = str(row["progress_stage"] or "")
        if st == "running":
            if jtype != "provider_download":
                raise HTTPException(status_code=409, detail="Only running download jobs can be cancelled mid-operation")
            if stage in ("scanning_nc", "done", "ready"):
                raise HTTPException(status_code=409, detail=f"Job cannot be cancelled in stage '{stage}'")
            res = _safe_json_dict(row["result_json"])
            if want_del:
                res["delete_on_cancel"] = True
            mark_job_cancel_requested(jid, conn=conn)
            conn.execute(
                "UPDATE jobs_queue SET progress_stage='cancelling', progress_detail='Stopping download...', result_json=? WHERE job_id=?",
                (json.dumps(res, ensure_ascii=False), jid),
            )
            signalled = request_job_cancel(jid)
            return JSONResponse({"ok": True, "cancelling": True, "signalled": signalled, "delete_files": want_del})
        if st not in ("queued", "awaiting_lossy_confirm"):
            raise HTTPException(status_code=409, detail=f"Job is already '{st}'")
        if remove == 1 and st == "awaiting_lossy_confirm":
            has_saved_files = conn.execute(
                "SELECT 1 FROM job_files WHERE job_id=? AND status != 'deleted' LIMIT 1",
                (jid,),
            ).fetchone() is not None
            if has_saved_files:
                mark_job_cancel_requested(jid, conn=conn)
                conn.execute(
                    "UPDATE jobs_queue SET status='cancelled', progress_stage='cancelled', finished_at=? WHERE job_id=?",
                    (time.time(), jid),
                )
            else:
                rm_job_dir = str(_safe_json_dict(row["result_json"]).get("job_dir") or "")
                rm_prov = re.sub(r"[^a-z0-9_-]+", "", str(_safe_json_dict(row["payload_json"]).get("provider") or "").strip().lower())
                conn.execute("DELETE FROM jobs_queue WHERE job_id=?", (jid,))
        else:
            mark_job_cancel_requested(jid, conn=conn)
            conn.execute(
                "UPDATE jobs_queue SET status='cancelled', progress_stage='cancelled', finished_at=? WHERE job_id=?",
                (time.time(), jid),
            )
    if remove == 1 and st == "awaiting_lossy_confirm":
        if rm_job_dir:
            _safe_rmtree_job_dir(rm_job_dir)
        if rm_prov:
            _safe_rmtree_job_dir(str(ZIP_ROOT / rm_prov / jid))
        _safe_rmtree_job_dir(str(ZIP_ROOT / jid))
        return JSONResponse({"ok": True, "removed": True})
    return JSONResponse({"ok": True, "cancelling": False})


@router.post("/api/jobs/{job_id}/files/delete")
def delete_downloaded_job_files(job_id: str, user: dict = Depends(check_auth)) -> JSONResponse:
    jid = (job_id or "").strip()
    if not _JOB_ID_RE.match(jid):
        raise HTTPException(status_code=400, detail="Invalid job_id")
    job = get_job(jid)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    owner = str(job["username"])
    if str(job.get("user_id") or "") != str(user["user_id"]) and not user["is_admin"]:
        raise HTTPException(status_code=403, detail="Cannot delete another user's files")
    if job["status"] in ("queued", "running"):
        raise HTTPException(status_code=409, detail="Job is still active; cancel it first.")
    owner_id = str(job.get("user_id") or owner)
    st_del = delete_job_files_detailed(jid, _allowed_delete_roots(owner_id))
    log_msg(
        f"[DL {jid}] User deleted {st_del['deleted']} file(s) (missing={st_del['missing']}, conflict={st_del['conflict']}, io_error={st_del['io_error']})",
        user=user["username"],
    )
    if st_del.get("deleted", 0) > 0:
        owner_st = get_user_storage(owner_id)
        can_nd_scan = (not is_downloaders_only()) and (bool(user.get("is_admin")) or env_bool("ALLOW_SYSTEM_STARTSCAN", True))
        nc_paths = [
            p for p in (
                owner_st.get("nc_path_discovery", ""),
                owner_st.get("nc_path_various", ""),
                owner_st.get("nc_path_various_albums", ""),
                owner_st.get("nc_path_music", ""),
            ) if p
        ] if owner_st.get("nextcloud_enabled") else []

        def _post_delete_scan() -> None:
            if nc_paths:
                with contextlib.suppress(Exception):
                    run_nextcloud_scan_for_user(owner_st, nc_paths, tag=f"DEL {jid}", username=owner)
            if can_nd_scan:
                with contextlib.suppress(Exception):
                    _admin_start_scan()

        if nc_paths or can_nd_scan:
            threading.Thread(target=_post_delete_scan, daemon=True, name=f"dd-postdel-{jid[:8]}").start()
    return JSONResponse({"ok": True, **st_del})


@router.get("/api/tidal/jobs")
def tidal_jobs_list(user: dict = Depends(check_auth)) -> JSONResponse:
    rows = list_jobs(identifier=user["user_id"], limit=20)
    out = []
    for r in rows:
        if r.get("job_type") != "provider_download":
            continue
        payload = _safe_json_dict(r.get("payload_json"))
        res = _safe_json_dict(r.get("result_json"))
        st = r["status"]
        if st in ("queued", "running", "ready", "downloading", "done_scan_failed") or (
            payload.get("target") in ("zip", "direct") and (time.time() - float(r.get("created_at") or 0.0)) < 900
        ):
            out.append({
                "job_id": r["job_id"],
                "target": payload.get("target", ""),
                "provider": payload.get("provider", ""),
                "status": st,
                "zip_filename": res.get("zip_filename"),
                "download_ticket": None,
                "has_zip": bool(st in ("ready", "downloading") and (res.get("parts") or res.get("zip_path"))),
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
    """Z03: Strictly read-only status endpoint; evaluates ALL parts before reporting expired."""
    if not _JOB_ID_RE.match(job_id):
        raise HTTPException(status_code=400, detail="Invalid job_id")
    job = get_job(job_id)
    if not job or (str(job.get("user_id") or "") != str(user["user_id"]) and not user["is_admin"]):
        raise HTTPException(status_code=404, detail="Job not found")
    res = json.loads(job.get("result_json") or "{}")
    st = str(job["status"])
    now = time.time()
    parts_out: list[dict] = []
    has_zip = False
    if st in ("ready", "downloading"):
        raw_parts = res.get("parts")
        if isinstance(raw_parts, list) and raw_parts:
            alive = 0
            for pt in raw_parts:
                if not isinstance(pt, dict):
                    continue
                zp = str(pt.get("zip_path") or "")
                exp = float(pt.get("ticket_exp") or 0.0)
                is_exp = bool(pt.get("expired")) or not zp or not Path(zp).is_file() or (exp > 0 and now > exp)
                if not is_exp:
                    alive += 1
                parts_out.append({
                    "part": int(pt.get("part") or 1),
                    "total": int(pt.get("total") or len(raw_parts)),
                    "zip_filename": str(pt.get("zip_filename") or ""),
                    "size_bytes": int(pt.get("size_bytes") or 0),
                    "downloaded": bool(pt.get("downloaded")),
                    "expired": is_exp,
                })
            if alive == 0:
                st = "expired"
            else:
                has_zip = True
        else:
            zp = str(res.get("zip_path") or "")
            exp = float(res.get("ticket_exp") or 0.0)
            if not zp or not Path(zp).is_file() or (exp > 0 and now > exp):
                st = "expired"
            else:
                has_zip = True
    return JSONResponse({
        "status": st,
        "zip_filename": res.get("zip_filename"),
        "download_ticket": None,
        "has_zip": has_zip,
        "parts": parts_out,
        "error": job.get("error") or "",
        "scan_failed": bool(res.get("scan_failed")),
        "scope": res.get("scope") or "",
    })


def _mark_zip_part_state(job_id: str, part_num: int, *, completed: bool) -> None:
    """Z02: Releases in_flight lock; on completion invalidates ticket and shortens cleanup TTL to 120s."""
    with db_tx() as conn:
        row = conn.execute("SELECT result_json FROM jobs_queue WHERE job_id=?", (job_id,)).fetchone()
        if not row:
            return
        res = json.loads(row["result_json"] or "{}")
        now = time.time()
        parts = res.get("parts")
        if isinstance(parts, list) and parts:
            for pt in parts:
                if isinstance(pt, dict) and int(pt.get("part") or 1) == part_num:
                    pt["in_flight"] = False
                    if completed:
                        pt["downloaded"] = True
                        pt.pop("ticket", None)
                        pt["ticket_exp"] = min(float(pt.get("ticket_exp") or (now + 120)), now + 120)
                    break
        else:
            res["in_flight"] = False
            if completed:
                res.pop("ticket", None)
                orig_exp = float(res.get("ticket_exp") or (now + 120))
                res["ticket_exp"] = min(orig_exp, now + 120)
        conn.execute(
            "UPDATE jobs_queue SET result_json=?, finished_at=? WHERE job_id=?",
            (json.dumps(res, ensure_ascii=False), now, job_id),
        )


def _find_zip_part_meta(res: dict, part_num: int) -> dict | None:
    parts = res.get("parts")
    if isinstance(parts, list) and parts:
        for pt in parts:
            if isinstance(pt, dict) and int(pt.get("part") or 1) == part_num:
                return pt
        return None
    if part_num == 1 and res.get("zip_path"):
        return {
            "part": 1,
            "total": 1,
            "zip_path": res.get("zip_path"),
            "zip_filename": res.get("zip_filename"),
            "ticket": res.get("ticket"),
            "ticket_exp": res.get("ticket_exp"),
            "expired": False,
        }
    return None


def _verify_zip_job_grant(job_row: dict) -> tuple[bool, str]:
    owner_uid = str(job_row.get("user_id") or "").strip()
    owner_name = str(job_row.get("username") or "").strip()
    ident = get_user_identity(owner_uid or owner_name)
    if not ident.get("exists"):
        return False, "Account no longer exists"
    if is_downloaders_only():
        if not ident.get("has_local_auth"):
            return False, "Local account disabled"
    else:
        if not ident.get("is_admin") and (not ident.get("sso_enabled") or ident.get("sso_explicitly_blocked")):
            return False, "Account SSO disabled"
    payload = json.loads(job_row.get("payload_json") or "{}")
    g_uid = str(payload.get("grant_user_id") or "")
    g_av = payload.get("grant_auth_version")
    if not g_uid or g_av is None:
        return False, "Legacy job lacks bound grant; re-create download."
    if ident.get("user_id") != g_uid:
        return False, "User identity mismatch"
    if int(ident.get("auth_version") or 0) != int(g_av):
        return False, "Download grant revoked after credential/access change"
    return True, ""


@router.post("/api/tidal/zip/{job_id}/prepare-cookie")
def tidal_zip_prepare_cookie(
    job_id: str,
    part: int = 1,
    request: Request = None,
    user: dict = Depends(check_auth),
) -> JSONResponse:
    if not _JOB_ID_RE.match(job_id):
        raise HTTPException(status_code=400, detail="Invalid job_id")
    _maybe_cleanup_expired_zip_jobs()
    job = get_job(job_id)
    if not job or (str(job.get("user_id") or "") != str(user["user_id"]) and not user["is_admin"]):
        raise HTTPException(status_code=404, detail="Job not found")
    if job["status"] not in ("ready", "downloading"):
        raise HTTPException(status_code=404, detail="ZIP is not ready or expired")
    ok_grant, grant_err = _verify_zip_job_grant(job)
    if not ok_grant:
        raise HTTPException(status_code=403, detail=grant_err)
    part_num = max(1, int(part))
    fresh_ticket = secrets.token_urlsafe(24)
    now = time.time()
    with db_tx() as conn:
        jrow = conn.execute("SELECT result_json FROM jobs_queue WHERE job_id=?", (job_id,)).fetchone()
        if not jrow:
            raise HTTPException(status_code=404, detail="Job not found")
        res = json.loads(jrow["result_json"] or "{}")
        pt = _find_zip_part_meta(res, part_num)
        if not pt or pt.get("expired") or not pt.get("zip_path"):
            raise HTTPException(status_code=404, detail="ZIP part missing or expired")
        zp_p = Path(str(pt["zip_path"]))
        if not zp_p.is_file() or not is_path_inside(zp_p, ZIP_ROOT):
            raise HTTPException(status_code=404, detail="ZIP part missing or expired")
        if pt.get("in_flight"):
            raise HTTPException(status_code=409, detail="This ZIP part is already being downloaded.")
        if float(pt.get("ticket_exp") or 0.0) and now > float(pt["ticket_exp"]):
            raise HTTPException(status_code=404, detail="ZIP part expired")
        parts_list = res.get("parts")
        if isinstance(parts_list, list) and parts_list:
            for item in parts_list:
                if isinstance(item, dict) and int(item.get("part") or 1) == part_num:
                    item["ticket"] = fresh_ticket
                    break
        else:
            res["ticket"] = fresh_ticket
        conn.execute("UPDATE jobs_queue SET result_json=? WHERE job_id=?", (json.dumps(res, ensure_ascii=False), job_id))

    prefix = (request.headers.get("x-forwarded-prefix") or "").strip().rstrip("/") if request else ""
    if prefix and not _PREFIX_RE.fullmatch(prefix):
        prefix = ""
    is_https = bool(request and ((request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower() == "https" or request.url.scheme == "https"))
    cookie_name = f"dd_zip_{part_num}"
    cookie_path = f"{prefix}/api/tidal/zip/{job_id}"
    resp = JSONResponse({"ok": True, "url": f"./api/tidal/zip/{job_id}?part={part_num}", "zip_filename": pt.get("zip_filename")})
    resp.set_cookie(
        key=cookie_name,
        value=fresh_ticket,
        max_age=900,
        httponly=True,
        samesite="strict",
        secure=is_https,
        path=cookie_path,
    )
    return resp


@router.delete("/api/tidal/zip/{job_id}")
def tidal_zip_delete(job_id: str, part: int = 0, user: dict = Depends(check_auth)) -> JSONResponse:
    if not _JOB_ID_RE.match(job_id):
        raise HTTPException(status_code=400, detail="Invalid job_id")
    with db_tx() as conn:
        row = conn.execute("SELECT user_id, username, status, result_json, job_type, payload_json FROM jobs_queue WHERE job_id=?", (job_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Job not found")
        if str(row["user_id"] or "") != str(user["user_id"]) and not user["is_admin"]:
            raise HTTPException(status_code=403, detail="Forbidden")
        st_val = str(row["status"] or "")
        if st_val not in ("ready", "downloading", "expired", "downloaded"):
            raise HTTPException(status_code=409, detail=f"Cannot delete archive for job in status '{st_val}'")
        res = json.loads(row["result_json"] or "{}")
        parts = res.get("parts")
        if part > 0 and isinstance(parts, list) and parts:
            alive = 0
            for pt in parts:
                if not isinstance(pt, dict):
                    continue
                if int(pt.get("part") or 1) == part:
                    if pt.get("in_flight"):
                        raise HTTPException(status_code=409, detail="Cannot delete ZIP part while download is in progress.")
                    zp = Path(str(pt.get("zip_path") or ""))
                    if zp.is_file() and is_path_inside(zp, ZIP_ROOT):
                        with contextlib.suppress(OSError):
                            zp.unlink()
                    pt["expired"] = True
                    pt["downloaded"] = True
                    pt.pop("ticket", None)
                elif not pt.get("expired"):
                    alive += 1
            if alive == 0:
                _safe_rmtree_job_dir(str(res.get("job_dir") or ""))
                conn.execute("UPDATE jobs_queue SET status='downloaded', result_json=?, finished_at=? WHERE job_id=?", (json.dumps({"status": "downloaded", "parts": []}, ensure_ascii=False), time.time(), job_id))
            else:
                conn.execute("UPDATE jobs_queue SET result_json=? WHERE job_id=?", (json.dumps(res, ensure_ascii=False), job_id))
        else:
            if res.get("in_flight") or (isinstance(parts, list) and any(isinstance(pt, dict) and pt.get("in_flight") for pt in parts)):
                raise HTTPException(status_code=409, detail="Cannot delete archive while download is in progress.")
            _safe_rmtree_job_dir(str(res.get("job_dir") or ""))
            conn.execute("UPDATE jobs_queue SET status='downloaded', result_json=?, finished_at=? WHERE job_id=?", (json.dumps({"status": "downloaded", "parts": []}, ensure_ascii=False), time.time(), job_id))
    return JSONResponse({"ok": True})


@router.get("/api/tidal/zip/{job_id}")
def tidal_zip(job_id: str, part: int = 1, ticket: str = "", request: Request = None):
    if not _JOB_ID_RE.match(job_id):
        raise HTTPException(status_code=400, detail="Invalid job_id")
    part_num = max(1, int(part))
    _maybe_cleanup_expired_zip_jobs()
    cookie_ticket = (request.cookies.get(f"dd_zip_{part_num}") or "").strip() if request else ""
    allow_query_ticket = env_bool("ZIP_ALLOW_QUERY_TICKET", False)
    provided_ticket = cookie_ticket or ((ticket or "").strip() if allow_query_ticket else "")

    with db_tx() as conn:
        row = conn.execute("SELECT * FROM jobs_queue WHERE job_id=?", (job_id,)).fetchone()
        if not row or row["status"] not in ("ready", "downloading"):
            raise HTTPException(status_code=404, detail="ZIP is not ready or expired")
        ok_grant, grant_err = _verify_zip_job_grant(dict(row))
        if not ok_grant:
            raise HTTPException(status_code=401, detail=grant_err)
        res = json.loads(row["result_json"] or "{}")
        pt = _find_zip_part_meta(res, part_num)
        if not pt or pt.get("expired"):
            raise HTTPException(status_code=404, detail="ZIP part is not ready or expired")
        expected = str(pt.get("ticket") or "")
        exp = float(pt.get("ticket_exp") or 0.0)
        if not provided_ticket or not expected or not secrets.compare_digest(provided_ticket, expected) or time.time() > exp:
            raise HTTPException(status_code=401, detail="Invalid or expired download ticket")
        if pt.get("in_flight"):
            raise HTTPException(status_code=409, detail="This ZIP part is already being downloaded.")
        zip_path = Path(str(pt["zip_path"]))
        if not zip_path.is_file() or not is_path_inside(zip_path, ZIP_ROOT):
            raise HTTPException(status_code=404, detail="ZIP file missing")
        file_size = zip_path.stat().st_size
        parts_list = res.get("parts")
        if isinstance(parts_list, list) and parts_list:
            for item in parts_list:
                if isinstance(item, dict) and int(item.get("part") or 1) == part_num:
                    item["in_flight"] = True
                    break
        else:
            res["in_flight"] = True
        conn.execute(
            "UPDATE jobs_queue SET status='downloading', result_json=? WHERE job_id=?",
            (json.dumps(res, ensure_ascii=False), job_id),
        )

    zip_filename = str(pt.get("zip_filename") or zip_path.name)
    ascii_fallback = re.sub(r'[^\x20-\x7E]+|[;"\\]', "_", zip_filename)

    def _iter_zip():
        sent = 0
        completed = False
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        try:
            fd = os.open(str(zip_path), flags)
            with os.fdopen(fd, "rb") as fh:
                if not stat.S_ISREG(os.fstat(fh.fileno()).st_mode):
                    raise HTTPException(status_code=404, detail="Invalid archive file")
                while True:
                    chunk = fh.read(1024 * 1024)
                    if not chunk:
                        break
                    sent += len(chunk)
                    yield chunk
            completed = (sent == file_size)
        finally:
            _mark_zip_part_state(job_id, part_num, completed=completed)

    media_types = {
        ".zip": "application/zip",
        ".mkv": "video/x-matroska",
        ".mp4": "video/mp4",
        ".m4v": "video/x-m4v",
        ".webm": "video/webm",
        ".mov": "video/quicktime",
        ".m4a": "audio/mp4",
        ".mp3": "audio/mpeg",
        ".opus": "audio/opus",
        ".ogg": "audio/ogg",
        ".flac": "audio/flac",
        ".wav": "audio/wav",
    }
    eff_media_type = media_types.get(zip_path.suffix.lower(), "application/octet-stream")
    return StreamingResponse(
        _iter_zip(),
        media_type=eff_media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{ascii_fallback}"; filename*=UTF-8\'\'{quote(zip_filename)}',
            "Content-Length": str(file_size),
        },
    )


# --- Admin & Debug ---

_ND_SYNC_LOCK = threading.Lock()
_ND_SYNC_LAST: dict[str, float] = {}


def _sync_navidrome_users_into_db(nd_token: str) -> None:
    if not nd_token:
        return
    tok_h = hashlib.sha256(nd_token.encode("utf-8", errors="ignore")).hexdigest()[:16]
    now_m = time.monotonic()
    with _ND_SYNC_LOCK:
        last_ts = _ND_SYNC_LAST.get(tok_h, 0.0)
        if (now_m - last_ts) < 30.0:
            return
        if len(_ND_SYNC_LAST) > 128:
            _ND_SYNC_LAST.clear()
        _ND_SYNC_LAST[tok_h] = now_m
    inst_key = get_nd_instance_key()
    code, items = _nd_api_json("/api/user", nd_token, timeout=5)
    if code == 200 and isinstance(items, list):
        for it in items:
            un = str(it.get("userName") or "").strip()
            ext_id = str(it.get("id") or "").strip()
            if not un:
                continue
            try:
                ensure_user(
                    un,
                    nd_instance_key=inst_key if ext_id else "",
                    nd_external_id=ext_id,
                    allow_legacy_bind=bool(ext_id),
                    is_admin=bool(it.get("isAdmin")),
                )
            except (PermissionError, ValueError) as exc:
                log_msg(f"[W01] Skipped Navidrome user sync conflict for '{un}': {exc}", level="WARN")


@router.get("/api/admin/overview")
def admin_overview(admin: dict = Depends(check_admin)) -> JSONResponse:
    if not is_downloaders_only():
        _sync_navidrome_users_into_db(admin.get("nd_token") or "")

    nd_user_libs = discover_navidrome_user_libraries() if not is_downloaders_only() else {}
    users_list = []
    for u in list_users():
        st = get_user_storage(u["username"])
        st.pop("nc_occ_cmd", None)
        ext_id = str(u.get("nd_external_id") or "")
        users_list.append({
            "user_id": str(u["user_id"]),
            "username": u["username"],
            "nd_external_id": ext_id,
            "nd_libraries": nd_user_libs.get(ext_id, []) if ext_id else [],
            "is_admin": bool(u["is_admin"]),
            "sso_enabled": bool(u["sso_enabled"]),
            "sso_explicitly_blocked": bool(u.get("sso_explicitly_blocked")),
            "service_active": bool(u["service_active"]),
            "quota_gb": float(u["quota_gb"]) if u.get("quota_gb") is not None else 5.0,
            "last_run_at": float(u["last_run_at"]),
            "last_run_status": u["last_run_status"],
            "playlist_params": resolve_effective_playlist_params(u),
            "raw_pl_total_tracks": u.get("pl_total_tracks"),
            "raw_pl_max_per_artist": u.get("pl_max_per_artist"),
            "raw_pl_local_pct": u.get("pl_local_pct"),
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
        "playlist_schedule": None if is_downloaders_only() else get_playlist_schedule_status(),
        "zip_limits": get_server_zip_limits(),
        "ytdlp_status": _read_ytdlp_status(),
        "ytdlp_limits": get_ytdlp_limits(),
        "jobs_retention": get_jobs_retention_settings(),
        "dedup_settings": get_dedup_settings(probe_fs=True, force_probe=False),
        "yamdl_allow_private_proxy": yamdl_mod.is_private_proxy_allowed(),
        "zip_usage": (lambda b, f: {"used_mb": round(b / (1024 * 1024), 1), "files": f})(*_dir_usage_stats(ZIP_ROOT)),
        "users": users_list,
        "jobs": [
            {
                "job_id": str(j.get("job_id") or ""),
                "username": str(j.get("username") or ""),
                "job_type": str(j.get("job_type") or ""),
                "status": str(j.get("status") or ""),
                "progress_pct": float(j.get("progress_pct") or 0.0),
                "created_at": float(j.get("created_at") or 0.0),
            }
            for j in list_jobs(limit=25)
        ],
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
    _try_update_env_keys({"MB_PREFETCH_INTERVAL_HOURS": val_str})
    log_msg(f"Admin updated MusicBrainz prefetch interval to {val_str}h")
    return JSONResponse({"ok": True, "mb_prefetch": _get_prefetch_status()})


@router.post("/api/admin/prefetch/run")
def admin_run_prefetch_now(_: dict = Depends(check_admin)) -> JSONResponse:
    require_full_mode()
    prefetch_lock = Path(env_str("MB_PREFETCH_LOCK", str(STATE_DIR / "mb_prefetch.lock")))
    lock_info = get_lock_info(prefetch_lock)
    if lock_info.get("held"):
        raise HTTPException(
            status_code=409,
            detail=f"Prefetch lock is busy ({lock_info.get('holder') or 'mb_prefetch'}). Try again shortly.",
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
    py_bin = str(venv_py) if venv_py.is_file() else sys.executable
    try:
        proc = subprocess.Popen(
            [py_bin, "-u", str(SCRIPT_DIR / "mb_prefetch.py"), "--force"],
            cwd=str(SCRIPT_DIR),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        threading.Thread(target=proc.wait, daemon=True).start()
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
    _try_update_env_keys({"NEXTCLOUD_ENABLED": en_val, "NEXTCLOUD_OCC_CMD": cmd_val})
    warnings: list[str] = []
    ok_rt, rt_msg = check_occ_runtime_compatibility(cmd_val)
    if not ok_rt:
        warnings.append(rt_msg)
    for prof_name, prof_cmd in clean_profs.items():
        ok_prt, prt_msg = check_occ_runtime_compatibility(prof_cmd)
        if not ok_prt:
            warnings.append(f"Profile '{prof_name}': {prt_msg}")
    log_msg(f"Admin updated global Nextcloud OCC (enabled={en_val}, profiles={len(clean_profs)}, warnings={len(warnings)})")
    return JSONResponse({"ok": True, "enabled": en_val == "1", "occ_cmd": cmd_val, "profiles": clean_profs, "warnings": warnings})


@router.get("/api/admin/jobs")
def admin_all_jobs(limit: int = 200, _: dict = Depends(check_admin)) -> JSONResponse:
    lim = max(1, min(int(limit), 300))
    conn = get_conn()
    try:
        j_rows = conn.execute(
            "SELECT * FROM jobs_queue ORDER BY created_at DESC LIMIT ?",
            (lim,),
        ).fetchall()
        c_rows = conn.execute(
            "SELECT job_id, COUNT(*) AS cnt FROM job_files WHERE status IN ('conflict', 'io_error') GROUP BY job_id"
        ).fetchall()
        conflict_map = {str(r["job_id"]): int(r["cnt"]) for r in c_rows}
    finally:
        conn.close()

    out: list[dict] = []
    for r in j_rows:
        jid = str(r["job_id"])
        st = str(r["status"] or "")
        jtype = str(r["job_type"] or "")
        stage = str(r["progress_stage"] or st)
        payload = _safe_json_dict(r["payload_json"])
        target = str(payload.get("target") or payload.get("scope") or "")
        prov = str(payload.get("provider") or "")
        url_val = str(payload.get("url") or "")
        detail = str(r["progress_detail"] or "")
        err = str(r["error"] or "")

        parts = [jtype]
        if prov:
            parts.append(prov)
        if target:
            parts.append(f"→ {target}")
        if detail and detail != st:
            parts.append(detail)
        elif url_val:
            parts.append(redact_secrets(url_val))
        if err:
            parts.append(f"ERR: {err}")
        display_task = " | ".join(parts)

        can_stop = False
        stop_reason = ""
        if st in ("queued", "awaiting_lossy_confirm"):
            can_stop = True
        elif st == "running":
            if jtype == "provider_download":
                if stage in ("scanning_nc", "done", "ready", "cancelling"):
                    stop_reason = f"Unsafe to stop during '{stage}'"
                else:
                    can_stop = True
            else:
                stop_reason = f"Cannot stop active '{jtype}' mid-execution"
        else:
            stop_reason = f"Already in '{st}' state"

        can_delete = st in TERMINAL_JOB_STATUSES
        delete_reason = "" if can_delete else f"Cannot delete active/live job ('{st}')"
        conf_cnt = conflict_map.get(jid, 0)
        if can_delete and conf_cnt > 0:
            delete_reason = f"{conf_cnt} file conflict(s) preserved in job_files"

        out.append({
            "job_id": jid,
            "username": str(r["username"] or r["user_id"] or ""),
            "job_type": jtype,
            "status": st,
            "progress_pct": round(float(r["progress_pct"] or 0.0), 1),
            "display_task": display_task,
            "can_stop": can_stop,
            "stop_reason": stop_reason,
            "can_delete": can_delete,
            "delete_reason": delete_reason,
            "conflict_files_count": conf_cnt,
            "created_at": float(r["created_at"] or 0.0),
        })

    if not is_downloaders_only():
        for wj in list_warmup_jobs(username=None, limit=lim):
            st = str(wj.get("status") or "")
            can_stop = st in ("queued", "running")
            stop_reason = "" if can_stop else f"Already in '{st}' state"
            can_delete = st in TERMINAL_JOB_STATUSES
            delete_reason = "" if can_delete else f"Cannot delete active job ('{st}')"
            src = str(wj.get("source") or "text")
            det = f"lb_warmup ({src}) | {wj.get('submitted_items', 0)}/{wj.get('total_items', 0)} ok, {wj.get('failed_items', 0)} err"
            if wj.get("error"):
                det += f" | ERR: {wj['error']}"
            out.append({
                "job_id": str(wj["job_id"]),
                "username": str(wj.get("username") or ""),
                "job_type": "lb_warmup",
                "status": st,
                "progress_pct": float(wj.get("progress_pct") or 0.0),
                "display_task": det,
                "can_stop": can_stop,
                "stop_reason": stop_reason,
                "can_delete": can_delete,
                "delete_reason": delete_reason,
                "conflict_files_count": 0,
                "created_at": float(wj.get("created_at") or 0.0),
            })

    out.sort(key=lambda x: float(x.get("created_at") or 0.0), reverse=True)
    return JSONResponse({
        "jobs": out[:lim],
        "job_types": ["discovery_run", "weekly_sync", "provider_download", "nextcloud_scan", "lb_warmup"],
    })


@router.delete("/api/admin/jobs/{job_id}")
def admin_delete_job(job_id: str, admin: dict = Depends(check_admin)) -> JSONResponse:
    jid = (job_id or "").strip()
    if jid.startswith("lbw_"):
        if is_downloaders_only():
            raise HTTPException(status_code=409, detail=tr("standalone_disabled"))
        with db_tx() as conn:
            row = conn.execute("SELECT status FROM lb_warmup_jobs WHERE job_id=?", (jid,)).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Warm-up job not found")
            st = str(row["status"] or "")
            if st not in TERMINAL_JOB_STATUSES:
                raise HTTPException(status_code=409, detail=f"Cannot delete active warm-up job ('{st}'). Stop it first.")
            conn.execute("DELETE FROM lb_warmup_jobs WHERE job_id=?", (jid,))
        log_msg(f"Admin deleted warm-up job record {jid}", user=admin["username"])
        return JSONResponse({"ok": True, "job_id": jid})

    if not _JOB_ID_RE.match(jid):
        raise HTTPException(status_code=400, detail="Invalid job_id")

    job_dir_to_clean = ""
    with db_tx() as conn:
        row = conn.execute("SELECT status, result_json FROM jobs_queue WHERE job_id=?", (jid,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Job not found")
        st = str(row["status"] or "")
        if st not in TERMINAL_JOB_STATUSES:
            raise HTTPException(status_code=409, detail=f"Cannot delete job in active/live status '{st}'")
        with contextlib.suppress(Exception):
            res_obj = json.loads(row["result_json"] or "{}")
            if isinstance(res_obj, dict):
                job_dir_to_clean = str(res_obj.get("job_dir") or "")
        conn.execute("DELETE FROM job_files WHERE job_id=? AND status NOT IN ('conflict', 'io_error')", (jid,))
        conn.execute("DELETE FROM jobs_queue WHERE job_id=?", (jid,))

    if job_dir_to_clean:
        _safe_rmtree_job_dir(job_dir_to_clean)
    log_msg(f"Admin deleted job history record {jid}", user=admin["username"])
    return JSONResponse({"ok": True, "job_id": jid})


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
    force_setup_storage: str | None = Form(None),
    admin: dict = Depends(check_admin),
) -> JSONResponse:
    target = username.strip()
    if not target:
        raise HTTPException(status_code=400, detail="Username required")
    if quota_gb is not None and (not math.isfinite(quota_gb) or quota_gb < 0 or quota_gb > 100000):
        raise HTTPException(status_code=400, detail="quota_gb must be a finite number between 0 and 100000")
    for nc_val in (nc_path_music, nc_path_discovery, nc_path_various, nc_path_various_albums):
        if nc_val is not None:
            ok_np, np_err = validate_nc_path(nc_val.strip())
            if not ok_np:
                raise HTTPException(status_code=400, detail=np_err)

    prev_target = get_user(target)
    if not prev_target:
        raise HTTPException(status_code=404, detail=f"User '{target}' not found")
    if not is_downloaders_only() and prev_target.get("is_admin") and sso_enabled is not None and (sso_enabled not in ("1", "true", "on")):
        raise HTTPException(status_code=400, detail="Cannot disable SSO for a Navidrome administrator account.")

    trusted_profiles = get_trusted_occ_profiles()
    if nc_occ_profile is not None and nc_occ_profile.strip() and nc_occ_profile.strip() not in trusted_profiles:
        raise HTTPException(status_code=400, detail=f"Unknown trusted OCC profile: {nc_occ_profile.strip()}")

    cur_st = get_user_storage(target)
    mr = (music_root if music_root is not None else cur_st.get("music_root", "")).strip()
    dd = (discovery_dir if discovery_dir is not None else cur_st.get("discovery_dir", "")).strip()
    vd = (various_dir if various_dir is not None else cur_st.get("various_dir", "")).strip()
    vad = (various_albums_dir if various_albums_dir is not None else cur_st.get("various_albums_dir", "")).strip()
    paths_changed = (
        mr != str(cur_st.get("music_root") or "").strip()
        or dd != str(cur_st.get("discovery_dir") or "").strip()
        or vd != str(cur_st.get("various_dir") or "").strip()
        or vad != str(cur_st.get("various_albums_dir") or "").strip()
    )
    force_st = (force_setup_storage in ("1", "true", "on"))
    path_fields_given = any(x is not None and x.strip() != "" for x in (music_root, discovery_dir, various_dir, various_albums_dir))
    should_setup_storage = bool(
        (force_st and mr and dd and vd and vad)
        or (path_fields_given and (paths_changed or not bool(cur_st.get("dirs_confirmed"))))
    )
    nc_fields_given = any(x is not None for x in (nextcloud_enabled, nc_occ_profile, nc_path_music, nc_path_discovery, nc_path_various, nc_path_various_albums))

    validated_storage: dict | None = None
    if should_setup_storage:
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
        en_flag = sso_enabled in ("1", "true", "on")
        prof_kwargs["sso_enabled"] = en_flag
        prof_kwargs["sso_explicitly_blocked"] = not en_flag
    if service_active is not None:
        prof_kwargs["service_active"] = service_active in ("1", "true", "on")
    if quota_gb is not None:
        prof_kwargs["quota_gb"] = quota_gb
    if pl_total_tracks is not None and pl_total_tracks.strip() != "":
        raw_pt = pl_total_tracks.strip()
        if raw_pt.lower() in ("default", "null", "none"):
            prof_kwargs["pl_total_tracks"] = None
        else:
            try:
                v_tot = int(raw_pt)
            except ValueError:
                raise HTTPException(status_code=400, detail="pl_total_tracks must be an integer")
            if v_tot < 1:
                raise HTTPException(status_code=400, detail="pl_total_tracks must be >= 1")
            prof_kwargs["pl_total_tracks"] = v_tot
    if pl_max_per_artist is not None and pl_max_per_artist.strip() != "":
        raw_pa = pl_max_per_artist.strip()
        if raw_pa.lower() in ("default", "null", "none"):
            prof_kwargs["pl_max_per_artist"] = None
        else:
            try:
                v_art = int(raw_pa)
            except ValueError:
                raise HTTPException(status_code=400, detail="pl_max_per_artist must be an integer")
            if v_art < 0:
                raise HTTPException(status_code=400, detail="pl_max_per_artist must be >= 0")
            prof_kwargs["pl_max_per_artist"] = v_art
    if pl_local_pct is not None and pl_local_pct.strip() != "":
        raw_pl = pl_local_pct.strip()
        if raw_pl.lower() in ("default", "null", "none"):
            prof_kwargs["pl_local_pct"] = None
        else:
            try:
                v_loc = int(raw_pl)
            except ValueError:
                raise HTTPException(status_code=400, detail="pl_local_pct must be an integer")
            if v_loc < 0 or v_loc > 100:
                raise HTTPException(status_code=400, detail="pl_local_pct must be 0..100")
            prof_kwargs["pl_local_pct"] = v_loc

    prev_sso = bool(prev_target.get("sso_enabled"))
    prev_active = bool(prev_target.get("service_active"))
    sso_report: dict | None = None
    new_auth_ver = 0
    t_uid = str(prev_target["user_id"])
    with db_tx() as conn:
        update_user_profile(target, conn=conn, **prof_kwargs)
        t_uid = resolve_user_id(target, conn=conn)
        running_dl_ids: list[str] = []
        if prof_kwargs.get("sso_enabled") is False:
            new_auth_ver = increment_user_auth_version(t_uid or target, conn=conn)
            sso_report = cancel_user_background_jobs(
                t_uid or target,
                reason=f"SSO disabled by admin '{admin['username']}'",
                conn=conn,
            )
            if t_uid:
                r_rows = conn.execute(
                    "SELECT job_id FROM jobs_queue WHERE user_id=? AND job_type='provider_download' AND status='running'",
                    (t_uid,),
                ).fetchall()
                running_dl_ids = [str(r["job_id"]) for r in r_rows]
                for r_jid in running_dl_ids:
                    mark_job_cancel_requested(r_jid, conn=conn)
        elif prof_kwargs.get("service_active") is False and t_uid:
            cancel_user_background_jobs(
                t_uid,
                reason=f"Service paused by admin '{admin['username']}'",
                job_types=("discovery_run", "weekly_sync"),
                conn=conn,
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

    revoked_pairing = 0
    revoked_web_sess = 0
    if prof_kwargs.get("sso_enabled") is False:
        revoked_pairing = gamdl_mod.revoke_pairing_tokens(t_uid or target)
        revoked_web_sess = revoke_all_web_sessions(t_uid or target)
        _cancel_provider_auth_flows(t_uid or target)
        signalled_running = 0
        for r_jid in running_dl_ids:
            if request_job_cancel(r_jid):
                signalled_running += 1
        if sso_report is not None:
            sso_report["revoked_web_sessions"] = revoked_web_sess
            sso_report["cancelled_running_ids"] = running_dl_ids
            sso_report["signalled_running"] = signalled_running
            sso_report["total"] = int(sso_report.get("total") or 0) + len(running_dl_ids)
        if sso_report is not None:
            sso_report["revoked_pairing_tokens"] = revoked_pairing
            sso_report["auth_version"] = new_auth_ver
            sso_report["prev_sso_enabled"] = prev_sso
            sso_report["new_sso_enabled"] = False
            sso_report["prev_service_active"] = prev_active
            sso_report["new_service_active"] = bool(prof_kwargs.get("service_active", prev_active))
    if nc_fields_given or validated_storage is not None:
        invalidate_nc_url_cache()
    if not is_downloaders_only() and prof_kwargs.get("service_active") is True and not prev_target.get("service_active"):
        _request_mb_prefetch_for_user(t_uid)

    if prof_kwargs.get("sso_enabled") is False and sso_report is not None:
        log_msg(
            f"[SSO DISABLED] admin='{admin['username']}' -> target='{target}' ({t_uid[:8]}): "
            f"sso={int(prev_sso)}->0, service_active={int(prev_active)}->{int(sso_report['new_service_active'])}, "
            f"auth_version={new_auth_ver}, revoked_web_sessions={revoked_web_sess}, revoked_pairing={revoked_pairing}, "
            f"cancelled_total={sso_report['total']} "
            f"(jobs_queue={sso_report['jobs_queue_by_type']}, job_ids={sso_report['job_ids']}, "
            f"lb_warmup={sso_report['lb_warmup_count']}, warmup_ids={sso_report['lb_warmup_ids']}). "
            f"Files, storage config, and encrypted provider sessions preserved.",
            level="WARN",
            user=target,
        )
    else:
        log_msg(f"Admin '{admin['username']}' updated user config for '{target}'", user=target)
    return JSONResponse({"ok": True, "sso_report": sso_report})


@router.post("/api/admin/user/bind-nd-id")
def admin_bind_nd_id(
    username: str = Form(...),
    nd_external_id: str = Form(...),
    force: str = Form("0"),
    admin: dict = Depends(check_admin),
) -> JSONResponse:
    require_full_mode()
    inst_key = get_nd_instance_key()
    try:
        row = admin_bind_user_nd_identity(
            username.strip(),
            inst_key,
            nd_external_id.strip(),
            force=(force in ("1", "true", "on")),
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    log_msg(
        f"[ADMIN BIND] admin='{admin['username']}' bound '{row['username']}' ({str(row['user_id'])[:8]}) "
        f"to Navidrome external_id='{row['nd_external_id']}' (force={force in ('1', 'true', 'on')})",
        level="WARN",
        user=str(row["username"]),
    )
    return JSONResponse({
        "ok": True,
        "user_id": str(row["user_id"]),
        "username": str(row["username"]),
        "nd_external_id": str(row["nd_external_id"]),
    })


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
        f"Python: {sys.version.split()[0]}",
        f"Debug logging: {is_debug_enabled()}",
        f"MB cache entries: {count_mb_cache()}",
        f"Apple ISRC cache entries: {count_apple_isrc_cache()}",
        f"MB prefetch: {_get_prefetch_status()}",
        f"Lock state: {get_lock_info(LOCK_FILE)}",
        f"Worker state: {get_worker_status()}",
        f"Nextcloud public URL (admin): {nc_diag_url or '(not detected)'}",
        f"systemd NoNewPrivs: {is_no_new_privs_active()}",
    ]
    glob_occ = get_setting("global_nc_occ_cmd", "") or env_str("NEXTCLOUD_OCC_CMD", "")
    ok_occ_rt, occ_rt_msg = check_occ_runtime_compatibility(glob_occ)
    if not ok_occ_rt:
        lines.append(f"[WARN O04] {occ_rt_msg}")
    ro_roots: list[str] = []
    for u_d in list_users():
        st_d = get_user_storage(u_d["user_id"])
        mr_d = str(st_d.get("music_root") or "").strip()
        if mr_d:
            mr_p = Path(mr_d)
            ex = mr_p.exists()
            wr = os.access(mr_p, os.W_OK) if ex else False
            lines.append(f"Storage {u_d['username']}: root={mr_d} exists={ex} writable={wr}")
            if ex and not wr:
                ro_roots.append(mr_d)
    if ro_roots:
        lines.append(f"[HINT] Add missing music roots to systemd ReadWritePaths: {' '.join(sorted(set(ro_roots)))}")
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


_README_PATH = SCRIPT_DIR / "README.md"
_MAX_LOGIN_BODY_BYTES = 16 * 1024
_MAX_WARMUP_UPLOAD_BYTES = 6 * 1024 * 1024
_MAX_GAMDL_IMPORT_BYTES = max(1 * 1024 * 1024, gamdl_mod.MAX_AUTH_STATE_BYTES + 256 * 1024)
_MAX_YTDLP_COOKIES_BODY_BYTES = 3 * 1024 * 1024
_MAX_MULTIPART_BODY_BYTES = 20 * 1024 * 1024
_MAX_REGULAR_BODY_BYTES = 2 * 1024 * 1024


class _BodyTooLargeError(Exception):
    def __init__(self, limit_bytes: int):
        self.limit_bytes = limit_bytes


def _extract_body_too_large(exc: BaseException) -> _BodyTooLargeError | None:
    if isinstance(exc, _BodyTooLargeError):
        return exc
    sub = getattr(exc, "exceptions", None)
    if sub:
        for child in sub:
            found = _extract_body_too_large(child)
            if found is not None:
                return found
    return None


def _max_body_bytes_for_route(norm_path: str, is_multipart: bool) -> int:
    if norm_path == "/api/auth/login":
        return _MAX_LOGIN_BODY_BYTES
    if norm_path == "/api/lb/warmup/upload":
        return _MAX_WARMUP_UPLOAD_BYTES
    if norm_path == "/api/providers/gamdl/auth/import":
        return _MAX_GAMDL_IMPORT_BYTES
    if norm_path == "/api/providers/ytdlp/cookies":
        return _MAX_YTDLP_COOKIES_BODY_BYTES
    return _MAX_MULTIPART_BODY_BYTES if is_multipart else _MAX_REGULAR_BODY_BYTES
_CSP_HEADER = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "connect-src 'self'; "
    "object-src 'none'; "
    "frame-ancestors 'none'; "
    "base-uri 'none'; "
    "form-action 'self'"
)


@router.get("/api/docs/readme")
def get_readme_docs(lang: str = "", user: dict = Depends(check_auth)) -> JSONResponse:
    return get_doc_file(path="README.md", lang=lang, user=user)


_ALLOWED_DOC_FILES: dict[str, dict] = {
    "README.md": {"candidates": ("README.md",), "kind": "md", "title_en": "User Guide (README.md)", "title_ru": "Инструкция (README.md)"},
    "SECURITY.md": {"candidates": ("SECURITY.md",), "kind": "md", "title_en": "Security Policy (SECURITY.md)", "title_ru": "Политика безопасности (SECURITY.md)"},
    "docs/DOCUMENTATION_EN.md": {"candidates": ("docs/DOCUMENTATION_EN.md",), "kind": "md", "title_en": "Technical Docs (EN)", "title_ru": "Техническая документация (EN)"},
    "docs/DOCUMENTATION_RU.md": {"candidates": ("docs/DOCUMENTATION_RU.md",), "kind": "md", "title_en": "Technical Docs (RU)", "title_ru": "Техническая документация (RU)"},
    "docs/COOKIES_GUIDE_EN.md": {"candidates": ("docs/COOKIES_GUIDE_EN.md",), "kind": "md", "title_en": "How to Export cookies.txt", "title_ru": "Как получить cookies.txt (EN)"},
    "docs/COOKIES_GUIDE_RU.md": {"candidates": ("docs/COOKIES_GUIDE_RU.md",), "kind": "md", "title_en": "How to Export cookies.txt (RU)", "title_ru": "Как получить cookies.txt"},
    "docs/DEEZER_ARL_EN.md": {"candidates": ("docs/DEEZER_ARL_EN.md",), "kind": "md", "title_en": "How to Get Deezer ARL", "title_ru": "Как получить Deezer ARL (EN)"},
    "docs/DEEZER_ARL_RU.md": {"candidates": ("docs/DEEZER_ARL_RU.md",), "kind": "md", "title_en": "How to Get Deezer ARL (RU)", "title_ru": "Как получить Deezer ARL"},
    "docs/QOBUZ_AUTH_EN.md": {"candidates": ("docs/QOBUZ_AUTH_EN.md",), "kind": "md", "title_en": "How to Get Qobuz Token", "title_ru": "Как получить токен Qobuz (EN)"},
    "docs/QOBUZ_AUTH_RU.md": {"candidates": ("docs/QOBUZ_AUTH_RU.md",), "kind": "md", "title_en": "How to Get Qobuz Token (RU)", "title_ru": "Как получить токен Qobuz"},
    "LICENSE": {"candidates": ("LICENSE",), "kind": "text", "title_en": "License (LICENSE)", "title_ru": "Лицензия (LICENSE)"},
    "licenses/streamrip.txt": {"candidates": ("licenses/streamrip.txt",), "kind": "text", "title_en": "streamrip License (GPL-3.0)", "title_ru": "Лицензия streamrip (GPL-3.0)"},
    "licenses/yt-dlp.txt": {"candidates": ("licenses/yt-dlp.txt",), "kind": "text", "title_en": "yt-dlp License (Unlicense)", "title_ru": "Лицензия yt-dlp (Unlicense)"},
    "licenses/ytmusicapi.txt": {"candidates": ("licenses/ytmusicapi.txt",), "kind": "text", "title_en": "ytmusicapi License (MIT)", "title_ru": "Лицензия ytmusicapi (MIT)"},
    "licenses/yamdl-native.txt": {"candidates": ("licenses/yamdl-native.txt",), "kind": "text", "title_en": "yamdl_native License (GPL-3.0)", "title_ru": "Лицензия yamdl_native (GPL-3.0)"},
    "licenses/yadal.txt": {"candidates": ("licenses/yadal.txt", "LICENSE-yadal-GPL3.txt"), "kind": "text", "title_en": "yadal License (GPL-3.0)", "title_ru": "Лицензия yadal (GPL-3.0)"},
    "LICENSE-yadal-GPL3.txt": {"candidates": ("LICENSE-yadal-GPL3.txt", "licenses/yadal.txt"), "kind": "text", "title_en": "yadal License (GPL-3.0)", "title_ru": "Лицензия yadal (GPL-3.0)"},
}


def _resolve_doc_lang(req_lang: str, username: str) -> str:
    val = (req_lang or "").strip().lower()
    if val in SUPPORTED_LANGS:
        return val
    u = get_user(username) or {}
    val = (u.get("ui_lang") or get_setting("ui_lang", "") or UI_LANG or "en").strip().lower()
    return val if val in SUPPORTED_LANGS else "en"


def _slice_bilingual_doc(doc_key: str, raw: str, lang: str) -> str:
    if doc_key == "README.md":
        marker = '<a name="-русская-версия"></a>'
        if marker in raw:
            en_part, ru_part = raw.split(marker, 1)
            return ru_part.strip() if lang == "ru" else en_part.strip()
    elif doc_key == "SECURITY.md":
        ru_marker = "# 🇷🇺 Русская версия"
        if ru_marker in raw:
            en_part, ru_part = raw.split(ru_marker, 1)
            if lang == "ru":
                return (ru_marker + "\n" + ru_part).strip()
            return en_part.strip()
    return raw.strip()


@router.get("/api/docs/file")
def get_doc_file(path: str = "README.md", lang: str = "", user: dict = Depends(check_auth)) -> JSONResponse:
    rel_key = (path or "README.md").strip().lstrip("./")
    if rel_key not in _ALLOWED_DOC_FILES:
        raise HTTPException(status_code=404, detail="Document not found or not allowed")
    meta = _ALLOWED_DOC_FILES[rel_key]
    target_path: Path | None = None
    root_resolved = SCRIPT_DIR.resolve()
    for cand in meta["candidates"]:
        p = (SCRIPT_DIR / cand).resolve()
        try:
            p.relative_to(root_resolved)
        except ValueError:
            continue
        if p.is_file() and not p.is_symlink():
            target_path = p
            break
    if target_path is None:
        raise HTTPException(status_code=404, detail=f"File missing on server: {rel_key}")

    eff_lang = _resolve_doc_lang(lang, user["username"])
    raw = target_path.read_text(encoding="utf-8", errors="replace")
    if meta["kind"] == "text":
        content = "```text\n" + raw.rstrip() + "\n```"
    else:
        content = _slice_bilingual_doc(rel_key, raw, eff_lang)
    title = meta["title_ru"] if eff_lang == "ru" else meta["title_en"]
    return JSONResponse({
        "ok": True,
        "path": rel_key,
        "lang": eff_lang,
        "title": title,
        "markdown": content,
    })


app.include_router(router)


@app.middleware("http")
async def prefix_middleware(request: Request, call_next):
    if any(k.lower() in FORBIDDEN_QUERY_SECRET_KEYS for k in request.query_params.keys()):
        return _security_json_response("Secrets must never be passed in URL query parameters", 400)
    prefix = (request.headers.get("x-forwarded-prefix") or "").strip().rstrip("/")
    if prefix and _PREFIX_RE.fullmatch(prefix):
        request.scope["root_path"] = prefix

    # Pre-body auth guard on multipart uploads (byte limits are enforced by _StrictBodyLimitASGI)
    raw_path = request.url.path
    norm_path = (
        raw_path[len(prefix):]
        if (prefix and (raw_path == prefix or raw_path.startswith(prefix + "/")))
        else raw_path
    )
    norm_path = re.sub(r"/+", "/", norm_path).rstrip("/") or "/"
    ctype = (request.headers.get("content-type") or "").lower()
    mw_pair_res = None
    if request.method in ("POST", "PUT", "PATCH") and "multipart/form-data" in ctype and norm_path.startswith("/api/") and norm_path != "/api/auth/login":
        pair_hdr = (request.headers.get("x-pairing-token") or "").strip()
        if norm_path == "/api/providers/gamdl/auth/import" and pair_hdr:
            try:
                _check_pairing_rate_limit(_client_ip(request))
                request.state.pairing_rl_checked = True
            except HTTPException as exc:
                return _security_json_response(str(exc.detail), exc.status_code)
            res_p, err_p = await run_in_threadpool(gamdl_mod.reserve_pairing_token, pair_hdr)
            if not res_p:
                return _security_json_response(f"Invalid or expired pairing token ({err_p})", 401)
            mw_pair_res = res_p
            request.state.pairing_reservation = res_p
        else:
            try:
                await run_in_threadpool(check_auth, request)
            except HTTPException as exc:
                return _security_json_response(str(exc.detail), exc.status_code)

    try:
        response = await call_next(request)
    finally:
        if mw_pair_res is not None:
            gamdl_mod.finalize_pairing_token(mw_pair_res["digest"], consume=True)
    if not norm_path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-store"
    elif "cache-control" not in response.headers:
        response.headers["Cache-Control"] = "public, max-age=3600"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=()"
    response.headers["Content-Security-Policy"] = _CSP_HEADER
    return response


def _security_json_response(detail: str, status_code: int) -> JSONResponse:
    return JSONResponse(
        {"detail": detail},
        status_code=status_code,
        headers={
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Referrer-Policy": "no-referrer",
            "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
            "Content-Security-Policy": _CSP_HEADER,
        },
    )


class _StrictBodyLimitASGI:
    def __init__(self, asgi_app):
        self.asgi_app = asgi_app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await self.asgi_app(scope, receive, send)
            return
        headers = {k.decode("latin1").lower(): v.decode("latin1") for k, v in (scope.get("headers") or [])}
        prefix = headers.get("x-forwarded-prefix", "").strip().rstrip("/")
        if not prefix or not _PREFIX_RE.fullmatch(prefix):
            prefix = ""
        raw_path = scope.get("path") or "/"
        norm_path = (
            raw_path[len(prefix):]
            if (prefix and (raw_path == prefix or raw_path.startswith(prefix + "/")))
            else raw_path
        )
        norm_path = re.sub(r"/+", "/", norm_path).rstrip("/") or "/"
        check_body = scope.get("method") in ("POST", "PUT", "PATCH") and norm_path.startswith("/api/")

        max_bytes = 0
        if check_body:
            ctype = headers.get("content-type", "").lower()
            max_bytes = _max_body_bytes_for_route(norm_path, "multipart/form-data" in ctype)
            cl_hdr = headers.get("content-length")
            if cl_hdr is not None:
                try:
                    cl_int = int(cl_hdr)
                except ValueError:
                    await _security_json_response("Invalid Content-Length header", 400)(scope, receive, send)
                    return
                if cl_int < 0 or cl_int > max_bytes:
                    await _security_json_response(f"Request body exceeds {max_bytes} byte limit", 413)(scope, receive, send)
                    return

        seen_bytes = 0
        limit_hit = False
        response_started = False

        async def _bounded_receive():
            nonlocal seen_bytes, limit_hit
            msg = await receive()
            if msg.get("type") == "http.request":
                seen_bytes += len(msg.get("body") or b"")
                if seen_bytes > max_bytes:
                    limit_hit = True
                    raise _BodyTooLargeError(max_bytes)
            return msg

        async def _tracking_send(message):
            nonlocal response_started
            if message.get("type") == "http.response.start":
                if limit_hit:
                    return
                hdrs = list(message.get("headers") or [])
                existing_keys = {k.lower() for k, _ in hdrs}
                defaults = [
                    (b"cache-control", b"no-store"),
                    (b"x-content-type-options", b"nosniff"),
                    (b"x-frame-options", b"DENY"),
                    (b"referrer-policy", b"no-referrer"),
                    (b"permissions-policy", b"camera=(), microphone=(), geolocation=(), payment=()"),
                    (b"content-security-policy", _CSP_HEADER.encode("latin1")),
                ]
                for dk, dv in defaults:
                    if dk not in existing_keys:
                        hdrs.append((dk, dv))
                message = dict(message)
                message["headers"] = hdrs
                response_started = True
            elif message.get("type") == "http.response.body" and limit_hit and not response_started:
                return
            await send(message)

        eff_receive = _bounded_receive if check_body else receive
        try:
            await self.asgi_app(scope, eff_receive, _tracking_send)
        except BaseException as exc:
            b_exc = _extract_body_too_large(exc)
            if b_exc is not None or limit_hit:
                if not response_started:
                    await _security_json_response(f"Request body exceeds {max_bytes} byte limit", 413)(scope, receive, send)
                return
            raise
        if limit_hit and not response_started:
            await _security_json_response(f"Request body exceeds {max_bytes} byte limit", 413)(scope, receive, send)


app.add_middleware(_StrictBodyLimitASGI)