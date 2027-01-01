#!/usr/bin/env python3
import contextlib
import ipaddress
import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

import importlib.util
import inspect
import random
from discovery_modules.config import SCRIPT_DIR, env_float, env_int, env_str
from discovery_modules.db import db_tx, get_conn, resolve_user_id
from discovery_modules.logger import log_msg
from discovery_modules.providers.base import (
    AUDIO_EXTS,
    BaseProvider,
    DownloadResult,
    TrackQuery,
    build_sanitized_media_env,
    build_sanitized_subprocess_env,
    ensure_media_permissions,
    format_artists,
    is_valid_audio_file,
    move_file_unique_atomic,
    redact_secrets,
    resolve_album_artist,
    run_cancellable_media_cmd,
    run_streaming_command,
    sanitize_path_component,
    sleep_interruptible,
    verify_audio_file,
)
from discovery_modules.security import get_user_state_dir_by_id, read_encrypted_bytes_v3, write_encrypted_bytes_v3

_YM_AUTH_FLOWS: dict[str, dict] = {}
_YM_FLOW_GEN = 0
_YM_MAX_ACTIVE_FLOWS = 32
_YM_AUTH_TIMEOUT_SEC = 600.0
_YM_COOLDOWN_SEC = 2.0
_YM_LAST_START: dict[str, float] = {}
_YM_LOCK = threading.Lock()


def _resolve_yamdl_bin() -> str:
    cfg = env_str("YAMDL_BIN", "")
    if cfg and Path(cfg).is_file():
        return cfg
    for cand in (
        str(SCRIPT_DIR / "plugins" / "yamdl" / "yamdl"),
        "/usr/local/bin/yamdl",
    ):
        if Path(cand).is_file():
            return cand
    found = shutil.which("yamdl")
    return found or (cfg or str(SCRIPT_DIR / "plugins" / "yamdl" / "yamdl"))


def _require_uid(identifier: str) -> str:
    uid = resolve_user_id(identifier)
    if not uid:
        raise ValueError(f"Unknown user identity: {identifier!r}")
    return uid


def _token_file(identifier: str) -> Path:
    return get_user_state_dir_by_id(_require_uid(identifier)) / "yamdl_token.enc"


def get_user_token(identifier: str) -> str:
    uid = resolve_user_id(identifier)
    if not uid:
        return ""
    tf = get_user_state_dir_by_id(uid) / "yamdl_token.enc"
    if not tf.is_file():
        return ""
    return read_encrypted_bytes_v3(tf, user_id=uid).decode("utf-8", errors="replace").strip()


def save_user_token(identifier: str, token: str) -> None:
    uid = _require_uid(identifier)
    tf = get_user_state_dir_by_id(uid) / "yamdl_token.enc"
    write_encrypted_bytes_v3(tf, token.strip().encode("utf-8"), user_id=uid)


def _proxy_file(identifier: str) -> Path:
    return get_user_state_dir_by_id(_require_uid(identifier)) / "yamdl_proxy.enc"


def is_private_proxy_allowed() -> bool:
    """Returns True only if admin explicitly allowed private/loopback proxies (default False)."""
    from discovery_modules.db import get_setting
    raw = get_setting("yamdl_allow_private_proxy", "").strip()
    if raw in ("0", "1"):
        return raw == "1"
    return env_str("YAMDL_ALLOW_PRIVATE_PROXY", "0").strip().lower() in ("1", "true", "yes", "on")


def set_private_proxy_allowed(enabled: bool) -> bool:
    from discovery_modules.db import set_setting
    val = "1" if enabled else "0"
    set_setting("yamdl_allow_private_proxy", val)
    return bool(enabled)


_CGNAT_NET = ipaddress.ip_network("100.64.0.0/10")


def _is_non_public_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        ip_obj = ip_obj.ipv4_mapped
    if isinstance(ip_obj, ipaddress.IPv4Address) and ip_obj in _CGNAT_NET:
        return True
    return bool(
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def _check_proxy_host_ssrf(host: str, *, allow_private: bool) -> tuple[bool, str]:
    h = (host or "").strip().lower().strip("[]")
    if not h:
        return False, "Proxy URL must include a valid host."
    if allow_private:
        return True, ""
    if h in ("localhost", "localhost.localdomain") or h.endswith(".localhost"):
        return False, "Loopback/local proxy hosts are forbidden by administrator policy."
    try:
        ip_lit = ipaddress.ip_address(h)
        if _is_non_public_ip(ip_lit):
            return False, "Private, loopback, or link-local proxy IP addresses are forbidden by administrator policy."
        return True, ""
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(h, None, type=socket.SOCK_STREAM)
    except OSError:
        return False, "Could not resolve proxy hostname (DNS check failed)."
    for info in infos:
        addr_s = info[4][0]
        try:
            ip_obj = ipaddress.ip_address(addr_s.split("%", 1)[0])
        except ValueError:
            continue
        if _is_non_public_ip(ip_obj):
            return False, "Proxy hostname resolves to a private/loopback/link-local IP (forbidden by administrator policy)."
    return True, ""


def validate_proxy_url(raw_proxy: str, *, allow_private: bool | None = None) -> tuple[bool, str]:
    val = (raw_proxy or "").strip()
    if not val:
        return True, ""
    if len(val) > 512 or any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in val):
        return False, "Proxy URL must not contain spaces or control characters."
    sp = urlsplit(val)
    scheme = (sp.scheme or "").lower()
    if scheme not in ("http", "https", "socks5", "socks5h"):
        return False, "Proxy scheme must be http://, https://, socks5://, or socks5h://."
    if not sp.hostname:
        return False, "Proxy URL must include a valid host."
    try:
        port = sp.port
    except ValueError:
        return False, "Proxy URL port is invalid."
    if port is not None and not (1 <= port <= 65535):
        return False, "Proxy URL port must be 1..65535."
    eff_allow_priv = is_private_proxy_allowed() if allow_private is None else bool(allow_private)
    ok_host, host_err = _check_proxy_host_ssrf(sp.hostname, allow_private=eff_allow_priv)
    if not ok_host:
        return False, host_err
    return True, ""


