#!/usr/bin/env python3
import contextlib
import json
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

from discovery_modules.config import env_int, env_str
from discovery_modules.logger import log_msg
from discovery_modules.providers.base import BaseProvider, DownloadResult, TrackQuery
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


def _organize_yamdl_stage(stage_dir: Path, outdir: Path, target_mode: str, folder_name: str = "") -> list[Path]:
    for junk in stage_dir.rglob("dl_logs.txt"):
        with contextlib.suppress(OSError):
            junk.unlink()
    audio_exts = {".flac", ".mp3", ".m4a", ".aac", ".ogg", ".opus", ".wav", ".alac"}
    files = [p for p in stage_dir.rglob("*") if p.is_file() and p.suffix.lower() in audio_exts]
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
            dst_name = f"{trk_prefix}{artist} - {title}{src.suffix}"
        elif target_mode in ("various", "single"):
            dst_dir = outdir
            dst_name = f"{artist} - {title}{src.suffix}"
        elif target_mode in ("various_albums", "zip", "album"):
            dst_dir = outdir / f"{artist} - {album}"
            dst_name = f"{trk_prefix}{title}{src.suffix}"
        else:
            dst_dir = outdir / artist / f"{artist} - {album}"
            dst_name = f"{trk_prefix}{title}{src.suffix}"

        dst_dir.mkdir(parents=True, exist_ok=True)
        dst = dst_dir / dst_name
        if dst.exists():
            dst = dst_dir / f"{dst.stem}_{int(time.time())}{src.suffix}"
        shutil.move(str(src), str(dst))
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

        stage = outdir / f".yamdl_stage_{int(time.time())}"
        stage.mkdir(parents=True, exist_ok=True)
        try:
            cmd = [bin_path, "download", "--token", token, "--link", url, "--format", fmt, "--output", str(stage)]
            proxy = env_str("YAMDL_PROXY", "")
            if proxy:
                cmd.extend(["--proxy", proxy])
            log_msg(f"yamdl: {query.artist} - {query.title} ({url}) -> {outdir}", user=username)
            try:
                proc = subprocess.run(cmd, cwd=str(stage), capture_output=True, text=True, timeout=env_int("YADAL_TIMEOUT_SEC", 120))
            except subprocess.TimeoutExpired:
                return DownloadResult(ok=False, failed=True, provider=self.name, error="timeout")
            except OSError as exc:
                return DownloadResult(ok=False, failed=True, provider=self.name, error=str(exc))

            for line in ((proc.stdout or "") + "\n" + (proc.stderr or "")).splitlines():
                if line.strip():
                    log_msg(line.strip(), level="DL_RAW", user=username)
            if proc.returncode != 0:
                return DownloadResult(ok=False, failed=True, provider=self.name, error=f"rc={proc.returncode}")
            moved = _organize_yamdl_stage(stage, outdir, "various")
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
        stage = outdir / f".yamdl_stage_{int(time.time())}"
        stage.mkdir(parents=True, exist_ok=True)
        try:
            cmd = [bin_path, "download", "--token", token, "--link", url, "--format", fmt, "--output", str(stage)]
            proxy = env_str("YAMDL_PROXY", "")
            if proxy:
                cmd.extend(["--proxy", proxy])
            try:
                proc = subprocess.run(cmd, cwd=str(stage), capture_output=True, text=True, timeout=900)
            except (subprocess.TimeoutExpired, OSError) as exc:
                return False, str(exc)

            for line in ((proc.stdout or "") + "\n" + (proc.stderr or "")).splitlines():
                if line.strip():
                    log_msg(line.strip(), level="DL_RAW", user=username)
            if proc.returncode != 0:
                return False, (proc.stderr or proc.stdout or f"rc={proc.returncode}").strip()
            _organize_yamdl_stage(stage, outdir, target_mode, folder_name=folder_name)
            return True, "ok"
        finally:
            shutil.rmtree(stage, ignore_errors=True)