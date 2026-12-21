#!/usr/bin/env python3
import argparse
import contextlib
import fcntl
import hashlib
import json
import os
import random
import re
import shlex
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlencode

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

STATE_DIR = Path(os.getenv("STATE_DIR") or str(SCRIPT_DIR / "state"))
LOGS_DIR = Path(os.getenv("LOGS_DIR") or str(SCRIPT_DIR / "logs"))
LOG_FILE = Path(os.getenv("LOG_FILE") or str(LOGS_DIR / "daily_discovery.log"))
LOCK_FILE = Path(os.getenv("STATE_LOCK") or "/tmp/daily_discovery.lock")

PLAYLIST_SLOTS = [
    "Daily Discovery 1",
    "Daily Discovery 2",
    "Daily Discovery 3",
]


def parse_session_files(raw: str) -> list[str]:
    if not raw:
        return []
    return [p.strip() for p in raw.split(",") if p.strip()]


NEXTCLOUD_ENABLED = os.getenv("NEXTCLOUD_ENABLED", "1") == "1"
NC_USER = os.getenv("NEXTCLOUD_USER") or "your_user"

CONFIG = {
    "navidrome_url": os.getenv("NAVIDROME_URL") or "http://127.0.0.1:4533",
    "nd_user": os.getenv("ND_USER") or "admin",
    "nd_pass": os.getenv("ND_PASS") or "",
    "nd_token": os.getenv("ND_TOKEN") or "",
    "nd_salt": os.getenv("ND_SALT") or "",
    "now_playing_max_minutes": int(os.getenv("NOW_PLAYING_MAX_MINUTES") or "15"),
    "scan_wait_sec": int(os.getenv("SCAN_WAIT_SEC") or "10"),
    "listenbrainz_user": os.getenv("LISTENBRAINZ_USER", "").strip(),
    "listenbrainz_token": os.getenv("LISTENBRAINZ_TOKEN", "").strip(),
    "listenbrainz_limit": int(os.getenv("LISTENBRAINZ_LIMIT") or "150"),
    "mb_cache_file": Path(os.getenv("MB_CACHE_FILE") or str(STATE_DIR / "mb_cache.json")),
    "mb_user_agent": os.getenv("MB_USER_AGENT") or "DailyDiscoveryYadal/1.0 (https://example.com; admin@example.com)",
    "tidal_country": os.getenv("TIDAL_COUNTRY") or "US",
    "tidal_token": os.getenv("TIDAL_TOKEN") or "CzET4vdadNUFQ5JU",
    "tidal_session_files": parse_session_files(os.getenv("TIDAL_SESSION_FILES", "")),
    "total_tracks": int(os.getenv("TOTAL_TRACKS") or "150"),
    "max_per_artist": int(os.getenv("MAX_PER_ARTIST") or "3"),
    "music_root": Path(os.getenv("MUSIC_ROOT") or "/path/to/music"),
    "discovery_dir": Path(os.getenv("DISCOVERY_DIR") or "/path/to/music/DailyDiscovery"),
    "various_dir": Path(os.getenv("VARIOUS_DIR") or "/path/to/music/Various"),
    "retention_days": int(os.getenv("RETENTION_DAYS") or "30"),
    "cron_sleep_max_sec": int(os.getenv("CRON_SLEEP_MAX_SEC") or "129600"),
    "state_file": Path(os.getenv("STATE_FILE") or str(STATE_DIR / "discovery_state.json")),
    "blacklist_file": Path(os.getenv("BLACKLIST_FILE") or str(STATE_DIR / "discovery_blacklist.json")),
    "yadal_config_dir": Path(os.getenv("YADAL_CONFIG_DIR") or str(SCRIPT_DIR / "config" / "yadal")),
    "yadal_single_config_home": Path(os.getenv("YADAL_SINGLE_CONFIG_HOME") or str(SCRIPT_DIR / "config_single")),
    "nextcloud_enabled": NEXTCLOUD_ENABLED,
    "nextcloud_occ_cmd": os.getenv("NEXTCLOUD_OCC_CMD", "").strip() if NEXTCLOUD_ENABLED else "",
    "nextcloud_user": NC_USER,
    "nc_path_music": (os.getenv("NC_PATH_MUSIC") or "").strip() or f"{NC_USER}/files/music",
    "nc_path_discovery": (os.getenv("NC_PATH_DISCOVERY") or "").strip() or f"{NC_USER}/files/music/DailyDiscovery",
    "nc_path_various": (os.getenv("NC_PATH_VARIOUS") or "").strip() or f"{NC_USER}/files/music/Various",
    "nc_path_various_albums": (os.getenv("NC_PATH_VARIOUS_ALBUMS") or "").strip() or f"{NC_USER}/files/music/Various Albums",
    "yadal_cmd_template": os.getenv("YADAL_CMD_TEMPLATE") or "/usr/local/bin/yadal download --output {outdir} {url}",
    "yadal_session_cmd_template": os.getenv("YADAL_SESSION_CMD_TEMPLATE")
    or "/usr/local/bin/yadal download --session-file {session_file} --output {outdir} {url}",
    "yadal_timeout_sec": int(os.getenv("YADAL_TIMEOUT_SEC") or "120"),
    "yadal_delay_min_sec": float(os.getenv("YADAL_DELAY_MIN_SEC") or "5.0"),
    "yadal_delay_max_sec": float(os.getenv("YADAL_DELAY_MAX_SEC") or "20.0"),
    "yadal_batch_size": int(os.getenv("YADAL_BATCH_SIZE") or "6"),
    "yadal_batch_pause_min_sec": float(os.getenv("YADAL_BATCH_PAUSE_MIN_SEC") or "60.0"),
    "yadal_batch_pause_max_sec": float(os.getenv("YADAL_BATCH_PAUSE_MAX_SEC") or "79.0"),
    "max_downloads_per_run": int(os.getenv("MAX_DOWNLOADS_PER_RUN") or "20"),
    "yadal_max_failures": int(os.getenv("YADAL_MAX_FAILURES") or "3"),
    "max_run_minutes": int(os.getenv("MAX_RUN_MINUTES") or "45"),
    "dry_run_download": os.getenv("DRY_RUN_DOWNLOAD", "0") == "1",
    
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
def managed_lock(lock_path: Path, stale_after_sec: int = 3600, wait_timeout_sec: int = 300, poll_interval: float = 2.0):
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + max(0, wait_timeout_sec)
    waited_logged = False
    fh = None
    acquired = False

    try:
        while True:
            fh = lock_path.open("a+", encoding="utf-8")
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                try:
                    if os.fstat(fh.fileno()).st_ino == lock_path.stat().st_ino:
                        acquired = True
                        break
                except OSError:
                    pass
                with contextlib.suppress(OSError):
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
                fh.close()
                fh = None
                continue
            except BlockingIOError:
                reason = _stale_lock_reason(lock_path, stale_after_sec)
                if reason:
                    with contextlib.suppress(OSError):
                        lock_path.unlink()
                    fh.close()
                    fh = None
                    log_msg(tr("lock_released", path=str(lock_path), reason=reason))
                    continue

                fh.close()
                fh = None

                remaining = int(deadline - time.monotonic())
                if remaining <= 0:
                    log_msg(tr("job_busy"))
                    yield False
                    return

                if not waited_logged:
                    log_msg(f"Lock busy; waiting up to {wait_timeout_sec}s for release...")
                    waited_logged = True
                time.sleep(min(poll_interval, max(0.5, deadline - time.monotonic())))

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
        if acquired and fh is not None:
            with contextlib.suppress(OSError):
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        if fh is not None:
            with contextlib.suppress(OSError):
                fh.close()
        if acquired:
            with contextlib.suppress(OSError):
                lock_path.unlink()


def atomic_write_json(target: Path, payload: object, *, preserve_mode: bool = False) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    mode = None
    if preserve_mode and target.exists():
        with contextlib.suppress(OSError):
            mode = target.stat().st_mode & 0o777
    tmp_path = target.with_name(f".{target.name}.tmp.{os.getpid()}")
    try:
        tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        if mode is not None:
            with contextlib.suppress(OSError):
                os.chmod(tmp_path, mode)
        os.replace(tmp_path, target)
    finally:
        if tmp_path.exists():
            with contextlib.suppress(OSError):
                tmp_path.unlink()


def normalize(text: str) -> str:
    text = text.casefold()
    text = re.sub(r"\(.*?\)|\[.*?\]", "", text)
    text = re.sub(r"\b(feat\.?|ft\.?|remaster(ed)?|mix|version|edit|live)\b.*", "", text)
    cleaned = "".join(ch if ch.isalnum() else " " for ch in text)
    return " ".join(cleaned.split())


def subsonic_req(endpoint: str, extra_params: list[tuple[str, object]] | dict[str, object] | None = None) -> dict:
    if CONFIG["nd_token"] and CONFIG["nd_salt"]:
        token, salt = CONFIG["nd_token"], CONFIG["nd_salt"]
    elif CONFIG["nd_pass"]:
        salt = os.urandom(6).hex()
        token = hashlib.md5((CONFIG["nd_pass"] + salt).encode()).hexdigest()
    else:
        raise RuntimeError("Navidrome credentials not configured (ND_TOKEN/ND_SALT missing)")
    params: list[tuple[str, object]] = [
        ("u", CONFIG["nd_user"]), ("t", token), ("s", salt),
        ("v", "1.16.1"), ("c", "daily_discovery_yadal"), ("f", "json"),
    ]
    if isinstance(extra_params, dict):
        params.extend(extra_params.items())
    elif isinstance(extra_params, list):
        params.extend(extra_params)

    url = f"{CONFIG['navidrome_url'].rstrip('/')}/rest/{endpoint}?{urlencode(params)}"
    with urllib.request.urlopen(url, timeout=25) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="replace"))
    sub_resp = data.get("subsonic-response", {})
    if sub_resp.get("status") != "ok":
        raise RuntimeError(f"Subsonic API error in {endpoint}: {sub_resp.get('error')}")
    return sub_resp


