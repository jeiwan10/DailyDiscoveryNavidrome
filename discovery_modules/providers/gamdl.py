#!/usr/bin/env python3
import asyncio
import base64
import contextlib
import fcntl
import hashlib
import json
import os
import pty
import queue
import re
import secrets
import select
import shlex
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import urllib.request
from pathlib import Path
from typing import Iterator
from urllib.parse import urlencode, urlsplit

import random
from discovery_modules.config import SCRIPT_DIR, env_float, env_int, env_str
from discovery_modules.logger import log_msg
from discovery_modules.db import (
    delete_apple_isrc_cache,
    get_apple_isrc_cache,
    get_user_identity,
    put_apple_isrc_cache,
    resolve_user_id,
)
from discovery_modules.providers.base import (
    BaseProvider,
    DownloadResult,
    TrackQuery,
    append_bounded_pty_output,
    build_sanitized_subprocess_env,
    ensure_media_permissions,
    is_valid_audio_file,
    move_file_unique_atomic,
    normalize_text as normalize,
    sleep_interruptible,
    run_streaming_command,
    sanitize_path_component,
    sanitize_relative_dir,
    verify_audio_file,
)
from discovery_modules.security import (
    create_ephemeral_dir,
    ephemeral_decrypted_file_v3,
    get_user_state_dir_by_id,
    read_encrypted_bytes_v3,
    write_encrypted_bytes_v3,
)

MAX_AUTH_STATE_BYTES = max(64 * 1024, min(4096 * 1024, env_int("GAMDL_MAX_AUTH_STATE_KB", 512) * 1024))
PAIRING_TOKEN_TTL_SEC = 600
API_PROMPT_TIMEOUT_SEC = 300

_GAMDL_PTY: dict[str, dict] = {}
_GAMDL_PTY_GEN = 0
_GAMDL_PTY_MAX = 16
_GAMDL_PTY_LAST: dict[str, float] = {}
_GAMDL_LOCK = threading.Lock()

_GAMDL_API: dict[str, dict] = {}
_GAMDL_API_GEN = 0
_GAMDL_API_MAX = 16
_GAMDL_API_LAST: dict[str, float] = {}
_GAMDL_API_LOCK = threading.Lock()

# Maps sha256(pairing_token).hexdigest() -> {"username": str, "exp": float}
_PAIRING_TOKENS: dict[str, dict] = {}
_PAIRING_LOCK = threading.Lock()


def _require_uid(identifier: str) -> str:
    uid = resolve_user_id(identifier)
    if not uid:
        raise ValueError(f"Unknown user identity: {identifier!r}")
    return uid


def _enc_auth_path(identifier: str) -> Path:
    return get_user_state_dir_by_id(_require_uid(identifier)) / "gamdl_auth.enc"


def _gamdl_bin() -> str:
    venv_bin = SCRIPT_DIR / "venv" / "bin" / "gamdl"
    if venv_bin.is_file():
        return str(venv_bin)
    return env_str("GAMDL_BIN", "gamdl")


@contextlib.contextmanager
def _gamdl_auth_lock(username: str, timeout_sec: float = 0.0) -> Iterator[None]:
    """Serialize read/modify/write-back of gamdl_auth.enc across cron and web worker."""
    uid = _require_uid(username)
    lock_path = get_user_state_dir_by_id(uid) / ".gamdl_auth.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fh = lock_path.open("a+", encoding="utf-8")
    acquired = False
    try:
        if timeout_sec and timeout_sec > 0:
            deadline = time.monotonic() + float(timeout_sec)
            while True:
                try:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    acquired = True
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise TimeoutError("Apple Music session lock is busy")
                    time.sleep(0.1)
        else:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
            acquired = True
        yield
    finally:
        if acquired:
            with contextlib.suppress(OSError):
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        with contextlib.suppress(OSError):
            fh.close()


def _make_ram_tempdir(prefix: str) -> Path:
    return create_ephemeral_dir(prefix)


def _clean_part(val: str, fallback: str = "Unknown") -> str:
    return sanitize_path_component(val, fallback=fallback)


def _reserve_unique_destination(dst_dir: Path, base_stem: str, suffix: str) -> Path:
    """Atomically reserve a non-existing path via O_CREAT|O_EXCL to prevent overwrites."""
    dst_dir.mkdir(parents=True, exist_ok=True)
    candidates = [dst_dir / f"{base_stem}{suffix}"] + [
        dst_dir / f"{base_stem}_{idx}{suffix}" for idx in range(1, 10000)
    ]
    for cand in candidates:
        try:
            fd = os.open(str(cand), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o664)
            os.close(fd)
            return cand
        except FileExistsError:
            continue
    while True:
        cand = dst_dir / f"{base_stem}_{int(time.time())}_{os.urandom(3).hex()}{suffix}"
        try:
            fd = os.open(str(cand), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o664)
            os.close(fd)
            return cand
        except FileExistsError:
            continue


def _move_staged_audio_flat(
    stage_dir: Path,
    outdir: Path,
    *,
    cancel_event: threading.Event | None = None,
    username: str = "",
    rejected_out: list[str] | None = None,
    moved_out: list[Path] | None = None,
) -> list[Path]:
    """Verify and move audio files produced in staging into outdir atomically, recording immediately."""
    audio_files = [p for p in sorted(stage_dir.rglob("*")) if is_valid_audio_file(p)]
    moved: list[Path] = []
    for src in audio_files:
        if cancel_event is not None and cancel_event.is_set():
            break
        ok_v, v_info = verify_audio_file(src, cancel_event=cancel_event)
        if v_info == "cancelled":
            break
        if not ok_v:
            if rejected_out is not None:
                rejected_out.append(f"{v_info}:{src.name}")
            log_msg(f"[gamdl] Rejected invalid/corrupt audio '{src.name}' ({v_info})", level="WARN", user=username)
            continue
        stem = _clean_part(src.stem, "track")
        dst = move_file_unique_atomic(src, outdir, stem, src.suffix)
        if is_valid_audio_file(dst):
            ensure_media_permissions(dst)
            r_dst = dst.resolve()
            moved.append(r_dst)
            if moved_out is not None:
                moved_out.append(r_dst)
    return moved


def validate_auth_snapshot(raw_bytes: bytes) -> tuple[bool, str, dict]:
    """Strictly validate an apple-auth.json snapshot offline without contacting Apple."""
    if not raw_bytes or len(raw_bytes) > MAX_AUTH_STATE_BYTES:
        return False, f"Invalid apple-auth.json size (must be 1..{MAX_AUTH_STATE_BYTES} bytes).", {}
    try:
        doc = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeError, ValueError):
        return False, "apple-auth.json is not valid UTF-8 JSON.", {}
    if not isinstance(doc, dict):
        return False, "apple-auth.json must contain a JSON object.", {}
    if doc.get("kind") not in (None, "apple-auth-state"):
        return False, "Unexpected snapshot kind (expected apple-auth-state).", {}
    if doc.get("version") not in (None, 1):
        return False, "Unsupported apple-auth.json snapshot version.", {}
    files = doc.get("files")
    if not isinstance(files, dict):
        return False, "apple-auth.json is missing the 'files' map.", {}
    for req_key in ("store/adi.pb", "store/identity.json", "store-account-session.plist"):
        val = files.get(req_key)
        if not isinstance(val, str) or not val.strip():
            return False, f"apple-auth.json is missing required entry: {req_key}", {}
        try:
            decoded = base64.b64decode(val, validate=True)
        except Exception:
            return False, f"Invalid base64 data in entry: {req_key}", {}
        if not decoded:
            return False, f"Empty required entry: {req_key}", {}

    meta: dict = {"sdk_verified": False}
    try:
        from gamdl._vendor.apple_auth import Device
        from gamdl.api.apple_music.app.client import store_library
        from gamdl.api.apple_music.app.state import _offline_transport
    except ImportError:
        return True, "Validated JSON structure (gamdl SDK not importable in web venv).", meta

    try:
        library = store_library()
        with Device.memory(
            initial_state=raw_bytes,
            transport=_offline_transport,
            library=library,
        ) as device:
            session = device.store_session
            if session is None:
                return False, "Snapshot does not contain a signed-in Store session.", {}
            if getattr(session, "protocol", None) != "android_music":
                return False, "An Android Music Store session is required.", {}
        meta["sdk_verified"] = True
        return True, "Validated offline via gamdl SDK.", meta
    except Exception:
        return False, "gamdl SDK rejected the apple-auth.json snapshot.", {}