def mask_proxy_url(raw_proxy: str) -> str:
    val = (raw_proxy or "").strip()
    if not val:
        return ""
    sp = urlsplit(val)
    if not sp.scheme or not sp.hostname:
        return "<configured>"
    host = f"[{sp.hostname}]" if ":" in sp.hostname else sp.hostname
    try:
        port_part = f":{sp.port}" if sp.port else ""
    except ValueError:
        port_part = ""
    auth_part = "***:***@" if (sp.username is not None or sp.password is not None) else ""
    return f"{sp.scheme}://{auth_part}{host}{port_part}"


def get_user_proxy(identifier: str) -> str:
    uid = resolve_user_id(identifier)
    if uid:
        pf = get_user_state_dir_by_id(uid) / "yamdl_proxy.enc"
        if pf.is_file():
            val = read_encrypted_bytes_v3(pf, user_id=uid).decode("utf-8", errors="replace").strip()
            if val:
                ok_p, p_err = validate_proxy_url(val)
                if ok_p:
                    return val
                log_msg(f"[yamdl] Ignoring user proxy blocked by policy ({mask_proxy_url(val)}): {p_err}", level="WARN", user=uid)
    return env_str("YAMDL_PROXY", "").strip()


def has_personal_proxy(identifier: str) -> bool:
    uid = resolve_user_id(identifier)
    if not uid:
        return False
    pf = get_user_state_dir_by_id(uid) / "yamdl_proxy.enc"
    return pf.is_file() and pf.stat().st_size > 10


def is_personal_proxy_blocked_by_policy(identifier: str) -> bool:
    uid = resolve_user_id(identifier)
    if not uid:
        return False
    pf = get_user_state_dir_by_id(uid) / "yamdl_proxy.enc"
    if not pf.is_file():
        return False
    val = read_encrypted_bytes_v3(pf, user_id=uid).decode("utf-8", errors="replace").strip()
    if not val:
        return False
    ok_p, _ = validate_proxy_url(val)
    return not ok_p


def save_user_proxy(identifier: str, raw_proxy: str) -> tuple[bool, str]:
    val = (raw_proxy or "").strip()
    ok, err = validate_proxy_url(val)
    if not ok:
        return False, err
    uid = _require_uid(identifier)
    pf = get_user_state_dir_by_id(uid) / "yamdl_proxy.enc"
    if not val:
        with contextlib.suppress(OSError):
            pf.unlink(missing_ok=True)
        return True, ""
    write_encrypted_bytes_v3(pf, val.encode("utf-8"), user_id=uid)
    return True, mask_proxy_url(val)


def get_user_lossy_policy(identifier: str) -> str:
    if not identifier:
        return "auto"
    conn = get_conn()
    try:
        uid = resolve_user_id(identifier, conn=conn)
        if not uid:
            return "auto"
        row = conn.execute("SELECT yamdl_lossy_policy FROM users WHERE user_id=?", (uid,)).fetchone()
        val = str(row["yamdl_lossy_policy"] or "auto").strip().lower() if row else "auto"
        return val if val in ("auto", "yes", "no") else "auto"
    except Exception:
        return "auto"
    finally:
        conn.close()


def set_user_lossy_policy(identifier: str, policy: str) -> str:
    val = (policy or "auto").strip().lower()
    if val not in ("auto", "yes", "no"):
        raise ValueError("yamdl lossy policy must be 'auto', 'yes', or 'no'")
    with db_tx() as conn:
        uid = resolve_user_id(identifier, conn=conn)
        if not uid:
            raise ValueError("Unknown user")
        conn.execute("UPDATE users SET yamdl_lossy_policy=? WHERE user_id=?", (val, uid))
    return val


_YM_CLIENT_LOCK = threading.Lock()
_YM_CLIENT_CACHE: dict[tuple[str, str, str], tuple[float, object]] = {}
_YM_CLIENT_TTL_SEC = 300.0
_YM_CLIENT_MAX = 64


def create_ym_client(token: str, username: str = ""):
    import hashlib
    from yandex_music import Client
    proxy = get_user_proxy(username) if username else env_str("YAMDL_PROXY", "").strip()
    tok_hash = hashlib.sha256((token or "").encode("utf-8", errors="ignore")).hexdigest()[:16]
    norm_user = (resolve_user_id(username) or username) if username else ""
    ckey = (norm_user, tok_hash, proxy)
    now_m = time.monotonic()
    with _YM_CLIENT_LOCK:
        cached = _YM_CLIENT_CACHE.get(ckey)
        if cached is not None and now_m < cached[0]:
            return cached[1]
    if proxy:
        try:
            from yandex_music.utils.request import Request as YMRequest
            req = YMRequest(proxy_url=proxy)
            client = Client(token, request=req).init()
        except Exception as exc:
            with _YM_CLIENT_LOCK:
                _YM_CLIENT_CACHE.pop(ckey, None)
            log_msg(f"[yamdl] Failed to initialize yandex-music proxy ({mask_proxy_url(proxy)}): {redact_secrets(str(exc), [token, proxy])}", level="WARN", user=username)
            raise RuntimeError("Failed to initialize Yandex Music client with configured proxy")
    else:
        client = Client(token).init()
    with _YM_CLIENT_LOCK:
        if len(_YM_CLIENT_CACHE) >= _YM_CLIENT_MAX:
            expired = [k for k, v in _YM_CLIENT_CACHE.items() if now_m >= v[0]]
            for k in expired:
                _YM_CLIENT_CACHE.pop(k, None)
            if len(_YM_CLIENT_CACHE) >= _YM_CLIENT_MAX:
                _YM_CLIENT_CACHE.clear()
        _YM_CLIENT_CACHE[ckey] = (time.monotonic() + _YM_CLIENT_TTL_SEC, client)
    return client


