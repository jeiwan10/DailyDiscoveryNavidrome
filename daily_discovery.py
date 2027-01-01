#!/usr/bin/env python3
import argparse
import contextlib
import fcntl
import json
import os
import random
import re
import sys
import time
import urllib.request
from pathlib import Path
from urllib.parse import quote, urlencode

from discovery_modules.config import DB_FILE, LOCK_FILE, env_bool, env_float, env_int, env_str
from discovery_modules.db import (
    add_blacklist,
    get_active_schedule_batch,
    get_blacklist,
    get_mb_cache_bulk,
    get_playlist_schedule_status,
    get_playlist_state,
    mark_playlist_schedule_run,
    get_system_nd_creds,
    get_user,
    get_user_storage,
    is_user_background_allowed,
    list_managed_files_fifo,
    list_users,
    migrate_legacy_json_if_needed,
    normalize_managed_path,
    register_managed_file,
    resolve_effective_playlist_params,
    update_job_progress,
    update_user_profile,
    upsert_playlist_state,
)
from discovery_modules.i18n import lang_context, tr
from discovery_modules.lb_warmup import validate_listenbrainz_token
from discovery_modules.local_auth import is_downloaders_only
from discovery_modules.logger import log_debug, log_msg
from discovery_modules.providers import TrackQuery, download_with_fallback
from discovery_modules.providers.base import normalize_dedup_text
from discovery_modules.storage import (
    enforce_user_quota,
    find_and_link_from_global_index,
    get_managed_discovery_usage_bytes,
    index_library_songs,
    run_nextcloud_scan_for_user,
    safe_handle_managed_file,
)

PLAYLIST_SLOTS = [
    "Daily Discovery 1",
    "Daily Discovery 2",
    "Daily Discovery 3",
]

_VERSION_KEYWORD_RE = (
    r"(?:feat\.?|ft\.?|featuring|remaster(?:ed)?|mix|remix|version|edit|live|"
    r"acoustic|instrumental|deluxe|radio|mono|stereo|explicit|clean|demo|dub|extended|single|album)"
)
_PAREN_VERSION_RE = re.compile(rf"[\(\[][^\)\]]*\b{_VERSION_KEYWORD_RE}\b[^\)\]]*[\)\]]", re.IGNORECASE)
_TRAILING_DASH_VERSION_RE = re.compile(rf"\s+-\s+.*\b{_VERSION_KEYWORD_RE}\b.*$", re.IGNORECASE)
_TRAILING_FEAT_RE = re.compile(r"\s+(?:feat\.?|ft\.?|featuring)\b.*$", re.IGNORECASE)
_ARTIST_SPLIT_RE = re.compile(r"\s*(?:,|&|/|\bx\b|\band\b|\bfeat\.?\b|\bft\.?\b|\bfeaturing\b|\bwith\b)\s*", re.IGNORECASE)
_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.IGNORECASE)
_ISRC_RE = re.compile(r"^[A-Z]{2}[A-Z0-9]{3}\d{7}$")


def _is_maint_lock_busy() -> bool:
    maint_p = Path(env_str("DD_MAINT_LOCK", "/var/lock/daily_discovery_maint.lock"))
    if not maint_p.is_file():
        return False
    try:
        fd = os.open(str(maint_p), os.O_RDONLY)
    except OSError:
        return False
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        fcntl.flock(fd, fcntl.LOCK_UN)
        return False
    except BlockingIOError:
        return True
    finally:
        os.close(fd)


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
            log_msg("Maintenance lock is active; skipping discovery run to protect state/DB", level="WARN")
            yield False
            return
        yield True
    finally:
        if acquired:
            with contextlib.suppress(OSError):
                fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


