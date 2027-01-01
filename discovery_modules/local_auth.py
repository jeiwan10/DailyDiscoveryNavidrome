#!/usr/bin/env python3
"""Local authentication & standalone mode helpers (v3 user_id PK/FK, scrypt + SHA-256 sessions)."""
import base64
import contextlib
import hashlib
import hmac
import re
import secrets
import shutil
import time
from pathlib import Path

from discovery_modules.config import env_int, env_str
from discovery_modules.db import (
    db_tx,
    ensure_user,
    get_conn,
    get_user_storage,
    resolve_user_id,
    upsert_user_storage,
)
from discovery_modules.security import (
    get_user_state_dir_by_id,
    read_encrypted_bytes_v3,
    write_encrypted_bytes_v3,
)

SCRYPT_N = max(16384, min(262144, env_int("LOCAL_SCRYPT_N", 32768)))
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32
_USERNAME_BAD_RE = re.compile(r"[\x00-\x1f\x7f/\\\s]")


def get_app_mode() -> str:
    raw = env_str("APP_MODE", "full").strip().lower()
    if raw in ("downloaders_only", "standalone", "downloaders"):
        return "downloaders_only"
    return "full"


def is_downloaders_only() -> bool:
    return get_app_mode() == "downloaders_only"


def validate_username(username: str) -> tuple[bool, str]:
    u = (username or "").strip()
    if not u or len(u) > 64:
        return False, "Username must be 1..64 characters"
    if ".." in u or _USERNAME_BAD_RE.search(u):
        return False, "Username contains forbidden characters"
    return True, ""


def validate_password_strength(password: str) -> tuple[bool, str]:
    if not password or len(password) < 8:
        return False, "Password must be at least 8 characters"
    if len(password.encode("utf-8")) > 256:
        return False, "Password is too long (max 256 bytes)"
    return True, ""


def _scrypt_maxmem(n: int, r: int, p: int) -> int:
    needed = 128 * max(1, int(n)) * max(1, int(r)) * max(1, int(p))
    return max(64 * 1024 * 1024, min(256 * 1024 * 1024, needed * 2))


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        maxmem=_scrypt_maxmem(SCRYPT_N, SCRYPT_R, SCRYPT_P),
        dklen=SCRYPT_DKLEN,
    )
    return (
        f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}$"
        f"{base64.b64encode(salt).decode('ascii')}$"
        f"{base64.b64encode(dk).decode('ascii')}"
    )


def verify_password(password: str, stored_hash: str) -> bool:
    if not password or not stored_hash:
        return False
    try:
        parts = stored_hash.split("$")
        if len(parts) != 6 or parts[0] != "scrypt":
            return False
        n, r, p = int(parts[1]), int(parts[2]), int(parts[3])
        if n < 1024 or r < 1 or p < 1 or n > (1 << 20):
            return False
        salt = base64.b64decode(parts[4].encode("ascii"), validate=True)
        expected = base64.b64decode(parts[5].encode("ascii"), validate=True)
        derived = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=n,
            r=r,
            p=p,
            maxmem=_scrypt_maxmem(n, r, p),
            dklen=len(expected),
        )
        return hmac.compare_digest(derived, expected)
    except Exception:
        return False


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _scrypt_n_from_hash(stored_hash: str) -> int:
    try:
        parts = stored_hash.split("$")
        if len(parts) == 6 and parts[0] == "scrypt":
            return int(parts[1])
    except Exception:
        pass
    return 0


