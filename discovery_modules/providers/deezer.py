#!/usr/bin/env python3
import contextlib
import json
import re
import shutil
import subprocess
import tempfile
import threading
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from discovery_modules.config import SCRIPT_DIR, env_int, env_str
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
    run_cancellable_media_cmd,
    run_streaming_command,
    sanitize_path_component,
    verify_audio_file,
)
from discovery_modules.security import (
    create_ephemeral_dir,
    get_user_state_dir_by_id,
    read_encrypted_bytes_v3,
    write_encrypted_bytes_v3,
)

_ARL_RE = re.compile(r"^[A-Za-z0-9._-]{32,512}$")


def _require_uid(identifier: str) -> str:
    uid = resolve_user_id(identifier)
    if not uid:
        raise ValueError(f"Unknown user identity: {identifier!r}")
    return uid


def _resolve_rip_bin() -> str:
    cfg = env_str("DEEZER_RIP_BIN", "")
    if cfg and Path(cfg).is_file():
        return cfg
    iso = SCRIPT_DIR / "plugins" / "streamrip" / "venv" / "bin" / "rip"
    if iso.is_file():
        return str(iso)
    found = shutil.which("rip")
    return found or (cfg or str(iso))


def get_user_arl(identifier: str) -> str:
    uid = resolve_user_id(identifier)
    if not uid:
        return ""
    af = get_user_state_dir_by_id(uid) / "deezer_arl.enc"
    if not af.is_file():
        return ""
    return read_encrypted_bytes_v3(af, user_id=uid).decode("utf-8", errors="replace").strip()


def save_user_arl(identifier: str, raw_arl: str) -> tuple[bool, dict | str]:
    arl = (raw_arl or "").strip()
    if not arl:
        clear_user_arl(identifier)
        return True, {"cleared": True}
    if not _ARL_RE.fullmatch(arl):
        return False, "Invalid Deezer ARL format (expected 32..512 alphanumeric/hex characters)."
    ok_v, info_or_err = verify_arl(arl)
    if not ok_v:
        return False, str(info_or_err)
    uid = _require_uid(identifier)
    af = get_user_state_dir_by_id(uid) / "deezer_arl.enc"
    write_encrypted_bytes_v3(af, arl.encode("utf-8"), user_id=uid)
    return True, info_or_err


def clear_user_arl(identifier: str) -> None:
    uid = resolve_user_id(identifier)
    if not uid:
        return
    af = get_user_state_dir_by_id(uid) / "deezer_arl.enc"
    with contextlib.suppress(OSError):
        af.unlink(missing_ok=True)


def get_user_lossy_policy(identifier: str) -> str:
    uid = resolve_user_id(identifier) if identifier else ""
    if not uid:
        return "yes"
    val = get_setting(f"deezer_lossy_policy:{uid}", "yes").strip().lower()
    return val if val in ("yes", "no") else "yes"


def set_user_lossy_policy(identifier: str, policy: str) -> str:
    val = (policy or "yes").strip().lower()
    if val not in ("yes", "no"):
        raise ValueError("Deezer lossy policy must be 'yes' or 'no'")
    uid = _require_uid(identifier)
    set_setting(f"deezer_lossy_policy:{uid}", val)
    return val


