#!/usr/bin/env python3
import contextlib
import fcntl
import inspect
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
from collections import deque
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from discovery_modules.config import DB_FILE, SCRIPT_DIR, STATE_DIR, env_int, env_str
from discovery_modules.db import (
    claim_next_job,
    cleanup_expired_zip_jobs,
    cleanup_old_jobs,
    count_job_files,
    create_schedule_batch,
    delete_job_files,
    enqueue_job_with_limits,
    finish_job,
    get_active_schedule_batch,
    get_conn,
    get_playlist_schedule_status,
    get_server_zip_limits,
    get_system_nd_creds,
    get_user,
    get_user_identity,
    get_user_storage,
    get_ytdlp_limits,
    init_db,
    is_job_cancel_requested,
    is_user_background_allowed,
    list_users,
    mark_interrupted_jobs,
    mark_playlist_schedule_run,
    record_job_files,
    update_job_progress,
    update_schedule_batch,
)
from discovery_modules.i18n import lang_context, tr
from discovery_modules.local_auth import is_downloaders_only
from discovery_modules.logger import log_msg
from discovery_modules.providers import get_provider
from discovery_modules.providers.base import (
    KNOWN_PROVIDERS,
    VIDEO_EXTS,
    clear_job_cancel,
    detect_provider_from_url_shared,
    normalize_media_url_shared,
    redact_secrets,
    register_job_cancel,
)
from discovery_modules.storage import AUDIO_EXTS, is_path_inside, run_nextcloud_scan_for_user

ZIP_ROOT = Path(env_str("YADAL_TMP_DIR", str(STATE_DIR / "dailydiscoveryjobs")))
ZIP_ROOT.mkdir(parents=True, exist_ok=True)
_KNOWN_JOB_PROVIDERS = set(KNOWN_PROVIDERS)


def _provider_job_dir(provider_name: str, job_id: str) -> Path:
    safe_p = re.sub(r"[^a-z0-9_-]+", "", (provider_name or "").strip().lower())
    if safe_p in _KNOWN_JOB_PROVIDERS:
        return ZIP_ROOT / safe_p / job_id
    return ZIP_ROOT / job_id


def _is_single_item_url(url: str) -> bool:
    val = (url or "").strip()
    if not val:
        return False
    low = val.lower()
    if low.startswith("isrc:"):
        return True
    sp = urlsplit(val)
    host = (sp.hostname or "").lower()
    path = sp.path.rstrip("/")
    path_low = path.lower()
    qs = parse_qs(sp.query)

    if host in ("tidal.com", "listen.tidal.com"):
        return "/track/" in path_low and "/album/" not in path_low and "/playlist/" not in path_low
    if host in ("music.yandex.ru", "music.yandex.com", "music.yandex.by", "music.yandex.kz"):
        return "/track/" in path_low and "/playlists/" not in path_low
    if host in ("music.apple.com", "classical.music.apple.com"):
        if "i" in qs and any(str(x).strip() for x in qs["i"]):
            return True
        return "/song/" in path_low
    if host in ("deezer.com", "www.deezer.com"):
        return "/track/" in path_low
    if host in ("qobuz.com", "www.qobuz.com", "play.qobuz.com", "open.qobuz.com"):
        return "/track/" in path_low and "/album/" not in path_low and "/playlist/" not in path_low
    if host in ("youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"):
        if "list" in qs:
            return False
        if host == "youtu.be":
            return len([p for p in path.split("/") if p]) == 1
        return ("/watch" in path_low and "v" in qs) or "/shorts/" in path_low
    if host in ("soundcloud.com", "www.soundcloud.com", "m.soundcloud.com"):
        parts = [p for p in path.split("/") if p]
        return len(parts) >= 2 and "/sets/" not in path_low
    if host == "bandcamp.com" or host.endswith(".bandcamp.com"):
        return "/track/" in path_low
    return False

_INTERACTIVE_JOB_TYPES = ("provider_download", "nextcloud_scan")
_BATCH_JOB_TYPES = ("discovery_run", "weekly_sync")
_WORKER_EVENT = threading.Event()
_INTERACTIVE_EVENT = threading.Event()
_WORKER_STARTED = False
_WORKER_THREAD: threading.Thread | None = None
_INTERACTIVE_THREAD: threading.Thread | None = None
_WORKER_LOCK = threading.Lock()
_WORKER_SINGLETON_FH = None
def _mask_sensitive(text: str) -> str:
    return redact_secrets(text)


def _safe_job_error(provider_name: str, detail: str) -> str:
    cleaned = (detail or "").strip()
    if cleaned in ("No audio files were downloaded", "timeout (900s)", "timeout", "cancelled") or re.fullmatch(r"rc=-?\d+", cleaned):
        return f"{provider_name}: {cleaned}"
    if cleaned.startswith("No audio files were downloaded"):
        return f"{provider_name}: {cleaned[:100]}"
    if cleaned.endswith("not configured for this user") or cleaned.endswith("not installed or unavailable") or cleaned.endswith("incompatible"):
        return cleaned[:120]
    return f"Provider '{provider_name}' failed"


def _dir_usage_stats(root: Path, *, exclude_dir: Path | None = None) -> tuple[int, int]:
    """Returns (total_bytes, regular_file_count) inside root using os.scandir without following symlinks."""
    if not root.exists():
        return 0, 0
    excl_res = None
    if exclude_dir is not None:
        with contextlib.suppress(OSError):
            excl_res = exclude_dir.resolve()
    total_bytes = 0
    file_count = 0
    stack: list[Path] = [root]
    while stack:
        cur = stack.pop()
        if excl_res is not None:
            with contextlib.suppress(OSError):
                if cur.resolve() == excl_res:
                    continue
        try:
            with os.scandir(cur) as it:
                for entry in it:
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(Path(entry.path))
                        elif entry.is_file(follow_symlinks=False):
                            total_bytes += int(entry.stat(follow_symlinks=False).st_size)
                            file_count += 1
                    except OSError:
                        continue
        except OSError:
            continue
    return total_bytes, file_count


_ZIP_EOCD_RESERVE_BYTES = 128


def _estimate_zip_entry_bytes(arcname_str: str, file_size: int) -> int:
    """Conservative ZIP_STORED entry size including local header, central directory, UTF-8 name, ZIP64 extra, and margin."""
    name_len = len(arcname_str.replace(os.sep, "/").encode("utf-8"))
    return int(file_size) + 148 + (2 * name_len)


