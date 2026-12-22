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
