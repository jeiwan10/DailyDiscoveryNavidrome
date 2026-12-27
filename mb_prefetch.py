#!/usr/bin/env python3
import argparse
import contextlib
import fcntl
import json
import os
import random
import re
import socket
import ssl
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import quote
from pathlib import Path

from discovery_modules.config import STATE_DIR, env_float, env_int, env_str
from discovery_modules.db import (
    count_mb_cache,
    get_mb_cache_bulk,
    get_mb_retry_queue,
    get_setting,
    get_user,
    is_user_background_allowed,
    list_users,
    migrate_legacy_json_if_needed,
    put_mb_cache_entries,
    set_mb_retry_queue,
    set_setting,
)
from discovery_modules.i18n import tr
from discovery_modules.lb_warmup import validate_listenbrainz_token
from discovery_modules.local_auth import is_downloaders_only
from discovery_modules.logger import log_debug, log_msg
from discovery_modules.security import decrypt_user_secret

_MBID_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.IGNORECASE)


class TransientMBError(RuntimeError):
    pass


@contextlib.contextmanager
def maint_shared_lock():
    maint_p = Path(env_str("DD_MAINT_LOCK", "/var/lock/daily_discovery_maint.lock"))
    if not maint_p.is_file():
        yield True
        return
    try:
        fd = os.open(str(maint_p), os.O_RDONLY)
    except OSError:
        yield True
        return
    acquired = False
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
            acquired = True
        except BlockingIOError:
            log_msg("Maintenance lock is active; skipping prefetch", level="WARN")
            yield False
            return
        yield True
    finally:
        if acquired:
            with contextlib.suppress(OSError):
                fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


