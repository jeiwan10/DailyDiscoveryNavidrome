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
    (re.compile(r"([?&](?:t|s|token|access_token|refresh_token|password|pass|secret|lb_token|nd_token)=)[^&\s\"'<>]+", re.I), r"\1<REDACTED>"),
    (re.compile(r"((?:authorization|proxy-authorization)\s*[:=]\s*(?:bearer|token|oauth|basic)\s+)[^\s\"'<>]+", re.I), r"\1<REDACTED>"),
    (re.compile(r"(--token(?:=|\s+))[^\s\"'<>]+", re.I), r"\1<REDACTED>"),
    (re.compile(r"(media-user-token=)[^;\s\"'<>]+", re.I), r"\1<REDACTED>"),
    (re.compile(r"\by0_[A-Za-z0-9_-]{16,}\b"), "<REDACTED>"),
    (re.compile(r"((?:https?|socks5h?)://)[^/\s@:]+:[^/\s@]+@", re.I), r"\1<REDACTED>@"),
)


_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")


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
    safe_user = _escape_ctrl(str(user).strip()) if user else ""
    safe_msg = _escape_ctrl(_redact_log_text(str(msg)))
    log_fmt = os.getenv("LOG_FORMAT", "text").strip().lower()
    if log_fmt == "json":
        rec = {"ts": ts, "level": lvl, "user": safe_user, "msg": safe_msg}
        if exc is not None and (lvl == "ERROR" or is_debug_enabled(cli_debug)):
            rec["traceback"] = _redact_log_text(traceback.format_exc().rstrip())
        line = json.dumps(rec, ensure_ascii=False)
        extra = ""
    else:
        user_tag = f" [user:{safe_user}]" if safe_user else ""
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