def load_state() -> dict:
    p: Path = CONFIG["state_file"]
    if not p.exists():
        return {"playlists": {}, "session_index": 0}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data.setdefault("playlists", {})
            data.setdefault("session_index", 0)
            return data
    except Exception:
        pass
    return {"playlists": {}, "session_index": 0}


def save_state(state: dict) -> None:
    atomic_write_json(CONFIG["state_file"], state)


def load_blacklist() -> set[str]:
    p: Path = CONFIG["blacklist_file"]
    if not p.exists():
        return set()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return {str(x) for x in data if x}
    except Exception:
        pass
    return set()


def save_blacklist(items: set[str]) -> None:
    atomic_write_json(CONFIG["blacklist_file"], sorted(items))


def load_mb_cache() -> dict[str, dict]:
    p: Path = CONFIG["mb_cache_file"]
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {str(k): v for k, v in data.items() if isinstance(v, dict)}
    except Exception:
        pass
    return {}


def save_mb_cache(cache: dict[str, dict]) -> None:
    atomic_write_json(CONFIG["mb_cache_file"], cache)


class SessionRotator:
    def __init__(self, session_files: list[str], start_index: int = 0) -> None:
        self.files = session_files
        self.index = start_index % len(session_files) if session_files else 0

    def current(self) -> str | None:
        return self.files[self.index % len(self.files)] if self.files else None

    def advance(self) -> str | None:
        if not self.files:
            return None
        self.index = (self.index + 1) % len(self.files)
        return self.files[self.index]