def _build_multipart_zips(
    dl_dir: Path,
    job_dir: Path,
    files: list[Path],
    base_name: str,
    part_max_bytes: int,
    *,
    job_id: str = "",
    cancel_event: threading.Event | None = None,
    min_free_bytes: int = 0,
) -> list[dict]:
    """Splits files across one or more ZIP_STORED archives <= part_max_bytes each (including ZIP headers/CD/EOCD)."""
    ordered = sorted(files, key=lambda p: str(p.relative_to(dl_dir)))
    buckets: list[list[Path]] = []
    cur_bucket: list[Path] = []
    cur_est = _ZIP_EOCD_RESERVE_BYTES
    for f in ordered:
        fsize = f.stat().st_size if f.exists() else 0
        arcname_str = str(f.relative_to(dl_dir))
        entry_est = _estimate_zip_entry_bytes(arcname_str, fsize)
        if part_max_bytes > 0 and (_ZIP_EOCD_RESERVE_BYTES + entry_est) > part_max_bytes:
            raise RuntimeError(
                f"Single file '{arcname_str}' ({fsize} bytes + ZIP overhead) exceeds max ZIP part size ({part_max_bytes} bytes)"
            )
        if part_max_bytes > 0 and cur_bucket and (cur_est + entry_est) > part_max_bytes:
            buckets.append(cur_bucket)
            cur_bucket = []
            cur_est = _ZIP_EOCD_RESERVE_BYTES
        cur_bucket.append(f)
        cur_est += entry_est
    if cur_bucket:
        buckets.append(cur_bucket)

    total_parts = len(buckets)
    parts_meta: list[dict] = []
    exp_ts = time.time() + 900
    for idx, bucket in enumerate(buckets, 1):
        if (cancel_event is not None and cancel_event.is_set()) or (job_id and is_job_cancel_requested(job_id)):
            raise InterruptedError("cancelled")
        zip_name = f"{base_name}.zip" if total_parts == 1 else f"{base_name}_part{idx}_of_{total_parts}.zip"
        zip_path = job_dir / zip_name
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_STORED) as zf:
            for f in bucket:
                if (cancel_event is not None and cancel_event.is_set()) or (job_id and is_job_cancel_requested(job_id)):
                    raise InterruptedError("cancelled")
                if min_free_bytes > 0 and shutil.disk_usage(job_dir).free < min_free_bytes:
                    raise RuntimeError(f"Insufficient free disk space during ZIP packing (need >= {min_free_bytes // (1024 * 1024)} MB)")
                zf.write(f, arcname=f.relative_to(dl_dir))
        actual_size = zip_path.stat().st_size
        if part_max_bytes > 0 and actual_size > part_max_bytes:
            with contextlib.suppress(OSError):
                zip_path.unlink(missing_ok=True)
            raise RuntimeError(
                f"Generated ZIP part '{zip_name}' ({actual_size} bytes) exceeded max ZIP part size ({part_max_bytes} bytes)"
            )
        parts_meta.append({
            "part": idx,
            "total": total_parts,
            "zip_path": str(zip_path),
            "zip_filename": zip_name,
            "size_bytes": actual_size,
            "ticket": secrets.token_urlsafe(24),
            "ticket_exp": exp_ts,
            "downloaded": False,
            "expired": False,
        })
    return parts_meta
_CURRENT_JOB_LOCK = threading.Lock()
_CURRENT_JOB: dict = {"running": False, "job_id": "", "task": "idle", "user_id": "", "username": "", "started_at": None}
_ACTIVE_LANE_JOBS: dict[str, dict] = {}


def get_worker_status() -> dict:
    with _CURRENT_JOB_LOCK:
        inter = _ACTIVE_LANE_JOBS.get("interactive")
        batch = _ACTIVE_LANE_JOBS.get("batch")
        if inter and batch:
            return {
                "running": True,
                "job_id": inter["job_id"],
                "task": f"{inter['task']} | {batch['task']}",
                "user_id": inter["user_id"],
                "username": inter["username"],
                "started_at": min(inter["started_at"], batch["started_at"]),
            }
        if inter:
            return dict(inter)
        if batch:
            return dict(batch)
        return dict(_CURRENT_JOB)


def detect_provider_from_url(url: str) -> str:
    return detect_provider_from_url_shared(url) or "yadal"


def normalize_media_input(raw: str) -> str | None:
    return normalize_media_url_shared(raw)


def _sanitize_filename(name: str, fallback: str = "download", max_bytes: int = 160) -> str:
    s = re.sub(r"\s+", " ", re.sub(r'[\\/:*?"<>|\x00-\x1f\x7f]+', " ", str(name or ""))).strip(" .")
    while len(s.encode("utf-8")) > max_bytes:
        s = s[:-1]
    s = s.rstrip(" .")
    return s or fallback


def _build_zip_basename(dl_dir: Path, files: list[Path]) -> str:
    candidates = [p for p in files if p.suffix.lower() in AUDIO_EXTS] or files
    top_dirs, has_root = set(), False
    for f in candidates:
        parts = f.relative_to(dl_dir).parts
        if len(parts) >= 2 and parts[0].strip():
            top_dirs.add(parts[0].strip())
        else:
            has_root = True
    if len(top_dirs) == 1 and not has_root:
        return _sanitize_filename(next(iter(top_dirs)))
    return f"various_{datetime.now().strftime('%Y-%m-%d_%H-%M-%S')}"