@contextlib.contextmanager
def managed_lock(lock_path: Path, wait_timeout_sec: int = 300, poll_interval: float = 2.0):
    """Persistent flock file — never unlinked while another process holds flock."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + max(0, wait_timeout_sec)
    waited_logged = False
    fh = lock_path.open("a+", encoding="utf-8")
    acquired = False
    try:
        while True:
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                acquired = True
                break
            except BlockingIOError:
                if int(deadline - time.monotonic()) <= 0:
                    log_msg(tr("job_busy"))
                    yield False
                    return
                if not waited_logged:
                    log_msg(f"Lock busy; waiting up to {wait_timeout_sec}s...")
                    waited_logged = True
                time.sleep(min(poll_interval, max(0.5, deadline - time.monotonic())))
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


def _clean_alnum(text: str) -> str:
    cleaned = "".join(ch if ch.isalnum() else " " for ch in text.casefold())
    return " ".join(cleaned.split())


def normalize_artist(artist: str) -> str:
    text = (artist or "").strip()
    if not text:
        return ""
    text = _PAREN_VERSION_RE.sub("", text)
    text = _TRAILING_FEAT_RE.sub("", text)
    return _clean_alnum(text)


def normalize_title(title: str) -> str:
    text = (title or "").strip()
    if not text:
        return ""
    text = _PAREN_VERSION_RE.sub("", text)
    text = _TRAILING_DASH_VERSION_RE.sub("", text)
    text = _TRAILING_FEAT_RE.sub("", text)
    return _clean_alnum(text)


def normalize_track(artist: str, title: str) -> str:
    a = normalize_artist(artist)
    t = normalize_title(title)
    if a and t:
        return f"{a} {t}"
    return a or t


def normalize(text: str) -> str:
    """General-purpose normalization preserving meaningful words like 'Live' in titles/artists."""
    val = (text or "").strip()
    if not val:
        return ""
    val = _PAREN_VERSION_RE.sub("", val)
    val = _TRAILING_DASH_VERSION_RE.sub("", val)
    val = _TRAILING_FEAT_RE.sub("", val)
    return _clean_alnum(val)


def split_artists(artist: str) -> set[str]:
    parts = _ARTIST_SPLIT_RE.split((artist or "").strip())
    out = set()
    for p in parts:
        cleaned = _clean_alnum(p)
        if cleaned:
            out.add(cleaned)
    return out


def subsonic_req(
    endpoint: str,
    extra_params: list[tuple[str, object]] | dict[str, object] | None = None,
    *,
    nd_user: str,
    nd_token: str,
    nd_salt: str,
) -> dict:
    if not (nd_user and nd_token and nd_salt):
        raise RuntimeError(f"Navidrome credentials not configured for user '{nd_user}'")
    params: list[tuple[str, object]] = [
        ("u", nd_user), ("t", nd_token), ("s", nd_salt),
        ("v", "1.16.1"), ("c", "daily_discovery_platform"), ("f", "json"),
    ]
    if isinstance(extra_params, dict):
        params.extend(extra_params.items())
    elif isinstance(extra_params, list):
        params.extend(extra_params)

    nd_url = env_str("NAVIDROME_URL", "http://127.0.0.1:4533").rstrip("/")
    body = urlencode(params).encode("utf-8")
    req = urllib.request.Request(
        f"{nd_url}/rest/{endpoint}",
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="replace"))
    sub_resp = data.get("subsonic-response", {})
    if sub_resp.get("status") != "ok":
        raise RuntimeError(f"Subsonic API error in {endpoint}: {sub_resp.get('error')}")
    return sub_resp


def _song_record(s: dict) -> dict:
    sid = str(s.get("id"))
    artist = (s.get("artist") or "").strip()
    title = (s.get("title") or "").strip()
    norm = normalize_track(artist, title) or f"id:{sid}"
    return {
        "id": sid,
        "artist": artist,
        "title": title,
        "path": (s.get("path") or "").replace("\\", "/"),
        "starred": bool(s.get("starred")),
        "norm": norm,
        "artist_norm": normalize_artist(artist),
        "title_norm": normalize_title(title),
        "dedup_norm": f"{normalize_artist(artist)} {normalize_dedup_text(title)}".strip(),
    }


def _is_playlist_owned_by(pl: dict, username: str) -> bool:
    owner = str(pl.get("owner") or "").strip()
    if not owner:
        return env_bool("SUBSONIC_ALLOW_EMPTY_OWNER", False)
    return owner.casefold() == (username or "").strip().casefold()


def get_owned_playlists_by_id(creds: dict) -> dict[str, dict]:
    """Returns {playlist_id: playlist_dict} strictly owned by creds['nd_user']."""
    pl_res = subsonic_req("getPlaylists", **creds)
    playlists = pl_res.get("playlists", {}).get("playlist", [])
    if isinstance(playlists, dict):
        playlists = [playlists]
    me = creds.get("nd_user") or ""
    out: dict[str, dict] = {}
    for pl in playlists:
        pid = pl.get("id")
        if pid and _is_playlist_owned_by(pl, me):
            out[str(pid)] = pl
    return out


def get_existing_playlists_by_name(creds: dict) -> dict[str, str]:
    owned = get_owned_playlists_by_id(creds)
    return {str(pl["name"]): pid for pid, pl in owned.items() if pl.get("name")}


def _create_private_managed_playlist(username: str, slot_name: str, creds: dict) -> str:
    created = subsonic_req("createPlaylist", {"name": slot_name}, **creds)
    pl_id = created.get("playlist", {}).get("id")
    if not pl_id:
        raise RuntimeError(tr("pl_create_err", name=slot_name))
    pid = str(pl_id)
    try:
        subsonic_req("updatePlaylist", [("playlistId", pid), ("public", "false")], **creds)
    except Exception as exc:
        log_msg(f"Failed to set playlist '{slot_name}' ({pid}) private: {exc}", level="WARN", user=username)
    upsert_playlist_state(username, slot_name, pid, 0, last_updated=0.0)
    return pid


def resolve_managed_playlist_id(
    username: str,
    slot_name: str,
    owned_by_id: dict[str, dict],
    creds: dict,
    *,
    create_if_missing: bool = False,
) -> str | None:
    """Two-level binding: playlist_id MUST be recorded in playlist_state AND owned by username."""
    pl_state = get_playlist_state(username)
    saved_id = str((pl_state.get(slot_name) or {}).get("playlist_id") or "").strip()
    if saved_id and saved_id in owned_by_id:
        return saved_id
    if not create_if_missing:
        return None
    fresh_owned = get_owned_playlists_by_id(creds)
    owned_by_id.clear()
    owned_by_id.update(fresh_owned)
    if saved_id and saved_id in owned_by_id:
        return saved_id
    if saved_id:
        log_msg(
            f"Saved playlist ID '{saved_id}' for '{slot_name}' missing or not owned by '{username}'; creating a new private playlist",
            level="WARN",
            user=username,
        )
    pid = _create_private_managed_playlist(username, slot_name, creds)
    owned_by_id[pid] = {"id": pid, "name": slot_name, "owner": creds.get("nd_user") or username, "public": False}
    return pid


def get_or_create_playlist_id(name: str, existing_map: dict[str, str], creds: dict) -> str:
    username = creds.get("nd_user") or ""
    owned = get_owned_playlists_by_id(creds)
    pid = resolve_managed_playlist_id(username, name, owned, creds, create_if_missing=True)
    if not pid:
        raise RuntimeError(tr("pl_create_err", name=name))
    existing_map[name] = pid
    return pid


def get_playlist_track_ids(playlist_id: str, creds: dict) -> set[str]:
    pl_data = subsonic_req("getPlaylist", {"id": playlist_id}, **creds)
    entries = pl_data.get("playlist", {}).get("entry", [])
    if isinstance(entries, dict):
        entries = [entries]
    return {str(e.get("id")) for e in entries if e.get("id")}


def get_currently_playing_songs(creds: dict, max_minutes: int = 15) -> tuple[set[str] | None, set[str], set[str]]:
    try:
        data = subsonic_req("getNowPlaying", **creds)
    except Exception as exc:
        log_msg(tr("np_err", err=exc), level="WARN", user=creds["nd_user"])
        return None, set(), set()
    entries = data.get("nowPlaying", {}).get("entry", [])
    if isinstance(entries, dict):
        entries = [entries]
    ids, paths, norms = set(), set(), set()
    for e in entries:
        if not e.get("id"):
            continue
        m_ago = e.get("minutesAgo")
        if m_ago is not None:
            try:
                if int(m_ago) > max_minutes:
                    continue
            except (TypeError, ValueError):
                pass
        ids.add(str(e["id"]))
        if e.get("path"):
            paths.add((e["path"] or "").replace("\\", "/"))
        n = normalize_track(e.get("artist") or "", e.get("title") or "")
        if n:
            norms.add(n)
    return ids, paths, norms


def _resolve_active_ids_via_getsong(
    active_ids: set[str],
    known_id_to_path: dict[str, str],
    music_root: Path,
    creds: dict,
) -> tuple[set[str], set[str]]:
    """Resolves active playing song IDs missing path/tags via getSong."""
    extra_paths: set[str] = set()
    extra_norms: set[str] = set()
    for sid in active_ids:
        if sid in known_id_to_path:
            extra_paths.add(known_id_to_path[sid])
            continue
        try:
            res = subsonic_req("getSong", {"id": sid}, **creds)
            s = res.get("song") or {}
            p = (s.get("path") or "").replace("\\", "/").lstrip("/")
            if p and music_root:
                extra_paths.add(normalize_managed_path(music_root / p))
            n = normalize_track(s.get("artist") or "", s.get("title") or "")
            if n:
                extra_norms.add(n)
        except Exception as exc:
            log_debug(f"getSong({sid}) failed during active check: {exc}", user=creds["nd_user"])
    return extra_paths, extra_norms


def is_playlist_currently_playing(playlist_id: str | None, active_song_ids: set[str] | None, creds: dict) -> bool:
    if active_song_ids is None:
        return True
    if not playlist_id or not active_song_ids:
        return False
    try:
        return bool(get_playlist_track_ids(playlist_id, creds) & active_song_ids)
    except Exception as exc:
        log_msg(tr("dd_api_error", endpoint="getPlaylist", err=exc), level="WARN", user=creds["nd_user"])
        return True


def sync_playlist(
    name: str,
    song_ids: list[str],
    existing_map: dict[str, str],
    creds: dict,
    batch_size: int = 50,
    *,
    playlist_id: str | None = None,
) -> str | None:
    if not song_ids:
        log_debug(f"Skipping empty update for playlist {name}", user=creds["nd_user"])
        return None
    if not playlist_id:
        playlist_id = get_or_create_playlist_id(name, existing_map, creds)
    pl_data = subsonic_req("getPlaylist", {"id": playlist_id}, **creds)
    pl_obj = pl_data.get("playlist", {}) or {}
    if not _is_playlist_owned_by(pl_obj, creds["nd_user"]):
        raise RuntimeError(
            f"Playlist ownership guard blocked update of '{name}' (id={playlist_id}, owner={pl_obj.get('owner')!r})"
        )
    entries = pl_obj.get("entry", [])
    if isinstance(entries, dict):
        entries = [entries]
    old_ids = [str(e.get("id")) for e in entries if e.get("id")]

    # G01: Append new tracks first so the playlist is never emptied on partial failure or SIGKILL.
    old_len = len(old_ids)
    added_ids: list[str] = []
    try:
        for start in range(0, len(song_ids), batch_size):
            chunk = song_ids[start:start + batch_size]
            add_params: list[tuple[str, object]] = [("playlistId", playlist_id)]
            for sid in chunk:
                add_params.append(("songIdToAdd", sid))
            subsonic_req("updatePlaylist", add_params, **creds)
            added_ids.extend(chunk)

        if old_len > 0:
            remove_params: list[tuple[str, object]] = [("playlistId", playlist_id)]
            for idx in range(old_len):
                remove_params.append(("songIndexToRemove", idx))
            subsonic_req("updatePlaylist", remove_params, **creds)
    except Exception as sync_exc:
        log_msg(f"Playlist '{name}' update error ({sync_exc}); rolling back appended entries...", level="WARN", user=creds["nd_user"])
        try:
            cur_pl = subsonic_req("getPlaylist", {"id": playlist_id}, **creds)
            cur_entries = cur_pl.get("playlist", {}).get("entry", [])
            if isinstance(cur_entries, dict):
                cur_entries = [cur_entries]
            cur_ids = [str(e.get("id")) for e in cur_entries if e.get("id")]
            if cur_ids == old_ids:
                log_msg(f"Playlist '{name}' retained its exact previous tracks", level="WARN", user=creds["nd_user"])
            elif old_len > 0 and cur_ids[:old_len] == old_ids and len(cur_ids) > old_len:
                tail_params: list[tuple[str, object]] = [("playlistId", playlist_id)]
                for idx in range(old_len, len(cur_ids)):
                    tail_params.append(("songIndexToRemove", idx))
                subsonic_req("updatePlaylist", tail_params, **creds)
                log_msg(f"Rolled back {len(cur_ids) - old_len} appended tracks from '{name}'; original playlist preserved", level="WARN", user=creds["nd_user"])
            elif not cur_ids and old_ids:
                for start in range(0, len(old_ids), batch_size):
                    ap: list[tuple[str, object]] = [("playlistId", playlist_id)] + [("songIdToAdd", sid) for sid in old_ids[start:start + batch_size]]
                    subsonic_req("updatePlaylist", ap, **creds)
                log_msg(f"Restored previous {len(old_ids)} tracks to '{name}' after failure", level="WARN", user=creds["nd_user"])
            else:
                log_msg(
                    f"Playlist '{name}' left in uncertain/modified state ({len(cur_ids)} tracks); skipping overwrite to protect external changes",
                    level="ERROR",
                    user=creds["nd_user"],
                )
        except Exception as rec_exc:
            log_msg(f"Failed to verify/rollback playlist '{name}': {rec_exc}", level="ERROR", user=creds["nd_user"])
        raise sync_exc

    log_msg(tr("pl_updated", name=name, pid=playlist_id, count=len(song_ids)), user=creds["nd_user"])
    return playlist_id


def _scan_songs_search3(
    creds: dict,
    music_root: Path | None = None,
    discovery_dir: Path | None = None,
    *,
    filter_discovery_only: bool = False,
) -> tuple[list[dict], list[dict], bool]:
    """Single deterministic paginated search3(query='') scan across the entire library.
    Returns (all_non_missing_songs, discovery_songs, incomplete_scan).
    """
    discovery_rel = ""
    incomplete_scan = False
    if discovery_dir is not None and music_root is not None and discovery_dir.exists():
        try:
            discovery_rel = discovery_dir.resolve().relative_to(music_root.resolve()).as_posix()
        except ValueError:
            if filter_discovery_only:
                return [], [], True
            incomplete_scan = True
    elif filter_discovery_only:
        return [], [], False

    all_songs: list[dict] = []
    disc_songs: list[dict] = []
    seen_all: set[str] = set()
    missing_skipped = 0
    page_size = 500
    max_safety_pages = 2000
    offset = 0
    prev_page_ids: set[str] = set()
    pages_read = 0

    while pages_read < max_safety_pages:
        try:
            res = subsonic_req(
                "search3",
                {"query": "", "songCount": page_size, "songOffset": offset, "artistCount": 0, "albumCount": 0},
                **creds,
            )
        except Exception as exc:
            log_msg(tr("dd_api_error", endpoint="search3", err=exc), level="WARN", user=creds["nd_user"])
            incomplete_scan = True
            break
        batch = res.get("searchResult3", {}).get("song", [])
        if isinstance(batch, dict):
            batch = [batch]
        if not batch:
            break
        page_ids = {str(s.get("id")) for s in batch if s.get("id")}
        if offset > 0 and page_ids and page_ids == prev_page_ids:
            if len(batch) >= page_size:
                incomplete_scan = True
                log_msg(
                    f"search3 repeated a full page at offset={offset}; marking scan incomplete",
                    level="WARN",
                    user=creds["nd_user"],
                )
            break
        prev_page_ids = page_ids
        for s in batch:
            sid = s.get("id")
            if not sid:
                continue
            sid_s = str(sid)
            if sid_s in seen_all:
                continue
            seen_all.add(sid_s)
            is_missing = bool(s.get("missing"))
            rec = _song_record(s)
            rel_path = rec["path"].lstrip("/")
            if discovery_rel and rel_path.startswith(discovery_rel + "/"):
                disc_songs.append(rec)
            if not filter_discovery_only:
                if is_missing:
                    missing_skipped += 1
                    continue
                all_songs.append(rec)
        if len(batch) < page_size:
            break
        offset += page_size
        pages_read += 1
    else:
        incomplete_scan = True

    if not filter_discovery_only:
        log_debug(
            f"Full library scan via search3(query=''): total={len(all_songs)}, discovery={len(disc_songs)}, "
            f"missing_skipped={missing_skipped}, pages={pages_read}, incomplete={incomplete_scan}",
            user=creds["nd_user"],
        )
    return all_songs, disc_songs, incomplete_scan


def get_random_local_songs(creds: dict, count: int = 6500) -> list[dict]:
    """Fallback random song loader (kept for backwards compatibility & non-Navidrome servers)."""
    songs, seen_ids, stale_rounds = [], set(), 0
    while len(songs) < count and stale_rounds < 5:
        res = subsonic_req("getRandomSongs", {"size": min(500, count - len(songs))}, **creds)
        items = res.get("randomSongs", {}).get("song", [])
        if isinstance(items, dict):
            items = [items]
        if not items:
            break
        added = 0
        for s in items:
            if bool(s.get("missing")):
                continue
            sid = s.get("id")
            if sid and str(sid) not in seen_ids:
                seen_ids.add(str(sid))
                songs.append(_song_record(s))
                added += 1
        stale_rounds = stale_rounds + 1 if added == 0 else 0
    return songs


def get_all_local_songs(
    creds: dict,
    music_root: Path | None = None,
    discovery_dir: Path | None = None,
) -> list[dict]:
    """Loads 100% of non-missing local songs using deterministic search3(query='') pagination."""
    all_songs, _, incomplete = _scan_songs_search3(creds, music_root, discovery_dir, filter_discovery_only=False)
    if all_songs:
        return all_songs
    if incomplete:
        raise RuntimeError("search3 full library scan failed")
    # Fallback strictly if a third-party Subsonic server returns empty for query=''
    fallback = get_random_local_songs(creds, count=6500)
    if fallback:
        log_msg("search3(query='') returned empty; fell back to getRandomSongs", level="WARN", user=creds["nd_user"])
    return fallback


def get_all_discovery_songs(creds: dict, music_root: Path, discovery_dir: Path) -> tuple[list[dict], bool]:
    """Scans all songs inside discovery_dir in a single deterministic search3(query='') pass."""
    _, disc_songs, incomplete_scan = _scan_songs_search3(creds, music_root, discovery_dir, filter_discovery_only=True)
    return disc_songs, incomplete_scan


def trigger_admin_scan_if_allowed(is_admin: bool, creds: dict) -> None:
    wait_sec = env_int("SCAN_WAIT_SEC", 10)
    if is_admin:
        subsonic_req("startScan", **creds)
    elif env_bool("ALLOW_SYSTEM_STARTSCAN", True):
        sys_u, sys_t, sys_s = get_system_nd_creds()
        if not (sys_u and sys_t and sys_s):
            log_debug("Skipping startScan for non-admin user (system ND_TOKEN not configured)", user=creds["nd_user"])
            return
        try:
            subsonic_req("startScan", nd_user=sys_u, nd_token=sys_t, nd_salt=sys_s)
        except Exception as exc:
            log_msg(f"System startScan failed: {exc}", level="WARN", user=creds["nd_user"])
            return
    else:
        log_debug("Skipping startScan for non-admin user (ALLOW_SYSTEM_STARTSCAN=0)", user=creds["nd_user"])
        return
    if wait_sec > 0:
        time.sleep(wait_sec)


def process_discovery_feedback(
    username: str,
    is_admin: bool,
    creds: dict,
    storage: dict,
    active_ids: set[str],
    dry_run: bool,
    *,
    user_id: str = "",
    all_songs_out: list[dict] | None = None,
    changed_out: list[bool] | None = None,
) -> tuple[set[str], dict[str, str], bool]:
    """
    Processes starred/expired tracks and returns:
      (confirmed_unstarred_paths, song_id_to_path, incomplete_scan)
    """
    discovery_dir = Path(storage["discovery_dir"])
    various_dir = Path(storage["various_dir"])
    music_root = Path(storage["music_root"])
    retention_days = env_int("RETENTION_DAYS", 30)
    retention_sec = retention_days * 86400
    now = time.time()
    confirmed_unstarred: set[str] = set()
    song_id_to_path: dict[str, str] = {}

    if not discovery_dir.exists():
        return confirmed_unstarred, song_id_to_path, False

    if all_songs_out is not None:
        all_scanned, songs, incomplete_scan = _scan_songs_search3(creds, music_root, discovery_dir, filter_discovery_only=False)
        if not incomplete_scan and all_scanned:
            all_songs_out.extend(all_scanned)
    else:
        songs, incomplete_scan = get_all_discovery_songs(creds, music_root, discovery_dir)
    if incomplete_scan:
        log_msg(tr("incomplete_scan_warn"), level="WARN", user=username)

    eff_uid_f = user_id or username
    managed_created_at = {
        str(row["file_path"]): float(row.get("created_at") or 0.0)
        for row in list_managed_files_fifo(eff_uid_f)
    }
    changed = False
    for song in songs:
        full_path = music_root / song["path"]
        mpath = normalize_managed_path(full_path)
        song_id_to_path[song["id"]] = mpath
        if not song.get("starred"):
            confirmed_unstarred.add(mpath)
        if song["id"] in active_ids:
            continue
        if song.get("starred"):
            if not dry_run and safe_handle_managed_file(eff_uid_f, full_path, discovery_dir, various_dir, action="move"):
                changed = True
            continue
        if not incomplete_scan and retention_days > 0 and (full_path.exists() or full_path.is_symlink()):
            age_ts = managed_created_at.get(mpath) or full_path.lstat().st_ctime
            if (now - age_ts) >= retention_sec:
                log_msg(tr("del_old", days=retention_days, name=full_path.name), user=username)
                if not dry_run and safe_handle_managed_file(eff_uid_f, full_path, discovery_dir, various_dir, action="delete"):
                    changed = True

    if not dry_run:
        for root, dirs, files in os.walk(discovery_dir, topdown=False):
            rp = Path(root)
            if rp != discovery_dir and not dirs and not files:
                with contextlib.suppress(OSError):
                    rp.rmdir()

    if changed and not dry_run:
        if changed_out is not None:
            changed_out.append(True)
        run_nextcloud_scan_for_user(
            storage,
            [storage.get("nc_path_discovery", ""), storage.get("nc_path_various", "")],
            username=username,
        )
        trigger_admin_scan_if_allowed(is_admin, creds)
    return confirmed_unstarred, song_id_to_path, incomplete_scan


def get_recommendations_listenbrainz(username: str, lb_user: str, lb_token: str, limit: int = 150) -> list[dict]:
    if not lb_user:
        log_msg(tr("lb_no_user"), user=username)
        return []
    url = f"https://api.listenbrainz.org/1/cf/recommendation/user/{quote(lb_user, safe='')}/recording?count={limit}"
    ua = env_str("MB_USER_AGENT", "DailyDiscoveryYadal/1.0 (https://example.com; admin@example.com)")
    headers = {"User-Agent": ua, "Accept": "application/json"}
    if lb_token:
        headers["Authorization"] = f"Token {lb_token}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=20) as resp:
            status = getattr(resp, "status", None) or resp.getcode()
            ctype = (resp.headers.get("Content-Type") or "").lower()
            raw = resp.read().decode("utf-8", errors="replace").strip()
        if status == 204 or not raw:
            log_msg(tr("lb_empty", status=status, user=lb_user), user=username)
            return []
        if "json" not in ctype or raw.lstrip().startswith("<"):
            log_msg(tr("lb_non_json", ctype=ctype or "unknown"), user=username)
            return []
        mbids = [
            str(i["recording_mbid"]).strip()
            for i in json.loads(raw).get("payload", {}).get("mbids", [])
            if i.get("recording_mbid")
        ][:limit]
        if not mbids:
            return []
        cached_map = get_mb_cache_bulk(mbids)
        log_msg(tr("lb_mbids", total=len(mbids), cached=len(cached_map)), user=username)
        return [cached_map[m] for m in mbids if m in cached_map]
    except Exception as exc:
        log_msg(tr("lb_err", err=exc), level="WARN", user=username)
        return []


def _artists_match_strict(target_artist: str, cand_artist: str) -> bool:
    ta = normalize_artist(target_artist)
    ca = normalize_artist(cand_artist)
    if not ta or not ca:
        return False
    if ta == ca:
        return True
    t_parts = split_artists(target_artist)
    c_parts = split_artists(cand_artist)
    return bool(t_parts and c_parts and (t_parts & c_parts))


def _search_navidrome_track(artist: str, title: str, creds: dict, cache: dict[str, str | None]) -> tuple[str | None, bool]:
    """
    Targeted Navidrome search3 lookup for a specific artist+title.
    Returns (song_id_or_None, api_error_occurred).
    """
    target_norm = normalize_track(artist, title)
    tt = normalize_title(title)
    if not target_norm or not tt or not normalize_artist(artist):
        return None, False
    if target_norm in cache:
        return cache[target_norm], False

    for query in (f"{artist} {title}".strip(), title.strip()):
        if not query:
            continue
        try:
            res = subsonic_req(
                "search3",
                {"query": query, "songCount": 25, "songOffset": 0, "artistCount": 0, "albumCount": 0},
                **creds,
            )
        except Exception as exc:
            log_debug(f"Navidrome search3 failed for weekly track '{artist} - {title}': {exc}", user=creds["nd_user"])
            return None, True

        batch = res.get("searchResult3", {}).get("song", [])
        if isinstance(batch, dict):
            batch = [batch]
        for s in batch:
            rec = _song_record(s)
            if not rec["artist_norm"] or not rec["title_norm"]:
                continue
            if rec["norm"] == target_norm:
                cache[target_norm] = rec["id"]
                return rec["id"], False
            if rec["title_norm"] == tt and _artists_match_strict(artist, rec["artist"]):
                cache[target_norm] = rec["id"]
                return rec["id"], False

    cache[target_norm] = None
    return None, False


def _extract_lb_track_mbid(trk: dict) -> str:
    raw_id = trk.get("identifier")
    candidates = raw_id if isinstance(raw_id, list) else [raw_id]
    for cand in candidates:
        s = str(cand or "").strip().rstrip("/")
        if not s:
            continue
        tail = s.split("/")[-1].strip()
        if _UUID_RE.fullmatch(tail):
            return tail
    return ""


def sync_listenbrainz_weekly(
    username: str,
    lb_user: str,
    lb_token: str,
    creds: dict,
    existing_map: dict[str, str],
    local_pool: list[dict],
    active_ids: set[str],
    dry_run: bool,
    *,
    owned_by_id: dict[str, dict] | None = None,
    storage: dict | None = None,
    user_obj: dict | None = None,
    blacklist: set[str] | None = None,
    dl_counter: dict[str, int] | None = None,
    run_deadline: float | None = None,
    no_download: bool = False,
    job_id: str = "",
    status_out: dict | None = None,
) -> int:
    if not lb_user:
        log_msg(tr("lb_no_user"), level="WARN", user=username)
        return 0
    ua = env_str("MB_USER_AGENT", "DailyDiscoveryYadal/1.0 (https://example.com; admin@example.com)")
    headers = {"User-Agent": ua, "Accept": "application/json"}
    if lb_token:
        headers["Authorization"] = f"Token {lb_token}"
    url = f"https://api.listenbrainz.org/1/user/{quote(lb_user, safe='')}/playlists/createdfor?count=25"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
    except Exception as exc:
        log_msg(f"ListenBrainz createdfor fetch failed: {exc}", level="WARN", user=username)
        return 0

    latest_by_slot: dict[str, dict] = {}
    seen_titles: list[str] = []
    for item in data.get("playlists") or []:
        pl = item.get("playlist") or {}
        raw_title = (pl.get("title") or "").strip()
        if raw_title:
            seen_titles.append(raw_title)
        low = raw_title.lower()
        if "weekly exploration" in low:
            slot_name = "LB Weekly Exploration"
        elif "weekly jams" in low:
            slot_name = "LB Weekly Jams"
        else:
            continue
        prev = latest_by_slot.get(slot_name)
        if not prev or str(pl.get("date") or "") > str(prev.get("date") or ""):
            latest_by_slot[slot_name] = pl

    if not latest_by_slot:
        titles_preview = ", ".join(seen_titles[:5]) if seen_titles else "none"
        log_msg(
            f"ListenBrainz has not generated Weekly Exploration / Weekly Jams for '{lb_user}' yet (createdfor titles: {titles_preview})",
            level="WARN",
            user=username,
        )
        return 0

    local_by_norm = {s["norm"]: s["id"] for s in local_pool if s["norm"]}
    search_cache: dict[str, str | None] = {}

    st = storage or {}
    u_row = user_obj or {}
    eff_uid_w0 = str(u_row.get("user_id") or username)
    dirs_ok = bool(st.get("dirs_confirmed") and st.get("discovery_dir"))
    discovery_dir = Path(st["discovery_dir"]) if dirs_ok else Path()
    music_root = Path(st["music_root"]) if st.get("music_root") else Path()
    nc_enabled = bool(st.get("nextcloud_enabled"))
    allow_dl = bool(u_row.get("weekly_download_missing", 1)) and not no_download and dirs_ok
    priority_list = u_row.get("provider_priority") if u_row.get("provider_priority") is not None else ["yadal", "yamdl", "gamdl"]
    if not priority_list:
        allow_dl = False
    bl = blacklist if blacklist is not None else get_blacklist(eff_uid_w0)
    before_bl = set(bl)
    dlc = dl_counter if dl_counter is not None else {"count": 0, "consecutive_failures": 0}
    deadline = run_deadline if run_deadline is not None else (time.monotonic() + max(60, env_int("MAX_RUN_MINUTES", 45) * 60))
    max_dl = env_int("MAX_DOWNLOADS_PER_RUN", 20)
    max_fails = env_int("YADAL_MAX_FAILURES", 3)

    quota_val_w = u_row.get("quota_gb")
    quota_limit_w = int(max(0.0, float(quota_val_w)) * (1024 ** 3)) if (quota_val_w is not None and float(quota_val_w) > 0) else 0
    used_bytes_w = (
        get_managed_discovery_usage_bytes(eff_uid_w0, discovery_dir)
        if (quota_limit_w > 0 and not dry_run and dirs_ok and discovery_dir.exists())
        else 0
    )
    owned_map = owned_by_id if owned_by_id is not None else get_owned_playlists_by_id(creds)
    updated_slots = 0
    total_api_errors = 0
    slot_items = list(latest_by_slot.items())
    for s_idx, (slot_name, pl) in enumerate(slot_items):
        if job_id:
            _report_progress(job_id, 25.0 + (s_idx / max(1, len(slot_items))) * 60.0, "weekly", f"{slot_name}")
        bound_id = resolve_managed_playlist_id(username, slot_name, owned_map, creds, create_if_missing=False)
        if is_playlist_currently_playing(bound_id, active_ids, creds):
            log_msg(tr("pl_busy", name=slot_name), user=username)
            continue

        tracks = pl.get("track") or []
        if not tracks:
            ident = (pl.get("identifier") or "").rstrip("/")
            pl_mbid = ident.split("/")[-1].strip() if ident else ""
            if pl_mbid and _UUID_RE.fullmatch(pl_mbid):
                try:
                    pl_url = f"https://api.listenbrainz.org/1/playlist/{quote(pl_mbid, safe='')}"
                    with urllib.request.urlopen(urllib.request.Request(pl_url, headers=headers), timeout=20) as r:
                        full_pl = json.loads(r.read().decode("utf-8", errors="replace")).get("playlist") or {}
                        tracks = full_pl.get("track") or []
                except Exception as exc:
                    log_debug(f"ListenBrainz playlist {pl_mbid} fetch failed: {exc}", user=username)

        if not tracks:
            continue

        # Optional ISRC enrichment from existing mb_cache (no blocking prefetch needed)
        mbid_map: dict[str, str] = {}
        for trk in tracks:
            m = _extract_lb_track_mbid(trk)
            if m:
                mbid_map[m] = m
        cached_mb = get_mb_cache_bulk(list(mbid_map.keys())) if mbid_map else {}

        ordered_items: list[tuple[str, str]] = []  # ("sid", sid) or ("norm", norm_key)
        seen_norms: set[str] = set()
        downloaded_any = False
        api_errors = 0
        dl_halted = not allow_dl

        for trk in tracks:
            artist = (trk.get("creator") or "").strip()
            t_title = (trk.get("title") or "").strip()
            if not artist or not t_title:
                continue
            norm_key = normalize_track(artist, t_title)
            if not norm_key or norm_key in seen_norms:
                continue
            seen_norms.add(norm_key)

            sid = local_by_norm.get(norm_key)
            if not sid:
                sid, had_api_err = _search_navidrome_track(artist, t_title, creds, search_cache)
                if had_api_err:
                    api_errors += 1
            if sid:
                ordered_items.append(("sid", sid))
                continue

            if dl_halted or norm_key in bl:
                continue
            if time.monotonic() >= deadline:
                log_msg(tr("budget"), user=username)
                dl_halted = True
                continue
            if dlc["count"] >= max_dl:
                log_msg(tr("cap_reached", cap=max_dl), user=username)
                dl_halted = True
                continue
            if dlc["consecutive_failures"] >= max_fails:
                log_msg(tr("breaker", fails=dlc["consecutive_failures"]), user=username)
                dl_halted = True
                continue

            dedup_key = f"{normalize_artist(artist)} {normalize_dedup_text(t_title)}".strip() or norm_key
            linked = find_and_link_from_global_index(
                eff_uid_w0,
                dedup_key,
                discovery_dir,
                nextcloud_enabled=nc_enabled,
                dry_run=dry_run,
                music_root=music_root,
            )
            if linked is not None:
                downloaded_any = True
                ordered_items.append(("norm", norm_key))
                continue

            u_loop_w = get_user(eff_uid_w0)
            if not u_loop_w or not u_loop_w.get("service_active") or not is_user_background_allowed(u_loop_w):
                log_msg("Stopping weekly downloads: service paused or SSO/background access disabled", level="WARN", user=username)
                dl_halted = True
                continue
            if quota_limit_w > 0 and not dry_run and used_bytes_w >= quota_limit_w:
                log_msg(f"[QUOTA] Discovery quota reached ({float(quota_val_w):.2f} GB); stopping weekly downloads", level="WARN", user=username)
                dl_halted = True
                continue

            mbid = _extract_lb_track_mbid(trk)
            raw_isrcs = (cached_mb.get(mbid) or {}).get("isrcs") or []
            valid_isrcs = [str(c).strip().upper() for c in raw_isrcs if _ISRC_RE.fullmatch(str(c).strip().upper())]
            q = TrackQuery(artist=artist, title=t_title, isrcs=valid_isrcs, norm=norm_key)
            res = download_with_fallback(q, discovery_dir, eff_uid_w0, priority_list, dry_run=dry_run)
            if res.ok:
                if not dry_run:
                    for fp in res.downloaded_files:
                        register_managed_file(eff_uid_w0, fp, norm_key, res.provider)
                        with contextlib.suppress(OSError):
                            used_bytes_w += int(Path(fp).stat().st_size)
                downloaded_any = True
                ordered_items.append(("norm", norm_key))
                dlc["consecutive_failures"] = 0
                dlc["count"] += 1
                batch_sz = env_int("YADAL_BATCH_SIZE", 6)
                if batch_sz > 0 and dlc["count"] % batch_sz == 0:
                    log_msg(tr("batch_pause"), user=username)
                    sleep_jitter(env_float("YADAL_BATCH_PAUSE_MIN_SEC", 60.0), env_float("YADAL_BATCH_PAUSE_MAX_SEC", 79.0))
                else:
                    sleep_jitter(env_float("YADAL_DELAY_MIN_SEC", 5.0), env_float("YADAL_DELAY_MAX_SEC", 20.0))
            elif res.failed:
                dlc["consecutive_failures"] += 1
                sleep_jitter(env_float("YADAL_DELAY_MIN_SEC", 5.0), env_float("YADAL_DELAY_MAX_SEC", 20.0))
            elif res.not_found and res.reason != "policy_rejected" and not dry_run:
                bl.add(norm_key)

        if downloaded_any and not dry_run:
            run_nextcloud_scan_for_user(st, [st.get("nc_path_discovery", "")], username=username)
            trigger_admin_scan_if_allowed(bool(u_row.get("is_admin")), creds)
            disc_songs, _ = get_all_discovery_songs(creds, music_root, discovery_dir)
            refreshed_disc = {s["norm"]: s["id"] for s in disc_songs if s["norm"] and s["id"]}
        else:
            refreshed_disc = {}

        song_ids: list[str] = []
        for kind, val in ordered_items:
            resolved_sid = val if kind == "sid" else refreshed_disc.get(val)
            if resolved_sid and resolved_sid not in song_ids:
                song_ids.append(resolved_sid)

        if api_errors > 0:
            total_api_errors += api_errors
            if status_out is not None:
                status_out["partial_error"] = True
                status_out["api_errors"] = total_api_errors
            log_msg(tr("weekly_api_partial", name=slot_name, errors=api_errors), level="WARN", user=username)
            continue
        if not song_ids:
            log_msg(tr("weekly_none_local", name=slot_name, total=len(tracks)), user=username)
            continue

        if not dry_run:
            active_now, _, _ = get_currently_playing_songs(creds, env_int("NOW_PLAYING_MAX_MINUTES", 15))
            if active_now is None:
                log_msg(tr("dd_api_error", endpoint="getNowPlaying", err="skipping weekly sync"), level="WARN", user=username)
                continue
            if is_playlist_currently_playing(bound_id, active_now, creds):
                log_msg(tr("pl_busy", name=slot_name), user=username)
                continue
            u_chk_w = get_user(eff_uid_w0)
            if not u_chk_w or not u_chk_w.get("service_active") or not is_user_background_allowed(u_chk_w):
                log_msg(f"Aborting weekly playlist update '{slot_name}': SSO/background access revoked", level="WARN", user=username)
                continue
            target_pid = resolve_managed_playlist_id(username, slot_name, owned_map, creds, create_if_missing=True)
            pid = sync_playlist(slot_name, song_ids, existing_map, creds, playlist_id=target_pid)
            if pid:
                existing_map[slot_name] = pid
                upsert_playlist_state(eff_uid_w0, slot_name, pid, len(song_ids))
                updated_slots += 1
                log_msg(tr("weekly_updated", name=slot_name, pid=pid, count=len(song_ids)), user=username)
        else:
            updated_slots += 1

    new_bl = bl - before_bl
    if new_bl and not dry_run:
        add_blacklist(eff_uid_w0, new_bl)
    return updated_slots


def sleep_jitter(min_sec: float, max_sec: float) -> None:
    if max(min_sec, max_sec) > 0:
        time.sleep(random.uniform(min_sec, max(min_sec, max_sec)))


def _load_other_slots_tracks(
    username: str,
    target_slot: str,
    owned_by_id: dict[str, dict],
    creds: dict,
    in_run_slot_songs: dict[str, tuple[set[str], set[str]]],
) -> tuple[set[str], dict[str, int]]:
    """Collects song IDs and per-slot occurrence counts across all PLAYLIST_SLOTS other than target_slot."""
    other_ids: set[str] = set()
    other_norm_counts: dict[str, int] = {}
    for slot in PLAYLIST_SLOTS:
        if slot == target_slot:
            continue
        if slot in in_run_slot_songs:
            s_ids, s_norms = in_run_slot_songs[slot]
            other_ids.update(s_ids)
            for n in s_norms:
                if n:
                    other_norm_counts[n] = other_norm_counts.get(n, 0) + 1
            continue
        bound_id = resolve_managed_playlist_id(username, slot, owned_by_id, creds, create_if_missing=False)
        if not bound_id:
            continue
        try:
            pl_data = subsonic_req("getPlaylist", {"id": bound_id}, **creds)
        except Exception as exc:
            log_msg(f"[UNIQUENESS] Failed to read other playlist '{slot}' ({bound_id}): {exc}", level="WARN", user=username)
            continue
        entries = (pl_data.get("playlist") or {}).get("entry") or []
        if isinstance(entries, dict):
            entries = [entries]
        slot_norms: set[str] = set()
        for e in entries:
            sid = e.get("id")
            if sid:
                other_ids.add(str(sid))
            n = normalize_track(e.get("artist") or "", e.get("title") or "")
            if n:
                slot_norms.add(n)
        for n in slot_norms:
            other_norm_counts[n] = other_norm_counts.get(n, 0) + 1
    return other_ids, other_norm_counts


def build_playlist_tracks(
    username: str,
    user_obj: dict,
    storage: dict,
    creds: dict,
    local_pool: list[dict],
    recs: list[dict],
    shared_picked_norms: set[str],
    shared_artist_counts: dict[str, int],
    run_deadline: float,
    blacklist: set[str],
    dl_counter: dict[str, int],
    *,
    dry_run: bool,
    no_download: bool = False,
    enhance_uniqueness: bool = False,
    other_song_ids: set[str] | None = None,
    other_norm_counts: dict[str, int] | None = None,
    built_norms_out: set[str] | None = None,
    slot_label: str = "",
) -> tuple[list[str], bool]:
    pl_resolved = resolve_effective_playlist_params(user_obj)
    pl_eff = pl_resolved["effective"]
    pl_limits = pl_resolved["limits"]
    total = pl_eff["total_tracks"]
    local_target = pl_eff["local_count"]
    rec_target = pl_eff["rec_count"]
    max_per_artist = pl_eff["max_per_artist"]
    unique_rec_target = (rec_target + 1) // 2 if enhance_uniqueness else 0
    o_ids = other_song_ids or set()
    o_counts = other_norm_counts or {}

    def _overlap_cnt(sid: str, norm_k: str) -> int:
        c = o_counts.get(norm_k, 0) if norm_k else 0
        if c > 0:
            return c
        return 1 if (sid and sid in o_ids) else 0

    discovery_dir = Path(storage.get("discovery_dir") or "")
    music_root = Path(storage.get("music_root") or "")
    nc_enabled = bool(storage.get("nextcloud_enabled"))
    downloads_halted = bool(no_download)
    priority_list = user_obj.get("provider_priority") if user_obj.get("provider_priority") is not None else ["yadal", "yamdl", "gamdl"]
    if not priority_list and not downloads_halted:
        downloads_halted = True
        log_msg("All download providers are disabled in profile; assembling from local library only", user=username)

    # When enhance_uniqueness is ON, cross-slot uniqueness is driven by o_ids/o_counts
    # and max_per_artist is enforced cleanly per playlist.
    confirmed_norms = set() if enhance_uniqueness else set(shared_picked_norms)
    confirmed_artists = {} if enhance_uniqueness else dict(shared_artist_counts)
    pending_norms: set[str] = set()
    pending_artists: dict[str, int] = {}

    def _artist_total(a: str) -> int:
        return confirmed_artists.get(a, 0) + pending_artists.get(a, 0)

    def _can_take(a: str) -> bool:
        return not a or max_per_artist <= 0 or _artist_total(a) < max_per_artist

    def _seen_norm(n: str) -> bool:
        return n in confirmed_norms or n in pending_norms

    def _commit(n: str, a: str) -> None:
        if n:
            confirmed_norms.add(n)
        if a:
            confirmed_artists[a] = confirmed_artists.get(a, 0) + 1

    def _reserve(n: str, a: str) -> None:
        if n:
            pending_norms.add(n)
        if a:
            pending_artists[a] = pending_artists.get(a, 0) + 1

    id_meta: dict[str, tuple[str, str]] = {}
    quota_val_b = user_obj.get("quota_gb")
    quota_limit_b = int(max(0.0, float(quota_val_b)) * (1024 ** 3)) if (quota_val_b is not None and float(quota_val_b) > 0) else 0
    eff_uid_b = str(user_obj.get("user_id") or username)
    used_bytes_b = (
        get_managed_discovery_usage_bytes(eff_uid_b, discovery_dir)
        if (quota_limit_b > 0 and not dry_run and discovery_dir.exists())
        else 0
    )
    existing_ids: list[str] = []
    shuffled_local = list(local_pool)
    random.shuffle(shuffled_local)
    ordered_local = (
        sorted(shuffled_local, key=lambda s: _overlap_cnt(s["id"], s["norm"]))
        if enhance_uniqueness
        else shuffled_local
    )
    local_unique_picked = 0
    for s in ordered_local:
        if len(existing_ids) >= local_target:
            break
        if _seen_norm(s["norm"]) or not _can_take(s["artist_norm"]):
            continue
        _commit(s["norm"], s["artist_norm"])
        existing_ids.append(s["id"])
        id_meta[s["id"]] = (s["norm"], s["artist_norm"])
        if enhance_uniqueness and _overlap_cnt(s["id"], s["norm"]) == 0:
            local_unique_picked += 1
    if enhance_uniqueness and local_target > 0 and local_unique_picked < min(local_target, len(existing_ids)):
        log_msg(
            f"[UNIQUENESS] {slot_label or 'playlist'}: unique local pool exhausted "
            f"({local_unique_picked}/{len(existing_ids)}); filled remainder from least-used tracks",
            level="WARN",
            user=username,
        )

    new_ids: list[str] = []
    downloaded_recs: list[dict] = []
    # Separate exact version key (dedup_norm) from diversity key (norm)
    local_by_exact = {s["dedup_norm"]: s["id"] for s in local_pool if s.get("dedup_norm")}
    local_by_norm = {s["norm"]: s["id"] for s in local_pool if s["norm"]}
    shuffled_recs = list(recs)
    random.shuffle(shuffled_recs)
    if enhance_uniqueness and rec_target > 0:
        uniq_recs: list[dict] = []
        ov_recs: list[dict] = []
        for r_item in shuffled_recs:
            rn = normalize_track(r_item["artist"], r_item["title"])
            ra = normalize_artist(r_item["artist"])
            r_dk = f"{ra} {normalize_dedup_text(r_item['title'])}".strip() or rn
            r_sid = local_by_exact.get(r_dk) or local_by_norm.get(rn) or ""
            if _overlap_cnt(r_sid, rn) == 0:
                uniq_recs.append(r_item)
            else:
                ov_recs.append(r_item)
        ov_recs.sort(key=lambda r_item: o_counts.get(normalize_track(r_item["artist"], r_item["title"]), 0))
        rec_candidates = uniq_recs + ov_recs
    else:
        rec_candidates = shuffled_recs
    max_dl = env_int("MAX_DOWNLOADS_PER_RUN", 20)
    max_fails = env_int("YADAL_MAX_FAILURES", 3)
    halt_logged = False

    for rec in (rec_candidates if rec_target > 0 else []):
        if len(new_ids) + len(downloaded_recs) >= rec_target:
            break
        if time.monotonic() >= run_deadline:
            log_msg(tr("budget"), user=username)
            break

        norm = normalize_track(rec["artist"], rec["title"])
        a_norm = normalize_artist(rec["artist"])
        dedup_key = f"{a_norm} {normalize_dedup_text(rec['title'])}".strip() or norm
        if not norm or _seen_norm(norm):
            continue

        matched_sid = local_by_exact.get(dedup_key) or local_by_norm.get(norm)
        if matched_sid:
            if _can_take(a_norm):
                _commit(norm, a_norm)
                new_ids.append(matched_sid)
                id_meta[matched_sid] = (norm, a_norm)
            continue

        if downloads_halted or norm in blacklist or not _can_take(a_norm):
            continue

        if dl_counter["count"] >= max_dl:
            downloads_halted = True
            if not halt_logged:
                log_msg(tr("cap_reached", cap=max_dl), user=username)
                halt_logged = True
            continue
        if dl_counter["consecutive_failures"] >= max_fails:
            downloads_halted = True
            if not halt_logged:
                log_msg(tr("breaker", fails=dl_counter["consecutive_failures"]), user=username)
                halt_logged = True
            continue
        u_loop_b = get_user(eff_uid_b)
        if not u_loop_b or not u_loop_b.get("service_active") or not is_user_background_allowed(u_loop_b):
            log_msg("Stopping discovery downloads: service paused or SSO/background access disabled", level="WARN", user=username)
            downloads_halted = True
            continue
        if quota_limit_b > 0 and not dry_run and discovery_dir.exists() and used_bytes_b >= quota_limit_b:
            downloads_halted = True
            if not halt_logged:
                log_msg(f"[QUOTA] Discovery quota reached ({float(quota_val_b):.2f} GB); checking remaining recommendations locally", level="WARN", user=username)
                halt_logged = True
            continue

        linked = find_and_link_from_global_index(
            eff_uid_b,
            dedup_key,
            discovery_dir,
            nextcloud_enabled=nc_enabled,
            dry_run=dry_run,
            music_root=music_root,
        )
        if linked is not None:
            _reserve(norm, a_norm)
            downloaded_recs.append({"norm": norm, "dedup_key": dedup_key, "artist_norm": a_norm})
            continue

        valid_isrcs = [str(c).strip().upper() for c in (rec.get("isrcs") or []) if _ISRC_RE.fullmatch(str(c).strip().upper())]
        q = TrackQuery(artist=rec["artist"], title=rec["title"], isrcs=valid_isrcs, norm=norm)
        res = download_with_fallback(q, discovery_dir, eff_uid_b, priority_list, dry_run=dry_run)
        if res.ok:
            if not dry_run:
                for fp in res.downloaded_files:
                    register_managed_file(eff_uid_b, fp, norm, res.provider)
                    with contextlib.suppress(OSError):
                        used_bytes_b += int(Path(fp).stat().st_size)
            _reserve(norm, a_norm)
            downloaded_recs.append({"norm": norm, "dedup_key": dedup_key, "artist_norm": a_norm})
            dl_counter["consecutive_failures"] = 0
            dl_counter["count"] += 1
            batch_sz = env_int("YADAL_BATCH_SIZE", 6)
            if batch_sz > 0 and dl_counter["count"] % batch_sz == 0:
                log_msg(tr("batch_pause"), user=username)
                sleep_jitter(env_float("YADAL_BATCH_PAUSE_MIN_SEC", 60.0), env_float("YADAL_BATCH_PAUSE_MAX_SEC", 79.0))
            else:
                sleep_jitter(env_float("YADAL_DELAY_MIN_SEC", 5.0), env_float("YADAL_DELAY_MAX_SEC", 20.0))
        elif res.failed:
            dl_counter["consecutive_failures"] += 1
            sleep_jitter(env_float("YADAL_DELAY_MIN_SEC", 5.0), env_float("YADAL_DELAY_MAX_SEC", 20.0))
        elif res.not_found and res.reason != "policy_rejected" and not dry_run:
            blacklist.add(norm)

    downloaded_any = bool(downloaded_recs)
    if downloaded_any and not dry_run:
        run_nextcloud_scan_for_user(storage, [storage.get("nc_path_discovery", "")], username=username)
        trigger_admin_scan_if_allowed(bool(user_obj.get("is_admin")), creds)
        disc_songs, _ = get_all_discovery_songs(creds, music_root, discovery_dir)
        refreshed_exact = {s["dedup_norm"]: s["id"] for s in disc_songs if s.get("dedup_norm") and s["id"]}
        refreshed_norm = {s["norm"]: s["id"] for s in disc_songs if s["norm"] and s["id"]}
        for drec in downloaded_recs:
            if len(new_ids) >= rec_target:
                break
            sid = refreshed_exact.get(drec["dedup_key"]) or refreshed_norm.get(drec["norm"])
            if sid and sid not in new_ids and sid not in existing_ids:
                new_ids.append(sid)
                id_meta[sid] = (drec["norm"], drec["artist_norm"])
                _commit(drec["norm"], drec["artist_norm"])
            else:
                log_debug(f"Downloaded/linked track pending Navidrome indexing (not committing artist slot): {drec['norm']}", user=username)

    if len(existing_ids) + len(new_ids) < total:
        needed = total - (len(existing_ids) + len(new_ids))
        added_extra = 0
        for s in ordered_local:
            if added_extra >= needed:
                break
            if s["norm"] in confirmed_norms or not (not s["artist_norm"] or max_per_artist <= 0 or confirmed_artists.get(s["artist_norm"], 0) < max_per_artist):
                continue
            _commit(s["norm"], s["artist_norm"])
            existing_ids.append(s["id"])
            id_meta[s["id"]] = (s["norm"], s["artist_norm"])
            added_extra += 1
        if added_extra > 0:
            log_msg(tr("extra_local", added=added_extra, cur=len(existing_ids) + len(new_ids), total=total), user=username)

    # G03 / #11: Enforce recommendation share ceiling EVEN when existing_ids is empty (0 local -> 0 recs if max_rec_pct < 100)
    max_rec_pct = int(pl_limits.get("max_rec_pct", 100))
    if max_rec_pct < 100 and new_ids:
        max_recs_final = (len(existing_ids) * max_rec_pct) // (100 - max_rec_pct)
        if len(new_ids) > max_recs_final:
            log_msg(f"Trimming recommendations {len(new_ids)} -> {max_recs_final} to respect max_rec_pct={max_rec_pct}%", level="WARN", user=username)
            new_ids = new_ids[:max_recs_final]

    if enhance_uniqueness:
        loc_u = sum(1 for sid in existing_ids if _overlap_cnt(sid, (id_meta.get(sid) or ("", ""))[0]) == 0)
        rec_u = sum(1 for sid in new_ids if _overlap_cnt(sid, (id_meta.get(sid) or ("", ""))[0]) == 0)
        rec_ov = len(new_ids) - rec_u
        log_msg(
            f"[UNIQUENESS] {slot_label or 'playlist'}: local_unique={loc_u}/{len(existing_ids)}, "
            f"rec_unique={rec_u}/{len(new_ids)} (target>={unique_rec_target}), rec_overlap={rec_ov}",
            user=username,
        )

    # Commit ONLY final surviving song_ids into shared_* / built_norms_out.
    for final_sid in existing_ids + new_ids:
        meta_pair = id_meta.get(final_sid)
        if not meta_pair:
            continue
        f_norm, f_artist = meta_pair
        if built_norms_out is not None and f_norm:
            built_norms_out.add(f_norm)
        if not enhance_uniqueness:
            if f_norm:
                shared_picked_norms.add(f_norm)
            if f_artist:
                shared_artist_counts[f_artist] = shared_artist_counts.get(f_artist, 0) + 1
    combined_ids = existing_ids + new_ids
    random.shuffle(combined_ids)
    return combined_ids, downloaded_any


def choose_targets_for_update(
    username: str,
    existing_map: dict[str, str],
    active_ids: set[str],
    creds: dict,
    force_init: bool = False,
    *,
    owned_by_id: dict[str, dict] | None = None,
) -> list[str]:
    pl_state = get_playlist_state(username)
    owned_map = owned_by_id if owned_by_id is not None else get_owned_playlists_by_id(creds)

    def _bound_id(slot: str) -> str | None:
        sid = str((pl_state.get(slot) or {}).get("playlist_id") or "").strip()
        return sid if (sid and sid in owned_map) else None

    if force_init or any(_bound_id(name) is None for name in PLAYLIST_SLOTS):
        log_msg(tr("init_all"), user=username)
        targets = []
        for cand in PLAYLIST_SLOTS:
            if is_playlist_currently_playing(_bound_id(cand), active_ids, creds):
                log_msg(tr("pl_busy", name=cand), user=username)
                continue
            targets.append(cand)
        if not targets:
            log_msg(tr("pl_all_busy"), user=username)
        return targets

    ordered = sorted(PLAYLIST_SLOTS, key=lambda n: float(pl_state.get(n, {}).get("last_updated", 0.0)))
    for cand in ordered:
        if is_playlist_currently_playing(_bound_id(cand), active_ids, creds):
            log_msg(tr("pl_busy", name=cand), user=username)
            continue
        log_msg(tr("pl_rotate", name=cand), user=username)
        return [cand]
    log_msg(tr("pl_all_busy"), user=username)
    return []


def _report_progress(job_id: str, pct: float, stage: str, detail: str = "") -> None:
    if job_id:
        update_job_progress(job_id, pct, stage, detail)


def run_for_user(username: str, *, force_init: bool = False, dry_run: bool = False, no_download: bool = False, weekly_only: bool = False, job_id: str = "") -> str:
    """Returns 'ok', 'partial_error', 'skipped_busy', 'no_tracks', 'empty_library', 'skipped', or 'error'."""
    if is_downloaders_only():
        log_msg("APP_MODE=downloaders_only: skipping playlist discovery run", user=username)
        return "skipped"
    if not DB_FILE.is_file():
        log_msg("Database is not initialized yet.", level="ERROR", user=username)
        return "error"

    user_obj = get_user(username)
    if not user_obj or not user_obj.get("service_active"):
        return "skipped"
    if not is_user_background_allowed(user_obj):
        log_msg("Skipping discovery run: user SSO/background access is disabled", level="WARN", user=str(user_obj["username"]))
        return "skipped"
    uid = str(user_obj["user_id"])
    username = str(user_obj["username"])

    with lang_context(user_obj.get("ui_lang") or None):
        storage = get_user_storage(uid)
        dirs_ok = bool(storage and storage.get("dirs_confirmed") and storage.get("discovery_dir"))
        if not dirs_ok and not no_download:
            log_msg(tr("storage_not_confirmed"), level="WARN", user=username)
            if not dry_run:
                update_user_profile(username, last_run_at=time.time(), last_run_status="storage_unconfirmed")
            return "error"

        creds = {
            "nd_user": username,
            "nd_token": user_obj.get("nd_token") or "",
            "nd_salt": user_obj.get("nd_salt") or "",
        }
        if not (creds["nd_token"] and creds["nd_salt"]):
            log_msg("Navidrome Subsonic token missing; sign in to Web UI to refresh", level="WARN", user=username)
            if not dry_run:
                update_user_profile(username, last_run_at=time.time(), last_run_status="missing_nd_token")
            return "error"

        _report_progress(job_id, 8.0, "starting", f"Checking active playback ({username})")
        active_ids, active_rel_paths, active_norms = get_currently_playing_songs(creds, env_int("NOW_PLAYING_MAX_MINUTES", 15))
        if active_ids is None:
            log_msg(tr("dd_api_error", endpoint="getNowPlaying", err="aborting run"), level="ERROR", user=username)
            if not dry_run:
                update_user_profile(username, last_run_at=time.time(), last_run_status="api_error")
            return "error"

        music_root = Path(storage["music_root"]) if dirs_ok else Path()
        want_weekly_quota = bool(weekly_only and dirs_ok and user_obj.get("weekly_download_missing", 1) and not no_download)
        cached_all_songs: list[dict] = []
        fb_changed: list[bool] = []
        quota_changed = False
        if dirs_ok and (not weekly_only or want_weekly_quota):
            discovery_dir = Path(storage["discovery_dir"])
            active_abs_paths = {normalize_managed_path(music_root / p) for p in active_rel_paths}
            _report_progress(job_id, 15.0, "feedback", "Processing starred & expired tracks")
            confirmed_unstarred, song_id_to_path, incomplete_scan = process_discovery_feedback(
                username, bool(user_obj.get("is_admin")), creds, storage, active_ids, dry_run,
                user_id=uid,
                all_songs_out=cached_all_songs if not weekly_only else None,
                changed_out=fb_changed,
            )
            extra_paths, extra_norms = _resolve_active_ids_via_getsong(active_ids, song_id_to_path, music_root, creds)
            active_abs_paths.update(extra_paths)
            active_norms.update(extra_norms)

            quota_val = user_obj.get("quota_gb")
            quota_gb = max(0.0, float(quota_val)) if quota_val is not None else 5.0
            _report_progress(job_id, 25.0, "quota", "Checking storage quota")
            if not incomplete_scan:
                quota_changed = enforce_user_quota(
                    uid,
                    discovery_dir,
                    quota_gb,
                    active_abs_paths,
                    confirmed_unstarred_paths=confirmed_unstarred,
                    active_song_norms=active_norms,
                    active_song_ids=active_ids,
                    song_id_to_path=song_id_to_path,
                    dry_run=dry_run,
                )
                if quota_changed and not dry_run:
                    run_nextcloud_scan_for_user(storage, [storage.get("nc_path_discovery", "")], username=username)
                    trigger_admin_scan_if_allowed(bool(user_obj.get("is_admin")), creds)

        pl_eff_pre = resolve_effective_playlist_params(user_obj)["effective"]
        need_lb_check = bool(weekly_only or user_obj.get("weekly_playlists_enabled") or pl_eff_pre["rec_count"] > 0)
        skip_weekly_lb_err = False
        if need_lb_check and (user_obj.get("lb_user") or "").strip():
            lb_chk = validate_listenbrainz_token(
                user_obj.get("lb_token") or "",
                lb_user=user_obj.get("lb_user") or "",
                user_id=uid,
                decrypt_status=str(user_obj.get("lb_token_decrypt_status") or "empty"),
            )
            if lb_chk["status"] in ("decrypt_error", "invalid", "user_mismatch"):
                if not weekly_only and pl_eff_pre["rec_count"] == 0:
                    skip_weekly_lb_err = True
                    log_msg(f"[LB] {lb_chk['detail']} (skipping weekly sync; continuing 100% local Daily Discovery)", level="WARN", user=username)
                else:
                    log_msg(f"[LB] {lb_chk['detail']}", level="ERROR", user=username)
                    if not dry_run:
                        update_user_profile(uid, last_run_at=time.time(), last_run_status="lb_token_error")
                    return "error"
            elif lb_chk["status"] == "missing":
                log_msg("[LB] ListenBrainz token is missing; using unauthenticated public requests", level="WARN", user=username)
            elif lb_chk["status"] == "unreachable":
                log_msg(f"[LB] {lb_chk['detail']}", level="WARN", user=username)

        try:
            _report_progress(job_id, 35.0, "local_pool", "Loading local library")
            owned_by_id = get_owned_playlists_by_id(creds)
            existing_map = {str(pl["name"]): pid for pid, pl in owned_by_id.items() if pl.get("name")}
            pl_eff = resolve_effective_playlist_params(user_obj)["effective"]
            if weekly_only:
                targets = []
            else:
                targets = choose_targets_for_update(username, existing_map, active_ids, creds, force_init=force_init, owned_by_id=owned_by_id)
            if cached_all_songs and not fb_changed and not quota_changed:
                local_pool = cached_all_songs
            else:
                local_pool = get_all_local_songs(creds, music_root if dirs_ok else None, Path(storage["discovery_dir"]) if dirs_ok else None)
        except Exception as exc:
            log_msg(tr("dd_api_error", endpoint="Subsonic", err=exc), level="ERROR", user=username, exc=exc)
            if not dry_run:
                update_user_profile(username, last_run_at=time.time(), last_run_status="api_error")
            return "error"

        if not local_pool:
            log_msg(tr("lib_empty"), level="WARN", user=username)
            if not dry_run:
                update_user_profile(username, last_run_at=time.time(), last_run_status="empty_library")
            return "empty_library"

        if dirs_ok and not dry_run:
            index_library_songs(local_pool, music_root, username=uid)

        blacklist = get_blacklist(uid)
        before_bl = set(blacklist)
        run_deadline = time.monotonic() + max(60, env_int("MAX_RUN_MINUTES", 45) * 60)
        dl_counter = {"count": 0, "consecutive_failures": 0}

        weekly_partial_error = False
        if weekly_only or (user_obj.get("weekly_playlists_enabled") and not skip_weekly_lb_err):
            _report_progress(job_id, 45.0, "weekly", "Syncing ListenBrainz weekly playlists")
            w_status: dict = {}
            w_updated = sync_listenbrainz_weekly(
                username,
                user_obj.get("lb_user") or "",
                user_obj.get("lb_token") or "",
                creds,
                existing_map,
                local_pool,
                active_ids,
                dry_run,
                owned_by_id=owned_by_id,
                storage=storage,
                user_obj=user_obj,
                blacklist=blacklist,
                dl_counter=dl_counter,
                run_deadline=run_deadline,
                no_download=no_download,
                job_id=job_id if weekly_only else "",
                status_out=w_status,
            )
            weekly_partial_error = bool(w_status.get("partial_error"))
            if weekly_only:
                if weekly_partial_error:
                    _report_progress(job_id, 100.0, "partial_error", f"Weekly sync skipped slot(s) due to API errors (updated={w_updated})")
                    return "partial_error"
                _report_progress(job_id, 100.0, "ok" if w_updated > 0 else "no_tracks", f"Weekly sync finished (updated={w_updated})")
                return "ok" if w_updated > 0 else "no_tracks"

        if not targets:
            if not dry_run:
                update_user_profile(username, last_run_at=time.time(), last_run_status="skipped_busy")
            return "skipped_busy"

        log_msg(
            f"Playlist params: total={pl_eff['total_tracks']}, own={pl_eff['local_pct']}% ({pl_eff['local_count']}/{pl_eff['rec_count']}), max_per_artist={pl_eff['max_per_artist']}",
            user=username,
        )
        if pl_eff["rec_count"] > 0:
            lb_fetch_lim = min(1000, max(env_int("LISTENBRAINZ_LIMIT", 150), pl_eff["total_tracks"]))
            recs = get_recommendations_listenbrainz(username, user_obj.get("lb_user") or "", user_obj.get("lb_token") or "", limit=lb_fetch_lim)
        else:
            recs = []
        shared_norms, shared_artists = set(), {}
        enhance_uniq = bool(pl_eff.get("enhance_uniqueness"))
        in_run_slot_songs: dict[str, tuple[set[str], set[str]]] = {}
        if enhance_uniq:
            log_msg("Playlist uniqueness enhancement is ENABLED (100% local unique target, >=50% recs unique across slots)", user=username)

        updated_count = 0
        sync_errors = 0
        api_errors = 0
        busy_skips = 0
        empty_tracks = 0

        total_targets = max(1, len(targets))
        for t_idx, pl_name in enumerate(targets):
            base_p = 50.0 + (t_idx / total_targets) * 40.0
            _report_progress(job_id, base_p, "building", f"{pl_name} ({t_idx + 1}/{total_targets})")
            o_ids, o_counts = (
                _load_other_slots_tracks(username, pl_name, owned_by_id, creds, in_run_slot_songs)
                if enhance_uniq
                else (set(), {})
            )
            built_norms: set[str] = set()
            track_ids, _ = build_playlist_tracks(
                username, user_obj, storage, creds, local_pool, recs,
                shared_norms, shared_artists, run_deadline, blacklist, dl_counter,
                dry_run=dry_run,
                no_download=no_download,
                enhance_uniqueness=enhance_uniq,
                other_song_ids=o_ids,
                other_norm_counts=o_counts,
                built_norms_out=built_norms,
                slot_label=pl_name,
            )
            if not track_ids:
                empty_tracks += 1
                continue
            active_now, _, _ = get_currently_playing_songs(creds, env_int("NOW_PLAYING_MAX_MINUTES", 15))
            if active_now is None:
                api_errors += 1
                log_msg(tr("dd_api_error", endpoint="getNowPlaying", err=f"skipping sync of {pl_name}"), level="ERROR", user=username)
                continue
            bound_pid = resolve_managed_playlist_id(username, pl_name, owned_by_id, creds, create_if_missing=False)
            if is_playlist_currently_playing(bound_pid, active_now, creds):
                busy_skips += 1
                log_msg(tr("pl_busy", name=pl_name), user=username)
                continue
            if dry_run:
                in_run_slot_songs[pl_name] = (set(track_ids), built_norms)
                updated_count += 1
                continue
            try:
                u_chk_d = get_user(uid)
                if not u_chk_d or not u_chk_d.get("service_active") or not is_user_background_allowed(u_chk_d):
                    log_msg(f"Aborting playlist update '{pl_name}': service paused or SSO access revoked", level="WARN", user=username)
                    break
                _report_progress(job_id, min(97.0, 50.0 + ((t_idx + 0.85) / total_targets) * 45.0), "syncing", f"Syncing {pl_name}")
                target_pid = resolve_managed_playlist_id(username, pl_name, owned_by_id, creds, create_if_missing=True)
                pid = sync_playlist(pl_name, track_ids, existing_map, creds, playlist_id=target_pid)
                if pid:
                    existing_map[pl_name] = pid
                    upsert_playlist_state(uid, pl_name, pid, len(track_ids))
                    in_run_slot_songs[pl_name] = (set(track_ids), built_norms)
                    updated_count += 1
            except Exception as exc:
                sync_errors += 1
                log_msg(f"Failed to sync playlist '{pl_name}': {exc}", level="ERROR", user=username, exc=exc)

        new_bl = blacklist - before_bl
        if new_bl and not dry_run:
            add_blacklist(uid, new_bl)

        total_errors = sync_errors + api_errors + (1 if weekly_partial_error else 0)
        if updated_count > 0:
            res_status = "partial_error" if total_errors > 0 else "ok"
        elif total_errors > 0:
            res_status = "error"
        elif busy_skips > 0:
            res_status = "skipped_busy"
        elif empty_tracks > 0:
            res_status = "no_tracks"
        else:
            res_status = "skipped_busy"

        _report_progress(job_id, 100.0, res_status, f"Finished ({res_status})")
        if not dry_run:
            update_user_profile(username, last_run_at=time.time(), last_run_status=res_status)
        return res_status


def main() -> None:
    parser = argparse.ArgumentParser(description="Daily Discovery multi-user rotator")
    parser.add_argument("--init", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--no-download", action="store_true", help="Update playlists from local library only, without downloading")
    parser.add_argument("--weekly-only", action="store_true", help="Sync only LB Weekly Exploration and LB Weekly Jams")
    parser.add_argument("--cron", action="store_true")
    parser.add_argument("--user", type=str, default="", help="Run only for specific username")
    parser.add_argument("--user-id", type=str, default="", help="Run only for specific immutable user_id")
    parser.add_argument("--debug", action="store_true", help="Enable verbose debug logging")
    parser.add_argument("--job-id", type=str, default="", help="Optional jobs_queue ID for progress reporting")
    args = parser.parse_args()

    if args.debug:
        os.environ["LOG_LEVEL"] = "DEBUG"

    if is_downloaders_only():
        log_msg("APP_MODE=downloaders_only: daily_discovery.py is disabled")
        sys.exit(0)

    if args.cron:
        if DB_FILE.is_file():
            sched_pre = get_playlist_schedule_status()
            if not sched_pre["auto_enabled"]:
                log_msg("[CRON] Automatic playlist build disabled in admin schedule; skipping")
                sys.exit(0)
            if get_active_schedule_batch() is not None:
                log_msg("[CRON] Worker schedule batch is already in progress; skipping duplicate cron run")
                sys.exit(0)
            max_jitter = min(env_int("CRON_SLEEP_MAX_SEC", 129600), max(0, int(sched_pre["jitter_hours"])) * 3600)
        else:
            max_jitter = env_int("CRON_SLEEP_MAX_SEC", 129600)
    else:
        max_jitter = 0
    if args.cron and max_jitter > 0:
        delay = random.randint(0, max_jitter)
        if delay > 0:
            log_msg(f"[CRON] Sleeping {delay}s before run (interruptible on maintenance)")
            sleep_end = time.monotonic() + delay
            while time.monotonic() < sleep_end:
                if _is_maint_lock_busy():
                    log_msg("[CRON] Maintenance lock became active during jitter sleep; exiting cleanly", level="WARN")
                    sys.exit(0)
                time.sleep(min(5.0, max(0.2, sleep_end - time.monotonic())))

    dry_run = args.dry_run or env_bool("DRY_RUN_DOWNLOAD", False)
    if dry_run:
        log_msg(tr("dd_dry_run"))

    with maint_shared_lock() as ok_maint, managed_lock(LOCK_FILE) as ok_lock:
        if not ok_maint or not ok_lock:
            sys.exit(3)
        if not dry_run:
            migrate_legacy_json_if_needed()

        if args.user_id or args.user:
            status = run_for_user(
                (args.user_id or args.user).strip(),
                force_init=args.init,
                dry_run=dry_run,
                no_download=args.no_download,
                weekly_only=args.weekly_only,
                job_id=args.job_id.strip(),
            )
            exit_map = {
                "ok": 0,
                "error": 2,
                "partial_error": 4,
                "skipped_busy": 5,
                "no_tracks": 6,
                "empty_library": 6,
                "skipped": 5,
            }
            sys.exit(exit_map.get(status, 2))
        else:
            if not DB_FILE.is_file():
                log_msg("Database is not initialized yet.", level="ERROR")
                sys.exit(1)
            if args.cron:
                sched = get_playlist_schedule_status()
                if not sched["auto_enabled"]:
                    log_msg("[CRON] Automatic playlist build disabled in admin schedule; skipping")
                    sys.exit(0)
                if get_active_schedule_batch() is not None:
                    log_msg("[CRON] Worker schedule batch is already in progress; skipping")
                    sys.exit(0)
                now_ts = time.time()
                if sched["last_run_at"] > 0 and (now_ts - sched["last_run_at"]) < (sched["interval_days"] * 86400.0 * 0.85):
                    log_msg(f"[CRON] Configured interval ({sched['interval_days']}d) has not elapsed since last run; skipping")
                    sys.exit(0)
                if sched["last_run_at"] == 0 and sched["next_run_at"] > now_ts:
                    log_msg("[CRON] First scheduled next_run_at has not been reached yet; skipping")
                    sys.exit(0)
            any_error = False
            for u in list_users():
                st = get_user_storage(u["user_id"])
                if u.get("service_active") and st.get("dirs_confirmed") and is_user_background_allowed(u):
                    try:
                        res_status = run_for_user(
                            u["user_id"],
                            force_init=args.init,
                            dry_run=dry_run,
                            no_download=args.no_download,
                            weekly_only=args.weekly_only,
                        )
                        if res_status in ("error", "partial_error"):
                            any_error = True
                    except Exception as exc:
                        any_error = True
                        log_msg(f"Run failed for {u['username']}: {exc}", level="ERROR", user=u["username"], exc=exc)
            if args.cron and not dry_run:
                mark_playlist_schedule_run()
            if any_error:
                sys.exit(1)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)