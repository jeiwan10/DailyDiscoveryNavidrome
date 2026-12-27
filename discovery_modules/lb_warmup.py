#!/usr/bin/env python3
"""Isolated ListenBrainz history warm-up importer (dedicated thread & SQLite tables)."""
import contextlib
import csv
import hashlib
import io
import json
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from urllib.parse import urlencode

from discovery_modules.config import env_str
from discovery_modules.db import db_tx, get_conn, get_user, init_db, is_user_background_allowed, resolve_user_id
from discovery_modules.logger import log_msg
from discovery_modules.providers.base import normalize_text, redact_secrets

MAX_WARMUP_ITEMS = 5000
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_WARMUP_QUEUE_TOTAL = 20
BATCH_SIZE = 50

_WARMUP_EVENT = threading.Event()
_WARMUP_LOCK = threading.Lock()
_WARMUP_STARTED = False
_WARMUP_THREAD: threading.Thread | None = None

_EXTINF_RE = re.compile(r"^#EXTINF:[^,]*,(.*)$", re.IGNORECASE)

_LB_VAL_LOCK = threading.Lock()
_LB_VAL_CACHE: dict[tuple[str, str, str], tuple[float, dict]] = {}
_LB_VAL_MAX = 256
_LB_VAL_OK_TTL = 600.0
_LB_VAL_ERR_TTL = 60.0


def validate_listenbrainz_token(
    lb_token: str,
    *,
    lb_user: str = "",
    user_id: str = "",
    decrypt_status: str = "ok",
    force: bool = False,
) -> dict:
    """
    Validates a ListenBrainz token via /1/validate-token with short in-memory cache.
    Returns {ok, status, token_user, detail} where status is one of:
      'ok' | 'missing' | 'decrypt_error' | 'invalid' | 'user_mismatch' | 'unreachable'
    """
    if decrypt_status not in ("ok", "ok_legacy_plain", "empty"):
        return {
            "ok": False,
            "status": "decrypt_error",
            "token_user": "",
            "detail": f"ListenBrainz token could not be decrypted ({decrypt_status}). Re-save your token in Profile.",
        }
    tok = (lb_token or "").strip()
    if not tok:
        return {
            "ok": False,
            "status": "missing",
            "token_user": "",
            "detail": "ListenBrainz token is not set in Profile.",
        }
    exp_user = (lb_user or "").strip()
    tok_hash = hashlib.sha256(tok.encode("utf-8", errors="ignore")).hexdigest()[:24]
    ckey = (str(user_id or ""), tok_hash, exp_user.casefold())
    now_m = time.monotonic()
    if not force:
        with _LB_VAL_LOCK:
            hit = _LB_VAL_CACHE.get(ckey)
            if hit is not None and now_m < hit[0]:
                return dict(hit[1])

    ua = env_str("MB_USER_AGENT", "DailyDiscoveryYadal/1.0 (https://example.com; admin@example.com)")
    req = urllib.request.Request(
        "https://api.listenbrainz.org/1/validate-token",
        headers={"Authorization": f"Token {tok}", "Accept": "application/json", "User-Agent": ua},
        method="GET",
    )
    res: dict
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        valid = bool(data.get("valid"))
        tok_user = str(data.get("user_name") or "").strip()
        if not valid:
            res = {
                "ok": False,
                "status": "invalid",
                "token_user": tok_user,
                "detail": "ListenBrainz rejected token (invalid or revoked).",
            }
        elif exp_user and tok_user and tok_user.casefold() != exp_user.casefold():
            res = {
                "ok": False,
                "status": "user_mismatch",
                "token_user": tok_user,
                "detail": f"ListenBrainz token belongs to '{tok_user}', which does not match Profile user '{exp_user}'.",
            }
        else:
            res = {
                "ok": True,
                "status": "ok",
                "token_user": tok_user,
                "detail": f"ListenBrainz token is valid (user={tok_user or exp_user or '?'})",
            }
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            res = {
                "ok": False,
                "status": "invalid",
                "token_user": "",
                "detail": f"ListenBrainz rejected token (HTTP {exc.code}).",
            }
        else:
            res = {
                "ok": False,
                "status": "unreachable",
                "token_user": "",
                "detail": f"ListenBrainz validation temporarily unavailable (HTTP {exc.code}).",
            }
    except Exception as exc:
        res = {
            "ok": False,
            "status": "unreachable",
            "token_user": "",
            "detail": f"ListenBrainz validation unreachable: {redact_secrets(str(exc), [tok])[:120]}",
        }

    ttl = _LB_VAL_OK_TTL if res["status"] == "ok" else _LB_VAL_ERR_TTL
    with _LB_VAL_LOCK:
        if len(_LB_VAL_CACHE) >= _LB_VAL_MAX:
            expired = [k for k, v in _LB_VAL_CACHE.items() if now_m >= v[0]]
            for k in expired:
                _LB_VAL_CACHE.pop(k, None)
            if len(_LB_VAL_CACHE) >= _LB_VAL_MAX:
                _LB_VAL_CACHE.clear()
        _LB_VAL_CACHE[ckey] = (time.monotonic() + ttl, dict(res))
    return dict(res)
