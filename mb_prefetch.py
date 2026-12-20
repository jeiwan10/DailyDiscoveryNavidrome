#!/usr/bin/env python3
import argparse
import json
import os
import random
import time
import urllib.error
import urllib.request
from pathlib import Path

from i18n import tr

SCRIPT_DIR = Path(__file__).resolve().parent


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


load_env_file()

STATE_DIR = Path(os.getenv("STATE_DIR", str(SCRIPT_DIR / "state")))

CONFIG = {
    "listenbrainz_user": os.getenv("LISTENBRAINZ_USER", "").strip(),
    "listenbrainz_token": os.getenv("LISTENBRAINZ_TOKEN", "").strip(),
    "listenbrainz_limit": int(os.getenv("LISTENBRAINZ_LIMIT", "150")),
    "mb_cache_file": Path(os.getenv("MB_CACHE_FILE", str(STATE_DIR / "mb_cache.json"))),
    "retry_queue_file": Path(os.getenv("RETRY_QUEUE_FILE", str(STATE_DIR / "mb_retry_queue.json"))),
    "batch_size": int(os.getenv("MB_PREFETCH_BATCH_SIZE", "25")),
    "sleep_sec": float(os.getenv("MB_PREFETCH_SLEEP_SEC", "1.6")),
    "retry_delay_minutes": int(os.getenv("MB_RETRY_DELAY_MINUTES", "10")),
    "user_agent": os.getenv("MB_USER_AGENT", "DailyDiscoveryYadal/1.0 (https://example.com; admin@example.com)"),
}


def atomic_write_json(target: Path, payload: object) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.with_name(f".{target.name}.tmp.{os.getpid()}")
    try:
        tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp_path, target)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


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
        print(tr("pf_lb_empty", status=status, user=username), flush=True)
        return []
    if "json" not in ctype or raw.lstrip().startswith("<"):
        print(tr("pf_lb_non_json", ctype=ctype or "unknown"), flush=True)
        return []
    return [str(i["recording_mbid"]).strip() for i in json.loads(raw).get("payload", {}).get("mbids", []) if i.get("recording_mbid")]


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
        except Exception:
            if attempt < 2:
                time.sleep(2.0 * (attempt + 1))
                continue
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
    cache_path, queue_path = CONFIG["mb_cache_file"], CONFIG["retry_queue_file"]
    cache, queue, now = load_cache(cache_path), load_queue(queue_path), time.time()
    if not args.force and now < queue["retry_after"] and queue["mbids"]:
        print(tr("pf_paused", mins=int((queue["retry_after"] - now) / 60), count=len(queue["mbids"])), flush=True)
        return
    candidates, seen = [], set()
    for m in queue["mbids"]:
        if m not in seen:
            seen.add(m); candidates.append(m)
    try:
        for m in fetch_listenbrainz_mbids(CONFIG["listenbrainz_user"], CONFIG["listenbrainz_token"], CONFIG["listenbrainz_limit"], CONFIG["user_agent"]):
            if m not in seen:
                seen.add(m); candidates.append(m)
    except Exception as exc:
        print(tr("pf_lb_err", err=exc), flush=True)
    pending = [m for m in candidates if m not in cache]
    if not pending:
        print(tr("pf_actual", count=len(cache)), flush=True)
        atomic_write_json(queue_path, {"retry_after": 0.0, "retry_streak": 0, "mbids": []})
        return
    batch, rest = pending[:CONFIG["batch_size"]], pending[CONFIG["batch_size"]:]
    added, cache_dirty, retry_gap, idx = 0, False, max(CONFIG["sleep_sec"], 1.6), 0
    print(tr("pf_start", cached=len(cache), batch=len(batch), total=len(pending)), flush=True)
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
                    print(tr("pf_503_retry", mbid=mbid, n=tries, gap=retry_gap), flush=True)
                    time.sleep(retry_gap)
                    continue
                streak = 1 if added > 0 else int(queue.get("retry_streak", 0)) + 1
                delay_min = min(60, CONFIG["retry_delay_minutes"] * (2 ** (streak - 1)))
                remaining = batch[idx:] + rest
                atomic_write_json(queue_path, {"retry_after": time.time() + delay_min * 60, "retry_streak": streak, "mbids": remaining})
                print(tr("pf_503_defer", streak=streak, count=len(remaining), mins=delay_min), flush=True)
                hit_backoff = True
                break
        if hit_backoff:
            break
        if entry:
            cache[mbid] = entry; cache_dirty = True; added += 1
        idx += 1
        if CONFIG["sleep_sec"] > 0:
            time.sleep(CONFIG["sleep_sec"])
    else:
        atomic_write_json(queue_path, {"retry_after": 0.0, "retry_streak": 0, "mbids": rest})
    if cache_dirty:
        atomic_write_json(cache_path, cache)
    print(tr("pf_done", added=added, total=len(cache)), flush=True)


if __name__ == "__main__":
    main()