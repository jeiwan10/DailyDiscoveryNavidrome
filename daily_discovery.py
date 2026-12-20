#!/usr/bin/env python3
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import random
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from i18n import tr

APP_DIR = Path(__file__).resolve().parent
LOGS_DIR = APP_DIR / "logs"
LOGS_DIR.mkdir(parents=True, exist_ok=True)
LOCK_FILE = Path("/tmp/daily_discovery.lock")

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


def log_line(msg: str, log_path: Path | None = None) -> None:
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    line = f"[{ts}] {msg}"
    print(line, flush=True)
    target = log_path or (LOGS_DIR / "daily_discovery.log")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass


def archive_weekly_log(log_path: Path) -> Path | None:
    if not log_path.exists() or log_path.stat().st_size == 0:
        return None
    stamp = datetime.now(timezone.utc).strftime("%Y-W%V_%Y%m%d")
    archive_path = LOGS_DIR / f"weekly_{stamp}.log"
    idx = 1
    while archive_path.exists():
        archive_path = LOGS_DIR / f"weekly_{stamp}_{idx}.log"
        idx += 1
    shutil.move(str(log_path), str(archive_path))
    return archive_path


def atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}.{threading_tid()}")
    data = json.dumps(payload, ensure_ascii=False, indent=2)
    with tmp.open("w", encoding="utf-8") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def threading_tid() -> int:
    try:
        import threading
        return threading.get_ident()
    except Exception:
        return os.getpid()


def safe_read_json(path: Path, default: dict[str, Any], required_keys: tuple[str, ...] = ()) -> tuple[dict[str, Any], str | None]:
    if not path.exists():
        return dict(default), None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("root is not object")
        for key in required_keys:
            if key not in raw:
                raise ValueError(f"missing key {key}")
        return raw, None
    except Exception as exc:
        corrupt = path.with_name(f"{path.name}.corrupt.{int(time.time())}")
        try:
            shutil.copy2(path, corrupt)
        except OSError:
            pass
        return dict(default), str(corrupt)


def validate_media_paths() -> tuple[bool, dict[str, Path], str]:
    try:
        retention = int(os.environ.get("RETENTION_DAYS", "30"))
        if retention <= 0:
            return False, {}, "RETENTION_DAYS must be positive"
    except ValueError:
        return False, {}, "RETENTION_DAYS invalid"

    music_root_s = os.environ.get("MUSIC_ROOT", "").strip()
    disc_s = os.environ.get("DISCOVERY_DIR", "").strip()
    var_s = os.environ.get("VARIOUS_DIR", "").strip()
    var_alb_s = os.environ.get("VARIOUS_ALBUMS_DIR", "").strip()
    if not all([music_root_s, disc_s, var_s, var_alb_s]):
        return False, {}, "missing media directory env vars"

    root = Path(music_root_s).resolve()
    disc = Path(disc_s).resolve()
    var = Path(var_s).resolve()
    var_alb = Path(var_alb_s).resolve()

    if not root.is_absolute():
        return False, {}, "MUSIC_ROOT must be absolute"
    for name, p in [("DISCOVERY_DIR", disc), ("VARIOUS_DIR", var), ("VARIOUS_ALBUMS_DIR", var_alb)]:
        if p == root or root not in p.parents:
            return False, {}, f"{name} must be a strict subdirectory of MUSIC_ROOT"
    dirs = [disc, var, var_alb]
    if len({str(d) for d in dirs}) != len(dirs):
        return False, {}, "media subdirectories must not overlap/duplicate"
    return True, {"root": root, "discovery": disc, "various": var, "various_albums": var_alb}, "ok"


def is_safe_child_file(path: Path, root: Path) -> tuple[bool, str]:
    if path.is_symlink():
        return False, "symlink rejected"
    try:
        resolved = path.resolve(strict=True)
    except OSError:
        return False, "missing/unresolvable"
    if resolved == root or root not in resolved.parents:
        return False, "escapes root"
    if not resolved.is_file():
        return False, "not a regular file"
    return True, "ok"


def unique_dest_path(dest_dir: Path, filename: str) -> Path:
    dest_dir.mkdir(parents=True, exist_ok=True)
    candidate = dest_dir / filename
    if not candidate.exists():
        return candidate
    stem = candidate.stem
    suffix = candidate.suffix
    i = 1
    while True:
        alt = dest_dir / f"{stem} (dup {i}){suffix}"
        if not alt.exists():
            return alt
        i += 1


