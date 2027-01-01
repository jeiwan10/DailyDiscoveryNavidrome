#!/usr/bin/env python3
import contextlib
import errno
import hashlib
import json
import os
import random
import re
import shutil
import sqlite3
import stat
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Iterator

from discovery_modules.config import DB_FILE, SCRIPT_DIR, STATE_DIR, env_float, env_int, env_str
from discovery_modules.logger import log_msg
from discovery_modules.logger import invalidate_user_map_cache
from discovery_modules.security import (
    decrypt_secret,
    decrypt_secret_detailed,
    decrypt_user_secret,
    encrypt_secret,
    encrypt_user_secret,
    ensure_master_key_sentinel,
    get_user_state_dir_by_id,
    is_valid_user_id,
    write_encrypted_bytes_v3,
)

SCHEMA_VERSION = 3
_UNSET = object()

OK_TERMINAL_JOB_STATUSES = (
    "done",
    "downloaded",
    "done_no_tracks",
    "skipped_lock_busy",
    "skipped_busy",
)

ERR_TERMINAL_JOB_STATUSES = (
    "error",
    "partial_error",
    "done_partial_error",
    "done_scan_failed",
    "cancelled",
    "expired",
    "interrupted",
)

TERMINAL_JOB_STATUSES = OK_TERMINAL_JOB_STATUSES + ERR_TERMINAL_JOB_STATUSES


class LegacySchemaError(RuntimeError):
    """Raised when a pre-v3 username-keyed database is opened without running migrate_v3."""


def get_nd_instance_key(navidrome_url: str = "") -> str:
    url = (navidrome_url or env_str("NAVIDROME_URL", "http://127.0.0.1:4533")).strip().rstrip("/").lower()
    return hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]


_DB_POOL_LOCAL = threading.local()


class _PooledConn:
    def __init__(self, real: sqlite3.Connection, release_cb) -> None:
        self._real = real
        self._release_cb = release_cb
        self._closed = False

    def __getattr__(self, name: str):
        return getattr(self._real, name)

    @property
    def row_factory(self):
        return self._real.row_factory

    @row_factory.setter
    def row_factory(self, val) -> None:
        self._real.row_factory = val

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            if self._real.in_transaction:
                with contextlib.suppress(sqlite3.Error):
                    self._real.execute("ROLLBACK;")
        except sqlite3.Error:
            pass
        finally:
            self._release_cb()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()


def _open_configured_conn(target: Path) -> sqlite3.Connection:
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=30.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    conn.execute("PRAGMA busy_timeout=15000;")
    conn.execute("PRAGMA temp_store=MEMORY;")
    return conn


def get_conn(db_path: Path | None = None) -> sqlite3.Connection:
    if db_path is not None:
        return _open_configured_conn(Path(db_path))
    target = DB_FILE
    if getattr(_DB_POOL_LOCAL, "busy", False):
        return _open_configured_conn(target)

    cur_sig = None
    with contextlib.suppress(OSError):
        st = target.stat()
        cur_sig = (str(target), int(st.st_dev), int(st.st_ino))

    real = getattr(_DB_POOL_LOCAL, "conn", None)
    prev_sig = getattr(_DB_POOL_LOCAL, "sig", None)
    if real is not None:
        need_reopen = (cur_sig is not None and prev_sig != cur_sig)
        if not need_reopen:
            try:
                _ = real.in_transaction
            except sqlite3.Error:
                need_reopen = True
        if need_reopen:
            with contextlib.suppress(Exception):
                real.close()
            real = None

    if real is None:
        real = _open_configured_conn(target)
        with contextlib.suppress(OSError):
            st = target.stat()
            cur_sig = (str(target), int(st.st_dev), int(st.st_ino))
        _DB_POOL_LOCAL.conn = real
        _DB_POOL_LOCAL.sig = cur_sig

    _DB_POOL_LOCAL.busy = True

    def _release() -> None:
        _DB_POOL_LOCAL.busy = False

    return _PooledConn(real, _release)  # type: ignore[return-value]


