#!/usr/bin/env python3
import argparse
import contextlib
import fcntl
import json
import os
import random
import socket
import ssl
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import quote
from pathlib import Path

from discovery_modules.config import LOCK_FILE, env_float, env_int, env_str
from discovery_modules.db import (
    count_mb_cache,
    get_mb_cache_bulk,
    get_mb_retry_queue,
    list_users,
    migrate_legacy_json_if_needed,
    put_mb_cache_entries,
    set_mb_retry_queue,
)
from discovery_modules.i18n import tr
from discovery_modules.local_auth import is_downloaders_only
from discovery_modules.logger import log_debug, log_msg
from discovery_modules.security import decrypt_secret


class TransientMBError(RuntimeError):
    pass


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
    return [str(i["recording_mbid"]).strip() for i in json.loads(raw).get("payload", {}).get("mbids", []) if i.get("recording_mbid")]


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
    url = f"https://musicbrainz.org/ws/2/recording/{mbid}?inc=artist-credits+isrcs&fmt=json"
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

    with managed_lock(LOCK_FILE) as ok_lock:
        if not ok_lock:
            return
        migrate_legacy_json_if_needed()

        queue = get_mb_retry_queue()
        now = time.time()
        if not args.force and now < queue["retry_after"] and queue["mbids"]:
            until = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(queue["retry_after"]))
            log_msg(tr("pf_paused", mins=int((queue["retry_after"] - now) / 60), count=len(queue["mbids"]), until=until))
            return

        candidates, seen = [], set()
        for m in queue["mbids"]:
            if m not in seen:
                seen.add(m)
                candidates.append(m)

        lb_pairs: list[tuple[str, str]] = []
        for u in list_users():
            if u.get("service_active") and u.get("lb_user"):
                lb_pairs.append((u["lb_user"], decrypt_secret(u.get("lb_token_enc") or "", u["username"])))
        if not lb_pairs and env_str("LISTENBRAINZ_USER"):
            lb_pairs.append((env_str("LISTENBRAINZ_USER"), env_str("LISTENBRAINZ_TOKEN")))

        lb_fetch_failed = False
        for lb_user, lb_tok in lb_pairs:
            try:
                mbids = fetch_listenbrainz_mbids(lb_user, lb_tok, limit, ua)
                log_debug(f"Fetched {len(mbids)} MBIDs for LB user {lb_user}", cli_debug=args.debug)
                for m in mbids:
                    if m not in seen:
                        seen.add(m)
                        candidates.append(m)
            except Exception as exc:
                lb_fetch_failed = True
                if _is_timeout_error(exc):
                    log_msg(tr("pf_conn_timeout", mbid=f"listenbrainz:{lb_user}", err=exc), level="WARN")
                else:
                    log_msg(tr("pf_lb_err", err=exc), level="WARN")

        if lb_fetch_failed:
            log_msg(tr("pf_stale_warning"), level="WARN")

        cached_map = get_mb_cache_bulk(candidates)
        pending = [m for m in candidates if m not in cached_map]
        total_cached = count_mb_cache()
        if not pending:
            log_msg(tr("pf_actual", count=total_cached))
            set_mb_retry_queue([], 0.0, 0)
            return

        batch, rest = pending[:batch_size], pending[batch_size:]
        new_entries: dict[str, dict] = {}
        deferred_transient: list[str] = []
        added, retry_gap, idx = 0, max(sleep_sec, 1.6), 0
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
        log_msg(tr("pf_done", added=added, total=count_mb_cache()))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)