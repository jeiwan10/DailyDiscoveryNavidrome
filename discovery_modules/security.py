#!/usr/bin/env python3
import base64
import contextlib
import fcntl
import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import tempfile
import threading
from pathlib import Path
from typing import Iterator

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from discovery_modules.config import DB_FILE, STATE_DIR


def get_master_key_file() -> Path:
    custom = (os.getenv("DD_MASTER_KEY_FILE") or "").strip()
    return Path(custom) if custom else (STATE_DIR / ".master.key")


MASTER_KEY_FILE = get_master_key_file()


_MASTER_KEY_LOCK = threading.Lock()
_USER_ID_RE = re.compile(r"^[0-9a-f]{32}$")
_ENC_PREFIXES = ("enc:", "uenc:", "u3enc:")
SENTINEL_SETTING_KEY = "master_key_check"
SENTINEL_PLAINTEXT = "dd-master-key-check-v1"


class MasterKeyMissingError(RuntimeError):
    """Raised when .master.key is missing/empty while encrypted state already exists."""


class MasterKeyMismatchError(MasterKeyMissingError):
    """Raised when .master.key does not match the encrypted database sentinel or secrets."""


class SecretDecryptError(RuntimeError):
    """Raised in strict decryption mode when a non-empty ciphertext cannot be decrypted."""


_KEY_VERIFY_LOCK = threading.Lock()
_VERIFIED_KEY_STATE: dict[str, object] = {"sig": None, "blocked": False, "reason": ""}


def reset_master_key_verification() -> None:
    """Clears cached sentinel verification state (used after offline key rotation or tests)."""
    with _KEY_VERIFY_LOCK:
        _VERIFIED_KEY_STATE["sig"] = None
        _VERIFIED_KEY_STATE["blocked"] = False
        _VERIFIED_KEY_STATE["reason"] = ""


def _resolve_db_file() -> Path:
    custom = (os.getenv("DB_FILE") or "").strip()
    return Path(custom) if custom else DB_FILE


def require_verified_master_key(
    raw_key: bytes | None = None,
    *,
    db_file: Path | None = None,
    key_file: Path | None = None,
) -> None:
    """Fail-closed guard blocking encryption/writes if .master.key does not match DB."""
    eff_db = Path(db_file) if db_file is not None else _resolve_db_file()
    eff_key = Path(key_file) if key_file is not None else get_master_key_file()
    if raw_key is None:
        if not eff_key.is_file():
            raise MasterKeyMissingError(f"Master key file is missing ({eff_key}).")
        raw_key = eff_key.read_bytes().strip()
    if not raw_key:
        raise MasterKeyMissingError(f"Master key file is empty ({eff_key}).")
    key_sha = hashlib.sha256(raw_key).hexdigest()
    sig = (str(eff_db.resolve()), str(eff_key.resolve()), key_sha)
    with _KEY_VERIFY_LOCK:
        if _VERIFIED_KEY_STATE["sig"] == sig:
            if _VERIFIED_KEY_STATE["blocked"]:
                raise MasterKeyMismatchError(str(_VERIFIED_KEY_STATE["reason"] or "master_key_mismatch"))
            return
    ok, status = verify_master_key_sentinel(db_file=eff_db, key_file=eff_key)
    with _KEY_VERIFY_LOCK:
        _VERIFIED_KEY_STATE["sig"] = sig
        if not ok and status in ("mismatch", "corrupt_sentinel", "corrupt_key", "missing_key", "empty_key"):
            msg = (
                f"Master key verification failed (status={status}) for DB {eff_db}. "
                "Writes are blocked to prevent corrupting secrets. Use an offline key rotation procedure."
            )
            _VERIFIED_KEY_STATE["blocked"] = True
            _VERIFIED_KEY_STATE["reason"] = msg
            raise MasterKeyMismatchError(msg)
        _VERIFIED_KEY_STATE["blocked"] = False
        _VERIFIED_KEY_STATE["reason"] = ""


def is_valid_user_id(value: str) -> bool:
    return bool(_USER_ID_RE.fullmatch(str(value or "").strip()))


