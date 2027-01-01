#!/usr/bin/env python3
import contextlib
import json
import re
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

from discovery_modules.config import env_int
from discovery_modules.db import get_setting, resolve_user_id, set_setting
from discovery_modules.logger import log_msg
from discovery_modules.providers.base import (
    BaseProvider,
    DownloadResult,
    TrackQuery,
    build_sanitized_subprocess_env,
    ensure_media_permissions,
    format_artists,
    is_valid_audio_file,
    move_file_unique_atomic,
    normalize_text as normalize,
    redact_secrets,
    resolve_album_artist,
    run_streaming_command,
    sanitize_path_component,
    verify_audio_file,
)
from discovery_modules.providers.deezer import (
    _LOSSLESS_CODECS,
    _load_base_streamrip_toml,
    _patch_toml_section_keys,
    _probe_tags,
    _resolve_rip_bin,
)
from discovery_modules.security import (
    create_ephemeral_dir,
    get_user_state_dir_by_id,
    read_encrypted_json_v3,
    write_encrypted_json_v3,
)

_QOBUZ_UID_RE = re.compile(r"^\d{1,24}$")
_QOBUZ_TOKEN_RE = re.compile(r"^[A-Za-z0-9._~+/=-]{16,2048}$")
_QOBUZ_APP_ID_RE = re.compile(r"^\d{4,20}$")
_QOBUZ_SECRET_RE = re.compile(r"^[A-Za-z0-9_-]{8,128}$")

_QOBUZ_STREAMRIP_HELPER = r"""
import asyncio, json, sys
from streamrip.config import Config
from streamrip.client import QobuzClient

mode = sys.argv[1]
cfg_path = sys.argv[2]

async def run():
    cfg = Config(cfg_path)
    client = QobuzClient(cfg)
    try:
        await client.login()
        if mode == "verify":
            print(json.dumps({"ok": True, "logged_in": bool(client.logged_in)}))
            return
        stype = sys.argv[3]
        query = sys.argv[4]
        lim = max(1, min(int(sys.argv[5]), 50))
        res = await client.search(stype, query, limit=lim)
        pages = res if isinstance(res, list) else ([res] if isinstance(res, dict) else [])
        out = []
        seen = set()
        for pg in pages:
            if not isinstance(pg, dict):
                continue
            bucket = pg.get("albums" if stype == "album" else "tracks")
            items = (bucket.get("items") if isinstance(bucket, dict) else None) or pg.get("items") or []
            for it in items:
                if not isinstance(it, dict):
                    continue
                iid = str(it.get("id") or "").strip()
                if not iid or iid in seen:
                    continue
                seen.add(iid)
                if stype == "album":
                    art = it.get("artist") if isinstance(it.get("artist"), dict) else {}
                    yr = str(it.get("release_date_original") or "")[:4]
                    out.append({
                        "kind": "album",
                        "artist": str(art.get("name") or "").strip(),
                        "album": str(it.get("title") or "").strip(),
                        "title": "",
                        "year": yr if yr.isdigit() else "",
                        "url": f"https://play.qobuz.com/album/{iid}",
                    })
                else:
                    alb = it.get("album") if isinstance(it.get("album"), dict) else {}
                    perf = it.get("performer") if isinstance(it.get("performer"), dict) else {}
                    alb_art = alb.get("artist") if isinstance(alb.get("artist"), dict) else {}
                    yr = str(alb.get("release_date_original") or it.get("release_date_original") or "")[:4]
                    out.append({
                        "kind": "track",
                        "artist": str(perf.get("name") or alb_art.get("name") or "").strip(),
                        "album": str(alb.get("title") or "").strip(),
                        "title": str(it.get("title") or "").strip(),
                        "year": yr if yr.isdigit() else "",
                        "url": f"https://play.qobuz.com/track/{iid}",
                    })
                if len(out) >= lim:
                    break
            if len(out) >= lim:
                break
        print(json.dumps({"ok": True, "results": out}))
    finally:
        sess = getattr(client, "session", None)
        if sess is not None:
            try:
                await sess.close()
            except Exception:
                pass

asyncio.run(run())
"""


def _require_uid(identifier: str) -> str:
    uid = resolve_user_id(identifier)
    if not uid:
        raise ValueError(f"Unknown user identity: {identifier!r}")
    return uid


