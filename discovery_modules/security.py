#!/usr/bin/env python3
import contextlib
import os
import re
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from discovery_modules.config import STATE_DIR

MASTER_KEY_FILE = STATE_DIR / ".master.key"


def _ensure_master_key() -> bytes:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    if MASTER_KEY_FILE.exists():
        raw = MASTER_KEY_FILE.read_bytes().strip()
        if raw:
            return raw
    key = Fernet.generate_key()
    tmp_path = MASTER_KEY_FILE.with_name(f".master.key.tmp.{os.getpid()}")
    fd = os.open(str(tmp_path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, key)
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(tmp_path, MASTER_KEY_FILE)
    with contextlib.suppress(OSError):
        os.chmod(MASTER_KEY_FILE, 0o600)
    return key


def _get_fernet() -> Fernet:
    return Fernet(_ensure_master_key())


def encrypt_secret(plaintext: str) -> str:
    if not plaintext:
        return ""
    token = _get_fernet().encrypt(plaintext.encode("utf-8"))
    return f"enc:{token.decode('ascii')}"


def decrypt_secret(ciphertext: str) -> str:
    if not ciphertext:
        return ""
    if not ciphertext.startswith("enc:"):
        return ciphertext
    raw = ciphertext[4:].encode("ascii")
    try:
        return _get_fernet().decrypt(raw).decode("utf-8")
    except (InvalidToken, ValueError):
        return ""


def safe_username(username: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", (username or "").strip())
    return cleaned.strip("._") or "default"


def get_user_state_dir(username: str) -> Path:
    base = (STATE_DIR / "users").resolve()
    base.mkdir(parents=True, exist_ok=True)
    user_dir = (base / safe_username(username)).resolve()
    user_dir.relative_to(base)
    user_dir.mkdir(parents=True, exist_ok=True)
    return user_dir
