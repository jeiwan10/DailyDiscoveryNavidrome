#!/usr/bin/env python3
import contextlib
import json
import os
import sqlite3
import time
from pathlib import Path
from typing import Iterator

from discovery_modules.config import DB_FILE, STATE_DIR, env_float, env_str
from discovery_modules.security import decrypt_secret, encrypt_secret


def get_conn() -> sqlite3.Connection:
    DB_FILE.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_FILE), timeout=30.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    conn.execute("PRAGMA busy_timeout=15000;")
    return conn


@contextlib.contextmanager
def db_tx() -> Iterator[sqlite3.Connection]:
    conn = get_conn()
    try:
        conn.execute("BEGIN IMMEDIATE;")
        yield conn
        conn.execute("COMMIT;")
    except Exception:
        with contextlib.suppress(sqlite3.Error):
            conn.execute("ROLLBACK;")
        raise
    finally:
        conn.close()


def init_db() -> None:
    conn = get_conn()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS users (
                username TEXT PRIMARY KEY,
                is_admin INTEGER NOT NULL DEFAULT 0,
                sso_enabled INTEGER NOT NULL DEFAULT 0,
                service_active INTEGER NOT NULL DEFAULT 1,
                lb_user TEXT NOT NULL DEFAULT '',
                lb_token_enc TEXT NOT NULL DEFAULT '',
                nd_token_enc TEXT NOT NULL DEFAULT '',
                nd_salt_enc TEXT NOT NULL DEFAULT '',
                quota_gb REAL NOT NULL DEFAULT 5.0,
                provider_priority_json TEXT NOT NULL DEFAULT '["yadal","yamdl","gamdl"]',
                weekly_playlists_enabled INTEGER NOT NULL DEFAULT 1,
                last_run_at REAL NOT NULL DEFAULT 0.0,
                last_run_status TEXT NOT NULL DEFAULT '',
                created_at REAL NOT NULL DEFAULT 0.0
            );

            CREATE TABLE IF NOT EXISTS user_storage (
                username TEXT PRIMARY KEY REFERENCES users(username) ON DELETE CASCADE,
                music_root TEXT NOT NULL DEFAULT '',
                discovery_dir TEXT NOT NULL DEFAULT '',
                various_dir TEXT NOT NULL DEFAULT '',
                various_albums_dir TEXT NOT NULL DEFAULT '',
                nextcloud_enabled INTEGER NOT NULL DEFAULT 0,
                nc_occ_cmd TEXT NOT NULL DEFAULT '',
                nc_path_music TEXT NOT NULL DEFAULT '',
                nc_path_discovery TEXT NOT NULL DEFAULT '',
                nc_path_various TEXT NOT NULL DEFAULT '',
                nc_path_various_albums TEXT NOT NULL DEFAULT '',
                dirs_confirmed INTEGER NOT NULL DEFAULT 0,
                updated_at REAL NOT NULL DEFAULT 0.0
            );

            CREATE TABLE IF NOT EXISTS mb_cache (
                mbid TEXT PRIMARY KEY,
                artist TEXT NOT NULL,
                title TEXT NOT NULL,
                isrcs_json TEXT NOT NULL DEFAULT '[]',
                updated_at REAL NOT NULL DEFAULT 0.0
            );

            CREATE TABLE IF NOT EXISTS mb_retry_queue (
                mbid TEXT PRIMARY KEY,
                retry_after REAL NOT NULL DEFAULT 0.0,
                retry_streak INTEGER NOT NULL DEFAULT 0,
                added_at REAL NOT NULL DEFAULT 0.0
            );

            CREATE TABLE IF NOT EXISTS playlist_state (
                username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
                slot_name TEXT NOT NULL,
                playlist_id TEXT NOT NULL DEFAULT '',
                last_updated REAL NOT NULL DEFAULT 0.0,
                track_count INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (username, slot_name)
            );

            CREATE TABLE IF NOT EXISTS blacklist (
                username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
                norm TEXT NOT NULL,
                created_at REAL NOT NULL DEFAULT 0.0,
                PRIMARY KEY (username, norm)
            );

            CREATE TABLE IF NOT EXISTS managed_files (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
                file_path TEXT NOT NULL UNIQUE,
                norm TEXT NOT NULL DEFAULT '',
                size_bytes INTEGER NOT NULL DEFAULT 0,
                source_provider TEXT NOT NULL DEFAULT '',
                created_at REAL NOT NULL DEFAULT 0.0
            );
            CREATE INDEX IF NOT EXISTS idx_managed_user ON managed_files(username, created_at);

            CREATE TABLE IF NOT EXISTS global_library_index (
                norm TEXT NOT NULL,
                artist_norm TEXT NOT NULL DEFAULT '',
                file_path TEXT NOT NULL PRIMARY KEY,
                dev_id INTEGER NOT NULL DEFAULT 0,
                size_bytes INTEGER NOT NULL DEFAULT 0,
                updated_at REAL NOT NULL DEFAULT 0.0
            );
            CREATE INDEX IF NOT EXISTS idx_global_norm ON global_library_index(norm);

            CREATE TABLE IF NOT EXISTS jobs_queue (
                job_id TEXT PRIMARY KEY,
                username TEXT NOT NULL,
                job_type TEXT NOT NULL,
                payload_json TEXT NOT NULL DEFAULT '{}',
                status TEXT NOT NULL DEFAULT 'queued',
                created_at REAL NOT NULL DEFAULT 0.0,
                started_at REAL NOT NULL DEFAULT 0.0,
                finished_at REAL NOT NULL DEFAULT 0.0,
                result_json TEXT NOT NULL DEFAULT '{}',
                error TEXT NOT NULL DEFAULT ''
            );
            CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs_queue(status, created_at);
            """
        )
    finally:
        conn.close()


def get_setting(key: str, default: str = "") -> str:
    conn = get_conn()
    try:
        row = conn.execute("SELECT value FROM app_settings WHERE key=?", (key,)).fetchone()
        return str(row["value"]) if row else default
    finally:
        conn.close()


def set_setting(key: str, value: str) -> None:
    with db_tx() as conn:
        conn.execute(
            "INSERT INTO app_settings(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )


def ensure_user(
    username: str,
    *,
    is_admin: bool | None = None,
    sso_enabled: bool | None = None,
    nd_token: str | None = None,
    nd_salt: str | None = None,
) -> dict:
    now = time.time()
    default_quota = env_float("DEFAULT_USER_QUOTA_GB", 5.0)
    default_prio = json.dumps([p.strip() for p in env_str("PROVIDER_PRIORITY", "yadal,yamdl,gamdl").split(",") if p.strip()])
    with db_tx() as conn:
        row = conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        if not row:
            conn.execute(
                """
                INSERT INTO users(
                    username, is_admin, sso_enabled, service_active,
                    lb_user, lb_token_enc, nd_token_enc, nd_salt_enc,
                    quota_gb, provider_priority_json, weekly_playlists_enabled, created_at
                ) VALUES (?, ?, ?, 1, '', '', ?, ?, ?, ?, 1, ?)
                """,
                (
                    username,
                    1 if is_admin else 0,
                    1 if (sso_enabled or is_admin) else 0,
                    encrypt_secret(nd_token or ""),
                    encrypt_secret(nd_salt or ""),
                    default_quota,
                    default_prio,
                    now,
                ),
            )
            conn.execute(
                "INSERT OR IGNORE INTO user_storage(username, updated_at) VALUES (?, ?)",
                (username, now),
            )
        else:
            updates: list[str] = []
            params: list[object] = []
            if is_admin is not None:
                updates.append("is_admin=?")
                params.append(1 if is_admin else 0)
            if sso_enabled is not None:
                updates.append("sso_enabled=?")
                params.append(1 if sso_enabled else 0)
            if nd_token is not None:
                updates.append("nd_token_enc=?")
                params.append(encrypt_secret(nd_token))
            if nd_salt is not None:
                updates.append("nd_salt_enc=?")
                params.append(encrypt_secret(nd_salt))
            if updates:
                params.append(username)
                conn.execute(f"UPDATE users SET {', '.join(updates)} WHERE username=?", params)
        row = conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        return dict(row)


def get_user(username: str) -> dict | None:
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        if not row:
            return None
        d = dict(row)
        d["lb_token"] = decrypt_secret(d.get("lb_token_enc") or "")
        d["nd_token"] = decrypt_secret(d.get("nd_token_enc") or "")
        d["nd_salt"] = decrypt_secret(d.get("nd_salt_enc") or "")
        with contextlib.suppress(Exception):
            d["provider_priority"] = json.loads(d.get("provider_priority_json") or '["yadal","yamdl","gamdl"]')
        if not isinstance(d.get("provider_priority"), list):
            d["provider_priority"] = ["yadal", "yamdl", "gamdl"]
        return d
    finally:
        conn.close()


def list_users() -> list[dict]:
    conn = get_conn()
    try:
        rows = conn.execute("SELECT * FROM users ORDER BY is_admin DESC, username ASC").fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def update_user_profile(
    username: str,
    *,
    service_active: bool | None = None,
    lb_user: str | None = None,
    lb_token: str | None = None,
    provider_priority: list[str] | None = None,
    weekly_playlists_enabled: bool | None = None,
    quota_gb: float | None = None,
    sso_enabled: bool | None = None,
    last_run_at: float | None = None,
    last_run_status: str | None = None,
) -> None:
    updates: list[str] = []
    params: list[object] = []
    if service_active is not None:
        updates.append("service_active=?")
        params.append(1 if service_active else 0)
    if lb_user is not None:
        updates.append("lb_user=?")
        params.append(lb_user.strip())
    if lb_token is not None:
        updates.append("lb_token_enc=?")
        params.append(encrypt_secret(lb_token.strip()))
    if provider_priority is not None:
        updates.append("provider_priority_json=?")
        params.append(json.dumps(provider_priority))
    if weekly_playlists_enabled is not None:
        updates.append("weekly_playlists_enabled=?")
        params.append(1 if weekly_playlists_enabled else 0)
    if quota_gb is not None:
        updates.append("quota_gb=?")
        params.append(float(quota_gb))
    if sso_enabled is not None:
        updates.append("sso_enabled=?")
        params.append(1 if sso_enabled else 0)
    if last_run_at is not None:
        updates.append("last_run_at=?")
        params.append(float(last_run_at))
    if last_run_status is not None:
        updates.append("last_run_status=?")
        params.append(last_run_status)
    if not updates:
        return
    params.append(username)
    with db_tx() as conn:
        conn.execute(f"UPDATE users SET {', '.join(updates)} WHERE username=?", params)


def get_user_storage(username: str) -> dict:
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM user_storage WHERE username=?", (username,)).fetchone()
        return dict(row) if row else {}
    finally:
        conn.close()


def upsert_user_storage(username: str, **fields: object) -> None:
    allowed = {
        "music_root", "discovery_dir", "various_dir", "various_albums_dir",
        "nextcloud_enabled", "nc_occ_cmd", "nc_path_music", "nc_path_discovery",
        "nc_path_various", "nc_path_various_albums", "dirs_confirmed",
    }
    clean = {k: v for k, v in fields.items() if k in allowed}
    clean["updated_at"] = time.time()
    cols = ["username"] + list(clean.keys())
    vals = [username] + list(clean.values())
    placeholders = ", ".join(["?"] * len(cols))
    updates = ", ".join(f"{k}=excluded.{k}" for k in clean)
    with db_tx() as conn:
        conn.execute(
            f"INSERT INTO user_storage({', '.join(cols)}) VALUES({placeholders}) "
            f"ON CONFLICT(username) DO UPDATE SET {updates}",
            vals,
        )


def get_mb_cache_entry(mbid: str) -> dict | None:
    conn = get_conn()
    try:
        row = conn.execute("SELECT artist, title, isrcs_json FROM mb_cache WHERE mbid=?", (mbid,)).fetchone()
        if not row:
            return None
        return {
            "artist": row["artist"],
            "title": row["title"],
            "isrcs": json.loads(row["isrcs_json"] or "[]"),
        }
    finally:
        conn.close()


def get_mb_cache_bulk(mbids: list[str]) -> dict[str, dict]:
    if not mbids:
        return {}
    conn = get_conn()
    try:
        out: dict[str, dict] = {}
        for start in range(0, len(mbids), 500):
            chunk = mbids[start:start + 500]
            q = ",".join("?" for _ in chunk)
            rows = conn.execute(
                f"SELECT mbid, artist, title, isrcs_json FROM mb_cache WHERE mbid IN ({q})",
                chunk,
            ).fetchall()
            for r in rows:
                out[r["mbid"]] = {
                    "artist": r["artist"],
                    "title": r["title"],
                    "isrcs": json.loads(r["isrcs_json"] or "[]"),
                }
        return out
    finally:
        conn.close()


def count_mb_cache() -> int:
    conn = get_conn()
    try:
        row = conn.execute("SELECT COUNT(*) AS c FROM mb_cache").fetchone()
        return int(row["c"]) if row else 0
    finally:
        conn.close()


def put_mb_cache_entries(entries: dict[str, dict]) -> None:
    if not entries:
        return
    now = time.time()
    with db_tx() as conn:
        conn.executemany(
            "INSERT INTO mb_cache(mbid, artist, title, isrcs_json, updated_at) VALUES(?, ?, ?, ?, ?) "
            "ON CONFLICT(mbid) DO UPDATE SET artist=excluded.artist, title=excluded.title, isrcs_json=excluded.isrcs_json, updated_at=excluded.updated_at",
            [
                (mbid, v["artist"], v["title"], json.dumps(v.get("isrcs") or []), now)
                for mbid, v in entries.items()
                if v.get("artist") and v.get("title")
            ],
        )


def get_mb_retry_queue() -> dict:
    conn = get_conn()
    try:
        rows = conn.execute("SELECT mbid, retry_after, retry_streak FROM mb_retry_queue ORDER BY added_at ASC").fetchall()
        if not rows:
            return {"retry_after": 0.0, "retry_streak": 0, "mbids": []}
        return {
            "retry_after": max(float(r["retry_after"]) for r in rows),
            "retry_streak": max(int(r["retry_streak"]) for r in rows),
            "mbids": [str(r["mbid"]) for r in rows],
        }
    finally:
        conn.close()


def set_mb_retry_queue(mbids: list[str], retry_after: float = 0.0, retry_streak: int = 0) -> None:
    now = time.time()
    with db_tx() as conn:
        conn.execute("DELETE FROM mb_retry_queue")
        if mbids:
            conn.executemany(
                "INSERT INTO mb_retry_queue(mbid, retry_after, retry_streak, added_at) VALUES (?, ?, ?, ?)",
                [(m, retry_after, retry_streak, now) for m in mbids],
            )


def get_playlist_state(username: str) -> dict[str, dict]:
    conn = get_conn()
    try:
        rows = conn.execute("SELECT * FROM playlist_state WHERE username=?", (username,)).fetchall()
        return {r["slot_name"]: dict(r) for r in rows}
    finally:
        conn.close()


def upsert_playlist_state(username: str, slot_name: str, playlist_id: str, track_count: int) -> None:
    with db_tx() as conn:
        conn.execute(
            "INSERT INTO playlist_state(username, slot_name, playlist_id, last_updated, track_count) VALUES(?, ?, ?, ?, ?) "
            "ON CONFLICT(username, slot_name) DO UPDATE SET playlist_id=excluded.playlist_id, last_updated=excluded.last_updated, track_count=excluded.track_count",
            (username, slot_name, playlist_id, time.time(), track_count),
        )


def get_blacklist(username: str) -> set[str]:
    conn = get_conn()
    try:
        rows = conn.execute("SELECT norm FROM blacklist WHERE username=?", (username,)).fetchall()
        return {r["norm"] for r in rows}
    finally:
        conn.close()


def add_blacklist(username: str, norms: set[str]) -> None:
    if not norms:
        return
    now = time.time()
    with db_tx() as conn:
        conn.executemany(
            "INSERT OR IGNORE INTO blacklist(username, norm, created_at) VALUES (?, ?, ?)",
            [(username, n, now) for n in norms if n],
        )


def register_managed_file(username: str, file_path: Path, norm: str, provider: str) -> None:
    resolved = str(file_path.resolve())
    size = file_path.stat().st_size if file_path.exists() else 0
    with db_tx() as conn:
        conn.execute(
            "INSERT INTO managed_files(username, file_path, norm, size_bytes, source_provider, created_at) VALUES(?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(file_path) DO UPDATE SET username=excluded.username, norm=excluded.norm, size_bytes=excluded.size_bytes",
            (username, resolved, norm, size, provider, time.time()),
        )


def is_managed_file(username: str, file_path: Path) -> bool:
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT 1 FROM managed_files WHERE username=? AND file_path=?",
            (username, str(file_path.resolve())),
        ).fetchone()
        return row is not None
    finally:
        conn.close()


def list_managed_files_fifo(username: str) -> list[dict]:
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM managed_files WHERE username=? ORDER BY created_at ASC",
            (username,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def unregister_managed_file(file_path: Path) -> None:
    with db_tx() as conn:
        conn.execute("DELETE FROM managed_files WHERE file_path=?", (str(file_path.resolve()),))


def enqueue_job(job_id: str, username: str, job_type: str, payload: dict) -> None:
    with db_tx() as conn:
        conn.execute(
            "INSERT INTO jobs_queue(job_id, username, job_type, payload_json, status, created_at) VALUES(?, ?, ?, ?, 'queued', ?)",
            (job_id, username, job_type, json.dumps(payload, ensure_ascii=False), time.time()),
        )


def get_job(job_id: str) -> dict | None:
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM jobs_queue WHERE job_id=?", (job_id,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def list_jobs(username: str | None = None, limit: int = 30) -> list[dict]:
    conn = get_conn()
    try:
        if username:
            rows = conn.execute(
                "SELECT * FROM jobs_queue WHERE username=? ORDER BY created_at DESC LIMIT ?",
                (username, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM jobs_queue ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def claim_next_job() -> dict | None:
    with db_tx() as conn:
        row = conn.execute(
            "SELECT * FROM jobs_queue WHERE status='queued' ORDER BY created_at ASC LIMIT 1"
        ).fetchone()
        if not row:
            return None
        conn.execute(
            "UPDATE jobs_queue SET status='running', started_at=? WHERE job_id=?",
            (time.time(), row["job_id"]),
        )
        return dict(row)


def finish_job(job_id: str, status: str, result: dict | None = None, error: str = "") -> None:
    with db_tx() as conn:
        conn.execute(
            "UPDATE jobs_queue SET status=?, finished_at=?, result_json=?, error=? WHERE job_id=?",
            (status, time.time(), json.dumps(result or {}, ensure_ascii=False), error, job_id),
        )


def migrate_legacy_json_if_needed(admin_username: str = "") -> None:
    init_db()
    admin_user = admin_username or env_str("ND_USER", "admin")
    ensure_user(
        admin_user,
        is_admin=True,
        sso_enabled=True,
        nd_token=env_str("ND_TOKEN", ""),
        nd_salt=env_str("ND_SALT", ""),
    )

    if get_setting("legacy_migrated") == "1":
        return

    # Migrate admin env storage & LB settings if not yet populated
    storage = get_user_storage(admin_user)
    if not storage.get("music_root"):
        upsert_user_storage(
            admin_user,
            music_root=env_str("MUSIC_ROOT", "/srv/music"),
            discovery_dir=env_str("DISCOVERY_DIR", "/srv/music/DailyDiscovery"),
            various_dir=env_str("VARIOUS_DIR", "/srv/music/Various"),
            various_albums_dir=env_str("VARIOUS_ALBUMS_DIR", "/srv/music/Various Albums"),
            nextcloud_enabled=1 if env_str("NEXTCLOUD_ENABLED", "0") == "1" else 0,
            nc_occ_cmd=env_str("NEXTCLOUD_OCC_CMD", ""),
            nc_path_music=env_str("NC_PATH_MUSIC", ""),
            nc_path_discovery=env_str("NC_PATH_DISCOVERY", ""),
            nc_path_various=env_str("NC_PATH_VARIOUS", ""),
            nc_path_various_albums=env_str("NC_PATH_VARIOUS_ALBUMS", ""),
            dirs_confirmed=1,
        )
    admin_row = get_user(admin_user)
    if admin_row and not admin_row.get("lb_user") and env_str("LISTENBRAINZ_USER"):
        update_user_profile(
            admin_user,
            lb_user=env_str("LISTENBRAINZ_USER"),
            lb_token=env_str("LISTENBRAINZ_TOKEN"),
        )

    # 1. mb_cache.json
    mb_cache_path = Path(os.getenv("MB_CACHE_FILE") or str(STATE_DIR / "mb_cache.json"))
    if mb_cache_path.exists():
        with contextlib.suppress(Exception):
            raw = json.loads(mb_cache_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                put_mb_cache_entries({str(k): v for k, v in raw.items() if isinstance(v, dict)})
            mb_cache_path.rename(mb_cache_path.with_suffix(".json.migrated.bak"))

    # 2. mb_retry_queue.json
    queue_path = Path(os.getenv("RETRY_QUEUE_FILE") or str(STATE_DIR / "mb_retry_queue.json"))
    if queue_path.exists():
        with contextlib.suppress(Exception):
            q = json.loads(queue_path.read_text(encoding="utf-8"))
            if isinstance(q, dict) and q.get("mbids"):
                set_mb_retry_queue(
                    [str(x) for x in q["mbids"] if x],
                    retry_after=float(q.get("retry_after", 0.0)),
                    retry_streak=int(q.get("retry_streak", 0)),
                )
            queue_path.rename(queue_path.with_suffix(".json.migrated.bak"))

    # 3. discovery_state.json
    state_path = Path(os.getenv("STATE_FILE") or str(STATE_DIR / "discovery_state.json"))
    if state_path.exists():
        with contextlib.suppress(Exception):
            st = json.loads(state_path.read_text(encoding="utf-8"))
            if isinstance(st, dict):
                for slot, info in (st.get("playlists") or {}).items():
                    if isinstance(info, dict):
                        upsert_playlist_state(
                            admin_user,
                            str(slot),
                            str(info.get("id") or ""),
                            int(info.get("count") or 0),
                        )
                if "session_index" in st:
                    set_setting(f"yadal_session_idx:{admin_user}", str(int(st["session_index"])))
            state_path.rename(state_path.with_suffix(".json.migrated.bak"))

    # 4. discovery_blacklist.json
    bl_path = Path(os.getenv("BLACKLIST_FILE") or str(STATE_DIR / "discovery_blacklist.json"))
    if bl_path.exists():
        with contextlib.suppress(Exception):
            bl = json.loads(bl_path.read_text(encoding="utf-8"))
            if isinstance(bl, list):
                add_blacklist(admin_user, {str(x) for x in bl if x})
            bl_path.rename(bl_path.with_suffix(".json.migrated.bak"))

    set_setting("legacy_migrated", "1")