def _resolve_streamrip_python() -> str:
    rip_bin = _resolve_rip_bin()
    py_p = Path(rip_bin).parent / "python"
    if py_p.is_file():
        return str(py_p)
    py3_p = Path(rip_bin).parent / "python3"
    if py3_p.is_file():
        return str(py3_p)
    return ""


def get_user_qobuz_creds(identifier: str) -> dict:
    uid = resolve_user_id(identifier)
    if not uid:
        return {}
    qf = get_user_state_dir_by_id(uid) / "qobuz_auth.enc"
    if not qf.is_file():
        return {}
    doc = read_encrypted_json_v3(qf, user_id=uid)
    if not isinstance(doc, dict):
        return {}
    q_uid = str(doc.get("user_id") or "").strip()
    q_tok = str(doc.get("user_auth_token") or "").strip()
    if not (q_uid and q_tok):
        return {}
    return {
        "user_id": q_uid,
        "user_auth_token": q_tok,
        "app_id": str(doc.get("app_id") or "").strip(),
        "secrets": [str(s).strip() for s in (doc.get("secrets") or []) if str(s).strip()],
    }


def mask_qobuz_user_id(q_uid: str) -> str:
    val = str(q_uid or "").strip()
    if not val:
        return ""
    if len(val) <= 4:
        return "*" * len(val)
    return f"{val[:2]}***{val[-2:]}"


def get_user_qobuz_quality(identifier: str) -> int:
    uid = resolve_user_id(identifier) if identifier else ""
    if not uid:
        return 4
    raw = get_setting(f"qobuz_quality:{uid}", "4").strip()
    try:
        val = int(raw)
    except ValueError:
        val = 4
    return val if val in (1, 2, 3, 4) else 4


def set_user_qobuz_quality(identifier: str, quality: int) -> int:
    q = int(quality)
    if q not in (1, 2, 3, 4):
        raise ValueError("Qobuz quality must be 1 (MP3 320), 2 (16/44.1), 3 (24/<=96), or 4 (24/>=96)")
    uid = _require_uid(identifier)
    set_setting(f"qobuz_quality:{uid}", str(q))
    return q


def get_user_lossy_policy(identifier: str) -> str:
    uid = resolve_user_id(identifier) if identifier else ""
    if not uid:
        return "auto"
    val = get_setting(f"qobuz_lossy_policy:{uid}", "auto").strip().lower()
    return val if val in ("auto", "yes", "no") else "auto"


def set_user_lossy_policy(identifier: str, policy: str) -> str:
    val = (policy or "auto").strip().lower()
    if val not in ("auto", "yes", "no"):
        raise ValueError("Qobuz lossy policy must be 'auto', 'yes', or 'no'")
    uid = _require_uid(identifier)
    set_setting(f"qobuz_lossy_policy:{uid}", val)
    return val


def _parse_secrets_input(raw_secrets: str) -> tuple[bool, list[str] | str]:
    raw = (raw_secrets or "").strip()
    if not raw:
        return True, []
    items = [s.strip() for s in re.split(r"[\s,;]+", raw) if s.strip()]
    if len(items) > 8:
        return False, "Too many Qobuz secrets (max 8)."
    for it in items:
        if not _QOBUZ_SECRET_RE.fullmatch(it):
            return False, "Invalid Qobuz app secret format."
    return True, items


def _build_ephemeral_qobuz_config(
    ram_dir: Path,
    rip_bin: str,
    stage_dir: Path,
    creds: dict,
    *,
    quality: int,
) -> Path:
    cfg_path = ram_dir / "config.toml"
    raw_toml = _load_base_streamrip_toml(rip_bin)
    updates = {
        "downloads": {
            "folder": json.dumps(str(stage_dir)),
            "source_subdirectories": "false",
            "verify_ssl": "true",
            "concurrency": "false",
        },
        "qobuz": {
            "quality": str(int(quality)),
            "download_booklets": "false",
            "use_auth_token": "true",
            "email_or_userid": json.dumps(str(creds["user_id"])),
            "password_or_token": json.dumps(str(creds["user_auth_token"])),
            "app_id": json.dumps(str(creds.get("app_id") or "")),
            "secrets": json.dumps(list(creds.get("secrets") or [])),
        },
        "database": {
            "downloads_enabled": "false",
            "failed_downloads_enabled": "false",
        },
        "conversion": {
            "enabled": "false",
        },
        "metadata": {
            "set_playlist_to_album": "false",
        },
        "cli": {
            "progress_bars": "false",
        },
        "qobuz_filters": {
            "extras": "false",
        },
        "misc": {
            "check_for_updates": "false",
        },
    }
    patched = _patch_toml_section_keys(raw_toml, updates)
    cfg_path.write_text(patched, encoding="utf-8")
    with contextlib.suppress(OSError):
        cfg_path.chmod(0o600)
    return cfg_path