_PATH_PREFIX_RE = re.compile(r"^\s*\d{1,3}[\.\)\-]\s+")
_EXT_RE = re.compile(r"\.(?:flac|mp3|m4a|aac|ogg|opus|wav|alac)$", re.IGNORECASE)


def _split_track_line(line: str) -> dict | None:
    raw = (line or "").strip()
    if not raw or raw.startswith("#"):
        return None
    # Strip audio path if plain m3u entry without EXTINF
    if ("/" in raw or "\\" in raw) and _EXT_RE.search(raw):
        raw = Path(raw.replace("\\", "/")).stem
    raw = _PATH_PREFIX_RE.sub("", raw).strip()
    for sep in (" — ", " – ", " - ", "\t"):
        if sep in raw:
            parts = [p.strip() for p in raw.split(sep) if p.strip()]
            if len(parts) >= 3:
                return {"artist": parts[0][:200], "album": parts[1][:200], "title": " - ".join(parts[2:])[:200]}
            if len(parts) == 2:
                return {"artist": parts[0][:200], "album": "", "title": parts[1][:200]}
    return None


def parse_text_tracks(text: str) -> list[dict]:
    items: list[dict] = []
    lines = (text or "").splitlines()
    for ln in lines:
        s = ln.strip()
        if not s:
            continue
        m = _EXTINF_RE.match(s)
        if m:
            parsed = _split_track_line(m.group(1))
            if parsed:
                items.append(parsed)
            continue
        if s.startswith("#"):
            continue
        parsed = _split_track_line(s)
        if parsed:
            items.append(parsed)
        if len(items) >= MAX_WARMUP_ITEMS:
            break
    return deduplicate_items(items)