def _has_existing_encrypted_state(
    *,
    db_file: Path | None = None,
    state_dir: Path | None = None,
) -> bool:
    """Detects pre-existing encrypted secrets on disk or SQLite (fails closed on read error)."""
    eff_state = Path(state_dir) if state_dir is not None else STATE_DIR
    eff_db = Path(db_file) if db_file is not None else DB_FILE

    users_root = eff_state / "users"
    if users_root.is_dir():
        try:
            for enc_p in users_root.rglob("*.enc"):
                with contextlib.suppress(OSError):
                    if enc_p.is_file() and enc_p.stat().st_size > 0:
                        return True
        except OSError:
            return True

    if eff_db.is_file() and eff_db.stat().st_size > 0:
        try:
            conn = sqlite3.connect(f"file:{eff_db}?mode=ro", uri=True, timeout=5.0)
            try:
                tables = {
                    str(r[0])
                    for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
                }
                if "app_settings" in tables:
                    row = conn.execute(
                        "SELECT 1 FROM app_settings WHERE ("
                        "key IN ('master_key_check', 'system_nd_token_enc', 'system_nd_salt_enc') "
                        "AND value != ''"
                        ") LIMIT 1"
                    ).fetchone()
                    if row is not None:
                        return True
                if "users" in tables:
                    row = conn.execute(
                        "SELECT 1 FROM users WHERE "
                        "lb_token_enc LIKE 'enc:%' OR lb_token_enc LIKE 'uenc:%' OR lb_token_enc LIKE 'u3enc:%' OR "
                        "nd_token_enc LIKE 'enc:%' OR nd_token_enc LIKE 'uenc:%' OR nd_token_enc LIKE 'u3enc:%' OR "
                        "nd_salt_enc LIKE 'enc:%' OR nd_salt_enc LIKE 'uenc:%' OR nd_salt_enc LIKE 'u3enc:%' "
                        "LIMIT 1"
                    ).fetchone()
                    if row is not None:
                        return True
            finally:
                conn.close()
        except Exception:
            return True

    return False


def _read_existing_master_key() -> bytes:
    key_file = get_master_key_file()
    if not key_file.is_file():
        raise MasterKeyMissingError(
            f"Master key file is missing ({key_file}). Refusing to generate a replacement key."
        )
    raw = key_file.read_bytes().strip()
    if not raw:
        raise MasterKeyMissingError(
            f"Master key file is empty ({key_file}). Refusing to generate a replacement key."
        )
    return raw


def _ensure_master_key(*, allow_create: bool = True) -> bytes:
    key_file = get_master_key_file()
    key_file.parent.mkdir(parents=True, exist_ok=True)
    if key_file.exists():
        raw = key_file.read_bytes().strip()
        if raw:
            return raw
    if not allow_create or _has_existing_encrypted_state():
        raise MasterKeyMissingError(
            f"Master key ({key_file}) is missing or empty while encrypted state exists! "
            "Refusing to generate a replacement key to prevent permanent secret loss."
        )
    lock_path = key_file.with_name(f"{key_file.name}.lock")
    with _MASTER_KEY_LOCK:
        lf = lock_path.open("a+", encoding="utf-8")
        try:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
            if key_file.exists():
                raw = key_file.read_bytes().strip()
                if raw:
                    return raw
            if _has_existing_encrypted_state():
                raise MasterKeyMissingError(
                    f"Master key ({key_file}) is missing or empty while encrypted state exists! "
                    "Refusing to generate a replacement key to prevent permanent secret loss."
                )
            key = Fernet.generate_key()
            fd, tmp_name = tempfile.mkstemp(prefix=".master.key.", dir=str(key_file.parent))
            tmp_path = Path(tmp_name)
            try:
                with os.fdopen(fd, "wb") as fh:
                    fh.write(key)
                    fh.flush()
                    os.fsync(fh.fileno())
                os.chmod(tmp_path, 0o600)
                os.replace(tmp_path, key_file)
                with contextlib.suppress(OSError):
                    os.chmod(key_file, 0o600)
            except BaseException:
                with contextlib.suppress(OSError):
                    tmp_path.unlink(missing_ok=True)
                raise
            return key
        finally:
            with contextlib.suppress(OSError):
                fcntl.flock(lf.fileno(), fcntl.LOCK_UN)
            with contextlib.suppress(OSError):
                lf.close()


