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
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlencode

from discovery_modules.config import LOCK_FILE, env_bool, env_float, env_int, env_str
from discovery_modules.db import (
    add_blacklist,
    get_blacklist,
    get_mb_cache_bulk,
    get_playlist_state,
    get_user,
    get_user_storage,
    list_users,
    migrate_legacy_json_if_needed,
    put_mb_cache_entries,
    register_managed_file,
    update_user_profile,
    upsert_playlist_state,
)
from discovery_modules.i18n import tr
from discovery_modules.logger import log_debug, log_msg
from discovery_modules.providers import TrackQuery, download_with_fallback
from discovery_modules.storage import (
    enforce_user_quota,
    find_and_link_from_global_index,
    index_library_songs,
    run_nextcloud_scan_for_user,
    safe_handle_managed_file,
)

PLAYLIST_SLOTS = [
    "Daily Discovery 1",
    "Daily Discovery 2",
    "Daily Discovery 3",
]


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


def normalize(text: str) -> str:
    text = text.casefold()
    text = re.sub(r"\(.*?\)|\[.*?\]", "", text)
    text = re.sub(r"\b(feat\.?|ft\.?|remaster(ed)?|mix|version|edit|live)\b.*", "", text)
    cleaned = "".join(ch if ch.isalnum() else " " for ch in text)
    return " ".join(cleaned.split())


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
    url = f"{nd_url}/rest/{endpoint}?{urlencode(params)}"
    with urllib.request.urlopen(url, timeout=25) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="replace"))
    sub_resp = data.get("subsonic-response", {})
    if sub_resp.get("status") != "ok":
        raise RuntimeError(f"Subsonic API error in {endpoint}: {sub_resp.get('error')}")
    return sub_resp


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


def get_existing_playlists_by_name(creds: dict) -> dict[str, str]:
    pl_res = subsonic_req("getPlaylists", **creds)
    playlists = pl_res.get("playlists", {}).get("playlist", [])
    if isinstance(playlists, dict):
        playlists = [playlists]
    return {str(pl["name"]): str(pl["id"]) for pl in playlists if pl.get("name") and pl.get("id")}


def get_or_create_playlist_id(name: str, existing_map: dict[str, str], creds: dict) -> str:
    if name in existing_map:
        return existing_map[name]
    current = get_existing_playlists_by_name(creds)
    if name in current:
        return current[name]
    created = subsonic_req("createPlaylist", {"name": name}, **creds)
    pl_id = created.get("playlist", {}).get("id")
    if not pl_id:
        raise RuntimeError(tr("pl_create_err", name=name))
    return str(pl_id)


def get_playlist_track_ids(playlist_id: str, creds: dict) -> set[str]:
    pl_data = subsonic_req("getPlaylist", {"id": playlist_id}, **creds)
    entries = pl_data.get("playlist", {}).get("entry", [])
    if isinstance(entries, dict):
        entries = [entries]
    return {str(e.get("id")) for e in entries if e.get("id")}


def get_currently_playing_songs(creds: dict, max_minutes: int = 15) -> tuple[set[str] | None, set[str]]:
    try:
        data = subsonic_req("getNowPlaying", **creds)
    except Exception as exc:
        log_msg(tr("np_err", err=exc), level="WARN", user=creds["nd_user"])
        return None, set()
    entries = data.get("nowPlaying", {}).get("entry", [])
    if isinstance(entries, dict):
        entries = [entries]
    ids, paths = set(), set()
    for e in entries:
        if e.get("id") and (e.get("minutesAgo") is None or int(e["minutesAgo"]) <= max_minutes):
            ids.add(str(e["id"]))
            if e.get("path"):
                paths.add((e["path"] or "").replace("\\", "/"))
    return ids, paths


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


def sync_playlist(name: str, song_ids: list[str], existing_map: dict[str, str], creds: dict, batch_size: int = 50) -> str:
    playlist_id = get_or_create_playlist_id(name, existing_map, creds)
    pl_data = subsonic_req("getPlaylist", {"id": playlist_id}, **creds)
    entries = pl_data.get("playlist", {}).get("entry", [])
    if isinstance(entries, dict):
        entries = [entries]
    if entries:
        remove_params: list[tuple[str, object]] = [("playlistId", playlist_id)]
        for idx in range(len(entries)):
            remove_params.append(("songIndexToRemove", idx))
        subsonic_req("updatePlaylist", remove_params, **creds)
    for start in range(0, len(song_ids), batch_size):
        chunk = song_ids[start:start + batch_size]
        add_params: list[tuple[str, object]] = [("playlistId", playlist_id)]
        for sid in chunk:
            add_params.append(("songIdToAdd", sid))
        subsonic_req("updatePlaylist", add_params, **creds)
    log_msg(tr("pl_updated", name=name, pid=playlist_id, count=len(song_ids)), user=creds["nd_user"])
    return playlist_id