def get_existing_playlists_by_name() -> dict[str, str]:
    pl_res = subsonic_req("getPlaylists")
    playlists = pl_res.get("playlists", {}).get("playlist", [])
    if isinstance(playlists, dict):
        playlists = [playlists]
    return {str(pl["name"]): str(pl["id"]) for pl in playlists if pl.get("name") and pl.get("id")}


def get_or_create_playlist_id(name: str, existing_map: dict[str, str] | None = None) -> str:
    if existing_map and name in existing_map:
        return existing_map[name]
    current = get_existing_playlists_by_name()
    if name in current:
        return current[name]
    created = subsonic_req("createPlaylist", {"name": name})
    pl_id = created.get("playlist", {}).get("id")
    if not pl_id:
        raise RuntimeError(tr("pl_create_err", name=name))
    return str(pl_id)


def get_playlist_track_ids(playlist_id: str) -> set[str]:
    pl_data = subsonic_req("getPlaylist", {"id": playlist_id})
    entries = pl_data.get("playlist", {}).get("entry", [])
    if isinstance(entries, dict):
        entries = [entries]
    return {str(e.get("id")) for e in entries if e.get("id")}


def get_currently_playing_song_ids(max_minutes: int = 15) -> set[str] | None:
    """Возвращает set активных song_id или None при недоступности API."""
    try:
        data = subsonic_req("getNowPlaying")
    except Exception as exc:
        log_msg(tr("np_err", err=exc))
        return None
    entries = data.get("nowPlaying", {}).get("entry", [])
    if isinstance(entries, dict):
        entries = [entries]
    return {
        str(e.get("id"))
        for e in entries
        if e.get("id") and (e.get("minutesAgo") is None or int(e["minutesAgo"]) <= max_minutes)
    }


def is_playlist_currently_playing(playlist_id: str | None, active_song_ids: set[str] | None) -> bool:
    if active_song_ids is None:
        return True
    if not playlist_id or not active_song_ids:
        return False
    try:
        return bool(get_playlist_track_ids(playlist_id) & active_song_ids)
    except Exception as exc:
        log_msg(tr("dd_api_error", endpoint="getPlaylist", err=exc))
        return True


def sync_playlist(name: str, song_ids: list[str], existing_map: dict[str, str] | None = None, batch_size: int = 50) -> str:
    playlist_id = get_or_create_playlist_id(name, existing_map=existing_map)
    pl_data = subsonic_req("getPlaylist", {"id": playlist_id})
    entries = pl_data.get("playlist", {}).get("entry", [])
    if isinstance(entries, dict):
        entries = [entries]
    if entries:
        remove_params: list[tuple[str, object]] = [("playlistId", playlist_id)]
        for idx in range(len(entries)):
            remove_params.append(("songIndexToRemove", idx))
        subsonic_req("updatePlaylist", remove_params)
    for start in range(0, len(song_ids), batch_size):
        chunk = song_ids[start:start + batch_size]
        add_params: list[tuple[str, object]] = [("playlistId", playlist_id)]
        for sid in chunk:
            add_params.append(("songIdToAdd", sid))
        subsonic_req("updatePlaylist", add_params)
    log_msg(tr("pl_updated", name=name, pid=playlist_id, count=len(song_ids)))
    return playlist_id


def _song_record(s: dict) -> dict:
    sid = str(s.get("id"))
    artist = (s.get("artist") or "").strip()
    title = (s.get("title") or "").strip()
    norm = normalize(f"{artist} {title}") or f"id:{sid}"
    return {
        "id": sid,
        "artist": artist,
        "title": title,
        "path": (s.get("path") or "").replace("\\", "/"),
        "starred": bool(s.get("starred")),
        "norm": norm,
        "artist_norm": normalize(artist),
    }


def get_random_local_songs(count: int = 6500) -> list[dict]:
    songs, seen_ids, stale_rounds = [], set(), 0
    while len(songs) < count and stale_rounds < 5:
        res = subsonic_req("getRandomSongs", {"size": min(500, count - len(songs))})
        items = res.get("randomSongs", {}).get("song", [])
        if not items:
            break
        added = 0
        for s in items:
            sid = s.get("id")
            if sid and str(sid) not in seen_ids:
                seen_ids.add(str(sid))
                songs.append(_song_record(s))
                added += 1
        stale_rounds = stale_rounds + 1 if added == 0 else 0
    return songs


def get_all_discovery_songs() -> list[dict]:
    music_root: Path = CONFIG["music_root"]
    discovery_dir: Path = CONFIG["discovery_dir"]
    if not discovery_dir.exists():
        return []
    try:
        discovery_rel = discovery_dir.resolve().relative_to(music_root.resolve()).as_posix()
    except ValueError:
        return []
    found, seen = [], set()
    for query in ("", "a", "e", "i", "o", "u", "the"):
        res = subsonic_req("search3", {"query": query, "songCount": 1000, "artistCount": 0, "albumCount": 0})
        for s in res.get("searchResult3", {}).get("song", []):
            rel_path = (s.get("path") or "").replace("\\", "/")
            sid = s.get("id")
            if sid and str(sid) not in seen and rel_path.startswith(discovery_rel + "/"):
                seen.add(str(sid))
                found.append(_song_record(s))
    return found


