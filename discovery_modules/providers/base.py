#!/usr/bin/env python3
import contextlib
import errno
import json
import os
import re
import shutil
import signal
import subprocess
import threading
import time
from abc import ABC, abstractmethod
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from discovery_modules.logger import log_msg

AUDIO_EXTS = {".flac", ".mp3", ".m4a", ".m4b", ".mp4", ".aac", ".ogg", ".oga", ".opus", ".wav", ".wave", ".alac", ".aiff", ".aif", ".ape", ".wv", ".tta", ".wma", ".mka", ".dsf", ".dff"}
VIDEO_EXTS = {".mkv", ".mp4", ".webm", ".mov", ".m4v"}
MEDIA_FILE_MODE = 0o644

PROVIDER_ALLOWED_HOSTS: dict[str, set[str]] = {
    "yadal": {"tidal.com", "listen.tidal.com"},
    "yamdl": {"music.yandex.ru", "music.yandex.com", "music.yandex.by", "music.yandex.kz"},
    "gamdl": {"music.apple.com", "classical.music.apple.com"},
    "ytdlp": {
        "music.youtube.com", "youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be",
        "soundcloud.com", "www.soundcloud.com", "m.soundcloud.com",
        "bandcamp.com",
    },
    "deezer": {"deezer.com", "www.deezer.com"},
    "qobuz": {"qobuz.com", "www.qobuz.com", "play.qobuz.com", "open.qobuz.com"},
}
KNOWN_PROVIDERS: tuple[str, ...] = tuple(PROVIDER_ALLOWED_HOSTS.keys())

_SAFE_SUBPROCESS_ENV_KEYS = (
    "PATH",
    "LANG",
    "LC_ALL",
    "LC_CTYPE",
    "TZ",
    "TERM",
    "TMPDIR",
    "SSL_CERT_FILE",
    "SSL_CERT_DIR",
    "REQUESTS_CA_BUNDLE",
    "CURL_CA_BUNDLE",
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "ALL_PROXY",
    "NO_PROXY",
    "http_proxy",
    "https_proxy",
    "all_proxy",
    "no_proxy",
)


def build_sanitized_media_env() -> dict[str, str]:
    """Minimal env for local media binaries (ffmpeg/ffprobe) without secrets or proxies."""
    env: dict[str, str] = {}
    for key in ("PATH", "LANG", "LC_ALL", "LC_CTYPE", "TZ", "TMPDIR"):
        val = os.environ.get(key)
        if val:
            env[key] = val
    env.setdefault("PATH", "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin")
    env.setdefault("LANG", "C.UTF-8")
    return env