def _run_streamrip_qobuz_helper(
    creds: dict,
    args: list[str],
    *,
    quality: int = 3,
    timeout_sec: int = 18,
) -> tuple[bool, dict | str]:
    py_bin = _resolve_streamrip_python()
    rip_bin = _resolve_rip_bin()
    if not py_bin or not Path(rip_bin).is_file():
        return False, "streamrip mini-venv is not installed."
    ram_dir = create_ephemeral_dir("dd_qobuz_")
    secrets_to_mask = [creds.get("user_auth_token", ""), *(creds.get("secrets") or [])]
    try:
        cfg_path = _build_ephemeral_qobuz_config(ram_dir, rip_bin, ram_dir, creds, quality=quality)
        env = build_sanitized_subprocess_env({
            "HOME": str(ram_dir),
            "XDG_CONFIG_HOME": str(ram_dir),
            "XDG_DATA_HOME": str(ram_dir),
        })
        cmd = [py_bin, "-c", _QOBUZ_STREAMRIP_HELPER, args[0], str(cfg_path), *args[1:]]
        proc = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=timeout_sec)
        out_txt = (proc.stdout or "").strip()
        if proc.returncode != 0:
            err_tail = (proc.stderr or out_txt or f"rc={proc.returncode}").strip().splitlines()[-1][:180]
            return False, redact_secrets(err_tail, secrets_to_mask)
        if not out_txt:
            return False, "Empty response from Qobuz client."
        doc = json.loads(out_txt.splitlines()[-1])
        return True, doc
    except subprocess.TimeoutExpired:
        return False, "Qobuz API request timed out."
    except Exception as exc:
        return False, redact_secrets(str(exc), secrets_to_mask)[:160]
    finally:
        shutil.rmtree(ram_dir, ignore_errors=True)


def verify_qobuz_creds(creds: dict) -> tuple[bool, dict | str]:
    if not creds or not creds.get("user_id") or not creds.get("user_auth_token"):
        return False, "Qobuz credentials are not configured."
    ok, res = _run_streamrip_qobuz_helper(creds, ["verify"], timeout_sec=18)
    if not ok:
        return False, str(res)
    if not isinstance(res, dict) or not res.get("logged_in"):
        return False, "Qobuz rejected user_id / user_auth_token."
    return True, {"user_id_masked": mask_qobuz_user_id(creds["user_id"]), "logged_in": True}


def save_user_qobuz_creds(
    identifier: str,
    raw_user_id: str,
    raw_token: str,
    *,
    raw_app_id: str = "",
    raw_secrets: str = "",
) -> tuple[bool, dict | str]:
    q_uid = (raw_user_id or "").strip()
    q_tok = (raw_token or "").strip()
    if not q_uid and not q_tok:
        clear_user_qobuz_creds(identifier)
        return True, {"cleared": True}
    if not _QOBUZ_UID_RE.fullmatch(q_uid):
        return False, "Invalid Qobuz numeric User ID."
    if not _QOBUZ_TOKEN_RE.fullmatch(q_tok):
        return False, "Invalid Qobuz user_auth_token format."
    app_id = (raw_app_id or "").strip()
    if app_id and not _QOBUZ_APP_ID_RE.fullmatch(app_id):
        return False, "Invalid Qobuz app_id format (expected digits)."
    ok_sec, sec_or_err = _parse_secrets_input(raw_secrets)
    if not ok_sec:
        return False, str(sec_or_err)
    creds = {
        "user_id": q_uid,
        "user_auth_token": q_tok,
        "app_id": app_id,
        "secrets": list(sec_or_err) if isinstance(sec_or_err, list) else [],
    }
    ok_v, info_or_err = verify_qobuz_creds(creds)
    if not ok_v:
        return False, str(info_or_err)
    uid = _require_uid(identifier)
    qf = get_user_state_dir_by_id(uid) / "qobuz_auth.enc"
    write_encrypted_json_v3(qf, creds, user_id=uid)
    return True, info_or_err


