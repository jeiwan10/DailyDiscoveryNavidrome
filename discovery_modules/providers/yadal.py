#!/usr/bin/env python3
import contextlib
import fcntl
import json
import os
import pty
import re
import select
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlencode

from discovery_modules.config import SCRIPT_DIR, env_int, env_str
from discovery_modules.db import get_setting, get_user, resolve_user_id, set_setting
from discovery_modules.i18n import tr
from discovery_modules.logger import log_msg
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
    redact_secrets,
    run_streaming_command,
    sanitize_filename_stem,
    sanitize_path_component,
    sanitize_relative_dir,
    verify_audio_file,
)
from discovery_modules.security import (
    create_ephemeral_dir,
    ephemeral_decrypted_file_v3,
    get_user_state_dir_by_id,
    read_encrypted_json_v3,
    write_encrypted_bytes_v3,
    write_encrypted_json_v3,
)

_PTY_SESSIONS: dict[str, dict] = {}
_PTY_GEN = 0
_PTY_MAX_ACTIVE = 16
_PTY_COOLDOWN_SEC = 2.0
_PTY_LAST_START: dict[str, float] = {}
_PTY_LOCK = threading.Lock()


def _resolve_yadal_bin() -> str:
    cfg = env_str("YADAL_BIN", "")
    if cfg and Path(cfg).is_file():
        return cfg
    for cand in (
        str(SCRIPT_DIR / "plugins" / "yadal" / "yadal"),
        "/usr/local/bin/yadal",
    ):
        if Path(cand).is_file():
            return cand
    found = shutil.which("yadal")
    return found or (cfg or str(SCRIPT_DIR / "plugins" / "yadal" / "yadal"))




_YADAL_LOCK_LOCAL = threading.local()
_YADAL_THREAD_LOCKS: dict[str, threading.RLock] = {}
_YADAL_THREAD_LOCKS_GUARD = threading.Lock()


def _require_uid(identifier: str) -> str:
    uid = resolve_user_id(identifier)
    if not uid:
        raise ValueError(f"Unknown user identity: {identifier!r}")
    return uid


def _user_enc_session_path(identifier: str) -> Path:
    return get_user_state_dir_by_id(_require_uid(identifier)) / "yadal_session.enc"


@contextlib.contextmanager
def _yadal_session_lock(identifier: str):
    """Reentrant per-user lock keyed by immutable user_id."""
    uid = _require_uid(identifier)
    depths = getattr(_YADAL_LOCK_LOCAL, "depths", None)
    if depths is None:
        depths = {}
        _YADAL_LOCK_LOCAL.depths = depths
    if depths.get(uid, 0) > 0:
        depths[uid] += 1
        try:
            yield
        finally:
            depths[uid] -= 1
        return
    with _YADAL_THREAD_LOCKS_GUARD:
        tlock = _YADAL_THREAD_LOCKS.setdefault(uid, threading.RLock())
    with tlock:
        lock_path = get_user_state_dir_by_id(uid) / ".yadal_session.lock"
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        fh = lock_path.open("a+", encoding="utf-8")
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
            depths[uid] = 1
            try:
                yield
            finally:
                depths[uid] = 0
        finally:
            with contextlib.suppress(OSError):
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
            with contextlib.suppress(OSError):
                fh.close()


def get_user_session_files(identifier: str) -> list[str]:
    uid = resolve_user_id(identifier)
    if not uid:
        return []
    enc_p = get_user_state_dir_by_id(uid) / "yadal_session.enc"
    if enc_p.is_file():
        return [str(enc_p)]
    u = get_user(uid)
    if not (u and u.get("is_admin")):
        return []
    raw = env_str("TIDAL_SESSION_FILES", "")
    if raw:
        return [p.strip() for p in raw.split(",") if p.strip() and Path(p.strip()).is_file()]
    return []


