#!/usr/bin/env python3
import os
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent.parent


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
        if ch == "#" and not in_single and not in_double and (not out or out[-1].isspace()):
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
            mapping = {'"': '"', "\\": "\\", "$": "$", "`": "`", "n": "\n", "r": "\r", "t": "\t"}
            while i < len(inner):
                ch = inner[i]
                if ch == "\\" and i + 1 < len(inner) and inner[i + 1] in mapping:
                    buf.append(mapping[inner[i + 1]])
                    i += 2
                    continue
                buf.append(ch)
                i += 1
            return "".join(buf)
        return inner
    return val


def load_env_file(env_path: Path = SCRIPT_DIR / ".env", *, override: bool = True) -> None:
    if not env_path.exists():
        return
    for raw in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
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


load_env_file(override=False)

STATE_DIR = Path(os.getenv("STATE_DIR") or str(SCRIPT_DIR / "state"))
LOGS_DIR = Path(os.getenv("LOGS_DIR") or str(SCRIPT_DIR / "logs"))
LOG_FILE = Path(os.getenv("LOG_FILE") or str(LOGS_DIR / "daily_discovery.log"))
LOCK_FILE = Path(os.getenv("STATE_LOCK") or str(STATE_DIR / "daily_discovery.lock"))
DB_FILE = Path(os.getenv("DB_FILE") or str(STATE_DIR / "daily_discovery.db"))


def env_str(key: str, default: str = "") -> str:
    val = os.getenv(key)
    return val.strip() if val is not None and val.strip() != "" else default


def env_int(key: str, default: int) -> int:
    try:
        val = os.getenv(key)
        return int(val) if val is not None and val.strip() != "" else default
    except ValueError:
        return default


def env_float(key: str, default: float) -> float:
    try:
        val = os.getenv(key)
        return float(val) if val is not None and val.strip() != "" else default
    except ValueError:
        return default


def env_bool(key: str, default: bool = False) -> bool:
    val = os.getenv(key)
    if val is None or val.strip() == "":
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")
