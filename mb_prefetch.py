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
from pathlib import Path

from i18n import tr

SCRIPT_DIR = Path(__file__).resolve().parent


def load_env_file(env_path: Path = SCRIPT_DIR / ".env") -> None:
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ[k.strip()] = v.strip().strip('"').strip("'")


load_env_file()

STATE_DIR = Path(os.getenv("STATE_DIR") or str(SCRIPT_DIR / "state"))
LOGS_DIR = Path(os.getenv("LOGS_DIR") or str(SCRIPT_DIR / "logs"))
LOG_FILE = Path(os.getenv("LOG_FILE") or str(LOGS_DIR / "daily_discovery.log"))
LOCK_FILE = Path(os.getenv("STATE_LOCK") or "/tmp/daily_discovery.lock")

CONFIG = {
    "listenbrainz_user": os.getenv("LISTENBRAINZ_USER", "").strip(),
    "listenbrainz_token": os.getenv("LISTENBRAINZ_TOKEN", "").strip(),
    "listenbrainz_limit": int(os.getenv("LISTENBRAINZ_LIMIT") or "150"),
    "mb_cache_file": Path(os.getenv("MB_CACHE_FILE") or str(STATE_DIR / "mb_cache.json")),
    "retry_queue_file": Path(os.getenv("RETRY_QUEUE_FILE") or str(STATE_DIR / "mb_retry_queue.json")),
    "batch_size": int(os.getenv("MB_PREFETCH_BATCH_SIZE") or "25"),
    "sleep_sec": float(os.getenv("MB_PREFETCH_SLEEP_SEC") or "1.6"),
    "retry_delay_minutes": int(os.getenv("MB_RETRY_DELAY_MINUTES") or "10"),
    "user_agent": os.getenv("MB_USER_AGENT") or "DailyDiscoveryYadal/1.0 (https://example.com; admin@example.com)",
}


def log_msg(msg: str) -> None:
    ts = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime())
    line = f"[{ts}] {msg}"
    print(line, flush=True)
    try:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        with LOG_FILE.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass


def _pid_alive(pid: int) -> bool:
    return pid > 0 and Path(f"/proc/{pid}").exists()


def _stale_lock_reason(lock_path: Path, stale_after_sec: int) -> str:
    try:
        age = time.time() - lock_path.stat().st_mtime
        if age > stale_after_sec:
            return f"stale>{stale_after_sec}s"
    except OSError:
        return "stat_error"
    try:
        content = lock_path.read_text(encoding="utf-8", errors="replace").strip()
        first_line = content.splitlines()[0].strip() if content else ""
        if first_line:
            pid = int(first_line)
            if not _pid_alive(pid):
                return f"dead_pid={pid}"
    except Exception:
        return "invalid_pid"
    return ""


@contextlib.contextmanager
def managed_lock(lock_path: Path, stale_after_sec: int = 3600):
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fh = lock_path.open("a+", encoding="utf-8")
    acquired = False
    try:
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            acquired = True
        except BlockingIOError:
            reason = _stale_lock_reason(lock_path, stale_after_sec)
            if reason:
                with contextlib.suppress(OSError):
                    lock_path.unlink()
                fh.close()
                fh = lock_path.open("a+", encoding="utf-8")
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                acquired = True
                log_msg(tr("lock_released", path=str(lock_path), reason=reason))
            else:
                log_msg(tr("pf_locked"))
                yield False
                return
        fh.seek(0)
        fh.truncate()
        fh.write(f"{os.getpid()}\n")
        fh.flush()
        yield True
    except BaseException as exc:
        reason = "interrupted" if isinstance(exc, KeyboardInterrupt) else f"error:{exc}"
        log_msg(tr("lock_released", path=str(lock_path), reason=reason))
        raise
    finally:
        if acquired:
            with contextlib.suppress(OSError):
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        with contextlib.suppress(OSError):
            fh.close()
        if acquired:
            with contextlib.suppress(OSError):
                lock_path.unlink()


def atomic_write_json(target: Path, payload: object) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.with_name(f".{target.name}.tmp.{os.getpid()}")
    try:
        tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp_path, target)
    finally:
        if tmp_path.exists():
            with contextlib.suppress(OSError):
                tmp_path.unlink()