def verify_arl(arl: str) -> tuple[bool, dict | str]:
    tok = (arl or "").strip()
    if not tok:
        return False, "Deezer ARL is not configured."
    url = "https://www.deezer.com/ajax/gw-light.php?method=deezer.getUserData&input=3&api_version=1.0&api_token="
    req = urllib.request.Request(
        url,
        data=b"{}",
        headers={
            "Cookie": f"arl={tok}",
            "Content-Type": "application/json",
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            doc = json.loads(resp.read(1024 * 1024).decode("utf-8", errors="replace"))
    except Exception as exc:
        return False, f"Deezer API unreachable: {redact_secrets(str(exc), [tok])[:120]}"

    res = (doc or {}).get("results") or {}
    user = res.get("USER") or {}
    uid = int(user.get("USER_ID") or 0)
    if uid <= 0:
        return False, "Deezer rejected ARL cookie (invalid or expired)."
    opts = user.get("OPTIONS") or {}
    lossless = bool(opts.get("web_lossless") or opts.get("mobile_lossless") or opts.get("lossless"))
    country = str(res.get("COUNTRY") or "").strip().upper()
    name = str(user.get("BLOG_NAME") or "").strip()
    return True, {"user_id": uid, "name": name, "country": country, "lossless": lossless}


def _patch_toml_section_keys(toml_text: str, updates: dict[str, dict[str, str]]) -> str:
    """Safely updates existing keys inside [section] blocks of streamrip's generated config.toml."""
    out: list[str] = []
    cur_sec = ""
    pending = {sec: dict(kv) for sec, kv in updates.items()}

    def _flush_missing(sec_name: str) -> None:
        if sec_name in pending and pending[sec_name]:
            if sec_name in ("downloads", "deezer", "qobuz"):
                for k, v in pending[sec_name].items():
                    out.append(f"{k} = {v}")
            pending[sec_name].clear()

    for line in toml_text.splitlines():
        st = line.strip()
        if st.startswith("[") and st.endswith("]") and not st.startswith("[["):
            if cur_sec:
                _flush_missing(cur_sec)
            cur_sec = st[1:-1].strip()
            out.append(line)
            continue
        if cur_sec == "deezer" and "=" in st and not st.startswith("#"):
            k_chk = st.split("=", 1)[0].strip()
            if k_chk not in ("quality", "arl", "use_deezloader", "deezloader_warnings"):
                continue
        if cur_sec == "qobuz" and "=" in st and not st.startswith("#"):
            k_chk = st.split("=", 1)[0].strip()
            if k_chk not in ("quality", "download_booklets", "use_auth_token", "email_or_userid", "password_or_token", "app_id", "secrets"):
                continue
        if cur_sec in pending and "=" in st and not st.startswith("#"):
            key_name = st.split("=", 1)[0].strip()
            if key_name in pending[cur_sec]:
                out.append(f"{key_name} = {pending[cur_sec].pop(key_name)}")
                continue
        out.append(line)
    if cur_sec:
        _flush_missing(cur_sec)
    for sec_name, rem in pending.items():
        if rem:
            out.append(f"\n[{sec_name}]")
            for k, v in rem.items():
                out.append(f"{k} = {v}")
    res = "\n".join(out).rstrip() + "\n"
    tomllib.loads(res)
    return res


DEFAULT_STREAMRIP_CONFIG_TOML = """
[downloads]
folder = "/tmp"
source_subdirectories = false
concurrency = false
max_connections = 6
requests_per_minute = 60
threads = 4
verify_ssl = true

[deezer]
quality = 2
arl = ""
use_deezloader = false
deezloader_warnings = false

[qobuz]
quality = 3
download_booklets = false
use_auth_token = true
email_or_userid = ""
password_or_token = ""
app_id = ""
secrets = []

[database]
downloads_enabled = false
failed_downloads_enabled = false

[conversion]
enabled = false

[metadata]
set_playlist_to_album = false

[cli]
progress_bars = false

[qobuz_filters]
extras = false

[misc]
check_for_updates = false
"""


def _load_base_streamrip_toml(rip_bin: str) -> str:
    """Reads default config template from the isolated streamrip package, falling back to verified constant."""
    with contextlib.suppress(Exception):
        venv_dir = Path(rip_bin).resolve().parent.parent
        for cand in venv_dir.glob("lib/python*/site-packages/streamrip/**/config.toml"):
            if cand.is_file() and cand.stat().st_size > 50:
                text = cand.read_text(encoding="utf-8", errors="replace")
                if "downloads" in text:
                    return text
        for cand in venv_dir.glob("lib/python*/site-packages/streamrip/**/*.toml"):
            if cand.is_file() and cand.stat().st_size > 50:
                text = cand.read_text(encoding="utf-8", errors="replace")
                if "downloads" in text and "deezer" in text:
                    return text
    return DEFAULT_STREAMRIP_CONFIG_TOML


def _build_ephemeral_streamrip_config(
    ram_dir: Path,
    rip_bin: str,
    stage_dir: Path,
    arl: str,
    *,
    has_lossless: bool,
    allow_lossy: bool,
) -> Path:
    cfg_path = ram_dir / "config.toml"
    raw_toml = _load_base_streamrip_toml(rip_bin)
    # Streamrip Deezer: 2 = FLAC (requires paid HiFi), 1 = MP3 320 kbps (free accounts)
    target_quality = "2" if (has_lossless and not (allow_lossy and not has_lossless)) else "1"
    updates = {
        "downloads": {
            "folder": json.dumps(str(stage_dir)),
            "source_subdirectories": "false",
            "verify_ssl": "true",
            "concurrency": "false",
        },
        "deezer": {
            "quality": target_quality,
            "arl": json.dumps(arl),
            "use_deezloader": "false",
            "deezloader_warnings": "false",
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


_LOSSLESS_CODECS = {"flac", "alac", "pcm_s16le", "pcm_s24le", "pcm_s32le", "pcm_f32le", "wavpack", "ape", "tta"}


def _organize_deezer_stage(
    stage_dir: Path,
    outdir: Path,
    target_mode: str,
    folder_name: str = "",
    *,
    cancel_event: threading.Event | None = None,
    username: str = "",
    require_lossless: bool = False,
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
            log_msg(f"[deezer] Rejected invalid/corrupt audio '{src.name}' ({v_info})", level="WARN", user=username)
            continue
        if require_lossless and str(v_info).strip().lower() not in _LOSSLESS_CODECS:
            if rejected_out is not None:
                rejected_out.append(f"lossy_rejected:{src.name}")
            log_msg(f"[deezer] Skipped lossy track '{src.name}' (codec={v_info}, strict lossless policy)", level="WARN", user=username)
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

        dst = move_file_unique_atomic(src, dst_dir, base_stem, src.suffix)
        ensure_media_permissions(dst)
        if is_valid_audio_file(dst):
            r_dst = dst.resolve()
            moved.append(r_dst)
            if moved_out is not None:
                moved_out.append(r_dst)
    return moved


class DeezerProvider(BaseProvider):
    name = "deezer"
    display_name = "Deezer (streamrip)"
    repo_url = "https://github.com/nathom/streamrip"
    auth_help = "Deezer ARL cookie (encrypted per user, passed via ephemeral /dev/shm config.toml)."

    def is_available(self) -> bool:
        b = _resolve_rip_bin()
        return Path(b).is_file() or shutil.which("rip") is not None

    def get_auth_status(self, username: str) -> dict:
        arl = get_user_arl(username)
        return {
            "authenticated": bool(arl),
            "expired": False,
            "detail": "ARL encrypted" if arl else "Not linked",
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
        endpoint = "search/album" if stype == "album" else "search/track"
        url = f"https://api.deezer.com/{endpoint}?{urllib.parse.urlencode({'q': q, 'limit': lim})}"
        req = urllib.request.Request(url, headers={"User-Agent": "DailyDiscovery", "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=12) as resp:
            doc = json.loads(resp.read(2 * 1024 * 1024).decode("utf-8", errors="replace"))
        if isinstance(doc, dict) and doc.get("error"):
            raise RuntimeError(f"Deezer search API error: {doc['error']}")
        items = (doc or {}).get("data") or []
        results: list[dict] = []
        for it in items[:lim]:
            if not isinstance(it, dict):
                continue
            iid = it.get("id")
            if not iid:
                continue
            art_obj = it.get("artist") if isinstance(it.get("artist"), dict) else {}
            artist_str = str(art_obj.get("name") or "").strip()
            if stype == "album":
                yr = str(it.get("release_date") or "")[:4]
                results.append({
                    "provider": self.name,
                    "kind": "album",
                    "artist": artist_str,
                    "album": str(it.get("title") or "").strip(),
                    "title": "",
                    "year": yr if yr.isdigit() else "",
                    "url": f"https://www.deezer.com/album/{iid}",
                })
            else:
                alb_obj = it.get("album") if isinstance(it.get("album"), dict) else {}
                yr = str(alb_obj.get("release_date") or "")[:4]
                results.append({
                    "provider": self.name,
                    "kind": "track",
                    "artist": artist_str,
                    "album": str(alb_obj.get("title") or "").strip(),
                    "title": str(it.get("title") or "").strip(),
                    "year": yr if yr.isdigit() else "",
                    "url": f"https://www.deezer.com/track/{iid}",
                })
        return results

    def _find_track_url(self, artist: str, title: str, isrcs: list[str] | None) -> str | None:
        for code in (isrcs or []):
            clean_c = str(code or "").strip().upper()
            if not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{3}\d{7}", clean_c):
                continue
            url = f"https://api.deezer.com/track/isrc:{urllib.parse.quote(clean_c, safe='')}"
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "DailyDiscovery"}), timeout=10) as resp:
                    doc = json.loads(resp.read(512 * 1024).decode("utf-8", errors="replace"))
                if isinstance(doc, dict) and doc.get("id") and not doc.get("error"):
                    return f"https://www.deezer.com/track/{doc['id']}"
            except Exception:
                continue

        q_url = f"https://api.deezer.com/search/track?{urllib.parse.urlencode({'q': f'{artist} {title}', 'limit': 10})}"
        try:
            with urllib.request.urlopen(urllib.request.Request(q_url, headers={"User-Agent": "DailyDiscovery"}), timeout=10) as resp:
                doc = json.loads(resp.read(1024 * 1024).decode("utf-8", errors="replace"))
        except Exception:
            return None
        ta, tt = normalize(artist), normalize(title)
        exact_id = None
        partial_id = None
        for it in ((doc or {}).get("data") or [])[:10]:
            if not isinstance(it, dict) or not it.get("id"):
                continue
            it_t = normalize(str(it.get("title") or ""))
            it_a = normalize(str((it.get("artist") or {}).get("name") or ""))
            if tt and it_t == tt and ta and (ta in it_a or it_a in ta):
                exact_id = it["id"]
                break
            if partial_id is None and tt and tt in it_t and ta and (ta in it_a or it_a in ta):
                partial_id = it["id"]
        chosen = exact_id or partial_id
        return f"https://www.deezer.com/track/{chosen}" if chosen else None

    def _run_rip(
        self,
        url: str,
        stage_dir: Path,
        username: str,
        arl: str,
        *,
        has_lossless: bool,
        allow_lossy: bool,
        timeout_sec: int,
        job_id: str = "",
        cancel_event: threading.Event | None = None,
    ) -> tuple[int, str, bool]:
        rip_bin = _resolve_rip_bin()
        ram_dir = create_ephemeral_dir("dd_srip_")
        try:
            cfg_path = _build_ephemeral_streamrip_config(
                ram_dir, rip_bin, stage_dir, arl, has_lossless=has_lossless, allow_lossy=allow_lossy,
            )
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
                redact_secrets_list=[arl],
                job_id=job_id,
                cancel_event=cancel_event,
            )
        finally:
            shutil.rmtree(ram_dir, ignore_errors=True)

    def download_track(self, query: TrackQuery, outdir: Path, username: str, *, dry_run: bool = False) -> DownloadResult:
        if not self.is_available():
            return DownloadResult(ok=False, failed=True, provider=self.name, error="streamrip not installed", reason="provider_unavailable")
        arl = get_user_arl(username)
        if not arl:
            return DownloadResult(ok=False, failed=True, provider=self.name, error="Deezer ARL not configured", reason="auth_error")

        deezer_url = self._find_track_url(query.artist, query.title, query.isrcs)
        if not deezer_url:
            return DownloadResult(ok=False, not_found=True, provider=self.name, reason="not_in_catalog")

        if dry_run:
            log_msg(f"[DRY-RUN] deezer: {query.artist} - {query.title} ({deezer_url}) -> {outdir}", user=username)
            return DownloadResult(ok=False, provider=self.name)

        ok_acc, acc_info = verify_arl(arl)
        if not ok_acc:
            err_s = str(acc_info or "Deezer verification failed")
            is_auth = ("rejected ARL" in err_s) or ("not configured" in err_s)
            return DownloadResult(
                ok=False,
                failed=True,
                provider=self.name,
                error=err_s[:160],
                reason="auth_error" if is_auth else "temp_error",
            )
        has_lossless = bool(isinstance(acc_info, dict) and acc_info.get("lossless"))
        allow_lossy = (get_user_lossy_policy(username) == "yes")
        if not has_lossless and not allow_lossy:
            return DownloadResult(
                ok=False, failed=False, not_found=False,
                provider=self.name,
                error="lossless_unavailable (Deezer account has no HiFi subscription and lossy fallback is disabled)",
                reason="policy_rejected",
            )

        outdir.mkdir(parents=True, exist_ok=True)
        stage = Path(tempfile.mkdtemp(prefix=".deezer_stage_", dir=str(outdir)))
        try:
            rc, _, timed_out = self._run_rip(
                deezer_url, stage, username, arl,
                has_lossless=has_lossless,
                allow_lossy=allow_lossy,
                timeout_sec=env_int("DEEZER_TIMEOUT_SEC", 180),
            )
            if timed_out:
                return DownloadResult(ok=False, failed=True, provider=self.name, error="timeout")
            if rc != 0:
                return DownloadResult(ok=False, failed=True, provider=self.name, error=f"rc={rc}")

            rejected: list[str] = []
            moved = _organize_deezer_stage(
                stage, outdir, "various",
                username=username, require_lossless=(not allow_lossy), rejected_out=rejected,
            )
            if not moved:
                if any(r.startswith("ffprobe_missing:") for r in rejected):
                    return DownloadResult(ok=False, failed=True, provider=self.name, error="ffprobe binary missing")
                if rejected and all(r.startswith("lossy_rejected:") for r in rejected):
                    return DownloadResult(
                        ok=False,
                        failed=False,
                        not_found=False,
                        provider=self.name,
                        error="lossless_unavailable (Deezer returned lossy stream only)",
                        reason="policy_rejected",
                    )
                return DownloadResult(
                    ok=False,
                    failed=True,
                    not_found=False,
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
            return False, "streamrip (Deezer) is not installed"
        arl = get_user_arl(username)
        if not arl:
            return False, "Deezer ARL is not configured for this user"

        ok_acc, acc_info = verify_arl(arl)
        if not ok_acc:
            return False, str(acc_info or "Deezer ARL verification failed")[:160]
        has_lossless = bool(isinstance(acc_info, dict) and acc_info.get("lossless"))
        pol_yes = (get_user_lossy_policy(username) == "yes")
        eff_allow_lossy = False if skip_non_lossless else (allow_lossy or pol_yes)
        if not has_lossless and not eff_allow_lossy:
            return False, "lossless_unavailable (Deezer account has no HiFi subscription and lossy fallback is disabled)"

        outdir.mkdir(parents=True, exist_ok=True)
        stage = Path(tempfile.mkdtemp(prefix=".deezer_stage_", dir=str(outdir)))
        try:
            rc, _, timed_out = self._run_rip(
                url, stage, username, arl,
                has_lossless=has_lossless,
                allow_lossy=eff_allow_lossy,
                timeout_sec=env_int("DEEZER_URL_TIMEOUT_SEC", 1800),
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
            moved = _organize_deezer_stage(
                stage, outdir, target_mode, folder_name=folder_name,
                cancel_event=cancel_event, username=username,
                require_lossless=(not eff_allow_lossy),
                rejected_out=rejected, moved_out=created_files_out,
            )
            if cancel_event is not None and cancel_event.is_set():
                return False, "cancelled"
            if not moved:
                if any(r.startswith("ffprobe_missing:") for r in rejected):
                    return False, "ffprobe binary missing"
                if rejected and all(r.startswith("lossy_rejected:") for r in rejected):
                    return False, "lossless_unavailable (only lossy tracks available)"
                return False, ("Downloaded files failed audio verification" if rejected else "No audio files were downloaded")
            if rejected:
                return True, f"partial:{len(moved)}/{len(moved) + len(rejected)}"
            return True, "ok"
        finally:
            shutil.rmtree(stage, ignore_errors=True)