def ensure_master_key_sentinel(conn: sqlite3.Connection | None = None) -> str:
    """Verifies existing DB sentinel/samples before creating sentinel; fails closed on mismatch."""
    eff_db = _resolve_db_file()
    eff_key = get_master_key_file()
    raw_key = _ensure_master_key()
    key_sha = hashlib.sha256(raw_key).hexdigest()
    sig = (str(eff_db.resolve()), str(eff_key.resolve()), key_sha)
    try:
        sys_fernet = Fernet(raw_key)
    except Exception as exc:
        with _KEY_VERIFY_LOCK:
            _VERIFIED_KEY_STATE["sig"] = sig
            _VERIFIED_KEY_STATE["blocked"] = True
            _VERIFIED_KEY_STATE["reason"] = "corrupt_key"
        raise MasterKeyMismatchError(f"Master key is corrupted ({eff_key}): {exc}")

    own_conn = conn is None
    eff_conn = conn
    if own_conn:
        if not eff_db.is_file():
            return "db_missing"
        eff_conn = sqlite3.connect(str(eff_db), timeout=15.0, isolation_level=None)
    try:
        tables = {
            str(r[0])
            for r in eff_conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        if "app_settings" not in tables:
            return "table_missing"
        row = eff_conn.execute(
            "SELECT value FROM app_settings WHERE key=?", (SENTINEL_SETTING_KEY,)
        ).fetchone()
        if row and str(row[0] or "").strip():
            val = str(row[0]).strip()
            ok_s = False
            status_s = "corrupt_sentinel"
            if val.startswith("enc:"):
                try:
                    plain = sys_fernet.decrypt(val[4:].encode("ascii")).decode("utf-8")
                    ok_s = (plain == SENTINEL_PLAINTEXT)
                    status_s = "ok" if ok_s else "mismatch"
                except (InvalidToken, ValueError):
                    status_s = "mismatch"
            if ok_s:
                with _KEY_VERIFY_LOCK:
                    _VERIFIED_KEY_STATE["sig"] = sig
                    _VERIFIED_KEY_STATE["blocked"] = False
                    _VERIFIED_KEY_STATE["reason"] = ""
                return "ok"
            msg = (
                f"Master key sentinel verification failed (status={status_s}). "
                "Current .master.key does not match encrypted database."
            )
            with _KEY_VERIFY_LOCK:
                _VERIFIED_KEY_STATE["sig"] = sig
                _VERIFIED_KEY_STATE["blocked"] = True
                _VERIFIED_KEY_STATE["reason"] = msg
            raise MasterKeyMismatchError(msg)

        # Sentinel missing: verify any pre-existing encrypted samples BEFORE creating sentinel.
        for sys_k in ("system_nd_token_enc", "system_nd_salt_enc"):
            srow = eff_conn.execute("SELECT value FROM app_settings WHERE key=?", (sys_k,)).fetchone()
            if srow and str(srow[0] or "").startswith("enc:"):
                try:
                    sys_fernet.decrypt(str(srow[0])[4:].encode("ascii")).decode("utf-8")
                except (InvalidToken, ValueError):
                    msg = f"Master key does not match existing {sys_k} in database."
                    with _KEY_VERIFY_LOCK:
                        _VERIFIED_KEY_STATE["sig"] = sig
                        _VERIFIED_KEY_STATE["blocked"] = True
                        _VERIFIED_KEY_STATE["reason"] = msg
                    raise MasterKeyMismatchError(msg)
        if "users" in tables:
            ucols = {str(r[1]) for r in eff_conn.execute("PRAGMA table_info(users)").fetchall()}
            has_uid = "user_id" in ucols
            sel = "user_id, username, lb_token_enc, nd_token_enc, nd_salt_enc" if has_uid else "'' AS user_id, username, lb_token_enc, nd_token_enc, nd_salt_enc"
            for urow in eff_conn.execute(f"SELECT {sel} FROM users").fetchall():
                uid, uname = str(urow[0] or ""), str(urow[1] or "")
                for ct in urow[2:]:
                    cts = str(ct or "").strip()
                    if not cts:
                        continue
                    try:
                        if cts.startswith("u3enc:") and is_valid_user_id(uid):
                            _derive_fernet(raw_key, f"uid:{uid}".encode("utf-8")).decrypt(cts[6:].encode("ascii"))
                        elif cts.startswith("uenc:") and uname:
                            _derive_fernet(raw_key, uname.encode("utf-8")).decrypt(cts[5:].encode("ascii"))
                    except (InvalidToken, ValueError):
                        msg = f"Master key does not match encrypted user secret in database (user={uname or uid})."
                        with _KEY_VERIFY_LOCK:
                            _VERIFIED_KEY_STATE["sig"] = sig
                            _VERIFIED_KEY_STATE["blocked"] = True
                            _VERIFIED_KEY_STATE["reason"] = msg
                        raise MasterKeyMismatchError(msg)

        token = f"enc:{sys_fernet.encrypt(SENTINEL_PLAINTEXT.encode('utf-8')).decode('ascii')}"
        eff_conn.execute(
            "INSERT INTO app_settings(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO NOTHING",
            (SENTINEL_SETTING_KEY, token),
        )
        with _KEY_VERIFY_LOCK:
            _VERIFIED_KEY_STATE["sig"] = sig
            _VERIFIED_KEY_STATE["blocked"] = False
            _VERIFIED_KEY_STATE["reason"] = ""
        return "created"
    finally:
        if own_conn and eff_conn is not None:
            eff_conn.close()


def verify_master_key_sentinel(
    db_file: Path | None = None,
    key_file: Path | None = None,
) -> tuple[bool, str]:
    """Verifies master key against DB sentinel (or sample encrypted DB entry)."""
    eff_db = Path(db_file) if db_file is not None else DB_FILE
    eff_key = Path(key_file) if key_file is not None else get_master_key_file()
    if not eff_key.is_file():
        return False, "missing_key"
    try:
        raw_key = eff_key.read_bytes().strip()
        if not raw_key:
            return False, "empty_key"
        sys_fernet = Fernet(raw_key)
    except Exception:
        return False, "corrupt_key"

    if not eff_db.is_file():
        return True, "no_db"

    try:
        conn = sqlite3.connect(f"file:{eff_db}?mode=ro", uri=True, timeout=5.0)
        try:
            tables = {
                str(r[0])
                for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            if "app_settings" in tables:
                row = conn.execute(
                    "SELECT value FROM app_settings WHERE key=?", (SENTINEL_SETTING_KEY,)
                ).fetchone()
                if row and str(row[0] or "").strip():
                    val = str(row[0]).strip()
                    if not val.startswith("enc:"):
                        return False, "corrupt_sentinel"
                    try:
                        dec = sys_fernet.decrypt(val[4:].encode("ascii")).decode("utf-8")
                    except (InvalidToken, ValueError):
                        return False, "mismatch"
                    return (True, "ok") if dec == SENTINEL_PLAINTEXT else (False, "mismatch")
                for sys_k in ("system_nd_token_enc", "system_nd_salt_enc"):
                    srow = conn.execute("SELECT value FROM app_settings WHERE key=?", (sys_k,)).fetchone()
                    if srow and str(srow[0] or "").startswith("enc:"):
                        try:
                            sys_fernet.decrypt(str(srow[0])[4:].encode("ascii")).decode("utf-8")
                            return True, "ok_sample_sys"
                        except (InvalidToken, ValueError):
                            return False, "mismatch"
            if "users" in tables:
                ucols = {str(r[1]) for r in conn.execute("PRAGMA table_info(users)").fetchall()}
                has_uid = "user_id" in ucols
                sel = "user_id, username, lb_token_enc, nd_token_enc, nd_salt_enc" if has_uid else "'' AS user_id, username, lb_token_enc, nd_token_enc, nd_salt_enc"
                for urow in conn.execute(f"SELECT {sel} FROM users").fetchall():
                    uid, uname = str(urow[0] or ""), str(urow[1] or "")
                    for ct in urow[2:]:
                        cts = str(ct or "").strip()
                        if not cts:
                            continue
                        if cts.startswith("u3enc:") and is_valid_user_id(uid):
                            try:
                                _derive_fernet(raw_key, f"uid:{uid}".encode("utf-8")).decrypt(cts[6:].encode("ascii"))
                                return True, "ok_sample_u3"
                            except (InvalidToken, ValueError):
                                return False, "mismatch"
                        if cts.startswith("uenc:") and uname:
                            try:
                                _derive_fernet(raw_key, uname.encode("utf-8")).decrypt(cts[5:].encode("ascii"))
                                return True, "ok_sample_u2"
                            except (InvalidToken, ValueError):
                                return False, "mismatch"
            return True, "missing_sentinel"
        finally:
            conn.close()
    except Exception:
        return False, "db_error"


def _derive_fernet(master: bytes, salt_bytes: bytes) -> Fernet:
    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt_bytes,
        info=b"daily-discovery-user-key-v1",
    )
    derived = base64.urlsafe_b64encode(hkdf.derive(master))
    return Fernet(derived)


def _get_fernet(username: str = "") -> Fernet:
    master = _ensure_master_key()
    if not username:
        return Fernet(master)
    return _derive_fernet(master, username.encode("utf-8"))


def _get_fernet_v3(user_id: str) -> Fernet:
    uid = str(user_id or "").strip().lower()
    if not is_valid_user_id(uid):
        raise ValueError(f"Invalid user_id for HKDF derivation: {user_id!r}")
    master = _ensure_master_key()
    return _derive_fernet(master, f"uid:{uid}".encode("utf-8"))


def encrypt_user_secret(plaintext: str, user_id: str) -> str:
    """v3 UUID-scoped encryption (prefix u3enc:, HKDF salt=b'uid:<user_id>')."""
    if not plaintext:
        return ""
    require_verified_master_key()
    token = _get_fernet_v3(user_id).encrypt(plaintext.encode("utf-8"))
    return f"u3enc:{token.decode('ascii')}"


def decrypt_secret_detailed(
    ciphertext: str,
    username: str = "",
    *,
    user_id: str = "",
) -> tuple[str, str]:
    """
    Returns (plaintext, status) where status is one of:
      'empty' | 'ok' | 'ok_legacy_plain' | 'missing_key' | 'invalid_token' | 'unsupported_prefix'
    """
    if not ciphertext:
        return "", "empty"
    if ciphertext.startswith("u3enc:"):
        uid = str(user_id or "").strip().lower()
        if not is_valid_user_id(uid):
            return "", "invalid_token"
        try:
            raw = ciphertext[6:].encode("ascii")
            return _get_fernet_v3(uid).decrypt(raw).decode("utf-8"), "ok"
        except MasterKeyMissingError:
            raise
        except (InvalidToken, ValueError):
            with contextlib.suppress(Exception):
                from discovery_modules.logger import log_msg
                log_msg("Failed to decrypt v3 user secret (InvalidToken or corrupted ciphertext)", level="WARN", user=uid)
            return "", "invalid_token"
    if ciphertext.startswith("uenc:"):
        try:
            raw = ciphertext[5:].encode("ascii")
            return _get_fernet(username).decrypt(raw).decode("utf-8"), "ok"
        except MasterKeyMissingError:
            raise
        except (InvalidToken, ValueError):
            with contextlib.suppress(Exception):
                from discovery_modules.logger import log_msg
                log_msg("Failed to decrypt legacy user secret (InvalidToken or corrupted ciphertext)", level="WARN", user=username)
            return "", "invalid_token"
    if ciphertext.startswith("enc:"):
        try:
            raw = ciphertext[4:].encode("ascii")
            return _get_fernet("").decrypt(raw).decode("utf-8"), "ok"
        except MasterKeyMissingError:
            raise
        except (InvalidToken, ValueError):
            with contextlib.suppress(Exception):
                from discovery_modules.logger import log_msg
                log_msg("Failed to decrypt system secret (InvalidToken or corrupted ciphertext)", level="WARN")
            return "", "invalid_token"
    return ciphertext, "ok_legacy_plain"


def decrypt_user_secret(
    ciphertext: str,
    user_id: str,
    *,
    legacy_username: str = "",
    strict: bool = False,
) -> str:
    """Decrypts u3enc: strictly using user_id; distinguishes empty vs error when strict=True."""
    if not ciphertext:
        return ""
    if ciphertext.startswith("u3enc:"):
        val, st = decrypt_secret_detailed(ciphertext, "", user_id=user_id)
        if strict and st not in ("ok", "empty"):
            raise SecretDecryptError(f"Failed to decrypt u3enc secret for user_id={user_id} (status={st})")
        return val
    if ciphertext.startswith("uenc:") and legacy_username:
        val, st = decrypt_secret_detailed(ciphertext, legacy_username)
        if strict and st not in ("ok", "empty"):
            raise SecretDecryptError(f"Failed to decrypt uenc secret for user={legacy_username} (status={st})")
        return val
    if ciphertext.startswith(("uenc:", "enc:")):
        if strict:
            raise SecretDecryptError("Unsupported or mismatched secret prefix for user decryption")
        return ""
    return ciphertext


def encrypt_secret(plaintext: str, username: str = "") -> str:
    if not plaintext:
        return ""
    require_verified_master_key()
    token = _get_fernet(username).encrypt(plaintext.encode("utf-8"))
    prefix = "uenc:" if username else "enc:"
    return f"{prefix}{token.decode('ascii')}"


def decrypt_secret(ciphertext: str, username: str = "") -> str:
    val, _ = decrypt_secret_detailed(ciphertext, username)
    return val


def read_encrypted_bytes(path: Path, username: str = "") -> bytes:
    if not path.is_file():
        return b""
    raw = path.read_text(encoding="utf-8", errors="replace").strip()
    if not raw:
        return b""
    if raw.startswith(("uenc:", "enc:")):
        dec = decrypt_secret(raw, username=username)
        return dec.encode("utf-8")
    return raw.encode("utf-8")


def write_encrypted_bytes(path: Path, data: bytes, username: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    enc = encrypt_secret(data.decode("utf-8", errors="replace"), username=username)
    fd, tmp_name = tempfile.mkstemp(prefix=".dd_enc_", dir=str(path.parent))
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(enc.encode("utf-8"))
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
        with contextlib.suppress(OSError):
            os.chmod(path, 0o600)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp.unlink(missing_ok=True)
        raise


def read_encrypted_json(path: Path, username: str = "") -> dict:
    raw = read_encrypted_bytes(path, username=username)
    if not raw:
        return {}
    try:
        data = json.loads(raw.decode("utf-8", errors="replace"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def write_encrypted_json(path: Path, payload: dict, username: str = "") -> None:
    raw = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    write_encrypted_bytes(path, raw, username=username)


def create_ephemeral_dir(prefix: str = "dd_sess_") -> Path:
    """Creates a 0700 directory in RAM (/dev/shm); warns on disk fallback or fails if DD_REQUIRE_SHM=1."""
    shm_root = Path("/dev/shm")
    if shm_root.is_dir() and os.access(shm_root, os.W_OK):
        tmp_dir = Path(tempfile.mkdtemp(prefix=prefix, dir=str(shm_root)))
    else:
        if os.getenv("DD_REQUIRE_SHM", "0").strip().lower() in ("1", "true", "yes", "on"):
            raise RuntimeError("/dev/shm is unavailable and DD_REQUIRE_SHM=1 prevents disk fallback")
        from discovery_modules.logger import log_msg
        log_msg("/dev/shm is not writable; falling back to disk temp directory for ephemeral session", level="WARN")
        tmp_dir = Path(tempfile.mkdtemp(prefix=prefix))
    os.chmod(tmp_dir, 0o700)
    return tmp_dir


@contextlib.contextmanager
def ephemeral_decrypted_file(
    enc_path: Path,
    username: str,
    filename: str = "session.json",
    *,
    write_back: bool = True,
) -> Iterator[Path]:
    """Decrypts enc_path into RAM (/dev/shm) for CLI execution and re-encrypts if modified."""
    tmp_dir = create_ephemeral_dir("dd_sess_")
    tmp_file = tmp_dir / filename
    orig_bytes = read_encrypted_bytes(enc_path, username=username)
    if orig_bytes:
        fd = os.open(str(tmp_file), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(orig_bytes)
    try:
        yield tmp_file
        if write_back and tmp_file.exists() and not tmp_file.is_symlink():
            rfd = os.open(str(tmp_file), os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
            with os.fdopen(rfd, "rb") as rfh:
                if stat.S_ISREG(os.fstat(rfh.fileno()).st_mode):
                    new_bytes = rfh.read()
                    if new_bytes and new_bytes != orig_bytes:
                        write_encrypted_bytes(enc_path, new_bytes, username=username)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def legacy_safe_username(username: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", (username or "").strip())
    return cleaned.strip("._") or "default"


def safe_username(username: str) -> str:
    raw = (username or "").strip()
    if raw and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", raw) and ".." not in raw:
        return raw
    slug = re.sub(r"[^A-Za-z0-9_.-]+", "_", raw).strip("._") or "u"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:10]
    return f"{slug}_{digest}"


def hashed_user_dir_name(username: str) -> str:
    """Collision-free ASCII directory name derived solely from SHA-256 of exact username."""
    digest = hashlib.sha256((username or "").encode("utf-8")).hexdigest()[:24]
    return f"u_{digest}"


def _write_dir_owner_marker(user_dir: Path, username: str) -> None:
    marker = user_dir / ".owner"
    fd, tmp_name = tempfile.mkstemp(prefix=".owner_", dir=str(user_dir))
    tmp_p = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write((username or "").encode("utf-8"))
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp_p, 0o600)
        os.replace(tmp_p, marker)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp_p.unlink(missing_ok=True)
        raise


def _read_dir_owner_marker(user_dir: Path) -> str | None:
    marker = user_dir / ".owner"
    if not marker.is_file():
        return None
    try:
        return marker.read_text(encoding="utf-8", errors="strict")
    except Exception:
        return None


def _count_db_users_for_legacy_dir(target_dir_name: str) -> list[str]:
    from discovery_modules.config import DB_FILE
    import sqlite3
    if not DB_FILE.is_file():
        return []
    matches: list[str] = []
    try:
        conn = sqlite3.connect(f"file:{DB_FILE}?mode=ro", uri=True, timeout=2.0)
        try:
            rows = conn.execute("SELECT username FROM users").fetchall()
            for r in rows:
                u = str(r[0])
                if safe_username(u) == target_dir_name or (legacy_safe_username(u) == target_dir_name and legacy_safe_username(u) != "default"):
                    matches.append(u)
        finally:
            conn.close()
    except Exception:
        return []
    return matches


def get_user_state_dir(username: str) -> Path:
    raw_user = (username or "").strip()
    if not raw_user:
        raise ValueError("username must not be empty")
    base = (STATE_DIR / "users").resolve()
    base.mkdir(parents=True, exist_ok=True)
    user_dir = (base / hashed_user_dir_name(raw_user)).resolve()
    user_dir.relative_to(base)

    if user_dir.is_dir():
        owner = _read_dir_owner_marker(user_dir)
        if owner is not None and owner != raw_user:
            raise RuntimeError(f"State directory ownership conflict for user '{raw_user}'")
        if owner is None:
            _write_dir_owner_marker(user_dir, raw_user)
        return user_dir

    lock_path = base / ".user_dir_mig.lock"
    lf = lock_path.open("a+", encoding="utf-8")
    try:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        if user_dir.is_dir():
            owner = _read_dir_owner_marker(user_dir)
            if owner is not None and owner != raw_user:
                raise RuntimeError(f"State directory ownership conflict for user '{raw_user}'")
            if owner is None:
                _write_dir_owner_marker(user_dir, raw_user)
            return user_dir

        legacy_candidates: list[Path] = []
        for cand_name in (safe_username(raw_user), legacy_safe_username(raw_user)):
            if not cand_name or cand_name == hashed_user_dir_name(raw_user):
                continue
            if cand_name == "default" and raw_user != "default":
                continue
            cand = (base / cand_name).resolve()
            with contextlib.suppress(ValueError):
                cand.relative_to(base)
                if cand.is_dir() and not cand.is_symlink() and cand not in legacy_candidates:
                    legacy_candidates.append(cand)

        migrated = False
        for cand in legacy_candidates:
            cand_owner = _read_dir_owner_marker(cand)
            if cand_owner is not None and cand_owner != raw_user:
                continue
            if cand_owner is None:
                claimants = _count_db_users_for_legacy_dir(cand.name)
                if len(claimants) > 1:
                    with contextlib.suppress(Exception):
                        from discovery_modules.logger import log_msg
                        log_msg(
                            f"Refusing ambiguous state dir migration for '{cand.name}' (multiple users match); creating fresh directory",
                            level="ERROR",
                            user=raw_user,
                        )
                    continue
            try:
                os.replace(cand, user_dir)
                _write_dir_owner_marker(user_dir, raw_user)
                migrated = True
                break
            except OSError:
                continue

        if not migrated:
            user_dir.mkdir(parents=True, exist_ok=True)
            with contextlib.suppress(OSError):
                os.chmod(user_dir, 0o750)
            _write_dir_owner_marker(user_dir, raw_user)
        return user_dir
    finally:
        with contextlib.suppress(OSError):
            fcntl.flock(lf.fileno(), fcntl.LOCK_UN)
        with contextlib.suppress(OSError):
            lf.close()
# ==========================================================================
# v3 UUID-Scoped State Directories & Encrypted File Helpers
# ==========================================================================

def user_id_dir_name(user_id: str) -> str:
    uid = str(user_id or "").strip().lower()
    if not is_valid_user_id(uid):
        raise ValueError(f"Invalid user_id for state directory: {user_id!r}")
    return f"id_{uid}"


def get_user_state_dir_by_id(user_id: str, *, state_dir: Path | None = None) -> Path:
    """Returns state/users/id_<user_id>/ verified with .owner == 'uid:<user_id>'."""
    uid = str(user_id or "").strip().lower()
    if not is_valid_user_id(uid):
        raise ValueError(f"Invalid user_id: {user_id!r}")
    eff_state = Path(state_dir) if state_dir is not None else STATE_DIR
    base = (eff_state / "users").resolve()
    base.mkdir(parents=True, exist_ok=True)
    user_dir = (base / user_id_dir_name(uid)).resolve()
    user_dir.relative_to(base)
    expected_owner = f"uid:{uid}"

    if user_dir.is_dir():
        owner = _read_dir_owner_marker(user_dir)
        if owner is not None and owner != expected_owner:
            raise RuntimeError(f"State directory ownership conflict for user_id '{uid}'")
        if owner is None:
            _write_dir_owner_marker(user_dir, expected_owner)
        return user_dir

    user_dir.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(OSError):
        os.chmod(user_dir, 0o750)
    _write_dir_owner_marker(user_dir, expected_owner)
    return user_dir


def find_legacy_user_state_dir(username: str, *, state_dir: Path | None = None) -> Path | None:
    """Read-only lookup for pre-v3 username-hashed directory (never creates or migrates)."""
    raw_user = (username or "").strip()
    if not raw_user:
        return None
    eff_state = Path(state_dir) if state_dir is not None else STATE_DIR
    base = (eff_state / "users").resolve()
    if not base.is_dir():
        return None
    candidates = [
        hashed_user_dir_name(raw_user),
        safe_username(raw_user),
        legacy_safe_username(raw_user),
    ]
    for name in candidates:
        if not name or (name == "default" and raw_user != "default"):
            continue
        cand = (base / name).resolve()
        with contextlib.suppress(ValueError):
            cand.relative_to(base)
            if cand.is_dir() and not cand.is_symlink():
                owner = _read_dir_owner_marker(cand)
                if owner is None or owner == raw_user:
                    return cand
    return None


def read_encrypted_bytes_v3(path: Path, user_id: str, *, legacy_username: str = "") -> bytes:
    if not path.is_file():
        return b""
    raw = path.read_text(encoding="utf-8", errors="replace").strip()
    if not raw:
        return b""
    if raw.startswith("u3enc:"):
        dec, _ = decrypt_secret_detailed(raw, "", user_id=user_id)
        return dec.encode("utf-8")
    if raw.startswith("uenc:") and legacy_username:
        dec, _ = decrypt_secret_detailed(raw, legacy_username)
        return dec.encode("utf-8")
    if raw.startswith(("uenc:", "enc:")):
        return b""
    return raw.encode("utf-8")


def write_encrypted_bytes_v3(path: Path, data: bytes, user_id: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    enc = encrypt_user_secret(data.decode("utf-8", errors="replace"), user_id)
    fd, tmp_name = tempfile.mkstemp(prefix=".dd_enc_", dir=str(path.parent))
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(enc.encode("utf-8"))
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
        with contextlib.suppress(OSError):
            os.chmod(path, 0o600)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp.unlink(missing_ok=True)
        raise


def read_encrypted_json_v3(path: Path, user_id: str, *, legacy_username: str = "") -> dict:
    raw = read_encrypted_bytes_v3(path, user_id, legacy_username=legacy_username)
    if not raw:
        return {}
    try:
        data = json.loads(raw.decode("utf-8", errors="replace"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def write_encrypted_json_v3(path: Path, payload: dict, user_id: str) -> None:
    raw = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    write_encrypted_bytes_v3(path, raw, user_id)


@contextlib.contextmanager
def ephemeral_decrypted_file_v3(
    enc_path: Path,
    user_id: str,
    filename: str = "session.json",
    *,
    write_back: bool = True,
) -> Iterator[Path]:
    """Decrypts v3 enc_path into ephemeral dir (/dev/shm or disk fallback) and re-encrypts if modified."""
    tmp_dir = create_ephemeral_dir("dd_sess_")
    tmp_file = tmp_dir / filename
    orig_bytes = read_encrypted_bytes_v3(enc_path, user_id=user_id)
    if orig_bytes:
        fd = os.open(str(tmp_file), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(orig_bytes)
    try:
        yield tmp_file
        if write_back and tmp_file.exists() and not tmp_file.is_symlink():
            rfd = os.open(str(tmp_file), os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
            with os.fdopen(rfd, "rb") as rfh:
                if stat.S_ISREG(os.fstat(rfh.fileno()).st_mode):
                    new_bytes = rfh.read()
                    if new_bytes and new_bytes != orig_bytes:
                        write_encrypted_bytes_v3(enc_path, new_bytes, user_id=user_id)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