def _extract_storefront_from_raw(raw_bytes: bytes) -> str:
    try:
        import plistlib
        doc = json.loads(raw_bytes.decode("utf-8"))
        files = doc.get("files") or {}
        b64_plist = files.get("store-account-session.plist")
        if b64_plist:
            pl = plistlib.loads(base64.b64decode(b64_plist))
            for k in ("countryCode", "accountCountry", "storefrontCountryCode", "isoCountryCode"):
                v = pl.get(k)
                if isinstance(v, str) and re.fullmatch(r"[A-Za-z]{2}", v.strip()):
                    return v.strip().lower()
    except Exception:
        pass
    return ""


def get_user_gamdl_storefront(username: str, requested_storefront: str = "", *, persist: bool = True) -> str:
    from discovery_modules.db import get_setting, set_setting
    uid = resolve_user_id(username) if username else ""
    req = (requested_storefront or "").strip().lower()
    if req and req != "auto":
        if re.fullmatch(r"[a-z]{2}", req):
            if uid and persist:
                set_setting(f"gamdl_storefront_manual:{uid}", req)
            return req
    if uid:
        manual = get_setting(f"gamdl_storefront_manual:{uid}", "").strip().lower()
        if manual and re.fullmatch(r"[a-z]{2}", manual):
            return manual
        detected = get_setting(f"gamdl_storefront:{uid}", "").strip().lower()
        if detected and re.fullmatch(r"[a-z]{2}", detected):
            return detected
    env_sf = env_str("GAMDL_STOREFRONT", "").strip().lower()
    if env_sf and re.fullmatch(r"[a-z]{2}", env_sf):
        return env_sf
    tidal_cc = env_str("TIDAL_COUNTRY", "").strip().lower()
    if tidal_cc and re.fullmatch(r"[a-z]{2}", tidal_cc):
        return tidal_cc
    return "us"


def _expand_numeral_variants(q: str) -> list[str]:
    variants = [q]
    for arab, rom in [("2", "ii"), ("3", "iii"), ("1", "i"), ("4", "iv"), ("5", "v")]:
        pat_arab = rf"\b{arab}\b"
        if re.search(pat_arab, q, re.I):
            variants.append(re.sub(pat_arab, rom, q, flags=re.I))
        pat_rom = rf"\b{rom}\b"
        if re.search(pat_rom, q, re.I):
            variants.append(re.sub(pat_rom, arab, q, flags=re.I))
    seen = set()
    out = []
    for v in variants:
        clean_v = " ".join(v.split())
        if clean_v.lower() not in seen:
            seen.add(clean_v.lower())
            out.append(clean_v)
    return out


def _relaxed_query_variants(q: str) -> list[str]:
    words = q.split()
    if len(words) < 3:
        return []
    relaxed = []
    if len(words) == 3:
        relaxed.append(f"{words[1]} {words[2]}")
        relaxed.append(f"{words[0]} {words[1]}")
    elif len(words) >= 4:
        relaxed.append(" ".join(words[1:]))
        relaxed.append(" ".join(words[:-1]))
    return [r for r in relaxed if r.strip()]

def import_auth_snapshot(
    username: str,
    raw_bytes: bytes,
    *,
    expected_user_id: str = "",
    expected_auth_version: int | None = None,
) -> dict:
    """Validate offline and store apple-auth.json encrypted in state/users/id_<uid>/."""
    ok, msg, meta = validate_auth_snapshot(raw_bytes)
    if not ok:
        return {"ok": False, "error": msg}
    uid = _require_uid(username)
    if expected_user_id and uid != expected_user_id:
        return {"ok": False, "error": "Identity changed during import."}
    enc_p = get_user_state_dir_by_id(uid) / "gamdl_auth.enc"
    try:
        with _gamdl_auth_lock(uid, timeout_sec=5.0):
            if expected_auth_version is not None:
                cur_ident = get_user_identity(uid)
                if not cur_ident.get("exists") or int(cur_ident.get("auth_version") or 0) != int(expected_auth_version):
                    return {"ok": False, "error": "Account permissions changed during import."}
            write_encrypted_bytes_v3(enc_p, raw_bytes, user_id=uid)
    except TimeoutError:
        return {
            "ok": False,
            "busy": True,
            "error": "Apple Music session is currently busy (download in progress). Try again shortly.",
        }
    sf_extracted = _extract_storefront_from_raw(raw_bytes)
    if sf_extracted:
        from discovery_modules.db import set_setting
        set_setting(f"gamdl_storefront:{uid}", sf_extracted)
    log_msg("[gamdl] Imported and encrypted apple-auth.json snapshot", user=username)
    return {
        "ok": True,
        "message": "Apple Music session imported and encrypted.",
        "sdk_verified": bool(meta.get("sdk_verified")),
    }


def _safe_gamdl_error(exc: BaseException) -> str:
    """Expose only gamdl's pre-sanitized exceptions; never leak raw tracebacks or secrets."""
    try:
        from gamdl.api.exceptions import AppleStoreError, GamdlApiError, GamdlAuthenticationError, GamdlTransportError
        if isinstance(exc, AppleStoreError):
            return str(exc)
        if isinstance(exc, GamdlAuthenticationError):
            return "Apple Music authentication was rejected."
        if isinstance(exc, GamdlTransportError):
            return "Could not connect to Apple Store."
        if isinstance(exc, GamdlApiError):
            code = getattr(exc, "status_code", None)
            return f"Apple Music API error (HTTP {code})." if code else "Apple Music API error."
    except ImportError:
        pass
    if isinstance(exc, TimeoutError):
        return "Authentication timed out."
    return f"Apple Music auth failed ({type(exc).__name__})."


def verify_auth_snapshot(username: str) -> dict:
    """Reopen the saved encrypted session without prompting to confirm Store/AMP health."""
    uid = resolve_user_id(username)
    if not uid:
        return {"ok": False, "error": "No saved Apple Music session."}
    username = uid
    enc_p = get_user_state_dir_by_id(uid) / "gamdl_auth.enc"
    if not enc_p.is_file() or enc_p.stat().st_size <= 10:
        return {"ok": False, "error": "No saved Apple Music session."}
    try:
        from gamdl.api import AppleMusicApi
    except ImportError:
        return {"ok": False, "error": "gamdl Python package is not installed in this environment."}

    async def _check(path: Path) -> dict:
        async with await AppleMusicApi.from_apple_auth(path) as api:
            return {
                "ok": True,
                "active_subscription": bool(api.active_subscription),
                "storefront": str(api.storefront or ""),
            }

    try:
        with _gamdl_auth_lock(username):
            with ephemeral_decrypted_file_v3(enc_p, _require_uid(username), "apple-auth.json", write_back=True) as auth_tmp:
                res = asyncio.run(_check(auth_tmp))
        if res.get("storefront"):
            from discovery_modules.db import set_setting
            set_setting(f"gamdl_storefront:{username}", str(res["storefront"]).strip().lower())
        log_msg(
            f"[gamdl] Session verified (subscription={res['active_subscription']}, storefront={res['storefront']})",
            user=username,
        )
        return res
    except Exception as exc:
        err = _safe_gamdl_error(exc)
        log_msg(f"[gamdl] Session verification failed: {err}", level="WARN", user=username)
        return {"ok": False, "error": err}


# --- Option A: Single-use Pairing Tokens (SHA-256 stored in RAM, 10m TTL) ---

def _prune_pairing_tokens_locked(now: float) -> None:
    expired = [h for h, info in _PAIRING_TOKENS.items() if now >= float(info.get("exp", 0.0))]
    for h in expired:
        _PAIRING_TOKENS.pop(h, None)


def create_pairing_token(identifier: str, import_url: str) -> dict:
    ident = get_user_identity(identifier)
    if not ident.get("exists"):
        raise RuntimeError("Account does not exist")
    uid = str(ident["user_id"])
    raw_token = secrets.token_urlsafe(32)
    digest = hashlib.sha256(raw_token.encode("ascii")).hexdigest()
    now = time.time()
    exp = now + PAIRING_TOKEN_TTL_SEC
    with _PAIRING_LOCK:
        _prune_pairing_tokens_locked(now)
        for h in [k for k, v in _PAIRING_TOKENS.items() if v.get("user_id") == uid]:
            _PAIRING_TOKENS.pop(h, None)
        _PAIRING_TOKENS[digest] = {
            "username": str(ident["username"]),
            "user_id": uid,
            "auth_version": int(ident.get("auth_version") or 1),
            "exp": exp,
            "in_flight": False,
            "reserved_until": 0.0,
        }
    proto_flag = "--proto '=https' " if str(import_url or "").startswith("https://") else ""
    safe_import_url = shlex.quote(str(import_url or "").strip())
    cmd = (
        f'(d="$(mktemp -d)" && trap \'rm -rf "$d"\' EXIT && '
        f'gamdl --config "$d/config.yml" auth --apple-auth-path "$d/apple-auth.json" && '
        f'printf "X-Pairing-Token: {raw_token}\n" | '
        f'curl -fsS {proto_flag}-X POST -H @- '
        f'-F "file=@$d/apple-auth.json" {safe_import_url})'
    )
    return {
        "ok": True,
        "pairing_token": raw_token,
        "expires_at": exp,
        "ttl_sec": PAIRING_TOKEN_TTL_SEC,
        "command": cmd,
    }