def load_cache(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {str(k): v for k, v in data.items() if isinstance(v, dict)}
    except Exception:
        pass
    return {}


def load_queue(path: Path) -> dict:
    if not path.exists():
        return {"retry_after": 0.0, "retry_streak": 0, "mbids": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {
                "retry_after": float(data.get("retry_after", 0.0)),
                "retry_streak": int(data.get("retry_streak", 0)),
                "mbids": [str(x).strip() for x in (data.get("mbids") or []) if str(x).strip()],
            }
    except Exception:
        pass
    return {"retry_after": 0.0, "retry_streak": 0, "mbids": []}


def fetch_listenbrainz_mbids(username: str, token: str, limit: int, ua: str) -> list[str]:
    if not username:
        return []
    url = f"https://api.listenbrainz.org/1/cf/recommendation/user/{username}/recording?count={limit}"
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
                    return None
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
            if exc.code in (429, 503, 502, 504) and attempt < 2:
                time.sleep(max(1.0, wait_sec) + random.uniform(0.2, 0.8))
                continue
            return None
        except Exception as exc:
            if _is_timeout_error(exc):
                log_msg(tr("pf_conn_timeout", mbid=mbid, err=exc))
                if attempt < 2:
                    time.sleep(2.0 * (attempt + 1))
                    continue
                return None
            if attempt < 2:
                time.sleep(2.0 * (attempt + 1))
                continue
            log_msg(tr("mb_skip_exc", mbid=mbid, err=exc))
            return None
    else:
        return None
    title = (rec.get("title") or "").strip()
    credits = rec.get("artist-credit") or []
    artist = (credits[0].get("name") or (credits[0].get("artist") or {}).get("name") or "").strip() if credits else ""
    isrcs = [c.strip() for c in (rec.get("isrcs") or []) if c and c.strip()]
    return {"artist": artist, "title": title, "isrcs": isrcs} if artist and title else None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    with managed_lock(LOCK_FILE) as ok_lock:
        if not ok_lock:
            return
        cache_path, queue_path = CONFIG["mb_cache_file"], CONFIG["retry_queue_file"]
        cache, queue, now = load_cache(cache_path), load_queue(queue_path), time.time()
        if not args.force and now < queue["retry_after"] and queue["mbids"]:
            until = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(queue["retry_after"]))
            log_msg(tr("pf_paused", mins=int((queue["retry_after"] - now) / 60), count=len(queue["mbids"]), until=until))
            return
        candidates, seen = [], set()
        for m in queue["mbids"]:
            if m not in seen:
                seen.add(m)
                candidates.append(m)
        try:
            for m in fetch_listenbrainz_mbids(CONFIG["listenbrainz_user"], CONFIG["listenbrainz_token"], CONFIG["listenbrainz_limit"], CONFIG["user_agent"]):
                if m not in seen:
                    seen.add(m)
                    candidates.append(m)
        except Exception as exc:
            if _is_timeout_error(exc):
                log_msg(tr("pf_conn_timeout", mbid="listenbrainz", err=exc))
            else:
                log_msg(tr("pf_lb_err", err=exc))
        pending = [m for m in candidates if m not in cache]
        if not pending:
            log_msg(tr("pf_actual", count=len(cache)))
            atomic_write_json(queue_path, {"retry_after": 0.0, "retry_streak": 0, "mbids": []})
            return
        batch, rest = pending[:CONFIG["batch_size"]], pending[CONFIG["batch_size"]:]
        added, cache_dirty, retry_gap, idx = 0, False, max(CONFIG["sleep_sec"], 1.6), 0
        log_msg(tr("pf_start", cached=len(cache), batch=len(batch), total=len(pending)))
        while idx < len(batch):
            mbid, tries, entry, hit_backoff = batch[idx], 0, None, False
            while True:
                try:
                    entry = resolve_recording(mbid, CONFIG["user_agent"])
                    break
                except RuntimeError as exc:
                    if not str(exc).startswith("GLOBAL_503:"):
                        raise
                    tries += 1
                    if tries < 3:
                        log_msg(tr("pf_503_retry", mbid=mbid, n=tries, gap=retry_gap))
                        time.sleep(retry_gap)
                        continue
                    streak = 1 if added > 0 else int(queue.get("retry_streak", 0)) + 1
                    delay_min = min(60, CONFIG["retry_delay_minutes"] * (2 ** (streak - 1)))
                    remaining = batch[idx:] + rest
                    atomic_write_json(queue_path, {"retry_after": time.time() + delay_min * 60, "retry_streak": streak, "mbids": remaining})
                    log_msg(tr("pf_503_defer", streak=streak, count=len(remaining), mins=delay_min))
                    hit_backoff = True
                    break
            if hit_backoff:
                break
            if entry:
                cache[mbid] = entry
                cache_dirty = True
                added += 1
            idx += 1
            if CONFIG["sleep_sec"] > 0:
                time.sleep(CONFIG["sleep_sec"])
        else:
            atomic_write_json(queue_path, {"retry_after": 0.0, "retry_streak": 0, "mbids": rest})
        if cache_dirty:
            atomic_write_json(cache_path, cache)
        log_msg(tr("pf_done", added=added, total=len(cache)))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)