def _public_ym_flow_state(st: dict | None) -> dict:
    if not st:
        return {"active": False, "done": True, "ok": False, "verification_url": "", "user_code": "", "error": ""}
    return {
        "active": bool(st.get("active")),
        "done": bool(st.get("done")),
        "ok": bool(st.get("ok")),
        "verification_url": str(st.get("verification_url") or ""),
        "user_code": str(st.get("user_code") or ""),
        "error": str(st.get("error") or ""),
    }


def start_device_auth(username: str) -> dict:
    global _YM_FLOW_GEN
    from yandex_music import Client
    username = _require_uid(username)

    now = time.monotonic()
    with _YM_LOCK:
        existing = _YM_AUTH_FLOWS.get(username)
        if existing and existing.get("active") and not existing.get("done"):
            if (now - float(existing.get("_started_at", now))) < _YM_AUTH_TIMEOUT_SEC:
                return _public_ym_flow_state(existing)
            existing["_cancelled"] = True
            existing["active"] = False
            existing["done"] = True
            existing["error"] = "Auth flow timed out"
        if (now - _YM_LAST_START.get(username, 0.0)) < _YM_COOLDOWN_SEC:
            return {
                "active": False,
                "done": True,
                "ok": False,
                "verification_url": "",
                "user_code": "",
                "error": "Please wait before starting Yandex OAuth again.",
            }
        active_count = sum(1 for v in _YM_AUTH_FLOWS.values() if v.get("active") and not v.get("done"))
        if active_count >= _YM_MAX_ACTIVE_FLOWS:
            return {
                "active": False,
                "done": True,
                "ok": False,
                "verification_url": "",
                "user_code": "",
                "error": "Too many active Yandex OAuth flows. Please retry shortly.",
            }
        _YM_FLOW_GEN += 1
        gen = _YM_FLOW_GEN
        _YM_LAST_START[username] = now
        state = {
            "active": True,
            "done": False,
            "ok": False,
            "status": "active",
            "verification_url": "",
            "user_code": "",
            "error": "",
            "_gen": gen,
            "_started_at": now,
            "_cancelled": False,
        }
        _YM_AUTH_FLOWS[username] = state

    def on_code(code) -> None:
        with _YM_LOCK:
            cur = _YM_AUTH_FLOWS.get(username)
            if cur is not state or state.get("_cancelled"):
                return
            state["verification_url"] = getattr(code, "verification_url", "") or ""
            state["user_code"] = getattr(code, "user_code", "") or ""

    proxy = get_user_proxy(username)

    def worker() -> None:
        try:
            if proxy:
                from yandex_music.utils.request import Request as YMRequest
                client = Client(request=YMRequest(proxy_url=proxy))
            else:
                client = Client()
            token_obj = client.device_auth(on_code=on_code)
            access_token = getattr(token_obj, "access_token", "") or ""
            should_save = False
            with _YM_LOCK:
                cur = _YM_AUTH_FLOWS.get(username)
                stale = (cur is not state) or (cur.get("_gen") != gen) or bool(state.get("_cancelled"))
                timed_out = (time.monotonic() - float(state.get("_started_at", now))) >= _YM_AUTH_TIMEOUT_SEC
                if stale or timed_out:
                    if timed_out and not stale:
                        state["error"] = "Auth flow timed out"
                    return
                state["status"] = "finishing"
                if access_token:
                    should_save = True
                else:
                    state["error"] = "Empty access_token"
            if should_save:
                save_user_token(username, access_token)
                with _YM_LOCK:
                    if _YM_AUTH_FLOWS.get(username) is state and state.get("_gen") == gen and not state.get("_cancelled"):
                        state["ok"] = True
        except Exception as exc:
            with _YM_LOCK:
                if _YM_AUTH_FLOWS.get(username) is state and not state.get("_cancelled"):
                    state["error"] = redact_secrets(str(exc))
        finally:
            with _YM_LOCK:
                state["active"] = False
                state["done"] = True

    threading.Thread(target=worker, daemon=True, name=f"yamdl-auth-{gen}").start()
    for _ in range(20):
        with _YM_LOCK:
            if state["user_code"] or state["done"]:
                break
        time.sleep(0.25)
    with _YM_LOCK:
        return _public_ym_flow_state(state)


def cancel_device_auth(username: str) -> dict:
    username = resolve_user_id(username) or username
    with _YM_LOCK:
        st = _YM_AUTH_FLOWS.get(username)
        if st and not st.get("done"):
            st["_cancelled"] = True
            st["active"] = False
            st["done"] = True
            st["error"] = "Cancelled"
        return _public_ym_flow_state(st)


def get_device_auth_status(username: str) -> dict:
    username = resolve_user_id(username) or username
    with _YM_LOCK:
        return _public_ym_flow_state(_YM_AUTH_FLOWS.get(username))


def _clean_part(val: str, fallback: str = "Unknown") -> str:
    return sanitize_path_component(val, fallback=fallback)


def _probe_tags(fp: Path, cancel_event: threading.Event | None = None) -> dict:
    try:
        rc, out_txt, cancelled = run_cancellable_media_cmd(
            ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", str(fp)],
            timeout=10,
            cancel_event=cancel_event,
            max_output_bytes=65536,
        )
        if not cancelled and rc == 0 and out_txt.strip():
            doc = json.loads(out_txt)
            merged: dict[str, str] = {}
            for s in (doc.get("streams") or []):
                for k, v in ((s.get("tags") or {}).items()):
                    if v and str(v).strip():
                        merged.setdefault(k.lower(), str(v).strip())
            for k, v in (((doc.get("format") or {}).get("tags") or {}).items()):
                if v and str(v).strip():
                    merged[k.lower()] = str(v).strip()
            return merged
    except Exception:
        pass
    return {}