def parse_playlist_bytes(filename: str, raw_bytes: bytes) -> list[dict]:
    if not raw_bytes or len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise ValueError(f"Playlist file must be 1..{MAX_UPLOAD_BYTES} bytes")
    ext = Path(filename or "playlist.txt").suffix.lower()
    text = raw_bytes.decode("utf-8-sig", errors="replace")

    items: list[dict] = []
    if ext == ".json":
        try:
            doc = json.loads(text)
        except RecursionError as exc:
            raise ValueError("JSON playlist nesting is too deep") from exc
        arr = doc
        if isinstance(doc, dict):
            arr = doc.get("tracks") or doc.get("payload") or doc.get("items") or doc.get("listens") or []
        if not isinstance(arr, list):
            raise ValueError("JSON playlist must be a list of tracks")
        for row in arr:
            if not isinstance(row, dict):
                continue
            tm = row.get("track_metadata") if isinstance(row.get("track_metadata"), dict) else row
            artist = str(tm.get("artist") or tm.get("artist_name") or tm.get("creator") or "").strip()
            title = str(tm.get("title") or tm.get("track_name") or tm.get("name") or "").strip()
            album = str(tm.get("album") or tm.get("release_name") or "").strip()
            if artist and title:
                items.append({"artist": artist[:200], "album": album[:200], "title": title[:200]})
            if len(items) >= MAX_WARMUP_ITEMS:
                break
        return deduplicate_items(items)

    if ext == ".csv":
        try:
            reader = csv.DictReader(io.StringIO(text))
            if reader.fieldnames:
                norm_fields = {f.strip().lower(): f for f in reader.fieldnames if f}
                a_col = next((norm_fields[k] for k in ("artist", "artist_name", "creator", "исполнитель") if k in norm_fields), None)
                t_col = next((norm_fields[k] for k in ("title", "track", "track_name", "name", "трек", "название") if k in norm_fields), None)
                al_col = next((norm_fields[k] for k in ("album", "release", "release_name", "альбом") if k in norm_fields), None)
                if a_col and t_col:
                    for row in reader:
                        artist = str(row.get(a_col) or "").strip()
                        title = str(row.get(t_col) or "").strip()
                        album = str(row.get(al_col) or "").strip() if al_col else ""
                        if artist and title:
                            items.append({"artist": artist[:200], "album": album[:200], "title": title[:200]})
                        if len(items) >= MAX_WARMUP_ITEMS:
                            break
                    return deduplicate_items(items)
        except csv.Error as exc:
            raise ValueError(f"Malformed CSV playlist: {exc}") from exc
        # Fallback to plain line-by-line parsing
        return parse_text_tracks(text)

    if ext in (".m3u", ".m3u8"):
        has_extinf = False
        for ln in text.splitlines():
            if _EXTINF_RE.match(ln.strip()):
                has_extinf = True
                break
        if has_extinf:
            for ln in text.splitlines():
                m = _EXTINF_RE.match(ln.strip())
                if m:
                    parsed = _split_track_line(m.group(1))
                    if parsed:
                        items.append(parsed)
                    if len(items) >= MAX_WARMUP_ITEMS:
                        break
            return deduplicate_items(items)
        return parse_text_tracks(text)

    return parse_text_tracks(text)


def deduplicate_items(items: list[dict]) -> list[dict]:
    out: list[dict] = []
    seen: set[str] = set()
    for it in items:
        artist = str(it.get("artist") or "").strip()[:200]
        title = str(it.get("title") or "").strip()[:200]
        album = str(it.get("album") or "").strip()[:200]
        if not artist or not title:
            continue
        key = f"{normalize_text(artist) or artist.casefold()}|{normalize_text(title) or title.casefold()}"
        if key in seen:
            continue
        seen.add(key)
        out.append({"artist": artist, "album": album, "title": title, "dedup_key": key})
        if len(out) >= MAX_WARMUP_ITEMS:
            break
    return out


# --- Favorites Fetchers ---