def upsert_local_user(
    username: str,
    password: str | None = None,
    *,
    is_admin: bool | None = None,
    must_change: bool | None = None,
    single_admin_mode: bool = True,
) -> None:
    u = username.strip()
    ok_u, err_u = validate_username(u)
    if not ok_u:
        raise ValueError(err_u)
    now = time.time()
    with db_tx() as conn:
        row = conn.execute("SELECT * FROM local_auth WHERE username=? COLLATE NOCASE", (u,)).fetchone()
        if not row:
            if single_admin_mode:
                cnt_row = conn.execute("SELECT COUNT(*) AS c FROM local_auth").fetchone()
                if cnt_row and int(cnt_row["c"]) >= 1:
                    raise ValueError("Downloaders-only mode supports a single local administrator account.")
                is_admin = True
            if not password:
                raise ValueError("Password is required for a new local user")
            ok_p, err_p = validate_password_strength(password)
            if not ok_p:
                raise ValueError(err_p)
            pw_hash = hash_password(password)
            adm_int = 1 if is_admin else 0
            mc_int = 1 if must_change else 0
            u_row = ensure_user(u, is_admin=bool(adm_int), sso_enabled=True, conn=conn)
            uid = str(u_row["user_id"])
            conn.execute(
                """
                INSERT INTO local_auth(user_id, username, password_hash, is_admin, must_change, auth_version, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, 1, ?, ?)
                """,
                (uid, u, pw_hash, adm_int, mc_int, now, now),
            )
        else:
            uid = str(row["user_id"])
            revoke_sessions = False
            updates = ["updated_at=?"]
            params: list[object] = [now]
            if password is not None and password != "":
                ok_p, err_p = validate_password_strength(password)
                if not ok_p:
                    raise ValueError(err_p)
                updates.append("password_hash=?")
                params.append(hash_password(password))
                revoke_sessions = True
            if is_admin is not None:
                if not is_admin and int(row["is_admin"]) == 1:
                    other_adm = conn.execute(
                        "SELECT COUNT(*) AS c FROM local_auth WHERE is_admin=1 AND user_id != ?",
                        (uid,),
                    ).fetchone()
                    if not other_adm or int(other_adm["c"]) == 0:
                        raise ValueError("Cannot demote the last local administrator account.")
                if int(bool(is_admin)) != int(row["is_admin"]):
                    revoke_sessions = True
                updates.append("is_admin=?")
                params.append(1 if is_admin else 0)
            if must_change is not None:
                updates.append("must_change=?")
                params.append(1 if must_change else 0)
            if revoke_sessions:
                updates.append("auth_version=auth_version+1")
            params.append(uid)
            conn.execute(f"UPDATE local_auth SET {', '.join(updates)} WHERE user_id=?", params)
            if revoke_sessions:
                conn.execute("DELETE FROM local_sessions WHERE user_id=?", (uid,))
            ensure_user(u, user_id=uid, is_admin=is_admin, sso_enabled=True, conn=conn)


def list_local_users() -> list[dict]:
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT user_id, username, is_admin, must_change, created_at, updated_at "
            "FROM local_auth ORDER BY is_admin DESC, username ASC"
        ).fetchall()
        return [
            {
                "user_id": str(r["user_id"]),
                "username": str(r["username"]),
                "is_admin": bool(r["is_admin"]),
                "must_change": bool(r["must_change"]),
                "created_at": float(r["created_at"]),
                "updated_at": float(r["updated_at"]),
            }
            for r in rows
        ]
    finally:
        conn.close()


def get_primary_local_admin() -> str:
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT username FROM local_auth WHERE is_admin=1 ORDER BY created_at ASC LIMIT 1"
        ).fetchone()
        return str(row["username"]) if row else ""
    finally:
        conn.close()


def delete_local_user(identifier: str, *, purge_data: bool = False) -> bool:
    conn = get_conn()
    try:
        uid = resolve_user_id(identifier, conn=conn)
    finally:
        conn.close()
    if not uid:
        return False
    with db_tx() as conn:
        row = conn.execute("SELECT is_admin FROM local_auth WHERE user_id=?", (uid,)).fetchone()
        if not row:
            return False
        if int(row["is_admin"]) == 1:
            other_adm = conn.execute(
                "SELECT COUNT(*) AS c FROM local_auth WHERE is_admin=1 AND user_id != ?",
                (uid,),
            ).fetchone()
            if not other_adm or int(other_adm["c"]) == 0:
                raise ValueError("Cannot delete the last local administrator account.")
        conn.execute("DELETE FROM local_sessions WHERE user_id=?", (uid,))
        cur = conn.execute("DELETE FROM local_auth WHERE user_id=?", (uid,))
        if purge_data:
            conn.execute("DELETE FROM jobs_queue WHERE user_id=?", (uid,))
            conn.execute("DELETE FROM lb_warmup_jobs WHERE user_id=?", (uid,))
            conn.execute("DELETE FROM users WHERE user_id=?", (uid,))
    if purge_data:
        with contextlib.suppress(OSError):
            udir = get_user_state_dir_by_id(uid)
            if udir.is_dir():
                shutil.rmtree(udir, ignore_errors=True)
    return bool(cur.rowcount)