@contextlib.contextmanager
def managed_lock(lock_path: Path):
    """Persistent flock file — never unlinked while another process holds flock."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fh = lock_path.open("a+", encoding="utf-8")
    acquired = False
    try:
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            acquired = True
        except BlockingIOError:
            log_msg(tr("pf_locked"))
            yield False
            return
        fh.seek(0)
        fh.truncate()
        fh.write(f"{os.getpid()}\n")
        fh.flush()
        yield True
    finally:
        if acquired:
            with contextlib.suppress(OSError):
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        with contextlib.suppress(OSError):
            fh.close()


def fetch_listenbrainz_mbids(username: str, token: str, limit: int, ua: str) -> list[str]:
    if not username:
        return []
    url = f"https://api.listenbrainz.org/1/cf/recommendation/user/{quote(username, safe='')}/recording?count={limit}"
    headers = {"User-Agent": ua, "Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Token {token}"
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=20) as resp:
        status = getattr(resp, "status", None) or resp.getcode()
        ctype = (resp.headers.get("Content-Type") or "").lower()
        raw = resp.read().decode("utf-8", errors="replace").strip()
    if status == 204 or not raw:
        log_msg(tr("pf_lb_empty", status=status, user=username))
        return []
    if "json" not in ctype or raw.lstrip().startswith("<"):
        log_msg(tr("pf_lb_non_json", ctype=ctype or "unknown"))
        return []
    return [m for m in (str(i["recording_mbid"]).strip().lower() for i in json.loads(raw).get("payload", {}).get("mbids", []) if i.get("recording_mbid")) if _MBID_UUID_RE.fullmatch(m)]


def _is_timeout_error(exc: BaseException) -> bool:
    if isinstance(exc, (TimeoutError, socket.timeout, ssl.SSLError)):
        return True
    if isinstance(exc, urllib.error.URLError):
        reason = exc.reason
        if isinstance(reason, (TimeoutError, socket.timeout, ssl.SSLError)):
            return True
        if "timed out" in str(reason).lower() or "handshake" in str(reason).lower():
            return True
    return "timed out" in str(exc).lower()


def resolve_recording(mbid: str, ua: str) -> dict | None:
    clean_mbid = str(mbid or "").strip().lower()
    if not _MBID_UUID_RE.fullmatch(clean_mbid):
        return None
    url = f"https://musicbrainz.org/ws/2/recording/{clean_mbid}?inc=artist-credits+isrcs&fmt=json"
    headers = {"User-Agent": ua, "Accept": "application/json"}
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=15) as resp:
                raw = resp.read().decode("utf-8", errors="replace").strip()
                if not raw or "json" not in (resp.headers.get("Content-Type") or "").lower() or raw.lstrip().startswith("<"):
                    raise TransientMBError("Non-JSON response")
                rec = json.loads(raw)
                break
        except urllib.error.HTTPError as exc:
            ra = exc.headers.get("Retry-After") if exc.headers else None
            try:
                wait_sec = float(ra) if ra is not None else (2 ** attempt) * 2.0
            except ValueError:
                wait_sec = (2 ** attempt) * 2.0
            if exc.code == 503 and exc.headers and exc.headers.get("x-ratelimit-who") == "global":
                raise RuntimeError(f"GLOBAL_503:{wait_sec}")
            if exc.code in (429, 502, 503, 504) or 500 <= exc.code < 600:
                if attempt < 2:
                    time.sleep(max(1.0, wait_sec) + random.uniform(0.2, 0.8))
                    continue
                raise TransientMBError(f"HTTP {exc.code}")
            return None
        except TransientMBError:
            raise
        except Exception as exc:
            if _is_timeout_error(exc):
                log_msg(tr("pf_conn_timeout", mbid=mbid, err=exc), level="WARN")
            else:
                log_msg(tr("mb_skip_exc", mbid=mbid, err=exc), level="WARN")
            if attempt < 2:
                time.sleep(2.0 * (attempt + 1))
                continue
            raise TransientMBError(str(exc))
    else:
        return None
    title = (rec.get("title") or "").strip()
    credits = rec.get("artist-credit") or []
    artist_parts = []
    for c in credits:
        if not isinstance(c, dict):
            continue
        nm = (c.get("name") or (c.get("artist") or {}).get("name") or "").strip()
        if nm:
            artist_parts.append(nm + str(c.get("joinphrase") or ""))
    artist = "".join(artist_parts).strip()
    isrcs = [c.strip() for c in (rec.get("isrcs") or []) if c and c.strip()]
    return {"artist": artist, "title": title, "isrcs": isrcs} if artist and title else None


def _read_float_setting(key: str, default: float = 0.0) -> float:
    raw = get_setting(key, "")
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _read_interval_hours() -> float:
    raw = get_setting("mb_prefetch_interval_hours", "")
    val: float | None = None
    if raw:
        try:
            val = float(raw)
        except ValueError:
            val = None
    if val is None:
        val = env_float("MB_PREFETCH_INTERVAL_HOURS", 12.0)
    return max(1.0, min(168.0, float(val)))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()

    if is_downloaders_only():
        log_msg("APP_MODE=downloaders_only: mb_prefetch.py is disabled")
        return

    ua = env_str("MB_USER_AGENT", "DailyDiscoveryYadal/1.0 (https://example.com; admin@example.com)")
    limit = env_int("LISTENBRAINZ_LIMIT", 150)
    batch_size = env_int("MB_PREFETCH_BATCH_SIZE", 25)
    sleep_sec = env_float("MB_PREFETCH_SLEEP_SEC", 1.6)
    retry_delay_minutes = env_int("MB_RETRY_DELAY_MINUTES", 15)

    prefetch_lock = Path(env_str("MB_PREFETCH_LOCK", str(STATE_DIR / "mb_prefetch.lock")))
    with maint_shared_lock() as ok_maint, managed_lock(prefetch_lock) as ok_lock:
        if not ok_maint or not ok_lock:
            return
        migrate_legacy_json_if_needed()

        interval_hours = _read_interval_hours()
        queue = get_mb_retry_queue()
        now = time.time()
        requested = get_setting("mb_prefetch_requested", "0") == "1"
        last_success_at = _read_float_setting("mb_prefetch_last_success_at", 0.0)
        lb_retry_after = _read_float_setting("mb_prefetch_retry_after", 0.0)
        lb_streak = int(_read_float_setting("mb_prefetch_lb_streak", 0.0))

        # 1. Always respect active retry backoff (even for activation-triggered runs)
        if not args.force and queue["mbids"] and now < queue["retry_after"]:
            until = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(queue["retry_after"]))
            log_msg(tr("pf_paused", mins=int((queue["retry_after"] - now) / 60), count=len(queue["mbids"]), until=until))
            return

        # 2. When retry queue is empty, enforce LB failure backoff & global interval (unless --force or requested)
        if not args.force and not queue["mbids"]:
            if lb_retry_after > 0 and now < lb_retry_after:
                log_debug(
                    f"LB retry backoff active ({int((lb_retry_after - now) / 60)} min left)",
                    cli_debug=args.debug,
                )
                return
            if not requested and lb_retry_after == 0 and last_success_at > 0:
                elapsed = now - last_success_at
                interval_sec = interval_hours * 3600.0
                if elapsed < interval_sec:
                    mins_left = max(1, int((interval_sec - elapsed) / 60))
                    log_debug(
                        tr("pf_interval_skip", hours=round(interval_hours, 1), mins=mins_left),
                        cli_debug=args.debug,
                    )
                    return

        # Starting an actual prefetch attempt
        if requested:
            set_setting("mb_prefetch_requested", "0")
        set_setting("mb_prefetch_last_run_at", str(now))
        set_setting("mb_prefetch_last_status", "running")

        candidates, seen = [], set()
        for m in queue["mbids"]:
            if m not in seen:
                seen.add(m)
                candidates.append(m)

        lb_pairs: list[tuple[str, str, str]] = []
        skipped_bad_token = 0
        for u in list_users():
            if u.get("service_active") and u.get("lb_user") and is_user_background_allowed(u):
                u_full = get_user(u["user_id"]) or {}
                tok_val = decrypt_user_secret(u.get("lb_token_enc") or "", u["user_id"], legacy_username=u["username"])
                dec_st = str(u_full.get("lb_token_decrypt_status") or ("ok" if tok_val else "empty"))
                lb_chk = validate_listenbrainz_token(
                    tok_val,
                    lb_user=str(u.get("lb_user") or ""),
                    user_id=str(u["user_id"]),
                    decrypt_status=dec_st,
                )
                if lb_chk["status"] in ("decrypt_error", "invalid", "user_mismatch"):
                    skipped_bad_token += 1
                    log_msg(f"[MB-PREFETCH] Skipping '{u['username']}': {lb_chk['detail']}", level="ERROR", user=u["username"])
                    continue
                if lb_chk["status"] == "missing":
                    log_msg(f"[MB-PREFETCH] ListenBrainz token not set for '{u['username']}'; attempting public CF fetch", level="WARN", user=u["username"])
                lb_pairs.append((u["username"], u["lb_user"], tok_val))
        if not lb_pairs and skipped_bad_token == 0 and env_str("LISTENBRAINZ_USER"):
            env_u = env_str("LISTENBRAINZ_USER")
            env_t = env_str("LISTENBRAINZ_TOKEN")
            if env_t:
                ev_chk = validate_listenbrainz_token(env_t, lb_user=env_u)
                if ev_chk["status"] in ("invalid", "user_mismatch"):
                    skipped_bad_token += 1
                    log_msg(f"[MB-PREFETCH] Env ListenBrainz token error: {ev_chk['detail']}", level="ERROR")
                else:
                    lb_pairs.append(("", env_u, env_t))
            else:
                lb_pairs.append(("", env_u, ""))

        if not lb_pairs and not candidates:
            set_setting("mb_prefetch_last_status", "lb_token_error" if skipped_bad_token > 0 else "no_lb_user")
            log_debug(tr("pf_no_lb_user"), cli_debug=args.debug)
            return

        lb_fetch_failed = False
        permanent_user_errors = 0
        for app_user, lb_user, lb_tok in lb_pairs:
            try:
                mbids = fetch_listenbrainz_mbids(lb_user, lb_tok, limit, ua)
                log_debug(f"Fetched {len(mbids)} MBIDs for LB user {lb_user}", user=app_user, cli_debug=args.debug)
                for m in mbids:
                    if m not in seen:
                        seen.add(m)
                        candidates.append(m)
            except urllib.error.HTTPError as exc:
                if exc.code in (400, 401, 403, 404):
                    permanent_user_errors += 1
                    log_msg(tr("pf_user_err", lb_user=lb_user, code=exc.code), level="WARN", user=app_user)
                else:
                    lb_fetch_failed = True
                    log_msg(tr("pf_lb_err", err=f"HTTP {exc.code}"), level="WARN", user=app_user)
            except Exception as exc:
                lb_fetch_failed = True
                if _is_timeout_error(exc):
                    log_msg(tr("pf_conn_timeout", mbid=f"listenbrainz:{lb_user}", err=exc), level="WARN", user=app_user)
                else:
                    log_msg(tr("pf_lb_err", err=exc), level="WARN", user=app_user)

        if lb_fetch_failed:
            new_streak = lb_streak + 1
            delay_min = min(60, retry_delay_minutes * (2 ** max(0, new_streak - 1)))
            set_setting("mb_prefetch_lb_streak", str(new_streak))
            set_setting("mb_prefetch_retry_after", str(time.time() + delay_min * 60.0))
            log_msg(tr("pf_stale_warning"), level="WARN")

        cached_map = get_mb_cache_bulk(candidates)
        pending = [m for m in candidates if m not in cached_map]
        total_cached = count_mb_cache()
        if not pending:
            set_mb_retry_queue([], 0.0, 0)
            if lb_fetch_failed:
                set_setting("mb_prefetch_last_status", "lb_error")
            elif lb_pairs and permanent_user_errors == len(lb_pairs):
                set_setting("mb_prefetch_last_success_at", str(time.time()))
                set_setting("mb_prefetch_retry_after", "0")
                set_setting("mb_prefetch_lb_streak", "0")
                set_setting("mb_prefetch_last_status", "lb_user_error")
            elif lb_pairs:
                log_msg(tr("pf_actual", count=total_cached))
                set_setting("mb_prefetch_last_success_at", str(time.time()))
                set_setting("mb_prefetch_retry_after", "0")
                set_setting("mb_prefetch_lb_streak", "0")
                set_setting("mb_prefetch_last_status", "partial_token_error" if skipped_bad_token > 0 else "ok")
            else:
                set_setting("mb_prefetch_last_status", "no_lb_user")
            return

        batch, rest = pending[:batch_size], pending[batch_size:]
        new_entries: dict[str, dict] = {}
        deferred_transient: list[str] = []
        added, retry_gap, idx = 0, max(sleep_sec, 1.6), 0
        hit_backoff = False
        log_msg(tr("pf_start", cached=total_cached, batch=len(batch), total=len(pending)))

        while idx < len(batch):
            mbid, tries, entry, hit_backoff = batch[idx], 0, None, False
            while True:
                try:
                    entry = resolve_recording(mbid, ua)
                    break
                except TransientMBError:
                    deferred_transient.append(mbid)
                    entry = None
                    break
                except RuntimeError as exc:
                    msg = str(exc)
                    if not msg.startswith("GLOBAL_503:"):
                        raise
                    try:
                        parsed_wait = float(msg.split(":", 1)[1])
                    except (IndexError, ValueError):
                        parsed_wait = retry_gap
                    wait_now = min(300.0, max(retry_gap, parsed_wait))
                    tries += 1
                    if tries < 3:
                        log_msg(tr("pf_503_retry", mbid=mbid, n=tries, gap=round(wait_now, 1)))
                        time.sleep(wait_now)
                        continue
                    streak = 1 if added > 0 else int(queue.get("retry_streak", 0)) + 1
                    delay_min = min(60, retry_delay_minutes * (2 ** (streak - 1)))
                    remaining = batch[idx:] + rest + deferred_transient
                    set_mb_retry_queue(remaining, time.time() + delay_min * 60, streak)
                    log_msg(tr("pf_503_defer", streak=streak, count=len(remaining), mins=delay_min))
                    hit_backoff = True
                    break
            if hit_backoff:
                break
            if entry:
                new_entries[mbid] = entry
                added += 1
            idx += 1
            if sleep_sec > 0:
                time.sleep(sleep_sec)
        else:
            next_queue = rest + deferred_transient
            retry_at = (time.time() + retry_delay_minutes * 60) if (deferred_transient and not rest) else 0.0
            set_mb_retry_queue(next_queue, retry_at, 0)

        if new_entries:
            put_mb_cache_entries(new_entries)

        if hit_backoff:
            set_setting("mb_prefetch_last_status", "retry_backoff")
        elif lb_fetch_failed:
            set_setting("mb_prefetch_last_status", "lb_error")
        elif rest or deferred_transient:
            set_setting("mb_prefetch_last_status", "partial_pending")
        elif lb_pairs:
            # Fully successful run across all active users: start fresh interval_hours countdown!
            set_setting("mb_prefetch_last_success_at", str(time.time()))
            set_setting("mb_prefetch_retry_after", "0")
            set_setting("mb_prefetch_lb_streak", "0")
            set_setting("mb_prefetch_last_status", "partial_token_error" if skipped_bad_token > 0 else "ok")
        else:
            set_setting("mb_prefetch_last_status", "partial_pending")

        log_msg(tr("pf_done", added=added, total=count_mb_cache()))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
