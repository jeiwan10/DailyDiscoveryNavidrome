#!/usr/bin/env python3
import json
import os
import re
import sqlite3
import threading
import time
import traceback

from discovery_modules.config import DB_FILE, LOG_FILE

_LOG_LOCK = threading.Lock()
_DEBUG_CACHE_LOCK = threading.Lock()
_DEBUG_CACHE_VAL = False
_DEBUG_CACHE_TS = 0.0
_DEBUG_CACHE_TTL = 3.0
_TB_REDACT = (
    (re.compile(r"([?&](?:t|s|token|access_token|refresh_token|password|pass|secret|lb_token|nd_token|csrf_token|api_key|arl|user_auth_token|password_or_token|app_secret)=)[^&\s\"'<>]+", re.I), r"\1<REDACTED>"),
    (re.compile(r"((?:authorization|proxy-authorization)\s*[:=]\s*(?:bearer|token|oauth|basic)\s+)[^\s\"'<>]+", re.I), r"\1<REDACTED>"),
    (re.compile(r"((?:x-pairing-token|x-csrf-token|x-user-auth-token|x-app-id)\s*[:=]\s*)[^\s\"'<>]+", re.I), r"\1<REDACTED>"),
    (re.compile(r"\b(dd_session|dd_csrf|dd_zip_\d+)=[^;\s\"'<>]+", re.I), r"\1=<REDACTED>"),
    (re.compile(r"\b(arl|password_or_token|user_auth_token|app_secret)\s*=\s*\"?[^\"\s;\r\n]+\"?", re.I), r"\1=<REDACTED>"),
    (re.compile(r"((?:set-)?cookie\s*[:=]\s*)[^\r\n]+", re.I), r"\1<REDACTED>"),
    (re.compile(r"(--token(?:=|\s+))[^\s\"'<>]+", re.I), r"\1<REDACTED>"),
    (re.compile(r"(media-user-token=)[^;\s\"'<>]+", re.I), r"\1<REDACTED>"),
    (re.compile(r"\by0_[A-Za-z0-9_-]{16,}\b"), "<REDACTED>"),
    (re.compile(r"((?:https?|socks5h?)://)[^/\s@:]+:[^/\s@]+@", re.I), r"\1<REDACTED>@"),
)


_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
_USER_ID_HEX_RE = re.compile(r"^[0-9a-f]{32}$")
_USER_MAP_LOCK = threading.Lock()
_USER_MAP_CACHE: dict = {"ts": 0.0, "by_uid": {}, "by_name": {}}
_USER_MAP_TTL = 10.0


def invalidate_user_map_cache() -> None:
    """Clears cached username <-> user_id map after account creation or rename."""
    with _USER_MAP_LOCK:
        _USER_MAP_CACHE["ts"] = 0.0
        _USER_MAP_CACHE["by_uid"] = {}
        _USER_MAP_CACHE["by_name"] = {}


def _resolve_log_user(raw_user: str) -> tuple[str, str]:
    """Returns (display_username, full_user_id) via lightweight RO SQLite cache."""
    val = str(raw_user or "").strip()
    if not val:
        return "", ""
    now = time.monotonic()
    with _USER_MAP_LOCK:
        low_chk = val.lower()
        in_cache = (
            (low_chk in _USER_MAP_CACHE["by_uid"])
            if _USER_ID_HEX_RE.fullmatch(low_chk)
            else (val.casefold() in _USER_MAP_CACHE["by_name"])
        )
        age = now - float(_USER_MAP_CACHE["ts"])
        stale = (age >= _USER_MAP_TTL) or (not in_cache and age >= 1.0)
    if stale and DB_FILE.is_file():
        by_uid: dict[str, str] = {}
        by_name: dict[str, tuple[str, str]] = {}
        try:
            conn = sqlite3.connect(f"file:{DB_FILE}?mode=ro", uri=True, timeout=2.0)
            try:
                cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(users)").fetchall()}
                if "user_id" in cols and "username" in cols:
                    for row in conn.execute("SELECT user_id, username FROM users").fetchall():
                        u_id = str(row[0] or "").strip().lower()
                        u_nm = str(row[1] or "").strip()
                        if u_id and u_nm:
                            by_uid[u_id] = u_nm
                            by_name[u_nm.casefold()] = (u_nm, u_id)
            finally:
                conn.close()
        except Exception:
            pass
        with _USER_MAP_LOCK:
            _USER_MAP_CACHE["ts"] = now
            _USER_MAP_CACHE["by_uid"] = by_uid
            _USER_MAP_CACHE["by_name"] = by_name

    with _USER_MAP_LOCK:
        low = val.lower()
        if _USER_ID_HEX_RE.fullmatch(low):
            return _USER_MAP_CACHE["by_uid"].get(low, ""), low
        hit = _USER_MAP_CACHE["by_name"].get(val.casefold())
        if hit:
            return hit[0], hit[1]
    return val, ""


