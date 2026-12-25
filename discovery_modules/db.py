#!/usr/bin/env python3
import contextlib
import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import time
import uuid
from pathlib import Path
from typing import Any, Iterator

from discovery_modules.config import DB_FILE, SCRIPT_DIR, STATE_DIR, env_float, env_int, env_str
from discovery_modules.logger import log_msg
from discovery_modules.security import (
    decrypt_secret,
    encrypt_secret,
    get_user_state_dir,
    legacy_safe_username,
    write_encrypted_bytes,
)


def get_conn() -> sqlite3.Connection:
    DB_FILE.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_FILE), timeout=30.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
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
        conn.execute("PRAGMA journal_mode=WAL;")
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
                ui_lang TEXT NOT NULL DEFAULT '',
                ui_theme TEXT NOT NULL DEFAULT '',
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
                nc_occ_profile TEXT NOT NULL DEFAULT '',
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
                target_path TEXT NOT NULL DEFAULT '',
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

            CREATE TABLE IF NOT EXISTS local_auth (
                username TEXT PRIMARY KEY,
                password_hash TEXT NOT NULL,
                is_admin INTEGER NOT NULL DEFAULT 0,
                must_change INTEGER NOT NULL DEFAULT 0,
                created_at REAL NOT NULL DEFAULT 0.0,
                updated_at REAL NOT NULL DEFAULT 0.0
            );

            CREATE TABLE IF NOT EXISTS local_sessions (
                token_hash TEXT PRIMARY KEY,
                username TEXT NOT NULL REFERENCES local_auth(username) ON DELETE CASCADE,
                created_at REAL NOT NULL DEFAULT 0.0,
                expires_at REAL NOT NULL DEFAULT 0.0,
                last_seen_at REAL NOT NULL DEFAULT 0.0,
                user_agent TEXT NOT NULL DEFAULT ''
            );
            CREATE INDEX IF NOT EXISTS idx_local_sess_exp ON local_sessions(expires_at);

            CREATE TABLE IF NOT EXISTS lb_warmup_jobs (
                job_id TEXT PRIMARY KEY,
                username TEXT NOT NULL,
                source TEXT NOT NULL DEFAULT 'text',
                status TEXT NOT NULL DEFAULT 'queued',
                total_items INTEGER NOT NULL DEFAULT 0,
                processed_items INTEGER NOT NULL DEFAULT 0,
                submitted_items INTEGER NOT NULL DEFAULT 0,
                skipped_items INTEGER NOT NULL DEFAULT 0,
                failed_items INTEGER NOT NULL DEFAULT 0,
                current_item TEXT NOT NULL DEFAULT '',
                error TEXT NOT NULL DEFAULT '',
                created_at REAL NOT NULL DEFAULT 0.0,
                started_at REAL NOT NULL DEFAULT 0.0,
                finished_at REAL NOT NULL DEFAULT 0.0
            );
            CREATE INDEX IF NOT EXISTS idx_lb_warmup_status ON lb_warmup_jobs(status, created_at);

            CREATE TABLE IF NOT EXISTS lb_warmup_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id TEXT NOT NULL REFERENCES lb_warmup_jobs(job_id) ON DELETE CASCADE,
                artist TEXT NOT NULL,
                title TEXT NOT NULL,
                album TEXT NOT NULL DEFAULT '',
                dedup_key TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at REAL NOT NULL DEFAULT 0.0
            );
            CREATE UNIQUE INDEX IF NOT EXISTS idx_lb_warmup_item_dedup ON lb_warmup_items(job_id, dedup_key);
            CREATE INDEX IF NOT EXISTS idx_lb_warmup_item_status ON lb_warmup_items(job_id, status);
            """
        )
        mf_cols = {r["name"] for r in conn.execute("PRAGMA table_info(managed_files)").fetchall()}
        if "target_path" not in mf_cols:
            conn.execute("ALTER TABLE managed_files ADD COLUMN target_path TEXT NOT NULL DEFAULT '';")
        u_cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)").fetchall()}
        if "ui_lang" not in u_cols:
            conn.execute("ALTER TABLE users ADD COLUMN ui_lang TEXT NOT NULL DEFAULT '';")
        if "ui_theme" not in u_cols:
            conn.execute("ALTER TABLE users ADD COLUMN ui_theme TEXT NOT NULL DEFAULT '';")
        if "pl_total_tracks" not in u_cols:
            conn.execute("ALTER TABLE users ADD COLUMN pl_total_tracks INTEGER;")
        if "pl_max_per_artist" not in u_cols:
            conn.execute("ALTER TABLE users ADD COLUMN pl_max_per_artist INTEGER;")
        if "pl_local_pct" not in u_cols:
            conn.execute("ALTER TABLE users ADD COLUMN pl_local_pct INTEGER;")
        if "weekly_download_missing" not in u_cols:
            conn.execute("ALTER TABLE users ADD COLUMN weekly_download_missing INTEGER NOT NULL DEFAULT 1;")
        if "user_id" not in u_cols:
            conn.execute("ALTER TABLE users ADD COLUMN user_id TEXT NOT NULL DEFAULT '';")
        if "auth_version" not in u_cols:
            conn.execute("ALTER TABLE users ADD COLUMN auth_version INTEGER NOT NULL DEFAULT 1;")
        if "yamdl_lossy_policy" not in u_cols:
            conn.execute("ALTER TABLE users ADD COLUMN yamdl_lossy_policy TEXT NOT NULL DEFAULT 'auto';")
        missing_uid_rows = conn.execute("SELECT username FROM users WHERE user_id='' OR user_id IS NULL").fetchall()
        for mu_r in missing_uid_rows:
            conn.execute("UPDATE users SET user_id=? WHERE username=?", (uuid.uuid4().hex, mu_r["username"]))

        la_cols = {r["name"] for r in conn.execute("PRAGMA table_info(local_auth)").fetchall()}
        if la_cols and "auth_version" not in la_cols:
            conn.execute("ALTER TABLE local_auth ADD COLUMN auth_version INTEGER NOT NULL DEFAULT 1;")

        us_cols = {r["name"] for r in conn.execute("PRAGMA table_info(user_storage)").fetchall()}
        if "nc_occ_profile" not in us_cols:
            conn.execute("ALTER TABLE user_storage ADD COLUMN nc_occ_profile TEXT NOT NULL DEFAULT '';")
        jq_cols = {r["name"] for r in conn.execute("PRAGMA table_info(jobs_queue)").fetchall()}
        if "progress_pct" not in jq_cols:
            conn.execute("ALTER TABLE jobs_queue ADD COLUMN progress_pct REAL NOT NULL DEFAULT 0.0;")
        if "progress_stage" not in jq_cols:
            conn.execute("ALTER TABLE jobs_queue ADD COLUMN progress_stage TEXT NOT NULL DEFAULT '';")
        if "progress_detail" not in jq_cols:
            conn.execute("ALTER TABLE jobs_queue ADD COLUMN progress_detail TEXT NOT NULL DEFAULT '';")
        if "cancel_requested" not in jq_cols:
            conn.execute("ALTER TABLE jobs_queue ADD COLUMN cancel_requested INTEGER NOT NULL DEFAULT 0;")
        with contextlib.suppress(sqlite3.IntegrityError):
            conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_lb_warmup_one_active "
                "ON lb_warmup_jobs(username) WHERE status IN ('queued', 'running');"
            )
        gli_cols = {r["name"] for r in conn.execute("PRAGMA table_info(global_library_index)").fetchall()}
        if "username" not in gli_cols:
            conn.execute("ALTER TABLE global_library_index ADD COLUMN username TEXT NOT NULL DEFAULT '';")
        if "music_root" not in gli_cols:
            conn.execute("ALTER TABLE global_library_index ADD COLUMN music_root TEXT NOT NULL DEFAULT '';")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_global_user_norm ON global_library_index(username, norm);")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS job_files ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "job_id TEXT NOT NULL, "
            "username TEXT NOT NULL, "
            "file_path TEXT NOT NULL, "
            "dev_id INTEGER NOT NULL DEFAULT 0, "
            "inode INTEGER NOT NULL DEFAULT 0, "
            "size_bytes INTEGER NOT NULL DEFAULT 0, "
            "mtime_ns INTEGER NOT NULL DEFAULT 0, "
            "sha256_prefix TEXT NOT NULL DEFAULT '', "
            "created_at REAL NOT NULL DEFAULT 0.0, "
            "UNIQUE(job_id, file_path));"
        )
        jf_cols = {r["name"] for r in conn.execute("PRAGMA table_info(job_files)").fetchall()}
        if "dev_id" not in jf_cols:
            conn.execute("ALTER TABLE job_files ADD COLUMN dev_id INTEGER NOT NULL DEFAULT 0;")
        if "inode" not in jf_cols:
            conn.execute("ALTER TABLE job_files ADD COLUMN inode INTEGER NOT NULL DEFAULT 0;")
        if "size_bytes" not in jf_cols:
            conn.execute("ALTER TABLE job_files ADD COLUMN size_bytes INTEGER NOT NULL DEFAULT 0;")
        if "mtime_ns" not in jf_cols:
            conn.execute("ALTER TABLE job_files ADD COLUMN mtime_ns INTEGER NOT NULL DEFAULT 0;")
        if "sha256_prefix" not in jf_cols:
            conn.execute("ALTER TABLE job_files ADD COLUMN sha256_prefix TEXT NOT NULL DEFAULT '';")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_job_files_job ON job_files(job_id);")

        conn.execute(
            "CREATE TABLE IF NOT EXISTS revoked_tokens ("
            "token_hash TEXT PRIMARY KEY, "
            "expires_at REAL NOT NULL DEFAULT 0.0, "
            "revoked_at REAL NOT NULL DEFAULT 0.0);"
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_revoked_exp ON revoked_tokens(expires_at);")

        conn.execute(
            "CREATE TABLE IF NOT EXISTS playlist_schedule_batches ("
            "batch_id TEXT PRIMARY KEY, "
            "pending_users_json TEXT NOT NULL DEFAULT '[]', "
            "enqueued_users_json TEXT NOT NULL DEFAULT '[]', "
            "failed_users_json TEXT NOT NULL DEFAULT '[]', "
            "started_at REAL NOT NULL DEFAULT 0.0, "
            "completed_at REAL NOT NULL DEFAULT 0.0);"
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


def set_setting(key: str, value: str, *, conn: sqlite3.Connection | None = None) -> None:
    sql = (
        "INSERT INTO app_settings(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value"
    )
    if conn is not None:
        conn.execute(sql, (key, value))
        return
    with db_tx() as tx_conn:
        tx_conn.execute(sql, (key, value))


def get_system_nd_creds() -> tuple[str, str, str]:
    """Returns (nd_user, nd_token, nd_salt) from SQLite app_settings, falling back to .env."""
    sys_u = get_setting("system_nd_user", "").strip()
    sys_t_enc = get_setting("system_nd_token_enc", "").strip()
    sys_s_enc = get_setting("system_nd_salt_enc", "").strip()
    if sys_u and sys_t_enc and sys_s_enc:
        tok = decrypt_secret(sys_t_enc, "")
        salt = decrypt_secret(sys_s_enc, "")
        if tok and salt:
            return sys_u, tok, salt
    return env_str("ND_USER", ""), env_str("ND_TOKEN", ""), env_str("ND_SALT", "")


def set_system_nd_creds(nd_user: str, nd_token: str, nd_salt: str, *, only_if_unset_or_same: bool = False) -> bool:
    """Stores system Subsonic scan credentials encrypted in SQLite app_settings."""
    u = (nd_user or "").strip()
    if not (u and nd_token and nd_salt):
        return False
    with db_tx() as conn:
        if only_if_unset_or_same:
            row = conn.execute("SELECT value FROM app_settings WHERE key='system_nd_user'").fetchone()
            cur_u = str(row["value"]).strip() if row else ""
            if cur_u and cur_u != u:
                return False
        set_setting("system_nd_user", u, conn=conn)
        set_setting("system_nd_token_enc", encrypt_secret(nd_token, ""), conn=conn)
        set_setting("system_nd_salt_enc", encrypt_secret(nd_salt, ""), conn=conn)
    return True


def ensure_user(
    username: str,
    *,
    is_admin: bool | None = None,
    sso_enabled: bool | None = None,
    nd_token: str | None = None,
    nd_salt: str | None = None,
    clear_nd_creds: bool = False,
    conn: sqlite3.Connection | None = None,
) -> dict:
    now = time.time()
    default_quota = env_float("DEFAULT_USER_QUOTA_GB", 5.0)
    default_prio = json.dumps([p.strip() for p in env_str("PROVIDER_PRIORITY", "yadal,yamdl,gamdl").split(",") if p.strip()])

    def _run(c: sqlite3.Connection) -> dict:
        row = c.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        if not row:
            c.execute(
                """
                INSERT INTO users(
                    username, user_id, auth_version, yamdl_lossy_policy, is_admin, sso_enabled, service_active,
                    lb_user, lb_token_enc, nd_token_enc, nd_salt_enc,
                    quota_gb, provider_priority_json, weekly_playlists_enabled, ui_lang, ui_theme, created_at
                ) VALUES (?, ?, 1, 'auto', ?, ?, ?, '', '', ?, ?, ?, ?, 1, '', '', ?)
                """,
                (
                    username,
                    uuid.uuid4().hex,
                    1 if is_admin else 0,
                    1 if (sso_enabled or is_admin) else 0,
                    1 if is_admin else 0,
                    encrypt_secret(nd_token or "", username),
                    encrypt_secret(nd_salt or "", username),
                    default_quota,
                    default_prio,
                    now,
                ),
            )
            c.execute(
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
            if clear_nd_creds:
                updates.append("nd_token_enc=?")
                params.append("")
                updates.append("nd_salt_enc=?")
                params.append("")
            else:
                if nd_token is not None:
                    updates.append("nd_token_enc=?")
                    params.append(encrypt_secret(nd_token, username))
                if nd_salt is not None:
                    updates.append("nd_salt_enc=?")
                    params.append(encrypt_secret(nd_salt, username))
            if updates:
                params.append(username)
                c.execute(f"UPDATE users SET {', '.join(updates)} WHERE username=?", params)
        row = c.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        return dict(row)

    if conn is not None:
        return _run(conn)
    with db_tx() as tx_conn:
        return _run(tx_conn)


def get_user(username: str) -> dict | None:
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        if not row:
            return None
        d = dict(row)
        d["lb_token"] = decrypt_secret(d.get("lb_token_enc") or "", username)
        d["nd_token"] = decrypt_secret(d.get("nd_token_enc") or "", username)
        d["nd_salt"] = decrypt_secret(d.get("nd_salt_enc") or "", username)
        d["quota_gb"] = float(d["quota_gb"]) if d.get("quota_gb") is not None else 5.0
        d["ui_lang"] = (d.get("ui_lang") or "").strip()
        d["ui_theme"] = (d.get("ui_theme") or "").strip()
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
        out = []
        for r in rows:
            d = dict(r)
            d["quota_gb"] = float(d["quota_gb"]) if d.get("quota_gb") is not None else 5.0
            d["ui_lang"] = (d.get("ui_lang") or "").strip()
            d["ui_theme"] = (d.get("ui_theme") or "").strip()
            out.append(d)
        return out
    finally:
        conn.close()


_UNSET = object()


def update_user_profile(
    username: str,
    *,
    service_active: bool | None = None,
    lb_user: str | None = None,
    lb_token: str | None = None,
    provider_priority: list[str] | None = None,
    weekly_playlists_enabled: bool | None = None,
    weekly_download_missing: bool | None = None,
    quota_gb: float | None = None,
    sso_enabled: bool | None = None,
    ui_lang: str | None = None,
    ui_theme: str | None = None,
    last_run_at: float | None = None,
    last_run_status: str | None = None,
    pl_total_tracks: object = _UNSET,
    pl_max_per_artist: object = _UNSET,
    pl_local_pct: object = _UNSET,
    conn: sqlite3.Connection | None = None,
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
        params.append(encrypt_secret(lb_token.strip(), username))
    if provider_priority is not None:
        updates.append("provider_priority_json=?")
        params.append(json.dumps(provider_priority))
    if weekly_playlists_enabled is not None:
        updates.append("weekly_playlists_enabled=?")
        params.append(1 if weekly_playlists_enabled else 0)
    if weekly_download_missing is not None:
        updates.append("weekly_download_missing=?")
        params.append(1 if weekly_download_missing else 0)
    if quota_gb is not None:
        updates.append("quota_gb=?")
        params.append(float(quota_gb))
    if sso_enabled is not None:
        updates.append("sso_enabled=?")
        params.append(1 if sso_enabled else 0)
    if ui_lang is not None:
        updates.append("ui_lang=?")
        params.append(ui_lang.strip().lower())
    if ui_theme is not None:
        updates.append("ui_theme=?")
        params.append(ui_theme.strip().lower())
    if last_run_at is not None:
        updates.append("last_run_at=?")
        params.append(float(last_run_at))
    if last_run_status is not None:
        updates.append("last_run_status=?")
        params.append(last_run_status)
    if pl_total_tracks is not _UNSET:
        updates.append("pl_total_tracks=?")
        params.append(None if pl_total_tracks is None else int(pl_total_tracks))
    if pl_max_per_artist is not _UNSET:
        updates.append("pl_max_per_artist=?")
        params.append(None if pl_max_per_artist is None else int(pl_max_per_artist))
    if pl_local_pct is not _UNSET:
        updates.append("pl_local_pct=?")
        params.append(None if pl_local_pct is None else int(pl_local_pct))
    if not updates:
        return
    params.append(username)
    if conn is not None:
        conn.execute(f"UPDATE users SET {', '.join(updates)} WHERE username=?", params)
        return
    with db_tx() as tx_conn:
        tx_conn.execute(f"UPDATE users SET {', '.join(updates)} WHERE username=?", params)


def get_user_storage(username: str) -> dict:
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM user_storage WHERE username=?", (username,)).fetchone()
        return dict(row) if row else {}
    finally:
        conn.close()


def upsert_user_storage(username: str, *, conn: sqlite3.Connection | None = None, **fields: object) -> None:
    allowed = {
        "music_root", "discovery_dir", "various_dir", "various_albums_dir",
        "nextcloud_enabled", "nc_occ_cmd", "nc_occ_profile", "nc_path_music", "nc_path_discovery",
        "nc_path_various", "nc_path_various_albums", "dirs_confirmed",
    }
    clean = {k: v for k, v in fields.items() if k in allowed}
    clean["updated_at"] = time.time()
    cols = ["username"] + list(clean.keys())
    vals = [username] + list(clean.values())
    placeholders = ", ".join(["?"] * len(cols))
    updates = ", ".join(f"{k}=excluded.{k}" for k in clean)
    sql = (
        f"INSERT INTO user_storage({', '.join(cols)}) VALUES({placeholders}) "
        f"ON CONFLICT(username) DO UPDATE SET {updates}"
    )
    if conn is not None:
        conn.execute(sql, vals)
        return
    with db_tx() as tx_conn:
        tx_conn.execute(sql, vals)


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


def upsert_playlist_state(
    username: str,
    slot_name: str,
    playlist_id: str,
    track_count: int,
    *,
    last_updated: float | None = None,
) -> None:
    ts = time.time() if last_updated is None else float(last_updated)
    with db_tx() as conn:
        conn.execute(
            "INSERT INTO playlist_state(username, slot_name, playlist_id, last_updated, track_count) VALUES(?, ?, ?, ?, ?) "
            "ON CONFLICT(username, slot_name) DO UPDATE SET playlist_id=excluded.playlist_id, last_updated=excluded.last_updated, track_count=excluded.track_count",
            (username, slot_name, playlist_id, ts, track_count),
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


def normalize_managed_path(file_path: Path) -> str:
    """Normalizes parent directory without dereferencing a final symlink."""
    return str(file_path.parent.resolve() / file_path.name)


def register_managed_file(
    username: str,
    file_path: Path,
    norm: str,
    provider: str,
    *,
    target_path: str = "",
) -> None:
    mpath = normalize_managed_path(file_path)
    size = file_path.stat().st_size if (file_path.exists() and not file_path.is_symlink()) else 0
    with db_tx() as conn:
        existing = conn.execute(
            "SELECT username FROM managed_files WHERE file_path=?",
            (mpath,),
        ).fetchone()
        if existing and str(existing["username"]) != username:
            log_msg(
                f"Blocked managed_files owner reassignment for '{mpath}' (existing={existing['username']}, requested={username})",
                level="WARN",
                user=username,
            )
            return
        conn.execute(
            "INSERT INTO managed_files(username, file_path, target_path, norm, size_bytes, source_provider, created_at) VALUES(?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(file_path) DO UPDATE SET target_path=excluded.target_path, norm=excluded.norm, size_bytes=excluded.size_bytes",
            (username, mpath, target_path, norm, size, provider, time.time()),
        )


def is_managed_file(username: str, file_path: Path) -> bool:
    mpath = normalize_managed_path(file_path)
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT 1 FROM managed_files WHERE username=? AND file_path=?",
            (username, mpath),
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
    mpath = normalize_managed_path(file_path)
    with db_tx() as conn:
        conn.execute("DELETE FROM managed_files WHERE file_path=?", (mpath,))


def enqueue_job(job_id: str, username: str, job_type: str, payload: dict) -> None:
    with db_tx() as conn:
        conn.execute(
            "INSERT INTO jobs_queue(job_id, username, job_type, payload_json, status, created_at) VALUES(?, ?, ?, ?, 'queued', ?)",
            (job_id, username, job_type, json.dumps(payload, ensure_ascii=False), time.time()),
        )


def enqueue_job_with_limits(
    job_id: str,
    username: str,
    job_type: str,
    payload: dict,
    *,
    max_total: int | None = None,
    max_per_user: int | None = None,
) -> tuple[bool, str, int]:
    total_cap = env_int("MAX_QUEUE_TOTAL", 50) if max_total is None else max_total
    user_cap = env_int("MAX_QUEUE_PER_USER", 10) if max_per_user is None else max_per_user
    pending_cap = env_int("MAX_AWAITING_CONFIRM_PER_USER", 5)
    with db_tx() as conn:
        if total_cap > 0:
            tot_row = conn.execute(
                "SELECT COUNT(*) AS c FROM jobs_queue WHERE status IN ('queued', 'running')"
            ).fetchone()
            if tot_row and int(tot_row["c"]) >= total_cap:
                return False, "total", total_cap
        if user_cap > 0:
            usr_row = conn.execute(
                "SELECT COUNT(*) AS c FROM jobs_queue WHERE username=? AND status IN ('queued', 'running')",
                (username,),
            ).fetchone()
            if usr_row and int(usr_row["c"]) >= user_cap:
                return False, "user", user_cap
        if pending_cap > 0 and job_type == "provider_download":
            pend_row = conn.execute(
                "SELECT COUNT(*) AS c FROM jobs_queue WHERE username=? AND status='awaiting_lossy_confirm'",
                (username,),
            ).fetchone()
            if pend_row and int(pend_row["c"]) >= pending_cap:
                return False, "user", pending_cap
        conn.execute(
            "INSERT INTO jobs_queue(job_id, username, job_type, payload_json, status, created_at) VALUES(?, ?, ?, ?, 'queued', ?)",
            (job_id, username, job_type, json.dumps(payload, ensure_ascii=False), time.time()),
        )
        return True, "", 0


def requeue_job_with_limits(
    job_id: str,
    payload_updates: dict | None = None,
    *,
    expected_status: str = "awaiting_lossy_confirm",
    max_total: int | None = None,
    max_per_user: int | None = None,
) -> tuple[bool, str, int]:
    """Atomically transitions an existing paused/confirm job back to 'queued' under queue limits."""
    total_cap = env_int("MAX_QUEUE_TOTAL", 50) if max_total is None else max_total
    user_cap = env_int("MAX_QUEUE_PER_USER", 10) if max_per_user is None else max_per_user
    with db_tx() as conn:
        row = conn.execute(
            "SELECT username, status, payload_json FROM jobs_queue WHERE job_id=?",
            (job_id,),
        ).fetchone()
        if not row:
            return False, "not_found", 0
        if str(row["status"]) != expected_status:
            return False, f"wrong_status:{row['status']}", 0
        username = str(row["username"])
        if total_cap > 0:
            tot_row = conn.execute(
                "SELECT COUNT(*) AS c FROM jobs_queue WHERE status IN ('queued', 'running')"
            ).fetchone()
            if tot_row and int(tot_row["c"]) >= total_cap:
                return False, "total", total_cap
        if user_cap > 0:
            usr_row = conn.execute(
                "SELECT COUNT(*) AS c FROM jobs_queue WHERE username=? AND status IN ('queued', 'running')",
                (username,),
            ).fetchone()
            if usr_row and int(usr_row["c"]) >= user_cap:
                return False, "user", user_cap
        payload = json.loads(row["payload_json"] or "{}")
        if payload_updates:
            payload.update(payload_updates)
        conn.execute(
            "UPDATE jobs_queue SET status='queued', cancel_requested=0, payload_json=?, result_json='{}', error='', "
            "progress_pct=0.0, progress_stage='queued', progress_detail='Confirmed lossy (max available quality)', finished_at=0.0 "
            "WHERE job_id=?",
            (json.dumps(payload, ensure_ascii=False), job_id),
        )
        return True, "", 0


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
    pct = 100.0 if status in ("done", "ready", "downloaded", "done_scan_failed") else None
    with db_tx() as conn:
        if pct is not None:
            conn.execute(
                "UPDATE jobs_queue SET status=?, finished_at=?, result_json=?, error=?, progress_pct=?, progress_stage=? WHERE job_id=?",
                (status, time.time(), json.dumps(result or {}, ensure_ascii=False), error, pct, status, job_id),
            )
        else:
            conn.execute(
                "UPDATE jobs_queue SET status=?, finished_at=?, result_json=?, error=?, progress_stage=? WHERE job_id=?",
                (status, time.time(), json.dumps(result or {}, ensure_ascii=False), error, status, job_id),
            )


def mark_interrupted_jobs() -> None:
    with db_tx() as conn:
        conn.execute(
            "UPDATE jobs_queue SET status='interrupted', finished_at=?, error='Service restarted while job was active' "
            "WHERE status IN ('running', 'downloading')",
            (time.time(),),
        )


def cleanup_expired_zip_jobs(zip_root: Path | None = None) -> None:
    now = time.time()
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT job_id, status, result_json FROM jobs_queue "
            "WHERE status IN ('ready', 'downloading', 'interrupted', 'error', 'cancelled', 'expired', 'downloaded')"
        ).fetchall()
    finally:
        conn.close()

    for r in rows:
        job_id = str(r["job_id"])
        st = str(r["status"])
        res: dict = {}
        with contextlib.suppress(Exception):
            res = json.loads(r["result_json"] or "{}")
            if not isinstance(res, dict):
                res = {}

        jdir_str = str(res.get("job_dir") or "").strip()
        jdir = Path(jdir_str) if jdir_str else (zip_root / job_id if zip_root else None)

        safe_jdir: Path | None = None
        if jdir is not None and zip_root is not None:
            with contextlib.suppress(Exception):
                zr = zip_root.resolve()
                jr = jdir.resolve()
                jr.relative_to(zr)
                if jr != zr:
                    safe_jdir = jr

        if st in ("ready", "downloading"):
            parts = res.get("parts")
            if isinstance(parts, list) and parts:
                changed = False
                alive_count = 0
                downloaded_count = 0
                for pt in parts:
                    if not isinstance(pt, dict):
                        continue
                    zp_s = str(pt.get("zip_path") or "").strip()
                    p_exp = float(pt.get("ticket_exp") or 0.0)
                    p_done = bool(pt.get("downloaded"))
                    zp_obj = Path(zp_s) if zp_s else None
                    file_exists = bool(zp_obj and zp_obj.is_file())
                    if p_done:
                        downloaded_count += 1
                    if not file_exists or (p_exp and now > p_exp):
                        if file_exists and safe_jdir and zp_obj is not None:
                            with contextlib.suppress(Exception):
                                if zp_obj.resolve().is_relative_to(safe_jdir):
                                    zp_obj.unlink(missing_ok=True)
                        if not pt.get("expired"):
                            pt["expired"] = True
                            pt.pop("ticket", None)
                            changed = True
                    else:
                        alive_count += 1
                if alive_count == 0:
                    if safe_jdir and safe_jdir.exists():
                        shutil.rmtree(safe_jdir, ignore_errors=True)
                    final_st = "downloaded" if downloaded_count >= len(parts) else "expired"
                    finish_job(job_id, final_st, result={"status": final_st, "parts": []}, error="" if final_st == "downloaded" else "ZIP expired")
                elif changed:
                    with db_tx() as wconn:
                        wconn.execute(
                            "UPDATE jobs_queue SET result_json=? WHERE job_id=?",
                            (json.dumps(res, ensure_ascii=False), job_id),
                        )
            else:
                exp = float(res.get("ticket_exp") or 0.0)
                zp = str(res.get("zip_path") or "").strip()
                missing_file = bool(zp) and not Path(zp).is_file()
                if (exp and now > exp) or missing_file:
                    if safe_jdir and safe_jdir.exists():
                        shutil.rmtree(safe_jdir, ignore_errors=True)
                    finish_job(job_id, "expired", result={"status": "expired"}, error="ZIP expired")
        else:
            if safe_jdir and safe_jdir.exists():
                shutil.rmtree(safe_jdir, ignore_errors=True)
            if jdir_str or res.get("zip_path") or res.get("ticket"):
                cleaned = dict(res)
                cleaned.pop("job_dir", None)
                cleaned.pop("zip_path", None)
                cleaned.pop("ticket", None)
                with db_tx() as wconn:
                    wconn.execute(
                        "UPDATE jobs_queue SET result_json=? WHERE job_id=?",
                        (json.dumps(cleaned, ensure_ascii=False), job_id),
                    )


TERMINAL_JOB_STATUSES = (
    "done",
    "done_scan_failed",
    "done_partial_error",
    "done_no_tracks",
    "skipped_lock_busy",
    "skipped_busy",
    "partial_error",
    "error",
    "awaiting_lossy_confirm",
    "cancelled",
    "expired",
    "downloaded",
    "interrupted",
)


def cleanup_old_jobs(retention_hours: int | None = None, max_history: int | None = None) -> int:
    hours = env_int("JOBS_RETENTION_HOURS", 168) if retention_hours is None else retention_hours
    keep_max = env_int("JOBS_MAX_HISTORY", 500) if max_history is None else max_history
    terminal = TERMINAL_JOB_STATUSES
    placeholders = ",".join("?" for _ in terminal)
    deleted = 0
    now = time.time()
    with db_tx() as conn:
        # Expire stale awaiting_lossy_confirm jobs older than 24h so they cannot accumulate forever
        confirm_cutoff = now - max(3600, env_int("AWAITING_CONFIRM_TTL_HOURS", 24) * 3600)
        conn.execute(
            "UPDATE jobs_queue SET status='expired', finished_at=?, error='Confirmation timed out' "
            "WHERE status='awaiting_lossy_confirm' AND COALESCE(NULLIF(finished_at, 0), created_at) < ?",
            (now, confirm_cutoff),
        )
        if hours > 0:
            cutoff = now - (hours * 3600)
            cur = conn.execute(
                f"DELETE FROM jobs_queue WHERE status IN ({placeholders}) AND COALESCE(NULLIF(finished_at, 0), created_at) < ?",
                (*terminal, cutoff),
            )
            deleted += cur.rowcount or 0
            cur_w = conn.execute(
                f"DELETE FROM lb_warmup_jobs WHERE status IN ({placeholders}) AND COALESCE(NULLIF(finished_at, 0), created_at) < ?",
                (*terminal, cutoff),
            )
            deleted += cur_w.rowcount or 0
        if keep_max > 0:
            cur2 = conn.execute(
                f"""
                DELETE FROM jobs_queue
                WHERE status IN ({placeholders})
                  AND job_id NOT IN (
                      SELECT job_id FROM jobs_queue ORDER BY created_at DESC LIMIT ?
                  )
                """,
                (*terminal, keep_max),
            )
            deleted += cur2.rowcount or 0
            cur_w2 = conn.execute(
                f"""
                DELETE FROM lb_warmup_jobs
                WHERE status IN ({placeholders})
                  AND job_id NOT IN (
                      SELECT job_id FROM lb_warmup_jobs ORDER BY created_at DESC LIMIT ?
                  )
                """,
                (*terminal, keep_max),
            )
            deleted += cur_w2.rowcount or 0
        # Always prune job_files records whose parent job no longer exists (never deletes music files)
        conn.execute("DELETE FROM job_files WHERE job_id NOT IN (SELECT job_id FROM jobs_queue)")
        conn.execute("DELETE FROM revoked_tokens WHERE expires_at > 0 AND expires_at <= ?", (now,))
    return deleted


def _repair_and_parse_json(raw_text: str, expected: str) -> tuple[Any, str]:
    """
    Attempts strict JSON parse first, then best-effort structural repair.
    expected: 'mb_cache' | 'blacklist' | 'dict'
    Returns (data, status) where status in ('ok', 'repaired', 'corrupted').
    """
    stripped = raw_text.strip()
    if not stripped:
        return ({} if expected != "blacklist" else []), "ok"

    try:
        parsed = json.loads(stripped)
        if expected == "blacklist" and isinstance(parsed, list):
            return parsed, "ok"
        if expected != "blacklist" and isinstance(parsed, dict):
            return parsed, "ok"
    except Exception:
        pass

    # 1. Try decoding leading valid JSON object/list (handles trailing garbage)
    dec = json.JSONDecoder()
    for start_ch in ("{" if expected != "blacklist" else "["):
        idx = stripped.find(start_ch)
        if idx != -1:
            with contextlib.suppress(Exception):
                obj, _ = dec.raw_decode(stripped[idx:])
                if (expected == "blacklist" and isinstance(obj, list)) or (expected != "blacklist" and isinstance(obj, dict)):
                    return obj, "repaired"

    # 2. Recover individual entries from truncated/corrupted JSON
    if expected == "mb_cache":
        recovered: dict[str, dict] = {}
        key_pat = re.compile(r'"([0-9a-fA-F-]{8,64})"\s*:\s*\{')
        for m in key_pat.finditer(stripped):
            mbid = m.group(1)
            obj_start = m.end() - 1
            with contextlib.suppress(Exception):
                val, _ = dec.raw_decode(stripped[obj_start:])
                if isinstance(val, dict) and val.get("artist") and val.get("title"):
                    recovered[mbid] = val
        if recovered:
            return recovered, "repaired"

    elif expected == "blacklist":
        recovered_list: list[str] = []
        pos = stripped.find("[")
        if pos == -1:
            pos = 0
        for m in re.finditer(r'"((?:\\.|[^"\\])*)"', stripped[pos:]):
            with contextlib.suppress(Exception):
                s_val = json.loads(f'"{m.group(1)}"')
                if isinstance(s_val, str) and s_val.strip():
                    recovered_list.append(s_val.strip())
        if recovered_list:
            return recovered_list, "repaired"

    elif expected == "dict":
        # Try closing open braces from truncated end
        open_idx = stripped.find("{")
        if open_idx != -1:
            chunk = stripped[open_idx:]
            for cut in range(len(chunk), 1, -1):
                if chunk[cut - 1] in ("}", "]", '"', "0", "1", "2", "3", "4", "5", "6", "7", "8", "9"):
                    for suffix in ("}", "}}", '"}', '"]}'):
                        with contextlib.suppress(Exception):
                            cand = json.loads(chunk[:cut].rstrip(", \r\n\t") + suffix)
                            if isinstance(cand, dict) and cand:
                                return cand, "repaired"
                if len(chunk) - cut > 4096:
                    break

    return None, "corrupted"


def _migrate_plaintext_sessions(admin_user: str, *, force_overwrite: bool = False) -> None:
    """Encrypts legacy plaintext session.json / apple-auth.json and deletes plaintext copies."""
    for u in list_users():
        uname = u["username"]
        udir = get_user_state_dir(uname)
        old_dir = STATE_DIR / "users" / legacy_safe_username(uname)
        if old_dir.is_dir() and old_dir.resolve() != udir.resolve() and legacy_safe_username(uname) != "default":
            for sub in ("yadal/session.json", "gamdl/apple-auth.json", "yamdl_token.enc"):
                src = old_dir / sub
                if src.is_file():
                    dst = udir / sub
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    if force_overwrite or not dst.exists():
                        shutil.move(str(src), str(dst))

        plain_yadal = udir / "yadal" / "session.json"
        enc_yadal = udir / "yadal_session.enc"
        if plain_yadal.is_file():
            data = plain_yadal.read_bytes()
            if data.strip() and (force_overwrite or not enc_yadal.exists()):
                write_encrypted_bytes(enc_yadal, data, username=uname)
            plain_yadal.unlink(missing_ok=True)

        plain_gamdl = udir / "gamdl" / "apple-auth.json"
        enc_gamdl = udir / "gamdl_auth.enc"
        if plain_gamdl.is_file():
            data = plain_gamdl.read_bytes()
            if data.strip() and (force_overwrite or not enc_gamdl.exists()):
                write_encrypted_bytes(enc_gamdl, data, username=uname)
            plain_gamdl.unlink(missing_ok=True)

    admin_enc = get_user_state_dir(admin_user) / "yadal_session.enc"
    cands = [
        Path(env_str("YADAL_SINGLE_CONFIG_HOME", str(SCRIPT_DIR / "config_single"))) / "yadal" / "session.json",
        Path(env_str("YADAL_CONFIG_DIR", str(SCRIPT_DIR / "config" / "yadal"))) / "session.json",
        Path(env_str("YADAL_CONFIG_DIR", str(SCRIPT_DIR / "config" / "yadal"))) / ".local" / "share" / "yadal" / "session.json",
        SCRIPT_DIR / "config_album" / "yadal" / "session.json",
    ]
    best_cand: Path | None = None
    best_mtime = -1.0
    for cand in cands:
        if cand.is_file() and cand.stat().st_size > 10:
            mt = cand.stat().st_mtime
            if mt > best_mtime:
                best_mtime = mt
                best_cand = cand

    if best_cand is not None:
        data = best_cand.read_bytes()
        if data.strip() and (force_overwrite or not admin_enc.exists()):
            write_encrypted_bytes(admin_enc, data, username=admin_user)
    for cand in cands:
        if cand.is_file():
            cand.unlink(missing_ok=True)


def sync_admin_from_env(admin_username: str = "", *, only_missing: bool = False) -> None:
    """Syncs admin settings from .env into SQLite; when only_missing=True, preserves existing DB values."""
    init_db()
    admin_user = admin_username or env_str("ND_USER", "admin")
    cur_u = get_user(admin_user)
    nd_tok_val = env_str("ND_TOKEN", "") or None
    nd_salt_val = env_str("ND_SALT", "") or None
    if only_missing and cur_u and cur_u.get("nd_token") and cur_u.get("nd_salt"):
        nd_tok_val = None
        nd_salt_val = None

    ensure_user(
        admin_user,
        is_admin=True,
        sso_enabled=True,
        nd_token=nd_tok_val,
        nd_salt=nd_salt_val,
    )
    mr = env_str("MUSIC_ROOT", "/srv/music")
    dd = env_str("DISCOVERY_DIR", "/srv/music/DailyDiscovery")
    vd = env_str("VARIOUS_DIR", "/srv/music/Various")
    vad = env_str("VARIOUS_ALBUMS_DIR", "/srv/music/Various Albums")
    nc_en = env_str("NEXTCLOUD_ENABLED", "0") == "1"
    nc_cmd = env_str("NEXTCLOUD_OCC_CMD", "")
    nc_m = env_str("NC_PATH_MUSIC", "")
    nc_d = env_str("NC_PATH_DISCOVERY", "")
    nc_v = env_str("NC_PATH_VARIOUS", "")
    nc_va = env_str("NC_PATH_VARIOUS_ALBUMS", "")

    if nc_cmd and (not only_missing or not get_setting("global_nc_occ_cmd", "").strip()):
        set_setting("global_nc_enabled", "1" if nc_en else "0")
        set_setting("global_nc_occ_cmd", nc_cmd)

    cur_st = get_user_storage(admin_user)
    if not (only_missing and cur_st.get("dirs_confirmed") and cur_st.get("music_root")):
        from discovery_modules.storage import confirm_and_setup_user_storage
        ok, msg = confirm_and_setup_user_storage(
            admin_user,
            music_root=mr,
            discovery_dir=dd,
            various_dir=vd,
            various_albums_dir=vad,
            nextcloud_enabled=nc_en,
            nc_occ_profile="",
            nc_path_music=nc_m,
            nc_path_discovery=nc_d,
            nc_path_various=nc_v,
            nc_path_various_albums=nc_va,
        )
        if not ok:
            log_msg(f"Admin storage verification failed during sync (dirs_confirmed=0): {msg}", level="WARN", user=admin_user)
            upsert_user_storage(
                admin_user,
                music_root=mr,
                discovery_dir=dd,
                various_dir=vd,
                various_albums_dir=vad,
                nextcloud_enabled=1 if nc_en else 0,
                nc_occ_profile="",
                nc_path_music=nc_m,
                nc_path_discovery=nc_d,
                nc_path_various=nc_v,
                nc_path_various_albums=nc_va,
                dirs_confirmed=0,
            )

    if env_str("LISTENBRAINZ_USER"):
        if not only_missing or not (cur_u and cur_u.get("lb_user")):
            lb_tok_val = env_str("LISTENBRAINZ_TOKEN") or None
            if only_missing and cur_u and cur_u.get("lb_token"):
                lb_tok_val = None
            update_user_profile(
                admin_user,
                lb_user=env_str("LISTENBRAINZ_USER"),
                lb_token=lb_tok_val,
            )


def migrate_legacy_json_if_needed(
    admin_username: str = "",
    *,
    force_session_overwrite: bool = False,
    on_corrupted: str = "keep",
) -> dict:
    """
    Migrates legacy JSON caches into SQLite.
    on_corrupted:
      - 'keep': logs ERROR, keeps corrupted file intact, leaves legacy_migrated unset.
      - 'reset': moves unrecoverable files to *.corrupted.bak so caches rebuild cleanly, marks legacy_migrated=1.
    """
    init_db()
    admin_user = admin_username or env_str("ND_USER", "admin")
    report = {"repaired": [], "corrupted": [], "migrated": []}

    if get_setting("legacy_migrated") != "1":
        ensure_user(
            admin_user,
            is_admin=True,
            sso_enabled=True,
            nd_token=env_str("ND_TOKEN", "") or None,
            nd_salt=env_str("ND_SALT", "") or None,
        )
        storage = get_user_storage(admin_user)
        if not storage.get("music_root"):
            sync_admin_from_env(admin_user)

        all_clean = True

        def _load_legacy(path: Path, expected: str) -> tuple[Any, str]:
            if not path.exists():
                return None, "missing"
            try:
                raw_text = path.read_text(encoding="utf-8", errors="replace")
            except OSError as exc:
                log_msg(f"Failed to read legacy file {path}: {exc}", level="ERROR")
                return None, "corrupted"
            data, st = _repair_and_parse_json(raw_text, expected)
            if st == "repaired":
                log_msg(f"Recovered corrupted legacy JSON automatically: {path.name}", level="WARN")
                report["repaired"].append(str(path))
            elif st == "corrupted":
                log_msg(f"Legacy JSON file is corrupted and could not be repaired: {path}", level="ERROR")
                report["corrupted"].append(str(path))
            return data, st

        mb_cache_path = Path(os.getenv("MB_CACHE_FILE") or str(STATE_DIR / "mb_cache.json"))
        data, st = _load_legacy(mb_cache_path, "mb_cache")
        if st in ("ok", "repaired"):
            if isinstance(data, dict):
                put_mb_cache_entries({str(k): v for k, v in data.items() if isinstance(v, dict)})
            mb_cache_path.rename(mb_cache_path.with_suffix(".json.migrated.bak"))
            report["migrated"].append(str(mb_cache_path))
        elif st == "corrupted":
            if on_corrupted == "reset":
                mb_cache_path.rename(mb_cache_path.with_suffix(".json.corrupted.bak"))
            else:
                all_clean = False

        queue_path = Path(os.getenv("RETRY_QUEUE_FILE") or str(STATE_DIR / "mb_retry_queue.json"))
        data, st = _load_legacy(queue_path, "dict")
        if st in ("ok", "repaired"):
            if isinstance(data, dict) and data.get("mbids"):
                set_mb_retry_queue(
                    [str(x) for x in data["mbids"] if x],
                    retry_after=float(data.get("retry_after", 0.0)),
                    retry_streak=int(data.get("retry_streak", 0)),
                )
            queue_path.rename(queue_path.with_suffix(".json.migrated.bak"))
            report["migrated"].append(str(queue_path))
        elif st == "corrupted":
            if on_corrupted == "reset":
                queue_path.rename(queue_path.with_suffix(".json.corrupted.bak"))
            else:
                all_clean = False

        state_path = Path(os.getenv("STATE_FILE") or str(STATE_DIR / "discovery_state.json"))
        data, st = _load_legacy(state_path, "dict")
        if st in ("ok", "repaired"):
            if isinstance(data, dict):
                for slot, info in (data.get("playlists") or {}).items():
                    if isinstance(info, dict):
                        upsert_playlist_state(
                            admin_user,
                            str(slot),
                            str(info.get("id") or ""),
                            int(info.get("count") or 0),
                        )
                if "session_index" in data:
                    set_setting(f"yadal_session_idx:{admin_user}", str(int(data["session_index"])))
            state_path.rename(state_path.with_suffix(".json.migrated.bak"))
            report["migrated"].append(str(state_path))
        elif st == "corrupted":
            if on_corrupted == "reset":
                state_path.rename(state_path.with_suffix(".json.corrupted.bak"))
            else:
                all_clean = False

        bl_path = Path(os.getenv("BLACKLIST_FILE") or str(STATE_DIR / "discovery_blacklist.json"))
        data, st = _load_legacy(bl_path, "blacklist")
        if st in ("ok", "repaired"):
            if isinstance(data, list):
                add_blacklist(admin_user, {str(x) for x in data if x})
            bl_path.rename(bl_path.with_suffix(".json.migrated.bak"))
            report["migrated"].append(str(bl_path))
        elif st == "corrupted":
            if on_corrupted == "reset":
                bl_path.rename(bl_path.with_suffix(".json.corrupted.bak"))
            else:
                all_clean = False

        if all_clean:
            set_setting("legacy_migrated", "1")
    else:
        ensure_user(admin_user, is_admin=True, sso_enabled=True)

    _migrate_plaintext_sessions(admin_user, force_overwrite=force_session_overwrite)
    return report


def update_job_progress(
    job_id: str,
    pct: float,
    stage: str = "",
    detail: str = "",
) -> None:
    if not job_id:
        return
    clamped = max(0.0, min(100.0, float(pct)))
    with contextlib.suppress(Exception):
        with db_tx() as conn:
            conn.execute(
                "UPDATE jobs_queue SET progress_pct=?, progress_stage=?, progress_detail=? WHERE job_id=?",
                (clamped, str(stage or "")[:64], str(detail or "")[:240], job_id),
            )


def set_storage_progress(username: str, payload: dict) -> None:
    if not username:
        return
    with contextlib.suppress(Exception):
        set_setting(f"storage_progress:{username}", json.dumps(payload, ensure_ascii=False))


def get_storage_progress(username: str) -> dict:
    if not username:
        return {"status": "idle", "step": "", "percent": 0, "detail": "", "completed": []}
    raw = get_setting(f"storage_progress:{username}", "")
    if raw:
        with contextlib.suppress(Exception):
            data = json.loads(raw)
            if isinstance(data, dict):
                return data
    return {"status": "idle", "step": "", "percent": 0, "detail": "", "completed": []}


def get_global_playlist_limits() -> dict:
    def _int_set(key: str, default: int, min_val: int, max_val: int | None = None) -> int:
        raw = get_setting(key, "")
        try:
            v = int(float(raw)) if raw != "" else default
        except (TypeError, ValueError):
            v = default
        if v < min_val:
            v = min_val
        if max_val is not None and v > max_val:
            v = max_val
        return v

    max_total = _int_set("global_pl_max_total", 200, 1)
    max_per_artist = _int_set("global_pl_max_per_artist", 0, 0)
    max_rec_pct = _int_set("global_pl_max_rec_pct", 75, 0, 100)
    return {
        "max_total": max_total,
        "max_per_artist": max_per_artist,
        "max_rec_pct": max_rec_pct,
        "min_local_pct": 100 - max_rec_pct,
        "default_total_tracks": max(1, env_int("TOTAL_TRACKS", 150)),
        "default_max_per_artist": max(0, env_int("MAX_PER_ARTIST", 3)),
        "default_local_pct": 50,
    }


def set_global_playlist_limits(*, max_total: int, max_per_artist: int, max_rec_pct: int) -> dict:
    if max_total < 1:
        raise ValueError("max_total must be >= 1")
    if max_per_artist < 0:
        raise ValueError("max_per_artist must be >= 0 (0 = unlimited)")
    if max_rec_pct < 0 or max_rec_pct > 100:
        raise ValueError("max_rec_pct must be between 0 and 100")
    with db_tx() as conn:
        set_setting("global_pl_max_total", str(int(max_total)), conn=conn)
        set_setting("global_pl_max_per_artist", str(int(max_per_artist)), conn=conn)
        set_setting("global_pl_max_rec_pct", str(int(max_rec_pct)), conn=conn)
    return get_global_playlist_limits()


def resolve_effective_playlist_params(user_row: dict | None) -> dict:
    limits = get_global_playlist_limits()
    ur = user_row or {}

    raw_tot = ur.get("pl_total_tracks")
    raw_art = ur.get("pl_max_per_artist")
    raw_loc = ur.get("pl_local_pct")

    saved_total = max(1, int(raw_tot)) if raw_tot is not None else limits["default_total_tracks"]
    saved_artist = max(0, int(raw_art)) if raw_art is not None else limits["default_max_per_artist"]
    saved_local = max(0, min(100, int(raw_loc))) if raw_loc is not None else limits["default_local_pct"]

    eff_total = min(saved_total, limits["max_total"])
    eff_local = max(saved_local, limits["min_local_pct"])
    if limits["max_per_artist"] > 0:
        eff_artist = limits["max_per_artist"] if (saved_artist <= 0 or saved_artist > limits["max_per_artist"]) else saved_artist
    else:
        eff_artist = saved_artist

    local_count = max(0, min(eff_total, round(eff_total * eff_local / 100.0)))
    rec_count = eff_total - local_count

    c_tot = eff_total != saved_total
    c_art = eff_artist != saved_artist
    c_loc = eff_local != saved_local

    return {
        "saved": {
            "total_tracks": saved_total,
            "max_per_artist": saved_artist,
            "local_pct": saved_local,
            "rec_pct": 100 - saved_local,
        },
        "effective": {
            "total_tracks": eff_total,
            "max_per_artist": eff_artist,
            "local_pct": eff_local,
            "rec_pct": 100 - eff_local,
            "local_count": local_count,
            "rec_count": rec_count,
        },
        "limits": limits,
        "clamped": {
            "total_tracks": c_tot,
            "max_per_artist": c_art,
            "local_pct": c_loc,
            "any": bool(c_tot or c_art or c_loc),
        },
    }


def _fingerprint_file_nofollow(fp: Path) -> tuple[int, int, int, int, str] | None:
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(str(fp), flags)
    except OSError:
        return None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            return None
        head = os.read(fd, 65536)
        prefix_hash = hashlib.sha256(head).hexdigest()
        return int(st.st_dev), int(st.st_ino), int(st.st_size), int(st.st_mtime_ns), prefix_hash
    finally:
        os.close(fd)


def record_job_files(job_id: str, username: str, paths: list[Path | str]) -> None:
    if not job_id or not paths:
        return
    now = time.time()
    rows = []
    for p in paths:
        if not p:
            continue
        fp = Path(p)
        if fp.is_symlink():
            continue
        ident = _fingerprint_file_nofollow(fp)
        if ident is None:
            continue
        mpath = normalize_managed_path(fp)
        dev_id, inode, size_b, mtime_ns, sha_pref = ident
        rows.append((job_id, username, mpath, dev_id, inode, size_b, mtime_ns, sha_pref, now))
    if not rows:
        return
    with contextlib.suppress(Exception):
        with db_tx() as conn:
            conn.executemany(
                "INSERT OR IGNORE INTO job_files"
                "(job_id, username, file_path, dev_id, inode, size_bytes, mtime_ns, sha256_prefix, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                rows,
            )


def list_job_files(job_id: str) -> list[str]:
    if not job_id:
        return []
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT file_path FROM job_files WHERE job_id=? ORDER BY id ASC",
            (job_id,),
        ).fetchall()
        return [str(r["file_path"]) for r in rows]
    finally:
        conn.close()


def count_job_files(job_id: str) -> int:
    if not job_id:
        return 0
    conn = get_conn()
    try:
        row = conn.execute("SELECT COUNT(*) AS c FROM job_files WHERE job_id=?", (job_id,)).fetchone()
        return int(row["c"]) if row else 0
    finally:
        conn.close()


def delete_job_files(job_id: str, allowed_roots: list[Path]) -> tuple[int, int]:
    """Deletes ONLY files matching recorded (dev, inode, size, mtime_ns, sha256_prefix) inside allowed_roots."""
    if not job_id:
        return 0, 0
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT file_path, dev_id, inode, size_bytes, mtime_ns, sha256_prefix "
            "FROM job_files WHERE job_id=? ORDER BY id ASC",
            (job_id,),
        ).fetchall()
    finally:
        conn.close()
    if not rows:
        return 0, 0
    roots = [r.resolve() for r in allowed_roots if r]
    deleted = 0
    skipped = 0
    parent_dirs: set[Path] = set()
    for r in rows:
        fp = Path(str(r["file_path"]))
        rec_ino = int(r["inode"] or 0)
        if rec_ino <= 0:
            skipped += 1
            continue
        try:
            if fp.is_symlink() or not fp.exists():
                skipped += 1
                continue
            rp = fp.resolve(strict=True)
            if not any(rp.is_relative_to(rt) and rp != rt for rt in roots):
                skipped += 1
                continue
            cur_ident = _fingerprint_file_nofollow(rp)
            if cur_ident is None:
                skipped += 1
                continue
            c_dev, c_ino, c_size, c_mtime_ns, c_sha = cur_ident
            if (
                c_dev != int(r["dev_id"] or 0)
                or c_ino != rec_ino
                or c_size != int(r["size_bytes"] or 0)
                or c_mtime_ns != int(r["mtime_ns"] or 0)
                or (r["sha256_prefix"] and c_sha != str(r["sha256_prefix"]))
            ):
                log_msg(
                    f"[JOB {job_id}] Refused deleting modified/replaced file at {rp}",
                    level="WARN",
                )
                skipped += 1
                continue
            parent_dirs.add(rp.parent)
            rp.unlink()
            deleted += 1
        except OSError:
            skipped += 1
    for d in sorted(parent_dirs, key=lambda x: len(x.parts), reverse=True):
        with contextlib.suppress(OSError):
            if d not in roots and any(d.is_relative_to(rt) for rt in roots) and d.is_dir() and not any(d.iterdir()):
                d.rmdir()
    with contextlib.suppress(Exception):
        with db_tx() as wconn:
            wconn.execute("DELETE FROM job_files WHERE job_id=?", (job_id,))
    return deleted, skipped


def get_playlist_schedule_status() -> dict:
    import random
    def _num(key: str, default: float) -> float:
        raw = get_setting(key, "")
        try:
            return float(raw) if raw != "" else default
        except (TypeError, ValueError):
            return default

    auto_raw = get_setting("playlist_sync_auto_enabled", "1").strip()
    auto_enabled = auto_raw in ("1", "true", "on", "")
    interval_days = max(1, min(30, int(_num("playlist_sync_interval_days", 7))))
    default_jitter = max(0, min(48, round(env_int("CRON_SLEEP_MAX_SEC", 129600) / 3600)))
    jitter_hours = max(0, min(48, int(_num("playlist_sync_jitter_hours", default_jitter))))
    last_run_at = max(0.0, _num("playlist_sync_last_run_at", 0.0))
    next_run_at = max(0.0, _num("playlist_sync_next_run_at", 0.0))
    now = time.time()
    if auto_enabled and next_run_at <= 0.0:
        base = last_run_at if last_run_at > 0 else now
        jitter_sec = random.uniform(0.0, jitter_hours * 3600.0) if jitter_hours > 0 else 0.0
        next_run_at = max(now + 300.0, base + interval_days * 86400.0 + jitter_sec)
        with contextlib.suppress(Exception):
            set_setting("playlist_sync_next_run_at", str(next_run_at))
    return {
        "auto_enabled": auto_enabled,
        "interval_days": interval_days,
        "jitter_hours": jitter_hours,
        "last_run_at": last_run_at,
        "next_run_at": next_run_at if auto_enabled else 0.0,
    }


def set_playlist_schedule_settings(*, auto_enabled: bool, interval_days: int, jitter_hours: int) -> dict:
    import random
    if interval_days < 1 or interval_days > 30:
        raise ValueError("interval_days must be between 1 and 30")
    if jitter_hours < 0 or jitter_hours > 48:
        raise ValueError("jitter_hours must be between 0 and 48")
    now = time.time()
    cur = get_playlist_schedule_status()
    last_run = float(cur.get("last_run_at") or 0.0)
    base = last_run if last_run > 0 else now
    jitter_sec = random.uniform(0.0, jitter_hours * 3600.0) if jitter_hours > 0 else 0.0
    next_run = max(now + 60.0, base + interval_days * 86400.0 + jitter_sec) if auto_enabled else 0.0
    with db_tx() as conn:
        set_setting("playlist_sync_auto_enabled", "1" if auto_enabled else "0", conn=conn)
        set_setting("playlist_sync_interval_days", str(int(interval_days)), conn=conn)
        set_setting("playlist_sync_jitter_hours", str(int(jitter_hours)), conn=conn)
        set_setting("playlist_sync_next_run_at", str(next_run), conn=conn)
    return get_playlist_schedule_status()


def mark_playlist_schedule_run(*, when: float | None = None) -> dict:
    import random
    ts = float(when) if when is not None else time.time()
    cur = get_playlist_schedule_status()
    interval_days = int(cur["interval_days"])
    jitter_hours = int(cur["jitter_hours"])
    jitter_sec = random.uniform(0.0, jitter_hours * 3600.0) if jitter_hours > 0 else 0.0
    next_run = ts + interval_days * 86400.0 + jitter_sec
    with db_tx() as conn:
        set_setting("playlist_sync_last_run_at", str(ts), conn=conn)
        if cur["auto_enabled"]:
            set_setting("playlist_sync_next_run_at", str(next_run), conn=conn)
    return get_playlist_schedule_status()


def get_user_identity(username: str) -> dict:
    """Returns immutable identity and auth_version across both full and downloaders_only modes."""
    uname = (username or "").strip()
    if not uname:
        return {"exists": False, "username": "", "user_id": "", "auth_version": 0, "sso_enabled": False, "is_admin": False}
    conn = get_conn()
    try:
        urow = conn.execute(
            "SELECT username, user_id, auth_version, is_admin, sso_enabled FROM users WHERE username=?",
            (uname,),
        ).fetchone()
        larow = conn.execute(
            "SELECT username, is_admin, auth_version FROM local_auth WHERE username=?",
            (uname,),
        ).fetchone()
        if not urow and not larow:
            return {"exists": False, "username": uname, "user_id": "", "auth_version": 0, "sso_enabled": False, "is_admin": False}
        uid = str(urow["user_id"] or "") if urow else ""
        u_av = int(urow["auth_version"] or 1) if urow else 1
        l_av = int(larow["auth_version"] or 1) if larow else 0
        return {
            "exists": True,
            "username": uname,
            "user_id": uid,
            "auth_version": u_av * 100000 + l_av if larow else u_av,
            "user_auth_version": u_av,
            "local_auth_version": l_av,
            "sso_enabled": bool(urow["sso_enabled"]) if urow else False,
            "is_admin": bool((larow["is_admin"] if larow else None) if larow else (urow["is_admin"] if urow else False)),
            "has_local_auth": larow is not None,
        }
    finally:
        conn.close()


def increment_user_auth_version(username: str, *, conn: sqlite3.Connection | None = None) -> int:
    uname = (username or "").strip()
    if not uname:
        return 0
    def _run(c: sqlite3.Connection) -> int:
        c.execute("UPDATE users SET auth_version=COALESCE(auth_version, 1) + 1 WHERE username=?", (uname,))
        r = c.execute("SELECT auth_version FROM users WHERE username=?", (uname,)).fetchone()
        return int(r["auth_version"] or 1) if r else 0
    if conn is not None:
        return _run(conn)
    with db_tx() as tx_conn:
        return _run(tx_conn)


def revoke_bearer_token(raw_token: str, expires_at: float = 0.0) -> None:
    tok = (raw_token or "").strip()
    if not tok:
        return
    now = time.time()
    exp = float(expires_at) if expires_at and float(expires_at) > now else (now + 86400.0 * 7)
    thash = hashlib.sha256(tok.encode("utf-8", errors="ignore")).hexdigest()
    with db_tx() as conn:
        conn.execute("DELETE FROM revoked_tokens WHERE expires_at > 0 AND expires_at <= ?", (now,))
        conn.execute(
            "INSERT OR REPLACE INTO revoked_tokens(token_hash, expires_at, revoked_at) VALUES (?, ?, ?)",
            (thash, exp, now),
        )


def is_bearer_token_revoked(raw_token: str) -> bool:
    tok = (raw_token or "").strip()
    if not tok:
        return False
    thash = hashlib.sha256(tok.encode("utf-8", errors="ignore")).hexdigest()
    now = time.time()
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT expires_at FROM revoked_tokens WHERE token_hash=?",
            (thash,),
        ).fetchone()
        if not row:
            return False
        exp = float(row["expires_at"] or 0.0)
        return exp == 0.0 or exp > now
    finally:
        conn.close()


def mark_job_cancel_requested(job_id: str, *, conn: sqlite3.Connection | None = None) -> None:
    if not job_id:
        return
    if conn is not None:
        conn.execute("UPDATE jobs_queue SET cancel_requested=1 WHERE job_id=?", (job_id,))
        return
    with db_tx() as tx_conn:
        tx_conn.execute("UPDATE jobs_queue SET cancel_requested=1 WHERE job_id=?", (job_id,))


def is_job_cancel_requested(job_id: str) -> bool:
    if not job_id:
        return False
    conn = get_conn()
    try:
        row = conn.execute("SELECT cancel_requested, status FROM jobs_queue WHERE job_id=?", (job_id,)).fetchone()
        if not row:
            return True
        return bool(int(row["cancel_requested"] or 0)) or str(row["status"]) == "cancelled"
    finally:
        conn.close()


def get_active_schedule_batch() -> dict | None:
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM playlist_schedule_batches WHERE completed_at=0.0 ORDER BY started_at DESC LIMIT 1"
        ).fetchone()
        if not row:
            return None
        return {
            "batch_id": str(row["batch_id"]),
            "pending_users": json.loads(row["pending_users_json"] or "[]"),
            "enqueued_users": json.loads(row["enqueued_users_json"] or "[]"),
            "failed_users": json.loads(row["failed_users_json"] or "[]"),
            "started_at": float(row["started_at"] or 0.0),
            "completed_at": float(row["completed_at"] or 0.0),
        }
    finally:
        conn.close()


def create_schedule_batch(pending_users: list[str]) -> dict:
    bid = "sch_" + uuid.uuid4().hex[:12]
    now = time.time()
    with db_tx() as conn:
        conn.execute(
            "INSERT INTO playlist_schedule_batches"
            "(batch_id, pending_users_json, enqueued_users_json, failed_users_json, started_at, completed_at) "
            "VALUES (?, ?, '[]', '[]', ?, 0.0)",
            (bid, json.dumps(list(pending_users), ensure_ascii=False), now),
        )
    return {
        "batch_id": bid,
        "pending_users": list(pending_users),
        "enqueued_users": [],
        "failed_users": [],
        "started_at": now,
        "completed_at": 0.0,
    }


def update_schedule_batch(
    batch_id: str,
    *,
    pending_users: list[str],
    enqueued_users: list[str],
    failed_users: list[str],
    completed: bool = False,
) -> None:
    with db_tx() as conn:
        conn.execute(
            "UPDATE playlist_schedule_batches "
            "SET pending_users_json=?, enqueued_users_json=?, failed_users_json=?, completed_at=? "
            "WHERE batch_id=?",
            (
                json.dumps(pending_users, ensure_ascii=False),
                json.dumps(enqueued_users, ensure_ascii=False),
                json.dumps(failed_users, ensure_ascii=False),
                time.time() if completed else 0.0,
                batch_id,
            ),
        )


def get_server_zip_limits() -> dict:
    def _int_s(key: str, default: int, min_v: int, max_v: int) -> int:
        raw = get_setting(key, "")
        try:
            v = int(float(raw)) if raw != "" else default
        except (TypeError, ValueError):
            v = default
        return max(min_v, min(max_v, v))

    def_part = env_int("ZIP_PART_MAX_MB", env_int("ZIP_MAX_MB", 1800))
    def_job = env_int("ZIP_MAX_JOB_MB", 5000)
    def_files = env_int("ZIP_MAX_FILES_PER_JOB", 500)
    def_budget = env_int("ZIP_TOTAL_BUDGET_MB", 10240)
    def_free = env_int("ZIP_MIN_FREE_MB", 1024)

    return {
        "zip_part_max_mb": _int_s("zip_part_max_mb", def_part, 50, 50000),
        "zip_max_job_mb": _int_s("zip_max_job_mb", def_job, 0, 500000),
        "zip_max_files_per_job": _int_s("zip_max_files_per_job", def_files, 0, 100000),
        "zip_total_budget_mb": _int_s("zip_total_budget_mb", def_budget, 0, 2000000),
        "zip_min_free_mb": _int_s("zip_min_free_mb", def_free, 100, 500000),
    }


def set_server_zip_limits(
    *,
    zip_part_max_mb: int,
    zip_max_job_mb: int,
    zip_max_files_per_job: int,
    zip_total_budget_mb: int,
    zip_min_free_mb: int,
) -> dict:
    if zip_part_max_mb < 50 or zip_part_max_mb > 50000:
        raise ValueError("zip_part_max_mb must be between 50 and 50000")
    if zip_max_job_mb < 0 or zip_max_job_mb > 500000:
        raise ValueError("zip_max_job_mb must be between 0 and 500000 (0 = unlimited)")
    if zip_max_files_per_job < 0 or zip_max_files_per_job > 100000:
        raise ValueError("zip_max_files_per_job must be between 0 and 100000 (0 = unlimited)")
    if zip_total_budget_mb < 0 or zip_total_budget_mb > 2000000:
        raise ValueError("zip_total_budget_mb must be between 0 and 2000000 (0 = unlimited)")
    if zip_min_free_mb < 100 or zip_min_free_mb > 500000:
        raise ValueError("zip_min_free_mb must be between 100 and 500000")
    with db_tx() as conn:
        set_setting("zip_part_max_mb", str(int(zip_part_max_mb)), conn=conn)
        set_setting("zip_max_job_mb", str(int(zip_max_job_mb)), conn=conn)
        set_setting("zip_max_files_per_job", str(int(zip_max_files_per_job)), conn=conn)
        set_setting("zip_total_budget_mb", str(int(zip_total_budget_mb)), conn=conn)
        set_setting("zip_min_free_mb", str(int(zip_min_free_mb)), conn=conn)
    return get_server_zip_limits()
