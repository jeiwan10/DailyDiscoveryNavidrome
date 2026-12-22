#!/usr/bin/env python3
import contextlib
import os
import shlex
import shutil
import sqlite3
import subprocess
import time
from pathlib import Path
from typing import Callable

from discovery_modules.config import env_str
from discovery_modules.db import (
    get_conn,
    is_managed_file,
    list_managed_files_fifo,
    normalize_managed_path,
    register_managed_file,
    unregister_managed_file,
    upsert_user_storage,
)
from discovery_modules.i18n import tr
from discovery_modules.logger import log_debug, log_msg

AUDIO_EXTS = {".flac", ".mp3", ".m4a", ".aac", ".ogg", ".opus", ".wav", ".alac"}


def discover_navidrome_libraries() -> list[dict]:
    """Read-only inspection of navidrome.db to suggest library paths."""
    db_path_str = env_str("NAVIDROME_DB_PATH", "")
    candidates = [Path(db_path_str)] if db_path_str else [
        Path("/var/lib/navidrome/navidrome.db"),
        Path("/opt/navidrome/navidrome.db"),
    ]
    for db_path in candidates:
        try:
            if not db_path.is_file():
                continue
            conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=5.0)
            conn.row_factory = sqlite3.Row
            rows = conn.execute("SELECT id, name, path FROM library ORDER BY id ASC").fetchall()
            conn.close()
            return [{"id": r["id"], "name": r["name"], "path": r["path"]} for r in rows if r["path"]]
        except Exception as exc:
            log_debug(f"Could not read navidrome.db ({db_path}) in RO mode: {exc}")
    return []


def is_safe_regular_file_inside(path: Path, root_dir: Path, *, allow_symlink: bool = False) -> tuple[bool, str]:
    if path.is_symlink():
        if not allow_symlink:
            return False, "symlink"
        try:
            parent_resolved = path.parent.resolve(strict=True)
            root_resolved = root_dir.resolve(strict=True)
            parent_resolved.relative_to(root_resolved)
            return True, ""
        except Exception:
            return False, "outside_root"
    if not path.exists():
        return False, "missing"
    if not path.is_file():
        return False, "not_regular_file"
    try:
        resolved = path.resolve(strict=True)
        root_resolved = root_dir.resolve(strict=True)
        resolved.relative_to(root_resolved)
    except Exception:
        return False, "outside_root"
    return True, ""


def pick_free_target(target_dir: Path, src_path: Path) -> Path:
    candidate = target_dir / src_path.name
    if not candidate.exists():
        return candidate
    ts = int(time.time())
    for idx in range(1, 10000):
        cand = target_dir / f"{src_path.stem}_{ts}_{idx}{src_path.suffix}"
        if not cand.exists():
            return cand
    return target_dir / f"{src_path.stem}_{ts}_{os.urandom(3).hex()}{src_path.suffix}"


def resolve_occ_cmd(storage_cmd: str = "") -> str:
    if storage_cmd and storage_cmd.strip():
        return storage_cmd.strip()
    try:
        from discovery_modules.db import get_setting
        glob = get_setting("global_nc_occ_cmd", "").strip()
        if glob:
            return glob
    except Exception:
        pass
    return env_str("NEXTCLOUD_OCC_CMD", "").strip()


def run_nextcloud_scan_for_user(storage: dict, rel_paths: list[str], tag: str = "NC", username: str = "") -> bool:
    if not storage.get("nextcloud_enabled"):
        return True
    occ_cmd = resolve_occ_cmd(str(storage.get("nc_occ_cmd") or ""))
    if not occ_cmd:
        return True
    base_cmd = shlex.split(occ_cmd)
    ok_all = True
    for rel in rel_paths:
        if not rel:
            continue
        try:
            proc = subprocess.run(base_cmd + ["files:scan", f"--path={rel}"], capture_output=True, text=True, timeout=600)
            if proc.returncode != 0:
                log_msg(tr("nc_scan_warn", rel=rel, err=proc.stderr.strip() or proc.stdout.strip()), level="WARN", user=username)
                ok_all = False
            else:
                log_msg(tr("nc_scan_ok", rel=rel), user=username)
        except Exception as exc:
            log_msg(tr("nc_scan_exc", rel=rel, exc=exc), level="ERROR", user=username, exc=exc)
            ok_all = False
    return ok_all


def _is_non_public_host(host: str) -> bool:
    h = host.strip().lower().split(":")[0].strip("[]")
    return not h or h in ("localhost", "127.0.0.1", "::1") or h.startswith("127.")