def _escape_ctrl(text: str) -> str:
    def _rep(m: re.Match) -> str:
        ch = m.group(0)
        if ch == "\n":
            return "\\n"
        if ch == "\r":
            return "\\r"
        if ch == "\t":
            return "\\t"
        return f"\\x{ord(ch):02x}"
    return _CTRL_RE.sub(_rep, text)


def _redact_log_text(text: str) -> str:
    out = text
    for pattern, repl in _TB_REDACT:
        out = pattern.sub(repl, out)
    return out


def is_debug_enabled(cli_debug: bool = False) -> bool:
    global _DEBUG_CACHE_VAL, _DEBUG_CACHE_TS
    if cli_debug:
        return True
    if os.getenv("LOG_LEVEL", "").strip().upper() == "DEBUG":
        return True
    if not DB_FILE.is_file():
        return False
    now = time.monotonic()
    with _DEBUG_CACHE_LOCK:
        if (now - _DEBUG_CACHE_TS) < _DEBUG_CACHE_TTL:
            return _DEBUG_CACHE_VAL
    enabled = False
    try:
        conn = sqlite3.connect(f"file:{DB_FILE}?mode=ro", uri=True, timeout=2.0)
        try:
            row = conn.execute("SELECT value FROM app_settings WHERE key='debug_logging'").fetchone()
            enabled = bool(row and str(row[0]) == "1")
        finally:
            conn.close()
    except Exception:
        enabled = False
    with _DEBUG_CACHE_LOCK:
        _DEBUG_CACHE_VAL = enabled
        _DEBUG_CACHE_TS = now
    return enabled


def log_msg(
    msg: str,
    *,
    level: str = "INFO",
    user: str = "",
    exc: BaseException | None = None,
    cli_debug: bool = False,
) -> None:
    lvl = level.upper()
    if lvl == "DEBUG" and not is_debug_enabled(cli_debug):
        return
    ts = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime())
    disp_name, full_uid = _resolve_log_user(str(user).strip()) if user else ("", "")
    safe_name = _escape_ctrl(disp_name)
    safe_uid = _escape_ctrl(full_uid)
    safe_msg = _escape_ctrl(_redact_log_text(str(msg)))
    log_fmt = os.getenv("LOG_FORMAT", "text").strip().lower()
    if log_fmt == "json":
        rec = {"ts": ts, "level": lvl, "user": safe_name or safe_uid, "user_id": safe_uid, "msg": safe_msg}
        if exc is not None and (lvl == "ERROR" or is_debug_enabled(cli_debug)):
            rec["traceback"] = _redact_log_text(traceback.format_exc().rstrip())
        line = json.dumps(rec, ensure_ascii=False)
        extra = ""
    else:
        if safe_name and safe_uid:
            user_tag = f" [user:{safe_name} ({safe_uid[:8]})]"
        elif safe_name or safe_uid:
            user_tag = f" [user:{safe_name or safe_uid}]"
        else:
            user_tag = ""
        lvl_tag = f" [{lvl}]" if lvl != "INFO" else ""
        line = f"[{ts}]{lvl_tag}{user_tag} {safe_msg}"
        extra = ""
        if exc is not None and (lvl == "ERROR" or is_debug_enabled(cli_debug)):
            tb_raw = _redact_log_text(traceback.format_exc().rstrip())
            extra = "\n".join(f"  | {_escape_ctrl(ln)}" for ln in tb_raw.splitlines())
    with _LOG_LOCK:
        print(line, flush=True)
        try:
            LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
            with LOG_FILE.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
                if extra:
                    fh.write(extra + "\n")
        except OSError:
            pass


def log_debug(msg: str, *, user: str = "", cli_debug: bool = False) -> None:
    log_msg(msg, level="DEBUG", user=user, cli_debug=cli_debug)