def revoke_pairing_tokens(identifier: str | None = None) -> int:
    with _PAIRING_LOCK:
        if identifier is None:
            cnt = len(_PAIRING_TOKENS)
            _PAIRING_TOKENS.clear()
            return cnt
        uid = resolve_user_id(identifier)
        victims = [
            k for k, v in _PAIRING_TOKENS.items()
            if (uid and v.get("user_id") == uid) or v.get("username") == identifier
        ]
        for k in victims:
            _PAIRING_TOKENS.pop(k, None)
        return len(victims)


def reserve_pairing_token(raw_token: str, *, reserve_ttl_sec: float = 90.0) -> tuple[dict | None, str]:
    """W05: Atomically validates & reserves pairing token BEFORE multipart parsing."""
    from discovery_modules.local_auth import is_downloaders_only
    tok = (raw_token or "").strip()
    if not tok or len(tok) > 256:
        return None, "missing_or_invalid"
    digest = hashlib.sha256(tok.encode("ascii", errors="ignore")).hexdigest()
    now = time.time()
    with _PAIRING_LOCK:
        _prune_pairing_tokens_locked(now)
        matched_key = None
        for k in list(_PAIRING_TOKENS.keys()):
            if secrets.compare_digest(k, digest):
                matched_key = k
                break
        if matched_key is None:
            return None, "not_found"
        info = _PAIRING_TOKENS[matched_key]
        if now >= float(info.get("exp", 0.0)):
            _PAIRING_TOKENS.pop(matched_key, None)
            return None, "expired"
        if info.get("in_flight") and now < float(info.get("reserved_until", 0.0)):
            return None, "already_in_flight"
        uid = str(info.get("user_id") or "").strip()
        exp_av = int(info.get("auth_version") or -1)
        info["in_flight"] = True
        info["reserved_until"] = now + max(15.0, float(reserve_ttl_sec))

    ident = get_user_identity(uid)
    valid = (
        ident.get("exists")
        and ident.get("user_id") == uid
        and int(ident.get("auth_version") or 0) == exp_av
        and (ident.get("has_local_auth") if is_downloaders_only() else (ident.get("is_admin") or (ident.get("sso_enabled") and not ident.get("sso_explicitly_blocked"))))
    )
    if not valid:
        with _PAIRING_LOCK:
            _PAIRING_TOKENS.pop(matched_key, None)
        return None, "revoked"
    return {
        "digest": matched_key,
        "user_id": uid,
        "username": str(ident["username"]),
        "auth_version": exp_av,
    }, ""


def finalize_pairing_token(digest: str, *, consume: bool = True) -> None:
    if not digest:
        return
    with _PAIRING_LOCK:
        if consume:
            _PAIRING_TOKENS.pop(digest, None)
        elif digest in _PAIRING_TOKENS:
            _PAIRING_TOKENS[digest]["in_flight"] = False
            _PAIRING_TOKENS[digest]["reserved_until"] = 0.0


def consume_pairing_token(raw_token: str) -> str | None:
    res, _ = reserve_pairing_token(raw_token)
    if not res:
        return None
    finalize_pairing_token(res["digest"], consume=True)
    return res["user_id"]


# --- Option B: Direct Python API Auth (no PTY / no prompt_toolkit TUI) ---

def _drain_queue(q: queue.Queue) -> None:
    while True:
        try:
            q.get_nowait()
        except queue.Empty:
            break


def _wait_for_queue(q: queue.Queue, cancelled: threading.Event, timeout_sec: int) -> object:
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        if cancelled.is_set():
            raise RuntimeError("__CANCELLED__")
        try:
            return q.get(timeout=0.25)
        except queue.Empty:
            continue
    raise TimeoutError("Timed out waiting for Apple Account input.")