def trigger_scan_and_wait(seconds: int | None = None) -> None:
    wait_sec = CONFIG["scan_wait_sec"] if seconds is None else seconds
    subsonic_req("startScan")
    if wait_sec > 0:
        time.sleep(wait_sec)


def run_nextcloud_scan(rel_paths: list[str] | None = None) -> bool:
    if not CONFIG["nextcloud_enabled"] or not CONFIG["nextcloud_occ_cmd"]:
        return True
    paths = rel_paths or [CONFIG["nc_path_discovery"], CONFIG["nc_path_various"]]
    base_cmd = shlex.split(CONFIG["nextcloud_occ_cmd"])
    ok_all = True
    for rel in paths:
        try:
            proc = subprocess.run(base_cmd + ["files:scan", f"--path={rel}"], capture_output=True, text=True, timeout=600)
            if proc.returncode != 0:
                log_msg(tr("nc_scan_warn", rel=rel, err=proc.stderr.strip() or proc.stdout.strip()))
                ok_all = False
            else:
                log_msg(tr("nc_scan_ok", rel=rel))
        except Exception as exc:
            log_msg(tr("nc_scan_exc", rel=rel, exc=exc))
            ok_all = False
    return ok_all


def _pick_free_target(target_dir: Path, src_path: Path) -> Path:
    candidate = target_dir / src_path.name
    if not candidate.exists():
        return candidate
    ts = int(time.time())
    for idx in range(1, 10000):
        cand = target_dir / f"{src_path.stem}_{ts}_{idx}{src_path.suffix}"
        if not cand.exists():
            return cand
    return target_dir / f"{src_path.stem}_{ts}_{os.urandom(3).hex()}{src_path.suffix}"


def _is_safe_regular_file_inside(path: Path, root_dir: Path) -> tuple[bool, str]:
    if path.is_symlink():
        return False, "symlink"
    if not path.exists():
        return False, "missing"
    if not path.is_file():
        return False, "not_regular_file"
    try:
        resolved = path.resolve(strict=True)
        root_resolved = root_dir.resolve(strict=True)
        resolved.relative_to(root_resolved)
    except Exception:
        return False, "outside_root"
    return True, ""


def process_discovery_feedback(active_song_ids: set[str] | None) -> None:
    if active_song_ids is None:
        log_msg(tr("dd_api_error", endpoint="getNowPlaying", err="unavailable"))
        return
    discovery_dir: Path = CONFIG["discovery_dir"]
    various_dir: Path = CONFIG["various_dir"]
    music_root: Path = CONFIG["music_root"]
    retention_days = int(CONFIG["retention_days"])
    retention_sec = retention_days * 86400
    now = time.time()
    if not discovery_dir.exists():
        return
    various_dir.mkdir(parents=True, exist_ok=True)
    changed = False
    for song in get_all_discovery_songs():
        if song["id"] in active_song_ids:
            continue
        full_path = music_root / song["path"]
        ok_path, reason = _is_safe_regular_file_inside(full_path, discovery_dir)
        if not ok_path:
            if reason != "missing":
                log_msg(tr("dd_path_guard", path=str(full_path), reason=reason))
            continue
        if song.get("starred"):
            target = _pick_free_target(various_dir, full_path)
            log_msg(tr("keep_liked", name=full_path.name))
            shutil.move(str(full_path), str(target))
            changed = True
            continue
        if retention_days > 0 and (now - full_path.stat().st_ctime) >= retention_sec:
            log_msg(tr("del_old", days=retention_days, name=full_path.name))
            full_path.unlink(missing_ok=True)
            changed = True
    for root, dirs, files in os.walk(discovery_dir, topdown=False):
        rp = Path(root)
        if rp != discovery_dir and not dirs and not files:
            with contextlib.suppress(OSError):
                rp.rmdir()
    if changed:
        run_nextcloud_scan([CONFIG["nc_path_discovery"], CONFIG["nc_path_various"]])
        trigger_scan_and_wait()


