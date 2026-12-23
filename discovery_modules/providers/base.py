#!/usr/bin/env python3
import contextlib
import errno
import os
import re
import shutil
import signal
import subprocess
import threading
from abc import ABC, abstractmethod
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from discovery_modules.logger import log_msg

AUDIO_EXTS = {".flac", ".mp3", ".m4a", ".aac", ".ogg", ".opus", ".wav", ".alac"}
MEDIA_FILE_MODE = 0o644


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
    (re.compile(r"([?&](?:t|s|token|access_token|refresh_token|password|pass|secret|lb_token|nd_token)=)[^&\s\"'<>]+", re.I), r"\1<REDACTED>"),
    (re.compile(r"((?:authorization|proxy-authorization)\s*[:=]\s*(?:bearer|token|oauth|basic)\s+)[^\s\"'<>]+", re.I), r"\1<REDACTED>"),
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
            if exc.errno != errno.EXDEV:
                raise
            # Cross-device fallback: copy to hidden temp inside dst_dir, then atomic link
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


def normalize_text(text: str) -> str:
    val = (text or "").strip()
    if not val:
        return ""
    val = _NORM_PAREN_RE.sub("", val)
    val = _NORM_DASH_RE.sub("", val)
    val = _NORM_FEAT_RE.sub("", val)
    cleaned = "".join(ch if ch.isalnum() else " " for ch in val.casefold())
    return " ".join(cleaned.split())


def is_valid_audio_file(path: Path) -> bool:
    try:
        return path.is_file() and not path.is_symlink() and path.suffix.lower() in AUDIO_EXTS and path.stat().st_size > 0
    except OSError:
        return False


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
) -> tuple[int, str, bool]:
    """
    Runs a downloader subprocess in its own process group, redacts secrets from
    every output line, streams into daily_discovery.log with level='DL_RAW', and
    bounds collected lines in memory. Returns (returncode, tail_output, timed_out).
    """
    lines: deque[str] = deque(maxlen=max(1, max_output_lines))
    proc = subprocess.Popen(
        cmd,
        cwd=str(cwd),
        env=env,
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
        try:
            for raw in proc.stdout:
                line = raw.rstrip("\r\n")
                if line:
                    safe_line = redact_secrets(line, redact_secrets_list)
                    lines.append(safe_line)
                    log_msg(safe_line, level="DL_RAW", user=username)
        except Exception:
            pass

    t = threading.Thread(target=_reader, daemon=True)
    t.start()
    timed_out = False
    try:
        rc = proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        _kill_process_group(proc)
        with contextlib.suppress(Exception):
            proc.wait(timeout=5)
        rc = -1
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
