#!/usr/bin/env python3
"""Shared streamrip helpers used by both Deezer and Qobuz providers."""
import contextlib
import json
import shutil
import threading
import tomllib
from collections.abc import Sequence
from pathlib import Path

from discovery_modules.config import SCRIPT_DIR, env_str
from discovery_modules.logger import log_msg
from discovery_modules.providers.base import (
    build_sanitized_subprocess_env,
    ensure_media_permissions,
    format_artists,
    is_valid_audio_file,
    move_file_unique_atomic,
    resolve_album_artist,
    run_cancellable_media_cmd,
    run_streaming_command,
    sanitize_path_component,
    verify_and_probe_audio,
)
from discovery_modules.security import create_ephemeral_dir

LOSSLESS_CODECS = {
    "flac", "alac", "pcm_s16le", "pcm_s24le", "pcm_s32le", "pcm_f32le", "wavpack", "ape", "tta",
}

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
quality = 4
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


def resolve_rip_bin() -> str:
    cfg = env_str("DEEZER_RIP_BIN", "")
    if cfg and Path(cfg).is_file():
        return cfg
    iso = SCRIPT_DIR / "plugins" / "streamrip" / "venv" / "bin" / "rip"
    if iso.is_file():
        return str(iso)
    found = shutil.which("rip")
    return found or (cfg or str(iso))


def resolve_streamrip_python() -> str:
    rip_bin = resolve_rip_bin()
    for name in ("python", "python3"):
        cand = Path(rip_bin).parent / name
        if cand.is_file():
            return str(cand)
    return ""


def patch_toml_section_keys(toml_text: str, updates: dict[str, dict[str, str]]) -> str:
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


def load_base_streamrip_toml(rip_bin: str) -> str:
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


def build_ephemeral_streamrip_config(
    ram_dir: Path,
    rip_bin: str,
    stage_dir: Path,
    service_section: str,
    service_updates: dict[str, str],
) -> Path:
    cfg_path = ram_dir / "config.toml"
    raw_toml = load_base_streamrip_toml(rip_bin)
    updates = {
        "downloads": {
            "folder": json.dumps(str(stage_dir)),
            "source_subdirectories": "false",
            "verify_ssl": "true",
            "concurrency": "false",
        },
        service_section: dict(service_updates),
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
    patched = patch_toml_section_keys(raw_toml, updates)
    cfg_path.write_text(patched, encoding="utf-8")
    with contextlib.suppress(OSError):
        cfg_path.chmod(0o600)
    return cfg_path


def probe_tags(fp: Path, cancel_event: threading.Event | None = None) -> dict:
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


def organize_streamrip_stage(
    stage_dir: Path,
    outdir: Path,
    target_mode: str,
    folder_name: str = "",
    *,
    provider_tag: str = "streamrip",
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
        ok_v, v_info, tags = verify_and_probe_audio(src, cancel_event=cancel_event)
        if v_info == "cancelled":
            break
        if not ok_v:
            if rejected_out is not None:
                rejected_out.append(f"{v_info}:{src.name}")
            log_msg(f"[{provider_tag}] Rejected invalid/corrupt audio '{src.name}' ({v_info})", level="WARN", user=username)
            continue
        if require_lossless and str(v_info).strip().lower() not in LOSSLESS_CODECS:
            if rejected_out is not None:
                rejected_out.append(f"lossy_rejected:{src.name}")
            log_msg(f"[{provider_tag}] Skipped lossy track '{src.name}' (codec={v_info}, strict lossless policy)", level="WARN", user=username)
            continue
        entries.append((src, tags))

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


def run_streamrip_url(
    url: str,
    stage_dir: Path,
    username: str,
    *,
    service_section: str,
    service_updates: dict[str, str],
    redact_secrets_list: Sequence[str],
    timeout_sec: int,
    job_id: str = "",
    cancel_event: threading.Event | None = None,
) -> tuple[int, str, bool]:
    if not (url or "").startswith("https://"):
        return -1, f"Invalid {service_section} URL", False
    rip_bin = resolve_rip_bin()
    ram_dir = create_ephemeral_dir("dd_srip_")
    try:
        cfg_path = build_ephemeral_streamrip_config(
            ram_dir, rip_bin, stage_dir, service_section, service_updates,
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
            redact_secrets_list=redact_secrets_list,
            job_id=job_id,
            cancel_event=cancel_event,
        )
    finally:
        shutil.rmtree(ram_dir, ignore_errors=True)