def _refresh_tidal_session(path: Path, data: dict, username: str) -> str:
    sess = data.get("session") if isinstance(data.get("session"), dict) else {}
    auth = sess.get("auth") if isinstance(sess.get("auth"), dict) else {}
    pkce = auth.get("pkce_config") if isinstance(auth.get("pkce_config"), dict) else {}
    refresh_token = (auth.get("refresh_token") or "").strip()
    client_id = (auth.get("client_id") or pkce.get("client_id") or "").strip()
    client_secret = (auth.get("client_secret") or pkce.get("client_secret") or "").strip()
    if not (refresh_token and client_id):
        return ""
    payload = {"grant_type": "refresh_token", "refresh_token": refresh_token, "client_id": client_id}
    if client_secret:
        payload["client_secret"] = client_secret
    req = urllib.request.Request(
        "https://auth.tidal.com/v1/oauth2/token",
        data=urlencode(payload).encode("utf-8"),
        headers={"Content-Type": "application/x-www-form-urlencoded", "User-Agent": "Mozilla/5.0"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            res = json.loads(resp.read().decode("utf-8", errors="replace"))
    except Exception as exc:
        sec_list = [s for s in (refresh_token, client_secret) if s]
        log_msg(f"[TIDAL] Token refresh error ({path.name}): {redact_secrets(str(exc), sec_list)}", level="WARN", user=username)
        return ""
    new_access = (res.get("access_token") or "").strip()
    if not new_access:
        return ""
    auth["access_token"] = new_access
    if res.get("refresh_token"):
        auth["refresh_token"] = str(res["refresh_token"]).strip()
    if res.get("expires_in"):
        with contextlib.suppress(TypeError, ValueError):
            auth["refresh_expiry"] = int(res["expires_in"])
    auth["last_refresh_time"] = int(time.time())
    sess["auth"] = auth
    data["session"] = sess
    with contextlib.suppress(OSError):
        if path.suffix == ".enc":
            with _yadal_session_lock(username):
                write_encrypted_json_v3(path, data, user_id=_require_uid(username))
        else:
            payload = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
            fd, tmp_name = tempfile.mkstemp(prefix=".yadal_sess_", dir=str(path.parent))
            tmp = Path(tmp_name)
            try:
                with os.fdopen(fd, "wb") as tfh:
                    tfh.write(payload)
                    tfh.flush()
                    os.fsync(tfh.fileno())
                os.chmod(tmp, 0o600)
                os.replace(tmp, path)
            except BaseException:
                with contextlib.suppress(OSError):
                    tmp.unlink(missing_ok=True)
                raise
    return new_access


def _load_tidal_session_auth(session_file: str | None, username: str, *, force_refresh: bool = False) -> tuple[str, str]:
    country = env_str("TIDAL_COUNTRY", "US")
    if not session_file or not Path(session_file).is_file():
        return "", country
    path = Path(session_file)
    lock_ctx = _yadal_session_lock(username) if path.suffix == ".enc" else contextlib.nullcontext()
    with lock_ctx:
        if path.suffix == ".enc":
            data = read_encrypted_json_v3(path, user_id=_require_uid(username))
        else:
            try:
                data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
            except Exception:
                data = {}
        if not data:
            return "", country

        user_info = data.get("user_info") if isinstance(data.get("user_info"), dict) else {}
        sess_cc = (user_info.get("countryCode") or user_info.get("country_code") or "").strip().upper()
        if len(sess_cc) == 2:
            country = sess_cc
        sess = data.get("session") if isinstance(data.get("session"), dict) else {}
        auth = sess.get("auth") if isinstance(sess.get("auth"), dict) else {}
        token = (auth.get("access_token") or auth.get("accessToken") or sess.get("access_token") or "").strip()
        last_refresh = int(auth.get("last_refresh_time") or 0)
        expiry = int(auth.get("refresh_expiry") or 14400)
        if force_refresh or not token or (last_refresh > 0 and (time.time() - last_refresh) >= max(60, expiry - 300)):
            refreshed = _refresh_tidal_session(path, data, username)
            if refreshed:
                token = refreshed
        return token, country


def _tidal_api_get(path: str, query_params: dict, session_file: str | None, username: str) -> tuple[dict | None, str]:
    access_token, country = _load_tidal_session_auth(session_file, username)
    params = dict(query_params)
    params.setdefault("countryCode", country)
    url = f"https://api.tidal.com/v1/{path.lstrip('/')}?{urlencode(params)}"
    for attempt in range(2):
        headers = {"User-Agent": "Mozilla/5.0"}
        fallback_tok = env_str("TIDAL_TOKEN", "")
        if access_token:
            headers["Authorization"] = f"Bearer {access_token}"
        elif fallback_tok:
            headers["x-tidal-token"] = fallback_tok
        else:
            return None, "auth_error"
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=12) as resp:
                return json.loads(resp.read().decode("utf-8", errors="replace")), "ok"
        except urllib.error.HTTPError as exc:
            if exc.code == 401 and attempt == 0:
                access_token, _ = _load_tidal_session_auth(session_file, username, force_refresh=True)
                if access_token:
                    continue
                return None, "auth_error"
            if exc.code in (401, 403):
                return None, "auth_error"
            if exc.code == 404:
                return {"items": []}, "ok"
            return None, "error"
        except Exception:
            return None, "error"
    return None, "error"


def _filter_streamable(items: list[dict]) -> list[dict]:
    ready = [it for it in items if it.get("id") and it.get("allowStreaming") is True and it.get("streamReady") is True]
    return ready or [it for it in items if it.get("id") and it.get("allowStreaming") is True]


def find_tidal_url(artist: str, title: str, isrcs: list[str] | None, session_file: str | None, username: str) -> tuple[str | None, str]:
    had_err, had_auth = False, False
    for isrc in (isrcs or []):
        data, st = _tidal_api_get("tracks", {"isrc": isrc}, session_file, username)
        if st == "auth_error":
            had_auth = True
            continue
        if st != "ok":
            had_err = True
            continue
        valid = _filter_streamable((data or {}).get("items") or [])
        if valid:
            best = max(valid, key=lambda x: int(x.get("popularity") or 0))
            return f"https://tidal.com/track/{best['id']}", "ok"

    data, st = _tidal_api_get("search/tracks", {"query": f"{artist} {title}", "limit": 10}, session_file, username)
    if st == "auth_error":
        return None, "auth_error"
    if st != "ok":
        return None, "error"
    valid = _filter_streamable((data or {}).get("items") or [])
    if not valid:
        if had_auth:
            return None, "auth_error"
        if had_err:
            return None, "error"
        return None, "not_found"

    ta, tt = normalize(artist), normalize(title)
    exact, partial = [], []
    for item in valid:
        it = normalize(item.get("title") or "")
        ia = " ".join(normalize(a.get("name") or "") for a in (item.get("artists") or [])) or normalize((item.get("artist") or {}).get("name") or "")
        if tt and tt == it and ta and ta in ia:
            exact.append(item)
        elif tt and tt in it and ta and ta in ia:
            partial.append(item)
    pool = exact or partial
    if not pool:
        if had_auth:
            return None, "auth_error"
        if had_err:
            return None, "error"
        return None, "not_found"
    best = max(pool, key=lambda x: int(x.get("popularity") or 0))
    return f"https://tidal.com/track/{best['id']}", "ok"


def _get_session_secrets(session_file: str | None, username: str) -> list[str]:
    if not session_file:
        return []
    path = Path(session_file)
    if not path.is_file():
        return []
    try:
        if path.suffix == ".enc":
            with _yadal_session_lock(username):
                data = read_encrypted_json_v3(path, user_id=_require_uid(username))
        else:
            data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return []
    sess = data.get("session") if isinstance(data.get("session"), dict) else {}
    auth = sess.get("auth") if isinstance(sess.get("auth"), dict) else {}
    out = []
    for key in ("access_token", "accessToken", "refresh_token", "client_secret"):
        v = auth.get(key) or sess.get(key)
        if isinstance(v, str) and len(v.strip()) >= 6:
            out.append(v.strip())
    return out


class YadalProvider(BaseProvider):
    name = "yadal"
    display_name = "TIDAL (yadal)"
    repo_url = "https://codeberg.org/tomkoid/yadal"
    auth_help = "PKCE OAuth via official TIDAL login page; session is encrypted per user."

    def is_available(self) -> bool:
        bin_path = _resolve_yadal_bin()
        return Path(bin_path).is_file() or shutil.which("yadal") is not None

    def get_auth_status(self, username: str) -> dict:
        sessions = get_user_session_files(username)
        if not sessions:
            return {"authenticated": False, "expired": False, "detail": "No session"}
        scope = "personal encrypted" if sessions[0].endswith(".enc") else "system pre-configured"
        tok, country = _load_tidal_session_auth(sessions[0], username)
        return {
            "authenticated": bool(tok),
            "expired": not bool(tok),
            "detail": f"{scope}, country={country}, sessions={len(sessions)}",
        }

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
        stype = "album" if search_type == "album" else "track"
        lim = max(1, min(int(limit), 50))
        sessions = get_user_session_files(username)
        session_file = sessions[0] if sessions else None
        endpoint = "search/albums" if stype == "album" else "search/tracks"
        data, st = _tidal_api_get(endpoint, {"query": q, "limit": lim}, session_file, username)
        if st == "auth_error":
            raise PermissionError("TIDAL authentication required")
        if st != "ok":
            raise RuntimeError("TIDAL search request failed")
        items = (data or {}).get("items") or []
        results: list[dict] = []
        for it in items[:lim]:
            item_id = it.get("id")
            if not item_id:
                continue
            artists_list = [str(a.get("name") or "").strip() for a in (it.get("artists") or []) if isinstance(a, dict) and a.get("name")]
            if not artists_list and isinstance(it.get("artist"), dict) and it["artist"].get("name"):
                artists_list = [str(it["artist"]["name"]).strip()]
            artist_str = ", ".join(artists_list)
            if stype == "album":
                album_str = str(it.get("title") or "").strip()
                title_str = ""
                raw_date = str(it.get("releaseDate") or it.get("streamStartDate") or "")
                url = f"https://tidal.com/album/{item_id}"
            else:
                alb_obj = it.get("album") if isinstance(it.get("album"), dict) else {}
                album_str = str(alb_obj.get("title") or "").strip()
                title_str = str(it.get("title") or "").strip()
                raw_date = str(alb_obj.get("releaseDate") or it.get("streamStartDate") or "")
                url = f"https://tidal.com/track/{item_id}"
            year_str = raw_date[:4] if len(raw_date) >= 4 and raw_date[:4].isdigit() else ""
            results.append({
                "provider": self.name,
                "kind": stype,
                "artist": artist_str,
                "album": album_str,
                "title": title_str,
                "year": year_str,
                "url": url,
            })
        return results

    def _build_env(self, target_mode: str) -> dict[str, str]:
        yadal_dir = Path(env_str("YADAL_CONFIG_DIR", str(SCRIPT_DIR / "config" / "yadal")))
        yadal_cache = yadal_dir / ".cache"
        yadal_cache.mkdir(parents=True, exist_ok=True)
        if target_mode == "music":
            xdg_cfg = str(yadal_dir.parent)
        elif target_mode in ("various_albums", "zip", "album"):
            xdg_cfg = env_str("YADAL_ALBUM_CONFIG_HOME", str(SCRIPT_DIR / "config_album"))
        else:
            xdg_cfg = env_str("YADAL_SINGLE_CONFIG_HOME", str(SCRIPT_DIR / "config_single"))
        return build_sanitized_subprocess_env({
            "HOME": str(yadal_dir),
            "XDG_CONFIG_HOME": xdg_cfg,
            "XDG_CACHE_HOME": str(yadal_cache),
        })

    def _pick_session(self, username: str) -> str | None:
        files = get_user_session_files(username)
        if not files:
            return None
        if len(files) == 1:
            return files[0]
        uid = resolve_user_id(username) or username
        key = f"yadal_session_idx:{uid}"
        idx = int(get_setting(key, "0") or "0")
        chosen = files[idx % len(files)]
        set_setting(key, str((idx + 1) % len(files)))
        return chosen

    @contextlib.contextmanager
    def _session_ctx(self, session_file: str | None, username: str):
        if not session_file:
            yield None
            return
        p = Path(session_file)
        if p.suffix == ".enc":
            with _yadal_session_lock(username):
                with ephemeral_decrypted_file_v3(p, _require_uid(username), "session.json", write_back=True) as tmp_p:
                    yield str(tmp_p)
        else:
            yield session_file

    def download_track(self, query: TrackQuery, outdir: Path, username: str, *, dry_run: bool = False) -> DownloadResult:
        outdir.mkdir(parents=True, exist_ok=True)
        session_file = self._pick_session(username)
        tidal_url, status = find_tidal_url(query.artist, query.title, query.isrcs, session_file, username)
        if not tidal_url:
            if status == "not_found":
                return DownloadResult(ok=False, not_found=True, provider=self.name)
            return DownloadResult(ok=False, failed=True, provider=self.name, error=f"TIDAL API {status}")

        bin_path = _resolve_yadal_bin()
        if dry_run:
            log_msg(tr("dry_run", artist=query.artist, title=query.title, cmd=f"{bin_path} download --output {outdir} {tidal_url}", sess=""), user=username)
            return DownloadResult(ok=False, failed=False, not_found=False, provider=self.name)

        stage = Path(tempfile.mkdtemp(prefix=".yadal_track_", dir=str(outdir)))
        secret_list = _get_session_secrets(session_file, username)
        log_msg(tr("yadal_dl", artist=query.artist, title=query.title, url=tidal_url, sess="", outdir=outdir), user=username)
        try:
            try:
                with self._session_ctx(session_file, username) as sess_arg:
                    cmd = [bin_path, "download"] + (["--session-file", sess_arg] if sess_arg else []) + ["--output", str(stage), tidal_url]
                    rc, _, timed_out = run_streaming_command(
                        cmd,
                        cwd=stage,
                        env=self._build_env("single"),
                        timeout=env_int("YADAL_TIMEOUT_SEC", 120),
                        username=username,
                        redact_secrets_list=secret_list,
                    )
            except OSError as exc:
                return DownloadResult(ok=False, failed=True, provider=self.name, error=str(exc))

            if timed_out:
                return DownloadResult(ok=False, failed=True, provider=self.name, error="timeout")
            if rc != 0:
                return DownloadResult(ok=False, failed=True, provider=self.name, error=f"rc={rc}")

            staged_audio = [p for p in sorted(stage.rglob("*")) if is_valid_audio_file(p)]
            if not staged_audio:
                log_msg(f"[yadal] Exited 0 but no audio file appeared for {query.artist} - {query.title}", level="WARN", user=username)
                return DownloadResult(ok=False, failed=True, not_found=False, provider=self.name, error="No audio file produced")
            new_files: list[Path] = []
            saw_probe_missing = False
            for src in staged_audio:
                ok_v, v_info = verify_audio_file(src)
                if not ok_v:
                    if v_info == "ffprobe_missing":
                        saw_probe_missing = True
                    log_msg(f"[yadal] Rejected invalid/corrupt audio '{src.name}' ({v_info})", level="WARN", user=username)
                    continue
                safe_stem = sanitize_filename_stem(src.stem, fallback="track")
                dst = move_file_unique_atomic(src, outdir, safe_stem, src.suffix)
                ensure_media_permissions(dst)
                new_files.append(dst)
            if not new_files:
                err_txt = "ffprobe binary is required for mandatory audio stream verification" if saw_probe_missing else "Audio stream verification failed"
                return DownloadResult(ok=False, failed=True, not_found=False, provider=self.name, error=err_txt)
            return DownloadResult(ok=True, provider=self.name, downloaded_files=new_files)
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
        clean_folder = sanitize_path_component(folder_name, fallback="") if folder_name.strip() else ""
        dest = (outdir / clean_folder) if clean_folder else outdir
        dest.mkdir(parents=True, exist_ok=True)
        stage = Path(tempfile.mkdtemp(prefix=".yadal_stage_", dir=str(dest)))
        session_file = self._pick_session(username)
        secret_list = _get_session_secrets(session_file, username)
        bin_path = _resolve_yadal_bin()
        try:
            try:
                with self._session_ctx(session_file, username) as sess_arg:
                    cmd = [bin_path, "download"] + (["--session-file", sess_arg] if sess_arg else []) + ["--output", str(stage), url]
                    rc, _, timed_out = run_streaming_command(
                        cmd,
                        cwd=stage,
                        env=self._build_env(target_mode),
                        timeout=env_int("YADAL_URL_TIMEOUT_SEC", 1800),
                        username=username,
                        redact_secrets_list=secret_list,
                        job_id=job_id,
                        cancel_event=cancel_event,
                    )
            except OSError:
                return False, "yadal execution error"

            if cancel_event is not None and cancel_event.is_set():
                return False, "cancelled"
            if timed_out:
                return False, "timeout"
            if rc != 0:
                return False, f"rc={rc}"

            staged_audio = [p for p in sorted(stage.rglob("*")) if is_valid_audio_file(p)]
            if not staged_audio:
                return False, "No audio files were downloaded"
            ok_cnt = 0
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
                    log_msg(f"[yadal] Rejected invalid/corrupt audio '{src.name}' ({v_info})", level="WARN", user=username)
                    continue
                rel = src.relative_to(stage)
                safe_rel_dir = sanitize_relative_dir(rel.parent)
                safe_stem = sanitize_filename_stem(src.stem, fallback="track")
                dst = move_file_unique_atomic(src, dest / safe_rel_dir, safe_stem, src.suffix)
                ensure_media_permissions(dst)
                if created_files_out is not None:
                    created_files_out.append(dst)
                ok_cnt += 1
            if ok_cnt == 0:
                err_txt = "ffprobe binary is required for mandatory audio stream verification" if saw_probe_missing else "Downloaded files failed audio stream verification"
                return False, err_txt
            if bad_cnt > 0:
                return True, f"partial:{ok_cnt}/{ok_cnt + bad_cnt}"
            return True, "ok"
        finally:
            shutil.rmtree(stage, ignore_errors=True)


def _snapshot_pty_status(st: dict | None) -> dict:
    if not st:
        return {"active": False, "done": True, "ok": False, "url": "", "output": ""}
    return {
        "active": not bool(st.get("done")),
        "done": bool(st.get("done")),
        "ok": bool(st.get("ok")),
        "url": str(st.get("url") or ""),
        "output": str(st.get("output") or "")[-3000:],
    }


def start_pty_auth(username: str) -> dict:
    global _PTY_GEN
    username = _require_uid(username)
    now = time.monotonic()
    with _PTY_LOCK:
        cur = _PTY_SESSIONS.get(username)
        if cur and not cur.get("done"):
            return _snapshot_pty_status(cur)
        last_ts = _PTY_LAST_START.get(username, 0.0)
        if (now - last_ts) < _PTY_COOLDOWN_SEC:
            return {"active": False, "done": True, "ok": False, "url": "", "output": "Please wait before retrying TIDAL auth."}
        active_cnt = sum(1 for s in _PTY_SESSIONS.values() if not s.get("done"))
        if active_cnt >= _PTY_MAX_ACTIVE:
            return {"active": False, "done": True, "ok": False, "url": "", "output": "Too many active TIDAL auth sessions."}
        _PTY_GEN += 1
        gen = _PTY_GEN
        _PTY_LAST_START[username] = now
        state = {
            "_gen": gen,
            "status": "starting",
            "proc": None,
            "fd": -1,
            "fd_lock": threading.Lock(),
            "fd_closed": True,
            "output": "",
            "done": False,
            "ok": False,
            "url": "",
            "_cancelled": threading.Event(),
        }
        _PTY_SESSIONS[username] = state

    try:
        tmp_dir = create_ephemeral_dir("dd_yadal_auth_")
    except Exception as exc:
        with _PTY_LOCK:
            if _PTY_SESSIONS.get(username) is state and state["_gen"] == gen:
                state["status"] = "done"
                state["done"] = True
                state["output"] = f"Failed to prepare ephemeral directory: {exc}"
            return _snapshot_pty_status(_PTY_SESSIONS.get(username))
    tmp_out = tmp_dir / "probe"
    tmp_out.mkdir(parents=True, exist_ok=True)
    session_tmp = tmp_dir / "session.json"
    enc_target = _user_enc_session_path(username)
    bin_path = _resolve_yadal_bin()
    env = build_sanitized_subprocess_env({
        "HOME": str(tmp_dir),
        "XDG_CONFIG_HOME": str(tmp_dir),
        "XDG_DATA_HOME": str(tmp_dir),
        "XDG_CACHE_HOME": str(tmp_dir / ".cache"),
    })

    master_fd = -1
    slave_fd = -1
    try:
        master_fd, slave_fd = pty.openpty()
        proc = subprocess.Popen(
            [bin_path, "download", "--session-file", str(session_tmp), "--output", str(tmp_out), "https://tidal.com/track/437468401"],
            stdin=slave_fd,
            stdout=slave_fd,
            stderr=slave_fd,
            env=env,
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
        with _PTY_LOCK:
            if _PTY_SESSIONS.get(username) is state and state["_gen"] == gen:
                state["status"] = "done"
                state["done"] = True
                state["output"] = f"Failed to start auth process: {exc}"
            return _snapshot_pty_status(_PTY_SESSIONS.get(username))
    os.close(slave_fd)

    with _PTY_LOCK:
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
                    with _PTY_LOCK:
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
                    with _PTY_LOCK:
                        state["output"] = append_bounded_pty_output(state["output"], chunk)
                        m = re.search(r"https://login\.tidal\.com/\S+", state["output"])
                        if m:
                            state["url"] = m.group(0)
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
            with _PTY_LOCK:
                is_current = (_PTY_SESSIONS.get(username) is state and state["_gen"] == gen)
                out_snap = str(state["output"])
                if is_current:
                    state["status"] = "finishing"
            if is_current and not state["_cancelled"].is_set():
                alt_sess = tmp_dir / "yadal" / "session.json"
                src_sess = session_tmp if session_tmp.is_file() else (alt_sess if alt_sess.is_file() else None)
                ok_val = False
                if src_sess and src_sess.stat().st_size > 10:
                    raw_s = src_sess.read_bytes()
                    try:
                        parsed_s = json.loads(raw_s.decode("utf-8", errors="strict"))
                    except Exception:
                        parsed_s = None
                    if isinstance(parsed_s, dict) and parsed_s:
                        with _yadal_session_lock(username):
                            write_encrypted_bytes_v3(enc_target, raw_s, user_id=username)
                        ok_val = True
                if not ok_val:
                    ok_val = ("logged in as:" in out_snap) or ("using token from session file" in out_snap)
                with _PTY_LOCK:
                    state["ok"] = ok_val
                    state["status"] = "done"
                    state["done"] = True
            else:
                with _PTY_LOCK:
                    state["status"] = "done"
                    state["done"] = True
            shutil.rmtree(tmp_dir, ignore_errors=True)

    threading.Thread(target=reader, daemon=True).start()
    time.sleep(0.8)
    return get_pty_status(username)


def send_pty_input(username: str, text: str) -> dict:
    username = resolve_user_id(username) or username
    with _PTY_LOCK:
        st = _PTY_SESSIONS.get(username)
    if not st or st.get("done") or st.get("status") != "active":
        return get_pty_status(username)
    with st["fd_lock"]:
        if st.get("fd_closed") or st.get("done"):
            return get_pty_status(username)
        with contextlib.suppress(OSError):
            os.write(st["fd"], (text.strip() + "\n").encode("utf-8"))
    time.sleep(0.8)
    return get_pty_status(username)


def cancel_pty_auth(username: str) -> dict:
    username = resolve_user_id(username) or username
    proc = None
    with _PTY_LOCK:
        st = _PTY_SESSIONS.get(username)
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
    with _PTY_LOCK:
        return _snapshot_pty_status(_PTY_SESSIONS.get(username))