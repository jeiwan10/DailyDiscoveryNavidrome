#!/usr/bin/env python3
import contextlib
import json
import os
import pty
import re
import select
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlencode

from discovery_modules.config import SCRIPT_DIR, env_int, env_str
from discovery_modules.logger import log_msg
from discovery_modules.providers.base import (
    BaseProvider,
    DownloadResult,
    TrackQuery,
    is_valid_audio_file,
    run_streaming_command,
)
from discovery_modules.security import ephemeral_decrypted_file, get_user_state_dir, write_encrypted_bytes

_GAMDL_PTY: dict[str, dict] = {}
_GAMDL_LOCK = threading.Lock()


def _enc_auth_path(username: str) -> Path:
    return get_user_state_dir(username) / "gamdl_auth.enc"


def _gamdl_bin() -> str:
    venv_bin = SCRIPT_DIR / "venv" / "bin" / "gamdl"
    if venv_bin.is_file():
        return str(venv_bin)
    return env_str("GAMDL_BIN", "gamdl")


class GamdlProvider(BaseProvider):
    name = "gamdl"
    display_name = "Apple Music (gamdl)"
    repo_url = "https://github.com/glomatico/gamdl"
    auth_help = "Apple Account session via gamdl; password is NOT stored, session is encrypted per user."

    def is_available(self) -> bool:
        b = _gamdl_bin()
        return Path(b).is_file() or shutil.which(b) is not None

    def get_auth_status(self, username: str) -> dict:
        ap = _enc_auth_path(username)
        ok = ap.is_file() and ap.stat().st_size > 10
        return {"authenticated": ok, "expired": False, "detail": "apple-auth encrypted" if ok else "Not signed in"}

    def _base_cmd(self, auth_file: Path, outdir: Path, *, target_mode: str = "various", folder_name: str = "") -> tuple[list[str], Path]:
        custom = re.sub(r'[\\/:*?"<>|]+', " ", (folder_name or "").strip()).strip(" .")
        dest = (outdir / custom) if custom else outdir
        dest.mkdir(parents=True, exist_ok=True)
        cmd = [
            _gamdl_bin(),
            "rip",
            "--apple-auth-path", str(auth_file),
            "--output-dir", str(dest),
            "--song-codec-priority", env_str("GAMDL_CODEC_PRIORITY", "alac,aac"),
            "--drm-fallback", env_str("GAMDL_DRM_FALLBACK", "auto"),
            "--no-progress",
        ]
        if custom or target_mode in ("various", "single"):
            cmd.extend([
                "--album-folder-template", "",
                "--compilation-folder-template", "",
                "--no-album-folder-template", "",
                "--single-disc-file-template", "{artist} - {title}",
                "--multi-disc-file-template", "{artist} - {title}",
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
        return cmd, dest

    def _itunes_fallback_url(self, artist: str, title: str) -> str | None:
        from discovery_modules.providers.yadal import normalize

        url = f"https://itunes.apple.com/search?{urlencode({'term': f'{artist} {title}', 'entity': 'song', 'limit': 5})}"
        try:
            with urllib.request.urlopen(url, timeout=10) as resp:
                items = json.loads(resp.read().decode("utf-8", errors="replace")).get("results") or []
            ta, tt = normalize(artist), normalize(title)
            for it in items:
                if tt in normalize(it.get("trackName") or "") and ta in normalize(it.get("artistName") or ""):
                    return it.get("trackViewUrl")
        except Exception:
            pass
        return None

    def download_track(self, query: TrackQuery, outdir: Path, username: str, *, dry_run: bool = False) -> DownloadResult:
        enc_p = _enc_auth_path(username)
        if not enc_p.is_file():
            return DownloadResult(ok=False, failed=True, provider=self.name, error="Apple auth not configured")
        target_arg = f"isrc:{query.isrcs[0]}" if query.isrcs else self._itunes_fallback_url(query.artist, query.title)
        if not target_arg:
            return DownloadResult(ok=False, not_found=True, provider=self.name)
        outdir.mkdir(parents=True, exist_ok=True)
        if dry_run:
            log_msg(f"[DRY-RUN] gamdl: {query.artist} - {query.title} ({target_arg}) -> {outdir}", user=username)
            return DownloadResult(ok=False, provider=self.name)

        before = {p.resolve() for p in outdir.rglob("*") if is_valid_audio_file(p)}
        log_msg(f"gamdl: {query.artist} - {query.title} ({target_arg}) -> {outdir}", user=username)
        try:
            with ephemeral_decrypted_file(enc_p, username, "apple-auth.json", write_back=True) as auth_tmp:
                base_cmd, _ = self._base_cmd(auth_tmp, outdir, target_mode="various")
                cmd = base_cmd + [target_arg]
                rc, _, timed_out = run_streaming_command(
                    cmd,
                    cwd=outdir,
                    timeout=env_int("YADAL_TIMEOUT_SEC", 120),
                    username=username,
                )
        except OSError as exc:
            return DownloadResult(ok=False, failed=True, provider=self.name, error=str(exc))

        if timed_out:
            return DownloadResult(ok=False, failed=True, provider=self.name, error="timeout")
        if rc != 0:
            return DownloadResult(ok=False, failed=True, provider=self.name, error=f"rc={rc}")

        after = {p.resolve() for p in outdir.rglob("*") if is_valid_audio_file(p)}
        new_files = sorted(after - before)
        if not new_files:
            log_msg(f"[gamdl] Exited 0 but no audio file appeared for {query.artist} - {query.title}", level="WARN", user=username)
            return DownloadResult(ok=False, failed=True, not_found=False, provider=self.name, error="No audio file produced")
        return DownloadResult(ok=True, provider=self.name, downloaded_files=new_files)

    def download_url(self, url: str, outdir: Path, username: str, *, target_mode: str = "various", folder_name: str = "") -> tuple[bool, str]:
        enc_p = _enc_auth_path(username)
        if not enc_p.is_file():
            return False, "Apple Music session not configured for this user"
        outdir.mkdir(parents=True, exist_ok=True)
        started_at = time.time()
        try:
            with ephemeral_decrypted_file(enc_p, username, "apple-auth.json", write_back=True) as auth_tmp:
                base_cmd, dest = self._base_cmd(auth_tmp, outdir, target_mode=target_mode, folder_name=folder_name)
                before = {p.resolve() for p in dest.rglob("*") if is_valid_audio_file(p)}
                cmd = base_cmd + [url]
                rc, output, timed_out = run_streaming_command(
                    cmd,
                    cwd=dest,
                    timeout=900,
                    username=username,
                )
        except OSError as exc:
            return False, str(exc)

        if timed_out:
            return False, "timeout (900s)"
        if rc != 0:
            return False, output.strip() or f"rc={rc}"

        after = {p.resolve() for p in dest.rglob("*") if is_valid_audio_file(p)}
        new_files = after - before
        fresh_existing = [p for p in after if p.stat().st_mtime >= started_at - 2.0]
        if not new_files and not (target_mode != "zip" and fresh_existing):
            return False, "No audio files were downloaded"
        return True, "ok"


def start_pty_auth(username: str) -> dict:
    shm_root = Path("/dev/shm")
    base_dir = str(shm_root) if (shm_root.is_dir() and os.access(shm_root, os.W_OK)) else None
    tmp_dir = Path(tempfile.mkdtemp(prefix="dd_gamdl_auth_", dir=base_dir))
    os.chmod(tmp_dir, 0o700)
    ap_tmp = tmp_dir / "apple-auth.json"
    enc_p = _enc_auth_path(username)

    master_fd, slave_fd = pty.openpty()
    proc = subprocess.Popen(
        [_gamdl_bin(), "auth", "--apple-auth-path", str(ap_tmp), "--sign-in-again"],
        stdin=slave_fd,
        stdout=slave_fd,
        stderr=slave_fd,
        close_fds=True,
    )
    os.close(slave_fd)
    state = {"proc": proc, "fd": master_fd, "output": "", "done": False, "ok": False}

    def reader() -> None:
        try:
            while True:
                r, _, _ = select.select([master_fd], [], [], 0.5)
                if r:
                    try:
                        chunk = os.read(master_fd, 4096).decode("utf-8", errors="replace")
                    except OSError:
                        break
                    if not chunk:
                        break
                    state["output"] += chunk
                if proc.poll() is not None:
                    break
        finally:
            with contextlib.suppress(OSError):
                os.close(master_fd)
            if proc.returncode == 0 and ap_tmp.is_file() and ap_tmp.stat().st_size > 10:
                write_encrypted_bytes(enc_p, ap_tmp.read_bytes(), username=username)
                state["ok"] = True
            else:
                state["ok"] = False
            state["done"] = True
            shutil.rmtree(tmp_dir, ignore_errors=True)

    with _GAMDL_LOCK:
        _GAMDL_PTY[username] = state
    threading.Thread(target=reader, daemon=True).start()
    time.sleep(0.8)
    return get_pty_status(username)


def send_pty_input(username: str, text: str) -> dict:
    with _GAMDL_LOCK:
        st = _GAMDL_PTY.get(username)
    if not st or st["done"]:
        return get_pty_status(username)
    with contextlib.suppress(OSError):
        os.write(st["fd"], (text + "\n").encode("utf-8"))
    time.sleep(1.0)
    return get_pty_status(username)


def get_pty_status(username: str) -> dict:
    with _GAMDL_LOCK:
        st = _GAMDL_PTY.get(username)
    if not st:
        return {"active": False, "done": True, "ok": False, "output": ""}
    return {"active": not st["done"], "done": st["done"], "ok": st["ok"], "output": st["output"][-3000:]}