@contextlib.contextmanager
def db_tx(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    conn = get_conn(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE;")
        yield conn
        conn.execute("COMMIT;")
        if db_path is None:
            _invalidate_settings_cache()
    except Exception:
        with contextlib.suppress(sqlite3.Error):
            conn.execute("ROLLBACK;")
        raise
    finally:
        conn.close()


def detect_db_schema_version(db_path: Path | None = None) -> int:
    target = Path(db_path) if db_path is not None else DB_FILE
    if not target.is_file() or target.stat().st_size == 0:
        return 0
    conn = sqlite3.connect(f"file:{target}?mode=ro", uri=True, timeout=5.0)
    try:
        tables = {
            str(r[0])
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        if not tables:
            return 0
        if "app_settings" in tables:
            row = conn.execute("SELECT value FROM app_settings WHERE key='schema_version'").fetchone()
            if row and str(row[0]).strip().isdigit():
                return int(str(row[0]).strip())
        if "users" in tables:
            cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(users)").fetchall()}
            pk_cols = [str(r[1]) for r in conn.execute("PRAGMA table_info(users)").fetchall() if int(r[5] or 0) > 0]
            if pk_cols == ["user_id"]:
                return 3
            if "username" in cols:
                return 2
        return 1
    finally:
        conn.close()


def is_legacy_v2_db(db_path: Path | None = None) -> bool:
    ver = detect_db_schema_version(db_path)
    return 0 < ver < SCHEMA_VERSION


def create_v3_schema(conn: sqlite3.Connection) -> None:
    """Single source of truth for schema_version = 3 DDL (used by init_db and migrate_v3)."""
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS app_settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS users (
            user_id TEXT PRIMARY KEY,
            username TEXT NOT NULL UNIQUE COLLATE NOCASE,
            nd_instance_key TEXT NOT NULL DEFAULT '',
            nd_external_id TEXT NOT NULL DEFAULT '',
            auth_version INTEGER NOT NULL DEFAULT 1,
            is_admin INTEGER NOT NULL DEFAULT 0,
            sso_enabled INTEGER NOT NULL DEFAULT 0,
            sso_explicitly_blocked INTEGER NOT NULL DEFAULT 0,
            service_active INTEGER NOT NULL DEFAULT 1,
            lb_user TEXT NOT NULL DEFAULT '',
            lb_token_enc TEXT NOT NULL DEFAULT '',
            nd_token_enc TEXT NOT NULL DEFAULT '',
            nd_salt_enc TEXT NOT NULL DEFAULT '',
            quota_gb REAL NOT NULL DEFAULT 5.0,
            provider_priority_json TEXT NOT NULL DEFAULT '["yadal","yamdl","gamdl"]',
            weekly_playlists_enabled INTEGER NOT NULL DEFAULT 1,
            weekly_download_missing INTEGER NOT NULL DEFAULT 1,
            yamdl_lossy_policy TEXT NOT NULL DEFAULT 'auto',
            ui_lang TEXT NOT NULL DEFAULT '',
            ui_theme TEXT NOT NULL DEFAULT '',
            pl_total_tracks INTEGER,
            pl_max_per_artist INTEGER,
            pl_local_pct INTEGER,
            pl_enhance_uniqueness INTEGER NOT NULL DEFAULT 0,
            last_run_at REAL NOT NULL DEFAULT 0.0,
            last_run_status TEXT NOT NULL DEFAULT '',
            created_at REAL NOT NULL DEFAULT 0.0
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_users_nd_identity
            ON users(nd_instance_key, nd_external_id)
            WHERE nd_instance_key != '' AND nd_external_id != '';

        CREATE TABLE IF NOT EXISTS user_storage (
            user_id TEXT PRIMARY KEY REFERENCES users(user_id) ON DELETE CASCADE,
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

        CREATE TABLE IF NOT EXISTS apple_isrc_cache (
            isrc TEXT NOT NULL,
            storefront TEXT NOT NULL DEFAULT '',
            song_id TEXT NOT NULL DEFAULT '',
            url TEXT NOT NULL,
            artist TEXT NOT NULL DEFAULT '',
            title TEXT NOT NULL DEFAULT '',
            album TEXT NOT NULL DEFAULT '',
            audio_traits_json TEXT NOT NULL DEFAULT '[]',
            release_date TEXT NOT NULL DEFAULT '',
            updated_at REAL NOT NULL DEFAULT 0.0,
            expires_at REAL NOT NULL DEFAULT 0.0,
            PRIMARY KEY (isrc, storefront)
        );
        CREATE INDEX IF NOT EXISTS idx_apple_isrc_exp ON apple_isrc_cache(expires_at);

        CREATE TABLE IF NOT EXISTS mb_retry_queue (
            mbid TEXT PRIMARY KEY,
            retry_after REAL NOT NULL DEFAULT 0.0,
            retry_streak INTEGER NOT NULL DEFAULT 0,
            added_at REAL NOT NULL DEFAULT 0.0
        );

        CREATE TABLE IF NOT EXISTS playlist_state (
            user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
            slot_name TEXT NOT NULL,
            playlist_id TEXT NOT NULL DEFAULT '',
            last_updated REAL NOT NULL DEFAULT 0.0,
            track_count INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (user_id, slot_name)
        );

        CREATE TABLE IF NOT EXISTS blacklist (
            user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
            norm TEXT NOT NULL,
            reason TEXT NOT NULL DEFAULT 'not_in_catalog',
            expires_at REAL NOT NULL DEFAULT 0.0,
            created_at REAL NOT NULL DEFAULT 0.0,
            PRIMARY KEY (user_id, norm)
        );

        CREATE TABLE IF NOT EXISTS managed_files (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
            file_path TEXT NOT NULL UNIQUE,
            target_path TEXT NOT NULL DEFAULT '',
            norm TEXT NOT NULL DEFAULT '',
            size_bytes INTEGER NOT NULL DEFAULT 0,
            source_provider TEXT NOT NULL DEFAULT '',
            dev_id INTEGER NOT NULL DEFAULT 0,
            inode INTEGER NOT NULL DEFAULT 0,
            mtime_ns INTEGER NOT NULL DEFAULT 0,
            sha256_prefix TEXT NOT NULL DEFAULT '',
            symlink_target TEXT NOT NULL DEFAULT '',
            generation INTEGER NOT NULL DEFAULT 1,
            identity_status TEXT NOT NULL DEFAULT 'verified',
            created_at REAL NOT NULL DEFAULT 0.0
        );
        CREATE INDEX IF NOT EXISTS idx_managed_user ON managed_files(user_id, created_at);

        CREATE TABLE IF NOT EXISTS global_library_index (
            norm TEXT NOT NULL,
            artist_norm TEXT NOT NULL DEFAULT '',
            file_path TEXT NOT NULL,
            dev_id INTEGER NOT NULL DEFAULT 0,
            size_bytes INTEGER NOT NULL DEFAULT 0,
            updated_at REAL NOT NULL DEFAULT 0.0,
            user_id TEXT NOT NULL DEFAULT '',
            music_root TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (user_id, file_path)
        );
        CREATE INDEX IF NOT EXISTS idx_global_norm ON global_library_index(norm);
        CREATE INDEX IF NOT EXISTS idx_global_user_norm ON global_library_index(user_id, norm);
        CREATE INDEX IF NOT EXISTS idx_global_file_path ON global_library_index(file_path);

        CREATE TABLE IF NOT EXISTS jobs_queue (
            job_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL DEFAULT '',
            username TEXT NOT NULL DEFAULT '',
            job_type TEXT NOT NULL,
            payload_json TEXT NOT NULL DEFAULT '{}',
            status TEXT NOT NULL DEFAULT 'queued',
            created_at REAL NOT NULL DEFAULT 0.0,
            started_at REAL NOT NULL DEFAULT 0.0,
            finished_at REAL NOT NULL DEFAULT 0.0,
            result_json TEXT NOT NULL DEFAULT '{}',
            error TEXT NOT NULL DEFAULT '',
            progress_pct REAL NOT NULL DEFAULT 0.0,
            progress_stage TEXT NOT NULL DEFAULT '',
            progress_detail TEXT NOT NULL DEFAULT '',
            cancel_requested INTEGER NOT NULL DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs_queue(status, created_at);
        CREATE INDEX IF NOT EXISTS idx_jobs_user ON jobs_queue(user_id, created_at);

        CREATE TABLE IF NOT EXISTS job_files (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            job_id TEXT NOT NULL,
            user_id TEXT NOT NULL DEFAULT '',
            file_path TEXT NOT NULL,
            dev_id INTEGER NOT NULL DEFAULT 0,
            inode INTEGER NOT NULL DEFAULT 0,
            size_bytes INTEGER NOT NULL DEFAULT 0,
            mtime_ns INTEGER NOT NULL DEFAULT 0,
            sha256_prefix TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'present',
            created_at REAL NOT NULL DEFAULT 0.0,
            UNIQUE(job_id, file_path)
        );
        CREATE INDEX IF NOT EXISTS idx_job_files_job ON job_files(job_id);

        CREATE TABLE IF NOT EXISTS local_auth (
            user_id TEXT PRIMARY KEY REFERENCES users(user_id) ON DELETE CASCADE,
            username TEXT NOT NULL UNIQUE COLLATE NOCASE,
            password_hash TEXT NOT NULL,
            is_admin INTEGER NOT NULL DEFAULT 0,
            must_change INTEGER NOT NULL DEFAULT 0,
            auth_version INTEGER NOT NULL DEFAULT 1,
            created_at REAL NOT NULL DEFAULT 0.0,
            updated_at REAL NOT NULL DEFAULT 0.0
        );

        CREATE TABLE IF NOT EXISTS local_sessions (
            token_hash TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES local_auth(user_id) ON DELETE CASCADE,
            created_at REAL NOT NULL DEFAULT 0.0,
            expires_at REAL NOT NULL DEFAULT 0.0,
            last_seen_at REAL NOT NULL DEFAULT 0.0,
            user_agent TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS idx_local_sess_exp ON local_sessions(expires_at);

        CREATE TABLE IF NOT EXISTS lb_warmup_jobs (
            job_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL DEFAULT '',
            username TEXT NOT NULL DEFAULT '',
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
        CREATE UNIQUE INDEX IF NOT EXISTS idx_lb_warmup_one_active
            ON lb_warmup_jobs(user_id)
            WHERE status IN ('queued', 'running');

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

        CREATE TABLE IF NOT EXISTS revoked_tokens (
            token_hash TEXT PRIMARY KEY,
            expires_at REAL NOT NULL DEFAULT 0.0,
            revoked_at REAL NOT NULL DEFAULT 0.0
        );
        CREATE INDEX IF NOT EXISTS idx_revoked_exp ON revoked_tokens(expires_at);

        CREATE TABLE IF NOT EXISTS playlist_schedule_batches (
            batch_id TEXT PRIMARY KEY,
            pending_users_json TEXT NOT NULL DEFAULT '[]',
            enqueued_users_json TEXT NOT NULL DEFAULT '[]',
            failed_users_json TEXT NOT NULL DEFAULT '[]',
            started_at REAL NOT NULL DEFAULT 0.0,
            completed_at REAL NOT NULL DEFAULT 0.0
        );

        CREATE TABLE IF NOT EXISTS web_sessions (
            token_hash TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
            auth_type TEXT NOT NULL DEFAULT 'navidrome',
            auth_version INTEGER NOT NULL DEFAULT 1,
            csrf_token_hash TEXT NOT NULL,
            nd_token_enc TEXT NOT NULL DEFAULT '',
            created_at REAL NOT NULL DEFAULT 0.0,
            expires_at REAL NOT NULL DEFAULT 0.0,
            last_seen_at REAL NOT NULL DEFAULT 0.0,
            user_agent TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS idx_web_sess_exp ON web_sessions(expires_at);
        CREATE INDEX IF NOT EXISTS idx_web_sess_user ON web_sessions(user_id);
        """
    )
    conn.execute(
        "INSERT INTO app_settings(key, value) VALUES('schema_version', ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (str(SCHEMA_VERSION),),
    )


def _ensure_global_library_index_pk(conn: sqlite3.Connection) -> None:
    """Idempotently upgrades global_library_index PK from (file_path) to (user_id, file_path)."""
    info = conn.execute("PRAGMA table_info(global_library_index)").fetchall()
    if not info:
        return
    pk_cols = [str(r[1]) for r in sorted(info, key=lambda x: int(x[5] or 0)) if int(r[5] or 0) > 0]
    if pk_cols == ["user_id", "file_path"]:
        conn.execute("CREATE INDEX IF NOT EXISTS idx_global_file_path ON global_library_index(file_path)")
        return
    conn.execute("BEGIN IMMEDIATE;")
    try:
        info_tx = conn.execute("PRAGMA table_info(global_library_index)").fetchall()
        pk_tx = [str(r[1]) for r in sorted(info_tx, key=lambda x: int(x[5] or 0)) if int(r[5] or 0) > 0]
        if pk_tx == ["user_id", "file_path"]:
            conn.execute("CREATE INDEX IF NOT EXISTS idx_global_file_path ON global_library_index(file_path)")
            conn.execute("COMMIT;")
            return
        old_cnt = int(conn.execute("SELECT COUNT(*) FROM global_library_index").fetchone()[0] or 0)
        conn.execute("DROP TABLE IF EXISTS global_library_index_v3new")
        conn.execute(
            """
            CREATE TABLE global_library_index_v3new (
                norm TEXT NOT NULL,
                artist_norm TEXT NOT NULL DEFAULT '',
                file_path TEXT NOT NULL,
                dev_id INTEGER NOT NULL DEFAULT 0,
                size_bytes INTEGER NOT NULL DEFAULT 0,
                updated_at REAL NOT NULL DEFAULT 0.0,
                user_id TEXT NOT NULL DEFAULT '',
                music_root TEXT NOT NULL DEFAULT '',
                PRIMARY KEY (user_id, file_path)
            )
            """
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO global_library_index_v3new(
                norm, artist_norm, file_path, dev_id, size_bytes, updated_at, user_id, music_root
            )
            SELECT
                norm, artist_norm, file_path, dev_id, size_bytes, updated_at,
                COALESCE(user_id, ''), COALESCE(music_root, '')
            FROM global_library_index
            """
        )
        new_cnt = int(conn.execute("SELECT COUNT(*) FROM global_library_index_v3new").fetchone()[0] or 0)
        if new_cnt != old_cnt:
            raise RuntimeError(f"global_library_index rebuild row count mismatch ({old_cnt} -> {new_cnt})")
        conn.execute("DROP TABLE global_library_index")
        conn.execute("ALTER TABLE global_library_index_v3new RENAME TO global_library_index")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_global_norm ON global_library_index(norm)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_global_user_norm ON global_library_index(user_id, norm)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_global_file_path ON global_library_index(file_path)")
        conn.execute("COMMIT;")
        log_msg(f"Migrated global_library_index PK to (user_id, file_path) safely ({new_cnt} rows preserved)")
    except BaseException:
        with contextlib.suppress(sqlite3.Error):
            conn.execute("ROLLBACK;")
        raise


def _ensure_users_extra_columns(conn: sqlite3.Connection) -> None:
    cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(users)").fetchall()}
    if "pl_enhance_uniqueness" not in cols:
        conn.execute("ALTER TABLE users ADD COLUMN pl_enhance_uniqueness INTEGER NOT NULL DEFAULT 0")
        log_msg("Added users.pl_enhance_uniqueness column (default 0)")


def init_db() -> None:
    if is_legacy_v2_db():
        raise LegacySchemaError(
            "Legacy v2 database detected! Run 'python -m discovery_modules.migrate_v3 --migrate' "
            "before starting Daily Discovery v3."
        )
    conn = get_conn()
    try:
        create_v3_schema(conn)
        _ensure_users_extra_columns(conn)
        _ensure_global_library_index_pk(conn)
        ensure_master_key_sentinel(conn)
    finally:
        conn.close()


_SETTINGS_CACHE_LOCK = threading.Lock()
_SETTINGS_CACHE: dict[str, str] = {}
_SETTINGS_CACHE_TS = 0.0
_SETTINGS_CACHE_TTL = 2.0
_SETTINGS_DYNAMIC_PREFIXES = ("storage_progress:", "mb_prefetch_", "playlist_sync_")


def _invalidate_settings_cache() -> None:
    global _SETTINGS_CACHE_TS
    with _SETTINGS_CACHE_LOCK:
        _SETTINGS_CACHE_TS = 0.0
        _SETTINGS_CACHE.clear()


def get_setting(key: str, default: str = "") -> str:
    global _SETTINGS_CACHE_TS
    if not key.startswith(_SETTINGS_DYNAMIC_PREFIXES):
        now_m = time.monotonic()
        with _SETTINGS_CACHE_LOCK:
            if _SETTINGS_CACHE_TS > 0.0 and (now_m - _SETTINGS_CACHE_TS) < _SETTINGS_CACHE_TTL:
                return _SETTINGS_CACHE.get(key, default)
        conn = get_conn()
        try:
            rows = conn.execute("SELECT key, value FROM app_settings").fetchall()
            snap = {str(r["key"]): str(r["value"]) for r in rows}
        finally:
            conn.close()
        with _SETTINGS_CACHE_LOCK:
            _SETTINGS_CACHE.clear()
            _SETTINGS_CACHE.update(snap)
            _SETTINGS_CACHE_TS = time.monotonic()
            return _SETTINGS_CACHE.get(key, default)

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
    _invalidate_settings_cache()
    if conn is not None:
        conn.execute(sql, (key, value))
        return
    with db_tx() as tx_conn:
        tx_conn.execute(sql, (key, value))
    _invalidate_settings_cache()


def get_system_nd_creds() -> tuple[str, str, str]:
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


def _decrypt_user_row(row: sqlite3.Row | dict) -> dict:
    d = dict(row)
    uid = str(d.get("user_id") or "")
    uname = str(d.get("username") or "")
    dec_errors: list[str] = []
    for plain_k, enc_k in (("lb_token", "lb_token_enc"), ("nd_token", "nd_token_enc"), ("nd_salt", "nd_salt_enc")):
        ct = str(d.get(enc_k) or "")
        if not ct:
            d[plain_k] = ""
            d[f"{plain_k}_decrypt_status"] = "empty"
            continue
        if ct.startswith("u3enc:"):
            val, st = decrypt_secret_detailed(ct, "", user_id=uid)
        elif ct.startswith("uenc:") and uname:
            val, st = decrypt_secret_detailed(ct, uname)
        elif ct.startswith(("uenc:", "enc:")):
            val, st = "", "unsupported_prefix"
        else:
            val, st = ct, "ok_legacy_plain"
        d[plain_k] = val
        d[f"{plain_k}_decrypt_status"] = st
        if st not in ("ok", "ok_legacy_plain", "empty"):
            dec_errors.append(f"{enc_k}:{st}")
    d["secret_decrypt_errors"] = dec_errors
    d["quota_gb"] = float(d["quota_gb"]) if d.get("quota_gb") is not None else 5.0
    d["ui_lang"] = (d.get("ui_lang") or "").strip()
    d["ui_theme"] = (d.get("ui_theme") or "").strip()
    d["sso_explicitly_blocked"] = bool(d.get("sso_explicitly_blocked", 0))
    d["weekly_download_missing"] = bool(d.get("weekly_download_missing", 1))
    try:
        parsed_prio = json.loads(d.get("provider_priority_json") or '["yadal","yamdl","gamdl"]')
        d["provider_priority"] = parsed_prio if isinstance(parsed_prio, list) else ["yadal", "yamdl", "gamdl"]
    except Exception:
        d["provider_priority"] = ["yadal", "yamdl", "gamdl"]
    return d


def resolve_user_id(identifier: str, *, conn: sqlite3.Connection | None = None) -> str:
    """Resolves either a 32-hex user_id or a username (COLLATE NOCASE) to canonical user_id."""
    val = str(identifier or "").strip()
    if not val:
        return ""
    own = conn is None
    c = get_conn() if own else conn
    try:
        if is_valid_user_id(val.lower()):
            row = c.execute("SELECT user_id FROM users WHERE user_id=?", (val.lower(),)).fetchone()
            if row:
                return str(row["user_id"])
        row = c.execute("SELECT user_id FROM users WHERE username=? COLLATE NOCASE", (val,)).fetchone()
        return str(row["user_id"]) if row else ""
    finally:
        if own:
            c.close()


def get_user_by_id(user_id: str) -> dict | None:
    uid = str(user_id or "").strip().lower()
    if not is_valid_user_id(uid):
        return None
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM users WHERE user_id=?", (uid,)).fetchone()
        return _decrypt_user_row(row) if row else None
    finally:
        conn.close()


def get_user_by_username(username: str) -> dict | None:
    uname = str(username or "").strip()
    if not uname:
        return None
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM users WHERE username=? COLLATE NOCASE", (uname,)).fetchone()
        return _decrypt_user_row(row) if row else None
    finally:
        conn.close()


def get_user_by_nd_identity(nd_instance_key: str, nd_external_id: str) -> dict | None:
    inst = str(nd_instance_key or "").strip()
    ext = str(nd_external_id or "").strip()
    if not (inst and ext):
        return None
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM users WHERE nd_instance_key=? AND nd_external_id=?",
            (inst, ext),
        ).fetchone()
        return _decrypt_user_row(row) if row else None
    finally:
        conn.close()


def get_user(identifier: str) -> dict | None:
    """Fetches user by canonical user_id or username."""
    val = str(identifier or "").strip()
    if not val:
        return None
    if is_valid_user_id(val.lower()):
        res = get_user_by_id(val.lower())
        if res is not None:
            return res
    return get_user_by_username(val)


def is_user_background_allowed(
    user_row: dict | None,
    *,
    conn: sqlite3.Connection | None = None,
) -> bool:
    """Checks whether a user is allowed to execute background jobs (SSO/local auth)."""
    if not user_row:
        return False
    mode_raw = env_str("APP_MODE", "full").strip().lower()
    if mode_raw in ("downloaders_only", "standalone", "downloaders"):
        uid = str(user_row.get("user_id") or "").strip()
        if not uid:
            return False
        own = conn is None
        c = get_conn() if own else conn
        try:
            row = c.execute("SELECT 1 FROM local_auth WHERE user_id=?", (uid,)).fetchone()
            return row is not None
        finally:
            if own:
                c.close()
    if bool(user_row.get("is_admin")):
        return True
    return bool(user_row.get("sso_enabled")) and not bool(user_row.get("sso_explicitly_blocked"))


def is_profile_non_empty(user_id: str, *, conn: sqlite3.Connection | None = None) -> bool:
    """Returns True if an unbound user_id already owns secrets, storage, playlists, jobs, or .enc files."""
    uid = str(user_id or "").strip().lower()
    if not is_valid_user_id(uid):
        return False
    own = conn is None
    c = get_conn() if own else conn
    try:
        urow = c.execute(
            "SELECT lb_user, lb_token_enc, nd_token_enc, nd_salt_enc FROM users WHERE user_id=?",
            (uid,),
        ).fetchone()
        if urow:
            if any(str(urow[k] or "").strip() for k in ("lb_user", "lb_token_enc", "nd_token_enc", "nd_salt_enc")):
                return True
        st_row = c.execute(
            "SELECT dirs_confirmed, music_root FROM user_storage WHERE user_id=?",
            (uid,),
        ).fetchone()
        if st_row and (int(st_row["dirs_confirmed"] or 0) == 1 or str(st_row["music_root"] or "").strip()):
            return True
        for tbl in ("playlist_state", "managed_files", "jobs_queue", "lb_warmup_jobs"):
            try:
                if c.execute(f"SELECT 1 FROM {tbl} WHERE user_id=? LIMIT 1", (uid,)).fetchone() is not None:
                    return True
            except sqlite3.Error:
                continue
    finally:
        if own:
            c.close()
    udir = (STATE_DIR / "users" / f"id_{uid}")
    if udir.is_dir():
        for enc_f in udir.rglob("*.enc"):
            with contextlib.suppress(OSError):
                if enc_f.is_file() and enc_f.stat().st_size > 0:
                    return True
    return False


def cancel_user_background_jobs(
    identifier: str,
    *,
    reason: str = "SSO disabled by administrator",
    job_types: tuple[str, ...] | None = None,
    conn: sqlite3.Connection | None = None,
) -> dict:
    """Cancels queued background tasks (and active/queued lb_warmup) for a user and returns report dict."""
    now = time.time()
    target_types = job_types or ("discovery_run", "weekly_sync", "provider_download", "nextcloud_scan")

    def _run(c: sqlite3.Connection) -> dict:
        uid = resolve_user_id(identifier, conn=c)
        if not uid:
            return {"jobs_queue_by_type": {}, "job_ids": [], "lb_warmup_ids": [], "lb_warmup_count": 0, "total": 0}
        ph = ",".join("?" for _ in target_types)
        rows = c.execute(
            f"SELECT job_id, job_type FROM jobs_queue "
            f"WHERE user_id=? AND job_type IN ({ph}) AND status IN ('queued', 'awaiting_lossy_confirm')",
            (uid, *target_types),
        ).fetchall()
        by_type: dict[str, int] = {}
        jids: list[str] = []
        for r in rows:
            jt = str(r["job_type"])
            by_type[jt] = by_type.get(jt, 0) + 1
            jids.append(str(r["job_id"]))
        if jids:
            jph = ",".join("?" for _ in jids)
            c.execute(
                f"UPDATE jobs_queue SET status='cancelled', cancel_requested=1, progress_stage='cancelled', "
                f"error=?, finished_at=? WHERE job_id IN ({jph})",
                (reason[:160], now, *jids),
            )
        w_ids: list[str] = []
        try:
            wrows = c.execute(
                "SELECT job_id FROM lb_warmup_jobs WHERE user_id=? AND status IN ('queued', 'running')",
                (uid,),
            ).fetchall()
            w_ids = [str(r["job_id"]) for r in wrows]
            if w_ids:
                wph = ",".join("?" for _ in w_ids)
                c.execute(
                    f"UPDATE lb_warmup_jobs SET status='cancelled', error=?, finished_at=? WHERE job_id IN ({wph})",
                    (reason[:160], now, *w_ids),
                )
        except sqlite3.Error:
            pass
        return {
            "jobs_queue_by_type": by_type,
            "job_ids": jids,
            "lb_warmup_ids": w_ids,
            "lb_warmup_count": len(w_ids),
            "total": len(jids) + len(w_ids),
        }

    if conn is not None:
        return _run(conn)
    with db_tx() as tx_conn:
        return _run(tx_conn)


def admin_bind_user_nd_identity(
    identifier: str,
    nd_instance_key: str,
    nd_external_id: str,
    *,
    force: bool = False,
) -> dict:
    """Explicit admin binding of an unbound (or forced) user_id to (nd_instance_key, nd_external_id)."""
    inst = str(nd_instance_key or "").strip()
    ext = str(nd_external_id or "").strip()
    if not (inst and ext):
        raise ValueError("nd_instance_key and nd_external_id are required")
    with db_tx() as conn:
        uid = resolve_user_id(identifier, conn=conn)
        if not uid:
            raise ValueError("User not found")
        row = conn.execute("SELECT user_id, username, nd_instance_key, nd_external_id FROM users WHERE user_id=?", (uid,)).fetchone()
        if not row:
            raise ValueError("User not found")
        cur_ext = str(row["nd_external_id"] or "").strip()
        cur_inst = str(row["nd_instance_key"] or "").strip()
        if cur_ext and (cur_ext != ext or (cur_inst and cur_inst != inst)) and not force:
            raise PermissionError(f"User already bound to a different Navidrome ID ({cur_ext})")
        clash = conn.execute(
            "SELECT user_id, username FROM users WHERE nd_instance_key=? AND nd_external_id=? AND user_id != ?",
            (inst, ext, uid),
        ).fetchone()
        if clash is not None:
            raise ValueError(f"Navidrome ID '{ext}' is already bound to '{clash['username']}' ({clash['user_id'][:8]})")
        conn.execute(
            "UPDATE users SET nd_instance_key=?, nd_external_id=?, auth_version=COALESCE(auth_version, 1) + 1 WHERE user_id=?",
            (inst, ext, uid),
        )
        invalidate_user_map_cache()
        return dict(conn.execute("SELECT * FROM users WHERE user_id=?", (uid,)).fetchone())


def ensure_user(
    username: str,
    *,
    user_id: str | None = None,
    nd_instance_key: str = "",
    nd_external_id: str = "",
    allow_legacy_bind: bool = False,
    allow_non_empty_bind: bool = False,
    is_admin: bool | None = None,
    sso_enabled: bool | None = None,
    sso_explicitly_blocked: bool | None = None,
    nd_token: str | None = None,
    nd_salt: str | None = None,
    clear_nd_creds: bool = False,
    conn: sqlite3.Connection | None = None,
) -> dict:
    """
    Creates or updates a v3 user anchored by immutable user_id and (nd_instance_key, nd_external_id).
    - Raises PermissionError('external_identity_mismatch') if username collides with another external ID.
    - Raises ValueError('username_conflict') if a rename collides with an existing different user.
    - Automatically increments auth_version on role change or SSO disable (W02).
    """
    now = time.time()
    uname_in = str(username or "").strip()
    inst_in = str(nd_instance_key or "").strip()
    ext_in = str(nd_external_id or "").strip()
    uid_in = str(user_id or "").strip().lower()
    if uid_in and not is_valid_user_id(uid_in):
        raise ValueError(f"Invalid user_id: {user_id!r}")
    default_quota = env_float("DEFAULT_USER_QUOTA_GB", 5.0)
    default_prio = json.dumps(
        [p.strip() for p in env_str("PROVIDER_PRIORITY", "yadal,yamdl,gamdl").split(",") if p.strip()]
    )

    def _run(c: sqlite3.Connection) -> dict:
        row = None
        if inst_in and ext_in:
            row = c.execute(
                "SELECT * FROM users WHERE nd_instance_key=? AND nd_external_id=?",
                (inst_in, ext_in),
            ).fetchone()
        if row is None and uid_in:
            row = c.execute("SELECT * FROM users WHERE user_id=?", (uid_in,)).fetchone()
        if row is None and uname_in:
            cand = c.execute("SELECT * FROM users WHERE username=? COLLATE NOCASE", (uname_in,)).fetchone()
            if cand is not None:
                cand_ext = str(cand["nd_external_id"] or "").strip()
                cand_inst = str(cand["nd_instance_key"] or "").strip()
                if inst_in and ext_in:
                    if cand_ext and (cand_ext != ext_in or (cand_inst and cand_inst != inst_in)):
                        raise PermissionError("external_identity_mismatch")
                    if not cand_ext and not allow_legacy_bind:
                        raise PermissionError("unverified_legacy_binding")
                row = cand

        if row is None:
            new_uid = uid_in or uuid.uuid4().hex
            if not uname_in:
                raise ValueError("username is required when creating a user")
            c.execute(
                """
                INSERT INTO users(
                    user_id, username, nd_instance_key, nd_external_id, auth_version,
                    is_admin, sso_enabled, sso_explicitly_blocked, service_active,
                    lb_user, lb_token_enc, nd_token_enc, nd_salt_enc,
                    quota_gb, provider_priority_json, weekly_playlists_enabled,
                    weekly_download_missing, yamdl_lossy_policy, ui_lang, ui_theme, created_at
                ) VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?, '', '', ?, ?, ?, ?, 1, 1, 'auto', '', '', ?)
                """,
                (
                    new_uid,
                    uname_in,
                    inst_in,
                    ext_in,
                    1 if is_admin else 0,
                    1 if (sso_enabled or is_admin) else 0,
                    1 if sso_explicitly_blocked else 0,
                    1 if is_admin else 0,
                    encrypt_user_secret(nd_token or "", new_uid),
                    encrypt_user_secret(nd_salt or "", new_uid),
                    default_quota,
                    default_prio,
                    now,
                ),
            )
            c.execute(
                "INSERT OR IGNORE INTO user_storage(user_id, updated_at) VALUES (?, ?)",
                (new_uid, now),
            )
            invalidate_user_map_cache()
            return dict(c.execute("SELECT * FROM users WHERE user_id=?", (new_uid,)).fetchone())

        uid = str(row["user_id"])
        updates: list[str] = []
        params: list[object] = []
        bump_av = False

        if uname_in and uname_in != str(row["username"]):
            conflict = c.execute(
                "SELECT user_id FROM users WHERE username=? COLLATE NOCASE AND user_id != ?",
                (uname_in, uid),
            ).fetchone()
            if conflict is not None:
                raise ValueError(f"username_conflict: '{uname_in}' is already bound to another user_id")
            updates.append("username=?")
            params.append(uname_in)
            # Keep mirrored display username in local_auth/jobs if needed
            c.execute("UPDATE local_auth SET username=? WHERE user_id=?", (uname_in, uid))

        if inst_in and ext_in:
            cur_ext = str(row["nd_external_id"] or "").strip()
            cur_inst = str(row["nd_instance_key"] or "").strip()
            if cur_ext and (cur_ext != ext_in or (cur_inst and cur_inst != inst_in)):
                raise PermissionError("external_identity_mismatch")
            if not cur_ext:
                eff_admin = bool(is_admin) if is_admin is not None else bool(row["is_admin"])
                if not eff_admin and not allow_non_empty_bind and is_profile_non_empty(uid, conn=c):
                    raise PermissionError("unbound_non_empty_profile_requires_admin")
                updates.append("nd_instance_key=?")
                params.append(inst_in)
                updates.append("nd_external_id=?")
                params.append(ext_in)

        if is_admin is not None:
            if int(bool(is_admin)) != int(row["is_admin"] or 0):
                bump_av = True
            updates.append("is_admin=?")
            params.append(1 if is_admin else 0)

        if sso_enabled is not None:
            new_sso = 1 if sso_enabled else 0
            if int(row["sso_enabled"] or 0) == 1 and new_sso == 0:
                bump_av = True
            updates.append("sso_enabled=?")
            params.append(new_sso)

        if sso_explicitly_blocked is not None:
            new_blk = 1 if sso_explicitly_blocked else 0
            if new_blk == 1 and int(row["sso_explicitly_blocked"] or 0) == 0:
                bump_av = True
            updates.append("sso_explicitly_blocked=?")
            params.append(new_blk)

        if clear_nd_creds:
            updates.append("nd_token_enc=''")
            updates.append("nd_salt_enc=''")
        else:
            if nd_token is not None:
                updates.append("nd_token_enc=?")
                params.append(encrypt_user_secret(nd_token, uid))
            if nd_salt is not None:
                updates.append("nd_salt_enc=?")
                params.append(encrypt_user_secret(nd_salt, uid))

        if bump_av:
            updates.append("auth_version=COALESCE(auth_version, 1) + 1")

        if updates:
            params.append(uid)
            c.execute(f"UPDATE users SET {', '.join(updates)} WHERE user_id=?", params)
            if "username=?" in updates:
                invalidate_user_map_cache()
        c.execute("INSERT OR IGNORE INTO user_storage(user_id, updated_at) VALUES (?, ?)", (uid, now))
        return dict(c.execute("SELECT * FROM users WHERE user_id=?", (uid,)).fetchone())

    if conn is not None:
        return _run(conn)
    with db_tx() as tx_conn:
        return _run(tx_conn)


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
            d["sso_explicitly_blocked"] = bool(d.get("sso_explicitly_blocked", 0))
            d["weekly_download_missing"] = bool(d.get("weekly_download_missing", 1))
            out.append(d)
        return out
    finally:
        conn.close()


def update_user_profile(
    identifier: str,
    *,
    service_active: bool | None = None,
    lb_user: str | None = None,
    lb_token: str | None = None,
    provider_priority: list[str] | None = None,
    weekly_playlists_enabled: bool | None = None,
    weekly_download_missing: bool | None = None,
    quota_gb: float | None = None,
    sso_enabled: bool | None = None,
    sso_explicitly_blocked: bool | None = None,
    yamdl_lossy_policy: str | None = None,
    ui_lang: str | None = None,
    ui_theme: str | None = None,
    last_run_at: float | None = None,
    last_run_status: str | None = None,
    pl_total_tracks: object = _UNSET,
    pl_max_per_artist: object = _UNSET,
    pl_local_pct: object = _UNSET,
    pl_enhance_uniqueness: bool | None = None,
    conn: sqlite3.Connection | None = None,
) -> None:
    def _run(c: sqlite3.Connection) -> None:
        uid = resolve_user_id(identifier, conn=c)
        if not uid:
            return
        updates: list[str] = []
        params: list[object] = []
        bump_av = False
        if service_active is not None:
            updates.append("service_active=?")
            params.append(1 if service_active else 0)
        if lb_user is not None:
            updates.append("lb_user=?")
            params.append(lb_user.strip())
        if lb_token is not None:
            updates.append("lb_token_enc=?")
            params.append(encrypt_user_secret(lb_token.strip(), uid))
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
            cur_row = c.execute("SELECT sso_enabled FROM users WHERE user_id=?", (uid,)).fetchone()
            if cur_row and int(cur_row["sso_enabled"] or 0) == 1 and not sso_enabled:
                bump_av = True
            updates.append("sso_enabled=?")
            params.append(1 if sso_enabled else 0)
        if sso_explicitly_blocked is not None:
            if sso_explicitly_blocked:
                bump_av = True
            updates.append("sso_explicitly_blocked=?")
            params.append(1 if sso_explicitly_blocked else 0)
        if yamdl_lossy_policy is not None:
            val_p = str(yamdl_lossy_policy).strip().lower()
            if val_p not in ("auto", "yes", "no"):
                raise ValueError("yamdl_lossy_policy must be 'auto', 'yes', or 'no'")
            updates.append("yamdl_lossy_policy=?")
            params.append(val_p)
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
        if pl_enhance_uniqueness is not None:
            updates.append("pl_enhance_uniqueness=?")
            params.append(1 if pl_enhance_uniqueness else 0)
        if bump_av:
            updates.append("auth_version=COALESCE(auth_version, 1) + 1")
        if not updates:
            return
        params.append(uid)
        c.execute(f"UPDATE users SET {', '.join(updates)} WHERE user_id=?", params)

    if conn is not None:
        _run(conn)
        return
    with db_tx() as tx_conn:
        _run(tx_conn)


def get_user_storage(identifier: str) -> dict:
    conn = get_conn()
    try:
        uid = resolve_user_id(identifier, conn=conn)
        if not uid:
            return {}
        row = conn.execute("SELECT * FROM user_storage WHERE user_id=?", (uid,)).fetchone()
        return dict(row) if row else {}
    finally:
        conn.close()


def upsert_user_storage(identifier: str, *, conn: sqlite3.Connection | None = None, **fields: object) -> None:
    allowed = {
        "music_root", "discovery_dir", "various_dir", "various_albums_dir",
        "nextcloud_enabled", "nc_occ_cmd", "nc_occ_profile", "nc_path_music", "nc_path_discovery",
        "nc_path_various", "nc_path_various_albums", "dirs_confirmed",
    }
    clean = {k: v for k, v in fields.items() if k in allowed}
    clean["updated_at"] = time.time()

    def _run(c: sqlite3.Connection) -> None:
        uid = resolve_user_id(identifier, conn=c)
        if not uid:
            return
        cols = ["user_id"] + list(clean.keys())
        vals = [uid] + list(clean.values())
        placeholders = ", ".join(["?"] * len(cols))
        updates = ", ".join(f"{k}=excluded.{k}" for k in clean)
        c.execute(
            f"INSERT INTO user_storage({', '.join(cols)}) VALUES({placeholders}) "
            f"ON CONFLICT(user_id) DO UPDATE SET {updates}",
            vals,
        )

    if conn is not None:
        _run(conn)
        return
    with db_tx() as tx_conn:
        _run(tx_conn)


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


def get_playlist_state(identifier: str) -> dict[str, dict]:
    conn = get_conn()
    try:
        uid = resolve_user_id(identifier, conn=conn)
        if not uid:
            return {}
        rows = conn.execute("SELECT * FROM playlist_state WHERE user_id=?", (uid,)).fetchall()
        return {r["slot_name"]: dict(r) for r in rows}
    finally:
        conn.close()


def upsert_playlist_state(
    identifier: str,
    slot_name: str,
    playlist_id: str,
    track_count: int,
    *,
    last_updated: float | None = None,
) -> None:
    ts = time.time() if last_updated is None else float(last_updated)
    with db_tx() as conn:
        uid = resolve_user_id(identifier, conn=conn)
        if not uid:
            return
        conn.execute(
            "INSERT INTO playlist_state(user_id, slot_name, playlist_id, last_updated, track_count) VALUES(?, ?, ?, ?, ?) "
            "ON CONFLICT(user_id, slot_name) DO UPDATE SET playlist_id=excluded.playlist_id, last_updated=excluded.last_updated, track_count=excluded.track_count",
            (uid, slot_name, playlist_id, ts, track_count),
        )


def get_blacklist(identifier: str, *, include_expired: bool = False) -> set[str]:
    conn = get_conn()
    try:
        uid = resolve_user_id(identifier, conn=conn)
        if not uid:
            return set()
        if include_expired:
            rows = conn.execute("SELECT norm FROM blacklist WHERE user_id=?", (uid,)).fetchall()
        else:
            now = time.time()
            rows = conn.execute(
                "SELECT norm FROM blacklist WHERE user_id=? AND (expires_at=0.0 OR expires_at > ?)",
                (uid, now),
            ).fetchall()
        return {str(r["norm"]) for r in rows}
    finally:
        conn.close()


def add_blacklist(
    identifier: str,
    norms: set[str],
    *,
    reason: str = "not_in_catalog",
    ttl_days: int | None = None,
) -> None:
    if not norms:
        return
    now = time.time()
    eff_days = env_int("BLACKLIST_TTL_DAYS", 30) if ttl_days is None else int(ttl_days)
    exp = (now + eff_days * 86400.0) if eff_days > 0 else 0.0
    with db_tx() as conn:
        uid = resolve_user_id(identifier, conn=conn)
        if not uid:
            return
        conn.executemany(
            "INSERT INTO blacklist(user_id, norm, reason, expires_at, created_at) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(user_id, norm) DO UPDATE SET reason=excluded.reason, expires_at=excluded.expires_at",
            [(uid, n, reason, exp, now) for n in norms if n],
        )


def clear_blacklist_by_reason(identifier: str, reason: str) -> int:
    with db_tx() as conn:
        uid = resolve_user_id(identifier, conn=conn)
        if not uid:
            return 0
        cur = conn.execute("DELETE FROM blacklist WHERE user_id=? AND reason=?", (uid, reason))
        return int(cur.rowcount or 0)


def normalize_managed_path(file_path: Path) -> str:
    return str(file_path.parent.resolve() / file_path.name)


def fingerprint_file_nofollow(fp: Path) -> tuple[int, int, int, int, str, str] | None:
    """
    Returns (dev_id, inode, size_bytes, mtime_ns, sha256_prefix, symlink_target)
    without following a final symlink. Returns None if missing or unsupported special file.
    """
    try:
        lst = os.lstat(str(fp))
    except OSError:
        return None
    if stat.S_ISLNK(lst.st_mode):
        try:
            target = os.readlink(str(fp))
        except OSError:
            return None
        return int(lst.st_dev), int(lst.st_ino), int(lst.st_size), int(lst.st_mtime_ns), "", target
    if not stat.S_ISREG(lst.st_mode):
        return None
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
        return int(st.st_dev), int(st.st_ino), int(st.st_size), int(st.st_mtime_ns), prefix_hash, ""
    finally:
        os.close(fd)


def register_managed_file(
    identifier: str,
    file_path: Path,
    norm: str,
    provider: str,
    *,
    target_path: str = "",
) -> None:
    mpath = normalize_managed_path(file_path)
    ident = fingerprint_file_nofollow(file_path)
    if ident is None:
        dev_id = inode = size = mtime_ns = 0
        sha_pref = sym_tgt = ""
        id_status = "legacy_unverified"
    else:
        dev_id, inode, size, mtime_ns, sha_pref, sym_tgt = ident
        id_status = "verified"
    now = time.time()
    with db_tx() as conn:
        uid = resolve_user_id(identifier, conn=conn)
        if not uid:
            return
        existing = conn.execute(
            "SELECT user_id, generation FROM managed_files WHERE file_path=?",
            (mpath,),
        ).fetchone()
        if existing and str(existing["user_id"]) != uid:
            log_msg(
                f"Blocked managed_files owner reassignment for '{mpath}' "
                f"(existing={existing['user_id']}, requested={uid})",
                level="WARN",
                user=uid,
            )
            return
        next_gen = (int(existing["generation"] or 1) + 1) if existing else 1
        conn.execute(
            """
            INSERT INTO managed_files(
                user_id, file_path, target_path, norm, size_bytes, source_provider,
                dev_id, inode, mtime_ns, sha256_prefix, symlink_target, generation, identity_status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(file_path) DO UPDATE SET
                target_path=excluded.target_path,
                norm=excluded.norm,
                size_bytes=excluded.size_bytes,
                source_provider=excluded.source_provider,
                dev_id=excluded.dev_id,
                inode=excluded.inode,
                mtime_ns=excluded.mtime_ns,
                sha256_prefix=excluded.sha256_prefix,
                symlink_target=excluded.symlink_target,
                generation=excluded.generation,
                identity_status=excluded.identity_status,
                created_at=excluded.created_at
            """,
            (uid, mpath, target_path or sym_tgt, norm, size, provider, dev_id, inode, mtime_ns, sha_pref, sym_tgt, next_gen, id_status, now),
        )


def get_managed_file(identifier: str, file_path: Path) -> dict | None:
    mpath = normalize_managed_path(file_path)
    conn = get_conn()
    try:
        uid = resolve_user_id(identifier, conn=conn)
        if not uid:
            return None
        row = conn.execute(
            "SELECT * FROM managed_files WHERE user_id=? AND file_path=?",
            (uid, mpath),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def is_managed_file(identifier: str, file_path: Path) -> bool:
    return get_managed_file(identifier, file_path) is not None


def mark_managed_file_status(file_path: Path, status: str) -> None:
    mpath = normalize_managed_path(file_path)
    with db_tx() as conn:
        conn.execute("UPDATE managed_files SET identity_status=? WHERE file_path=?", (status, mpath))


def list_managed_files_fifo(identifier: str) -> list[dict]:
    conn = get_conn()
    try:
        uid = resolve_user_id(identifier, conn=conn)
        if not uid:
            return []
        rows = conn.execute(
            "SELECT * FROM managed_files WHERE user_id=? ORDER BY created_at ASC",
            (uid,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def unregister_managed_file(file_path: Path) -> None:
    mpath = normalize_managed_path(file_path)
    with db_tx() as conn:
        conn.execute("DELETE FROM managed_files WHERE file_path=?", (mpath,))


def enqueue_job(job_id: str, identifier: str, job_type: str, payload: dict, *, username: str = "") -> None:
    with db_tx() as conn:
        uid = resolve_user_id(identifier, conn=conn)
        if not uid:
            raise ValueError(f"Unknown user for enqueue_job: {identifier!r}")
        urow = conn.execute("SELECT username FROM users WHERE user_id=?", (uid,)).fetchone()
        snap_name = username or (str(urow["username"]) if urow else "")
        conn.execute(
            "INSERT INTO jobs_queue(job_id, user_id, username, job_type, payload_json, status, created_at) "
            "VALUES(?, ?, ?, ?, ?, 'queued', ?)",
            (job_id, uid, snap_name, job_type, json.dumps(payload, ensure_ascii=False), time.time()),
        )


def enqueue_job_with_limits(
    job_id: str,
    identifier: str,
    job_type: str,
    payload: dict,
    *,
    username: str = "",
    max_total: int | None = None,
    max_per_user: int | None = None,
) -> tuple[bool, str, int]:
    total_cap = env_int("MAX_QUEUE_TOTAL", 50) if max_total is None else max_total
    user_cap = env_int("MAX_QUEUE_PER_USER", 10) if max_per_user is None else max_per_user
    pending_cap = env_int("MAX_AWAITING_CONFIRM_PER_USER", 5)
    with db_tx() as conn:
        uid = resolve_user_id(identifier, conn=conn)
        if not uid:
            return False, "user", 0
        urow = conn.execute("SELECT username FROM users WHERE user_id=?", (uid,)).fetchone()
        snap_name = username or (str(urow["username"]) if urow else "")
        if total_cap > 0:
            tot_row = conn.execute(
                "SELECT COUNT(*) AS c FROM jobs_queue WHERE status IN ('queued', 'running')"
            ).fetchone()
            if tot_row and int(tot_row["c"]) >= total_cap:
                return False, "total", total_cap
        if user_cap > 0:
            usr_row = conn.execute(
                "SELECT COUNT(*) AS c FROM jobs_queue WHERE user_id=? AND status IN ('queued', 'running')",
                (uid,),
            ).fetchone()
            if usr_row and int(usr_row["c"]) >= user_cap:
                return False, "user", user_cap
        if pending_cap > 0 and job_type == "provider_download":
            pend_row = conn.execute(
                "SELECT COUNT(*) AS c FROM jobs_queue WHERE user_id=? AND status='awaiting_lossy_confirm'",
                (uid,),
            ).fetchone()
            if pend_row and int(pend_row["c"]) >= pending_cap:
                return False, "user", pending_cap
        conn.execute(
            "INSERT INTO jobs_queue(job_id, user_id, username, job_type, payload_json, status, created_at) "
            "VALUES(?, ?, ?, ?, ?, 'queued', ?)",
            (job_id, uid, snap_name, job_type, json.dumps(payload, ensure_ascii=False), time.time()),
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
    total_cap = env_int("MAX_QUEUE_TOTAL", 50) if max_total is None else max_total
    user_cap = env_int("MAX_QUEUE_PER_USER", 10) if max_per_user is None else max_per_user
    with db_tx() as conn:
        row = conn.execute(
            "SELECT user_id, status, payload_json FROM jobs_queue WHERE job_id=?",
            (job_id,),
        ).fetchone()
        if not row:
            return False, "not_found", 0
        if str(row["status"]) != expected_status:
            return False, f"wrong_status:{row['status']}", 0
        uid = str(row["user_id"])
        if total_cap > 0:
            tot_row = conn.execute(
                "SELECT COUNT(*) AS c FROM jobs_queue WHERE status IN ('queued', 'running')"
            ).fetchone()
            if tot_row and int(tot_row["c"]) >= total_cap:
                return False, "total", total_cap
        if user_cap > 0:
            usr_row = conn.execute(
                "SELECT COUNT(*) AS c FROM jobs_queue WHERE user_id=? AND status IN ('queued', 'running')",
                (uid,),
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


def list_jobs(identifier: str | None = None, limit: int = 30) -> list[dict]:
    conn = get_conn()
    try:
        if identifier:
            uid = resolve_user_id(identifier, conn=conn)
            if not uid:
                return []
            rows = conn.execute(
                "SELECT * FROM jobs_queue WHERE user_id=? ORDER BY created_at DESC LIMIT ?",
                (uid, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM jobs_queue ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def list_active_zip_job_ids_for_user(user_id: str) -> list[str]:
    uid = str(user_id or "").strip().lower()
    if not is_valid_user_id(uid):
        return []
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT job_id FROM jobs_queue WHERE user_id=? AND job_type='provider_download' "
            "AND status IN ('ready', 'downloading', 'queued', 'running')",
            (uid,),
        ).fetchall()
        return [str(r["job_id"]) for r in rows]
    finally:
        conn.close()


def claim_next_job(job_types: tuple[str, ...] | None = None) -> dict | None:
    with db_tx() as conn:
        if job_types:
            ph = ",".join("?" for _ in job_types)
            row = conn.execute(
                f"SELECT * FROM jobs_queue WHERE status='queued' AND job_type IN ({ph}) ORDER BY created_at ASC LIMIT 1",
                tuple(job_types),
            ).fetchone()
        else:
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
            "SELECT job_id FROM jobs_queue "
            "WHERE status IN ('ready', 'downloading') "
            "OR (status IN ('interrupted', 'error', 'cancelled', 'expired', 'downloaded') "
            "AND (result_json LIKE '%\"job_dir\"%' OR result_json LIKE '%\"zip_path\"%' OR result_json LIKE '%\"ticket\"%'))"
        ).fetchall()
    finally:
        conn.close()

    for r in rows:
        job_id = str(r["job_id"])
        files_to_unlink: list[Path] = []
        dir_to_rmtree: Path | None = None

        with db_tx() as wconn:
            cur = wconn.execute("SELECT status, result_json FROM jobs_queue WHERE job_id=?", (job_id,)).fetchone()
            if not cur:
                continue
            st = str(cur["status"])
            if st not in ("ready", "downloading", "interrupted", "error", "cancelled", "expired", "downloaded"):
                continue
            res: dict = {}
            with contextlib.suppress(Exception):
                res = json.loads(cur["result_json"] or "{}")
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
                        if pt.get("in_flight"):
                            alive_count += 1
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
                                        files_to_unlink.append(zp_obj)
                            if not pt.get("expired"):
                                pt["expired"] = True
                                pt.pop("ticket", None)
                                pt.pop("in_flight", None)
                                changed = True
                        else:
                            alive_count += 1
                    if alive_count == 0:
                        if safe_jdir and safe_jdir.exists():
                            dir_to_rmtree = safe_jdir
                        final_st = "downloaded" if downloaded_count >= len(parts) else "expired"
                        wconn.execute(
                            "UPDATE jobs_queue SET status=?, finished_at=?, result_json=?, error=?, progress_stage=? WHERE job_id=?",
                            (final_st, now, json.dumps({"status": final_st, "parts": []}, ensure_ascii=False), "" if final_st == "downloaded" else "ZIP expired", final_st, job_id),
                        )
                    elif changed:
                        wconn.execute(
                            "UPDATE jobs_queue SET result_json=? WHERE job_id=?",
                            (json.dumps(res, ensure_ascii=False), job_id),
                        )
                else:
                    if res.get("in_flight"):
                        continue
                    exp = float(res.get("ticket_exp") or 0.0)
                    zp = str(res.get("zip_path") or "").strip()
                    missing_file = bool(zp) and not Path(zp).is_file()
                    if (exp and now > exp) or missing_file:
                        if safe_jdir and safe_jdir.exists():
                            dir_to_rmtree = safe_jdir
                        wconn.execute(
                            "UPDATE jobs_queue SET status='expired', finished_at=?, result_json=?, error='ZIP expired', progress_stage='expired' WHERE job_id=?",
                            (now, json.dumps({"status": "expired"}, ensure_ascii=False), job_id),
                        )
            else:
                if safe_jdir and safe_jdir.exists():
                    dir_to_rmtree = safe_jdir
                if jdir_str or res.get("zip_path") or res.get("ticket"):
                    cleaned = dict(res)
                    cleaned.pop("job_dir", None)
                    cleaned.pop("zip_path", None)
                    cleaned.pop("ticket", None)
                    wconn.execute(
                        "UPDATE jobs_queue SET result_json=? WHERE job_id=?",
                        (json.dumps(cleaned, ensure_ascii=False), job_id),
                    )

        for fp_u in files_to_unlink:
            with contextlib.suppress(OSError):
                fp_u.unlink(missing_ok=True)
        if dir_to_rmtree is not None:
            shutil.rmtree(dir_to_rmtree, ignore_errors=True)


def get_jobs_retention_settings() -> dict:
    def _days(key: str, default: int) -> int:
        raw = get_setting(key, "")
        try:
            v = int(float(raw)) if raw != "" else default
        except (TypeError, ValueError):
            v = default
        return max(10, min(3650, v))

    return {
        "ok_days": _days("jobs_retention_ok_days", 30),
        "err_days": _days("jobs_retention_err_days", 60),
        "min_days": 10,
        "max_days": 3650,
        "max_history": env_int("JOBS_MAX_HISTORY", 500),
    }


def set_jobs_retention_settings(*, ok_days: int, err_days: int) -> dict:
    if ok_days < 10 or ok_days > 3650:
        raise ValueError("ok_days must be between 10 and 3650")
    if err_days < 10 or err_days > 3650:
        raise ValueError("err_days must be between 10 and 3650")
    with db_tx() as conn:
        set_setting("jobs_retention_ok_days", str(int(ok_days)), conn=conn)
        set_setting("jobs_retention_err_days", str(int(err_days)), conn=conn)
    return get_jobs_retention_settings()


def cleanup_old_jobs(retention_hours: int | None = None, max_history: int | None = None) -> int:
    keep_max = env_int("JOBS_MAX_HISTORY", 500) if max_history is None else max_history
    terminal = TERMINAL_JOB_STATUSES
    placeholders = ",".join("?" for _ in terminal)
    deleted = 0
    now = time.time()

    if retention_hours is None:
        ret = get_jobs_retention_settings()
        buckets = (
            (OK_TERMINAL_JOB_STATUSES, ret["ok_days"] * 86400.0),
            (ERR_TERMINAL_JOB_STATUSES, ret["err_days"] * 86400.0),
        )
    else:
        buckets = ((terminal, retention_hours * 3600.0),) if retention_hours > 0 else ()

    with db_tx() as conn:
        confirm_cutoff = now - max(3600, env_int("AWAITING_CONFIRM_TTL_HOURS", 24) * 3600)
        conn.execute(
            "UPDATE jobs_queue SET status='expired', finished_at=?, error='Confirmation timed out' "
            "WHERE status='awaiting_lossy_confirm' AND COALESCE(NULLIF(finished_at, 0), created_at) < ?",
            (now, confirm_cutoff),
        )
        for st_tuple, age_sec in buckets:
            if age_sec <= 0 or not st_tuple:
                continue
            cutoff = now - age_sec
            ph = ",".join("?" for _ in st_tuple)
            cur = conn.execute(
                f"DELETE FROM jobs_queue WHERE status IN ({ph}) AND COALESCE(NULLIF(finished_at, 0), created_at) < ?",
                (*st_tuple, cutoff),
            )
            deleted += cur.rowcount or 0
            cur_w = conn.execute(
                f"DELETE FROM lb_warmup_jobs WHERE status IN ({ph}) AND COALESCE(NULLIF(finished_at, 0), created_at) < ?",
                (*st_tuple, cutoff),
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
        conn.execute(
            "DELETE FROM job_files "
            "WHERE status NOT IN ('conflict', 'io_error') "
            "AND job_id NOT IN (SELECT job_id FROM jobs_queue)"
        )
        conn.execute("DELETE FROM revoked_tokens WHERE expires_at > 0 AND expires_at <= ?", (now,))
        conn.execute("DELETE FROM web_sessions WHERE expires_at > 0 AND expires_at <= ?", (now,))
        conn.execute("DELETE FROM blacklist WHERE expires_at > 0 AND expires_at <= ?", (now,))
        conn.execute("DELETE FROM apple_isrc_cache WHERE expires_at > 0 AND expires_at <= ?", (now,))
    return deleted


def sync_admin_from_env(admin_username: str = "", *, only_missing: bool = False) -> None:
    init_db()
    admin_user = admin_username or env_str("ND_USER", "admin")
    cur_u = get_user_by_username(admin_user)
    nd_tok_val = env_str("ND_TOKEN", "") or None
    nd_salt_val = env_str("ND_SALT", "") or None
    if only_missing and cur_u and cur_u.get("nd_token") and cur_u.get("nd_salt"):
        nd_tok_val = None
        nd_salt_val = None
    row = ensure_user(
        admin_user,
        is_admin=True,
        sso_enabled=True,
        nd_token=nd_tok_val,
        nd_salt=nd_salt_val,
    )
    uid = str(row["user_id"])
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
    cur_st = get_user_storage(uid)
    if not (only_missing and cur_st.get("dirs_confirmed") and cur_st.get("music_root")):
        from discovery_modules.storage import confirm_and_setup_user_storage
        ok, msg = confirm_and_setup_user_storage(
            uid,
            music_root=mr, discovery_dir=dd, various_dir=vd, various_albums_dir=vad,
            nextcloud_enabled=nc_en, nc_occ_profile="",
            nc_path_music=nc_m, nc_path_discovery=nc_d,
            nc_path_various=nc_v, nc_path_various_albums=nc_va,
        )
        if not ok:
            log_msg(f"Admin storage verification failed during sync (dirs_confirmed=0): {msg}", level="WARN", user=admin_user)
            upsert_user_storage(
                uid, music_root=mr, discovery_dir=dd, various_dir=vd, various_albums_dir=vad,
                nextcloud_enabled=1 if nc_en else 0, nc_occ_profile="",
                nc_path_music=nc_m, nc_path_discovery=nc_d,
                nc_path_various=nc_v, nc_path_various_albums=nc_va, dirs_confirmed=0,
            )
    if env_str("LISTENBRAINZ_USER"):
        if not only_missing or not (cur_u and cur_u.get("lb_user")):
            lb_tok_val = env_str("LISTENBRAINZ_TOKEN") or None
            if only_missing and cur_u and cur_u.get("lb_token"):
                lb_tok_val = None
            update_user_profile(uid, lb_user=env_str("LISTENBRAINZ_USER"), lb_token=lb_tok_val)


def migrate_legacy_json_if_needed(
    admin_username: str = "",
    *,
    force_session_overwrite: bool = False,
    on_corrupted: str = "keep",
) -> dict:
    """In v3, initializes schema_version=3 (failing closed on unmigrated v2 DB) and ensures sentinel."""
    init_db()
    if get_setting("legacy_migrated") != "1":
        set_setting("legacy_migrated", "1")
    ensure_master_key_sentinel()
    return {"repaired": [], "corrupted": [], "migrated": []}


def update_job_progress(job_id: str, pct: float, stage: str = "", detail: str = "") -> None:
    if not job_id:
        return
    clamped = max(0.0, min(100.0, float(pct)))
    with contextlib.suppress(Exception):
        with db_tx() as conn:
            conn.execute(
                "UPDATE jobs_queue SET progress_pct=?, progress_stage=?, progress_detail=? WHERE job_id=?",
                (clamped, str(stage or "")[:64], str(detail or "")[:240], job_id),
            )


def set_storage_progress(identifier: str, payload: dict) -> None:
    uid = resolve_user_id(identifier)
    if not uid:
        return
    with contextlib.suppress(Exception):
        set_setting(f"storage_progress:{uid}", json.dumps(payload, ensure_ascii=False))


def get_storage_progress(identifier: str) -> dict:
    uid = resolve_user_id(identifier)
    if not uid:
        return {"status": "idle", "step": "", "percent": 0, "detail": "", "completed": []}
    raw = get_setting(f"storage_progress:{uid}", "")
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
    """Exact integer arithmetic (G03): rec_count is ALWAYS <= floor(eff_total * max_rec_pct / 100)."""
    limits = get_global_playlist_limits()
    ur = user_row or {}

    raw_tot = ur.get("pl_total_tracks")
    raw_art = ur.get("pl_max_per_artist")
    raw_loc = ur.get("pl_local_pct")

    saved_total = max(1, int(raw_tot)) if raw_tot is not None else limits["default_total_tracks"]
    saved_artist = max(0, int(raw_art)) if raw_art is not None else limits["default_max_per_artist"]
    saved_local = max(0, min(100, int(raw_loc))) if raw_loc is not None else limits["default_local_pct"]
    enhance_uniq = bool(int(ur.get("pl_enhance_uniqueness") or 0))

    eff_total = min(saved_total, limits["max_total"])
    eff_local = max(saved_local, limits["min_local_pct"])
    if limits["max_per_artist"] > 0:
        eff_artist = limits["max_per_artist"] if (saved_artist <= 0 or saved_artist > limits["max_per_artist"]) else saved_artist
    else:
        eff_artist = saved_artist

    max_rec_count = (eff_total * int(limits["max_rec_pct"])) // 100
    min_local_count = eff_total - max_rec_count
    local_count = max(min_local_count, min(eff_total, (eff_total * eff_local + 99) // 100))
    rec_count = eff_total - local_count
    unique_rec_target = (rec_count + 1) // 2 if enhance_uniq else 0
    overlap_rec_target = rec_count - unique_rec_target if enhance_uniq else rec_count

    c_tot = eff_total != saved_total
    c_art = eff_artist != saved_artist
    c_loc = eff_local != saved_local

    return {
        "saved": {
            "total_tracks": saved_total,
            "max_per_artist": saved_artist,
            "local_pct": saved_local,
            "rec_pct": 100 - saved_local,
            "enhance_uniqueness": enhance_uniq,
        },
        "effective": {
            "total_tracks": eff_total,
            "max_per_artist": eff_artist,
            "local_pct": eff_local,
            "rec_pct": 100 - eff_local,
            "local_count": local_count,
            "rec_count": rec_count,
            "min_local_count": min_local_count,
            "max_rec_count": max_rec_count,
            "enhance_uniqueness": enhance_uniq,
            "unique_rec_target": unique_rec_target,
            "overlap_rec_target": overlap_rec_target,
        },
        "limits": limits,
        "clamped": {
            "total_tracks": c_tot,
            "max_per_artist": c_art,
            "local_pct": c_loc,
            "any": bool(c_tot or c_art or c_loc),
        },
    }


def record_job_files(job_id: str, identifier: str, paths: list[Path | str]) -> None:
    if not job_id or not paths:
        return
    uid = resolve_user_id(identifier)
    if not uid:
        return
    now = time.time()
    rows = []
    for p in paths:
        if not p:
            continue
        fp = Path(p)
        if fp.is_symlink():
            continue
        ident = fingerprint_file_nofollow(fp)
        if ident is None:
            continue
        dev_id, inode, size_b, mtime_ns, sha_pref, sym_tgt = ident
        if sym_tgt:
            continue
        mpath = normalize_managed_path(fp)
        rows.append((job_id, uid, mpath, dev_id, inode, size_b, mtime_ns, sha_pref, "present", now))
    if not rows:
        return
    try:
        with db_tx() as conn:
            conn.executemany(
                "INSERT OR IGNORE INTO job_files"
                "(job_id, user_id, file_path, dev_id, inode, size_bytes, mtime_ns, sha256_prefix, status, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                rows,
            )
    except Exception as exc:
        log_msg(f"[JOB {job_id}] Failed to record job_files: {exc}", level="WARN", user=uid)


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


def count_job_files_bulk(job_ids: list[str], *, include_conflicts: bool = False) -> dict[str, int]:
    clean_ids = [str(j).strip() for j in job_ids if j and str(j).strip()]
    if not clean_ids:
        return {}
    out: dict[str, int] = {}
    conn = get_conn()
    try:
        for start in range(0, len(clean_ids), 200):
            chunk = clean_ids[start:start + 200]
            ph = ",".join("?" for _ in chunk)
            if include_conflicts:
                rows = conn.execute(
                    f"SELECT job_id, COUNT(*) AS c FROM job_files WHERE status != 'deleted' AND job_id IN ({ph}) GROUP BY job_id",
                    chunk,
                ).fetchall()
            else:
                rows = conn.execute(
                    f"SELECT job_id, COUNT(*) AS c FROM job_files WHERE status='present' AND job_id IN ({ph}) GROUP BY job_id",
                    chunk,
                ).fetchall()
            for r in rows:
                out[str(r["job_id"])] = int(r["c"] or 0)
        return out
    finally:
        conn.close()


def count_job_files(job_id: str, *, include_conflicts: bool = False) -> int:
    if not job_id:
        return 0
    conn = get_conn()
    try:
        if include_conflicts:
            row = conn.execute(
                "SELECT COUNT(*) AS c FROM job_files WHERE job_id=? AND status != 'deleted'",
                (job_id,),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT COUNT(*) AS c FROM job_files WHERE job_id=? AND status='present'",
                (job_id,),
            ).fetchone()
        return int(row["c"]) if row else 0
    finally:
        conn.close()


def delete_job_files_detailed(job_id: str, allowed_roots: list[Path]) -> dict[str, int]:
    """
    F04: Verifies identity with dir_fd + O_NOFOLLOW before unlinking.
    Preserves conflict / io_error rows in job_files with updated status; removes only deleted/missing rows.
    """
    stats = {"deleted": 0, "missing": 0, "conflict": 0, "io_error": 0, "skipped": 0}
    if not job_id:
        return stats
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT id, file_path, dev_id, inode, size_bytes, mtime_ns, sha256_prefix, status "
            "FROM job_files WHERE job_id=? ORDER BY id ASC",
            (job_id,),
        ).fetchall()
    finally:
        conn.close()
    if not rows:
        return stats
    roots = [r.resolve() for r in allowed_roots if r]
    ids_to_delete: list[int] = []
    status_updates: list[tuple[str, int]] = []
    parent_dirs: set[Path] = set()
    dir_flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)

    for r in rows:
        row_id = int(r["id"])
        fp = Path(str(r["file_path"]))
        rec_ino = int(r["inode"] or 0)
        if str(r["status"] or "") == "conflict":
            stats["conflict"] += 1
            stats["skipped"] += 1
            continue
        if rec_ino <= 0:
            stats["conflict"] += 1
            stats["skipped"] += 1
            status_updates.append(("conflict", row_id))
            continue
        try:
            if not fp.parent.is_dir():
                stats["missing"] += 1
                ids_to_delete.append(row_id)
                continue
            parent_rp = fp.parent.resolve(strict=True)
            if not any((parent_rp == rt or parent_rp.is_relative_to(rt)) for rt in roots):
                stats["conflict"] += 1
                stats["skipped"] += 1
                status_updates.append(("conflict", row_id))
                continue
            p_fd = os.open(str(parent_rp), dir_flags)
            try:
                f_flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
                try:
                    fd = os.open(fp.name, f_flags, dir_fd=p_fd)
                except FileNotFoundError:
                    stats["missing"] += 1
                    ids_to_delete.append(row_id)
                    continue
                except OSError as oexc:
                    if oexc.errno == errno.ELOOP:
                        stats["conflict"] += 1
                        stats["skipped"] += 1
                        status_updates.append(("conflict", row_id))
                    else:
                        stats["io_error"] += 1
                        stats["skipped"] += 1
                        status_updates.append(("io_error", row_id))
                    continue
                try:
                    st = os.fstat(fd)
                    if not stat.S_ISREG(st.st_mode):
                        stats["conflict"] += 1
                        stats["skipped"] += 1
                        status_updates.append(("conflict", row_id))
                        continue
                    head = os.read(fd, 65536)
                    c_sha = hashlib.sha256(head).hexdigest()
                    if (
                        int(st.st_dev) != int(r["dev_id"] or 0)
                        or int(st.st_ino) != rec_ino
                        or int(st.st_size) != int(r["size_bytes"] or 0)
                        or int(st.st_mtime_ns) != int(r["mtime_ns"] or 0)
                        or (r["sha256_prefix"] and c_sha != str(r["sha256_prefix"]))
                    ):
                        log_msg(f"[JOB {job_id}] Refused deleting modified/replaced file at {fp}", level="WARN")
                        stats["conflict"] += 1
                        stats["skipped"] += 1
                        status_updates.append(("conflict", row_id))
                        continue
                finally:
                    os.close(fd)
                os.unlink(fp.name, dir_fd=p_fd)
                parent_dirs.add(parent_rp)
                stats["deleted"] += 1
                ids_to_delete.append(row_id)
            finally:
                os.close(p_fd)
        except OSError:
            stats["io_error"] += 1
            stats["skipped"] += 1
            status_updates.append(("io_error", row_id))

    for d in sorted(parent_dirs, key=lambda x: len(x.parts), reverse=True):
        with contextlib.suppress(OSError):
            if d not in roots and any(d.is_relative_to(rt) for rt in roots) and d.is_dir() and not any(d.iterdir()):
                d.rmdir()

    with contextlib.suppress(Exception):
        with db_tx() as wconn:
            if ids_to_delete:
                ph = ",".join("?" for _ in ids_to_delete)
                wconn.execute(f"DELETE FROM job_files WHERE id IN ({ph})", ids_to_delete)
            if status_updates:
                wconn.executemany("UPDATE job_files SET status=? WHERE id=?", status_updates)
    return stats


def delete_job_files(job_id: str, allowed_roots: list[Path]) -> tuple[int, int]:
    st = delete_job_files_detailed(job_id, allowed_roots)
    return st["deleted"], st["skipped"]


def get_playlist_schedule_status() -> dict:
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


def get_user_identity(identifier: str) -> dict:
    val = str(identifier or "").strip()
    if not val:
        return {
            "exists": False, "username": "", "user_id": "", "nd_instance_key": "",
            "nd_external_id": "", "auth_version": 0, "sso_enabled": False,
            "sso_explicitly_blocked": False, "is_admin": False, "has_local_auth": False,
        }
    conn = get_conn()
    try:
        uid = resolve_user_id(val, conn=conn)
        urow = conn.execute("SELECT * FROM users WHERE user_id=?", (uid,)).fetchone() if uid else None
        larow = conn.execute("SELECT * FROM local_auth WHERE user_id=?", (uid,)).fetchone() if uid else None
        if not urow and not larow:
            return {
                "exists": False, "username": val, "user_id": "", "nd_instance_key": "",
                "nd_external_id": "", "auth_version": 0, "sso_enabled": False,
                "sso_explicitly_blocked": False, "is_admin": False, "has_local_auth": False,
            }
        u_av = int(urow["auth_version"] or 1) if urow else 1
        l_av = int(larow["auth_version"] or 1) if larow else 0
        return {
            "exists": True,
            "username": str(urow["username"] if urow else larow["username"]),
            "user_id": str(urow["user_id"] if urow else larow["user_id"]),
            "nd_instance_key": str(urow["nd_instance_key"] or "") if urow else "",
            "nd_external_id": str(urow["nd_external_id"] or "") if urow else "",
            "auth_version": u_av * 100000 + l_av if larow else u_av,
            "user_auth_version": u_av,
            "local_auth_version": l_av,
            "sso_enabled": bool(urow["sso_enabled"]) if urow else False,
            "sso_explicitly_blocked": bool(urow["sso_explicitly_blocked"]) if urow else False,
            "is_admin": bool(larow["is_admin"] if larow else (urow["is_admin"] if urow else False)),
            "has_local_auth": larow is not None,
        }
    finally:
        conn.close()


def increment_user_auth_version(identifier: str, *, conn: sqlite3.Connection | None = None) -> int:
    def _run(c: sqlite3.Connection) -> int:
        uid = resolve_user_id(identifier, conn=c)
        if not uid:
            return 0
        c.execute("UPDATE users SET auth_version=COALESCE(auth_version, 1) + 1 WHERE user_id=?", (uid,))
        r = c.execute("SELECT auth_version FROM users WHERE user_id=?", (uid,)).fetchone()
        return int(r["auth_version"] or 1) if r else 0

    if conn is not None:
        return _run(conn)
    with db_tx() as tx_conn:
        return _run(tx_conn)


def revoke_bearer_token(raw_token: str, expires_at: float = 0.0, *, verified: bool = False) -> None:
    """W03: verified tokens stay revoked up to their real exp (cap 365d); unverified capped to REVOKED_TOKEN_MAX_DAYS."""
    tok = (raw_token or "").strip()
    if not tok:
        return
    now = time.time()
    cap_days = env_int("REVOKED_VERIFIED_TOKEN_MAX_DAYS", 365) if verified else env_int("REVOKED_TOKEN_MAX_DAYS", 7)
    max_ttl = max(3600.0, float(cap_days) * 86400.0)
    try:
        cand_exp = float(expires_at) if expires_at else 0.0
    except (TypeError, ValueError):
        cand_exp = 0.0
    exp = min(cand_exp, now + max_ttl) if cand_exp > now else (now + max_ttl)
    thash = hashlib.sha256(tok.encode("utf-8", errors="ignore")).hexdigest()
    with db_tx() as conn:
        conn.execute("DELETE FROM revoked_tokens WHERE expires_at > 0 AND expires_at <= ?", (now,))
        conn.execute(
            "INSERT OR REPLACE INTO revoked_tokens(token_hash, expires_at, revoked_at) VALUES (?, ?, ?)",
            (thash, exp, now),
        )


def _hash_session_value(raw_val: str) -> str:
    return hashlib.sha256((raw_val or "").encode("utf-8", errors="ignore")).hexdigest()


def create_web_session(
    identifier: str,
    *,
    auth_type: str = "navidrome",
    nd_token: str = "",
    user_agent: str = "",
    ttl_sec: float | None = None,
    max_expires_at: float = 0.0,
    expected_auth_version: int | None = None,
) -> tuple[str, str, float]:
    """Creates an opaque server-side web session + CSRF token bound to immutable user_id."""
    import secrets
    now = time.time()
    def_hours = env_int("LOCAL_SESSION_TTL_HOURS", 168) if auth_type == "local" else env_int("WEB_SESSION_TTL_HOURS", 168)
    eff_ttl = max(300.0, float(ttl_sec) if ttl_sec is not None else float(def_hours) * 3600.0)
    exp = now + eff_ttl
    if max_expires_at and max_expires_at > now:
        exp = min(exp, float(max_expires_at))
    raw_sess = secrets.token_urlsafe(32)
    raw_csrf = secrets.token_urlsafe(32)
    s_hash = _hash_session_value(raw_sess)
    c_hash = _hash_session_value(raw_csrf)
    ua = (user_agent or "")[:200]
    with db_tx() as conn:
        uid = resolve_user_id(identifier, conn=conn)
        if not uid:
            raise PermissionError("User not found for web session.")
        if auth_type == "local":
            arow = conn.execute("SELECT auth_version FROM local_auth WHERE user_id=?", (uid,)).fetchone()
            if not arow:
                raise PermissionError("Local account not found.")
            av = int(arow["auth_version"] or 1)
            if expected_auth_version is not None and av != int(expected_auth_version):
                raise PermissionError("Credentials were updated during sign-in; please retry.")
            enc_nd = ""
        else:
            urow = conn.execute("SELECT auth_version FROM users WHERE user_id=?", (uid,)).fetchone()
            if not urow:
                raise PermissionError("User not found.")
            av = int(urow["auth_version"] or 1)
            if expected_auth_version is not None and av != int(expected_auth_version):
                raise PermissionError("Account state changed during sign-in; please retry.")
            enc_nd = encrypt_user_secret(nd_token, uid) if nd_token else ""
        conn.execute("DELETE FROM web_sessions WHERE expires_at > 0 AND expires_at <= ?", (now,))
        conn.execute(
            """
            INSERT INTO web_sessions(
                token_hash, user_id, auth_type, auth_version, csrf_token_hash,
                nd_token_enc, created_at, expires_at, last_seen_at, user_agent
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (s_hash, uid, auth_type, av, c_hash, enc_nd, now, exp, now, ua),
        )
    return raw_sess, raw_csrf, exp


def verify_web_session(raw_token: str) -> dict | None:
    """Verifies opaque session cookie, auth_version, and account eligibility."""
    tok = (raw_token or "").strip()
    if not tok or len(tok) > 256:
        return None
    s_hash = _hash_session_value(tok)
    now = time.time()
    conn = get_conn()
    try:
        row = conn.execute(
            """
            SELECT s.user_id, s.auth_type, s.auth_version AS sess_av, s.csrf_token_hash,
                   s.nd_token_enc, s.expires_at, s.last_seen_at,
                   u.username, u.is_admin, u.sso_enabled, u.sso_explicitly_blocked,
                   u.auth_version AS user_av
            FROM web_sessions s
            JOIN users u ON u.user_id = s.user_id
            WHERE s.token_hash=? AND s.expires_at > ?
            """,
            (s_hash, now),
        ).fetchone()
        if not row:
            return None
        uid = str(row["user_id"])
        atype = str(row["auth_type"] or "navidrome")
        must_change = False
        is_admin = bool(row["is_admin"])
        if atype == "local":
            lrow = conn.execute(
                "SELECT is_admin, must_change, auth_version FROM local_auth WHERE user_id=?",
                (uid,),
            ).fetchone()
            if not lrow or int(lrow["auth_version"] or 1) != int(row["sess_av"] or 0):
                return None
            is_admin = bool(lrow["is_admin"])
            must_change = bool(lrow["must_change"])
            nd_tok = ""
        else:
            if int(row["user_av"] or 1) != int(row["sess_av"] or 0):
                return None
            if not is_admin and (bool(row["sso_explicitly_blocked"]) or not bool(row["sso_enabled"])):
                return None
            ct_nd = str(row["nd_token_enc"] or "")
            nd_tok = decrypt_user_secret(ct_nd, uid) if ct_nd else ""
            if ct_nd and not nd_tok:
                return None
        last_seen = float(row["last_seen_at"] or 0.0)
    finally:
        conn.close()
    if (now - last_seen) >= 60.0:
        with contextlib.suppress(Exception):
            with db_tx() as wconn:
                wconn.execute("UPDATE web_sessions SET last_seen_at=? WHERE token_hash=?", (now, s_hash))
    return {
        "user_id": uid,
        "username": str(row["username"]),
        "is_admin": is_admin,
        "auth_type": atype,
        "must_change": must_change,
        "csrf_token_hash": str(row["csrf_token_hash"] or ""),
        "nd_token": nd_tok,
        "expires_at": float(row["expires_at"] or 0.0),
    }


def verify_web_session_csrf(raw_csrf: str, expected_hash: str) -> bool:
    import secrets
    tok = (raw_csrf or "").strip()
    if not tok or not expected_hash or len(tok) > 256:
        return False
    return secrets.compare_digest(_hash_session_value(tok), str(expected_hash))


def revoke_web_session(raw_token: str) -> None:
    tok = (raw_token or "").strip()
    if not tok:
        return
    with db_tx() as conn:
        conn.execute("DELETE FROM web_sessions WHERE token_hash=?", (_hash_session_value(tok),))


def revoke_all_web_sessions(identifier: str | None = None) -> int:
    with db_tx() as conn:
        if identifier:
            uid = resolve_user_id(identifier, conn=conn)
            if not uid:
                return 0
            cur = conn.execute("DELETE FROM web_sessions WHERE user_id=?", (uid,))
        else:
            cur = conn.execute("DELETE FROM web_sessions")
        return int(cur.rowcount or 0)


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
# ==========================================================================
# Global Apple Music ISRC -> Song URL Cache (shared per storefront)
# ==========================================================================

def get_apple_isrc_cache(isrc: str, storefront: str = "") -> dict | None:
    code = str(isrc or "").strip().upper()
    sf = str(storefront or "").strip().lower()
    if not code:
        return None
    now = time.time()
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT isrc, storefront, song_id, url, artist, title, album, audio_traits_json, release_date, updated_at, expires_at "
            "FROM apple_isrc_cache WHERE isrc=? AND storefront=? AND (expires_at=0.0 OR expires_at > ?)",
            (code, sf, now),
        ).fetchone()
        if not row:
            return None
        return {
            "isrc": str(row["isrc"]),
            "storefront": str(row["storefront"]),
            "song_id": str(row["song_id"]),
            "url": str(row["url"]),
            "artist": str(row["artist"]),
            "title": str(row["title"]),
            "album": str(row["album"]),
            "audio_traits": json.loads(row["audio_traits_json"] or "[]"),
            "release_date": str(row["release_date"]),
            "updated_at": float(row["updated_at"] or 0.0),
            "expires_at": float(row["expires_at"] or 0.0),
        }
    finally:
        conn.close()


def put_apple_isrc_cache(
    isrc: str,
    storefront: str,
    *,
    song_id: str,
    url: str,
    artist: str = "",
    title: str = "",
    album: str = "",
    audio_traits: list[str] | None = None,
    release_date: str = "",
    ttl_days: int | None = None,
) -> None:
    code = str(isrc or "").strip().upper()
    sf = str(storefront or "").strip().lower()
    clean_url = str(url or "").strip()
    if not code or not clean_url:
        return
    now = time.time()
    eff_days = env_int("APPLE_ISRC_CACHE_TTL_DAYS", 90) if ttl_days is None else int(ttl_days)
    exp = (now + eff_days * 86400.0) if eff_days > 0 else 0.0
    with db_tx() as conn:
        conn.execute(
            """
            INSERT INTO apple_isrc_cache(
                isrc, storefront, song_id, url, artist, title, album,
                audio_traits_json, release_date, updated_at, expires_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(isrc, storefront) DO UPDATE SET
                song_id=excluded.song_id,
                url=excluded.url,
                artist=excluded.artist,
                title=excluded.title,
                album=excluded.album,
                audio_traits_json=excluded.audio_traits_json,
                release_date=excluded.release_date,
                updated_at=excluded.updated_at,
                expires_at=excluded.expires_at
            """,
            (
                code,
                sf,
                str(song_id or ""),
                clean_url,
                str(artist or "")[:200],
                str(title or "")[:200],
                str(album or "")[:200],
                json.dumps(list(audio_traits or []), ensure_ascii=False),
                str(release_date or "")[:32],
                now,
                exp,
            ),
        )


def delete_apple_isrc_cache(isrc: str, storefront: str = "") -> None:
    code = str(isrc or "").strip().upper()
    sf = str(storefront or "").strip().lower()
    if not code:
        return
    with db_tx() as conn:
        conn.execute("DELETE FROM apple_isrc_cache WHERE isrc=? AND storefront=?", (code, sf))


def count_apple_isrc_cache() -> int:
    conn = get_conn()
    try:
        row = conn.execute("SELECT COUNT(*) AS c FROM apple_isrc_cache").fetchone()
        return int(row["c"]) if row else 0
    except Exception:
        return 0
    finally:
        conn.close()


def get_ytdlp_limits() -> dict:
    def _int_s(key: str, default: int, min_v: int, max_v: int) -> int:
        raw = get_setting(key, "")
        try:
            v = int(float(raw)) if raw != "" else default
        except (TypeError, ValueError):
            v = default
        return max(min_v, min(max_v, v))

    return {
        "max_video_mb": _int_s("ytdlp_max_video_mb", env_int("YTDLP_MAX_VIDEO_MB", 2000), 0, 100000),
        "max_audio_mb": _int_s("ytdlp_max_audio_mb", env_int("YTDLP_MAX_AUDIO_MB", 200), 0, 5000),
        "max_playlist_items": _int_s("ytdlp_max_playlist_items", env_int("YTDLP_MAX_PLAYLIST_ITEMS", 50), 1, 500),
    }


def set_ytdlp_limits(*, max_video_mb: int, max_audio_mb: int, max_playlist_items: int) -> dict:
    if max_video_mb < 0 or max_video_mb > 100000:
        raise ValueError("max_video_mb must be between 0 and 100000 (0 = unlimited)")
    if max_audio_mb < 0 or max_audio_mb > 5000:
        raise ValueError("max_audio_mb must be between 0 and 5000 (0 = unlimited)")
    if max_playlist_items < 1 or max_playlist_items > 500:
        raise ValueError("max_playlist_items must be between 1 and 500")
    with db_tx() as conn:
        set_setting("ytdlp_max_video_mb", str(int(max_video_mb)), conn=conn)
        set_setting("ytdlp_max_audio_mb", str(int(max_audio_mb)), conn=conn)
        set_setting("ytdlp_max_playlist_items", str(int(max_playlist_items)), conn=conn)
    return get_ytdlp_limits()
