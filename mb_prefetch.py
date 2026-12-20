#!/usr/bin/env python3
from __future__ import annotations

import argparse
import email.utils
import fcntl
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from i18n import tr

APP_DIR = Path(__file__).resolve().parent
LOGS_DIR = APP_DIR / "logs"
LOGS_DIR.mkdir(parents=True, exist_ok=True)
LOCK_FILE = Path("/tmp/daily_discovery.lock")
CACHE_FILE = APP_DIR / "mb_cache.json"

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
UI_LANG = os.environ.get("UI_LANG", "en")


def atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    with tmp.open("w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def load_cache() -> dict[str, Any]:
    default = {"entries": {}, "queue": [], "backoff_until": 0.0}
    if not CACHE_FILE.exists():
        return default
    try:
        data = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("invalid root")
        data.setdefault("entries", {})
        data.setdefault("queue", [])
        data.setdefault("backoff_until", 0.0)
        return data
    except Exception:
        backup = CACHE_FILE.with_name(f"mb_cache.json.corrupt.{int(time.time())}")
        try:
            CACHE_FILE.replace(backup)
        except OSError:
            pass
        return default


def parse_retry_after(header_val: str | None, fallback_sec: float) -> float:
    if not header_val:
        return fallback_sec
    try:
        return max(1.0, float(header_val))
    except ValueError:
        try:
            dt = email.utils.parsedate_to_datetime(header_val)
            return max(1.0, dt.timestamp() - time.time())
        except Exception:
            return fallback_sec


def fetch_mb_recording(mbid: str, ua: str, backoff_min: float) -> tuple[str, dict[str, Any] | None, float]:
    url = f"https://musicbrainz.org/ws/2/recording/{mbid}?inc=isrcs&fmt=json"
    req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
            isrcs = payload.get("isrcs") or []
            return "ok", {"isrcs": isrcs, "checked_at": time.time()}, 0.0
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return "not_found", {"isrcs": [], "checked_at": time.time(), "missing": True}, 0.0
        if exc.code in (429, 503):
            wait = parse_retry_after(exc.headers.get("Retry-After") if exc.headers else None, backoff_min * 60.0)
            return "retry", None, wait
        return "retry", None, backoff_min * 60.0
    except Exception:
        return "retry", None, backoff_min * 60.0


def main() -> int:
    parser = argparse.ArgumentParser(description="Prefetch MusicBrainz cache")
    parser.add_argument("--force", action="store_true", help="Ignore backoff timer")
    parser.add_argument("--batch-size", type=int, default=25)
    args = parser.parse_args()

    fh = LOCK_FILE.open("w", encoding="utf-8")
    try:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print(tr("pf_locked", UI_LANG), flush=True)
        return 0

    try:
        cache = load_cache()
        now = time.time()
        backoff_min = float(os.environ.get("MB_RETRY_DELAY_MINUTES", "15"))
        if not args.force and cache.get("backoff_until", 0.0) > now:
            until = datetime.fromtimestamp(cache["backoff_until"], tz=timezone.utc).isoformat()
            print(tr("pf_paused", UI_LANG, until=until), flush=True)
            return 0

        lb_user = os.environ.get("LISTENBRAINZ_USER", "").strip()
        if not lb_user and not cache.get("queue"):
            print(tr("pf_no_lb_user", UI_LANG), flush=True)
            print(tr("pf_source_summary", UI_LANG, src="listenbrainz", fetched=0, queued=0, status="skipped"), flush=True)
            return 0

        ua = os.environ.get("MB_USER_AGENT", "DailyDiscoveryYadal/1.0 (https://example.com; admin@example.com)")
        queue: list[str] = []
        seen_q: set[str] = set()
        for m in cache.get("queue") or []:
            if m not in seen_q:
                seen_q.add(m)
                queue.append(m)

        retries = 0
        errors = 0
        processed = 0
        remaining: list[str] = []

        try:
            for idx, mbid in enumerate(queue[: args.batch_size], start=1):
                status, entry, wait_sec = fetch_mb_recording(mbid, ua, backoff_min)
                processed += 1
                if status == "ok" and entry is not None:
                    cache["entries"][mbid] = entry
                elif status == "not_found" and entry is not None:
                    cache["entries"][mbid] = entry
                else:
                    retries += 1
                    errors += 1
                    if mbid not in remaining:
                        remaining.append(mbid)
                    if wait_sec > 0:
                        cache["backoff_until"] = max(cache.get("backoff_until", 0.0), time.time() + wait_sec)
                        remaining.extend([x for x in queue[idx : args.batch_size] if x not in remaining])
                        break
                if idx % 10 == 0:
                    cached_cnt = len(cache["entries"])
                    print(tr("pf_progress", UI_LANG, done=idx, total=min(len(queue), args.batch_size), cached=cached_cnt, errors=errors), flush=True)
                time.sleep(1.1)
        finally:
            leftover = remaining + [x for x in queue[processed:] if x not in remaining]
            cache["queue"] = leftover
            atomic_write_json(CACHE_FILE, cache)

        cached_total = len(cache["entries"])
        with_isrc = sum(1 for v in cache["entries"].values() if isinstance(v, dict) and v.get("isrcs"))
        print(tr("pf_done", UI_LANG, cached=cached_total, with_isrc=with_isrc, pending=len(cache["queue"]), retries=retries), flush=True)
        return 0 if retries == 0 else 1
    finally:
        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        fh.close()


if __name__ == "__main__":
    sys.exit(main())