def get_random_local_songs(creds: dict, count: int = 6500) -> list[dict]:
    songs, seen_ids, stale_rounds = [], set(), 0
    while len(songs) < count and stale_rounds < 5:
        res = subsonic_req("getRandomSongs", {"size": min(500, count - len(songs))}, **creds)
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


def get_all_discovery_songs(creds: dict, music_root: Path, discovery_dir: Path) -> list[dict]:
    if not discovery_dir.exists():
        return []
    try:
        discovery_rel = discovery_dir.resolve().relative_to(music_root.resolve()).as_posix()
    except ValueError:
        return []
    found, seen = [], set()
    for query in ("", "a", "e", "i", "o", "u", "the"):
        res = subsonic_req("search3", {"query": query, "songCount": 1000, "artistCount": 0, "albumCount": 0}, **creds)
        for s in res.get("searchResult3", {}).get("song", []):
            rel_path = (s.get("path") or "").replace("\\", "/")
            sid = s.get("id")
            if sid and str(sid) not in seen and rel_path.startswith(discovery_rel + "/"):
                seen.add(str(sid))
                found.append(_song_record(s))
    return found


def trigger_admin_scan_if_allowed(is_admin: bool, creds: dict) -> None:
    if not is_admin:
        log_debug("Skipping startScan for non-admin user (relying on Navidrome auto-scan)", user=creds["nd_user"])
        return
    wait_sec = env_int("SCAN_WAIT_SEC", 10)
    subsonic_req("startScan", **creds)
    if wait_sec > 0:
        time.sleep(wait_sec)


def process_discovery_feedback(username: str, is_admin: bool, creds: dict, storage: dict, active_ids: set[str], dry_run: bool) -> None:
    discovery_dir = Path(storage["discovery_dir"])
    various_dir = Path(storage["various_dir"])
    music_root = Path(storage["music_root"])
    retention_days = env_int("RETENTION_DAYS", 30)
    retention_sec = retention_days * 86400
    now = time.time()
    if not discovery_dir.exists():
        return

    changed = False
    for song in get_all_discovery_songs(creds, music_root, discovery_dir):
        if song["id"] in active_ids:
            continue
        full_path = music_root / song["path"]
        if song.get("starred"):
            if not dry_run and safe_handle_managed_file(username, full_path, discovery_dir, various_dir, action="move"):
                changed = True
            continue
        if retention_days > 0 and full_path.exists() and (now - full_path.stat().st_ctime) >= retention_sec:
            log_msg(tr("del_old", days=retention_days, name=full_path.name), user=username)
            if not dry_run and safe_handle_managed_file(username, full_path, discovery_dir, various_dir, action="delete"):
                changed = True

    for root, dirs, files in os.walk(discovery_dir, topdown=False):
        rp = Path(root)
        if rp != discovery_dir and not dirs and not files:
            with contextlib.suppress(OSError):
                rp.rmdir()

    if changed and not dry_run:
        run_nextcloud_scan_for_user(
            storage,
            [storage.get("nc_path_discovery", ""), storage.get("nc_path_various", "")],
            username=username,
        )
        trigger_admin_scan_if_allowed(is_admin, creds)


def get_recommendations_listenbrainz(username: str, lb_user: str, lb_token: str, limit: int = 150) -> list[dict]:
    if not lb_user:
        log_msg(tr("lb_no_user"), user=username)
        return []
    url = f"https://api.listenbrainz.org/1/cf/recommendation/user/{lb_user}/recording?count={limit}"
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
        result = []
        for m in mbids:
            entry = cached_map.get(m)
            if entry:
                result.append(entry)
        return result
    except Exception as exc:
        log_msg(tr("lb_err", err=exc), level="WARN", user=username)
        return []