def _admin_start_scan() -> tuple[bool, str]:
    nd_url = env_str("NAVIDROME_URL", "http://127.0.0.1:4533").rstrip("/")
    nd_user, nd_token, nd_salt = get_system_nd_creds()
    if not (nd_user and nd_token and nd_salt):
        return True, "skipped_no_creds"
    body = urlencode([
        ("u", nd_user), ("t", nd_token), ("s", nd_salt),
        ("v", "1.16.1"), ("c", "daily_discovery_worker"), ("f", "json"),
    ]).encode("utf-8")
    req = urllib.request.Request(
        f"{nd_url}/rest/startScan",
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        sr = data.get("subsonic-response", {})
        if sr.get("status") != "ok":
            err = str((sr.get("error") or {}).get("message") or "subsonic_error")
            log_msg(f"[SCAN] Navidrome startScan failed: {err}", level="WARN")
            return False, err
        return True, "ok"
    except Exception as exc:
        safe_e = redact_secrets(str(exc), [nd_token, nd_salt])[:140]
        log_msg(f"[SCAN] Navidrome startScan exception: {safe_e}", level="WARN")
        return False, safe_e


def _verify_job_grant(user_id: str, job_type: str, payload: dict) -> tuple[bool, str]:
    """W02: Re-verifies account eligibility & auth_version before running/committing a job."""
    ident = get_user_identity(user_id)
    if not ident.get("exists"):
        return False, "Account no longer exists"
    if is_downloaders_only():
        if not ident.get("has_local_auth"):
            return False, "Local account disabled"
    else:
        if not ident.get("is_admin") and (not ident.get("sso_enabled") or ident.get("sso_explicitly_blocked")):
            return False, "User SSO access disabled or blocked"
    g_uid = str(payload.get("grant_user_id") or "")
    g_av = payload.get("grant_auth_version")
    if g_uid and ident.get("user_id") != g_uid:
        return False, "Job owner identity mismatch"
    if g_av is not None and int(ident.get("auth_version") or 0) != int(g_av):
        return False, "Access revoked or permissions changed after job was queued"
    if job_type in ("discovery_run", "weekly_sync") and not is_downloaders_only():
        u_row = get_user(str(ident["user_id"]))
        if not u_row or not u_row.get("service_active"):
            return False, "Recommendation service paused for user"
    return True, ""


def _cleanup_orphan_zip_dirs() -> None:
    if not ZIP_ROOT.is_dir():
        return
    conn = get_conn()
    try:
        rows = conn.execute("SELECT job_id, status FROM jobs_queue").fetchall()
        active_ids = {
            str(r["job_id"])
            for r in rows
            if r["status"] in ("queued", "running", "ready", "downloading", "awaiting_lossy_confirm")
        }
    finally:
        conn.close()

    def _maybe_prune(p: Path) -> None:
        if p.is_symlink() or not p.is_dir() or p.name in active_ids:
            return
        if not is_path_inside(p, ZIP_ROOT) or p.resolve() == ZIP_ROOT.resolve():
            return
        with contextlib.suppress(OSError):
            if (time.time() - p.stat().st_mtime) > 120:
                shutil.rmtree(p, ignore_errors=True)

    for p in ZIP_ROOT.iterdir():
        if p.is_symlink() or not p.is_dir():
            continue
        if p.name in _KNOWN_JOB_PROVIDERS:
            for sub in p.iterdir():
                _maybe_prune(sub)
        else:
            _maybe_prune(p)


_ORPHAN_STAGE_PREFIXES = (
    ".yn_stage_",
    ".yn_track_",
    ".yadal_stage_",
    ".yadal_track_",
    ".gamdl_stage_",
    ".deezer_stage_",
    ".qobuz_stage_",
    ".ytdlp_stage_",
    ".ytdlp_track_",
)


def _cleanup_orphan_stage_dirs() -> None:
    """Prunes abandoned hidden downloader staging dirs (>24h old) only when no download/discovery job is active."""
    conn = get_conn()
    try:
        active = conn.execute(
            "SELECT 1 FROM jobs_queue WHERE status='running' AND job_type IN ('provider_download', 'discovery_run', 'weekly_sync') LIMIT 1"
        ).fetchone()
        if active is not None:
            return
        rows = conn.execute(
            "SELECT music_root, discovery_dir, various_dir, various_albums_dir FROM user_storage WHERE dirs_confirmed=1"
        ).fetchall()
    finally:
        conn.close()

    roots: list[Path] = []
    seen_roots: set[str] = set()
    for r in rows:
        for col in ("discovery_dir", "various_dir", "various_albums_dir", "music_root"):
            raw = str(r[col] or "").strip()
            if not raw:
                continue
            p = Path(raw)
            if p.is_dir() and not p.is_symlink():
                rp = str(p.resolve())
                if rp not in seen_roots:
                    seen_roots.add(rp)
                    roots.append(Path(rp))

    cutoff = time.time() - 86400.0
    for base in roots:
        try:
            with os.scandir(base) as it:
                for entry in it:
                    try:
                        if entry.is_symlink() or not entry.is_dir(follow_symlinks=False):
                            continue
                        if entry.name.startswith(_ORPHAN_STAGE_PREFIXES):
                            st = entry.stat(follow_symlinks=False)
                            if st.st_mtime < cutoff:
                                shutil.rmtree(entry.path, ignore_errors=True)
                    except OSError:
                        continue
        except OSError:
            continue


def _run_bounded_py_subprocess(cmd: list[str], *, cwd: Path, timeout: int = 3600, username: str = "") -> tuple[int, list[str], bool]:
    """Runs Python job wrapper in its own pgid with bounded output lines & clean process-group termination."""
    proc = subprocess.Popen(
        cmd,
        cwd=str(cwd),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        start_new_session=True,
    )
    tail: deque[str] = deque(maxlen=250)

    def _drain() -> None:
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
                ln = raw.rstrip("\r\n")
                if ln.strip():
                    tail.append(_mask_sensitive(ln.strip()))
        except Exception:
            pass

    t = threading.Thread(target=_drain, daemon=True)
    t.start()
    timed_out = False
    deadline = time.monotonic() + max(10, int(timeout))
    rc = -1
    while True:
        polled = proc.poll()
        if polled is not None:
            rc = polled
            break
        if time.monotonic() >= deadline:
            timed_out = True
            with contextlib.suppress(OSError):
                os.killpg(proc.pid, signal.SIGTERM)
            time.sleep(2.0)
            if proc.poll() is None:
                with contextlib.suppress(OSError):
                    os.killpg(proc.pid, signal.SIGKILL)
            with contextlib.suppress(Exception):
                proc.wait(timeout=5)
            rc = -1
            break
        time.sleep(0.25)
    t.join(timeout=5)
    return rc, list(tail), timed_out


def _exec_weekly_sync_job(job: dict, payload: dict) -> dict:
    if is_downloaders_only():
        return {"status": "cancelled", "ok": False}
    uid = str(job.get("user_id") or "").strip()
    username = str(job.get("username") or uid)
    venv_py = SCRIPT_DIR / "venv" / "bin" / "python"
    py_bin = str(venv_py) if venv_py.is_file() else sys.executable or "/usr/bin/python3"
    job_id = str(job.get("job_id") or "")
    target_arg = f"--user-id={uid}" if uid else f"--user={username}"
    cmd = [py_bin, str(SCRIPT_DIR / "daily_discovery.py"), target_arg, "--weekly-only"]
    if job_id:
        cmd.append(f"--job-id={job_id}")
    if payload.get("no_download"):
        cmd.append("--no-download")
    update_job_progress(job_id, 5.0, "starting", f"Syncing LB Weekly ({username})")
    log_msg(f"[WEB] Starting LB Weekly sync (user={username})", user=username)
    rc, tail_lines, timed_out = _run_bounded_py_subprocess(cmd, cwd=SCRIPT_DIR, timeout=3600, username=username)
    if timed_out:
        raise RuntimeError("weekly_sync timed out (3600s)")
    if rc not in (0, 3, 4, 5, 6):
        for line in tail_lines[-80:]:
            log_msg(line, level="DL_RAW", user=username)
        raise RuntimeError(f"weekly_sync failed (rc={rc})")
    if rc == 3:
        return {"status": "skipped_lock_busy", "ok": False}
    if rc == 5:
        return {"status": "skipped_busy", "ok": True}
    if rc == 6:
        return {"status": "done_no_tracks", "ok": True}
    return {"status": "done", "ok": True}


def _check_scheduled_playlist_runs() -> None:
    if is_downloaders_only():
        return
    sched = get_playlist_schedule_status()
    now = time.time()
    batch = get_active_schedule_batch()

    if not sched.get("auto_enabled"):
        if batch is not None:
            pending_skipped = list(batch.get("pending_users") or [])
            update_schedule_batch(
                batch["batch_id"],
                pending_users=[],
                enqueued_users=list(batch.get("enqueued_users") or []),
                failed_users=list(batch.get("failed_users") or []) + pending_skipped,
                completed=True,
            )
            log_msg(
                f"[SCHEDULER] Auto-build disabled; stopped active batch {batch['batch_id']} "
                f"({len(pending_skipped)} pending user(s) skipped)",
                level="WARN",
            )
        return

    if batch is None:
        next_at = float(sched.get("next_run_at") or 0.0)
        if next_at <= 0.0 or now < next_at:
            return
        conn = get_conn()
        try:
            active_rows = conn.execute(
                "SELECT DISTINCT user_id FROM jobs_queue WHERE job_type='discovery_run' AND status IN ('queued', 'running')"
            ).fetchall()
            already_active = {str(r["user_id"]) for r in active_rows}
        finally:
            conn.close()
        eligible = []
        for u in list_users():
            uid_u = str(u.get("user_id") or "")
            st = get_user_storage(uid_u)
            if u.get("service_active") and st.get("dirs_confirmed") and is_user_background_allowed(u) and uid_u and uid_u not in already_active:
                eligible.append(uid_u)
        if not eligible:
            mark_playlist_schedule_run(when=now)
            return
        batch = create_schedule_batch(eligible)

    pending = list(batch.get("pending_users") or [])
    enqueued_users = list(batch.get("enqueued_users") or [])
    failed_users = list(batch.get("failed_users") or [])
    if not pending:
        update_schedule_batch(batch["batch_id"], pending_users=[], enqueued_users=enqueued_users, failed_users=failed_users, completed=True)
        mark_playlist_schedule_run(when=now)
        return

    conn = get_conn()
    try:
        active_rows = conn.execute(
            "SELECT DISTINCT user_id FROM jobs_queue WHERE job_type='discovery_run' AND status IN ('queued', 'running')"
        ).fetchall()
        already_active = {str(r["user_id"]) for r in active_rows}
    finally:
        conn.close()

    remaining: list[str] = []
    newly_enqueued = 0
    for idx_u, uid_or_name in enumerate(pending):
        u_row = get_user(uid_or_name)
        if not u_row:
            failed_users.append(uid_or_name)
            continue
        uid_u = str(u_row["user_id"])
        st = get_user_storage(uid_u)
        if not u_row.get("service_active") or not st.get("dirs_confirmed") or not is_user_background_allowed(u_row):
            failed_users.append(uid_u)
            continue
        if uid_u in already_active:
            enqueued_users.append(uid_u)
            continue
        jid = secrets.token_hex(16)
        ok, kind, _ = enqueue_job_with_limits(
            jid, uid_u, "discovery_run",
            {"init": False, "dry_run": False, "no_download": False},
            username=str(u_row["username"]),
        )
        if ok:
            enqueued_users.append(uid_u)
            newly_enqueued += 1
        elif kind == "user":
            remaining.append(uid_u)
            continue
        else:
            remaining.extend(pending[idx_u:])
            break

    if newly_enqueued > 0:
        log_msg(f"[SCHEDULER] Queued automatic playlist build for {newly_enqueued} user(s) (interval={sched['interval_days']}d, remaining={len(remaining)})")
    if not remaining:
        update_schedule_batch(batch["batch_id"], pending_users=[], enqueued_users=enqueued_users, failed_users=failed_users, completed=True)
        mark_playlist_schedule_run(when=now)
    else:
        update_schedule_batch(batch["batch_id"], pending_users=remaining, enqueued_users=enqueued_users, failed_users=failed_users, completed=False)


def _exec_discovery_job(job: dict, payload: dict) -> dict:
    if is_downloaders_only():
        return {"status": "cancelled", "ok": False}
    uid = str(job.get("user_id") or "").strip()
    username = str(job.get("username") or uid)
    is_init = bool(payload.get("init"))
    dry_run = bool(payload.get("dry_run"))
    venv_py = SCRIPT_DIR / "venv" / "bin" / "python"
    py_bin = str(venv_py) if venv_py.is_file() else sys.executable or "/usr/bin/python3"
    job_id = str(job.get("job_id") or "")
    target_arg = f"--user-id={uid}" if uid else f"--user={username}"
    cmd = [py_bin, str(SCRIPT_DIR / "daily_discovery.py"), target_arg]
    if job_id:
        cmd.append(f"--job-id={job_id}")
    update_job_progress(job_id, 5.0, "starting", f"Starting discovery ({username})")
    if is_init:
        cmd.append("--init")
    if dry_run:
        cmd.append("--dry-run")
    if payload.get("no_download"):
        cmd.append("--no-download")
    log_msg(tr("web_dd_start", label="daily_discovery --init" if is_init else "daily_discovery", user=username), user=username)
    rc, tail_lines, timed_out = _run_bounded_py_subprocess(cmd, cwd=SCRIPT_DIR, timeout=3600, username=username)
    if timed_out:
        raise RuntimeError("daily_discovery timed out (3600s)")
    if rc not in (0, 3, 4, 5, 6):
        for line in tail_lines[-80:]:
            log_msg(line, level="DL_RAW", user=username)
        raise RuntimeError(f"daily_discovery failed (rc={rc})")
    if rc == 3:
        log_msg(tr("job_busy"), level="WARN", user=username)
        return {"status": "skipped_lock_busy", "ok": False}
    if rc == 4:
        log_msg("daily_discovery finished with partial errors", level="WARN", user=username)
        return {"status": "done_partial_error", "ok": True}
    if rc == 5:
        log_msg(tr("pl_all_busy"), user=username)
        return {"status": "skipped_busy", "ok": True}
    if rc == 6:
        log_msg(tr("lib_empty"), level="WARN", user=username)
        return {"status": "done_no_tracks", "ok": True}
    log_msg(tr("web_dd_done", label="daily_discovery --init" if is_init else "daily_discovery", user=username), user=username)
    return {"status": "done", "ok": True}


def _exec_provider_download(job: dict, payload: dict) -> dict:
    job_id = job["job_id"]
    uid = str(job.get("user_id") or "").strip() or str(job.get("username") or "")
    username = str(job.get("username") or uid)
    url = payload["url"]
    target = payload.get("target", "various")
    provider_name = payload.get("provider") or detect_provider_from_url(url)
    prov = get_provider(provider_name)
    if not prov or not prov.is_available():
        raise RuntimeError(f"Provider '{provider_name}' is not installed or unavailable")

    media_mode = str(payload.get("media_mode") or "audio").strip().lower()
    video_container = str(payload.get("video_container") or "mkv").strip().lower()
    is_browser_dl = target in ("zip", "direct")
    if media_mode != "audio" and (provider_name != "ytdlp" or not is_browser_dl):
        raise RuntimeError("Video downloads are allowed only with provider=ytdlp and browser destination")

    storage = get_user_storage(uid)
    if not storage or not storage.get("dirs_confirmed"):
        if not is_browser_dl:
            raise RuntimeError(tr("storage_not_confirmed"))

    job_dir = _provider_job_dir(provider_name, job_id)
    dl_dir = job_dir / "files"
    keep_dir = False
    limits = get_server_zip_limits()
    cancel_ev = register_job_cancel(job_id)

    try:
        if is_job_cancel_requested(job_id):
            cancel_ev.set()
            return {"status": "cancelled", "cancelled": True, "created_files_count": 0, "deleted_files_count": 0}

        dl_dir.mkdir(parents=True, exist_ok=True)
        target_map = {
            "music": (str(storage.get("music_root") or "").strip(), storage.get("nc_path_music") or ""),
            "various": (str(storage.get("various_dir") or "").strip(), storage.get("nc_path_various") or ""),
            "various_albums": (str(storage.get("various_albums_dir") or "").strip(), storage.get("nc_path_various_albums") or ""),
        }
        if target in target_map:
            raw_outdir, nc_rel = target_map[target]
            if not raw_outdir:
                raise RuntimeError(f"Storage directory for target '{target}' is not configured")
            outdir = Path(raw_outdir)
        else:
            outdir, nc_rel = dl_dir, ""
        outdir.mkdir(parents=True, exist_ok=True)

        min_free_bytes = int(limits["zip_min_free_mb"]) * 1024 * 1024
        max_job_bytes = int(limits["zip_max_job_mb"]) * 1024 * 1024
        if provider_name == "ytdlp":
            yt_lim = get_ytdlp_limits()
            yt_cap_mb = int(yt_lim["max_video_mb"]) if media_mode != "audio" else int(yt_lim["max_audio_mb"])
            if yt_cap_mb > 0:
                yt_cap_bytes = yt_cap_mb * 1024 * 1024
                max_job_bytes = yt_cap_bytes if max_job_bytes <= 0 else min(max_job_bytes, yt_cap_bytes)
        max_job_files = int(limits["zip_max_files_per_job"])
        total_budget_bytes = int(limits["zip_total_budget_mb"]) * 1024 * 1024

        if is_browser_dl:
            if shutil.disk_usage(ZIP_ROOT).free < min_free_bytes:
                raise RuntimeError(f"Insufficient free disk space for ZIP (need >= {limits['zip_min_free_mb']} MB)")
            if total_budget_bytes > 0:
                used_zip_b, _ = _dir_usage_stats(ZIP_ROOT)
                if used_zip_b >= total_budget_bytes:
                    raise RuntimeError(f"Server ZIP storage budget exhausted ({limits['zip_total_budget_mb']} MB). Delete old archives first.")
        else:
            if shutil.disk_usage(outdir).free < min_free_bytes:
                raise RuntimeError(f"Insufficient free disk space on target storage (need >= {limits['zip_min_free_mb']} MB)")

        created_files: list[Path] = []
        quota_abort_reason = {"msg": ""}
        watch_stop = threading.Event()

        def _dl_progress(pct: float, stage: str, detail_txt: str = "") -> None:
            update_job_progress(job_id, pct, stage, detail_txt)

        def _watchdog() -> None:
            other_zip_bytes = 0
            last_other_scan = 0.0
            while not watch_stop.wait(3.0):
                if cancel_ev.is_set():
                    return
                if is_job_cancel_requested(job_id):
                    cancel_ev.set()
                    return
                with contextlib.suppress(OSError):
                    chk_root = ZIP_ROOT if is_browser_dl else outdir
                    if shutil.disk_usage(chk_root).free < min_free_bytes:
                        quota_abort_reason["msg"] = f"Free disk space dropped below reserve ({limits['zip_min_free_mb']} MB)"
                        cancel_ev.set()
                        return
                if is_browser_dl:
                    j_bytes, j_files = _dir_usage_stats(job_dir)
                    if max_job_bytes > 0 and j_bytes > max_job_bytes:
                        quota_abort_reason["msg"] = f"Job exceeded max ZIP size limit ({limits['zip_max_job_mb']} MB)"
                        cancel_ev.set()
                        return
                    if max_job_files > 0 and j_files > max_job_files:
                        quota_abort_reason["msg"] = f"Job exceeded max file count limit ({max_job_files})"
                        cancel_ev.set()
                        return
                    if total_budget_bytes > 0:
                        now_m = time.monotonic()
                        if (now_m - last_other_scan) >= 21.0:
                            other_zip_bytes, _ = _dir_usage_stats(ZIP_ROOT, exclude_dir=job_dir)
                            last_other_scan = now_m
                        if (other_zip_bytes + j_bytes) > total_budget_bytes:
                            quota_abort_reason["msg"] = f"Server ZIP storage budget exceeded ({limits['zip_total_budget_mb']} MB)"
                            cancel_ev.set()
                            return

        wd_thread = threading.Thread(target=_watchdog, daemon=True, name=f"dd-wd-{job_id[:8]}")
        wd_thread.start()
        try:
            update_job_progress(job_id, 15.0, "downloading", f"{provider_name} → {target}")
            log_msg(tr("web_yadal_start", job=job_id, url=url, outdir=outdir, provider=provider_name), user=username)
            dl_kwargs = {
                "target_mode": target,
                "folder_name": payload.get("folder_name", ""),
                "job_id": job_id,
                "cancel_event": cancel_ev,
                "progress_cb": _dl_progress,
                "created_files_out": created_files,
                "allow_lossy": bool(payload.get("allow_lossy")),
                "skip_non_lossless": bool(payload.get("skip_non_lossless")),
            }
            dl_sig = inspect.signature(prov.download_url).parameters
            if "resume_from_idx" in dl_sig:
                dl_kwargs["resume_from_idx"] = max(1, int(payload.get("resume_from_idx") or 1))
            if "media_mode" in dl_sig:
                dl_kwargs["media_mode"] = media_mode
            if "video_container" in dl_sig:
                dl_kwargs["video_container"] = video_container
            ok, detail = prov.download_url(url, outdir, uid, **dl_kwargs)
        finally:
            watch_stop.set()
            wd_thread.join(timeout=2)

        if not is_browser_dl and created_files:
            record_job_files(job_id, uid, created_files)

        if quota_abort_reason["msg"]:
            raise RuntimeError(quota_abort_reason["msg"])

        if detail == "cancelled" or cancel_ev.is_set() or is_job_cancel_requested(job_id):
            deleted_cnt = 0
            if not is_browser_dl and (created_files or count_job_files(job_id) > 0):
                conn_c = get_conn()
                try:
                    crow = conn_c.execute("SELECT result_json FROM jobs_queue WHERE job_id=?", (job_id,)).fetchone()
                finally:
                    conn_c.close()
                want_del = False
                if crow:
                    with contextlib.suppress(Exception):
                        want_del = bool(json.loads(crow["result_json"] or "{}").get("delete_on_cancel"))
                if want_del:
                    allowed = [Path(p) for p in (storage.get("music_root"), storage.get("discovery_dir"), storage.get("various_dir"), storage.get("various_albums_dir")) if p]
                    deleted_cnt, _ = delete_job_files(job_id, allowed)
                    log_msg(f"[DL {job_id}] Cancelled and deleted {deleted_cnt} downloaded file(s)", level="WARN", user=username)
            log_msg(f"[DL {job_id}] Cancelled by user (files_kept={max(0, len(created_files) - deleted_cnt)}, deleted={deleted_cnt})", level="WARN", user=username)
            return {
                "status": "cancelled",
                "cancelled": True,
                "created_files_count": max(0, len(created_files) - deleted_cnt),
                "deleted_files_count": deleted_cnt,
            }

        if not ok and str(detail).startswith("lossless_unavailable_confirm:"):
            rest = str(detail).split(":", 1)[1].strip()
            resume_idx = 1
            reason = rest[:200]
            if ":" in rest:
                head, tail = rest.split(":", 1)
                if head.strip().isdigit():
                    resume_idx = max(1, int(head.strip()))
                    reason = tail.strip()[:200]
            if is_browser_dl:
                keep_dir = True
                _, zip_staged_cnt = _dir_usage_stats(dl_dir)
                tot_saved = zip_staged_cnt
            else:
                tot_saved = count_job_files(job_id) or len(created_files)
            log_msg(f"[DL {job_id}] Awaiting user confirmation for lossy fallback (resume_idx={resume_idx}): {reason}", level="WARN", user=username)
            res_confirm = {
                "status": "awaiting_lossy_confirm",
                "lossless_reason": reason,
                "resume_from_idx": resume_idx,
                "created_files_count": tot_saved,
            }
            if is_browser_dl:
                res_confirm["job_dir"] = str(job_dir)
            return res_confirm

        update_job_progress(job_id, 80.0, "organizing", f"Verifying downloaded files ({provider_name})")
        resumed_idx_val = max(1, int(payload.get("resume_from_idx") or 1))
        if not ok:
            if resumed_idx_val > 1 and str(detail).startswith("resumed_no_more_tracks"):
                if is_browser_dl and _dir_usage_stats(dl_dir)[1] > 0:
                    ok = True
                    detail = "partial:resumed"
                elif not is_browser_dl and count_job_files(job_id) > 0:
                    return {
                        "status": "done_partial_error",
                        "created_files_count": count_job_files(job_id),
                        "partial_summary": "earlier_tracks_saved",
                    }
            if not ok:
                raise RuntimeError(_safe_job_error(provider_name, detail))

        partial_summary = detail[8:] if detail.startswith("partial:") else ""

        if is_browser_dl:
            files = [
                p for p in dl_dir.rglob("*")
                if not p.is_symlink() and p.is_file() and p.name != "dl_logs.txt" and is_path_inside(p, dl_dir)
            ]
            if not files:
                raise RuntimeError(tr("web_yadal_nofiles", job=job_id))

            media_only = [f for f in files if f.suffix.lower() in (VIDEO_EXTS | AUDIO_EXTS)]
            is_single_url = _is_single_item_url(url)
            auto_single_direct = (
                target == "zip"
                and media_mode != "video_separate"
                and len(media_only) == 1
                and is_single_url
            )
            is_direct_single = (target == "direct" and (is_single_url or (media_mode == "video_remux" and len(media_only) == 1)))
            if (is_direct_single or auto_single_direct) and media_only:
                ordered_media = sorted(media_only, key=lambda f: (0 if f.suffix.lower() in VIDEO_EXTS else 1, f.name))
                raw_bytes = sum(int(f.stat().st_size) for f in ordered_media)
                if max_job_bytes > 0 and raw_bytes > max_job_bytes:
                    raise RuntimeError(f"Download size ({raw_bytes // (1024*1024)} MB) exceeds max job limit ({max_job_bytes // (1024*1024)} MB)")
                if total_budget_bytes > 0:
                    used_now, _ = _dir_usage_stats(ZIP_ROOT)
                    if used_now > total_budget_bytes:
                        raise RuntimeError(f"Server temporary storage budget exceeded ({limits['zip_total_budget_mb']} MB)")
                exp_ts = time.time() + 900
                parts_meta = []
                tot_direct = len(ordered_media)
                for idx_d, src_d in enumerate(ordered_media, 1):
                    dst_d = job_dir / src_d.name
                    if dst_d.exists():
                        dst_d = job_dir / f"{src_d.stem}_{idx_d}{src_d.suffix}"
                    os.replace(src_d, dst_d)
                    parts_meta.append({
                        "part": idx_d,
                        "total": tot_direct,
                        "zip_path": str(dst_d),
                        "zip_filename": dst_d.name,
                        "size_bytes": int(dst_d.stat().st_size),
                        "ticket": secrets.token_urlsafe(24),
                        "ticket_exp": exp_ts,
                        "downloaded": False,
                        "expired": False,
                    })
                shutil.rmtree(dl_dir, ignore_errors=True)
                keep_dir = True
                first = parts_meta[0]
                log_msg(f"[DL {job_id}] Direct media file(s) ready ({tot_direct}): {first['zip_filename']}", user=username)
                return {
                    "status": "ready",
                    "zip_path": first["zip_path"],
                    "zip_filename": first["zip_filename"],
                    "job_dir": str(job_dir),
                    "ticket": first["ticket"],
                    "ticket_exp": first["ticket_exp"],
                    "parts": parts_meta,
                    "partial_summary": partial_summary,
                }

            raw_bytes = sum(int(f.stat().st_size) for f in files)
            if max_job_bytes > 0 and raw_bytes > max_job_bytes:
                raise RuntimeError(f"ZIP source size ({raw_bytes // (1024*1024)} MB) exceeds max job limit ({limits['zip_max_job_mb']} MB)")
            if max_job_files > 0 and len(files) > max_job_files:
                raise RuntimeError(f"ZIP file count ({len(files)}) exceeds limit ({max_job_files})")
            free_now = shutil.disk_usage(ZIP_ROOT).free
            if free_now < (raw_bytes + min_free_bytes):
                raise RuntimeError(f"Insufficient free disk space to pack ZIP safely (need >= {(raw_bytes + min_free_bytes) // (1024*1024)} MB)")
            if total_budget_bytes > 0:
                used_now, _ = _dir_usage_stats(ZIP_ROOT)
                if (used_now + raw_bytes) > total_budget_bytes:
                    raise RuntimeError(f"Packing ZIP would exceed server ZIP storage budget ({limits['zip_total_budget_mb']} MB)")

            part_max_mb = max(50, int(limits["zip_part_max_mb"]))
            base_name = _build_zip_basename(dl_dir, files)
            update_job_progress(job_id, 86.0, "packing_zip", f"Packing {len(files)} files (max {part_max_mb} MB/part)")
            try:
                parts_meta = _build_multipart_zips(
                    dl_dir, job_dir, files, base_name, part_max_mb * 1024 * 1024,
                    job_id=job_id, cancel_event=cancel_ev, min_free_bytes=min_free_bytes,
                )
            except InterruptedError:
                return {"status": "cancelled", "cancelled": True, "created_files_count": 0, "deleted_files_count": 0}
            shutil.rmtree(dl_dir, ignore_errors=True)
            keep_dir = True
            first = parts_meta[0]
            log_msg(f"[DL {job_id}] ZIP ready: {len(parts_meta)} part(s), base={base_name}", user=username)
            return {
                "status": "ready",
                "zip_path": first["zip_path"],
                "zip_filename": first["zip_filename"],
                "job_dir": str(job_dir),
                "ticket": first["ticket"],
                "ticket_exp": first["ticket_exp"],
                "parts": parts_meta,
                "partial_summary": partial_summary,
            }

        if cancel_ev.is_set() or is_job_cancel_requested(job_id):
            return {"status": "cancelled", "cancelled": True, "created_files_count": count_job_files(job_id) or len(created_files), "deleted_files_count": 0}

        grant_ok_end, grant_err_end = _verify_job_grant(uid, "provider_download", payload)
        if not grant_ok_end:
            log_msg(f"[DL {job_id}] Stopping post-download actions: {grant_err_end}", level="WARN", user=username)
            return {"status": "cancelled", "cancelled": True, "error": grant_err_end, "created_files_count": count_job_files(job_id) or len(created_files)}

        scan_ok = True
        if storage.get("nextcloud_enabled") and nc_rel:
            update_job_progress(job_id, 90.0, "scanning_nc", f"Nextcloud scan: {nc_rel}")
            scan_ok = run_nextcloud_scan_for_user(storage, [nc_rel], tag=f"DL {job_id}", username=username)

        nd_scan_ok = True
        nd_scan_err = ""
        u = get_user(uid)
        if not is_downloaders_only() and u and u.get("is_admin"):
            nd_scan_ok, nd_scan_err = _admin_start_scan()

        total_recorded = count_job_files(job_id) or len(created_files)
        if not scan_ok:
            log_msg(tr("dl_scan_failed"), level="WARN", user=username)
            return {
                "status": "done_scan_failed",
                "scan_failed": True,
                "nd_scan_failed": not nd_scan_ok,
                "nd_scan_error": nd_scan_err if not nd_scan_ok else "",
                "scope": target,
                "nc_paths": [nc_rel],
                "created_files_count": total_recorded,
                "partial_summary": partial_summary,
            }

        final_st = "done_partial_error" if (partial_summary or not nd_scan_ok) else "done"
        log_msg(tr("web_yadal_done", job=job_id), user=username)
        return {
            "status": final_st,
            "nd_scan_failed": not nd_scan_ok,
            "nd_scan_error": nd_scan_err if not nd_scan_ok else "",
            "created_files_count": total_recorded,
            "partial_summary": partial_summary,
        }
    finally:
        clear_job_cancel(job_id)
        if not keep_dir and job_dir.exists() and is_path_inside(job_dir, ZIP_ROOT) and job_dir.resolve() != ZIP_ROOT.resolve():
            shutil.rmtree(job_dir, ignore_errors=True)


def _exec_nextcloud_scan(job: dict, payload: dict) -> dict:
    uid = str(job.get("user_id") or "").strip() or str(job.get("username") or "")
    username = str(job.get("username") or uid)
    scope = payload.get("scope", "all")
    storage = get_user_storage(uid)
    if not storage or not storage.get("nextcloud_enabled"):
        raise RuntimeError("Nextcloud is disabled for this user")
    scope_map = {
        "music": [storage.get("nc_path_music", "")],
        "various": [storage.get("nc_path_various", "")],
        "various_albums": [storage.get("nc_path_various_albums", "")],
        "discovery": [storage.get("nc_path_discovery", "")],
        "all": [
            storage.get("nc_path_music", ""),
            storage.get("nc_path_various", ""),
            storage.get("nc_path_various_albums", ""),
            storage.get("nc_path_discovery", ""),
        ],
    }
    paths = [p for p in scope_map.get(scope, []) if p]
    job_id = str(job.get("job_id") or "")
    log_msg(tr("web_scan_start", scope=scope), user=username)
    ok = True
    total_p = max(1, len(paths))
    for idx_p, rel_p in enumerate(paths):
        pct = 10.0 + (idx_p / total_p) * 80.0
        update_job_progress(job_id, pct, "scanning_nc", f"{idx_p + 1}/{total_p}: {rel_p}")
        if not run_nextcloud_scan_for_user(storage, [rel_p], tag="NC", username=username):
            ok = False
    if not ok:
        raise RuntimeError(f"Nextcloud scan finished with warnings (scope={scope})")
    log_msg(tr("web_scan_done"), user=username)
    return {"status": "done"}


def _is_maintenance_active() -> bool:
    maint_p = Path(env_str("DD_MAINT_LOCK", "/var/lock/daily_discovery_maint.lock"))
    if not maint_p.is_file():
        return False
    try:
        fd = os.open(str(maint_p), os.O_RDONLY)
    except OSError:
        return False
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        fcntl.flock(fd, fcntl.LOCK_UN)
        return False
    except BlockingIOError:
        return True
    finally:
        os.close(fd)


def _worker_loop(lane: str = "batch") -> None:
    is_batch = (lane == "batch")
    lane_types = _BATCH_JOB_TYPES if is_batch else _INTERACTIVE_JOB_TYPES
    lane_event = _WORKER_EVENT if is_batch else _INTERACTIVE_EVENT
    last_cleanup = 0.0
    last_stage_clean = 0.0
    last_optimize = 0.0
    while True:
        try:
            if _is_maintenance_active():
                time.sleep(2.0)
                continue
            if is_batch and time.time() - last_cleanup > 60.0:
                if not DB_FILE.is_file():
                    init_db()
                cleanup_expired_zip_jobs(ZIP_ROOT)
                cleanup_old_jobs()
                with contextlib.suppress(Exception):
                    c_b = get_conn()
                    try:
                        c_b.execute(
                            "DELETE FROM playlist_schedule_batches WHERE completed_at > 0 AND completed_at < ?",
                            (time.time() - 30 * 86400.0,),
                        )
                    finally:
                        c_b.close()
                _cleanup_orphan_zip_dirs()
                if time.time() - last_stage_clean > 3600.0:
                    with contextlib.suppress(Exception):
                        _cleanup_orphan_stage_dirs()
                    last_stage_clean = time.time()
                _check_scheduled_playlist_runs()
                if time.time() - last_optimize > 86400.0:
                    with contextlib.suppress(Exception):
                        c_opt = get_conn()
                        try:
                            c_opt.execute("PRAGMA optimize;")
                        finally:
                            c_opt.close()
                    last_optimize = time.time()
                last_cleanup = time.time()

            job = claim_next_job(job_types=lane_types)
            if not job:
                lane_event.wait(timeout=3.0)
                lane_event.clear()
                continue

            job_id = job["job_id"]
            user_id = str(job.get("user_id") or "").strip()
            username = str(job.get("username") or user_id)
            job_type = job["job_type"]
            payload = json.loads(job.get("payload_json") or "{}")
            user_obj = get_user(user_id or username) or {}
            if user_obj:
                user_id = str(user_obj.get("user_id") or user_id)
                username = str(user_obj.get("username") or username)
            user_lang = user_obj.get("ui_lang") or None

            if job_type in ("discovery_run", "weekly_sync", "provider_download", "nextcloud_scan"):
                g_ok, g_err = _verify_job_grant(user_id or username, job_type, payload)
                if not g_ok:
                    log_msg(f"[JOB {job_id}] Cancelled before execution: {g_err}", level="WARN", user=username)
                    finish_job(job_id, "cancelled", result={"status": "cancelled", "reason": g_err}, error=g_err)
                    continue

            with _CURRENT_JOB_LOCK:
                _ACTIVE_LANE_JOBS[lane] = {
                    "running": True,
                    "job_id": job_id,
                    "task": f"{job_type} ({username})",
                    "user_id": user_id,
                    "username": username,
                    "started_at": time.time(),
                }
            try:
                with lang_context(user_lang):
                    if job_type == "discovery_run":
                        res = _exec_discovery_job(job, payload)
                    elif job_type == "weekly_sync":
                        res = _exec_weekly_sync_job(job, payload)
                    elif job_type == "provider_download":
                        res = _exec_provider_download(job, payload)
                    elif job_type == "nextcloud_scan":
                        res = _exec_nextcloud_scan(job, payload)
                    else:
                        raise RuntimeError(f"Unknown job_type: {job_type}")
                    finish_job(job_id, res.get("status", "done"), result=res)
            except Exception as exc:
                safe_err = _mask_sensitive(str(exc)).splitlines()[0][:180] if str(exc).strip() else "Job failed"
                with lang_context(user_lang):
                    log_msg(f"[JOB {job_id}] Failed: {safe_err}", level="ERROR", user=username)
                with contextlib.suppress(Exception):
                    finish_job(job_id, "error", error=safe_err)
            finally:
                with _CURRENT_JOB_LOCK:
                    _ACTIVE_LANE_JOBS.pop(lane, None)
        except Exception as loop_exc:
            log_msg(f"[WORKER] Recovered from loop exception: {loop_exc}", level="ERROR")
            time.sleep(2.0)


def ensure_worker_started() -> None:
    global _WORKER_STARTED, _WORKER_THREAD, _INTERACTIVE_THREAD, _WORKER_SINGLETON_FH
    with _WORKER_LOCK:
        need_batch = (not _WORKER_STARTED or _WORKER_THREAD is None or not _WORKER_THREAD.is_alive())
        need_inter = (not _WORKER_STARTED or _INTERACTIVE_THREAD is None or not _INTERACTIVE_THREAD.is_alive())
        if not need_batch and not need_inter:
            return
        if _WORKER_SINGLETON_FH is None:
            lock_p = STATE_DIR / ".web_worker.lock"
            lock_p.parent.mkdir(parents=True, exist_ok=True)
            fh = lock_p.open("a+", encoding="utf-8")
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                fh.close()
                log_msg("[WORKER] Another web process already owns dd-worker lock; skipping duplicate worker (use --workers 1)", level="WARN")
                return
            fh.seek(0)
            fh.truncate()
            fh.write(f"{os.getpid()}\n")
            fh.flush()
            _WORKER_SINGLETON_FH = fh
        if not _WORKER_STARTED:
            init_db()
            mark_interrupted_jobs()
            cleanup_expired_zip_jobs(ZIP_ROOT)
            _cleanup_orphan_zip_dirs()
        if need_batch:
            _WORKER_THREAD = threading.Thread(target=_worker_loop, kwargs={"lane": "batch"}, daemon=True, name="dd-worker-batch")
            _WORKER_THREAD.start()
        if need_inter:
            _INTERACTIVE_THREAD = threading.Thread(target=_worker_loop, kwargs={"lane": "interactive"}, daemon=True, name="dd-worker-interactive")
            _INTERACTIVE_THREAD.start()
        _WORKER_STARTED = True


def wake_worker() -> None:
    ensure_worker_started()
    _WORKER_EVENT.set()
    _INTERACTIVE_EVENT.set()