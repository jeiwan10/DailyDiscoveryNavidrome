#!/usr/bin/env python3
import os
import traceback
from pathlib import Path
import time

from discovery_modules.config import LOG_FILE


def is_debug_enabled(cli_debug: bool = False) -> bool:
    if cli_debug:
        return True
    if os.getenv("LOG_LEVEL", "").strip().upper() == "DEBUG":
        return True
    try:
        from discovery_modules.db import get_setting
        return get_setting("debug_logging", "0") == "1"
    except Exception:
        return False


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
    line = f"[{ts}]{lvl_tag}{user_tag} {msg}"
    print(line, flush=True)
    extra = ""
    if exc is not None and (lvl == "ERROR" or is_debug_enabled(cli_debug)):
        extra = traceback.format_exc().rstrip()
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
