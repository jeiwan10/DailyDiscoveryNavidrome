#!/usr/bin/env python3
"""
Shadow migration tool: Daily Discovery v2 (username-keyed) -> v3 (immutable UUID user_id).

Safety guarantees:
  - Never overwrites the live DB or user .enc files in place.
  - Refuses to generate a replacement .master.key if missing/corrupt (O02).
  - Re-encrypts every DB secret and .enc file with HKDF(salt=b'uid:<user_id>') and
    performs immediate byte-for-byte round-trip decryption verification.
  - Validates PRAGMA integrity_check and PRAGMA foreign_key_check before atomic swap.
  - Preserves original DB (daily_discovery.db.v2.bak.<ts>) and legacy user dirs
    (state/users/_legacy_v2_bak_<ts>/) so rollback never loses credentials.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import shutil
import sqlite3
import sys
import time
import uuid
from pathlib import Path
from typing import Any

from discovery_modules.config import DB_FILE, STATE_DIR, env_str
from discovery_modules.db import (
    SCHEMA_VERSION,
    create_v3_schema,
    detect_db_schema_version,
    get_nd_instance_key,
)
from discovery_modules.security import (
    SENTINEL_PLAINTEXT,
    SENTINEL_SETTING_KEY,
    MasterKeyMissingError,
    decrypt_secret_detailed,
    decrypt_user_secret,
    encrypt_secret,
    encrypt_user_secret,
    find_legacy_user_state_dir,
    get_master_key_file,
    is_valid_user_id,
    read_encrypted_bytes,
    read_encrypted_bytes_v3,
    verify_master_key_sentinel,
    write_encrypted_bytes_v3,
)

_PER_USER_SETTING_PREFIXES = (
    "yadal_session_idx:",
    "gamdl_storefront:",
    "gamdl_storefront_manual:",
    "storage_progress:",
    "mb_prefetch_act_ts:",
)


def _row_val(row: sqlite3.Row, col: str, default: Any = None) -> Any:
    return row[col] if col in row.keys() and row[col] is not None else default


def _load_navidrome_user_ids(nd_db_path: str = "") -> dict[str, str]:
    """Strictly read-only lookup of {user_name_lower: immutable_id} from navidrome.db if available."""
    cand_raw = (nd_db_path or env_str("NAVIDROME_DB_PATH", "")).strip()
    candidates = [Path(cand_raw)] if cand_raw else [
        Path("/var/lib/navidrome/navidrome.db"),
        Path("/opt/navidrome/navidrome.db"),
    ]
    out: dict[str, str] = {}
    for p in candidates:
        try:
            if not p.is_file():
                continue
            conn = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=5.0)
            try:
                tables = {
                    str(r[0])
                    for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
                }
                if "user" not in tables:
                    continue
                cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(user)").fetchall()}
                if "id" not in cols or "user_name" not in cols:
                    continue
                for r in conn.execute("SELECT id, user_name FROM user").fetchall():
                    uid_ext = str(r[0] or "").strip()
                    uname = str(r[1] or "").strip()
                    if uid_ext and uname:
                        out[uname.casefold()] = uid_ext
            finally:
                conn.close()
            if out:
                return out
        except Exception:
            continue
    return out


def _preserve_owner_like(ref_path: Path, target_path: Path) -> None:
    if not ref_path.exists() or not target_path.exists():
        return
    try:
        st = ref_path.stat()
        os.chown(str(target_path), st.st_uid, st.st_gid)
    except OSError:
        pass


def _copy_owner_tree(ref_path: Path, root_dir: Path) -> None:
    if not ref_path.exists() or not root_dir.exists():
        return
    try:
        st = ref_path.stat()
        uid, gid = st.st_uid, st.st_gid
    except OSError:
        return
    with contextlib.suppress(OSError):
        os.chown(str(root_dir), uid, gid)
    for cur_root, dirs, files in os.walk(root_dir):
        for name in dirs:
            with contextlib.suppress(OSError):
                os.chown(os.path.join(cur_root, name), uid, gid)
        for name in files:
            with contextlib.suppress(OSError):
                os.chown(os.path.join(cur_root, name), uid, gid)


def check_migration_status(
    *,
    db_file: Path | None = None,
    state_dir: Path | None = None,
    key_file: Path | None = None,
    navidrome_db: str = "",
) -> dict[str, Any]:
    eff_db = Path(db_file) if db_file is not None else DB_FILE
    eff_state = Path(state_dir) if state_dir is not None else STATE_DIR
    eff_key = Path(key_file) if key_file is not None else get_master_key_file()

    if not eff_db.is_file() or eff_db.stat().st_size == 0:
        return {
            "needs_migration": False,
            "schema_version": 0,
            "users_count": 0,
            "enc_files_count": 0,
            "db_secrets_count": 0,
            "key_ok": True,
            "key_status": "fresh_install",
            "nd_db_matches": 0,
            "reason": "no_existing_db",
        }

    ver = detect_db_schema_version(eff_db)
    key_ok, key_status = verify_master_key_sentinel(eff_db, eff_key)
    users_count = 0
    db_secrets = 0
    enc_files = 0
    usernames: list[str] = []

    conn = sqlite3.connect(f"file:{eff_db}?mode=ro", uri=True, timeout=5.0)
    conn.row_factory = sqlite3.Row
    try:
        tables = {str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "users" in tables:
            for r in conn.execute("SELECT * FROM users").fetchall():
                users_count += 1
                usernames.append(str(r["username"]))
                for col in ("lb_token_enc", "nd_token_enc", "nd_salt_enc"):
                    if col in r.keys() and str(r[col] or "").strip():
                        db_secrets += 1
    finally:
        conn.close()

    for uname in usernames:
        ldir = find_legacy_user_state_dir(uname, state_dir=eff_state)
        if ldir and ldir.is_dir():
            for p in ldir.rglob("*.enc"):
                if p.is_file() and not p.is_symlink():
                    enc_files += 1

    if 0 < ver < SCHEMA_VERSION and users_count > 0:
        nd_map = _load_navidrome_user_ids(navidrome_db)
        nd_matches = sum(1 for u in usernames if u.casefold() in nd_map)
    else:
        nd_matches = 0

    return {
        "needs_migration": (0 < ver < SCHEMA_VERSION) and users_count > 0,
        "schema_version": ver,
        "users_count": users_count,
        "enc_files_count": enc_files,
        "db_secrets_count": db_secrets,
        "key_ok": key_ok,
        "key_status": key_status,
        "nd_db_matches": nd_matches,
        "reason": "legacy_v2" if (0 < ver < SCHEMA_VERSION and users_count > 0) else ("already_v3" if ver >= SCHEMA_VERSION else "empty_db"),
    }


def _reencrypt_db_secret(ct: str, legacy_username: str, user_id: str, field_name: str) -> str:
    raw_ct = str(ct or "").strip()
    if not raw_ct:
        return ""
    if raw_ct.startswith("u3enc:"):
        plain, st = decrypt_secret_detailed(raw_ct, "", user_id=user_id)
        if st != "ok":
            raise RuntimeError(f"Failed to verify existing v3 secret '{field_name}' for '{legacy_username}' (status={st})")
        return raw_ct
    plain, st = decrypt_secret_detailed(raw_ct, legacy_username)
    if st not in ("ok", "ok_legacy_plain"):
        raise RuntimeError(f"Failed to decrypt legacy secret '{field_name}' for '{legacy_username}' (status={st})")
    if not plain:
        return ""
    new_ct = encrypt_user_secret(plain, user_id)
    rt_plain = decrypt_user_secret(new_ct, user_id)
    if rt_plain != plain:
        raise RuntimeError(f"Round-trip verification mismatch for DB secret '{field_name}' ({legacy_username})")
    return new_ct


def _reencrypt_user_dir_files(
    legacy_dir: Path,
    stage_user_dir: Path,
    legacy_username: str,
    user_id: str,
) -> int:
    stage_user_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(stage_user_dir, 0o750)
    owner_p = stage_user_dir / ".owner"
    owner_p.write_text(f"uid:{user_id}", encoding="utf-8")
    os.chmod(owner_p, 0o600)

    migrated = 0
    for src in sorted(legacy_dir.rglob("*.enc")):
        if not src.is_file() or src.is_symlink():
            continue
        rel = src.relative_to(legacy_dir)
        dst = stage_user_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        plain_bytes = read_encrypted_bytes(src, username=legacy_username)
        if src.stat().st_size > 0 and not plain_bytes:
            raise RuntimeError(f"Failed to decrypt legacy file '{src}' for user '{legacy_username}'")
        write_encrypted_bytes_v3(dst, plain_bytes, user_id)
        rt_bytes = read_encrypted_bytes_v3(dst, user_id)
        if rt_bytes != plain_bytes:
            raise RuntimeError(f"Round-trip verification mismatch for file '{src}' -> '{dst}'")
        os.chmod(dst, 0o600)
        migrated += 1
    return migrated


def _backup_sqlite_single_file(src_db: Path, dst_db: Path) -> None:
    src_conn = sqlite3.connect(str(src_db), timeout=30.0)
    dst_conn = sqlite3.connect(str(dst_db))
    try:
        with dst_conn:
            src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()
    os.chmod(dst_db, 0o600)


def migrate_v2_to_v3(
    *,
    db_file: Path | None = None,
    state_dir: Path | None = None,
    key_file: Path | None = None,
    navidrome_db: str = "",
    navidrome_url: str = "",
    dry_run: bool = False,
) -> dict[str, Any]:
    eff_db = Path(db_file) if db_file is not None else DB_FILE
    eff_state = Path(state_dir) if state_dir is not None else STATE_DIR
    eff_key = Path(key_file) if key_file is not None else get_master_key_file()

    status = check_migration_status(
        db_file=eff_db,
        state_dir=eff_state,
        key_file=eff_key,
        navidrome_db=navidrome_db,
    )
    if not status["needs_migration"]:
        return {"migrated": False, "status": status, "reason": status["reason"]}

    if not status["key_ok"]:
        raise MasterKeyMissingError(
            f"Master key verification failed ({status['key_status']}). Refusing to migrate!"
        )

    # Free space guard (require at least 3x DB size + 50 MB)
    db_size = eff_db.stat().st_size
    need_bytes = max(50 * 1024 * 1024, db_size * 3)
    free_bytes = shutil.disk_usage(eff_db.parent).free
    if free_bytes < need_bytes:
        raise RuntimeError(f"Insufficient disk space for shadow migration (need >= {need_bytes // (1024 * 1024)} MB)")

    ts = time.strftime("%Y%m%d_%H%M%S")
    inst_key = get_nd_instance_key(navidrome_url)
    nd_map = _load_navidrome_user_ids(navidrome_db)

    shadow_db = eff_db.with_name(f"{eff_db.name}.v3.tmp.{ts}")
    users_root = (eff_state / "users").resolve()
    users_root.mkdir(parents=True, exist_ok=True)
    stage_users_root = users_root / f".v3_stage_{ts}"
    legacy_bak_root = users_root / f"_legacy_v2_bak_{ts}"
    old_db_bak = eff_db.with_name(f"{eff_db.name}.v2.bak.{ts}")

    # Ensure we never collide with existing stage dir
    if stage_users_root.exists():
        shutil.rmtree(stage_users_root, ignore_errors=True)
    stage_users_root.mkdir(parents=True, exist_ok=True)

    # Preserve ownership reference
    ref_owner_path = eff_db if eff_db.exists() else eff_state

    summary: dict[str, Any] = {
        "migrated": False,
        "dry_run": dry_run,
        "users_migrated": 0,
        "db_secrets_verified": 0,
        "enc_files_verified": 0,
        "nd_ids_bound": 0,
        "settings_migrated": 0,
        "legacy_dirs_moved": [],
        "old_db_backup": "",
        "legacy_users_backup": "",
        "warnings": [],
    }

    old_conn: sqlite3.Connection | None = None
    new_conn: sqlite3.Connection | None = None
    try:
        old_conn = sqlite3.connect(f"file:{eff_db}?mode=ro", uri=True, timeout=30.0)
        old_conn.row_factory = sqlite3.Row
        old_tables = {
            str(r[0])
            for r in old_conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }

        new_conn = sqlite3.connect(str(shadow_db), timeout=30.0, isolation_level=None)
        new_conn.row_factory = sqlite3.Row
        create_v3_schema(new_conn)
        new_conn.execute("BEGIN IMMEDIATE;")

        uname_to_uid: dict[str, str] = {}
        uname_cf_to_uid: dict[str, str] = {}
        used_uids: set[str] = set()
        legacy_dirs_to_move: list[Path] = []
        seen_ext_ids: set[str] = set()

        # 1. Users + DB secret re-encryption + round-trip check
        u_rows = old_conn.execute("SELECT * FROM users").fetchall() if "users" in old_tables else []
        for r in u_rows:
            uname = str(r["username"]).strip()
            raw_uid = str(_row_val(r, "user_id", "") or "").strip().lower()
            if is_valid_user_id(raw_uid) and raw_uid not in used_uids:
                uid = raw_uid
            else:
                uid = uuid.uuid4().hex
                while uid in used_uids:
                    uid = uuid.uuid4().hex
            used_uids.add(uid)
            uname_to_uid[uname] = uid
            uname_cf_to_uid[uname.casefold()] = uid

            nd_ext = nd_map.get(uname.casefold(), "")
            u_inst = inst_key if nd_ext else ""
            if nd_ext:
                if nd_ext in seen_ext_ids:
                    summary["warnings"].append(f"Duplicate Navidrome ID '{nd_ext}' for '{uname}'; leaving unbound")
                    nd_ext = ""
                    u_inst = ""
                else:
                    seen_ext_ids.add(nd_ext)
                    summary["nd_ids_bound"] += 1

            new_lb = _reencrypt_db_secret(str(_row_val(r, "lb_token_enc", "")), uname, uid, "lb_token_enc")
            new_nt = _reencrypt_db_secret(str(_row_val(r, "nd_token_enc", "")), uname, uid, "nd_token_enc")
            new_ns = _reencrypt_db_secret(str(_row_val(r, "nd_salt_enc", "")), uname, uid, "nd_salt_enc")
            summary["db_secrets_verified"] += sum(1 for x in (new_lb, new_nt, new_ns) if x)

            new_conn.execute(
                """
                INSERT INTO users(
                    user_id, username, nd_instance_key, nd_external_id, auth_version,
                    is_admin, sso_enabled, sso_explicitly_blocked, service_active,
                    lb_user, lb_token_enc, nd_token_enc, nd_salt_enc,
                    quota_gb, provider_priority_json, weekly_playlists_enabled,
                    weekly_download_missing, yamdl_lossy_policy, ui_lang, ui_theme,
                    pl_total_tracks, pl_max_per_artist, pl_local_pct,
                    last_run_at, last_run_status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    uid,
                    uname,
                    u_inst,
                    nd_ext,
                    int(_row_val(r, "auth_version", 1)),
                    int(_row_val(r, "is_admin", 0)),
                    int(_row_val(r, "sso_enabled", 0)),
                    int(_row_val(r, "service_active", 1)),
                    str(_row_val(r, "lb_user", "")),
                    new_lb,
                    new_nt,
                    new_ns,
                    float(_row_val(r, "quota_gb", 5.0)),
                    str(_row_val(r, "provider_priority_json", '["yadal","yamdl","gamdl"]')),
                    int(_row_val(r, "weekly_playlists_enabled", 1)),
                    int(_row_val(r, "weekly_download_missing", 1)),
                    str(_row_val(r, "yamdl_lossy_policy", "auto")),
                    str(_row_val(r, "ui_lang", "")),
                    str(_row_val(r, "ui_theme", "")),
                    _row_val(r, "pl_total_tracks", None),
                    _row_val(r, "pl_max_per_artist", None),
                    _row_val(r, "pl_local_pct", None),
                    float(_row_val(r, "last_run_at", 0.0)),
                    str(_row_val(r, "last_run_status", "")),
                    float(_row_val(r, "created_at", 0.0)),
                ),
            )
            summary["users_migrated"] += 1

            # Re-encrypt legacy per-user .enc files into staging dir
            ldir = find_legacy_user_state_dir(uname, state_dir=eff_state)
            if ldir is not None and ldir.is_dir():
                cnt_files = _reencrypt_user_dir_files(ldir, stage_users_root / f"id_{uid}", uname, uid)
                summary["enc_files_verified"] += cnt_files
                if ldir not in legacy_dirs_to_move:
                    legacy_dirs_to_move.append(ldir)

        def _uid_of(name: Any) -> str:
            s = str(name or "").strip()
            if not s:
                return ""
            return uname_to_uid.get(s) or uname_cf_to_uid.get(s.casefold()) or ""

        # 2. app_settings (rewrite per-user keys, verify system secrets, set sentinel)
        if "app_settings" in old_tables:
            for r in old_conn.execute("SELECT key, value FROM app_settings").fetchall():
                k, v = str(r["key"]), str(r["value"])
                if k in ("schema_version", SENTINEL_SETTING_KEY):
                    continue
                if k in ("system_nd_token_enc", "system_nd_salt_enc") and v:
                    plain, st = decrypt_secret_detailed(v, "")
                    if st not in ("ok", "ok_legacy_plain"):
                        raise RuntimeError(f"Failed to verify system secret '{k}' (status={st})")
                    if st == "ok_legacy_plain":
                        v = encrypt_secret(plain, "")
                new_k = k
                for pref in _PER_USER_SETTING_PREFIXES:
                    if k.startswith(pref):
                        old_u = k[len(pref):]
                        mapped_uid = _uid_of(old_u)
                        if mapped_uid:
                            new_k = f"{pref}{mapped_uid}"
                            summary["settings_migrated"] += 1
                        break
                new_conn.execute(
                    "INSERT OR REPLACE INTO app_settings(key, value) VALUES(?, ?)",
                    (new_k, v),
                )

        # Write sentinel & schema_version=3
        sentinel_tok = encrypt_secret(SENTINEL_PLAINTEXT, "")
        new_conn.execute(
            "INSERT OR REPLACE INTO app_settings(key, value) VALUES(?, ?)",
            (SENTINEL_SETTING_KEY, sentinel_tok),
        )
        new_conn.execute(
            "INSERT OR REPLACE INTO app_settings(key, value) VALUES('schema_version', ?)",
            (str(SCHEMA_VERSION),),
        )

        # 3. user_storage
        if "user_storage" in old_tables:
            for r in old_conn.execute("SELECT * FROM user_storage").fetchall():
                uid = _uid_of(r["username"])
                if not uid:
                    summary["warnings"].append(f"Skipped orphan user_storage row for '{r['username']}'")
                    continue
                new_conn.execute(
                    """
                    INSERT OR REPLACE INTO user_storage(
                        user_id, music_root, discovery_dir, various_dir, various_albums_dir,
                        nextcloud_enabled, nc_occ_cmd, nc_occ_profile, nc_path_music,
                        nc_path_discovery, nc_path_various, nc_path_various_albums,
                        dirs_confirmed, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        uid,
                        str(_row_val(r, "music_root", "")),
                        str(_row_val(r, "discovery_dir", "")),
                        str(_row_val(r, "various_dir", "")),
                        str(_row_val(r, "various_albums_dir", "")),
                        int(_row_val(r, "nextcloud_enabled", 0)),
                        str(_row_val(r, "nc_occ_cmd", "")),
                        str(_row_val(r, "nc_occ_profile", "")),
                        str(_row_val(r, "nc_path_music", "")),
                        str(_row_val(r, "nc_path_discovery", "")),
                        str(_row_val(r, "nc_path_various", "")),
                        str(_row_val(r, "nc_path_various_albums", "")),
                        int(_row_val(r, "dirs_confirmed", 0)),
                        float(_row_val(r, "updated_at", 0.0)),
                    ),
                )

        # 4. mb_cache & mb_retry_queue
        if "mb_cache" in old_tables:
            rows = old_conn.execute("SELECT mbid, artist, title, isrcs_json, updated_at FROM mb_cache").fetchall()
            if rows:
                new_conn.executemany(
                    "INSERT OR REPLACE INTO mb_cache(mbid, artist, title, isrcs_json, updated_at) VALUES(?, ?, ?, ?, ?)",
                    [(str(r["mbid"]), str(r["artist"]), str(r["title"]), str(r["isrcs_json"]), float(r["updated_at"])) for r in rows],
                )
        if "mb_retry_queue" in old_tables:
            rows = old_conn.execute("SELECT mbid, retry_after, retry_streak, added_at FROM mb_retry_queue").fetchall()
            if rows:
                new_conn.executemany(
                    "INSERT OR REPLACE INTO mb_retry_queue(mbid, retry_after, retry_streak, added_at) VALUES(?, ?, ?, ?)",
                    [(str(r["mbid"]), float(r["retry_after"]), int(r["retry_streak"]), float(r["added_at"])) for r in rows],
                )

        # 5. playlist_state
        if "playlist_state" in old_tables:
            for r in old_conn.execute("SELECT * FROM playlist_state").fetchall():
                uid = _uid_of(r["username"])
                if not uid:
                    continue
                new_conn.execute(
                    "INSERT OR REPLACE INTO playlist_state(user_id, slot_name, playlist_id, last_updated, track_count) VALUES(?, ?, ?, ?, ?)",
                    (uid, str(r["slot_name"]), str(_row_val(r, "playlist_id", "")), float(_row_val(r, "last_updated", 0.0)), int(_row_val(r, "track_count", 0))),
                )

        # 6. blacklist
        if "blacklist" in old_tables:
            for r in old_conn.execute("SELECT * FROM blacklist").fetchall():
                uid = _uid_of(r["username"])
                if not uid:
                    continue
                new_conn.execute(
                    "INSERT OR IGNORE INTO blacklist(user_id, norm, reason, expires_at, created_at) VALUES(?, ?, 'not_in_catalog', 0.0, ?)",
                    (uid, str(r["norm"]), float(_row_val(r, "created_at", 0.0))),
                )

        # 7. managed_files (F01: existing rows marked legacy_unverified)
        if "managed_files" in old_tables:
            for r in old_conn.execute("SELECT * FROM managed_files").fetchall():
                uid = _uid_of(r["username"])
                if not uid:
                    summary["warnings"].append(f"Skipped orphan managed_files row '{r['file_path']}'")
                    continue
                new_conn.execute(
                    """
                    INSERT OR IGNORE INTO managed_files(
                        user_id, file_path, target_path, norm, size_bytes, source_provider,
                        dev_id, inode, mtime_ns, sha256_prefix, symlink_target,
                        generation, identity_status, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, 0, 0, 0, '', '', 1, 'legacy_unverified', ?)
                    """,
                    (
                        uid,
                        str(r["file_path"]),
                        str(_row_val(r, "target_path", "")),
                        str(_row_val(r, "norm", "")),
                        int(_row_val(r, "size_bytes", 0)),
                        str(_row_val(r, "source_provider", "")),
                        float(_row_val(r, "created_at", 0.0)),
                    ),
                )

        # 8. global_library_index
        if "global_library_index" in old_tables:
            for r in old_conn.execute("SELECT * FROM global_library_index").fetchall():
                uid = _uid_of(_row_val(r, "username", ""))
                new_conn.execute(
                    """
                    INSERT OR REPLACE INTO global_library_index(
                        norm, artist_norm, file_path, dev_id, size_bytes, updated_at, user_id, music_root
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(r["norm"]),
                        str(_row_val(r, "artist_norm", "")),
                        str(r["file_path"]),
                        int(_row_val(r, "dev_id", 0)),
                        int(_row_val(r, "size_bytes", 0)),
                        float(_row_val(r, "updated_at", 0.0)),
                        uid,
                        str(_row_val(r, "music_root", "")),
                    ),
                )

        # 9. jobs_queue & job_files
        if "jobs_queue" in old_tables:
            for r in old_conn.execute("SELECT * FROM jobs_queue").fetchall():
                uname = str(_row_val(r, "username", ""))
                uid = _uid_of(uname)
                payload_raw = str(_row_val(r, "payload_json", "{}"))
                new_conn.execute(
                    """
                    INSERT OR REPLACE INTO jobs_queue(
                        job_id, user_id, username, job_type, payload_json, status,
                        created_at, started_at, finished_at, result_json, error,
                        progress_pct, progress_stage, progress_detail, cancel_requested
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(r["job_id"]),
                        uid,
                        uname,
                        str(r["job_type"]),
                        payload_raw,
                        str(r["status"]),
                        float(_row_val(r, "created_at", 0.0)),
                        float(_row_val(r, "started_at", 0.0)),
                        float(_row_val(r, "finished_at", 0.0)),
                        str(_row_val(r, "result_json", "{}")),
                        str(_row_val(r, "error", "")),
                        float(_row_val(r, "progress_pct", 0.0)),
                        str(_row_val(r, "progress_stage", "")),
                        str(_row_val(r, "progress_detail", "")),
                        int(_row_val(r, "cancel_requested", 0)),
                    ),
                )

        if "job_files" in old_tables:
            for r in old_conn.execute("SELECT * FROM job_files").fetchall():
                uid = _uid_of(_row_val(r, "username", ""))
                new_conn.execute(
                    """
                    INSERT OR IGNORE INTO job_files(
                        job_id, user_id, file_path, dev_id, inode, size_bytes,
                        mtime_ns, sha256_prefix, status, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'present', ?)
                    """,
                    (
                        str(r["job_id"]),
                        uid,
                        str(r["file_path"]),
                        int(_row_val(r, "dev_id", 0)),
                        int(_row_val(r, "inode", 0)),
                        int(_row_val(r, "size_bytes", 0)),
                        int(_row_val(r, "mtime_ns", 0)),
                        str(_row_val(r, "sha256_prefix", "")),
                        float(_row_val(r, "created_at", 0.0)),
                    ),
                )

        # 10. local_auth & local_sessions
        if "local_auth" in old_tables:
            for r in old_conn.execute("SELECT * FROM local_auth").fetchall():
                uname = str(r["username"]).strip()
                uid = _uid_of(uname)
                if not uid:
                    uid = uuid.uuid4().hex
                    while uid in used_uids:
                        uid = uuid.uuid4().hex
                    used_uids.add(uid)
                    uname_to_uid[uname] = uid
                    uname_cf_to_uid[uname.casefold()] = uid
                    new_conn.execute(
                        "INSERT INTO users(user_id, username, is_admin, sso_enabled, service_active, created_at) VALUES(?, ?, ?, 1, 0, ?)",
                        (uid, uname, int(_row_val(r, "is_admin", 0)), float(_row_val(r, "created_at", 0.0))),
                    )
                    new_conn.execute("INSERT OR IGNORE INTO user_storage(user_id, updated_at) VALUES(?, ?)", (uid, time.time()))
                new_conn.execute(
                    """
                    INSERT OR REPLACE INTO local_auth(
                        user_id, username, password_hash, is_admin, must_change, auth_version, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        uid,
                        uname,
                        str(r["password_hash"]),
                        int(_row_val(r, "is_admin", 0)),
                        int(_row_val(r, "must_change", 0)),
                        int(_row_val(r, "auth_version", 1)),
                        float(_row_val(r, "created_at", 0.0)),
                        float(_row_val(r, "updated_at", 0.0)),
                    ),
                )

        if "local_sessions" in old_tables:
            for r in old_conn.execute("SELECT * FROM local_sessions").fetchall():
                uid = _uid_of(r["username"])
                if not uid:
                    continue
                new_conn.execute(
                    """
                    INSERT OR REPLACE INTO local_sessions(
                        token_hash, user_id, created_at, expires_at, last_seen_at, user_agent
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(r["token_hash"]),
                        uid,
                        float(_row_val(r, "created_at", 0.0)),
                        float(_row_val(r, "expires_at", 0.0)),
                        float(_row_val(r, "last_seen_at", 0.0)),
                        str(_row_val(r, "user_agent", "")),
                    ),
                )

        # 11. lb_warmup_jobs & lb_warmup_items
        if "lb_warmup_jobs" in old_tables:
            for r in old_conn.execute("SELECT * FROM lb_warmup_jobs").fetchall():
                uname = str(_row_val(r, "username", ""))
                uid = _uid_of(uname)
                new_conn.execute(
                    """
                    INSERT OR REPLACE INTO lb_warmup_jobs(
                        job_id, user_id, username, source, status, total_items, processed_items,
                        submitted_items, skipped_items, failed_items, current_item, error,
                        created_at, started_at, finished_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(r["job_id"]),
                        uid,
                        uname,
                        str(_row_val(r, "source", "text")),
                        str(_row_val(r, "status", "queued")),
                        int(_row_val(r, "total_items", 0)),
                        int(_row_val(r, "processed_items", 0)),
                        int(_row_val(r, "submitted_items", 0)),
                        int(_row_val(r, "skipped_items", 0)),
                        int(_row_val(r, "failed_items", 0)),
                        str(_row_val(r, "current_item", "")),
                        str(_row_val(r, "error", "")),
                        float(_row_val(r, "created_at", 0.0)),
                        float(_row_val(r, "started_at", 0.0)),
                        float(_row_val(r, "finished_at", 0.0)),
                    ),
                )
        if "lb_warmup_items" in old_tables:
            rows = old_conn.execute("SELECT job_id, artist, title, album, dedup_key, status, created_at FROM lb_warmup_items").fetchall()
            if rows:
                new_conn.executemany(
                    "INSERT OR IGNORE INTO lb_warmup_items(job_id, artist, title, album, dedup_key, status, created_at) VALUES(?, ?, ?, ?, ?, ?, ?)",
                    [(str(r["job_id"]), str(r["artist"]), str(r["title"]), str(_row_val(r, "album", "")), str(r["dedup_key"]), str(_row_val(r, "status", "pending")), float(_row_val(r, "created_at", 0.0))) for r in rows],
                )

        # 12. revoked_tokens & playlist_schedule_batches
        if "revoked_tokens" in old_tables:
            rows = old_conn.execute("SELECT token_hash, expires_at, revoked_at FROM revoked_tokens").fetchall()
            if rows:
                new_conn.executemany(
                    "INSERT OR REPLACE INTO revoked_tokens(token_hash, expires_at, revoked_at) VALUES(?, ?, ?)",
                    [(str(r["token_hash"]), float(r["expires_at"]), float(r["revoked_at"])) for r in rows],
                )
        if "playlist_schedule_batches" in old_tables:
            for r in old_conn.execute("SELECT * FROM playlist_schedule_batches").fetchall():
                def _map_list(raw_j: str) -> str:
                    arr = json.loads(raw_j or "[]")
                    return json.dumps([_uid_of(x) or x for x in arr if x], ensure_ascii=False)
                new_conn.execute(
                    """
                    INSERT OR REPLACE INTO playlist_schedule_batches(
                        batch_id, pending_users_json, enqueued_users_json, failed_users_json, started_at, completed_at
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(r["batch_id"]),
                        _map_list(str(_row_val(r, "pending_users_json", "[]"))),
                        _map_list(str(_row_val(r, "enqueued_users_json", "[]"))),
                        _map_list(str(_row_val(r, "failed_users_json", "[]"))),
                        float(_row_val(r, "started_at", 0.0)),
                        float(_row_val(r, "completed_at", 0.0)),
                    ),
                )

        new_conn.execute("COMMIT;")

        # 13. Verify integrity & foreign keys on shadow DB
        ic = new_conn.execute("PRAGMA integrity_check;").fetchone()
        if not ic or str(ic[0]) != "ok":
            raise RuntimeError(f"Shadow DB integrity_check failed: {ic}")
        fk_errs = new_conn.execute("PRAGMA foreign_key_check;").fetchall()
        if fk_errs:
            raise RuntimeError(f"Shadow DB foreign_key_check failed ({len(fk_errs)} violations)")

        new_conn.close()
        new_conn = None
        old_conn.close()
        old_conn = None

        # Verify sentinel against master key
        ok_s, st_s = verify_master_key_sentinel(shadow_db, eff_key)
        if not ok_s:
            raise RuntimeError(f"Shadow DB master key sentinel verification failed ({st_s})")

        if dry_run:
            summary["migrated"] = False
            shadow_db.unlink(missing_ok=True)
            shutil.rmtree(stage_users_root, ignore_errors=True)
            return summary

        # 14. Preflight ALL target paths BEFORE moving a single directory (#24)
        staged_dirs = [p for p in sorted(stage_users_root.iterdir()) if p.is_dir()]
        for staged_id_dir in staged_dirs:
            final_id_dir = users_root / staged_id_dir.name
            if final_id_dir.exists():
                raise RuntimeError(f"Refusing to overwrite existing v3 user directory: {final_id_dir}")
        if legacy_dirs_to_move and legacy_bak_root.exists():
            raise RuntimeError(f"Legacy backup target already exists: {legacy_bak_root}")
        if shadow_db.parent.resolve() != eff_db.parent.resolve():
            raise RuntimeError("Shadow DB must reside on the same directory/filesystem as live DB for atomic replace")

        _backup_sqlite_single_file(eff_db, old_db_bak)
        _preserve_owner_like(ref_owner_path, old_db_bak)
        summary["old_db_backup"] = str(old_db_bak)

        journal_path = eff_state / f".v3_migration_journal_{ts}.json"
        moved_legacy_pairs: list[tuple[Path, Path]] = []
        moved_new_pairs: list[tuple[Path, Path]] = []

        def _write_journal(phase: str) -> None:
            jdata = {
                "phase": phase,
                "old_db_backup": str(old_db_bak),
                "moved_legacy": [[str(s), str(d)] for s, d in moved_legacy_pairs],
                "moved_new": [[str(s), str(d)] for s, d in moved_new_pairs],
            }
            journal_path.write_text(json.dumps(jdata, indent=2), encoding="utf-8")
            with contextlib.suppress(OSError):
                os.chmod(journal_path, 0o600)

        try:
            _write_journal("moving_legacy")
            if legacy_dirs_to_move:
                legacy_bak_root.mkdir(parents=True, exist_ok=True)
                os.chmod(legacy_bak_root, 0o700)
                _preserve_owner_like(users_root, legacy_bak_root)
                for ldir in legacy_dirs_to_move:
                    dst_bak = legacy_bak_root / ldir.name
                    if dst_bak.exists():
                        dst_bak = legacy_bak_root / f"{ldir.name}_{os.urandom(2).hex()}"
                    shutil.move(str(ldir), str(dst_bak))
                    moved_legacy_pairs.append((ldir, dst_bak))
                    summary["legacy_dirs_moved"].append(str(dst_bak))
                    _write_journal("moving_legacy")
                summary["legacy_users_backup"] = str(legacy_bak_root)

            _write_journal("moving_new")
            for staged_id_dir in staged_dirs:
                final_id_dir = users_root / staged_id_dir.name
                _copy_owner_tree(users_root, staged_id_dir)
                shutil.move(str(staged_id_dir), str(final_id_dir))
                moved_new_pairs.append((staged_id_dir, final_id_dir))
                _write_journal("moving_new")

            _write_journal("swapping_db")
            # Remove stale WAL/SHM before replacing main DB file
            for suf in ("-wal", "-shm"):
                p_ws = eff_db.with_name(f"{eff_db.name}{suf}")
                with contextlib.suppress(OSError):
                    p_ws.unlink(missing_ok=True)
            os.chmod(shadow_db, 0o600)
            _preserve_owner_like(ref_owner_path, shadow_db)
            os.replace(shadow_db, eff_db)
        except BaseException:
            # Reverse-order automatic rollback of all directory moves (#24)
            for orig_stage, final_dir in reversed(moved_new_pairs):
                with contextlib.suppress(Exception):
                    if final_dir.exists() and not orig_stage.exists():
                        shutil.move(str(final_dir), str(orig_stage))
            for orig_legacy, bak_dir in reversed(moved_legacy_pairs):
                with contextlib.suppress(Exception):
                    if bak_dir.exists() and not orig_legacy.exists():
                        shutil.move(str(bak_dir), str(orig_legacy))
            with contextlib.suppress(OSError):
                if legacy_bak_root.exists() and not any(legacy_bak_root.iterdir()):
                    legacy_bak_root.rmdir()
            raise

        shutil.rmtree(stage_users_root, ignore_errors=True)
        with contextlib.suppress(OSError):
            journal_path.unlink(missing_ok=True)

        summary["migrated"] = True
        return summary
    except Exception:
        if new_conn is not None:
            with contextlib.suppress(Exception):
                new_conn.close()
        if old_conn is not None:
            with contextlib.suppress(Exception):
                old_conn.close()
        with contextlib.suppress(OSError):
            shadow_db.unlink(missing_ok=True)
        with contextlib.suppress(OSError):
            if stage_users_root.exists():
                shutil.rmtree(stage_users_root, ignore_errors=True)
        raise


def main() -> None:
    parser = argparse.ArgumentParser(description="Daily Discovery v2 -> v3 UUID shadow migration")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Inspect current schema without modifying anything")
    group.add_argument("--migrate", action="store_true", help="Run shadow migration with round-trip verification")
    group.add_argument("--dry-run", action="store_true", help="Build and verify shadow migration without swapping")
    parser.add_argument("--navidrome-db", type=str, default="", help="Optional read-only path to navidrome.db")
    parser.add_argument("--json", action="store_true", help="Print JSON output")
    args = parser.parse_args()

    try:
        if args.check:
            res = check_migration_status(navidrome_db=args.navidrome_db)
            if args.json:
                print(json.dumps(res, ensure_ascii=False))
            else:
                print(f"Schema version: {res['schema_version']} | Needs migration: {res['needs_migration']}")
                print(f"Users: {res['users_count']} | DB secrets: {res['db_secrets_count']} | .enc files: {res['enc_files_count']}")
                print(f"Master key check: ok={res['key_ok']} ({res['key_status']}) | Navidrome DB matches: {res['nd_db_matches']}")
            sys.exit(0)

        res = migrate_v2_to_v3(navidrome_db=args.navidrome_db, dry_run=bool(args.dry_run))
        if args.json:
            print(json.dumps(res, ensure_ascii=False))
        else:
            if not res.get("migrated") and not res.get("dry_run"):
                print(f"[INFO] Migration not needed ({res.get('reason')})")
            else:
                tag = "[DRY-RUN OK]" if res.get("dry_run") else "[OK]"
                print(f"{tag} Migrated users={res['users_migrated']}, db_secrets_verified={res['db_secrets_verified']}, enc_files_verified={res['enc_files_verified']}, nd_ids_bound={res['nd_ids_bound']}, settings_migrated={res['settings_migrated']}")
                if res.get("old_db_backup"):
                    print(f"Legacy DB backup: {res['old_db_backup']}")
                if res.get("legacy_users_backup"):
                    print(f"Legacy user dirs backup: {res['legacy_users_backup']}")
                for w in res.get("warnings") or []:
                    print(f"[WARN] {w}")
        sys.exit(0)
    except Exception as exc:
        if args.json:
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        else:
            print(f"[ERR] Migration failed: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