def start_api_auth(
    username: str,
    *,
    email: str = "",
    password: str = "",
    reset_device: bool = False,
) -> dict:
    try:
        from gamdl.api import AppleMusicApi
    except ImportError:
        return {
            "active": False,
            "done": True,
            "ok": False,
            "step": "error",
            "message": "",
            "error": "gamdl Python package is not installed in this environment.",
            "storefront": "",
            "active_subscription": None,
        }

    username = _require_uid(username)
    enc_p = _enc_auth_path(username)
    cancelled = threading.Event()
    cred_q: queue.Queue = queue.Queue(maxsize=1)
    two_fa_q: queue.Queue = queue.Queue(maxsize=1)

    global _GAMDL_API_GEN
    now = time.monotonic()
    has_initial_creds = bool(email.strip() and password)
    if has_initial_creds:
        cred_q.put_nowait((email.strip(), password))

    with _GAMDL_API_LOCK:
        prev = _GAMDL_API.get(username)
        if prev and not prev.get("done"):
            return _snapshot_api_auth_unlocked(prev)
        if (now - _GAMDL_API_LAST.get(username, 0.0)) < 2.0:
            return {
                "active": False, "done": True, "ok": False, "step": "error",
                "message": "", "error": "Please wait before starting Apple Music auth again.",
                "storefront": "", "active_subscription": None,
            }
        active_cnt = sum(1 for s in _GAMDL_API.values() if not s.get("done"))
        if active_cnt >= _GAMDL_API_MAX:
            return {
                "active": False, "done": True, "ok": False, "step": "error",
                "message": "", "error": "Too many active Apple Music auth sessions.",
                "storefront": "", "active_subscription": None,
            }
        _GAMDL_API_GEN += 1
        gen = _GAMDL_API_GEN
        _GAMDL_API_LAST[username] = now
        state = {
            "active": True,
            "done": False,
            "ok": False,
            "_gen": gen,
            "step": "authenticating" if has_initial_creds else "credentials",
            "message": "Signing in to Apple Account..." if has_initial_creds else "Enter Apple Account email and password.",
            "error": "",
            "storefront": "",
            "active_subscription": None,
            "_cred_q": cred_q,
            "_2fa_q": two_fa_q,
            "_cancelled": cancelled,
        }
        _GAMDL_API[username] = state

    def _set_state(**updates) -> None:
        with _GAMDL_API_LOCK:
            state.update(updates)

    def worker() -> None:
        tmp_dir: Path | None = None
        try:
            tmp_dir = _make_ram_tempdir("dd_gamdl_api_")
            ap_tmp = tmp_dir / "apple-auth.json"
            # Reuse existing device identity (identity.json / store/adi.pb) unless reset requested
            # to avoid burning Apple's offline device authorization limit (failureType=3058).
            if not reset_device and enc_p.is_file() and enc_p.stat().st_size > 10:
                with _gamdl_auth_lock(username):
                    existing = read_encrypted_bytes_v3(enc_p, user_id=username)
                if existing:
                    fd = os.open(str(ap_tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                    with os.fdopen(fd, "wb") as fh:
                        fh.write(existing)

            async def get_credentials() -> tuple[str, str]:
                if cred_q.empty():
                    _set_state(step="credentials", message="Enter Apple Account email and password.")
                item = await asyncio.to_thread(_wait_for_queue, cred_q, cancelled, API_PROMPT_TIMEOUT_SEC)
                _set_state(step="authenticating", message="Contacting Apple Store...")
                return item  # type: ignore[return-value]

            async def get_2fa_code() -> str:
                _set_state(step="two_factor", message="Apple requested a verification code (2FA).")
                code = await asyncio.to_thread(_wait_for_queue, two_fa_q, cancelled, API_PROMPT_TIMEOUT_SEC)
                _set_state(step="authenticating", message="Verifying code with Apple...")
                return str(code)

            async def run_login() -> tuple[str, bool]:
                async with await AppleMusicApi.from_apple_auth(
                    ap_tmp,
                    get_credentials=get_credentials,
                    get_2fa_code=get_2fa_code,
                    sign_in_again=True,
                ) as api:
                    return str(api.storefront or ""), bool(api.active_subscription)

            storefront, active_sub = asyncio.run(run_login())
            if cancelled.is_set():
                _set_state(step="cancelled", message="Authentication cancelled.")
                return
            if not ap_tmp.is_file() or ap_tmp.stat().st_size <= 10:
                raise RuntimeError("Snapshot file was not created.")
            new_bytes = ap_tmp.read_bytes()
            ok_snap, snap_msg, _ = validate_auth_snapshot(new_bytes)
            if not ok_snap:
                _set_state(error=snap_msg, step="error")
                return
            with _GAMDL_API_LOCK:
                if _GAMDL_API.get(username) is not state or state.get("_gen") != gen or cancelled.is_set():
                    state["step"] = "cancelled"
                    state["message"] = "Authentication cancelled."
                    return
                state["step"] = "finishing"
            with _gamdl_auth_lock(username):
                with _GAMDL_API_LOCK:
                    if _GAMDL_API.get(username) is not state or state.get("_gen") != gen or cancelled.is_set():
                        state["step"] = "cancelled"
                        state["message"] = "Authentication cancelled."
                        return
                write_encrypted_bytes_v3(enc_p, new_bytes, user_id=username)
            if storefront:
                from discovery_modules.db import set_setting
                set_setting(f"gamdl_storefront:{username}", storefront.strip().lower())
            _set_state(
                ok=True,
                step="done",
                storefront=storefront,
                active_subscription=active_sub,
                message=(
                    f"Signed in (storefront={storefront or '?'}, "
                    f"subscription={'active' if active_sub else 'not confirmed'})."
                ),
            )
            log_msg(
                f"[gamdl] API auth succeeded (storefront={storefront or '?'}, subscription={active_sub})",
                user=username,
            )
        except RuntimeError as exc:
            if str(exc) == "__CANCELLED__" or cancelled.is_set():
                _set_state(step="cancelled", message="Authentication cancelled.")
            else:
                safe_e = _safe_gamdl_error(exc)
                _set_state(step="error", error=safe_e)
                log_msg(f"[gamdl] API auth error: {safe_e}", level="WARN", user=username)
        except Exception as exc:
            if cancelled.is_set():
                _set_state(step="cancelled", message="Authentication cancelled.")
            else:
                safe_e = _safe_gamdl_error(exc)
                _set_state(step="error", error=safe_e)
                log_msg(f"[gamdl] API auth error: {safe_e}", level="WARN", user=username)
        finally:
            _drain_queue(cred_q)
            _drain_queue(two_fa_q)
            _set_state(active=False, done=True)
            if tmp_dir is not None:
                shutil.rmtree(tmp_dir, ignore_errors=True)

    threading.Thread(target=worker, daemon=True, name=f"gamdl-auth-{os.getpid()}").start()
    time.sleep(0.25)
    return get_api_auth_status(username)


def _snapshot_api_auth_unlocked(st: dict | None) -> dict:
    if not st:
        return {
            "active": False,
            "done": True,
            "ok": False,
            "step": "idle",
            "message": "",
            "error": "",
            "storefront": "",
            "active_subscription": None,
        }
    return {
        "active": bool(st.get("active")),
        "done": bool(st.get("done")),
        "ok": bool(st.get("ok")),
        "step": str(st.get("step") or ""),
        "message": str(st.get("message") or ""),
        "error": str(st.get("error") or ""),
        "storefront": str(st.get("storefront") or ""),
        "active_subscription": st.get("active_subscription"),
    }


def submit_api_auth(username: str, *, email: str = "", password: str = "", code: str = "") -> dict:
    username = resolve_user_id(username) or username
    should_sleep = False
    with _GAMDL_API_LOCK:
        st = _GAMDL_API.get(username)
        if not st or st.get("done"):
            return _snapshot_api_auth_unlocked(st)
        step = st.get("step")
        if step == "credentials":
            if not email.strip() or not password:
                st["error"] = "Apple Account email and password are required."
                return _snapshot_api_auth_unlocked(st)
            st["error"] = ""
            _drain_queue(st["_cred_q"])
            try:
                st["_cred_q"].put_nowait((email.strip(), password))
            except queue.Full:
                return _snapshot_api_auth_unlocked(st)
            st["step"] = "authenticating"
            st["message"] = "Contacting Apple Store..."
            should_sleep = True
        elif step == "two_factor":
            if not code.strip():
                st["error"] = "Verification code is required."
                return _snapshot_api_auth_unlocked(st)
            st["error"] = ""
            _drain_queue(st["_2fa_q"])
            try:
                st["_2fa_q"].put_nowait(code.strip())
            except queue.Full:
                return _snapshot_api_auth_unlocked(st)
            st["step"] = "authenticating"
            st["message"] = "Verifying code with Apple..."
            should_sleep = True
        snap = _snapshot_api_auth_unlocked(st)
    if not should_sleep:
        return snap
    time.sleep(0.2)
    return get_api_auth_status(username)



def cancel_api_auth(username: str) -> dict:
    username = resolve_user_id(username) or username
    with _GAMDL_API_LOCK:
        st = _GAMDL_API.get(username)
        if st and not st.get("done"):
            st["_cancelled"].set()
            _drain_queue(st["_cred_q"])
            _drain_queue(st["_2fa_q"])
            st["step"] = "cancelled"
            st["message"] = "Cancelling..."
    return get_api_auth_status(username)



def get_api_auth_status(username: str) -> dict:
    username = resolve_user_id(username) or username
    with _GAMDL_API_LOCK:
        return _snapshot_api_auth_unlocked(_GAMDL_API.get(username))


# --- Provider implementation ---

class GamdlProvider(BaseProvider):
    name = "gamdl"
    display_name = "Apple Music (gamdl)"
    repo_url = "https://github.com/glomatico/gamdl"
    auth_help = (
        "Direct Apple Account API auth (email/password/2FA processed only in RAM, never stored) "
        "or offline import of apple-auth.json. Session is encrypted per user."
    )

    def is_available(self) -> bool:
        b = _gamdl_bin()
        return Path(b).is_file() or shutil.which(b) is not None

    def get_auth_status(self, username: str) -> dict:
        uid = resolve_user_id(username)
        if not uid:
            return {"authenticated": False, "expired": False, "detail": "Not signed in"}
        ap = get_user_state_dir_by_id(uid) / "gamdl_auth.enc"
        ok = ap.is_file() and ap.stat().st_size > 10
        return {"authenticated": ok, "expired": False, "detail": "apple-auth encrypted" if ok else "Not signed in"}

    def _base_cmd(
        self,
        auth_file: Path,
        outdir: Path,
        *,
        target_mode: str = "various",
        folder_name: str = "",
    ) -> tuple[list[str], Path, bool]:
        """Return (cmd, dest_dir, use_flat_staging).

        Always passes --no-config (top-level) and --no-database (rip) so multiple
        users sharing SVC_USER never share ~/.gamdl/config.yml or media.sqlite3.
        Avoids empty template strings (gamdl 5.0 raises ValueError on "").
        """
        custom = sanitize_path_component(folder_name, fallback="") if (folder_name or "").strip() else ""
        dest = (outdir / custom) if custom else outdir
        dest.mkdir(parents=True, exist_ok=True)
        use_flat_staging = bool(custom or target_mode in ("various", "single"))
        cmd = [
            _gamdl_bin(),
            "--no-config",
            "rip",
            "--no-database",
            "--apple-auth-path", str(auth_file),
            "--song-codec-priority", env_str("GAMDL_CODEC_PRIORITY", "alac,aac"),
            "--drm-fallback", env_str("GAMDL_DRM_FALLBACK", "auto"),
            "--concurrent-downloads", str(max(1, env_int("GAMDL_CONCURRENT_DOWNLOADS", 1))),
            "--no-progress",
        ]
        if use_flat_staging:
            cmd.extend([
                "--album-folder-template", "_flat",
                "--compilation-folder-template", "_flat",
                "--no-album-folder-template", "_flat",
                "--single-disc-file-template", "{artist} - {title}",
                "--multi-disc-file-template", "{artist} - {title}",
                "--no-album-file-template", "{artist} - {title}",
            ])
        elif target_mode in ("various_albums", "zip", "album"):
            cmd.extend([
                "--album-folder-template", "{album_artist} - {album}",
                "--compilation-folder-template", "Compilations - {album}",
                "--single-disc-file-template", "{track:02d} {title}",
            ])
        else:
            cmd.extend([
                "--album-folder-template", "{album_artist}/{album_artist} - {album}",
                "--single-disc-file-template", "{track:02d} {title}",
            ])
        prd = env_str("GAMDL_PLAYREADY_DEVICE", "")
        if prd:
            cmd.extend(["--playready-device-path", prd])
        return cmd, dest, use_flat_staging

    @staticmethod
    def _build_canonical_apple_url(it: dict, stype: str, country: str) -> str:
        raw_url = str(it.get("collectionViewUrl" if stype == "album" else "trackViewUrl") or "").strip()
        if raw_url.startswith(("https://music.apple.com/", "https://classical.music.apple.com/")):
            return raw_url
        cc = (country or "us").strip().lower()
        if not re.fullmatch(r"[a-z]{2}", cc):
            cc = "us"
        col_id = it.get("collectionId")
        trk_id = it.get("trackId")
        if col_id and str(col_id).isdigit():
            if stype == "track" and trk_id and str(trk_id).isdigit():
                return f"https://music.apple.com/{cc}/album/{col_id}?i={trk_id}"
            return f"https://music.apple.com/{cc}/album/{col_id}"
        return ""

    @staticmethod
    def _clean_search_term(raw: str) -> str:
        return re.sub(r"[\s\-—–_/]+", " ", str(raw or "")).strip()

    def _search_via_amp_api(
        self,
        username: str,
        terms: list[str],
        *,
        stype: str,
        limit: int,
    ) -> list[dict] | None:
        uid = resolve_user_id(username)
        if not uid:
            return None
        enc_p = get_user_state_dir_by_id(uid) / "gamdl_auth.enc"
        if not enc_p.is_file() or enc_p.stat().st_size <= 10:
            return None
        try:
            from gamdl.api import AppleMusicApi
        except ImportError:
            return None
        if not hasattr(AppleMusicApi, "get_search_results"):
            return None

        amp_type = "albums" if stype == "album" else "songs"

        async def _run(path: Path) -> list[dict]:
            collected: list[dict] = []
            seen_ids: set[str] = set()
            async with await AppleMusicApi.from_apple_auth(path) as api:
                for term in terms:
                    try:
                        raw = await api.get_search_results(term, types=amp_type, limit=min(25, limit))
                    except Exception:
                        continue
                    bucket = ((raw or {}).get("results") or {}).get(amp_type) or {}
                    data_list = bucket.get("data") or []
                    for row in data_list:
                        if not isinstance(row, dict):
                            continue
                        rid = str(row.get("id") or "").strip()
                        if rid and rid in seen_ids:
                            continue
                        attrs = row.get("attributes") if isinstance(row.get("attributes"), dict) else {}
                        view_url = str(attrs.get("url") or "").strip()
                        if not self._is_safe_apple_url(view_url):
                            continue
                        if rid:
                            seen_ids.add(rid)
                        rel_date = str(attrs.get("releaseDate") or "")
                        yr = rel_date[:4] if len(rel_date) >= 4 and rel_date[:4].isdigit() else ""
                        if stype == "album":
                            collected.append({
                                "provider": self.name,
                                "kind": "album",
                                "artist": str(attrs.get("artistName") or "").strip(),
                                "album": str(attrs.get("name") or "").strip(),
                                "title": "",
                                "year": yr,
                                "url": view_url,
                            })
                        else:
                            collected.append({
                                "provider": self.name,
                                "kind": "track",
                                "artist": str(attrs.get("artistName") or "").strip(),
                                "album": str(attrs.get("albumName") or "").strip(),
                                "title": str(attrs.get("name") or "").strip(),
                                "year": yr,
                                "url": view_url,
                            })
            return collected

        try:
            with _gamdl_auth_lock(username, timeout_sec=3.0):
                with ephemeral_decrypted_file_v3(enc_p, uid, "apple-auth.json", write_back=False) as auth_tmp:
                    return asyncio.run(_run(auth_tmp))
        except TimeoutError:
            log_msg("[gamdl] AMP search skipped (session lock busy); falling back to iTunes Search API", level="DEBUG", user=username)
            return None
        except Exception as exc:
            log_msg(f"[gamdl] AMP search failed ({_safe_gamdl_error(exc)}); falling back to iTunes Search API", level="DEBUG", user=username)
            return None

    def search(
        self,
        query: str,
        username: str,
        *,
        search_type: str = "track",
        limit: int = 20,
        storefront: str = "",
        artist: str = "",
        album: str = "",
        title: str = "",
    ) -> list[dict]:
        a_in = self._clean_search_term(artist)
        al_in = self._clean_search_term(album)
        t_in = self._clean_search_term(title)
        q_in = self._clean_search_term(query)

        parts = [p for p in (a_in, al_in, t_in) if p]
        q = " ".join(parts) if parts else q_in
        if not q:
            return []

        stype = "album" if search_type == "album" else "track"
        lim = max(1, min(int(limit), 50))
        country = get_user_gamdl_storefront(username, storefront, persist=False)

        # Build prioritized search terms (exact + numeral variants like 2 <-> ii)
        raw_terms: list[str] = [q]
        if t_in and a_in and al_in:
            raw_terms.append(f"{a_in} {t_in}")
        if al_in and a_in and not t_in:
            raw_terms.append(f"{a_in} {al_in}")
        expanded_terms: list[str] = []
        seen_t: set[str] = set()
        for rt in raw_terms:
            for cand in _expand_numeral_variants(rt):
                low = cand.lower()
                if low and low not in seen_t:
                    seen_t.add(low)
                    expanded_terms.append(cand)

        def _score_result(res: dict) -> tuple:
            ra = str(res.get("artist") or "").lower()
            ral = str(res.get("album") or "").lower()
            rt = str(res.get("title") or "").lower()
            full = f"{ra} {ral} {rt}"

            def _field_score(needle: str, hay: str) -> int:
                if not needle:
                    return 0
                n_low = needle.lower()
                variants = [v.lower() for v in _expand_numeral_variants(n_low)]
                if any(hay == v for v in variants):
                    return 4
                if any(v in hay for v in variants):
                    return 3
                toks = set(re.findall(r"\w+", n_low))
                if toks:
                    return sum(1 for tok in toks if tok in hay)
                return 0

            if parts:
                f_score = (
                    _field_score(a_in, ra)
                    + _field_score(al_in, ral)
                    + _field_score(t_in, rt)
                )
                all_present = 1 if (
                    (not a_in or any(v.lower() in ra for v in _expand_numeral_variants(a_in)))
                    and (not al_in or any(v.lower() in ral for v in _expand_numeral_variants(al_in)))
                    and (not t_in or any(v.lower() in rt for v in _expand_numeral_variants(t_in)))
                ) else 0
                return (all_present, f_score, -len(rt or ral))

            q_toks = set(re.findall(r"\w+", q.lower()))
            for arab, rom in [("2", "ii"), ("3", "iii"), ("1", "i"), ("4", "iv"), ("5", "v")]:
                if arab in q_toks:
                    q_toks.add(rom)
                if rom in q_toks:
                    q_toks.add(arab)
            matched = sum(1 for tok in q_toks if tok in full)
            exact = 1 if any(v.lower() in (rt if stype == "track" else ral) for v in _expand_numeral_variants(q)) else 0
            return (matched, exact, -len(rt or ral))

        # 1. Primary: live Apple Music catalog search via AppleMusicApi (if authenticated)
        amp_results = self._search_via_amp_api(username, expanded_terms[:4], stype=stype, limit=lim)
        if amp_results:
            amp_results.sort(key=_score_result, reverse=True)
            log_msg(f"[gamdl] AMP search returned {len(amp_results)} result(s) for '{q}' ({stype})", level="DEBUG", user=username)
            return amp_results[:lim]

        # 2. Fallback: iTunes Search API with browser User-Agent & attribute targeting
        def _do_fetch(term_str: str, attr: str = "") -> list[dict]:
            params: dict[str, object] = {
                "term": term_str,
                "media": "music",
                "entity": "album" if stype == "album" else "song",
                "country": country,
                "limit": lim,
            }
            if attr:
                params["attribute"] = attr
            req_url = f"https://itunes.apple.com/search?{urlencode(params)}"
            req = urllib.request.Request(req_url, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"})
            try:
                with urllib.request.urlopen(req, timeout=12) as resp:
                    return json.loads(resp.read(2 * 1024 * 1024).decode("utf-8", errors="replace")).get("results") or []
            except Exception as exc:
                log_msg(f"[gamdl] iTunes Search error ({country}/{attr or 'any'} '{term_str}'): {exc}", level="DEBUG", user=username)
                return []

        seen_ids: set[str] = set()
        items: list[dict] = []

        def _add_items(batch: list[dict]) -> None:
            for it in batch:
                if not isinstance(it, dict):
                    continue
                iid = str(it.get("collectionId" if stype == "album" else "trackId") or "")
                if iid and iid not in seen_ids:
                    seen_ids.add(iid)
                    items.append(it)

        for cand in expanded_terms[:4]:
            _add_items(_do_fetch(cand))

        if t_in and stype == "track":
            for cand in _expand_numeral_variants(t_in)[:2]:
                _add_items(_do_fetch(cand, "songTerm"))
        if al_in:
            for cand in _expand_numeral_variants(al_in)[:2]:
                _add_items(_do_fetch(cand, "albumTerm"))
        if a_in and not (t_in or al_in):
            _add_items(_do_fetch(a_in, "artistTerm"))

        if not parts and len(q.split()) >= 3:
            for rel in _relaxed_query_variants(q):
                _add_items(_do_fetch(rel))

        results: list[dict] = []
        for it in items:
            view_url = self._build_canonical_apple_url(it, stype, country)
            if not self._is_safe_apple_url(view_url):
                continue
            raw_date = str(it.get("releaseDate") or "")
            year_str = raw_date[:4] if len(raw_date) >= 4 and raw_date[:4].isdigit() else ""
            results.append({
                "provider": self.name,
                "kind": stype,
                "artist": str(it.get("artistName") or "").strip(),
                "album": str(it.get("collectionName") or "").strip(),
                "title": "" if stype == "album" else str(it.get("trackName") or "").strip(),
                "year": year_str,
                "url": view_url,
            })

        results.sort(key=_score_result, reverse=True)
        return results[:lim]

    @staticmethod
    def _is_safe_apple_url(raw_url: str) -> bool:
        val = str(raw_url or "").strip()
        if not val or any(ch.isspace() or ord(ch) < 32 for ch in val):
            return False
        sp = urlsplit(val)
        return sp.scheme == "https" and (sp.hostname or "").lower() in ("music.apple.com", "classical.music.apple.com")

    def _itunes_fallback_url(self, artist: str, title: str, username: str = "") -> str | None:
        country = get_user_gamdl_storefront(username)
        ta, tt = normalize(artist), normalize(title)
        clean_q = f"{artist} {title}".strip()

        for cand in _expand_numeral_variants(clean_q):
            url = f"https://itunes.apple.com/search?{urlencode({'term': cand, 'entity': 'song', 'country': country, 'limit': 5})}"
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"})
                with urllib.request.urlopen(req, timeout=10) as resp:
                    items = json.loads(resp.read(1024 * 1024).decode("utf-8", errors="replace")).get("results") or []
                for it in items:
                    it_title = normalize(it.get("trackName") or "")
                    it_artist = normalize(it.get("artistName") or "")
                    v_url = str(it.get("trackViewUrl") or "").strip()
                    if (tt in it_title or it_title in tt) and (ta in it_artist or it_artist in ta) and self._is_safe_apple_url(v_url):
                        return v_url
            except Exception:
                pass

        for rel in _relaxed_query_variants(clean_q):
            url = f"https://itunes.apple.com/search?{urlencode({'term': rel, 'entity': 'song', 'country': country, 'limit': 5})}"
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"})
                with urllib.request.urlopen(req, timeout=10) as resp:
                    items = json.loads(resp.read(1024 * 1024).decode("utf-8", errors="replace")).get("results") or []
                for it in items:
                    it_title = normalize(it.get("trackName") or "")
                    it_artist = normalize(it.get("artistName") or "")
                    v_url = str(it.get("trackViewUrl") or "").strip()
                    if (
                        tt and ta and it_title and it_artist
                        and (tt in it_title or it_title in tt)
                        and (ta in it_artist or it_artist in ta)
                        and self._is_safe_apple_url(v_url)
                    ):
                        return v_url
            except Exception:
                pass
        return None

    _COMPILATION_RE = re.compile(
        r"\b(?:greatest\s+hits|best\s+of|ultimate\s+collection|the\s+essential|anthology|compilation|soundtrack|ost)\b",
        re.IGNORECASE,
    )
    _ISRC_CODE_RE = re.compile(r"^[A-Z]{2}[A-Z0-9]{3}\d{7}$")

    @classmethod
    def _pick_best_apple_song(cls, songs: list[dict], artist: str = "", title: str = "") -> dict | None:
        """Deterministically selects the best song-only Apple Music entry (never music-videos)."""
        ta, tt = normalize(artist), normalize(title)
        scored: list[tuple] = []
        for row in songs or []:
            if not isinstance(row, dict):
                continue
            rtype = str(row.get("type") or "songs").strip().lower()
            if rtype not in ("songs", "song"):
                continue
            attrs = row.get("attributes") if isinstance(row.get("attributes"), dict) else {}
            url = str(attrs.get("url") or "").strip()
            if not cls._is_safe_apple_url(url):
                continue
            song_id = str(row.get("id") or "").strip()
            r_artist = str(attrs.get("artistName") or "").strip()
            r_title = str(attrs.get("name") or "").strip()
            r_album = str(attrs.get("albumName") or "").strip()
            traits = [str(t).strip().lower() for t in (attrs.get("audioTraits") or []) if t]
            rel_date = str(attrs.get("releaseDate") or "").strip()
            has_play = 1 if isinstance(attrs.get("playParams"), dict) else 0

            if "hi-res-lossless" in traits:
                q_tier = 3
            elif "lossless" in traits:
                q_tier = 2
            else:
                q_tier = 1

            title_exact = 1 if (tt and normalize(r_title) == tt) else 0
            artist_match = 1 if (ta and (ta in normalize(r_artist) or normalize(r_artist) in ta)) else 0
            not_comp = 0 if cls._COMPILATION_RE.search(r_album) else 1
            date_digits = re.sub(r"\D+", "", rel_date)[:8]
            date_score = -int(date_digits) if len(date_digits) == 8 else -99999999
            id_tie = -int(song_id) if song_id.isdigit() else 0

            scored.append((
                (has_play, q_tier, title_exact, artist_match, not_comp, date_score, id_tie),
                {
                    "song_id": song_id,
                    "url": url,
                    "artist": r_artist,
                    "title": r_title,
                    "album": r_album,
                    "audio_traits": traits,
                    "release_date": rel_date,
                },
            ))
        if not scored:
            return None
        scored.sort(key=lambda item: item[0], reverse=True)
        return scored[0][1]

    def _resolve_isrc_to_song_url(
        self,
        isrc: str,
        username: str,
        *,
        artist: str = "",
        title: str = "",
        auth_tmp: Path | None = None,
    ) -> tuple[str | None, str, bool]:
        """
        Resolves an ISRC strictly to a song URL via global apple_isrc_cache first,
        then authenticated AppleMusicApi.get_songs_by_isrc() (never music-videos).
        Returns (url_or_None, storefront_used, from_cache).
        """
        code = str(isrc or "").strip().upper()
        if code.startswith("ISRC:"):
            code = code[5:].strip().upper()
        if not self._ISRC_CODE_RE.fullmatch(code):
            return None, "", False

        sf = get_user_gamdl_storefront(username)
        cached = get_apple_isrc_cache(code, sf)
        if cached and self._is_safe_apple_url(cached.get("url") or ""):
            log_msg(f"[gamdl] ISRC cache hit: {code} ({sf}) -> {cached['url']}", level="DEBUG", user=username)
            return str(cached["url"]), sf, True

        if auth_tmp is None or not auth_tmp.is_file():
            return None, sf, False
        try:
            from gamdl.api import AppleMusicApi
        except ImportError:
            return None, sf, False

        async def _fetch(path: Path) -> tuple[str, list[dict]]:
            async with await AppleMusicApi.from_apple_auth(path) as api:
                api_sf = str(api.storefront or "").strip().lower()
                raw = await asyncio.wait_for(api.get_songs_by_isrc(code), timeout=20.0)
                items = (raw or {}).get("data") or []
                return api_sf, (items if isinstance(items, list) else [])

        try:
            api_sf, items = asyncio.run(_fetch(auth_tmp))
        except Exception as exc:
            log_msg(f"[gamdl] ISRC lookup failed ({code}): {_safe_gamdl_error(exc)}", level="WARN", user=username)
            return None, sf, False

        eff_sf = api_sf if re.fullmatch(r"[a-z]{2}", api_sf) else sf
        if api_sf and re.fullmatch(r"[a-z]{2}", api_sf):
            from discovery_modules.db import set_setting
            uid_s = resolve_user_id(username)
            if uid_s:
                set_setting(f"gamdl_storefront:{uid_s}", api_sf)

        picked = self._pick_best_apple_song(items, artist=artist, title=title)
        if not picked:
            log_msg(f"[gamdl] ISRC {code} ({eff_sf}) returned no songs in Apple Music catalog", level="DEBUG", user=username)
            return None, eff_sf, False

        put_apple_isrc_cache(
            code,
            eff_sf,
            song_id=picked["song_id"],
            url=picked["url"],
            artist=picked["artist"],
            title=picked["title"],
            album=picked["album"],
            audio_traits=picked["audio_traits"],
            release_date=picked["release_date"],
        )
        log_msg(
            f"[gamdl] ISRC resolved & cached: {code} ({eff_sf}) -> {picked['artist']} - {picked['title']} [{picked['album']}]",
            level="DEBUG",
            user=username,
        )
        return picked["url"], eff_sf, False

    def download_track(self, query: TrackQuery, outdir: Path, username: str, *, dry_run: bool = False) -> DownloadResult:
        enc_p = _enc_auth_path(username)
        if not enc_p.is_file():
            return DownloadResult(ok=False, failed=True, provider=self.name, error="Apple auth not configured")
        if dry_run:
            dry_target = ""
            for isrc_c in (query.isrcs or []):
                c_url, _, _ = self._resolve_isrc_to_song_url(isrc_c, username, artist=query.artist, title=query.title, auth_tmp=None)
                if c_url:
                    dry_target = c_url
                    break
            dry_target = dry_target or (f"isrc:{query.isrcs[0]}" if query.isrcs else (self._itunes_fallback_url(query.artist, query.title, username=username) or ""))
            if not dry_target:
                return DownloadResult(ok=False, not_found=True, provider=self.name, reason="not_in_catalog")
            log_msg(f"[DRY-RUN] gamdl: {query.artist} - {query.title} ({dry_target}) -> {outdir}", user=username)
            return DownloadResult(ok=False, provider=self.name)

        outdir.mkdir(parents=True, exist_ok=True)
        stage = Path(tempfile.mkdtemp(prefix=".gamdl_stage_", dir=str(outdir)))
        used_isrc = ""
        used_sf = ""
        from_cache = False
        target_arg: str | None = None
        out_txt = ""
        try:
            with _gamdl_auth_lock(username):
                with ephemeral_decrypted_file_v3(enc_p, _require_uid(username), "apple-auth.json", write_back=True) as auth_tmp:
                    for isrc_c in (query.isrcs or []):
                        r_url, r_sf, r_cached = self._resolve_isrc_to_song_url(
                            isrc_c, username, artist=query.artist, title=query.title, auth_tmp=auth_tmp
                        )
                        if r_url:
                            target_arg = r_url
                            used_isrc = str(isrc_c).strip().upper()
                            used_sf = r_sf
                            from_cache = r_cached
                            break
                    if not target_arg:
                        target_arg = self._itunes_fallback_url(query.artist, query.title, username=username)
                    if not target_arg:
                        return DownloadResult(ok=False, not_found=True, provider=self.name, reason="not_in_catalog")

                    log_msg(f"gamdl: {query.artist} - {query.title} ({target_arg}) -> {outdir}", user=username)
                    base_cmd, _, _ = self._base_cmd(auth_tmp, outdir, target_mode="various")
                    cmd = base_cmd + ["--output-dir", str(stage), target_arg]
                    rc, out_txt, timed_out = run_streaming_command(
                        cmd,
                        cwd=stage,
                        timeout=env_int("YADAL_TIMEOUT_SEC", 120),
                        username=username,
                    )
            if timed_out:
                return DownloadResult(ok=False, failed=True, provider=self.name, error="timeout")
            if rc != 0:
                if from_cache and used_isrc and ("404" in out_txt or "not found" in out_txt.lower()):
                    delete_apple_isrc_cache(used_isrc, used_sf)
                return DownloadResult(ok=False, failed=True, provider=self.name, error=f"rc={rc}")

            rejected: list[str] = []
            new_files = _move_staged_audio_flat(stage, outdir, username=username, rejected_out=rejected)
            if not new_files:
                log_msg(f"[gamdl] Exited 0 but no valid audio file appeared for {query.artist} - {query.title}", level="WARN", user=username)
                if any(r.startswith("ffprobe_missing:") for r in rejected):
                    err_msg = "ffprobe binary is required for mandatory audio stream verification"
                else:
                    err_msg = "Audio stream verification failed" if rejected else "No audio file produced"
                return DownloadResult(ok=False, failed=True, not_found=False, provider=self.name, error=err_msg)
            d_min = env_float("GAMDL_DELAY_MIN_SEC", 2.0)
            d_max = env_float("GAMDL_DELAY_MAX_SEC", 6.0)
            if max(d_min, d_max) > 0:
                time.sleep(random.uniform(d_min, max(d_min, d_max)))
            return DownloadResult(ok=True, provider=self.name, downloaded_files=new_files)
        except OSError as exc:
            return DownloadResult(ok=False, failed=True, provider=self.name, error=str(exc))
        finally:
            shutil.rmtree(stage, ignore_errors=True)

    def download_url(
        self,
        url: str,
        outdir: Path,
        username: str,
        *,
        target_mode: str = "various",
        folder_name: str = "",
        job_id: str = "",
        cancel_event: threading.Event | None = None,
        progress_cb=None,
        created_files_out: list[Path] | None = None,
        allow_lossy: bool = False,
        skip_non_lossless: bool = False,
    ) -> tuple[bool, str]:
        enc_p = _enc_auth_path(username)
        if not enc_p.is_file():
            return False, "Apple Music session not configured for this user"
        outdir.mkdir(parents=True, exist_ok=True)
        stage: Path | None = None
        try:
            used_isrc = ""
            used_sf = ""
            from_cache = False
            with _gamdl_auth_lock(username):
                with ephemeral_decrypted_file_v3(enc_p, _require_uid(username), "apple-auth.json", write_back=True) as auth_tmp:
                    effective_url = url
                    if url.lower().startswith("isrc:"):
                        r_url, r_sf, r_cached = self._resolve_isrc_to_song_url(
                            url[5:].strip(), username, auth_tmp=auth_tmp
                        )
                        if not r_url:
                            return False, "ISRC not found in Apple Music songs catalog"
                        effective_url = r_url
                        used_isrc = url[5:].strip().upper()
                        used_sf = r_sf
                        from_cache = r_cached
                    base_cmd, dest, use_flat_staging = self._base_cmd(
                        auth_tmp, outdir, target_mode=target_mode, folder_name=folder_name
                    )
                    # Always isolate downloads inside a private per-job staging dir across ALL modes
                    stage = Path(tempfile.mkdtemp(prefix=".gamdl_stage_", dir=str(dest)))
                    cmd = base_cmd + ["--output-dir", str(stage), effective_url]
                    rc, output, timed_out = run_streaming_command(
                        cmd,
                        cwd=stage,
                        timeout=env_int("GAMDL_URL_TIMEOUT_SEC", 1800),
                        username=username,
                        job_id=job_id,
                        cancel_event=cancel_event,
                    )
            if cancel_event is not None and cancel_event.is_set():
                return False, "cancelled"
            if timed_out:
                return False, "timeout"
            if rc != 0:
                if from_cache and used_isrc and ("404" in output or "not found" in output.lower()):
                    delete_apple_isrc_cache(used_isrc, used_sf)
                return False, f"rc={rc}"

            if use_flat_staging:
                rejected_flat: list[str] = []
                moved = _move_staged_audio_flat(
                    stage, dest, cancel_event=cancel_event, username=username,
                    rejected_out=rejected_flat, moved_out=created_files_out,
                )
                if cancel_event is not None and cancel_event.is_set():
                    return False, "cancelled"
                if not moved:
                    if any(r.startswith("ffprobe_missing:") for r in rejected_flat):
                        return False, "ffprobe binary is required for mandatory audio stream verification"
                    return False, ("Downloaded files failed audio stream verification" if rejected_flat else "No audio files were downloaded")
                if rejected_flat:
                    return True, f"partial:{len(moved)}/{len(moved) + len(rejected_flat)}"
                return True, "ok"

            staged_audio = [p for p in sorted(stage.rglob("*")) if is_valid_audio_file(p)]
            if not staged_audio:
                return False, "No audio files were downloaded"
            final_audio_paths: list[Path] = []
            bad_cnt = 0
            saw_probe_missing = False
            for src in staged_audio:
                if cancel_event is not None and cancel_event.is_set():
                    return False, "cancelled"
                if src.is_symlink() or not is_valid_audio_file(src):
                    continue
                ok_v, v_info = verify_audio_file(src, cancel_event=cancel_event)
                if v_info == "cancelled":
                    return False, "cancelled"
                if not ok_v:
                    bad_cnt += 1
                    if v_info == "ffprobe_missing":
                        saw_probe_missing = True
                    log_msg(f"[gamdl] Rejected invalid/corrupt audio '{src.name}' ({v_info})", level="WARN", user=username)
                    continue
                rel = src.relative_to(stage)
                safe_rel_dir = sanitize_relative_dir(rel.parent)
                safe_stem = sanitize_path_component(src.stem, fallback="track")
                dst = move_file_unique_atomic(src, dest / safe_rel_dir, safe_stem, src.suffix)
                ensure_media_permissions(dst)
                if is_valid_audio_file(dst):
                    r_dst = dst.resolve()
                    final_audio_paths.append(r_dst)
                    if created_files_out is not None:
                        created_files_out.append(r_dst)
            if not final_audio_paths:
                if saw_probe_missing:
                    return False, "ffprobe binary is required for mandatory audio stream verification"
                return False, ("Downloaded files failed audio stream verification" if bad_cnt > 0 else "No audio files were downloaded")
            if bad_cnt > 0:
                return True, f"partial:{len(final_audio_paths)}/{len(final_audio_paths) + bad_cnt}"
            return True, "ok"
        except OSError as exc:
            return False, str(exc)
        finally:
            if stage is not None:
                shutil.rmtree(stage, ignore_errors=True)


# --- Legacy PTY Auth (kept for backwards compatibility) ---

def _snapshot_gamdl_pty(st: dict | None) -> dict:
    if not st:
        return {"active": False, "done": True, "ok": False, "output": ""}
    return {
        "active": not bool(st.get("done")),
        "done": bool(st.get("done")),
        "ok": bool(st.get("ok")),
        "output": str(st.get("output") or "")[-3000:],
    }


def start_pty_auth(username: str) -> dict:
    global _GAMDL_PTY_GEN
    username = _require_uid(username)
    now = time.monotonic()
    with _GAMDL_LOCK:
        cur = _GAMDL_PTY.get(username)
        if cur and not cur.get("done"):
            return _snapshot_gamdl_pty(cur)
        if (now - _GAMDL_PTY_LAST.get(username, 0.0)) < 2.0:
            return {"active": False, "done": True, "ok": False, "output": "Please wait before retrying Apple Music PTY auth."}
        active_cnt = sum(1 for s in _GAMDL_PTY.values() if not s.get("done"))
        if active_cnt >= _GAMDL_PTY_MAX:
            return {"active": False, "done": True, "ok": False, "output": "Too many active Apple Music PTY auth sessions."}
        _GAMDL_PTY_GEN += 1
        gen = _GAMDL_PTY_GEN
        _GAMDL_PTY_LAST[username] = now
        state = {
            "_gen": gen, "status": "starting", "proc": None, "fd": -1,
            "fd_lock": threading.Lock(), "fd_closed": True, "output": "", "done": False, "ok": False,
            "_cancelled": threading.Event(),
        }
        _GAMDL_PTY[username] = state

    try:
        tmp_dir = _make_ram_tempdir("dd_gamdl_auth_")
    except Exception as exc:
        with _GAMDL_LOCK:
            if _GAMDL_PTY.get(username) is state and state["_gen"] == gen:
                state["status"] = "done"
                state["done"] = True
                state["output"] = f"Failed to prepare ephemeral directory: {exc}"
            return _snapshot_gamdl_pty(_GAMDL_PTY.get(username))
    ap_tmp = tmp_dir / "apple-auth.json"
    enc_p = _enc_auth_path(username)
    if enc_p.is_file() and enc_p.stat().st_size > 10:
        with _gamdl_auth_lock(username):
            existing = read_encrypted_bytes_v3(enc_p, user_id=username)
        if existing:
            fd = os.open(str(ap_tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as fh:
                fh.write(existing)

    master_fd = -1
    slave_fd = -1
    try:
        master_fd, slave_fd = pty.openpty()
        proc = subprocess.Popen(
            [_gamdl_bin(), "auth", "--apple-auth-path", str(ap_tmp), "--sign-in-again"],
            stdin=slave_fd,
            stdout=slave_fd,
            stderr=slave_fd,
            env=build_sanitized_subprocess_env({"HOME": str(tmp_dir), "XDG_CONFIG_HOME": str(tmp_dir)}),
            close_fds=True,
            start_new_session=True,
        )
    except OSError as exc:
        if master_fd >= 0:
            with contextlib.suppress(OSError):
                os.close(master_fd)
        if slave_fd >= 0:
            with contextlib.suppress(OSError):
                os.close(slave_fd)
        shutil.rmtree(tmp_dir, ignore_errors=True)
        with _GAMDL_LOCK:
            if _GAMDL_PTY.get(username) is state and state["_gen"] == gen:
                state["status"] = "done"
                state["done"] = True
                state["output"] = f"Failed to start auth process: {exc}"
            return _snapshot_gamdl_pty(_GAMDL_PTY.get(username))
    os.close(slave_fd)

    with _GAMDL_LOCK:
        state["proc"] = proc
        state["fd"] = master_fd
        state["fd_closed"] = False
        state["status"] = "active"

    def reader() -> None:
        deadline = time.monotonic() + 600
        try:
            while True:
                if time.monotonic() >= deadline:
                    with contextlib.suppress(OSError):
                        os.killpg(proc.pid, signal.SIGKILL)
                    with _GAMDL_LOCK:
                        state["output"] = append_bounded_pty_output(state["output"], "\n[AUTH TIMEOUT]\n")
                    break
                r, _, _ = select.select([master_fd], [], [], 0.5)
                if r:
                    try:
                        chunk = os.read(master_fd, 4096).decode("utf-8", errors="replace")
                    except OSError:
                        break
                    if not chunk:
                        break
                    with _GAMDL_LOCK:
                        state["output"] = append_bounded_pty_output(state["output"], chunk)
                if proc.poll() is not None:
                    break
        finally:
            if proc.poll() is None:
                with contextlib.suppress(OSError):
                    os.killpg(proc.pid, signal.SIGTERM)
                with contextlib.suppress(Exception):
                    proc.wait(timeout=3)
                if proc.poll() is None:
                    with contextlib.suppress(OSError):
                        os.killpg(proc.pid, signal.SIGKILL)
                    with contextlib.suppress(Exception):
                        proc.wait(timeout=3)
            with state["fd_lock"]:
                if not state["fd_closed"]:
                    state["fd_closed"] = True
                    with contextlib.suppress(OSError):
                        os.close(master_fd)
            with _GAMDL_LOCK:
                is_current = (_GAMDL_PTY.get(username) is state and state["_gen"] == gen)
                if is_current:
                    state["status"] = "finishing"
            if is_current and not state["_cancelled"].is_set() and proc.returncode == 0 and ap_tmp.is_file() and ap_tmp.stat().st_size > 10:
                new_bytes = ap_tmp.read_bytes()
                with _gamdl_auth_lock(username):
                    write_encrypted_bytes_v3(enc_p, new_bytes, user_id=username)
                ok_val = True
            else:
                ok_val = False
            with _GAMDL_LOCK:
                state["ok"] = ok_val
                state["status"] = "done"
                state["done"] = True
            shutil.rmtree(tmp_dir, ignore_errors=True)

    threading.Thread(target=reader, daemon=True).start()
    time.sleep(0.8)
    return get_pty_status(username)


def send_pty_input(username: str, text: str) -> dict:
    username = resolve_user_id(username) or username
    with _GAMDL_LOCK:
        st = _GAMDL_PTY.get(username)
    if not st or st["done"]:
        return get_pty_status(username)
    with st["fd_lock"]:
        if st.get("fd_closed") or st.get("done"):
            return get_pty_status(username)
        with contextlib.suppress(OSError):
            os.write(st["fd"], (text + "\n").encode("utf-8"))
    time.sleep(1.0)
    return get_pty_status(username)


def cancel_pty_auth(username: str) -> dict:
    username = resolve_user_id(username) or username
    proc = None
    with _GAMDL_LOCK:
        st = _GAMDL_PTY.get(username)
        if st and not st.get("done"):
            ev = st.get("_cancelled")
            if ev is not None:
                ev.set()
            proc = st.get("proc")
            st["status"] = "cancelled"
    if proc is not None and proc.poll() is None:
        with contextlib.suppress(OSError):
            os.killpg(proc.pid, signal.SIGTERM)
    return get_pty_status(username)


def get_pty_status(username: str) -> dict:
    username = resolve_user_id(username) or username
    with _GAMDL_LOCK:
        return _snapshot_gamdl_pty(_GAMDL_PTY.get(username))