def sync_listenbrainz_weekly(username: str, lb_user: str, lb_token: str, creds: dict, existing_map: dict[str, str], local_pool: list[dict], active_ids: set[str], dry_run: bool) -> None:
    if not lb_user:
        return
    ua = env_str("MB_USER_AGENT", "DailyDiscoveryYadal/1.0 (https://example.com; admin@example.com)")
    headers = {"User-Agent": ua, "Accept": "application/json"}
    if lb_token:
        headers["Authorization"] = f"Token {lb_token}"
    url = f"https://api.listenbrainz.org/1/user/{lb_user}/playlists/createdfor?count=10"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
    except Exception as exc:
        log_debug(f"ListenBrainz createdfor fetch failed: {exc}", user=username)
        return

    local_by_norm = {s["norm"]: s["id"] for s in local_pool if s["norm"]}
    for item in data.get("playlists") or []:
        pl = item.get("playlist") or {}
        title = (pl.get("title") or "").strip()
        low = title.lower()
        if "weekly exploration" in low:
            slot_name = "LB Weekly Exploration"
        elif "weekly jams" in low:
            slot_name = "LB Weekly Jams"
        else:
            continue

        if is_playlist_currently_playing(existing_map.get(slot_name), active_ids, creds):
            log_msg(tr("pl_busy", name=slot_name), user=username)
            continue

        song_ids: list[str] = []
        for trk in pl.get("track") or []:
            artist = (trk.get("creator") or "").strip()
            t_title = (trk.get("title") or "").strip()
            norm = normalize(f"{artist} {t_title}")
            sid = local_by_norm.get(norm)
            if sid and sid not in song_ids:
                song_ids.append(sid)

        if song_ids and not dry_run:
            pid = sync_playlist(slot_name, song_ids, existing_map, creds)
            existing_map[slot_name] = pid
            log_msg(tr("weekly_updated", name=slot_name, pid=pid, count=len(song_ids)), user=username)


def sleep_jitter(min_sec: float, max_sec: float) -> None:
    if max(min_sec, max_sec) > 0:
        time.sleep(random.uniform(min_sec, max(min_sec, max_sec)))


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
) -> tuple[list[str], bool]:
    total = env_int("TOTAL_TRACKS", 150)
    half = total // 2
    max_per_artist = env_int("MAX_PER_ARTIST", 3)
    discovery_dir = Path(storage["discovery_dir"])
    music_root = Path(storage["music_root"])
    nc_enabled = bool(storage.get("nextcloud_enabled"))
    priority_list = user_obj.get("provider_priority") or ["yadal", "yamdl", "gamdl"]

    picked_norms = set(shared_picked_norms)
    artist_counts = dict(shared_artist_counts)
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
        picked_norms.add(s["norm"])
        mark(s["artist_norm"])
        existing_ids.append(s["id"])

    new_ids: list[str] = []
    downloaded_recs: list[dict] = []
    consecutive_failures = 0
    local_by_norm = {s["norm"]: s["id"] for s in local_pool if s["norm"]}
    shuffled_recs = list(recs)
    random.shuffle(shuffled_recs)
    max_dl = env_int("MAX_DOWNLOADS_PER_RUN", 20)
    max_fails = env_int("YADAL_MAX_FAILURES", 3)

    for rec in shuffled_recs:
        if len(new_ids) + len(downloaded_recs) >= half:
            break
        norm = normalize(f"{rec['artist']} {rec['title']}")
        a_norm = normalize(rec["artist"])
        if not norm or norm in picked_norms:
            continue
        if norm in local_by_norm:
            if can_take(a_norm):
                picked_norms.add(norm)
                mark(a_norm)
                new_ids.append(local_by_norm[norm])
            continue
        if norm in blacklist or not can_take(a_norm):
            continue

        # Server-wide deduplication before downloading
        linked = find_and_link_from_global_index(
            username,
            norm,
            discovery_dir,
            nextcloud_enabled=nc_enabled,
            dry_run=dry_run,
        )
        if linked is not None:
            picked_norms.add(norm)
            mark(a_norm)
            downloaded_recs.append({"norm": norm, "artist_norm": a_norm})
            continue

        if dl_counter["count"] >= max_dl:
            log_msg(tr("cap_reached", cap=max_dl), user=username)
            break
        if consecutive_failures >= max_fails:
            log_msg(tr("breaker", fails=consecutive_failures), user=username)
            break
        if time.monotonic() >= run_deadline:
            log_msg(tr("budget"), user=username)
            break

        q = TrackQuery(artist=rec["artist"], title=rec["title"], isrcs=list(rec.get("isrcs") or []), norm=norm)
        res = download_with_fallback(q, discovery_dir, username, priority_list, dry_run=dry_run)
        if res.ok:
            for fp in res.downloaded_files:
                register_managed_file(username, fp, norm, res.provider)
            picked_norms.add(norm)
            mark(a_norm)
            downloaded_recs.append({"norm": norm, "artist_norm": a_norm})
            consecutive_failures = 0
            dl_counter["count"] += 1
            batch_sz = env_int("YADAL_BATCH_SIZE", 6)
            if batch_sz > 0 and dl_counter["count"] % batch_sz == 0:
                log_msg(tr("batch_pause"), user=username)
                sleep_jitter(env_float("YADAL_BATCH_PAUSE_MIN_SEC", 60.0), env_float("YADAL_BATCH_PAUSE_MAX_SEC", 79.0))
            else:
                sleep_jitter(env_float("YADAL_DELAY_MIN_SEC", 5.0), env_float("YADAL_DELAY_MAX_SEC", 20.0))
        elif res.failed:
            consecutive_failures += 1
            sleep_jitter(env_float("YADAL_DELAY_MIN_SEC", 5.0), env_float("YADAL_DELAY_MAX_SEC", 20.0))
        elif res.not_found and not dry_run:
            blacklist.add(norm)

    downloaded_any = bool(downloaded_recs)
    if downloaded_any and not dry_run:
        run_nextcloud_scan_for_user(storage, [storage.get("nc_path_discovery", "")], username=username)
        trigger_admin_scan_if_allowed(bool(user_obj.get("is_admin")), creds)
        refreshed = {s["norm"]: s["id"] for s in get_all_discovery_songs(creds, music_root, discovery_dir) if s["norm"] and s["id"]}
        for s in get_random_local_songs(creds, count=1000):
            if s["norm"] and s["id"]:
                refreshed.setdefault(s["norm"], s["id"])
        for drec in downloaded_recs:
            if len(new_ids) >= half:
                break
            sid = refreshed.get(drec["norm"])
            if sid and sid not in new_ids and sid not in existing_ids:
                new_ids.append(sid)

    if len(existing_ids) + len(new_ids) < total:
        needed = total - (len(existing_ids) + len(new_ids))
        added_extra = 0
        for s in shuffled_local:
            if added_extra >= needed:
                break
            if s["norm"] in picked_norms or not can_take(s["artist_norm"]):
                continue
            picked_norms.add(s["norm"])
            mark(s["artist_norm"])
            new_ids.append(s["id"])
            added_extra += 1
        if added_extra > 0:
            log_msg(tr("extra_local", added=added_extra, cur=len(existing_ids) + len(new_ids), total=total), user=username)

    shared_picked_norms.update(picked_norms)
    shared_artist_counts.clear()
    shared_artist_counts.update(artist_counts)
    combined_ids = existing_ids + new_ids
    random.shuffle(combined_ids)
    return combined_ids, downloaded_any


