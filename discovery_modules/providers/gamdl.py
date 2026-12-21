#!/usr/bin/env python3
import contextlib
import os
import pty
import select
import shutil
import subprocess
import threading
import time
from pathlib import Path

from discovery_modules.config import SCRIPT_DIR, env_int, env_str
from discovery_modules.logger import log_debug, log_msg
from discovery_modules.providers.base import BaseProvider, DownloadResult, TrackQuery
from discovery_modules.security import get_user_state_dir

_GAMDL_PTY: dict[str, dict] = {}
_GAMDL_LOCK = threading.Lock()


def _auth_path(username: str) -> Path:
    p = get_user_state_dir(username) / "gamdl" / "apple-auth.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _gamdl_bin() -> str:
    venv_bin = SCRIPT_DIR / "venv" / "bin" / "gamdl"
    if venv_bin.is_file():
        return str(venv_bin)
    return env_str("GAMDL_BIN", "gamdl")


class GamdlProvider(BaseProvider):
    name = "gamdl"
    display_name = "Apple Music (gamdl)"
    repo_url = "https://github.com/glomatico/gamdl"
    auth_help = "Apple Account session via gamdl; password is NOT stored, only Apple device/session token in apple-auth.json."

    def is_available(self) -> bool:
        b = _gamdl_bin()
        return Path(b).is_file() or shutil.which(b) is not None

    def get_auth_status(self, username: str) -> dict:
        ap = _auth_path(username)
        ok = ap.is_file() and ap.stat().st_size > 10
        return {"authenticated": ok, "expired": False, "detail": "apple-auth.json present" if ok else "Not signed in"}

    def _base_cmd(self, username: str, outdir: Path, *, target_mode: str = "various", folder_name: str = "") -> list[str]:
        import re
        custom = re.sub(r'[\\/:*?"<>|]+', " ", (folder_name or "").strip()).strip(" .")
        dest = (outdir / custom) if custom else outdir
        dest.mkdir(parents=True, exist_ok=True)
        cmd = [
            _gamdl_bin(),
            "rip",
            "--apple-auth-path", str(_auth_path(username)),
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
        return cmd

    def _itunes_fallback_url(self, artist: str, title: str) -> str | None:
        import json, urllib.request
        from urllib.parse import urlencode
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
        target_arg = f"isrc:{query.isrcs[0]}" if query.isrcs else self._itunes_fallback_url(query.artist, query.title)
        if not target_arg:
            return DownloadResult(ok=False, not_found=True, provider=self.name)
        outdir.mkdir(parents=True, exist_ok=True)
        cmd = self._base_cmd(username, outdir) + [target_arg]
        if dry_run:
            log_msg(f"[DRY-RUN] gamdl: {query.artist} - {query.title} ({target_arg}) -> {outdir}", user=username)
            return DownloadResult(ok=False, provider=self.name)

        before = {p.resolve() for p in outdir.rglob("*") if p.is_file()}
        log_msg(f"gamdl: {query.artist} - {query.title} ({target_arg}) -> {outdir}", user=username)
        try:
            proc = subprocess.run(cmd, cwd=str(outdir), capture_output=True, text=True, timeout=env_int("YADAL_TIMEOUT_SEC", 120))
        except subprocess.TimeoutExpired:
            return DownloadResult(ok=False, failed=True, provider=self.name, error="timeout")
        if proc.returncode != 0:
            log_debug(f"gamdl output: {proc.stdout}\n{proc.stderr}", user=username)
            return DownloadResult(ok=False, failed=True, provider=self.name, error=f"rc={proc.returncode}")
        after = {p.resolve() for p in outdir.rglob("*") if p.is_file()}
        new_files = sorted(after - before)
        if not new_files:
            return DownloadResult(ok=False, not_found=True, provider=self.name)
        return DownloadResult(ok=True, provider=self.name, downloaded_files=new_files)

    def download_url(self, url: str, outdir: Path, username: str, *, target_mode: str = "various", folder_name: str = "") -> tuple[bool, str]:
        outdir.mkdir(parents=True, exist_ok=True)
        cmd = self._base_cmd(username, outdir, target_mode=target_mode, folder_name=folder_name) + [url]
        proc = subprocess.run(cmd, cwd=str(outdir), capture_output=True, text=True, timeout=900)
        for line in ((proc.stdout or "") + "\n" + (proc.stderr or "")).splitlines():
            if line.strip():
                log_msg(line.strip(), level="DL_RAW", user=username)
        if proc.returncode != 0:
            return False, (proc.stderr or proc.stdout or f"rc={proc.returncode}").strip()
        return True, "ok"


def start_pty_auth(username: str) -> dict:
    ap = _auth_path(username)
    master_fd, slave_fd = pty.openpty()
    proc = subprocess.Popen(
        [_gamdl_bin(), "auth", "--apple-auth-path", str(ap), "--sign-in-again"],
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
            state["done"] = True
            state["ok"] = proc.returncode == 0 and ap.is_file()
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