def detect_nextcloud_public_url(storage: dict, *, force_refresh: bool = False) -> str:
    """Resolves public Nextcloud URL via NEXTCLOUD_URL env or `occ config:system:get` (cached in SQLite)."""
    explicit = env_str("NEXTCLOUD_URL", "") or str(storage.get("nc_url") or "").strip()
    if explicit:
        return explicit.rstrip("/")
    if not storage.get("nextcloud_enabled"):
        return ""
    occ_cmd = (storage.get("nc_occ_cmd") or env_str("NEXTCLOUD_OCC_CMD", "")).strip()
    if not occ_cmd:
        return ""

    import hashlib, json
    from discovery_modules.db import get_setting, set_setting

    cache_key = "nc_url_cache:" + hashlib.sha256(occ_cmd.encode("utf-8")).hexdigest()[:12]
    if not force_refresh:
        raw_cache = get_setting(cache_key, "")
        if raw_cache:
            with contextlib.suppress(Exception):
                cached = json.loads(raw_cache)
                ttl = 3600 if cached.get("url") else 300
                if (time.time() - float(cached.get("ts", 0))) < ttl:
                    return str(cached.get("url") or "")

    base_cmd = shlex.split(occ_cmd)

    def _occ_get(key: str) -> list[str]:
        try:
            proc = subprocess.run(
                base_cmd + ["config:system:get", key],
                capture_output=True, text=True, timeout=8,
            )
            if proc.returncode == 0:
                return [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
        except Exception:
            pass
        return []

    detected = ""
    cli_urls = _occ_get("overwrite.cli.url")
    if cli_urls:
        cand = cli_urls[0].rstrip("/")
        if cand.startswith(("http://", "https://")):
            host_part = cand.split("://", 1)[1].split("/", 1)[0]
            if not _is_non_public_host(host_part):
                detected = cand

    if not detected:
        proto = (_occ_get("overwriteprotocol") or ["https"])[0].lower()
        if proto not in ("http", "https"):
            proto = "https"
        webroot = (_occ_get("overwritewebroot") or [""])[0].strip()
        if webroot and not webroot.startswith("/"):
            webroot = "/" + webroot
        webroot = webroot.rstrip("/")

        ow_host = (_occ_get("overwritehost") or [""])[0].strip()
        if ow_host and not _is_non_public_host(ow_host):
            detected = f"{proto}://{ow_host}{webroot}"
        else:
            domains = [d for d in _occ_get("trusted_domains") if not _is_non_public_host(d)]
            fqdns = [d for d in domains if any(c.isalpha() for c in d)]
            chosen = fqdns[0] if fqdns else (domains[0] if domains else "")
            if chosen:
                detected = f"{proto}://{chosen}{webroot}"

    with contextlib.suppress(Exception):
        set_setting(cache_key, json.dumps({"url": detected, "ts": time.time()}))
    return detected


def confirm_and_setup_user_storage(
    username: str,
    *,
    music_root: str,
    discovery_dir: str,
    various_dir: str,
    various_albums_dir: str,
    nextcloud_enabled: bool,
    nc_occ_cmd: str = "",
    nc_path_music: str = "",
    nc_path_discovery: str = "",
    nc_path_various: str = "",
    nc_path_various_albums: str = "",
    persist_db: bool = True,
    conn: sqlite3.Connection | None = None,
    progress_cb: Callable[[str, int, str], None] | None = None,
) -> tuple[bool, str]:
    """
    Validates paths, creates directories with sticky bit 1775, verifies Nextcloud if enabled.
    On any error: rolls back permissions; NEVER deletes pre-existing directories.
    """
    def _report(step: str, pct: int, detail: str = "") -> None:
        if progress_cb:
            with contextlib.suppress(Exception):
                progress_cb(step, pct, detail)

    _report("validating", 15, "Validating paths...")
    if not all([music_root.strip(), discovery_dir.strip(), various_dir.strip(), various_albums_dir.strip()]):
        msg = "All four storage paths (music_root, discovery_dir, various_dir, various_albums_dir) are required"
        _report("error", 100, msg)
        return False, msg

    root_p = Path(music_root).resolve()
    disc_p = Path(discovery_dir).resolve()
    if disc_p == root_p:
        msg = "discovery_dir must be inside music_root and cannot equal music_root"
        _report("error", 100, msg)
        return False, msg
    try:
        disc_p.relative_to(root_p)
    except ValueError:
        msg = "discovery_dir must be inside music_root"
        _report("error", 100, msg)
        return False, msg

    dirs_to_prepare = [
        ("DailyDiscovery", Path(discovery_dir)),
        ("Various", Path(various_dir)),
        ("Various Albums", Path(various_albums_dir)),
    ]
    pre_existing: list[tuple[str, Path, int | None]] = []
    newly_created: list[Path] = []
    touched_perms: list[tuple[Path, int]] = []

    def rollback() -> str:
        for d, old_mode in reversed(touched_perms):
            with contextlib.suppress(OSError):
                os.chmod(d, old_mode)
        for d in reversed(newly_created):
            with contextlib.suppress(OSError):
                if d.exists() and not any(d.iterdir()):
                    d.rmdir()
        existing_names = ", ".join(str(p) for _, p, _ in pre_existing)
        if existing_names:
            msg = tr("storage_rollback_existing", dirs=existing_names)
            log_msg(msg, level="WARN", user=username)
            return msg
        return "Permissions rolled back."

    try:
        if not root_p.exists():
            msg = f"music_root does not exist: {music_root}"
            _report("error", 100, msg)
            return False, msg

        _report("creating_dirs", 35, "Preparing folders...")
        for label, d in dirs_to_prepare:
            if d.exists():
                old_mode = d.stat().st_mode & 0o7777
                pre_existing.append((label, d, old_mode))
                touched_perms.append((d, old_mode))
            else:
                d.mkdir(parents=True, exist_ok=True)
                newly_created.append(d)

        _report("setting_perms", 60, "Applying 1775 permissions...")
        for _, d in dirs_to_prepare:
            os.chmod(d, 0o1775)
            probe = d / f".dd_probe_{os.getpid()}"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()

        if nextcloud_enabled:
            _report("scanning_nc", 80, "Running Nextcloud occ scan...")
            test_storage = {
                "nextcloud_enabled": 1,
                "nc_occ_cmd": resolve_occ_cmd(nc_occ_cmd),
            }
            paths_to_scan = [p for p in (nc_path_discovery, nc_path_various, nc_path_various_albums) if p]
            if not paths_to_scan:
                note = rollback()
                msg = f"Nextcloud enabled but no NC paths provided. {note}"
                _report("error", 100, msg)
                return False, msg
            if not run_nextcloud_scan_for_user(test_storage, paths_to_scan, username=username):
                note = rollback()
                msg = f"Nextcloud occ scan failed. {note}"
                _report("error", 100, msg)
                return False, msg

        _report("saving_db", 95, "Saving storage config...")
        if persist_db:
            upsert_user_storage(
                username,
                conn=conn,
                music_root=music_root,
                discovery_dir=discovery_dir,
                various_dir=various_dir,
                various_albums_dir=various_albums_dir,
                nextcloud_enabled=1 if nextcloud_enabled else 0,
                nc_occ_cmd=nc_occ_cmd,
                nc_path_music=nc_path_music,
                nc_path_discovery=nc_path_discovery,
                nc_path_various=nc_path_various,
                nc_path_various_albums=nc_path_various_albums,
                dirs_confirmed=1,
            )
        ok_msg = "Storage confirmed and configured (1775)."
        _report("done", 100, ok_msg)
        return True, ok_msg
    except Exception as exc:
        log_msg(f"Storage setup error: {exc}", level="ERROR", user=username, exc=exc)
        note = rollback()
        err_msg = f"{exc}. {note}"
        _report("error", 100, err_msg)
        return False, err_msg


def get_dir_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    total = 0
    for root, _, files in os.walk(path):
        for fn in files:
            fp = Path(root) / fn
            with contextlib.suppress(OSError):
                if fp.is_file() and not fp.is_symlink():
                    total += fp.stat().st_size
    return total


def enforce_user_quota(
    username: str,
    discovery_dir: Path,
    quota_gb: float | None,
    active_song_paths: set[str],
    *,
    confirmed_unstarred_paths: set[str],
    active_song_norms: set[str] | None = None,
    active_song_ids: set[str] | None = None,
    song_id_to_path: dict[str, str] | None = None,
    dry_run: bool = False,
) -> bool:
    if quota_gb is None or quota_gb <= 0 or not discovery_dir.exists():
        return False
    limit_bytes = int(quota_gb * (1024 ** 3))
    cur_bytes = get_dir_size_bytes(discovery_dir)
    if cur_bytes <= limit_bytes:
        return False

    protected_paths = set(active_song_paths)
    if active_song_ids and song_id_to_path:
        for sid in active_song_ids:
            if sid in song_id_to_path:
                protected_paths.add(song_id_to_path[sid])

    active_norms = active_song_norms or set()
    changed = False
    for entry in list_managed_files_fifo(username):
        if cur_bytes <= limit_bytes:
            break
        fp = Path(entry["file_path"])
        mpath = normalize_managed_path(fp)
        if mpath in protected_paths or (entry.get("norm") and entry["norm"] in active_norms):
            continue
        if mpath not in confirmed_unstarred_paths:
            log_debug(f"[QUOTA] Skipping unknown/starred status: {fp.name}", user=username)
            continue
        ok, _ = is_safe_regular_file_inside(fp, discovery_dir, allow_symlink=True)
        if not ok:
            if not fp.exists() and not fp.is_symlink():
                unregister_managed_file(fp)
            continue
        size_b = int(entry.get("size_bytes") or (fp.stat().st_size if not fp.is_symlink() else 0))
        log_msg(tr("quota_evict", mb=size_b / (1024 * 1024), name=fp.name), user=username)
        if not dry_run:
            fp.unlink(missing_ok=True)
            unregister_managed_file(fp)
            changed = True
        cur_bytes -= size_b
    return changed


def index_library_songs(songs: list[dict], music_root: Path) -> None:
    if not songs or not music_root.exists():
        return
    now = time.time()
    rows = []
    for s in songs:
        rel = (s.get("path") or "").lstrip("/")
        if not rel:
            continue
        fp = music_root / rel
        with contextlib.suppress(OSError):
            if fp.is_file():
                st = fp.stat()
                rows.append((s["norm"], s["artist_norm"], str(fp.resolve()), st.st_dev, st.st_size, now))
    if not rows:
        return
    conn = get_conn()
    try:
        conn.execute("BEGIN IMMEDIATE;")
        conn.executemany(
            "INSERT INTO global_library_index(norm, artist_norm, file_path, dev_id, size_bytes, updated_at) "
            "VALUES(?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(file_path) DO UPDATE SET norm=excluded.norm, dev_id=excluded.dev_id, size_bytes=excluded.size_bytes, updated_at=excluded.updated_at",
            rows,
        )
        conn.execute("COMMIT;")
    except Exception:
        with contextlib.suppress(Exception):
            conn.execute("ROLLBACK;")
    finally:
        conn.close()


def find_and_link_from_global_index(
    username: str,
    norm: str,
    discovery_dir: Path,
    *,
    nextcloud_enabled: bool,
    dry_run: bool = False,
) -> Path | None:
    if not norm or not discovery_dir.exists():
        return None
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT file_path, dev_id FROM global_library_index WHERE norm=?",
            (norm,),
        ).fetchall()
    finally:
        conn.close()

    if not rows:
        return None

    target_dev = discovery_dir.stat().st_dev
    for r in rows:
        src = Path(r["file_path"])
        if not src.is_file():
            continue
        with contextlib.suppress(ValueError):
            src.resolve().relative_to(discovery_dir.resolve())
            continue

        dst = pick_free_target(discovery_dir, src)
        src_dev = src.stat().st_dev
        if src_dev == target_dev:
            log_msg(tr("dedup_hardlink", name=src.name), user=username)
            if not dry_run:
                os.link(src, dst)
                register_managed_file(username, dst, norm, "dedup_hardlink")
            return dst
        elif not nextcloud_enabled:
            log_msg(tr("dedup_symlink", name=src.name), user=username)
            if not dry_run:
                os.symlink(src, dst)
                register_managed_file(username, dst, norm, "dedup_symlink", target_path=str(src.resolve()))
            return dst
        else:
            log_msg(tr("dedup_copy", name=src.name), user=username)
            if not dry_run:
                shutil.copy2(src, dst)
                register_managed_file(username, dst, norm, "dedup_copy")
            return dst
    return None