def choose_targets_for_update(username: str, existing_map: dict[str, str], active_ids: set[str], creds: dict, force_init: bool = False) -> list[str]:
    pl_state = get_playlist_state(username)
    if force_init or any(name not in existing_map for name in PLAYLIST_SLOTS):
        log_msg(tr("init_all"), user=username)
        targets = []
        for cand in PLAYLIST_SLOTS:
            if is_playlist_currently_playing(existing_map.get(cand), active_ids, creds):
                log_msg(tr("pl_busy", name=cand), user=username)
                continue
            targets.append(cand)
        if not targets:
            log_msg(tr("pl_all_busy"), user=username)
        return targets

    ordered = sorted(PLAYLIST_SLOTS, key=lambda n: float(pl_state.get(n, {}).get("last_updated", 0.0)))
    for cand in ordered:
        if is_playlist_currently_playing(existing_map.get(cand), active_ids, creds):
            log_msg(tr("pl_busy", name=cand), user=username)
            continue
        log_msg(tr("pl_rotate", name=cand), user=username)
        return [cand]
    log_msg(tr("pl_all_busy"), user=username)
    return []


def run_for_user(username: str, *, force_init: bool = False, dry_run: bool = False) -> None:
    user_obj = get_user(username)
    if not user_obj or not user_obj.get("service_active"):
        return
    storage = get_user_storage(username)
    if not storage or not storage.get("dirs_confirmed"):
        log_msg(tr("storage_not_confirmed"), level="WARN", user=username)
        update_user_profile(username, last_run_at=time.time(), last_run_status="storage_unconfirmed")
        return

    creds = {
        "nd_user": username,
        "nd_token": user_obj.get("nd_token") or "",
        "nd_salt": user_obj.get("nd_salt") or "",
    }
    if not (creds["nd_token"] and creds["nd_salt"]):
        log_msg("Navidrome Subsonic token missing; sign in to Web UI to refresh", level="WARN", user=username)
        update_user_profile(username, last_run_at=time.time(), last_run_status="missing_nd_token")
        return

    active_ids, active_rel_paths = get_currently_playing_songs(creds, env_int("NOW_PLAYING_MAX_MINUTES", 15))
    if active_ids is None:
        log_msg(tr("dd_api_error", endpoint="getNowPlaying", err="aborting run"), level="ERROR", user=username)
        update_user_profile(username, last_run_at=time.time(), last_run_status="api_error")
        return

    music_root = Path(storage["music_root"])
    discovery_dir = Path(storage["discovery_dir"])
    active_abs_paths = {str((music_root / p).resolve()) for p in active_rel_paths}

    process_discovery_feedback(username, bool(user_obj.get("is_admin")), creds, storage, active_ids, dry_run)
    quota_changed = enforce_user_quota(username, discovery_dir, float(user_obj.get("quota_gb") or 5.0), active_abs_paths, dry_run=dry_run)
    if quota_changed and not dry_run:
        run_nextcloud_scan_for_user(storage, [storage.get("nc_path_discovery", "")], username=username)

    existing_map = get_existing_playlists_by_name(creds)
    targets = choose_targets_for_update(username, existing_map, active_ids, creds, force_init=force_init)
    local_pool = get_random_local_songs(creds, count=max(6500, env_int("TOTAL_TRACKS", 150) * max(1, len(targets)) * 4))
    if not local_pool:
        log_msg(tr("lib_empty"), level="WARN", user=username)
        update_user_profile(username, last_run_at=time.time(), last_run_status="empty_library")
        return

    index_library_songs(local_pool, music_root)

    if user_obj.get("weekly_playlists_enabled"):
        sync_listenbrainz_weekly(username, user_obj.get("lb_user") or "", user_obj.get("lb_token") or "", creds, existing_map, local_pool, active_ids, dry_run)

    if not targets:
        update_user_profile(username, last_run_at=time.time(), last_run_status="skipped_busy")
        return

    recs = get_recommendations_listenbrainz(username, user_obj.get("lb_user") or "", user_obj.get("lb_token") or "", limit=max(env_int("LISTENBRAINZ_LIMIT", 150), env_int("TOTAL_TRACKS", 150)))
    blacklist = get_blacklist(username)
    before_bl = set(blacklist)
    run_deadline = time.monotonic() + max(60, env_int("MAX_RUN_MINUTES", 45) * 60)
    shared_norms, shared_artists, dl_counter = set(), {}, {"count": 0}

    for pl_name in targets:
        track_ids, _ = build_playlist_tracks(
            username, user_obj, storage, creds, local_pool, recs,
            shared_norms, shared_artists, run_deadline, blacklist, dl_counter, dry_run=dry_run,
        )
        active_now, _ = get_currently_playing_songs(creds, env_int("NOW_PLAYING_MAX_MINUTES", 15))
        if is_playlist_currently_playing(existing_map.get(pl_name), active_now, creds):
            log_msg(tr("pl_busy", name=pl_name), user=username)
            continue
        if not dry_run:
            pid = sync_playlist(pl_name, track_ids, existing_map, creds)
            existing_map[pl_name] = pid
            upsert_playlist_state(username, pl_name, pid, len(track_ids))

    new_bl = blacklist - before_bl
    if new_bl and not dry_run:
        add_blacklist(username, new_bl)

    update_user_profile(username, last_run_at=time.time(), last_run_status="ok" if not dry_run else "dry_run_ok")