def _reserve_unique_destination(dst_dir: Path, base_stem: str, suffix: str) -> Path:
    """
    Atomically reserves a non-existing target file path using O_CREAT | O_EXCL
    so concurrent or same-second files with identical tags never overwrite each other.
    """
    dst_dir.mkdir(parents=True, exist_ok=True)
    candidates = [dst_dir / f"{base_stem}{suffix}"]
    for idx in range(1, 10000):
        candidates.append(dst_dir / f"{base_stem}_{idx}{suffix}")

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


def _organize_yamdl_stage(
    stage_dir: Path,
    outdir: Path,
    target_mode: str,
    folder_name: str = "",
    *,
    cancel_event: threading.Event | None = None,
    username: str = "",
    rejected_out: list[str] | None = None,
    moved_out: list[Path] | None = None,
) -> list[Path]:
    for junk in stage_dir.rglob("dl_logs.txt"):
        with contextlib.suppress(OSError):
            junk.unlink()

    files = [p for p in sorted(stage_dir.rglob("*")) if is_valid_audio_file(p)]
    moved: list[Path] = []
    custom_dir = _clean_part(folder_name, "") if folder_name.strip() else ""

    entries: list[tuple[Path, dict]] = []
    for src in files:
        if cancel_event is not None and cancel_event.is_set():
            break
        ok_v, v_info = verify_audio_file(src, cancel_event=cancel_event)
        if v_info == "cancelled":
            break
        if not ok_v:
            if rejected_out is not None:
                rejected_out.append(f"{v_info}:{src.name}")
            log_msg(f"[yamdl] Rejected invalid/corrupt audio '{src.name}' ({v_info})", level="WARN", user=username)
            continue
        entries.append((src, _probe_tags(src, cancel_event=cancel_event)))
    album_track_artists: dict[str, list[str]] = {}
    for _, tags in entries:
        alb_key = _clean_part(tags.get("album") or "", "Unknown Album").casefold()
        t_art = tags.get("artists") or tags.get("artist") or ""
        if t_art:
            album_track_artists.setdefault(alb_key, []).append(t_art)

    for src, tags in entries:
        album = _clean_part(tags.get("album") or "", "Unknown Album")
        raw_aa = tags.get("album_artists") or tags.get("album_artist") or tags.get("albumartist") or ""
        raw_ta = tags.get("artists") or tags.get("artist") or ""
        folder_artist = resolve_album_artist(raw_aa, album_track_artists.get(album.casefold(), []), default="Unknown Artist")
        track_artist = format_artists(raw_ta or raw_aa, fallback="Unknown Artist")
        title = _clean_part(tags.get("title") or src.stem, src.stem)
        trk_raw = (tags.get("track") or "").split("/")[0].strip()
        trk_prefix = f"{int(trk_raw):02d} " if trk_raw.isdigit() else ""

        if custom_dir:
            dst_dir = outdir / custom_dir
            base_stem = _clean_part(f"{trk_prefix}{track_artist} - {title}", src.stem)
        elif target_mode in ("various", "single"):
            dst_dir = outdir
            base_stem = _clean_part(f"{track_artist} - {title}", src.stem)
        elif target_mode in ("various_albums", "zip", "album"):
            dst_dir = outdir / _clean_part(f"{folder_artist} - {album}", album)
            base_stem = _clean_part(f"{trk_prefix}{title}", src.stem)
        else:
            dst_dir = outdir / folder_artist / _clean_part(f"{folder_artist} - {album}", album)
            base_stem = _clean_part(f"{trk_prefix}{title}", src.stem)

        dst = move_file_unique_atomic(src, dst_dir, base_stem, src.suffix)
        ensure_media_permissions(dst)
        if is_valid_audio_file(dst):
            r_dst = dst.resolve()
            moved.append(r_dst)
            if moved_out is not None:
                moved_out.append(r_dst)
    return moved


