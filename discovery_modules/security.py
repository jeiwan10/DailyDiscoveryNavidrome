#!/usr/bin/env python3
import base64
import contextlib
import fcntl
import hashlib
import json
import os
import re
import shutil
import tempfile
import threading
from pathlib import Path
from typing import Iterator

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from discovery_modules.config import STATE_DIR


def get_master_key_file() -> Path:
    custom = (os.getenv("DD_MASTER_KEY_FILE") or "").strip()
    return Path(custom) if custom else (STATE_DIR / ".master.key")


MASTER_KEY_FILE = get_master_key_file()


_MASTER_KEY_LOCK = threading.Lock()


def _ensure_master_key() -> bytes:
    key_file = get_master_key_file()
    key_file.parent.mkdir(parents=True, exist_ok=True)
    if key_file.exists():
        raw = key_file.read_bytes().strip()
        if raw:
            return raw
    lock_path = key_file.with_name(f"{key_file.name}.lock")
    with _MASTER_KEY_LOCK:
        lf = lock_path.open("a+", encoding="utf-8")
        try:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
            if key_file.exists():
                raw = key_file.read_bytes().strip()
                if raw:
                    return raw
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


def _get_fernet(username: str = "") -> Fernet:
    master = _ensure_master_key()
    if not username:
        return Fernet(master)
    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=username.encode("utf-8"),
        info=b"daily-discovery-user-key-v1",
    )
    derived = base64.urlsafe_b64encode(hkdf.derive(master))
    return Fernet(derived)


def encrypt_secret(plaintext: str, username: str = "") -> str:
    if not plaintext:
        return ""
    token = _get_fernet(username).encrypt(plaintext.encode("utf-8"))
    prefix = "uenc:" if username else "enc:"
    return f"{prefix}{token.decode('ascii')}"


def decrypt_secret(ciphertext: str, username: str = "") -> str:
    if not ciphertext:
        return ""
    if ciphertext.startswith("uenc:"):
        raw = ciphertext[5:].encode("ascii")
        try:
            return _get_fernet(username).decrypt(raw).decode("utf-8")
        except (InvalidToken, ValueError):
            with contextlib.suppress(Exception):
                from discovery_modules.logger import log_msg
                log_msg("Failed to decrypt user secret (InvalidToken or corrupted ciphertext)", level="WARN", user=username)
            return ""
    if ciphertext.startswith("enc:"):
        raw = ciphertext[4:].encode("ascii")
        try:
            return _get_fernet("").decrypt(raw).decode("utf-8")
        except (InvalidToken, ValueError):
            with contextlib.suppress(Exception):
                from discovery_modules.logger import log_msg
                log_msg("Failed to decrypt secret (InvalidToken or corrupted ciphertext)", level="WARN", user=username)
            return ""
    return ciphertext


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
        try:
            os.write(fd, orig_bytes)
        finally:
            os.close(fd)
    try:
        yield tmp_file
        if write_back and tmp_file.is_file():
            new_bytes = tmp_file.read_bytes()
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


def get_user_state_dir(username: str) -> Path:
    base = (STATE_DIR / "users").resolve()
    base.mkdir(parents=True, exist_ok=True)
    user_dir = (base / safe_username(username)).resolve()
    user_dir.relative_to(base)
    user_dir.mkdir(parents=True, exist_ok=True)
    return user_dir