def authenticate_local_user(username: str, password: str) -> dict | None:
    u = (username or "").strip()
    if not u or not password:
        return None
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM local_auth WHERE username=? COLLATE NOCASE", (u,)).fetchone()
    finally:
        conn.close()
    if not row:
        hash_password("dummy-timing-guard")
        return None
    stored = str(row["password_hash"])
    if not verify_password(password, stored):
        return None
    if _scrypt_n_from_hash(stored) < SCRYPT_N:
        with contextlib.suppress(Exception):
            with db_tx() as wconn:
                wconn.execute(
                    "UPDATE local_auth SET password_hash=?, updated_at=? WHERE user_id=?",
                    (hash_password(password), time.time(), str(row["user_id"])),
                )
    return {
        "user_id": str(row["user_id"]),
        "username": str(row["username"]),
        "is_admin": bool(row["is_admin"]),
        "must_change": bool(row["must_change"]),
        "auth_version": int(row["auth_version"] or 1),
    }


def create_local_session(
    identifier: str,
    user_agent: str = "",
    *,
    expected_auth_version: int | None = None,
) -> tuple[str, float]:
    ttl_hours = max(1, env_int("LOCAL_SESSION_TTL_HOURS", 168))
    now = time.time()
    exp = now + ttl_hours * 3600
    raw_token = secrets.token_urlsafe(32)
    tok_hash = _hash_token(raw_token)
    ua = (user_agent or "")[:200]
    with db_tx() as conn:
        uid = resolve_user_id(identifier, conn=conn)
        if not uid:
            raise PermissionError("Local account not found.")
        if expected_auth_version is not None:
            arow = conn.execute("SELECT auth_version FROM local_auth WHERE user_id=?", (uid,)).fetchone()
            if not arow or int(arow["auth_version"] or 1) != int(expected_auth_version):
                raise PermissionError("Credentials were updated during sign-in; please retry.")
        conn.execute("DELETE FROM local_sessions WHERE expires_at <= ?", (now,))
        conn.execute(
            """
            INSERT INTO local_sessions(token_hash, user_id, created_at, expires_at, last_seen_at, user_agent)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (tok_hash, uid, now, exp, now, ua),
        )
    return raw_token, exp


def verify_local_session(raw_token: str) -> dict | None:
    tok = (raw_token or "").strip()
    if not tok or len(tok) > 256:
        return None
    tok_hash = _hash_token(tok)
    now = time.time()
    conn = get_conn()
    try:
        row = conn.execute(
            """
            SELECT s.user_id, s.expires_at, s.last_seen_at, a.username, a.is_admin, a.must_change
            FROM local_sessions s
            JOIN local_auth a ON a.user_id = s.user_id
            WHERE s.token_hash=? AND s.expires_at > ?
            """,
            (tok_hash, now),
        ).fetchone()
    finally:
        conn.close()
    if not row:
        return None
    if (now - float(row["last_seen_at"] or 0.0)) >= 60.0:
        with contextlib.suppress(Exception):
            with db_tx() as wconn:
                wconn.execute("UPDATE local_sessions SET last_seen_at=? WHERE token_hash=?", (now, tok_hash))
    return {
        "user_id": str(row["user_id"]),
        "username": str(row["username"]),
        "is_admin": bool(row["is_admin"]),
        "must_change": bool(row["must_change"]),
        "token": tok,
    }


def revoke_local_session(raw_token: str) -> None:
    tok = (raw_token or "").strip()
    if not tok:
        return
    with db_tx() as conn:
        conn.execute("DELETE FROM local_sessions WHERE token_hash=?", (_hash_token(tok),))


def revoke_all_local_sessions(identifier: str | None = None, *, except_token: str = "") -> None:
    keep_hash = _hash_token(except_token) if except_token else ""
    with db_tx() as conn:
        if identifier:
            uid = resolve_user_id(identifier, conn=conn)
            if not uid:
                return
            if keep_hash:
                conn.execute(
                    "DELETE FROM local_sessions WHERE user_id=? AND token_hash != ?",
                    (uid, keep_hash),
                )
            else:
                conn.execute("DELETE FROM local_sessions WHERE user_id=?", (uid,))
        else:
            conn.execute("DELETE FROM local_sessions")


def disable_local_auth() -> None:
    """Called when switching from downloaders_only to full Navidrome SSO mode."""
    with db_tx() as conn:
        conn.execute("DELETE FROM web_sessions WHERE auth_type='local'")
        conn.execute("DELETE FROM local_sessions")
        conn.execute("DELETE FROM local_auth")


def migrate_user_identity(old_identifier: str, new_username: str) -> dict:
    old_id = resolve_user_id(old_identifier)
    new_u = (new_username or "").strip()
    if not old_id or not new_u:
        return {"migrated": False, "reason": "missing_user", "files": []}

    new_id = resolve_user_id(new_u)
    if not new_id or new_id == old_id:
        ensure_user(new_u, user_id=old_id, is_admin=True, sso_enabled=True)
        return {"migrated": True, "old_user_id": old_id, "new_user_id": old_id, "files": []}

    old_st = get_user_storage(old_id)
    if old_st:
        upsert_user_storage(
            new_id,
            music_root=old_st.get("music_root", ""),
            discovery_dir=old_st.get("discovery_dir", ""),
            various_dir=old_st.get("various_dir", ""),
            various_albums_dir=old_st.get("various_albums_dir", ""),
            nextcloud_enabled=int(old_st.get("nextcloud_enabled") or 0),
            nc_occ_cmd="",
            nc_occ_profile=old_st.get("nc_occ_profile", ""),
            nc_path_music=old_st.get("nc_path_music", ""),
            nc_path_discovery=old_st.get("nc_path_discovery", ""),
            nc_path_various=old_st.get("nc_path_various", ""),
            nc_path_various_albums=old_st.get("nc_path_various_albums", ""),
            dirs_confirmed=int(old_st.get("dirs_confirmed") or 0),
        )
    with db_tx() as conn:
        old_row = conn.execute(
            "SELECT ui_lang, ui_theme, quota_gb, provider_priority_json, yamdl_lossy_policy FROM users WHERE user_id=?",
            (old_id,),
        ).fetchone()
        if old_row:
            conn.execute(
                """
                UPDATE users
                SET ui_lang=CASE WHEN ui_lang='' THEN ? ELSE ui_lang END,
                    ui_theme=CASE WHEN ui_theme='' THEN ? ELSE ui_theme END,
                    quota_gb=?,
                    provider_priority_json=?,
                    yamdl_lossy_policy=?
                WHERE user_id=?
                """,
                (
                    str(old_row["ui_lang"] or ""),
                    str(old_row["ui_theme"] or ""),
                    float(old_row["quota_gb"] if old_row["quota_gb"] is not None else 5.0),
                    str(old_row["provider_priority_json"] or '["yadal","yamdl","gamdl"]'),
                    str(old_row["yamdl_lossy_policy"] or "auto"),
                    new_id,
                ),
            )
        for pref in (
            "deezer_lossy_policy:",
            "qobuz_lossy_policy:",
            "qobuz_quality:",
            "gamdl_storefront:",
            "gamdl_storefront_manual:",
            "yadal_session_idx:",
            "storage_progress:",
            "mb_prefetch_act_ts:",
        ):
            srow = conn.execute("SELECT value FROM app_settings WHERE key=?", (f"{pref}{old_id}",)).fetchone()
            if srow and srow["value"] is not None:
                conn.execute(
                    "INSERT OR IGNORE INTO app_settings(key, value) VALUES(?, ?)",
                    (f"{pref}{new_id}", str(srow["value"])),
                )
    old_dir: Path = get_user_state_dir_by_id(old_id)
    new_dir: Path = get_user_state_dir_by_id(new_id)
    migrated_files: list[str] = []
    for src in sorted(old_dir.glob("*.enc")):
        if not src.is_file() or src.is_symlink():
            continue
        plain = read_encrypted_bytes_v3(src, user_id=old_id)
        if not plain:
            continue
        write_encrypted_bytes_v3(new_dir / src.name, plain, user_id=new_id)
        migrated_files.append(src.name)
    return {"migrated": True, "old_user_id": old_id, "new_user_id": new_id, "files": migrated_files}