class SubsonicClient:
    def __init__(self, base_url: str, user: str, password: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.user = user
        self.password = password

    def call(self, endpoint: str, params: dict[str, Any] | None = None) -> tuple[str, dict[str, Any] | None, str]:
        if not self.base_url or not self.user or not self.password:
            return "error", None, "missing Subsonic credentials"
        salt = hashlib.sha256(os.urandom(16)).hexdigest()[:12]
        token = hashlib.md5((self.password + salt).encode("utf-8")).hexdigest()
        q = {
            "u": self.user,
            "t": token,
            "s": salt,
            "v": "1.16.1",
            "c": "DailyDiscovery",
            "f": "json",
        }
        if params:
            q.update({k: str(v) for k, v in params.items()})
        url = f"{self.base_url}/rest/{endpoint}.view?{urllib.parse.urlencode(q)}"
        req = urllib.request.Request(url, headers={"User-Agent": os.environ.get("MB_USER_AGENT", "DailyDiscovery/1.0")})
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                return "auth_error", None, f"HTTP {exc.code}"
            return "error", None, f"HTTP {exc.code}"
        except Exception as exc:
            return "error", None, str(exc)

        sub = data.get("subsonic-response", {})
        if sub.get("status") != "ok":
            err = sub.get("error", {})
            code = err.get("code", 0)
            if code in (40, 41, 50):
                return "auth_error", None, err.get("message", f"code {code}")
            return "error", None, err.get("message", f"code {code}")
        return "ok", sub, "ok"

    def get_now_playing_ids(self) -> tuple[str, set[str], str]:
        status, payload, err = self.call("getNowPlaying")
        if status != "ok" or not payload:
            return status, set(), err
        entries = payload.get("nowPlaying", {}).get("entry", [])
        if isinstance(entries, dict):
            entries = [entries]
        ids = {str(e.get("id")) for e in entries if isinstance(e, dict) and e.get("id")}
        return "ok", ids, "ok"

    def get_starred_ids(self) -> tuple[str, set[str], str]:
        status, payload, err = self.call("getStarred2")
        if status != "ok" or not payload:
            return status, set(), err
        songs = payload.get("starred2", {}).get("song", [])
        if isinstance(songs, dict):
            songs = [songs]
        ids = {str(s.get("id")) for s in songs if isinstance(s, dict) and s.get("id")}
        return "ok", ids, "ok"

    def list_songs_paged(self, max_pages: int = 200, page_size: int = 500) -> tuple[str, list[dict[str, Any]], bool, str]:
        songs: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        offset = 0
        truncated = False
        for _ in range(max_pages):
            status, payload, err = self.call("search3", {"query": "", "songCount": page_size, "songOffset": offset})
            if status != "ok" or not payload:
                return status, songs, True, err
            chunk = payload.get("searchResult3", {}).get("song", [])
            if isinstance(chunk, dict):
                chunk = [chunk]
            if not chunk:
                break
            added = 0
            for item in chunk:
                sid = str(item.get("id", ""))
                if sid and sid not in seen_ids:
                    seen_ids.add(sid)
                    songs.append(item)
                    added += 1
            if len(chunk) < page_size or added == 0:
                break
            offset += page_size
        else:
            truncated = True
        return "ok", songs, truncated, "ok"

    def start_scan_and_wait(self, timeout_sec: int = 90) -> bool:
        status, _, _ = self.call("startScan")
        if status != "ok":
            return False
        deadline = time.monotonic() + timeout_sec
        time.sleep(3)
        while time.monotonic() < deadline:
            st, payload, _ = self.call("getScanStatus")
            if st != "ok" or not payload:
                return False
            scanning = bool(payload.get("scanStatus", {}).get("scanning", False))
            if not scanning:
                return True
            time.sleep(3)
        return False


def classify_tidal_lookup(found: bool, transient_err: str | None = None, auth_err: bool = False) -> str:
    if found:
        return "found"
    if auth_err:
        return "auth_error"
    if transient_err:
        return "transient_error"
    return "confirmed_missing"


def run_nextcloud_scan(scope: str) -> tuple[bool, int]:
    if os.environ.get("NEXTCLOUD_ENABLED", "0") != "1":
        return True, 0
    occ_cmd = os.environ.get("NEXTCLOUD_OCC_CMD", "").strip()
    nc_user = os.environ.get("NEXTCLOUD_USER", "").strip()
    if not occ_cmd or not nc_user:
        return False, 2
    subpath_map = {
        "all": os.environ.get("NC_PATH_MUSIC", ""),
        "music": os.environ.get("NC_PATH_MUSIC", ""),
        "various": os.environ.get("NC_PATH_VARIOUS", ""),
        "various_albums": os.environ.get("NC_PATH_VARIOUS_ALBUMS", ""),
        "discovery": os.environ.get("NC_PATH_DISCOVERY", ""),
    }
    subpath = subpath_map.get(scope, "").strip()
    if not subpath:
        log_line(f"Nextcloud scan skipped for scope={scope}: NC_PATH_* mapping not set")
        return False, 2
    cmd = f"{occ_cmd} files:scan --path={urllib.parse.quote(subpath, safe='/')}"
    if os.geteuid() == 0:
        full_cmd = ["su", "-s", "/bin/sh", nc_user, "-c", cmd]
    else:
        full_cmd = ["/bin/sh", "-c", cmd]
    import subprocess
    proc = subprocess.run(full_cmd, capture_output=True, text=True)
    return proc.returncode == 0, proc.returncode


def acquire_lock() -> Any:
    fh = LOCK_FILE.open("w", encoding="utf-8")
    fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
    return fh


def main() -> int:
    parser = argparse.ArgumentParser(description="Daily Discovery playlist rotation")
    parser.add_argument("--dry-run", action="store_true", help="Read-only connectivity and path checks")
    parser.add_argument("--init", action="store_true", help="Initialize all 3 playlists")
    args = parser.parse_args()

    ok_paths, paths, reason = validate_media_paths()
    if not ok_paths:
        log_line(tr("dd_path_guard", UI_LANG, path=os.environ.get("MUSIC_ROOT", ""), reason=reason))
        return 2

    client = SubsonicClient(
        os.environ.get("NAVIDROME_URL", "http://127.0.0.1:4533"),
        os.environ.get("ND_USER", ""),
        os.environ.get("ND_PASS", ""),
    )

    if args.dry_run:
        log_line(tr("dd_dry_run", UI_LANG))
        st_ping, _, err_ping = client.call("ping")
        st_pl, _, err_pl = client.call("getPlaylists")
        log_line(f"ping={st_ping} ({err_ping}), getPlaylists={st_pl} ({err_pl})")
        for key, p in paths.items():
            log_line(f"dir {key}={p} exists={p.exists()} writable={os.access(p, os.W_OK)}")
        return 0 if (st_ping == "ok" and st_pl == "ok") else 1

    fh = acquire_lock()
    try:
        state_path = APP_DIR / "discovery_state.json"
        blacklist_path = APP_DIR / "discovery_blacklist.json"
        state, state_corrupt = safe_read_json(state_path, {"playlists": {}, "pending_downloads": [], "unindexed_local_fills": 0}, ("playlists",))
        if state_corrupt:
            log_line(f"Corrupted state backed up to {state_corrupt}")
        blacklist, bl_corrupt = safe_read_json(blacklist_path, {"tracks": []}, ("tracks",))
        if bl_corrupt:
            log_line(f"Corrupted blacklist backed up to {bl_corrupt}")

        np_status, now_playing, np_err = client.get_now_playing_ids()
        if np_status != "ok":
            log_line(tr("dd_api_error", UI_LANG, endpoint="getNowPlaying", err=np_err))
            return 1

        st_status, starred, st_err = client.get_starred_ids()
        if st_status != "ok":
            log_line(tr("dd_api_error", UI_LANG, endpoint="getStarred2", err=st_err))
            return 1

        lib_status, songs, truncated, lib_err = client.list_songs_paged()
        if lib_status != "ok":
            log_line(tr("dd_api_error", UI_LANG, endpoint="search3", err=lib_err))
            return 1
        if truncated:
            log_line("Warning: Subsonic library listing hit page cap; results may be incomplete")

        retention_days = int(os.environ.get("RETENTION_DAYS", "30"))
        now_ts = time.time()
        retention_sec = retention_days * 86400

        for song in songs:
            sid = str(song.get("id", ""))
            rel = str(song.get("path", "")).strip()
            if not sid or not rel or Path(rel).is_absolute():
                continue
            candidate = (paths["root"] / rel)
            safe, why = is_safe_child_file(candidate, paths["discovery"])
            if not safe:
                continue
            if sid in now_playing:
                continue
            if sid in starred:
                dest = unique_dest_path(paths["various"], candidate.name)
                shutil.move(str(candidate), str(dest))
                log_line(f"Starred -> Various: {dest.name}")
            else:
                age = now_ts - candidate.stat().st_mtime
                if age >= retention_sec:
                    candidate.unlink()
                    log_line(f"Expired ({retention_days}d) removed: {candidate.name}")

        # Загрузка ожидающих после скана (счёт ровно один раз)
        pending: list[dict[str, Any]] = list(state.get("pending_downloads") or [])
        resolved_ids: list[str] = []
        used_artists: set[str] = set()
        unindexed_fills = int(state.get("unindexed_local_fills") or 0)
        song_by_path = {str(s.get("path", "")): str(s.get("id", "")) for s in songs if s.get("path") and s.get("id")}

        if pending and os.environ.get("DRY_RUN_DOWNLOAD", "0") != "1":
            client.start_scan_and_wait()
            _, refreshed_songs, _, _ = client.list_songs_paged()
            song_by_path = {str(s.get("path", "")): str(s.get("id", "")) for s in refreshed_songs if s.get("path") and s.get("id")}
            still_pending: list[dict[str, Any]] = []
            for item in pending:
                artist = str(item.get("artist", "")).lower()
                rel_path = str(item.get("rel_path", ""))
                sid = song_by_path.get(rel_path)
                if sid and sid not in resolved_ids:
                    resolved_ids.append(sid)
                    if artist:
                        used_artists.add(artist)
                else:
                    unindexed_fills += 1
                    still_pending.append(item)
            pending = still_pending
            if unindexed_fills:
                log_line(tr("dd_dedup_missing", UI_LANG, count=unindexed_fills))

        target_count = 30
        local_pool = [str(s.get("id")) for s in songs if s.get("id") and str(s.get("id")) not in now_playing]
        random.shuffle(local_pool)

        targets = ["Daily Discovery 1", "Daily Discovery 2", "Daily Discovery 3"] if args.init else ["Daily Discovery 1"]
        for pl_name in targets:
            ids = list(resolved_ids)
            for sid in local_pool:
                if len(ids) >= target_count:
                    break
                if sid not in ids:
                    ids.append(sid)
            # Повторная проверка перед записью
            pl_status, pl_payload, _ = client.call("getPlaylists")
            if pl_status != "ok" or not pl_payload:
                log_line(tr("dd_api_error", UI_LANG, endpoint="getPlaylists", err="skip write"))
                continue
            existing_id = None
            for pl in pl_payload.get("playlists", {}).get("playlist", []):
                if pl.get("name") == pl_name:
                    existing_id = pl.get("id")
                    break
            params: dict[str, Any] = {"name": pl_name, "songId": ids}
            if existing_id:
                params["playlistId"] = existing_id
            client.call("createPlaylist", params)
            state["playlists"][pl_name] = {"updated_at": datetime.now(timezone.utc).isoformat(), "count": len(ids)}

        state["pending_downloads"] = pending
        state["unindexed_local_fills"] = unindexed_fills
        atomic_write_json(state_path, state)
        atomic_write_json(blacklist_path, blacklist)

        nc_ok, nc_rc = run_nextcloud_scan("discovery")
        if not nc_ok and os.environ.get("NEXTCLOUD_ENABLED", "0") == "1":
            log_line(tr("dd_occ_warn", UI_LANG, count=len(resolved_ids), rc=nc_rc))

        archived = archive_weekly_log(LOGS_DIR / "daily_discovery.log")
        if archived:
            log_line(f"Archived weekly log to {archived.name}", log_path=LOGS_DIR / "daily_discovery.log")
        return 0
    finally:
        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        fh.close()


if __name__ == "__main__":
    sys.exit(main())