def fetch_navidrome_favorites(username: str) -> list[dict]:
    u = get_user(username)
    if not u or not (u.get("nd_token") and u.get("nd_salt")):
        raise PermissionError("Navidrome Subsonic token missing; re-authenticate in Web UI.")
    nd_url = env_str("NAVIDROME_URL", "http://127.0.0.1:4533").rstrip("/")
    params = urlencode([
        ("u", username), ("t", u["nd_token"]), ("s", u["nd_salt"]),
        ("v", "1.16.1"), ("c", "daily_discovery_warmup"), ("f", "json"),
    ])
    req = urllib.request.Request(
        f"{nd_url}/rest/getStarred2",
        data=params.encode("utf-8"),
        headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
    except Exception as exc:
        raise RuntimeError(f"Navidrome getStarred2 failed: {redact_secrets(str(exc), [u['nd_token'], u['nd_salt']])}")
    sub = data.get("subsonic-response", {})
    if sub.get("status") != "ok":
        raise RuntimeError(f"Subsonic error: {sub.get('error')}")
    songs = sub.get("starred2", {}).get("song", [])
    if isinstance(songs, dict):
        songs = [songs]
    items = [
        {
            "artist": str(s.get("artist") or "").strip(),
            "album": str(s.get("album") or "").strip(),
            "title": str(s.get("title") or "").strip(),
        }
        for s in songs
        if s.get("artist") and s.get("title")
    ]
    return deduplicate_items(items)


def fetch_yadal_favorites(username: str) -> list[dict]:
    from discovery_modules.providers.yadal import _load_tidal_session_auth, _tidal_api_get, get_user_session_files
    from discovery_modules.security import read_encrypted_json_v3

    sessions = get_user_session_files(username)
    if not sessions:
        raise PermissionError("TIDAL session not configured.")
    sess_file = sessions[0]
    token, _ = _load_tidal_session_auth(sess_file, username)
    if not token:
        raise PermissionError("TIDAL session is missing or expired.")

    user_id = ""
    p = Path(sess_file)
    try:
        uid_y = resolve_user_id(username) or username
        raw = read_encrypted_json_v3(p, user_id=uid_y, legacy_username=username) if p.suffix == ".enc" else json.loads(p.read_text(encoding="utf-8", errors="replace"))
        uinfo = raw.get("user_info") if isinstance(raw.get("user_info"), dict) else {}
        sess = raw.get("session") if isinstance(raw.get("session"), dict) else {}
        user_id = str(uinfo.get("id") or uinfo.get("userId") or sess.get("user_id") or sess.get("userId") or "").strip()
    except Exception:
        user_id = ""

    if not user_id:
        me, st = _tidal_api_get("sessions", {}, sess_file, username)
        if st == "ok" and isinstance(me, dict):
            user_id = str(me.get("userId") or "").strip()
    if not user_id:
        raise RuntimeError("Could not resolve TIDAL userId from session.")

    items: list[dict] = []
    offset = 0
    page_limit = 100
    while len(items) < MAX_WARMUP_ITEMS:
        data, st = _tidal_api_get(f"users/{user_id}/favorites/tracks", {"limit": page_limit, "offset": offset}, sess_file, username)
        if st == "auth_error":
            raise PermissionError("TIDAL authentication rejected.")
        if st != "ok":
            raise RuntimeError("Failed to fetch TIDAL favorites.")
        rows = (data or {}).get("items") or []
        if not rows:
            break
        for row in rows:
            trk = row.get("item") if isinstance(row.get("item"), dict) else row
            if not isinstance(trk, dict):
                continue
            artists = [str(a.get("name") or "").strip() for a in (trk.get("artists") or []) if isinstance(a, dict) and a.get("name")]
            if not artists and isinstance(trk.get("artist"), dict) and trk["artist"].get("name"):
                artists = [str(trk["artist"]["name"]).strip()]
            alb = trk.get("album") if isinstance(trk.get("album"), dict) else {}
            if artists and trk.get("title"):
                items.append({
                    "artist": ", ".join(artists),
                    "album": str(alb.get("title") or "").strip(),
                    "title": str(trk.get("title") or "").strip(),
                })
        if len(rows) < page_limit:
            break
        offset += page_limit
    return deduplicate_items(items)


def fetch_yamdl_favorites(username: str) -> list[dict]:
    from discovery_modules.providers.yamdl import create_ym_client, get_user_proxy, get_user_token

    token = get_user_token(username)
    if not token:
        raise PermissionError("Yandex Music token not configured.")
    proxy = get_user_proxy(username)
    try:
        client = create_ym_client(token, username)
        likes = client.users_likes_tracks()
        if not likes:
            return []
        short_tracks = list(likes.tracks or [])[:MAX_WARMUP_ITEMS]
        ids = [str(t.track_id) for t in short_tracks if getattr(t, "track_id", None)]
        items: list[dict] = []
        for start in range(0, len(ids), 100):
            chunk = ids[start:start + 100]
            full_tracks = client.tracks(chunk)
            for trk in full_tracks or []:
                artists = ", ".join(str(a.name).strip() for a in (getattr(trk, "artists", None) or []) if getattr(a, "name", None))
                albs = getattr(trk, "albums", None) or []
                alb_title = str(getattr(albs[0], "title", "") or "").strip() if albs else ""
                title = str(getattr(trk, "title", "") or "").strip()
                if artists and title:
                    items.append({"artist": artists, "album": alb_title, "title": title})
        return deduplicate_items(items)
    except Exception as exc:
        raise RuntimeError(f"Yandex Music favorites error: {redact_secrets(str(exc), [token, proxy] if proxy else [token])}")


def fetch_favorites(source: str, username: str) -> list[dict]:
    src = (source or "").strip().lower()
    if src == "navidrome":
        return fetch_navidrome_favorites(username)
    if src == "yadal":
        return fetch_yadal_favorites(username)
    if src == "yamdl":
        return fetch_yamdl_favorites(username)
    if src == "gamdl":
        raise NotImplementedError(
            "Automatic favorites export is not supported for Apple Music (gamdl). "
            "Export your playlist as M3U/TXT/CSV/JSON and upload it here."
        )
    raise ValueError(f"Unknown favorites source: {source}")


# --- Queue & Worker ---

_ALLOWED_WARMUP_SOURCES = {"text", "file", "fav:navidrome", "fav:yadal", "fav:yamdl", "fav:gamdl"}


def enqueue_warmup_job(username: str, source: str, items: list[dict]) -> dict:
    src_clean = (source or "text").strip().lower()
    if src_clean not in _ALLOWED_WARMUP_SOURCES:
        src_clean = "text"
    u = get_user(username)
    if not u or not is_user_background_allowed(u):
        raise PermissionError("Account access is disabled.")
    lb_chk = validate_listenbrainz_token(
        u.get("lb_token") or "",
        lb_user=u.get("lb_user") or "",
        user_id=str(u["user_id"]),
        decrypt_status=str(u.get("lb_token_decrypt_status") or "empty"),
    )
    if lb_chk["status"] in ("missing", "decrypt_error", "invalid", "user_mismatch"):
        raise PermissionError(lb_chk["detail"])
    if lb_chk["status"] == "unreachable":
        log_msg(f"[LB-WARMUP] {lb_chk['detail']} (proceeding with queue)", level="WARN", user=str(u["username"]))
    uid = str(u["user_id"])
    snap_name = str(u["username"])
    clean = deduplicate_items(items)
    if not clean:
        raise ValueError("No valid 'Artist - Title' tracks found.")

    job_id = "lbw_" + uuid.uuid4().hex[:12]
    now = time.time()
    try:
        with db_tx() as tx:
            active = tx.execute(
                "SELECT job_id FROM lb_warmup_jobs WHERE user_id=? AND status IN ('queued', 'running') LIMIT 1",
                (uid,),
            ).fetchone()
            if active:
                raise RuntimeError(f"A ListenBrainz warm-up job is already active ({active['job_id']}).")
            total_active_row = tx.execute(
                "SELECT COUNT(*) AS c FROM lb_warmup_jobs WHERE status IN ('queued', 'running')"
            ).fetchone()
            if total_active_row and int(total_active_row["c"]) >= MAX_WARMUP_QUEUE_TOTAL:
                raise RuntimeError(f"ListenBrainz warm-up queue is full (limit: {MAX_WARMUP_QUEUE_TOTAL}).")
            tx.execute(
                """
                INSERT INTO lb_warmup_jobs(job_id, user_id, username, source, status, total_items, created_at)
                VALUES (?, ?, ?, ?, 'queued', ?, ?)
                """,
                (job_id, uid, snap_name, src_clean, len(clean), now),
            )
            tx.executemany(
                """
                INSERT OR IGNORE INTO lb_warmup_items(job_id, artist, title, album, dedup_key, status, created_at)
                VALUES (?, ?, ?, ?, ?, 'pending', ?)
                """,
                [(job_id, it["artist"], it["title"], it["album"], it["dedup_key"], now) for it in clean],
            )
    except sqlite3.IntegrityError:
        raise RuntimeError("A ListenBrainz warm-up job is already active for your account.")
    wake_warmup_worker()
    return get_warmup_job(job_id) or {"job_id": job_id, "status": "queued", "total_items": len(clean)}


def get_warmup_job(job_id: str) -> dict | None:
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM lb_warmup_jobs WHERE job_id=?", (job_id,)).fetchone()
        return _format_job_row(row) if row else None
    finally:
        conn.close()


def _format_job_row(r) -> dict:
    total = max(0, int(r["total_items"] or 0))
    proc = max(0, int(r["processed_items"] or 0))
    pct = round((proc / total) * 100.0, 1) if total > 0 else (100.0 if r["status"] == "done" else 0.0)
    return {
        "job_id": str(r["job_id"]),
        "user_id": str(r["user_id"]),
        "username": str(r["username"]),
        "job_type": "lb_warmup",
        "source": str(r["source"]),
        "status": str(r["status"]),
        "total_items": total,
        "processed_items": proc,
        "submitted_items": int(r["submitted_items"] or 0),
        "skipped_items": int(r["skipped_items"] or 0),
        "failed_items": int(r["failed_items"] or 0),
        "progress_pct": pct,
        "progress_stage": str(r["status"]),
        "progress_detail": str(r["current_item"] or f"{proc}/{total}"),
        "error": str(r["error"] or ""),
        "created_at": float(r["created_at"] or 0.0),
        "started_at": float(r["started_at"] or 0.0),
        "finished_at": float(r["finished_at"] or 0.0),
    }


def list_warmup_jobs(username: str | None = None, limit: int = 15) -> list[dict]:
    conn = get_conn()
    try:
        if username:
            uid = resolve_user_id(username, conn=conn)
            if not uid:
                return []
            rows = conn.execute(
                "SELECT * FROM lb_warmup_jobs WHERE user_id=? ORDER BY created_at DESC LIMIT ?",
                (uid, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM lb_warmup_jobs ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [_format_job_row(r) for r in rows]
    finally:
        conn.close()


def cancel_warmup_job(job_id: str, username: str, *, is_admin: bool = False) -> bool:
    with db_tx() as conn:
        uid = resolve_user_id(username, conn=conn)
        row = conn.execute("SELECT user_id, status FROM lb_warmup_jobs WHERE job_id=?", (job_id,)).fetchone()
        if not row:
            return False
        if (not uid or str(row["user_id"]) != uid) and not is_admin:
            raise PermissionError("Cannot cancel another user's warm-up job.")
        if row["status"] not in ("queued", "running"):
            return False
        conn.execute(
            "UPDATE lb_warmup_jobs SET status='cancelled', finished_at=? WHERE job_id=?",
            (time.time(), job_id),
        )
        return True


def mark_interrupted_warmup_jobs() -> None:
    with db_tx() as conn:
        conn.execute(
            "UPDATE lb_warmup_jobs SET status='interrupted', finished_at=?, error='Service restarted while warm-up was running' "
            "WHERE status='running'",
            (time.time(),),
        )


def _submit_lb_batch(lb_token: str, payload_items: list[dict]) -> tuple[bool, float, str]:
    """
    Posts a batch to ListenBrainz /1/submit-listens.
    Returns (ok, wait_seconds_before_next, safe_error).
    """
    ua = env_str("MB_USER_AGENT", "DailyDiscoveryYadal/1.0 (https://example.com; admin@example.com)")
    body = json.dumps({"listen_type": "import", "payload": payload_items}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.listenbrainz.org/1/submit-listens",
        data=body,
        headers={
            "Authorization": f"Token {lb_token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": ua,
        },
        method="POST",
    )
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=25) as resp:
                rem = resp.headers.get("X-RateLimit-Remaining")
                reset_in = resp.headers.get("X-RateLimit-Reset-In")
                wait = 1.0
                try:
                    if rem is not None and int(rem) <= 2:
                        wait = max(2.0, min(60.0, float(reset_in or 10.0) + 1.0))
                except (TypeError, ValueError):
                    wait = 2.0
                return True, wait, ""
        except urllib.error.HTTPError as exc:
            code = exc.code
            if code in (401, 403):
                return False, 0.0, f"ListenBrainz auth rejected (HTTP {code})"
            if code == 429 or 500 <= code < 600:
                ra = exc.headers.get("Retry-After") or exc.headers.get("X-RateLimit-Reset-In") if exc.headers else None
                try:
                    wait_sec = float(ra) if ra is not None else (2 ** attempt) * 5.0
                except (TypeError, ValueError):
                    wait_sec = (2 ** attempt) * 5.0
                if attempt < 2:
                    time.sleep(max(2.0, min(90.0, wait_sec + 1.0)))
                    continue
                return False, 0.0, f"ListenBrainz HTTP {code}"
            return False, 0.0, f"ListenBrainz HTTP {code}"
        except Exception as exc:
            if attempt < 2:
                time.sleep(3.0 * (attempt + 1))
                continue
            return False, 0.0, redact_secrets(str(exc), [lb_token])[:160]
    return False, 0.0, "ListenBrainz request failed"


def _claim_next_warmup_job() -> dict | None:
    with db_tx() as conn:
        row = conn.execute(
            "SELECT * FROM lb_warmup_jobs WHERE status='queued' ORDER BY created_at ASC LIMIT 1"
        ).fetchone()
        if not row:
            return None
        conn.execute(
            "UPDATE lb_warmup_jobs SET status='running', started_at=? WHERE job_id=?",
            (time.time(), row["job_id"]),
        )
        return dict(row)


def _is_cancelled(job_id: str) -> bool:
    conn = get_conn()
    try:
        row = conn.execute("SELECT status FROM lb_warmup_jobs WHERE job_id=?", (job_id,)).fetchone()
        return (not row) or (row["status"] == "cancelled")
    finally:
        conn.close()


def _warmup_loop() -> None:
    while True:
        job_id = ""
        username = ""
        try:
            job = _claim_next_warmup_job()
            if not job:
                _WARMUP_EVENT.wait(timeout=4.0)
                _WARMUP_EVENT.clear()
                continue

            job_id = str(job["job_id"])
            job_uid = str(job["user_id"])
            username = str(job["username"])
            try:
                u = get_user(job_uid)
                if not u or not is_user_background_allowed(u):
                    with db_tx() as tx:
                        tx.execute(
                            "UPDATE lb_warmup_jobs SET status='cancelled', error=?, finished_at=? WHERE job_id=?",
                            ("Account SSO/background access disabled", time.time(), job_id),
                        )
                    log_msg(f"[LB-WARMUP {job_id}] Cancelled: account SSO/background access disabled", level="WARN", user=username)
                    continue
                lb_chk = validate_listenbrainz_token(
                    (u.get("lb_token") or "") if u else "",
                    lb_user=(u.get("lb_user") or "") if u else "",
                    user_id=job_uid,
                    decrypt_status=str((u or {}).get("lb_token_decrypt_status") or "empty"),
                )
                if lb_chk["status"] in ("missing", "decrypt_error", "invalid", "user_mismatch"):
                    with db_tx() as tx:
                        tx.execute(
                            "UPDATE lb_warmup_jobs SET status='error', error=?, finished_at=? WHERE job_id=?",
                            (lb_chk["detail"][:180], time.time(), job_id),
                        )
                    log_msg(f"[LB-WARMUP {job_id}] Aborted: {lb_chk['detail']}", level="ERROR", user=username)
                    continue
                if lb_chk["status"] == "unreachable":
                    log_msg(f"[LB-WARMUP {job_id}] {lb_chk['detail']}", level="WARN", user=username)
                lb_token = str((u or {}).get("lb_token") or "")

                log_msg(f"[LB-WARMUP {job_id}] Starting import ({job['total_items']} tracks, source={job['source']})", user=username)
                base_ts = int(time.time()) - 3600
                ts_cursor = 0
                fatal_err = ""

                while True:
                    if _is_cancelled(job_id):
                        log_msg(f"[LB-WARMUP {job_id}] Cancelled", user=username)
                        break
                    conn = get_conn()
                    try:
                        rows = conn.execute(
                            "SELECT id, artist, title, album FROM lb_warmup_items WHERE job_id=? AND status='pending' ORDER BY id ASC LIMIT ?",
                            (job_id, BATCH_SIZE),
                        ).fetchall()
                    finally:
                        conn.close()
                    if not rows:
                        break

                    payload_items: list[dict] = []
                    ids: list[int] = []
                    for r in rows:
                        ts_cursor += 1
                        meta = {"artist_name": str(r["artist"]), "track_name": str(r["title"])}
                        if r["album"]:
                            meta["release_name"] = str(r["album"])
                        payload_items.append({"listened_at": max(1, base_ts - ts_cursor * 240), "track_metadata": meta})
                        ids.append(int(r["id"]))

                    if _is_cancelled(job_id):
                        log_msg(f"[LB-WARMUP {job_id}] Cancelled before submitting batch", user=username)
                        break
                    u_chk = get_user(job_uid)
                    if not u_chk or not is_user_background_allowed(u_chk):
                        with db_tx() as tx:
                            tx.execute(
                                "UPDATE lb_warmup_jobs SET status='cancelled', error=?, finished_at=? WHERE job_id=?",
                                ("Account SSO/background access disabled", time.time(), job_id),
                            )
                        log_msg(f"[LB-WARMUP {job_id}] Cancelled mid-run: account SSO/background access disabled", level="WARN", user=username)
                        break
                    ok, wait_sec, err_msg = _submit_lb_batch(lb_token, payload_items)
                    last_label = f"{rows[-1]['artist']} - {rows[-1]['title']}"[:120]
                    placeholders = ",".join("?" for _ in ids)
                    with db_tx() as tx:
                        if ok:
                            tx.execute(f"UPDATE lb_warmup_items SET status='submitted' WHERE id IN ({placeholders})", ids)
                            tx.execute(
                                "UPDATE lb_warmup_jobs SET processed_items=processed_items+?, submitted_items=submitted_items+?, current_item=? WHERE job_id=?",
                                (len(ids), len(ids), last_label, job_id),
                            )
                        else:
                            tx.execute(f"UPDATE lb_warmup_items SET status='failed' WHERE id IN ({placeholders})", ids)
                            tx.execute(
                                "UPDATE lb_warmup_jobs SET processed_items=processed_items+?, failed_items=failed_items+?, current_item=?, error=? WHERE job_id=?",
                                (len(ids), len(ids), last_label, err_msg, job_id),
                            )
                    if not ok and "auth rejected" in err_msg.lower():
                        fatal_err = err_msg
                        break
                    if wait_sec > 0:
                        time.sleep(wait_sec)

                if not _is_cancelled(job_id):
                    conn_s = get_conn()
                    try:
                        srow = conn_s.execute(
                            "SELECT submitted_items, failed_items, total_items FROM lb_warmup_jobs WHERE job_id=?",
                            (job_id,),
                        ).fetchone()
                    finally:
                        conn_s.close()
                    sub_cnt = int(srow["submitted_items"] or 0) if srow else 0
                    fail_cnt = int(srow["failed_items"] or 0) if srow else 0
                    if fatal_err or (fail_cnt > 0 and sub_cnt == 0):
                        final_st = "error"
                    elif fail_cnt > 0 and sub_cnt > 0:
                        final_st = "partial_error"
                    else:
                        final_st = "done"
                    updated = 0
                    with db_tx() as tx:
                        cur = tx.execute(
                            "UPDATE lb_warmup_jobs SET status=?, finished_at=?, error=CASE WHEN ?='' THEN error ELSE ? END "
                            "WHERE job_id=? AND status='running'",
                            (final_st, time.time(), fatal_err, fatal_err, job_id),
                        )
                        updated = int(cur.rowcount or 0)
                    if updated:
                        log_msg(f"[LB-WARMUP {job_id}] Finished ({final_st}, ok={sub_cnt}, failed={fail_cnt})", user=username)
                    else:
                        log_msg(f"[LB-WARMUP {job_id}] Cancelled before final status write (submitted={sub_cnt})", user=username)
            except Exception as job_exc:
                safe_msg = redact_secrets(str(job_exc))[:180]
                log_msg(f"[LB-WARMUP {job_id}] Job error: {safe_msg}", level="ERROR", user=username)
                with contextlib.suppress(Exception):
                    with db_tx() as tx:
                        tx.execute(
                            "UPDATE lb_warmup_jobs SET status='error', error=?, finished_at=? WHERE job_id=? AND status='running'",
                            (safe_msg, time.time(), job_id),
                        )
        except Exception as exc:
            log_msg(f"[LB-WARMUP] Loop error: {exc}", level="ERROR")
            time.sleep(3.0)


def ensure_warmup_worker_started() -> None:
    global _WARMUP_STARTED, _WARMUP_THREAD
    with _WARMUP_LOCK:
        if not _WARMUP_STARTED or _WARMUP_THREAD is None or not _WARMUP_THREAD.is_alive():
            if not _WARMUP_STARTED:
                init_db()
                mark_interrupted_warmup_jobs()
            _WARMUP_THREAD = threading.Thread(target=_warmup_loop, daemon=True, name="dd-lb-warmup")
            _WARMUP_THREAD.start()
            _WARMUP_STARTED = True


def wake_warmup_worker() -> None:
    ensure_warmup_worker_started()
    _WARMUP_EVENT.set()