def safe_handle_managed_file(
    username: str,
    full_path: Path,
    discovery_dir: Path,
    various_dir: Path,
    *,
    action: str,
) -> bool:
    """Two-level guard: path must be inside discovery_dir AND registered in managed_files."""
    ok_path, reason = is_safe_regular_file_inside(full_path, discovery_dir, allow_symlink=True)
    if not ok_path:
        if reason != "missing":
            log_msg(tr("dd_path_guard", path=str(full_path), reason=reason), level="WARN", user=username)
        return False
    if not is_managed_file(username, full_path):
        log_msg(tr("dd_path_guard", path=str(full_path), reason="not_in_managed_files"), level="WARN", user=username)
        return False

    if action == "move":
        various_dir.mkdir(parents=True, exist_ok=True)
        target = pick_free_target(various_dir, full_path)
        log_msg(tr("keep_liked", name=full_path.name), user=username)
        if full_path.is_symlink():
            if full_path.exists():
                shutil.copy2(str(full_path.resolve()), str(target))
            full_path.unlink(missing_ok=True)
        else:
            shutil.move(str(full_path), str(target))
        unregister_managed_file(full_path)
        return True
    elif action == "delete":
        full_path.unlink(missing_ok=True)
        unregister_managed_file(full_path)
        return True
    return False