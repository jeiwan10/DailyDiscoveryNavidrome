#!/usr/bin/env python3
import contextlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

from discovery_modules.config import env_int, env_str
from discovery_modules.logger import log_msg
from discovery_modules.providers.base import (
    AUDIO_EXTS,
    BaseProvider,
    DownloadResult,
    TrackQuery,
    is_valid_audio_file,
    run_streaming_command,
)
from discovery_modules.security import decrypt_secret, encrypt_secret, get_user_state_dir

_YM_AUTH_FLOWS: dict[str, dict] = {}
_YM_LOCK = threading.Lock()


def _token_file(username: str) -> Path:
    return get_user_state_dir(username) / "yamdl_token.enc"


def get_user_token(username: str) -> str:
    tf = _token_file(username)
    if not tf.is_file():
        return ""
    return decrypt_secret(tf.read_text(encoding="utf-8", errors="replace").strip(), username=username)


def save_user_token(username: str, token: str) -> None:
    tf = _token_file(username)
    tf.parent.mkdir(parents=True, exist_ok=True)
    tf.write_text(encrypt_secret(token.strip(), username=username), encoding="utf-8")
    with contextlib.suppress(OSError):
        tf.chmod(0o600)


def start_device_auth(username: str) -> dict:
    from yandex_music import Client

    state = {"active": True, "done": False, "ok": False, "verification_url": "", "user_code": "", "error": ""}
    with _YM_LOCK:
        _YM_AUTH_FLOWS[username] = state

    def on_code(code) -> None:
        state["verification_url"] = getattr(code, "verification_url", "") or ""
        state["user_code"] = getattr(code, "user_code", "") or ""

    def worker() -> None:
        try:
            client = Client()
            token_obj = client.device_auth(on_code=on_code)
            access_token = getattr(token_obj, "access_token", "") or ""
            if access_token:
                save_user_token(username, access_token)
                state["ok"] = True
            else:
                state["error"] = "Empty access_token"
        except Exception as exc:
            state["error"] = str(exc)
        finally:
            state["active"] = False
            state["done"] = True

    threading.Thread(target=worker, daemon=True).start()
    for _ in range(20):
        if state["user_code"] or state["done"]:
            break
        time.sleep(0.25)
    return dict(state)


def get_device_auth_status(username: str) -> dict:
    with _YM_LOCK:
        st = _YM_AUTH_FLOWS.get(username)
    return dict(st) if st else {"active": False, "done": True, "ok": False, "verification_url": "", "user_code": "", "error": ""}


def _clean_part(val: str, fallback: str = "Unknown") -> str:
    s = re.sub(r'[\\/:*?"<>|]+', " ", (val or "").strip())
    return re.sub(r"\s+", " ", s).strip(" .")[:140] or fallback


def _probe_tags(fp: Path) -> dict:
    try:
        r = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", str(fp)],
            capture_output=True, text=True, timeout=10,
        )
        if r.returncode == 0 and r.stdout.strip():
            tags = (json.loads(r.stdout).get("format") or {}).get("tags") or {}
            return {k.lower(): str(v).strip() for k, v in tags.items() if v}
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


def _organize_yamdl_stage(stage_dir: Path, outdir: Path, target_mode: str, folder_name: str = "") -> list[Path]:
    for junk in stage_dir.rglob("dl_logs.txt"):
        with contextlib.suppress(OSError):
            junk.unlink()

    files = [p for p in sorted(stage_dir.rglob("*")) if p.is_file() and p.suffix.lower() in AUDIO_EXTS and p.stat().st_size > 0]
    moved: list[Path] = []
    custom_dir = _clean_part(folder_name, "") if folder_name.strip() else ""

    for src in files:
        tags = _probe_tags(src)
        artist = _clean_part(tags.get("album_artist") or tags.get("artist") or "", "Unknown Artist")
        album = _clean_part(tags.get("album") or "", "Unknown Album")
        title = _clean_part(tags.get("title") or src.stem, src.stem)
        trk_raw = (tags.get("track") or "").split("/")[0].strip()
        trk_prefix = f"{int(trk_raw):02d} " if trk_raw.isdigit() else ""

        if custom_dir:
            dst_dir = outdir / custom_dir
            base_stem = f"{trk_prefix}{artist} - {title}"
        elif target_mode in ("various", "single"):
            dst_dir = outdir
            base_stem = f"{artist} - {title}"
        elif target_mode in ("various_albums", "zip", "album"):
            dst_dir = outdir / f"{artist} - {album}"
            base_stem = f"{trk_prefix}{title}"
        else:
            dst_dir = outdir / artist / f"{artist} - {album}"
            base_stem = f"{trk_prefix}{title}"

        dst = _reserve_unique_destination(dst_dir, base_stem, src.suffix)
        try:
            shutil.move(str(src), str(dst))
        except Exception:
            with contextlib.suppress(OSError):
                if dst.exists() and dst.stat().st_size == 0:
                    dst.unlink()
            raise
        if is_valid_audio_file(dst):
            moved.append(dst.resolve())
    return moved