def clear_user_qobuz_creds(identifier: str) -> None:
    uid = resolve_user_id(identifier)
    if not uid:
        return
    qf = get_user_state_dir_by_id(uid) / "qobuz_auth.enc"
    with contextlib.suppress(OSError):
        qf.unlink(missing_ok=True)


def _organize_qobuz_stage(
    stage_dir: Path,
    outdir: Path,
    target_mode: str,
    folder_name: str = "",
    *,
    cancel_event: threading.Event | None = None,
    username: str = "",
    require_lossless: bool = False,
    skip_existing_matching: bool = False,
    existing_kept_out: list[Path] | None = None,
    rejected_out: list[str] | None = None,
    moved_out: list[Path] | None = None,
) -> list[Path]:
    files = [p for p in sorted(stage_dir.rglob("*")) if is_valid_audio_file(p)]
    moved: list[Path] = []
    custom_dir = sanitize_path_component(folder_name, fallback="") if folder_name.strip() else ""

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
            log_msg(f"[qobuz] Rejected invalid/corrupt audio '{src.name}' ({v_info})", level="WARN", user=username)
            continue
        if require_lossless and str(v_info).strip().lower() not in _LOSSLESS_CODECS:
            if rejected_out is not None:
                rejected_out.append(f"lossy_rejected:{src.name}")
            log_msg(f"[qobuz] Skipped lossy track '{src.name}' (codec={v_info}, strict lossless policy)", level="WARN", user=username)
            continue
        entries.append((src, _probe_tags(src, cancel_event=cancel_event)))

    album_track_artists: dict[str, list[str]] = {}
    for _, tags in entries:
        alb_key = sanitize_path_component(tags.get("album") or "", fallback="Unknown Album").casefold()
        t_art = tags.get("artists") or tags.get("artist") or ""
        if t_art:
            album_track_artists.setdefault(alb_key, []).append(t_art)

    for src, tags in entries:
        album = sanitize_path_component(tags.get("album") or "", fallback="Unknown Album")
        raw_aa = tags.get("album_artists") or tags.get("album_artist") or tags.get("albumartist") or ""
        raw_ta = tags.get("artists") or tags.get("artist") or ""
        folder_artist = resolve_album_artist(raw_aa, album_track_artists.get(album.casefold(), []), default="Unknown Artist")
        track_artist = format_artists(raw_ta or raw_aa, fallback="Unknown Artist")
        title = sanitize_path_component(tags.get("title") or src.stem, fallback=src.stem)
        trk_raw = (tags.get("track") or "").split("/")[0].strip()
        trk_prefix = f"{int(trk_raw):02d} " if trk_raw.isdigit() else ""

        if custom_dir:
            dst_dir = outdir / custom_dir
            base_stem = sanitize_path_component(f"{trk_prefix}{track_artist} - {title}", fallback=src.stem)
        elif target_mode in ("various", "single"):
            dst_dir = outdir
            base_stem = sanitize_path_component(f"{track_artist} - {title}", fallback=src.stem)
        elif target_mode in ("various_albums", "zip", "album"):
            dst_dir = outdir / sanitize_path_component(f"{folder_artist} - {album}", fallback=album)
            base_stem = sanitize_path_component(f"{trk_prefix}{title}", fallback=src.stem)
        else:
            dst_dir = outdir / folder_artist / sanitize_path_component(f"{folder_artist} - {album}", fallback=album)
            base_stem = sanitize_path_component(f"{trk_prefix}{title}", fallback=src.stem)

        if skip_existing_matching:
            existing_cand = dst_dir / f"{base_stem}{src.suffix}"
            if existing_cand.is_file() and not existing_cand.is_symlink():
                with contextlib.suppress(OSError):
                    if existing_cand.stat().st_size == src.stat().st_size:
                        if existing_kept_out is not None:
                            existing_kept_out.append(existing_cand.resolve())
                        continue
        dst = move_file_unique_atomic(src, dst_dir, base_stem, src.suffix)
        ensure_media_permissions(dst)
        if is_valid_audio_file(dst):
            r_dst = dst.resolve()
            moved.append(r_dst)
            if moved_out is not None:
                moved_out.append(r_dst)
    return moved