def get_recommendations_listenbrainz(username: str, limit: int = 150) -> list[dict]:
    if not username:
        log_msg(tr("lb_no_user"))
        return []
    url = f"https://api.listenbrainz.org/1/cf/recommendation/user/{username}/recording?count={limit}"
    lb_headers = {"User-Agent": CONFIG["mb_user_agent"], "Accept": "application/json"}
    if CONFIG["listenbrainz_token"]:
        lb_headers["Authorization"] = f"Token {CONFIG['listenbrainz_token']}"
    cache_only = os.getenv("MB_CACHE_ONLY", "1") == "1"
    try:
        req = urllib.request.Request(url, headers=lb_headers)
        with urllib.request.urlopen(req, timeout=20) as resp:
            status = getattr(resp, "status", None) or resp.getcode()
            content_type = (resp.headers.get("Content-Type") or "").lower()
            raw_body = resp.read().decode("utf-8", errors="replace").strip()
        if status == 204 or not raw_body:
            log_msg(tr("lb_empty", status=status, user=username))
            return []
        if "json" not in content_type or raw_body.lstrip().startswith("<"):
            log_msg(tr("lb_non_json", ctype=content_type or "unknown"))
            return []
        mbids = [
            str(i["recording_mbid"]).strip()
            for i in json.loads(raw_body).get("payload", {}).get("mbids", [])
            if i.get("recording_mbid")
        ]
        if not mbids:
            return []
        cache, cache_dirty, result = load_mb_cache(), False, []
        mb_headers = {"User-Agent": CONFIG["mb_user_agent"], "Accept": "application/json"}
        target_mbids = mbids[:limit]
        log_msg(tr("lb_mbids", total=len(target_mbids), cached=sum(1 for m in target_mbids if m in cache)))
        for idx, mbid in enumerate(target_mbids, start=1):
            cached = cache.get(mbid)
            if cached and cached.get("artist") and cached.get("title"):
                result.append({"artist": cached["artist"], "title": cached["title"], "isrcs": list(cached.get("isrcs") or [])})
                continue
            if cache_only:
                continue
            mb_url = f"https://musicbrainz.org/ws/2/recording/{mbid}?inc=artist-credits+isrcs&fmt=json"
            rec, global_503 = None, False
            for attempt in range(4):
                try:
                    with urllib.request.urlopen(urllib.request.Request(mb_url, headers=mb_headers), timeout=15) as r:
                        raw = r.read().decode("utf-8", errors="replace").strip()
                        if raw and "json" in (r.headers.get("Content-Type") or "").lower() and not raw.lstrip().startswith("<"):
                            rec = json.loads(raw)
                    break
                except urllib.error.HTTPError as exc:
                    ra = exc.headers.get("Retry-After") if exc.headers else None
                    try:
                        wait_sec = float(ra) if ra is not None else (2 ** attempt) * 2.0
                    except ValueError:
                        wait_sec = (2 ** attempt) * 2.0
                    if exc.code == 503 and exc.headers and exc.headers.get("x-ratelimit-who") == "global":
                        log_msg(tr("mb_global_503", wait=wait_sec))
                        global_503 = True
                        break
                    if exc.code in (429, 503, 502, 504) and attempt < 3:
                        time.sleep(max(1.0, wait_sec) + random.uniform(0.2, 0.8))
                        continue
                    log_msg(tr("mb_skip_http", mbid=mbid, code=exc.code, reason=exc.reason))
                    break
                except Exception as exc:
                    if attempt < 3:
                        time.sleep(2.0 * (attempt + 1))
                        continue
                    log_msg(tr("mb_skip_exc", mbid=mbid, err=exc))
                    break
            if global_503:
                break
            if not rec:
                time.sleep(1.5)
                continue
            title = (rec.get("title") or "").strip()
            credits = rec.get("artist-credit") or []
            artist = (credits[0].get("name") or (credits[0].get("artist") or {}).get("name") or "").strip() if credits else ""
            isrcs = [c.strip() for c in (rec.get("isrcs") or []) if c and c.strip()]
            if artist and title:
                entry = {"artist": artist, "title": title, "isrcs": isrcs}
                cache[mbid] = entry
                cache_dirty = True
                result.append(entry)
            if idx % 10 == 0:
                log_msg(tr("mb_progress", idx=idx, total=len(target_mbids)))
            time.sleep(1.5)
        if cache_dirty:
            save_mb_cache(cache)
        return result
    except Exception as exc:
        log_msg(tr("lb_err", err=exc))
        return []


def _resolve_session_file(session_file: str | None = None) -> Path | None:
    if session_file:
        p = Path(session_file)
        if p.is_file():
            return p
    for cand in (
        Path(CONFIG["yadal_single_config_home"]) / "yadal" / "session.json",
        Path(CONFIG["yadal_config_dir"]) / "session.json",
        Path(CONFIG["yadal_config_dir"]) / ".local" / "share" / "yadal" / "session.json",
        SCRIPT_DIR / "config_album" / "yadal" / "session.json",
    ):
        if cand.is_file():
            return cand
    return None


