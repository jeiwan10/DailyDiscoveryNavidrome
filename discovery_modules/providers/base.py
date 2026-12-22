#!/usr/bin/env python3
import contextlib
import subprocess
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path

from discovery_modules.logger import log_msg

AUDIO_EXTS = {".flac", ".mp3", ".m4a", ".aac", ".ogg", ".opus", ".wav", ".alac"}


def is_valid_audio_file(path: Path) -> bool:
    try:
        return path.is_file() and not path.is_symlink() and path.suffix.lower() in AUDIO_EXTS and path.stat().st_size > 0
    except OSError:
        return False


def run_streaming_command(
    cmd: list[str],
    *,
    cwd: Path,
    env: dict[str, str] | None = None,
    timeout: int = 120,
    username: str = "",
) -> tuple[int, str, bool]:
    """
    Runs a downloader subprocess and streams every raw output line into daily_discovery.log
    with level='DL_RAW' (visible to admins, hidden from regular users).
    Returns (returncode, collected_output, timed_out).
    """
    lines: list[str] = []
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
    )

    def _reader() -> None:
        if not proc.stdout:
            return
        try:
            for raw in proc.stdout:
                line = raw.rstrip("\r\n")
                if line:
                    lines.append(line)
                    log_msg(line, level="DL_RAW", user=username)
        except Exception:
            pass

    t = threading.Thread(target=_reader, daemon=True)
    t.start()
    timed_out = False
    try:
        rc = proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        with contextlib.suppress(OSError):
            proc.kill()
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