def main() -> None:
    parser = argparse.ArgumentParser(description="Daily Discovery multi-user rotator")
    parser.add_argument("--init", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--cron", action="store_true")
    parser.add_argument("--user", type=str, default="", help="Run only for specific username")
    parser.add_argument("--debug", action="store_true", help="Enable verbose debug logging")
    args = parser.parse_args()

    if args.debug:
        os.environ["LOG_LEVEL"] = "DEBUG"

    if args.cron and env_int("CRON_SLEEP_MAX_SEC", 129600) > 0:
        delay = random.randint(0, env_int("CRON_SLEEP_MAX_SEC", 129600))
        if delay > 0:
            log_msg(f"[CRON] Sleeping {delay}s before run")
            time.sleep(delay)

    dry_run = args.dry_run or env_bool("DRY_RUN_DOWNLOAD", False)
    if dry_run:
        log_msg(tr("dd_dry_run"))

    migrate_legacy_json_if_needed()

    with managed_lock(LOCK_FILE) as ok_lock:
        if not ok_lock:
            return
        if args.user:
            run_for_user(args.user.strip(), force_init=args.init, dry_run=dry_run)
        else:
            for u in list_users():
                if u.get("service_active"):
                    try:
                        run_for_user(u["username"], force_init=args.init, dry_run=dry_run)
                    except Exception as exc:
                        log_msg(f"Run failed for {u['username']}: {exc}", level="ERROR", user=u["username"], exc=exc)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)