def _refresh_tidal_session(path: Path, data: dict) -> str:
    sess = data.get("session") if isinstance(data.get("session"), dict) else {}
    auth = sess.get("auth") if isinstance(sess.get("auth"), dict) else {}
    pkce = auth.get("pkce_config") if isinstance(auth.get("pkce_config"), dict) else {}

    refresh_token = (auth.get("refresh_token") or "").strip()
    client_id = (auth.get("client_id") or pkce.get("client_id") or "").strip()
    client_secret = (auth.get("client_secret") or pkce.get("client_secret") or "").strip()
    if not (refresh_token and client_id):
        return ""

    payload: dict[str, str] = {
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
        "client_id": client_id,
    }
    if client_secret:
        payload["client_secret"] = client_secret

    req = urllib.request.Request(
        "https://auth.tidal.com/v1/oauth2/token",
        data=urlencode(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": "Mozilla/5.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            res = json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace").strip()
        log_msg(f"[TIDAL] Token refresh failed ({path.name}, HTTP {exc.code}): {body[:200]}")
        return ""
    except Exception as exc:
        log_msg(f"[TIDAL] Token refresh error ({path.name}): {exc}")
        return ""

    new_access = (res.get("access_token") or "").strip()
    if not new_access:
        return ""

    auth["access_token"] = new_access
    if res.get("refresh_token"):
        auth["refresh_token"] = str(res["refresh_token"]).strip()
    if res.get("expires_in"):
        with contextlib.suppress(TypeError, ValueError):
            auth["refresh_expiry"] = int(res["expires_in"])
    auth["last_refresh_time"] = int(time.time())
    sess["auth"] = auth
    data["session"] = sess

    with contextlib.suppress(OSError):
        atomic_write_json(path, data, preserve_mode=True)
    log_msg(f"[TIDAL] Access token refreshed ({path.name})")
    return new_access


def _load_tidal_session_auth(session_file: str | None = None, *, force_refresh: bool = False) -> tuple[str, str, Path | None]:
    path = _resolve_session_file(session_file)
    country = CONFIG["tidal_country"]
    if not path:
        return "", country, None
    try:
        data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return "", country, path

    user_info = data.get("user_info") if isinstance(data.get("user_info"), dict) else {}
    sess_cc = (user_info.get("countryCode") or user_info.get("country_code") or "").strip().upper()
    if len(sess_cc) == 2:
        country = sess_cc

    sess = data.get("session") if isinstance(data.get("session"), dict) else {}
    auth = sess.get("auth") if isinstance(sess.get("auth"), dict) else {}
    token = (
        auth.get("access_token")
        or auth.get("accessToken")
        or sess.get("access_token")
        or data.get("access_token")
        or ""
    ).strip()

    last_refresh = int(auth.get("last_refresh_time") or 0)
    expiry = int(auth.get("refresh_expiry") or 14400)
    is_expired = last_refresh > 0 and (time.time() - last_refresh) >= max(60, expiry - 300)

    if force_refresh or not token or is_expired:
        refreshed = _refresh_tidal_session(path, data)
        if refreshed:
            token = refreshed

    return token, country, path


def _tidal_api_get(path: str, query_params: dict[str, object], session_file: str | None = None) -> tuple[dict | None, str]:
    """Возвращает (data, status) где status: 'ok' | 'auth_error' | 'error'."""
    access_token, country, _ = _load_tidal_session_auth(session_file)
    params = dict(query_params)
    params.setdefault("countryCode", country)
    url = f"https://api.tidal.com/v1/{path.lstrip('/')}?{urlencode(params)}"

    for attempt in range(2):
        headers = {"User-Agent": "Mozilla/5.0"}
        if access_token:
            headers["Authorization"] = f"Bearer {access_token}"
        else:
            headers["x-tidal-token"] = CONFIG["tidal_token"]
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=12) as resp:
                return json.loads(resp.read().decode("utf-8", errors="replace")), "ok"
        except urllib.error.HTTPError as exc:
            if exc.code == 401 and attempt == 0:
                access_token, _, _ = _load_tidal_session_auth(session_file, force_refresh=True)
                if access_token:
                    continue
                return None, "auth_error"
            if exc.code in (401, 403):
                return None, "auth_error"
            if exc.code == 404:
                return {"items": []}, "ok"
            return None, "error"
        except Exception:
            return None, "error"
    return None, "error"


def _filter_streamable(items: list[dict]) -> list[dict]:
    ready = [
        it for it in items
        if it.get("id") and it.get("allowStreaming") is True and it.get("streamReady") is True
    ]
    if ready:
        return ready
    return [it for it in items if it.get("id") and it.get("allowStreaming") is True]


def find_tidal_url(
    artist: str,
    title: str,
    isrcs: list[str] | None = None,
    session_file: str | None = None,
) -> tuple[str | None, str]:
    """Возвращает (url, status): 'ok' | 'not_found' | 'auth_error' | 'error'."""
    had_error = False
    had_auth_error = False

    for isrc in (isrcs or []):
        data, st = _tidal_api_get("tracks", {"isrc": isrc}, session_file=session_file)
        if st == "auth_error":
            had_auth_error = True
            continue
        if st != "ok":
            had_error = True
            continue
        valid = _filter_streamable((data or {}).get("items") or [])
        if valid:
            best = max(valid, key=lambda x: int(x.get("popularity") or 0))
            return f"https://tidal.com/track/{best['id']}", "ok"

    data, st = _tidal_api_get(
        "search/tracks",
        {"query": f"{artist} {title}", "limit": 10},
        session_file=session_file,
    )
    if st == "auth_error":
        return None, "auth_error"
    if st != "ok":
        return None, "error"

    valid = _filter_streamable((data or {}).get("items") or [])
    if not valid:
        if had_auth_error:
            return None, "auth_error"
        if had_error:
            return None, "error"
        return None, "not_found"

    ta, tt = normalize(artist), normalize(title)
    exact: list[dict] = []
    partial: list[dict] = []
    for item in valid:
        it = normalize(item.get("title") or "")
        ia = " ".join(normalize(a.get("name") or "") for a in (item.get("artists") or [])) or normalize((item.get("artist") or {}).get("name") or "")
        if tt and tt == it and ta and ta in ia:
            exact.append(item)
        elif tt and tt in it and ta and ta in ia:
            partial.append(item)

    pool = exact or partial
    if not pool:
        return None, "not_found"
    best = max(pool, key=lambda x: int(x.get("popularity") or 0))
    return f"https://tidal.com/track/{best['id']}", "ok"


def build_yadal_cmd(tidal_url: str, outdir: Path, session_file: str | None) -> str:
    tpl = CONFIG["yadal_session_cmd_template"] if session_file else CONFIG["yadal_cmd_template"]
    return tpl.format(url=tidal_url, outdir=str(outdir), session_file=session_file or "")


def download_with_yadal(artist: str, title: str, outdir: Path, rotator: SessionRotator, isrcs: list[str] | None = None) -> tuple[bool, bool, bool]:
    """Возвращает (ok, is_failure, confirmed_not_found)."""
    outdir.mkdir(parents=True, exist_ok=True)
    session_file = rotator.current()
    tidal_url, search_status = find_tidal_url(artist, title, isrcs=isrcs, session_file=session_file)
    if not tidal_url:
        if search_status == "not_found":
            log_msg(tr("tidal_not_found", artist=artist, title=title))
            return False, False, True
        log_msg(f"[TIDAL] Search {search_status} for {artist} - {title} (not blacklisting)")
        rotator.advance()
        return False, True, False

    cmd_str = build_yadal_cmd(tidal_url, outdir, session_file)
    if CONFIG["dry_run_download"]:
        log_msg(tr("dry_run", artist=artist, title=title, cmd=cmd_str, sess=f" [session={session_file}]" if session_file else ""))
        rotator.advance()
        return False, False, False
    yadal_dir = Path(CONFIG["yadal_config_dir"])
    yadal_cache = yadal_dir / ".cache"
    yadal_cache.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["HOME"] = str(yadal_dir)
    env["XDG_CONFIG_HOME"] = str(Path(CONFIG["yadal_single_config_home"]))
    env["XDG_CACHE_HOME"] = str(yadal_cache)
    sess_info = f" session={Path(session_file).name}" if session_file else ""
    log_msg(tr("yadal_dl", artist=artist, title=title, url=tidal_url, sess=sess_info, outdir=outdir))
    try:
        proc = subprocess.run(shlex.split(cmd_str), cwd=str(outdir), env=env, capture_output=True, text=True, timeout=CONFIG["yadal_timeout_sec"])
    except subprocess.TimeoutExpired:
        log_msg(tr("yadal_timeout", sec=CONFIG["yadal_timeout_sec"], artist=artist, title=title))
        rotator.advance()
        return False, True, False
    if proc.returncode != 0:
        err_out = "\n".join(x.strip() for x in (proc.stdout, proc.stderr) if x and x.strip())
        log_msg(tr("yadal_err", code=proc.returncode, err=err_out))
        rotator.advance()
        return False, True, False
    rotator.advance()
    return True, False, False


def sleep_jitter(min_sec: float, max_sec: float) -> None:
    if max(min_sec, max_sec) > 0:
        time.sleep(random.uniform(min_sec, max(min_sec, max_sec)))


def build_playlist_tracks(
    local_pool: list[dict], recs: list[dict], shared_picked_norms: set[str], shared_artist_counts: dict[str, int],
    run_deadline: float, blacklist: set[str], rotator: SessionRotator, dl_counter: dict[str, int], download_new: bool = True,
) -> tuple[list[str], bool]:
    total, half, max_per_artist = CONFIG["total_tracks"], CONFIG["total_tracks"] // 2, CONFIG["max_per_artist"]
    picked_norms, artist_counts = set(shared_picked_norms), dict(shared_artist_counts)
    can_take = lambda a: (not a or max_per_artist <= 0 or artist_counts.get(a, 0) < max_per_artist)
    mark = lambda a: artist_counts.__setitem__(a, artist_counts.get(a, 0) + 1) if a else None

    existing_ids: list[str] = []
    shuffled_local = list(local_pool)
    random.shuffle(shuffled_local)
    for s in shuffled_local:
        if len(existing_ids) >= half:
            break
        if s["norm"] in picked_norms or not can_take(s["artist_norm"]):
            continue
        picked_norms.add(s["norm"]); mark(s["artist_norm"]); existing_ids.append(s["id"])

    new_ids: list[str] = []
    downloaded_recs: list[dict] = []
    consecutive_failures = 0
    local_by_norm = {s["norm"]: s["id"] for s in local_pool if s["norm"]}
    shuffled_recs = list(recs)
    random.shuffle(shuffled_recs)
    for rec in shuffled_recs:
        if len(new_ids) + len(downloaded_recs) >= half:
            break
        norm, a_norm = normalize(f"{rec['artist']} {rec['title']}"), normalize(rec["artist"])
        if not norm or norm in picked_norms:
            continue
        if norm in local_by_norm:
            if can_take(a_norm):
                picked_norms.add(norm); mark(a_norm); new_ids.append(local_by_norm[norm])
            continue
        if not download_new or norm in blacklist or not can_take(a_norm):
            continue
        if dl_counter["count"] >= CONFIG["max_downloads_per_run"]:
            log_msg(tr("cap_reached", cap=CONFIG["max_downloads_per_run"]))
            break
        if consecutive_failures >= CONFIG["yadal_max_failures"]:
            log_msg(tr("breaker", fails=consecutive_failures))
            break
        if time.monotonic() >= run_deadline:
            log_msg(tr("budget"))
            break
        ok, failed, confirmed_not_found = download_with_yadal(rec["artist"], rec["title"], CONFIG["discovery_dir"], rotator, rec.get("isrcs"))
        if ok:
            picked_norms.add(norm); mark(a_norm); downloaded_recs.append({"norm": norm, "artist_norm": a_norm})
            consecutive_failures = 0; dl_counter["count"] += 1
            if CONFIG["yadal_batch_size"] > 0 and dl_counter["count"] % CONFIG["yadal_batch_size"] == 0:
                log_msg(tr("batch_pause"))
                sleep_jitter(CONFIG["yadal_batch_pause_min_sec"], CONFIG["yadal_batch_pause_max_sec"])
            else:
                sleep_jitter(CONFIG["yadal_delay_min_sec"], CONFIG["yadal_delay_max_sec"])
        elif failed:
            consecutive_failures += 1
            sleep_jitter(CONFIG["yadal_delay_min_sec"], CONFIG["yadal_delay_max_sec"])
        elif confirmed_not_found and not CONFIG["dry_run_download"]:
            blacklist.add(norm)

    downloaded_any = bool(downloaded_recs)
    if downloaded_any:
        nc_ok = run_nextcloud_scan([CONFIG["nc_path_discovery"]])
        if not nc_ok:
            log_msg(tr("dd_occ_warn", count=len(downloaded_recs), rc=1))
        trigger_scan_and_wait()
        refreshed = {s["norm"]: s["id"] for s in get_all_discovery_songs() if s["norm"] and s["id"]}
        for s in get_random_local_songs(count=1000):
            if s["norm"] and s["id"]:
                refreshed.setdefault(s["norm"], s["id"])
        matched = 0
        for drec in downloaded_recs:
            if len(new_ids) >= half:
                break
            sid = refreshed.get(drec["norm"])
            if sid and sid not in new_ids and sid not in existing_ids:
                new_ids.append(sid)
                matched += 1
        missing = len(downloaded_recs) - matched
        if missing > 0:
            log_msg(tr("dd_dedup_missing", count=missing))

    if len(existing_ids) + len(new_ids) < total:
        needed, added_extra = total - (len(existing_ids) + len(new_ids)), 0
        for s in shuffled_local:
            if added_extra >= needed:
                break
            if s["norm"] in picked_norms or not can_take(s["artist_norm"]):
                continue
            picked_norms.add(s["norm"]); mark(s["artist_norm"]); new_ids.append(s["id"]); added_extra += 1
        if added_extra > 0:
            log_msg(tr("extra_local", added=added_extra, cur=len(existing_ids) + len(new_ids), total=total))

    shared_picked_norms.update(picked_norms)
    shared_artist_counts.clear(); shared_artist_counts.update(artist_counts)
    combined_ids = existing_ids + new_ids
    random.shuffle(combined_ids)
    return combined_ids, downloaded_any


def choose_targets_for_update(existing_map: dict[str, str], state: dict, active: set[str] | None, force_init: bool = False) -> list[str]:
    if active is None:
        log_msg(tr("dd_api_error", endpoint="getNowPlaying", err="unavailable"))
        return []
    pl_state = state.setdefault("playlists", {})
    if force_init or any(name not in existing_map for name in PLAYLIST_SLOTS):
        log_msg(tr("init_all"))
        targets: list[str] = []
        for cand in PLAYLIST_SLOTS:
            if is_playlist_currently_playing(existing_map.get(cand), active):
                log_msg(tr("pl_busy", name=cand))
                continue
            targets.append(cand)
        if not targets:
            log_msg(tr("pl_all_busy"))
        return targets

    ordered = sorted(PLAYLIST_SLOTS, key=lambda n: float(pl_state.get(n, {}).get("last_updated", 0.0)))
    for cand in ordered:
        if is_playlist_currently_playing(existing_map.get(cand), active):
            log_msg(tr("pl_busy", name=cand))
            continue
        log_msg(tr("pl_rotate", name=cand))
        return [cand]
    log_msg(tr("pl_all_busy"))
    return []


def main() -> None:
    parser = argparse.ArgumentParser(description="Daily Discovery rotator for Navidrome + ListenBrainz + yadal")
    parser.add_argument("--init", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--cron", action="store_true", help="Apply random delay up to CRON_SLEEP_MAX_SEC before running")
    args = parser.parse_args()

    if args.cron and CONFIG["cron_sleep_max_sec"] > 0:
        delay = random.randint(0, CONFIG["cron_sleep_max_sec"])
        if delay > 0:
            log_msg(f"[CRON] Sleeping {delay}s before run")
            time.sleep(delay)

    if args.dry_run:
        CONFIG["dry_run_download"] = True
        log_msg(tr("dd_dry_run"))

    with managed_lock(LOCK_FILE) as ok_lock:
        if not ok_lock:
            return
        run_deadline = time.monotonic() + max(60, CONFIG["max_run_minutes"] * 60)
        blacklist, state = load_blacklist(), load_state()
        rotator = SessionRotator(CONFIG["tidal_session_files"], start_index=int(state.get("session_index", 0)))

        active = get_currently_playing_song_ids(CONFIG["now_playing_max_minutes"])
        if active is None:
            log_msg(tr("dd_api_error", endpoint="getNowPlaying", err="aborting run"))
            return

        process_discovery_feedback(active)
        existing_map = get_existing_playlists_by_name()
        targets = choose_targets_for_update(existing_map, state, active, force_init=args.init)
        if not targets:
            save_blacklist(blacklist)
            return
        local_pool = get_random_local_songs(count=max(6500, CONFIG["total_tracks"] * len(targets) * 4))
        if not local_pool:
            log_msg(tr("lib_empty"))
            save_blacklist(blacklist)
            return
        recs = get_recommendations_listenbrainz(CONFIG["listenbrainz_user"], limit=max(CONFIG["listenbrainz_limit"], CONFIG["total_tracks"]))
        shared_norms, shared_artists, dl_counter, now_ts = set(), {}, {"count": 0}, time.time()
        for pl_name in targets:
            track_ids, _ = build_playlist_tracks(local_pool, recs, shared_norms, shared_artists, run_deadline, blacklist, rotator, dl_counter, True)
            # Повторная проверка занятости непосредственно перед записью
            active_now = get_currently_playing_song_ids(CONFIG["now_playing_max_minutes"])
            if is_playlist_currently_playing(existing_map.get(pl_name), active_now):
                log_msg(tr("pl_busy", name=pl_name))
                continue
            pid = sync_playlist(pl_name, track_ids, existing_map=existing_map)
            existing_map[pl_name] = pid
            state["playlists"][pl_name] = {"id": pid, "last_updated": now_ts, "count": len(track_ids)}
            state["session_index"] = rotator.index
            save_state(state)
        save_blacklist(blacklist)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)