class QobuzProvider(BaseProvider):
    name = "qobuz"
    display_name = "Qobuz (streamrip)"
    repo_url = "https://github.com/nathom/streamrip"
    auth_help = "Qobuz user_id + user_auth_token (encrypted per user, passed via ephemeral /dev/shm config.toml)."

    def is_available(self) -> bool:
        b = _resolve_rip_bin()
        return Path(b).is_file() or shutil.which("rip") is not None

    def get_auth_status(self, username: str) -> dict:
        creds = get_user_qobuz_creds(username)
        return {
            "authenticated": bool(creds),
            "expired": False,
            "detail": f"Token encrypted (ID {mask_qobuz_user_id(creds['user_id'])})" if creds else "Not linked",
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
        creds = get_user_qobuz_creds(username)
        if not creds:
            raise PermissionError("Qobuz authentication required")
        stype = "album" if search_type == "album" else "track"
        lim = max(1, min(int(limit), 50))
        ok, res = _run_streamrip_qobuz_helper(creds, ["search", stype, q, str(lim)], timeout_sec=20)
        if not ok:
            err_s = str(res)
            if "401" in err_s or "Authentication" in err_s or "token" in err_s.lower():
                raise PermissionError(err_s)
            raise RuntimeError(err_s)
        items = (res.get("results") if isinstance(res, dict) else None) or []
        return [{**it, "provider": self.name} for it in items[:lim] if isinstance(it, dict)]

    def _find_track_url(self, artist: str, title: str, username: str) -> str | None:
        hits = self.search(f"{artist} {title}", username, search_type="track", limit=10)
        ta, tt = normalize(artist), normalize(title)
        partial = None
        for it in hits:
            it_t = normalize(str(it.get("title") or ""))
            it_a = normalize(str(it.get("artist") or ""))
            if tt and it_t == tt and ta and (ta in it_a or it_a in ta):
                return str(it.get("url") or "")
            if partial is None and tt and tt in it_t and ta and (ta in it_a or it_a in ta):
                partial = str(it.get("url") or "")
        return partial

    def _run_rip(
        self,
        url: str,
        stage_dir: Path,
        username: str,
        creds: dict,
        *,
        quality: int,
        timeout_sec: int,
        job_id: str = "",
        cancel_event: threading.Event | None = None,
    ) -> tuple[int, str, bool]:
        if not (url or "").startswith("https://"):
            return -1, "Invalid Qobuz URL", False
        rip_bin = _resolve_rip_bin()
        ram_dir = create_ephemeral_dir("dd_srip_")
        secrets_to_mask = [creds.get("user_auth_token", ""), *(creds.get("secrets") or [])]
        try:
            cfg_path = _build_ephemeral_qobuz_config(ram_dir, rip_bin, stage_dir, creds, quality=quality)
            env = build_sanitized_subprocess_env({
                "HOME": str(ram_dir),
                "XDG_CONFIG_HOME": str(ram_dir),
                "XDG_DATA_HOME": str(ram_dir),
            })
            cmd = [rip_bin, "--no-db", "--config-path", str(cfg_path), "url", url]
            return run_streaming_command(
                cmd,
                cwd=stage_dir,
                env=env,
                timeout=timeout_sec,
                username=username,
                redact_secrets_list=secrets_to_mask,
                job_id=job_id,
                cancel_event=cancel_event,
            )
        finally:
            shutil.rmtree(ram_dir, ignore_errors=True)

    def download_track(self, query: TrackQuery, outdir: Path, username: str, *, dry_run: bool = False) -> DownloadResult:
        if not self.is_available():
            return DownloadResult(ok=False, failed=True, provider=self.name, error="streamrip not installed", reason="provider_unavailable")
        creds = get_user_qobuz_creds(username)
        if not creds:
            return DownloadResult(ok=False, failed=True, provider=self.name, error="Qobuz credentials not configured", reason="auth_error")

        try:
            qobuz_url = self._find_track_url(query.artist, query.title, username)
        except PermissionError as exc:
            return DownloadResult(ok=False, failed=True, provider=self.name, error=str(exc)[:160], reason="auth_error")
        except Exception as exc:
            return DownloadResult(ok=False, failed=True, provider=self.name, error=str(exc)[:160], reason="temp_error")

        if not qobuz_url:
            return DownloadResult(ok=False, not_found=True, provider=self.name, reason="not_in_catalog")

        user_pol = get_user_lossy_policy(username)
        allow_lossy = (user_pol in ("auto", "yes"))
        pref_q = get_user_qobuz_quality(username)
        eff_q = max(2, pref_q) if user_pol == "no" else pref_q

        if dry_run:
            log_msg(f"[DRY-RUN] qobuz (q={eff_q}): {query.artist} - {query.title} ({qobuz_url}) -> {outdir}", user=username)
            return DownloadResult(ok=False, provider=self.name)

        outdir.mkdir(parents=True, exist_ok=True)
        stage = Path(tempfile.mkdtemp(prefix=".qobuz_stage_", dir=str(outdir)))
        try:
            rc, _, timed_out = self._run_rip(
                qobuz_url, stage, username, creds,
                quality=eff_q,
                timeout_sec=env_int("QOBUZ_TIMEOUT_SEC", 180),
            )
            if timed_out:
                return DownloadResult(ok=False, failed=True, provider=self.name, error="timeout")
            if rc != 0:
                return DownloadResult(ok=False, failed=True, provider=self.name, error=f"rc={rc}")

            rejected: list[str] = []
            moved = _organize_qobuz_stage(
                stage, outdir, "various",
                username=username, require_lossless=(not allow_lossy), rejected_out=rejected,
            )
            if not moved:
                if any(r.startswith("ffprobe_missing:") for r in rejected):
                    return DownloadResult(ok=False, failed=True, provider=self.name, error="ffprobe binary missing")
                if rejected and all(r.startswith("lossy_rejected:") for r in rejected):
                    return DownloadResult(
                        ok=False, failed=False, not_found=False,
                        provider=self.name,
                        error="lossless_unavailable (Qobuz returned lossy stream only)",
                        reason="policy_rejected",
                    )
                return DownloadResult(
                    ok=False, failed=True, not_found=False,
                    provider=self.name,
                    error="Audio verification failed" if rejected else "No audio file produced",
                    reason="temp_error",
                )
            return DownloadResult(ok=True, provider=self.name, downloaded_files=moved)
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
        if not self.is_available():
            return False, "streamrip (Qobuz) is not installed"
        creds = get_user_qobuz_creds(username)
        if not creds:
            return False, "Qobuz user_id / user_auth_token is not configured for this user"

        user_pol = get_user_lossy_policy(username)
        pref_q = get_user_qobuz_quality(username)
        eff_skip = bool(skip_non_lossless or user_pol == "no")
        eff_allow_lossy = False if eff_skip else (bool(allow_lossy) or user_pol == "yes" or pref_q == 1)
        eff_q = max(2, pref_q) if not eff_allow_lossy else pref_q

        outdir.mkdir(parents=True, exist_ok=True)
        stage = Path(tempfile.mkdtemp(prefix=".qobuz_stage_", dir=str(outdir)))
        try:
            rc, _, timed_out = self._run_rip(
                url, stage, username, creds,
                quality=eff_q,
                timeout_sec=env_int("QOBUZ_URL_TIMEOUT_SEC", 1800),
                job_id=job_id,
                cancel_event=cancel_event,
            )
            if cancel_event is not None and cancel_event.is_set():
                return False, "cancelled"
            if timed_out:
                return False, "timeout"
            if rc != 0:
                return False, f"rc={rc}"

            rejected: list[str] = []
            existing_kept: list[Path] = []
            moved = _organize_qobuz_stage(
                stage, outdir, target_mode, folder_name=folder_name,
                cancel_event=cancel_event, username=username,
                require_lossless=(not eff_allow_lossy),
                skip_existing_matching=bool(allow_lossy),
                existing_kept_out=existing_kept,
                rejected_out=rejected, moved_out=created_files_out,
            )
            if cancel_event is not None and cancel_event.is_set():
                return False, "cancelled"
            lossy_rej = [r for r in rejected if r.startswith("lossy_rejected:")]
            if lossy_rej and not eff_allow_lossy and not eff_skip:
                return False, f"lossless_unavailable_confirm:1:{len(lossy_rej)} track(s) available only in lossy (MP3 320)"
            total_ok = len(moved) + len(existing_kept)
            if total_ok == 0:
                if any(r.startswith("ffprobe_missing:") for r in rejected):
                    return False, "ffprobe binary missing"
                if rejected and len(lossy_rej) == len(rejected):
                    return False, "lossless_unavailable (only lossy tracks available)"
                return False, ("Downloaded files failed audio verification" if rejected else "No audio files were downloaded")
            if rejected:
                return True, f"partial:{total_ok}/{total_ok + len(rejected)}"
            return True, "ok"
        finally:
            shutil.rmtree(stage, ignore_errors=True)