class YamdlProvider(BaseProvider):
    name = "yamdl"
    display_name = "Yandex Music (yamdl)"
    repo_url = "https://github.com/Stmol/yandex-music-downloader"
    auth_help = "OAuth Device Flow via yandex-music-api (MarshalX/yandex-music-api). Token is encrypted per user."

    def _has_cli_binary(self) -> bool:
        bin_path = _resolve_yamdl_bin()
        return Path(bin_path).is_file() or shutil.which("yamdl") is not None

    def is_available(self) -> bool:
        backend = env_str("YAMDL_BACKEND", "auto").strip().lower()
        if backend in ("auto", "native") and self._load_native_plugin() is not None:
            return True
        if backend == "native":
            return False
        return self._has_cli_binary()

    def get_auth_status(self, username: str) -> dict:
        tok = get_user_token(username)
        return {"authenticated": bool(tok), "expired": False, "detail": "OAuth token encrypted" if tok else "Not linked"}

    def search(
        self,
        query: str,
        username: str,
        *,
        search_type: str = "track",
        limit: int = 20,
    ) -> list[dict]:
        q = (query or "").strip()
        if not q:
            return []
        token = get_user_token(username)
        if not token:
            raise PermissionError("Yandex Music authentication required")
        stype = "album" if search_type == "album" else "track"
        lim = max(1, min(int(limit), 50))
        proxy = get_user_proxy(username)
        try:
            client = create_ym_client(token, username)
            res = client.search(q, type_=stype)
        except Exception as exc:
            secrets_to_mask = [token, proxy] if proxy else [token]
            raise RuntimeError(f"Yandex Music search error: {redact_secrets(str(exc), secrets_to_mask)}")
        if not res:
            return []
        results: list[dict] = []
        if stype == "album":
            items = (res.albums.results if (res.albums and res.albums.results) else [])
            for alb in items[:lim]:
                alb_id = getattr(alb, "id", None)
                if not alb_id:
                    continue
                artists = ", ".join(str(a.name).strip() for a in (getattr(alb, "artists", None) or []) if getattr(a, "name", None))
                yr = str(getattr(alb, "year", "") or "")
                results.append({
                    "provider": self.name,
                    "kind": "album",
                    "artist": artists,
                    "album": str(getattr(alb, "title", "") or "").strip(),
                    "title": "",
                    "year": yr if yr.isdigit() and len(yr) == 4 else "",
                    "url": f"https://music.yandex.ru/album/{alb_id}",
                })
        else:
            items = (res.tracks.results if (res.tracks and res.tracks.results) else [])
            for trk in items[:lim]:
                trk_id = getattr(trk, "id", None)
                if not trk_id:
                    continue
                artists = ", ".join(str(a.name).strip() for a in (getattr(trk, "artists", None) or []) if getattr(a, "name", None))
                albs = getattr(trk, "albums", None) or []
                alb0 = albs[0] if albs else None
                alb_title = str(getattr(alb0, "title", "") or "").strip() if alb0 else ""
                alb_id = getattr(alb0, "id", None) if alb0 else None
                yr = str(getattr(alb0, "year", "") or "") if alb0 else ""
                url = f"https://music.yandex.ru/album/{alb_id}/track/{trk_id}" if alb_id else f"https://music.yandex.ru/track/{trk_id}"
                results.append({
                    "provider": self.name,
                    "kind": "track",
                    "artist": artists,
                    "album": alb_title,
                    "title": str(getattr(trk, "title", "") or "").strip(),
                    "year": yr if yr.isdigit() and len(yr) == 4 else "",
                    "url": url,
                })
        return results

    def _find_track_url(self, artist: str, title: str, token: str, username: str = "") -> str | None:
        from discovery_modules.providers.yadal import normalize

        client = create_ym_client(token, username)
        res = client.search(f"{artist} {title}", type_="track")
        if not res or not res.tracks or not res.tracks.results:
            return None
        ta, tt = normalize(artist), normalize(title)
        exact_match = None
        partial_match = None
        for trk in res.tracks.results[:10]:
            it = normalize(trk.title or "")
            ia = " ".join(normalize(a.name or "") for a in (trk.artists or []))
            if tt and it == tt and ta and ta in ia:
                exact_match = trk
                break
            if partial_match is None and tt and tt in it and ta and ta in ia:
                partial_match = trk
        chosen = exact_match or partial_match
        if not chosen:
            return None
        if chosen.albums:
            return f"https://music.yandex.ru/album/{chosen.albums[0].id}/track/{chosen.id}"
        return f"https://music.yandex.ru/track/{chosen.id}"

    def download_track(self, query: TrackQuery, outdir: Path, username: str, *, dry_run: bool = False) -> DownloadResult:
        token = get_user_token(username)
        if not token:
            return DownloadResult(ok=False, failed=True, provider=self.name, error="No Yandex token")
        proxy = get_user_proxy(username)
        try:
            url = self._find_track_url(query.artist, query.title, token, username=username)
        except Exception as exc:
            secrets_to_mask = [token, proxy] if proxy else [token]
            return DownloadResult(ok=False, failed=True, provider=self.name, error=f"YM search error: {redact_secrets(str(exc), secrets_to_mask)}")
        if not url:
            return DownloadResult(ok=False, not_found=True, provider=self.name, reason="not_in_catalog")

        outdir.mkdir(parents=True, exist_ok=True)
        backend = env_str("YAMDL_BACKEND", "auto").strip().lower()
        policy = get_user_lossy_policy(username)
        # Automated playlist mode never pauses to prompt: 'auto' and 'yes' download best available, 'no' requires lossless.
        allow_lossy = (policy in ("auto", "yes"))
        skip_non_lossless = (policy == "no")
        fmt = env_str("YAMDL_FORMAT", "flac")

        if dry_run:
            log_msg(f"[DRY-RUN] yamdl ({backend}/{policy}): {query.artist} - {query.title} ({url}) -> {outdir}", user=username)
            return DownloadResult(ok=False, provider=self.name)

        if backend in ("auto", "native"):
            plugin = self._load_native_plugin()
            if plugin is not None:
                stage = Path(tempfile.mkdtemp(prefix=".yn_track_", dir=str(outdir)))
                try:
                    plugin_kwargs = {
                        "url": url,
                        "outdir": stage,
                        "token": token,
                        "fmt": fmt,
                        "proxy": proxy,
                        "target_mode": "various",
                        "folder_name": "",
                        "track_timeout": env_int("YAMDL_TRACK_TIMEOUT_SEC", 120),
                        "delay_min": 0.0,
                        "delay_max": 0.0,
                        "batch_size": 0,
                        "batch_pause_min": 0.0,
                        "batch_pause_max": 0.0,
                        "log_fn": lambda m, lvl="INFO": log_msg(redact_secrets(str(m), [token, proxy] if proxy else [token]), level=lvl, user=username),
                    }
                    sig_params = inspect.signature(plugin.download_url).parameters
                    if "allow_lossy" in sig_params:
                        plugin_kwargs["allow_lossy"] = allow_lossy
                    if "skip_non_lossless" in sig_params:
                        plugin_kwargs["skip_non_lossless"] = skip_non_lossless
                    ok_n, detail_n, files_n = plugin.download_url(**plugin_kwargs)
                    if ok_n and files_n:
                        moved_n: list[Path] = []
                        for f_str in files_n:
                            src_p = Path(f_str)
                            if is_valid_audio_file(src_p):
                                dst_p = move_file_unique_atomic(src_p, outdir, _clean_part(src_p.stem, "track"), src_p.suffix)
                                ensure_media_permissions(dst_p)
                                moved_n.append(dst_p)
                        if moved_n:
                            return DownloadResult(ok=True, provider=self.name, downloaded_files=moved_n)
                    if str(detail_n).startswith("lossless_unavailable") and policy == "no":
                        return DownloadResult(
                            ok=False, not_found=False, failed=False,
                            provider=self.name, error="lossless_unavailable", reason="policy_rejected",
                        )
                    if "auth_error" in str(detail_n):
                        return DownloadResult(
                            ok=False, failed=True, provider=self.name,
                            error=str(detail_n)[:160], reason="auth_error",
                        )
                    if backend == "native":
                        return DownloadResult(ok=False, failed=True, provider=self.name, error=str(detail_n)[:160])
                    log_msg(f"[yamdl_native] track download failed ({detail_n}); falling back to yamdl CLI", level="WARN", user=username)
                except Exception as exc:
                    safe_exc = redact_secrets(str(exc), [token, proxy] if proxy else [token])
                    if backend == "native":
                        return DownloadResult(ok=False, failed=True, provider=self.name, error=f"yamdl_native error: {safe_exc[:140]}")
                    log_msg(f"[yamdl_native] track exception ({safe_exc}); falling back to yamdl CLI", level="WARN", user=username)
                finally:
                    shutil.rmtree(stage, ignore_errors=True)
            elif backend == "native":
                return DownloadResult(ok=False, failed=True, provider=self.name, error="yamdl_native plugin is not installed or incompatible")

        if not self._has_cli_binary():
            return DownloadResult(ok=False, failed=True, provider=self.name, error="yamdl CLI binary not installed")

        bin_path = _resolve_yamdl_bin()
        base_fmt = env_str("YAMDL_FORMAT", "flac").strip().lower()
        cli_formats = ["mp3"] if base_fmt == "mp3" else (["flac", "mp3"] if allow_lossy else [base_fmt])
        dl_env = build_sanitized_subprocess_env({"YAMDL_PROXY": proxy} if proxy else None)
        last_err = "No audio file produced"

        for try_fmt in cli_formats:
            stage = Path(tempfile.mkdtemp(prefix=".yamdl_stage_", dir=str(outdir)))
            try:
                cmd = [bin_path, "download", "--token", token, "--link", url, "--format", try_fmt, "--output", str(stage)]
                log_msg(f"yamdl ({try_fmt}): {query.artist} - {query.title} ({url}) -> {outdir}", user=username)
                try:
                    rc, _, timed_out = run_streaming_command(
                        cmd,
                        cwd=stage,
                        env=dl_env,
                        timeout=env_int("YADAL_TIMEOUT_SEC", 120),
                        username=username,
                        redact_secrets_list=[token, proxy] if proxy else [token],
                    )
                except OSError as exc:
                    return DownloadResult(ok=False, failed=True, provider=self.name, error=str(exc))

                if timed_out:
                    last_err = "timeout"
                    continue
                if rc != 0:
                    last_err = f"rc={rc}"
                    continue

                rejected_cli: list[str] = []
                moved = _organize_yamdl_stage(stage, outdir, "various", username=username, rejected_out=rejected_cli)
                if moved:
                    return DownloadResult(ok=True, provider=self.name, downloaded_files=moved)
                if any(r.startswith("ffprobe_missing:") for r in rejected_cli):
                    last_err = "ffprobe binary is required for mandatory audio stream verification"
                else:
                    last_err = "Audio stream verification failed" if rejected_cli else "No audio file produced"
            finally:
                shutil.rmtree(stage, ignore_errors=True)

        log_msg(f"[yamdl] No valid audio file appeared for {query.artist} - {query.title} ({last_err})", level="WARN", user=username)
        return DownloadResult(ok=False, failed=True, not_found=False, provider=self.name, error=last_err)

    _NATIVE_PLUGIN_LOCK = threading.Lock()
    _NATIVE_PLUGIN_CACHE: dict = {"sig": None, "mod": None}

    def _load_native_plugin(self):
        plugin_path = Path(env_str("YAMDL_NATIVE_PLUGIN", str(SCRIPT_DIR / "plugins" / "yamdl-native" / "yamdl_native.py")))
        with self._NATIVE_PLUGIN_LOCK:
            if not plugin_path.is_file():
                self._NATIVE_PLUGIN_CACHE["sig"] = None
                self._NATIVE_PLUGIN_CACHE["mod"] = None
                return None
            try:
                st_p = plugin_path.stat()
                sig = (str(plugin_path.resolve()), int(st_p.st_mtime_ns), int(st_p.st_size))
            except OSError:
                return None
            if self._NATIVE_PLUGIN_CACHE["sig"] == sig:
                return self._NATIVE_PLUGIN_CACHE["mod"]
            try:
                spec = importlib.util.spec_from_file_location("dd_yamdl_native_plugin", str(plugin_path))
                if not spec or not spec.loader:
                    return None
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                if int(getattr(mod, "PLUGIN_API_VERSION", 0)) != 1:
                    log_msg(f"[yamdl_native] Incompatible PLUGIN_API_VERSION={getattr(mod, 'PLUGIN_API_VERSION', None)}; falling back to CLI", level="WARN")
                    self._NATIVE_PLUGIN_CACHE["sig"] = sig
                    self._NATIVE_PLUGIN_CACHE["mod"] = None
                    return None
                caps = mod.get_capabilities() if hasattr(mod, "get_capabilities") else {}
                if not isinstance(caps, dict) or not caps.get("ready", False):
                    log_msg(f"[yamdl_native] Plugin not ready ({caps.get('reason', 'unknown')}); falling back to CLI", level="WARN")
                    self._NATIVE_PLUGIN_CACHE["sig"] = sig
                    self._NATIVE_PLUGIN_CACHE["mod"] = None
                    return None
                self._NATIVE_PLUGIN_CACHE["sig"] = sig
                self._NATIVE_PLUGIN_CACHE["mod"] = mod
                return mod
            except Exception as exc:
                log_msg(f"[yamdl_native] Failed to load plugin: {exc}; falling back to CLI", level="WARN")
                return None

    def _resolve_collection_track_urls(self, url: str, token: str, username: str) -> list[str]:
        """Resolves Yandex playlist or album URL into individual track URLs for paced downloading."""
        sp = urlsplit(url)
        parts = [p for p in sp.path.split("/") if p]
        if "track" in parts:
            return []
        try:
            client = create_ym_client(token, username)
            pl = None
            if len(parts) >= 4 and parts[0] == "users" and parts[2] == "playlists" and parts[3].isdigit():
                pl_owner, pl_kind = parts[1], int(parts[3])
                pl = client.users_playlists(pl_kind, pl_owner)
            elif len(parts) >= 2 and parts[0] == "playlists" and hasattr(client, "playlist"):
                pl = client.playlist(parts[1])
            if pl is not None:
                tracks = getattr(pl, "tracks", None) or []
                urls: list[str] = []
                for tshort in tracks:
                    tid = getattr(tshort, "id", None) or getattr(tshort, "track_id", None)
                    tr_obj = getattr(tshort, "track", None)
                    albs = getattr(tr_obj, "albums", None) or []
                    aid = getattr(albs[0], "id", None) if albs else None
                    if tid and ":" in str(tid):
                        tid_s, aid_s = str(tid).split(":", 1)
                        urls.append(f"https://music.yandex.ru/album/{aid_s}/track/{tid_s}")
                    elif tid and aid:
                        urls.append(f"https://music.yandex.ru/album/{aid}/track/{tid}")
                    elif tid:
                        urls.append(f"https://music.yandex.ru/track/{tid}")
                return urls
            if len(parts) >= 2 and parts[0] == "album" and parts[1].isdigit():
                alb_id = int(parts[1])
                alb = client.albums_with_tracks(alb_id)
                urls = []
                for vol in (getattr(alb, "volumes", None) or []):
                    for trk in (vol or []):
                        tid = getattr(trk, "id", None)
                        if tid:
                            urls.append(f"https://music.yandex.ru/album/{alb_id}/track/{tid}")
                return urls
        except Exception as exc:
            proxy = get_user_proxy(username)
            log_msg(f"[yamdl] Could not pre-resolve track list ({redact_secrets(str(exc), [token, proxy] if proxy else [token])}); using direct CLI mode", level="WARN", user=username)
        return []

    def _download_single_url_cli(
        self,
        bin_path: str,
        token: str,
        link: str,
        fmt: str,
        outdir: Path,
        username: str,
        target_mode: str,
        folder_name: str,
        proxy: str,
        track_timeout: int,
        job_id: str,
        cancel_event: threading.Event | None,
    ) -> tuple[bool, list[Path], str]:
        stage = Path(tempfile.mkdtemp(prefix=".yamdl_stage_", dir=str(outdir)))
        try:
            cmd = [
                bin_path, "download",
                "--token", token,
                "--link", link,
                "--format", fmt,
                "--timeout", str(max(15, track_timeout)),
                "--output", str(stage),
            ]
            dl_env = build_sanitized_subprocess_env({"YAMDL_PROXY": proxy} if proxy else None)
            rc, _, timed_out = run_streaming_command(
                cmd,
                cwd=stage,
                env=dl_env,
                timeout=max(30, track_timeout + 30),
                username=username,
                redact_secrets_list=[token, proxy] if proxy else [token],
                job_id=job_id,
                cancel_event=cancel_event,
            )
            if cancel_event is not None and cancel_event.is_set():
                return False, [], "cancelled"
            if timed_out:
                return False, [], "timeout"
            if rc != 0:
                return False, [], f"rc={rc}"
            rejected_s: list[str] = []
            moved_cli: list[Path] = []
            moved = _organize_yamdl_stage(
                stage, outdir, target_mode, folder_name=folder_name,
                cancel_event=cancel_event, username=username, rejected_out=rejected_s,
                moved_out=moved_cli,
            )
            if cancel_event is not None and cancel_event.is_set():
                return False, moved_cli, "cancelled"
            if not moved:
                if any(r.startswith("ffprobe_missing:") for r in rejected_s):
                    return False, [], "ffprobe binary is required for mandatory audio stream verification"
                return False, [], ("invalid_media" if rejected_s else "no_files")
            return True, moved, "ok"
        except OSError as exc:
            return False, [], str(exc)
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
        resume_from_idx: int = 1,
    ) -> tuple[bool, str]:
        token = get_user_token(username)
        if not token:
            return False, "Yandex Music token not configured for this user"
        outdir.mkdir(parents=True, exist_ok=True)
        proxy = get_user_proxy(username)
        base_fmt = env_str("YAMDL_FORMAT", "flac").strip().lower()
        fmt = base_fmt
        cli_fmts = ["mp3"] if base_fmt == "mp3" else (["flac", "mp3"] if allow_lossy else [base_fmt])
        track_timeout = env_int("YAMDL_TRACK_TIMEOUT_SEC", 120)
        d_min = env_float("YAMDL_DELAY_MIN_SEC", 2.5)
        d_max = env_float("YAMDL_DELAY_MAX_SEC", 7.0)
        batch_sz = env_int("YAMDL_BATCH_SIZE", 15)
        bp_min = env_float("YAMDL_BATCH_PAUSE_MIN_SEC", 25.0)
        bp_max = env_float("YAMDL_BATCH_PAUSE_MAX_SEC", 55.0)

        native_files_count = 0
        backend = env_str("YAMDL_BACKEND", "auto").strip().lower()
        if backend in ("auto", "native"):
            plugin = self._load_native_plugin()
            if plugin is not None:
                try:
                    plugin_kwargs = {
                        "url": url,
                        "outdir": outdir,
                        "token": token,
                        "fmt": fmt,
                        "proxy": proxy,
                        "target_mode": target_mode,
                        "folder_name": folder_name,
                        "track_timeout": track_timeout,
                        "delay_min": d_min,
                        "delay_max": d_max,
                        "batch_size": batch_sz,
                        "batch_pause_min": bp_min,
                        "batch_pause_max": bp_max,
                        "cancel_event": cancel_event,
                        "progress_cb": progress_cb,
                        "log_fn": lambda m, lvl="INFO": log_msg(redact_secrets(str(m), [token, proxy] if proxy else [token]), level=lvl, user=username),
                    }
                    sig_params = inspect.signature(plugin.download_url).parameters
                    if "allow_lossy" in sig_params:
                        plugin_kwargs["allow_lossy"] = bool(allow_lossy)
                    if "skip_non_lossless" in sig_params:
                        plugin_kwargs["skip_non_lossless"] = bool(skip_non_lossless)
                    if "resume_from_idx" in sig_params:
                        plugin_kwargs["resume_from_idx"] = max(1, int(resume_from_idx))
                    ok_n, detail_n, files_n = plugin.download_url(**plugin_kwargs)
                    if files_n:
                        native_files_count = len(files_n)
                        if created_files_out is not None:
                            created_files_out.extend(Path(p) for p in files_n)
                    det_s = str(detail_n or "")
                    if (
                        ok_n
                        or det_s == "cancelled"
                        or det_s.startswith("lossless_unavailable_confirm:")
                        or det_s.startswith("lossless_unavailable_all_skipped")
                        or det_s.startswith("resumed_no_more_tracks")
                        or (skip_non_lossless and det_s.startswith("lossless_unavailable"))
                        or "auth_error" in det_s
                        or "Playlist not found" in det_s
                    ):
                        return ok_n, detail_n
                    if backend == "native":
                        return False, detail_n
                    log_msg(f"[yamdl_native] Returned error ({detail_n}); falling back to yamdl CLI", level="WARN", user=username)
                except Exception as exc:
                    safe_exc = redact_secrets(str(exc), [token, proxy] if proxy else [token])
                    if backend == "native":
                        return False, f"yamdl_native error: {safe_exc}"
                    log_msg(f"[yamdl_native] Exception ({safe_exc}); falling back to yamdl CLI", level="WARN", user=username)
            elif backend == "native":
                return False, "yamdl_native plugin is not installed or incompatible"

        bin_path = _resolve_yamdl_bin()
        track_urls = self._resolve_collection_track_urls(url, token, username)
        if not track_urls:
            ok_s, moved_s, det_s = False, [], "no_files"
            for try_fmt in cli_fmts:
                ok_s, moved_s, det_s = self._download_single_url_cli(
                    bin_path, token, url, try_fmt, outdir, username, target_mode, folder_name,
                    proxy, env_int("YAMDL_URL_TIMEOUT_SEC", 900), job_id, cancel_event,
                )
                if ok_s or det_s == "cancelled" or "ffprobe binary is required" in det_s:
                    break
            if created_files_out is not None and moved_s:
                created_files_out.extend(moved_s)
            return ok_s, det_s

        total = len(track_urls)
        start_idx = max(1, int(resume_from_idx) + native_files_count)
        if start_idx > total:
            return False, f"resumed_no_more_tracks (0/{total})"
        ok_count = 0
        fail_count = 0
        log_msg(
            f"[yamdl] Paced track-by-track download started: {total} tracks (start_idx={start_idx}, delay {d_min:.1f}-{d_max:.1f}s, batch {batch_sz})",
            user=username,
        )
        for idx, turl in enumerate(track_urls, 1):
            if idx < start_idx:
                continue
            if cancel_event is not None and cancel_event.is_set():
                log_msg(f"[yamdl] Cancelled at {idx - 1}/{total} (downloaded={ok_count}, failed={fail_count})", level="WARN", user=username)
                return False, "cancelled"
            if progress_cb is not None:
                pct = 15.0 + ((idx - 1) / max(1, total)) * 65.0
                progress_cb(pct, "downloading", f"yamdl {idx}/{total} (ok={ok_count}, err={fail_count})")
            ok_t = False
            moved_t: list[Path] = []
            det_t = ""
            for attempt in range(2):
                for try_fmt in cli_fmts:
                    ok_t, moved_t, det_t = self._download_single_url_cli(
                        bin_path, token, turl, try_fmt, outdir, username, target_mode, folder_name,
                        proxy, track_timeout, job_id, cancel_event,
                    )
                    if ok_t or det_t == "cancelled" or "ffprobe binary is required" in det_t:
                        break
                if ok_t or det_t == "cancelled" or "ffprobe binary is required" in det_t:
                    break
                if attempt == 0:
                    if sleep_interruptible(random.uniform(3.0, 8.0), cancel_event):
                        return False, "cancelled"
            if det_t == "cancelled":
                if created_files_out is not None and moved_t:
                    created_files_out.extend(moved_t)
                return False, "cancelled"
            if ok_t:
                ok_count += 1
                if created_files_out is not None:
                    created_files_out.extend(moved_t)
            else:
                fail_count += 1
                log_msg(f"[yamdl] Track {idx}/{total} failed ({det_t}): {turl}", level="WARN", user=username)

            if idx < total:
                if batch_sz > 0 and idx % batch_sz == 0:
                    pause = random.uniform(bp_min, max(bp_min, bp_max))
                    log_msg(f"[yamdl] Batch pause {pause:.1f}s after {idx}/{total} tracks", user=username)
                    if sleep_interruptible(pause, cancel_event):
                        return False, "cancelled"
                elif max(d_min, d_max) > 0:
                    if sleep_interruptible(random.uniform(d_min, max(d_min, d_max)), cancel_event):
                        return False, "cancelled"

        log_msg(f"[yamdl] Finished: {ok_count} downloaded, {fail_count} failed (total={total})", user=username)
        if ok_count == 0:
            return False, f"No audio files were downloaded (0/{total})"
        if fail_count > 0:
            return True, f"partial:{ok_count}/{total}"
        return True, "ok"