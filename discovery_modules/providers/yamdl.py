#!/usr/bin/env python3
import contextlib
import json
import os
import re
import shutil
import subprocess
import tempfile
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
    ensure_media_permissions,
    format_artists,
    is_valid_audio_file,
    move_file_unique_atomic,
    redact_secrets,
    resolve_album_artist,
    run_streaming_command,
    sanitize_path_component,
)
from discovery_modules.security import decrypt_secret, get_user_state_dir, write_encrypted_bytes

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
    write_encrypted_bytes(tf, token.strip().encode("utf-8"), username=username)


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
    return sanitize_path_component(val, fallback=fallback)


def _probe_tags(fp: Path) -> dict:
    try:
        r = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", str(fp)],
            capture_output=True, text=True, timeout=10,
        )
        if r.returncode == 0 and r.stdout.strip():
            doc = json.loads(r.stdout)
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


def _organize_yamdl_stage(stage_dir: Path, outdir: Path, target_mode: str, folder_name: str = "") -> list[Path]:
    for junk in stage_dir.rglob("dl_logs.txt"):
        with contextlib.suppress(OSError):
            junk.unlink()

    files = [p for p in sorted(stage_dir.rglob("*")) if p.is_file() and p.suffix.lower() in AUDIO_EXTS and p.stat().st_size > 0]
    moved: list[Path] = []
    custom_dir = _clean_part(folder_name, "") if folder_name.strip() else ""

    entries: list[tuple[Path, dict]] = [(src, _probe_tags(src)) for src in files]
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
        try:
            from yandex_music import Client
            client = Client(token).init()
            res = client.search(q, type_=stype)
        except Exception as exc:
            raise RuntimeError(f"Yandex Music search error: {redact_secrets(str(exc), [token])}")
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

        stage = Path(tempfile.mkdtemp(prefix=".yamdl_stage_", dir=str(outdir)))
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
                    redact_secrets_list=[token, proxy] if proxy else [token],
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
        stage = Path(tempfile.mkdtemp(prefix=".yamdl_stage_", dir=str(outdir)))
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
                    redact_secrets_list=[token, proxy] if proxy else [token],
                )
            except OSError as exc:
                return False, str(exc)

            if timed_out:
                return False, "timeout (900s)"
            if rc != 0:
                return False, f"rc={rc}"

            moved = _organize_yamdl_stage(stage, outdir, target_mode, folder_name=folder_name)
            if not moved:
                return False, "No audio files were downloaded"
            return True, "ok"
        finally:
            shutil.rmtree(stage, ignore_errors=True)