class YamdlProvider(BaseProvider):
    name = "yamdl"
    display_name = "Yandex Music (yamdl)"
    repo_url = "https://github.com/Stmol/yandex-music-downloader"
    auth_help = "OAuth Device Flow via yandex-music-api (MarshalX/yandex-music-api). Token is encrypted per user."

    def is_available(self) -> bool:
        bin_path = env_str("YAMDL_BIN", "/usr/local/bin/yamdl")
        return Path(bin_path).is_file() or shutil.which("yamdl") is not None

    def get_auth_status(self, username: str) -> dict:
        tok = get_user_token(username)
        return {"authenticated": bool(tok), "expired": False, "detail": "OAuth token encrypted" if tok else "Not linked"}

    def _find_track_url(self, artist: str, title: str, token: str) -> str | None:
        from yandex_music import Client
        from discovery_modules.providers.yadal import normalize

        client = Client(token).init()
        res = client.search(f"{artist} {title}", type_="track")
        if not res or not res.tracks or not res.tracks.results:
            return None
        ta, tt = normalize(artist), normalize(title)
        chosen = None
        for trk in res.tracks.results[:10]:
            it = normalize(trk.title or "")
            ia = " ".join(normalize(a.name or "") for a in (trk.artists or []))
            if tt and tt in it and ta and ta in ia:
                chosen = trk
                break
        if not chosen:
            return None
        if chosen.albums:
            return f"https://music.yandex.ru/album/{chosen.albums[0].id}/track/{chosen.id}"
        return f"https://music.yandex.ru/track/{chosen.id}"

    def download_track(self, query: TrackQuery, outdir: Path, username: str, *, dry_run: bool = False) -> DownloadResult:
        token = get_user_token(username)
        if not token:
            return DownloadResult(ok=False, failed=True, provider=self.name, error="No Yandex token")
        try:
            url = self._find_track_url(query.artist, query.title, token)
        except Exception as exc:
            return DownloadResult(ok=False, failed=True, provider=self.name, error=f"YM search error: {exc}")
        if not url:
            return DownloadResult(ok=False, not_found=True, provider=self.name)

        bin_path = env_str("YAMDL_BIN", "/usr/local/bin/yamdl")
        fmt = env_str("YAMDL_FORMAT", "flac")
        outdir.mkdir(parents=True, exist_ok=True)
        if dry_run:
            log_msg(f"[DRY-RUN] yamdl: {query.artist} - {query.title} ({url}) -> {outdir}", user=username)
            return DownloadResult(ok=False, provider=self.name)

        stage = outdir / f".yamdl_stage_{int(time.time())}_{os.getpid()}"
        stage.mkdir(parents=True, exist_ok=True)
        try:
            cmd = [bin_path, "download", "--token", token, "--link", url, "--format", fmt, "--output", str(stage)]
            proxy = env_str("YAMDL_PROXY", "")
            if proxy:
                cmd.extend(["--proxy", proxy])
            log_msg(f"yamdl: {query.artist} - {query.title} ({url}) -> {outdir}", user=username)
            try:
                rc, _, timed_out = run_streaming_command(
                    cmd,
                    cwd=stage,
                    timeout=env_int("YADAL_TIMEOUT_SEC", 120),
                    username=username,
                )
            except OSError as exc:
                return DownloadResult(ok=False, failed=True, provider=self.name, error=str(exc))

            if timed_out:
                return DownloadResult(ok=False, failed=True, provider=self.name, error="timeout")
            if rc != 0:
                return DownloadResult(ok=False, failed=True, provider=self.name, error=f"rc={rc}")

            moved = _organize_yamdl_stage(stage, outdir, "various")
            if not moved:
                log_msg(f"[yamdl] Exited 0 but no audio file appeared for {query.artist} - {query.title}", level="WARN", user=username)
                return DownloadResult(ok=False, failed=True, not_found=False, provider=self.name, error="No audio file produced")
            return DownloadResult(ok=True, provider=self.name, downloaded_files=moved)
        finally:
            shutil.rmtree(stage, ignore_errors=True)

    def download_url(self, url: str, outdir: Path, username: str, *, target_mode: str = "various", folder_name: str = "") -> tuple[bool, str]:
        token = get_user_token(username)
        if not token:
            return False, "Yandex Music token not configured for this user"
        bin_path = env_str("YAMDL_BIN", "/usr/local/bin/yamdl")
        fmt = env_str("YAMDL_FORMAT", "flac")
        outdir.mkdir(parents=True, exist_ok=True)
        stage = outdir / f".yamdl_stage_{int(time.time())}_{os.getpid()}"
        stage.mkdir(parents=True, exist_ok=True)
        try:
            cmd = [bin_path, "download", "--token", token, "--link", url, "--format", fmt, "--output", str(stage)]
            proxy = env_str("YAMDL_PROXY", "")
            if proxy:
                cmd.extend(["--proxy", proxy])
            try:
                rc, output, timed_out = run_streaming_command(
                    cmd,
                    cwd=stage,
                    timeout=900,
                    username=username,
                )
            except OSError as exc:
                return False, str(exc)

            if timed_out:
                return False, "timeout (900s)"
            if rc != 0:
                return False, output.strip() or f"rc={rc}"

            moved = _organize_yamdl_stage(stage, outdir, target_mode, folder_name=folder_name)
            if not moved:
                return False, "No audio files were downloaded"
            return True, "ok"
        finally:
            shutil.rmtree(stage, ignore_errors=True)