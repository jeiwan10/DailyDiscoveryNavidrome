#!/usr/bin/env python3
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
    user_tag = f" [user:{user}]" if user else ""
    lvl_tag = f" [{lvl}]" if lvl != "INFO" else ""
    line = f"[{ts}]{lvl_tag}{user_tag} {_redact_log_text(str(msg))}"
    extra = ""
    if exc is not None and (lvl == "ERROR" or is_debug_enabled(cli_debug)):
        extra = _redact_log_text(traceback.format_exc().rstrip())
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