def build_sanitized_subprocess_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Returns a minimal env dict for external downloader CLIs without app secrets."""
    env: dict[str, str] = {}
    for key in _SAFE_SUBPROCESS_ENV_KEYS:
        val = os.environ.get(key)
        if val is not None and val != "":
            env[key] = val
    env.setdefault("PATH", "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin")
    env.setdefault("LANG", "C.UTF-8")
    if extra:
        for k, v in extra.items():
            if v is not None:
                env[k] = str(v)
    return env


def has_unsafe_url_chars(raw: str) -> bool:
    return any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in raw)


def is_host_allowed_for_provider(host: str, pname: str) -> bool:
    h = (host or "").strip().lower()
    if not h:
        return False
    if h in PROVIDER_ALLOWED_HOSTS.get(pname, set()):
        return True
    if pname == "ytdlp" and h.endswith(".bandcamp.com") and len(h) > len(".bandcamp.com"):
        return True
    return False


def detect_provider_from_url_shared(url: str) -> str | None:
    val = (url or "").strip()
    if not val or has_unsafe_url_chars(val):
        return None
    if val.lower().startswith("isrc:"):
        return "gamdl"
    sp = urlsplit(val)
    if sp.scheme.lower() != "https":
        return None
    host = (sp.hostname or "").lower()
    for pname in PROVIDER_ALLOWED_HOSTS:
        if is_host_allowed_for_provider(host, pname):
            return pname
    return None


def normalize_media_url_shared(raw: str) -> str | None:
    val = (raw or "").strip()
    if not val or has_unsafe_url_chars(val):
        return None
    if val.isdigit():
        return f"https://tidal.com/album/{val}"
    if val.lower().startswith("isrc:"):
        code = val[5:].strip().upper()
        if re.fullmatch(r"[A-Z]{2}[A-Z0-9]{3}\d{7}", code):
            return f"isrc:{code}"
        return None
    sp = urlsplit(val)
    if sp.scheme.lower() != "https" or sp.username is not None or sp.password is not None:
        return None
    try:
        if sp.port not in (None, 443):
            return None
    except ValueError:
        return None
    host = (sp.hostname or "").lower()
    if any(is_host_allowed_for_provider(host, pname) for pname in PROVIDER_ALLOWED_HOSTS):
        return val
    return None


def ensure_media_permissions(path: Path, mode: int = MEDIA_FILE_MODE) -> None:
    """Set regular downloaded/copied media files to 0644 (never follows symlinks)."""
    try:
        if not path.is_symlink() and path.is_file():
            os.chmod(path, mode)
    except OSError:
        pass

_WIN_INVALID_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]+')
_WIN_RESERVED_NAME_RE = re.compile(r"^(?:CON|PRN|AUX|NUL|COM[1-9\u00b9\u00b2\u00b3]|LPT[1-9\u00b9\u00b2\u00b3])$", re.I)
_MULTI_TAG_SPLIT_RE = re.compile(r"[\x00\r\n;]+|\s+/\s+|\s+\\\s+")
_ARTIST_PART_SPLIT_RE = re.compile(r"[\x00\r\n;]+|\s*(?:&|,|\band\b|\bx\b|\u00d7|\bfeat\.?\b|\bft\.?\b|\bfeaturing\b)\s*|\s+/\s+", re.I)


def sanitize_path_component(
    val: str,
    fallback: str = "Unknown",
    *,
    max_len: int = 140,
    max_bytes: int = 200,
) -> str:
    """Windows- and POSIX-safe folder/file component cleaner."""
    s = _WIN_INVALID_CHARS_RE.sub(" ", str(val or ""))
    s = re.sub(r"\s+", " ", s).strip(" ")
    if s.startswith("."):
        s = "_" + s[1:]
    s = s.rstrip(" .")
    if max_len > 0 and len(s) > max_len:
        s = s[:max_len]
    if max_bytes > 0:
        while len(s.encode("utf-8")) > max_bytes:
            s = s[:-1]
    s = s.rstrip(" .")
    if s.startswith("."):
        s = "_" + s[1:]
    if not s or s in (".", ".."):
        return fallback
    head, dot, tail = s.partition(".")
    if _WIN_RESERVED_NAME_RE.fullmatch(head):
        s = f"{head}_{dot}{tail}"
    return s


def sanitize_filename_stem(stem: str, fallback: str = "track") -> str:
    return sanitize_path_component(stem, fallback=fallback, max_len=140, max_bytes=200)


def sanitize_relative_dir(rel_dir: Path) -> Path:
    parts = [
        sanitize_path_component(part, fallback="_")
        for part in rel_dir.parts
        if part not in ("", ".", "..", "/")
    ]
    return Path(*parts) if parts else Path(".")


def format_artists(
    value: str | list[str] | tuple[str, ...] | None,
    *,
    fallback: str = "Unknown Artist",
    separator: str = ", ",
) -> str:
    """Normalize single or multi-artist metadata without breaking natural commas/ampersands.

    Preserves strings like 'Avith Ortega & Akira Yamaoka', 'Avith Ortega, Akira Yamaoka',
    'Tyler, The Creator', and 'Earth, Wind & Fire'. Splits technical multi-value delimiters
    (';','\\x00','\\n',' / '), deduplicates case-insensitively, and sanitizes for Windows.
    """
    if value is None:
        return fallback
    raw_items = list(value) if isinstance(value, (list, tuple)) else [str(value)]
    parts: list[str] = []
    seen: set[str] = set()
    for item in raw_items:
        for chunk in _MULTI_TAG_SPLIT_RE.split(str(item or "")):
            cleaned = re.sub(r"\s+", " ", chunk).strip()
            if not cleaned:
                continue
            key = cleaned.casefold()
            if key not in seen:
                seen.add(key)
                parts.append(cleaned)
    joined = separator.join(parts) if parts else ""
    return sanitize_path_component(joined, fallback=fallback)


def _artist_tokens_lower(value: str) -> set[str]:
    return {
        re.sub(r"\s+", " ", part).strip().casefold()
        for part in _ARTIST_PART_SPLIT_RE.split(str(value or ""))
        if part and part.strip()
    }


def resolve_album_artist(
    album_artist: str,
    track_artists: list[str],
    *,
    default: str = "Unknown Artist",
) -> str:
    """Keep full multi-artist album folder names when album_artist only lists the first artist."""
    norm_aa = format_artists(album_artist, fallback="") if (album_artist or "").strip() else ""
    norm_tracks = [format_artists(a, fallback="") for a in track_artists if (a or "").strip()]
    norm_tracks = [a for a in norm_tracks if a]

    if not norm_aa:
        if norm_tracks and len({t.casefold() for t in norm_tracks}) == 1:
            return norm_tracks[0]
        return "Various Artists" if len({t.casefold() for t in norm_tracks}) > 1 else default

    if norm_aa.casefold() == "various artists":
        return norm_aa

    if norm_tracks and len({t.casefold() for t in norm_tracks}) == 1:
        shared = norm_tracks[0]
        aa_tokens = _artist_tokens_lower(norm_aa)
        sh_tokens = _artist_tokens_lower(shared)
        if aa_tokens and aa_tokens < sh_tokens:
            return shared
    return norm_aa
_MASK_RE = re.compile(
    r"((?:--token|Authorization:|Token|Bearer|password|lb_token|nd_token)[\s:=]+)([^\s\x22\x27&]+)",
    re.IGNORECASE,
)
_REDACT_PATTERNS = (
    (re.compile(r"([?&](?:t|s|token|access_token|refresh_token|password|pass|secret|lb_token|nd_token|csrf_token|api_key|arl|user_auth_token|password_or_token|app_secret)=)[^&\s\"'<>]+", re.I), r"\1<REDACTED>"),
    (re.compile(r"((?:authorization|proxy-authorization)\s*[:=]\s*(?:bearer|token|oauth|basic)\s+)[^\s\"'<>]+", re.I), r"\1<REDACTED>"),
    (re.compile(r"((?:x-pairing-token|x-csrf-token|x-user-auth-token|x-app-id)\s*[:=]\s*)[^\s\"'<>]+", re.I), r"\1<REDACTED>"),
    (re.compile(r"\b(dd_session|dd_csrf|dd_zip_\d+)=[^;\s\"'<>]+", re.I), r"\1=<REDACTED>"),
    (re.compile(r"\b(arl|password_or_token|user_auth_token|app_secret)\s*=\s*\"?[^\"\s;\r\n]+\"?", re.I), r"\1=<REDACTED>"),
    (re.compile(r"((?:set-)?cookie\s*[:=]\s*)[^\r\n]+", re.I), r"\1<REDACTED>"),
    (re.compile(r"(--token(?:=|\s+))[^\s\"'<>]+", re.I), r"\1<REDACTED>"),
    (re.compile(r"(media-user-token=)[^;\s\"'<>]+", re.I), r"\1<REDACTED>"),
    (re.compile(r"\by0_[A-Za-z0-9_-]{16,}\b"), "<REDACTED>"),
    (re.compile(r"((?:https?|socks5h?)://)[^/\s@:]+:[^/\s@]+@", re.I), r"\1<REDACTED>@"),
)


def redact_secrets(text: str, extra_secrets: Sequence[str] | None = None) -> str:
    """Mask explicit secrets and common credential patterns before logging."""
    out = text
    if extra_secrets:
        for secret in sorted({s for s in extra_secrets if isinstance(s, str) and len(s) >= 6}, key=len, reverse=True):
            out = out.replace(secret, "<REDACTED>")
    for pattern, repl in _REDACT_PATTERNS:
        out = pattern.sub(repl, out)
    out = _MASK_RE.sub(r"\1<REDACTED>", out)
    return out


def mask_secrets(text: str) -> str:
    return redact_secrets(text)


def append_bounded_pty_output(current: str, chunk: str, max_chars: int = 65536) -> str:
    combined = (current or "") + (chunk or "")
    if len(combined) > max_chars:
        return combined[-max_chars:]
    return combined


def move_file_unique_atomic(src: Path, dst_dir: Path, base_stem: str, suffix: str) -> Path:
    """Moves src into dst_dir without ever creating a visible 0-byte placeholder."""
    dst_dir.mkdir(parents=True, exist_ok=True)
    idx = 0
    while True:
        cand = dst_dir / (f"{base_stem}{suffix}" if idx == 0 else f"{base_stem}_{idx}{suffix}")
        idx += 1
        try:
            os.link(src, cand)
            src.unlink(missing_ok=True)
            return cand.resolve()
        except FileExistsError:
            continue
        except OSError as exc:
            if exc.errno not in (errno.EXDEV, errno.EPERM, errno.EMLINK, errno.EACCES):
                raise
            # Cross-device or protected-hardlink fallback: copy to hidden temp inside dst_dir, then atomic link
            tmp = dst_dir / f".dd_mv_{os.getpid()}_{os.urandom(4).hex()}{suffix}"
            try:
                shutil.copy2(str(src), str(tmp))
                while True:
                    cand_x = dst_dir / (f"{base_stem}{suffix}" if idx == 0 else f"{base_stem}_{idx}{suffix}")
                    idx += 1
                    try:
                        os.link(tmp, cand_x)
                        tmp.unlink(missing_ok=True)
                        src.unlink(missing_ok=True)
                        return cand_x.resolve()
                    except FileExistsError:
                        continue
            except Exception:
                tmp.unlink(missing_ok=True)
                raise


_NORM_VER_KW = (
    r"(?:feat\.?|ft\.?|featuring|remaster(?:ed)?|mix|remix|version|edit|live|"
    r"acoustic|instrumental|deluxe|radio|mono|stereo|explicit|clean|demo|dub|extended|single|album)"
)
_NORM_PAREN_RE = re.compile(rf"[\(\[][^\)\]]*\b{_NORM_VER_KW}\b[^\)\]]*[\)\]]", re.IGNORECASE)
_NORM_DASH_RE = re.compile(rf"\s+-\s+.*\b{_NORM_VER_KW}\b.*$", re.IGNORECASE)
_NORM_FEAT_RE = re.compile(r"\s+(?:feat\.?|ft\.?|featuring)\b.*$", re.IGNORECASE)


_DEDUP_KEEP_VER_RE = re.compile(r"\b(?:live|remix|mix|acoustic|demo|instrumental|edit|dub|extended)\b", re.IGNORECASE)


def normalize_text(text: str) -> str:
    val = (text or "").strip()
    if not val:
        return ""
    val = _NORM_PAREN_RE.sub("", val)
    val = _NORM_DASH_RE.sub("", val)
    val = _NORM_FEAT_RE.sub("", val)
    cleaned = "".join(ch if ch.isalnum() else " " for ch in val.casefold())
    return " ".join(cleaned.split())


def normalize_dedup_text(text: str) -> str:
    """Preserves meaningful version markers (live/remix/acoustic/demo/instrumental) for dedup linking."""
    val = (text or "").strip()
    if not val:
        return ""
    base = normalize_text(val)
    kept = sorted({m.group(0).casefold() for m in _DEDUP_KEEP_VER_RE.finditer(val)})
    return f"{base} {' '.join(kept)}".strip() if kept else base


def is_valid_audio_file(path: Path) -> bool:
    try:
        return path.is_file() and not path.is_symlink() and path.suffix.lower() in AUDIO_EXTS and path.stat().st_size > 0
    except OSError:
        return False


def run_cancellable_media_cmd(
    cmd: list[str],
    *,
    timeout: int = 20,
    cancel_event: threading.Event | None = None,
    max_output_bytes: int = 32768,
) -> tuple[int, str, bool]:
    """Runs ffprobe/ffmpeg with sanitized media env, pgid kill on cancel/timeout, and bounded output."""
    proc = subprocess.Popen(
        cmd,
        env=build_sanitized_media_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    )
    out_chunks: list[bytes] = []
    err_chunks: list[bytes] = []

    def _drain(pipe, sink: list[bytes]) -> None:
        total = 0
        try:
            while True:
                chunk = pipe.read(4096)
                if not chunk:
                    break
                if total < max_output_bytes:
                    keep = chunk[: max_output_bytes - total]
                    sink.append(keep)
                    total += len(keep)
        except Exception:
            pass

    t_out = threading.Thread(target=_drain, args=(proc.stdout, out_chunks), daemon=True)
    t_err = threading.Thread(target=_drain, args=(proc.stderr, err_chunks), daemon=True)
    t_out.start()
    t_err.start()

    deadline = time.monotonic() + max(1, int(timeout))
    cancelled = False
    rc = -1
    while True:
        polled = proc.poll()
        if polled is not None:
            rc = polled
            break
        if cancel_event is not None and cancel_event.is_set():
            cancelled = True
            with contextlib.suppress(OSError):
                os.killpg(proc.pid, signal.SIGTERM)
            time.sleep(0.3)
            if proc.poll() is None:
                with contextlib.suppress(OSError):
                    os.killpg(proc.pid, signal.SIGKILL)
            with contextlib.suppress(Exception):
                proc.wait(timeout=3)
            rc = -2
            break
        if time.monotonic() >= deadline:
            with contextlib.suppress(OSError):
                os.killpg(proc.pid, signal.SIGTERM)
            time.sleep(0.3)
            if proc.poll() is None:
                with contextlib.suppress(OSError):
                    os.killpg(proc.pid, signal.SIGKILL)
            with contextlib.suppress(Exception):
                proc.wait(timeout=3)
            rc = -1
            break
        time.sleep(0.1)

    t_out.join(timeout=2)
    t_err.join(timeout=2)
    return rc, b"".join(out_chunks).decode("utf-8", errors="replace"), cancelled


def verify_video_file(
    path: Path,
    *,
    require_probe: bool = True,
    cancel_event: threading.Event | None = None,
) -> tuple[bool, str]:
    """Verifies downloaded video container has a valid video stream via ffprobe (zero transcode)."""
    try:
        if not path.is_file() or path.is_symlink() or path.suffix.lower() not in VIDEO_EXTS or path.stat().st_size <= 0:
            return False, "invalid_video_file"
    except OSError:
        return False, "stat_error"
    if shutil.which("ffprobe") is None:
        if require_probe:
            return False, "ffprobe_missing"
        return True, "unprobed_ffprobe_missing"
    try:
        rc, stdout_txt, cancelled = run_cancellable_media_cmd(
            [
                "ffprobe",
                "-v", "error",
                "-select_streams", "v:0",
                "-show_entries", "stream=codec_name,width,height",
                "-of", "json",
                str(path),
            ],
            timeout=20,
            cancel_event=cancel_event,
        )
        if cancelled:
            return False, "cancelled"
        if rc != 0 or not stdout_txt.strip():
            return False, "ffprobe_failed"
        info = json.loads(stdout_txt)
        streams = info.get("streams") or []
        if not streams or not isinstance(streams[0], dict):
            return False, "no_video_stream"
        st0 = streams[0]
        codec = str(st0.get("codec_name") or "").strip().lower()
        w = int(st0.get("width") or 0)
        h = int(st0.get("height") or 0)
        if not codec or w <= 0 or h <= 0:
            return False, "invalid_video_params"
        return True, f"{codec}:{w}x{h}"
    except Exception as exc:
        return False, f"probe_exc:{type(exc).__name__}"


def verify_audio_file(
    path: Path,
    *,
    require_probe: bool = True,
    cancel_event: threading.Event | None = None,
) -> tuple[bool, str]:
    """Verifies real audio stream via ffprobe (+ 0.25s ffmpeg decode check when available)."""
    if not is_valid_audio_file(path):
        return False, "invalid_file_or_ext"
    if shutil.which("ffprobe") is None:
        if require_probe:
            return False, "ffprobe_missing"
        return True, "unprobed_ffprobe_missing"
    try:
        rc, stdout_txt, cancelled = run_cancellable_media_cmd(
            [
                "ffprobe",
                "-v", "error",
                "-select_streams", "a:0",
                "-show_entries", "stream=codec_name,sample_rate,channels,duration:format=duration",
                "-of", "json",
                str(path),
            ],
            timeout=20,
            cancel_event=cancel_event,
        )
        if cancelled:
            return False, "cancelled"
        if rc != 0 or not stdout_txt.strip():
            return False, "ffprobe_failed"
        info = json.loads(stdout_txt)
        streams = info.get("streams") or []
        if not streams or not isinstance(streams[0], dict):
            return False, "no_audio_stream"
        st0 = streams[0]
        codec = str(st0.get("codec_name") or "").strip().lower()
        if not codec:
            return False, "empty_codec"
        sr = int(st0.get("sample_rate") or 0)
        ch = int(st0.get("channels") or 0)
        if sr <= 0 or ch <= 0:
            return False, "invalid_audio_params"

        if shutil.which("ffmpeg") is not None:
            rc_dec, _, dec_cancelled = run_cancellable_media_cmd(
                [
                    "ffmpeg",
                    "-v", "error",
                    "-xerror",
                    "-i", str(path),
                    "-t", "0.25",
                    "-map", "0:a:0",
                    "-f", "null",
                    "-",
                ],
                timeout=20,
                cancel_event=cancel_event,
            )
            if dec_cancelled:
                return False, "cancelled"
            if rc_dec != 0:
                return False, "decode_error"
        else:
            rc_pkt, pkt_out, pkt_cancelled = run_cancellable_media_cmd(
                [
                    "ffprobe",
                    "-v", "error",
                    "-select_streams", "a:0",
                    "-read_intervals", "%+1",
                    "-show_entries", "packet=size",
                    "-of", "json",
                    str(path),
                ],
                timeout=20,
                cancel_event=cancel_event,
            )
            if pkt_cancelled:
                return False, "cancelled"
            if rc_pkt != 0 or not pkt_out.strip():
                return False, "packet_probe_failed"
            pkts = json.loads(pkt_out).get("packets") or []
            if not pkts or sum(int(p.get("size") or 0) for p in pkts if isinstance(p, dict)) <= 0:
                return False, "no_audio_packets"
        return True, codec
    except Exception as exc:
        return False, f"probe_exc:{type(exc).__name__}"


def verify_and_probe_audio(
    path: Path,
    *,
    require_probe: bool = True,
    cancel_event: threading.Event | None = None,
) -> tuple[bool, str, dict[str, str]]:
    """Verifies real audio stream AND extracts merged tags in a single ffprobe pass."""
    if not is_valid_audio_file(path):
        return False, "invalid_file_or_ext", {}
    if shutil.which("ffprobe") is None:
        if require_probe:
            return False, "ffprobe_missing", {}
        return True, "unprobed_ffprobe_missing", {}
    try:
        rc, stdout_txt, cancelled = run_cancellable_media_cmd(
            [
                "ffprobe",
                "-v", "error",
                "-print_format", "json",
                "-show_format",
                "-show_streams",
                str(path),
            ],
            timeout=20,
            cancel_event=cancel_event,
            max_output_bytes=131072,
        )
        if cancelled:
            return False, "cancelled", {}
        if rc != 0 or not stdout_txt.strip():
            return False, "ffprobe_failed", {}
        doc = json.loads(stdout_txt)
        streams = doc.get("streams") or []
        audio_streams = [
            s for s in streams
            if isinstance(s, dict) and str(s.get("codec_type") or "").strip().lower() == "audio"
        ]
        if not audio_streams:
            return False, "no_audio_stream", {}
        st0 = audio_streams[0]
        codec = str(st0.get("codec_name") or "").strip().lower()
        if not codec:
            return False, "empty_codec", {}
        sr = int(st0.get("sample_rate") or 0)
        ch = int(st0.get("channels") or 0)
        if sr <= 0 or ch <= 0:
            return False, "invalid_audio_params", {}

        if shutil.which("ffmpeg") is not None:
            rc_dec, _, dec_cancelled = run_cancellable_media_cmd(
                [
                    "ffmpeg",
                    "-v", "error",
                    "-xerror",
                    "-i", str(path),
                    "-t", "0.25",
                    "-map", "0:a:0",
                    "-f", "null",
                    "-",
                ],
                timeout=20,
                cancel_event=cancel_event,
            )
            if dec_cancelled:
                return False, "cancelled", {}
            if rc_dec != 0:
                return False, "decode_error", {}
        else:
            rc_pkt, pkt_out, pkt_cancelled = run_cancellable_media_cmd(
                [
                    "ffprobe",
                    "-v", "error",
                    "-select_streams", "a:0",
                    "-read_intervals", "%+1",
                    "-show_entries", "packet=size",
                    "-of", "json",
                    str(path),
                ],
                timeout=20,
                cancel_event=cancel_event,
            )
            if pkt_cancelled:
                return False, "cancelled", {}
            if rc_pkt != 0 or not pkt_out.strip():
                return False, "packet_probe_failed", {}
            pkts = json.loads(pkt_out).get("packets") or []
            if not pkts or sum(int(p.get("size") or 0) for p in pkts if isinstance(p, dict)) <= 0:
                return False, "no_audio_packets", {}

        merged: dict[str, str] = {}
        for s in streams:
            if isinstance(s, dict):
                for k, v in ((s.get("tags") or {}).items()):
                    if v and str(v).strip():
                        merged.setdefault(str(k).lower(), str(v).strip())
        for k, v in (((doc.get("format") or {}).get("tags") or {}).items()):
            if v and str(v).strip():
                merged[str(k).lower()] = str(v).strip()
        return True, codec, merged
    except Exception as exc:
        return False, f"probe_exc:{type(exc).__name__}", {}


_JOB_CANCEL_LOCK = threading.Lock()
_JOB_CANCEL_EVENTS: dict[str, threading.Event] = {}
_JOB_ACTIVE_PROCS: dict[str, subprocess.Popen] = {}
_JOB_SIGTERM_COUNT: dict[str, int] = {}


def register_job_cancel(job_id: str) -> threading.Event:
    ev = threading.Event()
    if not job_id:
        return ev
    with _JOB_CANCEL_LOCK:
        _JOB_CANCEL_EVENTS[job_id] = ev
        _JOB_SIGTERM_COUNT[job_id] = 0
    return ev


def is_job_cancelled(job_id: str) -> bool:
    if not job_id:
        return False
    with _JOB_CANCEL_LOCK:
        ev = _JOB_CANCEL_EVENTS.get(job_id)
        return bool(ev and ev.is_set())


def request_job_cancel(job_id: str) -> bool:
    if not job_id:
        return False
    with _JOB_CANCEL_LOCK:
        ev = _JOB_CANCEL_EVENTS.get(job_id)
        proc = _JOB_ACTIVE_PROCS.get(job_id)
        if not ev:
            return False
        ev.set()
        cnt = _JOB_SIGTERM_COUNT.get(job_id, 0) + 1
        _JOB_SIGTERM_COUNT[job_id] = cnt
    if proc is not None and proc.poll() is None:
        sig = signal.SIGTERM if cnt <= 2 else signal.SIGKILL
        try:
            os.killpg(proc.pid, sig)
        except OSError:
            with contextlib.suppress(OSError):
                proc.send_signal(sig)
    return True


def clear_job_cancel(job_id: str) -> None:
    if not job_id:
        return
    with _JOB_CANCEL_LOCK:
        _JOB_CANCEL_EVENTS.pop(job_id, None)
        _JOB_ACTIVE_PROCS.pop(job_id, None)
        _JOB_SIGTERM_COUNT.pop(job_id, None)


def sleep_interruptible(seconds: float, cancel_event: threading.Event | None = None) -> bool:
    """Sleeps up to seconds. Returns True if cancelled."""
    delay = max(0.0, float(seconds))
    if delay <= 0:
        return bool(cancel_event and cancel_event.is_set())
    if cancel_event is not None:
        return cancel_event.wait(timeout=delay)
    time.sleep(delay)
    return False


def _stop_process_group_graceful(proc: subprocess.Popen, grace_sec: float = 3.0) -> None:
    if proc.poll() is not None:
        return
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except OSError:
        with contextlib.suppress(OSError):
            proc.terminate()
    deadline = time.monotonic() + max(0.5, grace_sec)
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            return
        time.sleep(0.1)
    # Second SIGTERM (yamdl two-stage cancel), then SIGKILL
    with contextlib.suppress(OSError):
        os.killpg(proc.pid, signal.SIGTERM)
    time.sleep(0.5)
    _kill_process_group(proc)


def _kill_process_group(proc: subprocess.Popen) -> None:
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except OSError:
        with contextlib.suppress(OSError):
            proc.kill()


def run_streaming_command(
    cmd: list[str],
    *,
    cwd: Path,
    env: dict[str, str] | None = None,
    timeout: int = 120,
    username: str = "",
    redact_secrets_list: Sequence[str] | None = None,
    max_output_lines: int = 250,
    job_id: str = "",
    cancel_event: threading.Event | None = None,
) -> tuple[int, str, bool]:
    """
    Runs a downloader subprocess in its own process group, redacts secrets from
    every output line, streams into daily_discovery.log with level='DL_RAW', and
    bounds collected lines in memory. Returns (returncode, tail_output, timed_out).
    """
    lines: deque[str] = deque(maxlen=max(1, max_output_lines))
    safe_env = env if env is not None else build_sanitized_subprocess_env()
    proc = subprocess.Popen(
        cmd,
        cwd=str(cwd),
        env=safe_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        start_new_session=True,
    )

    def _reader() -> None:
        if not proc.stdout:
            return
        max_line = 4096
        try:
            while True:
                raw = proc.stdout.readline(max_line)
                if not raw:
                    break
                if len(raw) >= max_line and not raw.endswith("\n"):
                    while True:
                        rest = proc.stdout.readline(max_line)
                        if not rest or rest.endswith("\n"):
                            break
                    raw = raw.rstrip("\r\n") + " ...[truncated]"
                line = raw.rstrip("\r\n")
                if line:
                    safe_line = redact_secrets(line, redact_secrets_list)
                    lines.append(safe_line)
                    log_msg(safe_line, level="DL_RAW", user=username)
        except Exception:
            pass

    if job_id:
        with _JOB_CANCEL_LOCK:
            _JOB_ACTIVE_PROCS[job_id] = proc
    t = threading.Thread(target=_reader, daemon=True)
    t.start()
    timed_out = False
    deadline = time.monotonic() + max(1, timeout)
    rc = -1
    try:
        while True:
            polled = proc.poll()
            if polled is not None:
                rc = polled
                break
            if cancel_event is not None and cancel_event.is_set():
                _stop_process_group_graceful(proc, grace_sec=2.5)
                with contextlib.suppress(Exception):
                    proc.wait(timeout=5)
                rc = -2
                break
            if time.monotonic() >= deadline:
                timed_out = True
                _stop_process_group_graceful(proc, grace_sec=2.0)
                with contextlib.suppress(Exception):
                    proc.wait(timeout=5)
                rc = -1
                break
            time.sleep(0.2)
    finally:
        if job_id:
            with _JOB_CANCEL_LOCK:
                if _JOB_ACTIVE_PROCS.get(job_id) is proc:
                    _JOB_ACTIVE_PROCS.pop(job_id, None)
    t.join(timeout=5)
    return rc, "\n".join(lines), timed_out


@dataclass
class TrackQuery:
    artist: str
    title: str
    isrcs: list[str] = field(default_factory=list)
    norm: str = ""


@dataclass
class DownloadResult:
    ok: bool
    failed: bool = False
    not_found: bool = False
    provider: str = ""
    downloaded_files: list[Path] = field(default_factory=list)
    error: str = ""
    reason: str = ""  # ok | not_in_catalog | policy_rejected | temp_error | provider_unavailable | auth_error


class BaseProvider(ABC):
    name: str = ""
    display_name: str = ""
    repo_url: str = ""
    auth_help: str = ""

    @abstractmethod
    def is_available(self) -> bool:
        ...

    @abstractmethod
    def get_auth_status(self, username: str) -> dict:
        ...

    @abstractmethod
    def download_track(
        self,
        query: TrackQuery,
        outdir: Path,
        username: str,
        *,
        dry_run: bool = False,
    ) -> DownloadResult:
        ...

    @abstractmethod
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
        ...

    def search(
        self,
        query: str,
        username: str,
        *,
        search_type: str = "track",
        limit: int = 20,
    ) -> list[dict]:
        return []
