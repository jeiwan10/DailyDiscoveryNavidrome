#!/usr/bin/env python3
import contextlib
import errno
import fcntl
import hashlib
import json
import os
import stat
import re
import shlex
import shutil
import sqlite3
import subprocess
import time
from pathlib import Path
from typing import Callable

from discovery_modules.config import LOGS_DIR, SCRIPT_DIR, STATE_DIR, env_bool, env_str
from discovery_modules.db import (
    fingerprint_file_nofollow,
    get_conn,
    get_managed_file,
    is_managed_file,
    list_managed_files_fifo,
    mark_managed_file_status,
    normalize_managed_path,
    register_managed_file,
    resolve_user_id,
    unregister_managed_file,
    upsert_user_storage,
)
from discovery_modules.i18n import tr
from discovery_modules.logger import log_debug, log_msg
from discovery_modules.providers.base import build_sanitized_subprocess_env, move_file_unique_atomic

AUDIO_EXTS = {".flac", ".mp3", ".m4a", ".m4b", ".mp4", ".aac", ".ogg", ".oga", ".opus", ".wav", ".wave", ".alac", ".aiff", ".aif", ".ape", ".wv", ".tta", ".wma", ".mka", ".dsf", ".dff"}


_FICLONE_IOCTL = 0x40049409  # Linux _IOW(0x94, 9, int)
_REFLINK_MEM_CACHE: dict[tuple[str, int], dict] = {}
_REFLINK_FAIL_PAIRS: set[tuple[int, int]] = set()


def _probe_single_dir_reflink(target_dir: Path) -> dict:
    """Runs a ~1ms Linux FICLONE ioctl probe on target_dir without leaving temp files."""
    res = {"path": str(target_dir), "st_dev": 0, "supported": False, "reason": "missing"}
    if not target_dir.is_dir():
        return res
    try:
        st_info = os.stat(str(target_dir))
        res["st_dev"] = int(st_info.st_dev)
    except OSError as exc:
        res["reason"] = f"stat_error:{exc.errno}"
        return res

    src_p = target_dir / f".dd_rf_src_{os.getpid()}_{os.urandom(3).hex()}"
    dst_p = target_dir / f".dd_rf_dst_{os.getpid()}_{os.urandom(3).hex()}"
    src_fd = -1
    dst_fd = -1
    try:
        src_fd = os.open(str(src_p), os.O_RDWR | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
        os.write(src_fd, b"dd-reflink-probe")
        dst_fd = os.open(str(dst_p), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
        fcntl.ioctl(dst_fd, _FICLONE_IOCTL, src_fd)
        res["supported"] = True
        res["reason"] = "ok"
    except OSError as exc:
        if exc.errno in (errno.EOPNOTSUPP, errno.EINVAL, errno.ENOTTY):
            res["reason"] = "unsupported_fs"
        elif exc.errno == errno.EXDEV:
            res["reason"] = "cross_device"
        elif exc.errno in (errno.EROFS, errno.EACCES, errno.EPERM):
            res["reason"] = "not_writable"
        else:
            res["reason"] = f"os_error:{exc.errno}"
    finally:
        if dst_fd >= 0:
            with contextlib.suppress(OSError):
                os.close(dst_fd)
        if src_fd >= 0:
            with contextlib.suppress(OSError):
                os.close(src_fd)
        with contextlib.suppress(OSError):
            dst_p.unlink(missing_ok=True)
        with contextlib.suppress(OSError):
            src_p.unlink(missing_ok=True)
    return res


def _confirmed_music_roots() -> list[Path]:
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT DISTINCT music_root FROM user_storage WHERE dirs_confirmed=1 AND music_root != ''"
        ).fetchall()
    finally:
        conn.close()
    roots: list[Path] = []
    seen: set[str] = set()
    for r in rows:
        raw = str(r["music_root"] or "").strip()
        if not raw:
            continue
        p = Path(raw)
        if p.is_dir():
            rp = str(p.resolve())
            if rp not in seen:
                seen.add(rp)
                roots.append(Path(rp))
    if not roots:
        env_mr = env_str("MUSIC_ROOT", "")
        if env_mr and Path(env_mr).is_dir():
            roots.append(Path(env_mr).resolve())
    return roots


def _confirmed_discovery_dirs() -> list[Path]:
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT DISTINCT discovery_dir FROM user_storage WHERE dirs_confirmed=1 AND discovery_dir != ''"
        ).fetchall()
    finally:
        conn.close()
    dirs: list[Path] = []
    seen: set[str] = set()
    for r in rows:
        raw = str(r["discovery_dir"] or "").strip()
        if not raw:
            continue
        p = Path(raw)
        if p.exists():
            rp = str(p.resolve())
            if rp not in seen:
                seen.add(rp)
                dirs.append(Path(rp))
    return dirs


def probe_music_reflink_support(*, force: bool = False, extra_root: Path | None = None) -> dict:
    """Checks FICLONE support cached by (resolved_path, st_dev) across confirmed music roots."""
    from discovery_modules.db import get_setting, set_setting

    roots = _confirmed_music_roots()
    if extra_root is not None and extra_root.is_dir():
        ep = extra_root.resolve()
        if ep not in roots:
            roots.append(ep)

    persisted: dict = {}
    if not force:
        with contextlib.suppress(Exception):
            raw_c = get_setting("dedup_reflink_probe_cache", "")
            if raw_c:
                persisted = json.loads(raw_c) if isinstance(json.loads(raw_c), dict) else {}

    details: list[dict] = []
    seen_devs: set[int] = set()
    dirty = False
    for rpath in roots:
        try:
            dev_id = int(os.stat(str(rpath)).st_dev)
        except OSError as exc:
            details.append({"path": str(rpath), "st_dev": 0, "supported": False, "reason": f"stat_error:{exc.errno}"})
            continue
        seen_devs.add(dev_id)
        ckey_mem = (str(rpath), dev_id)
        ckey_db = f"{rpath}::{dev_id}"
        if not force and ckey_mem in _REFLINK_MEM_CACHE:
            details.append(dict(_REFLINK_MEM_CACHE[ckey_mem]))
            continue
        if not force and ckey_db in persisted and isinstance(persisted[ckey_db], dict):
            entry = dict(persisted[ckey_db])
            _REFLINK_MEM_CACHE[ckey_mem] = entry
            details.append(entry)
            continue
        probed = _probe_single_dir_reflink(rpath)
        _REFLINK_MEM_CACHE[ckey_mem] = probed
        persisted[ckey_db] = probed
        details.append(probed)
        dirty = True

    if dirty or force:
        with contextlib.suppress(Exception):
            set_setting("dedup_reflink_probe_cache", json.dumps(persisted, ensure_ascii=False))
        if force:
            _REFLINK_FAIL_PAIRS.clear()

    any_ok = any(bool(d.get("supported")) for d in details)
    all_ok = bool(details) and all(bool(d.get("supported")) for d in details)
    cross_dev = len(seen_devs) > 1
    return {
        "reflink_supported": all_ok if details else False,
        "reflink_any_supported": any_ok,
        "cross_device_roots": cross_dev,
        "mounts": details,
    }


def get_dedup_settings(*, probe_fs: bool = False, force_probe: bool = False) -> dict:
    """Returns effective cross-user dedup settings (DB overrides .env defaults)."""
    from discovery_modules.db import get_setting

    raw_en = get_setting("dedup_cross_user", "").strip()
    if raw_en in ("0", "1"):
        cross_en = (raw_en == "1")
    else:
        cross_en = env_bool("DEDUP_CROSS_USER", False)

    raw_mode = get_setting("dedup_cross_user_mode", "").strip().lower()
    if raw_mode not in ("copy", "hardlink", "reflink"):
        raw_mode = env_str("DEDUP_CROSS_USER_MODE", "copy" if not cross_en else "hardlink").strip().lower()
    if raw_mode not in ("copy", "hardlink", "reflink"):
        raw_mode = "hardlink" if cross_en else "copy"

    out = {
        "dedup_cross_user": cross_en,
        "mode": raw_mode,
        "space_saving_links": raw_mode in ("hardlink", "reflink"),
    }
    if probe_fs:
        out["fs_probe"] = probe_music_reflink_support(force=force_probe)
    return out


def set_dedup_settings(*, dedup_cross_user: bool, space_saving_links: bool, mode: str) -> dict:
    """Validates and saves cross-user dedup & space-saving mode; rejects reflink if FS lacks FICLONE."""
    from discovery_modules.db import db_tx, set_setting

    eff_mode = (mode or "copy").strip().lower()
    if not dedup_cross_user or not space_saving_links:
        eff_mode = "copy"
    if eff_mode not in ("copy", "hardlink", "reflink"):
        raise ValueError("Invalid dedup mode (must be copy, hardlink, or reflink)")
    if eff_mode == "reflink":
        probe = probe_music_reflink_support(force=True)
        if not probe.get("reflink_supported"):
            bad = [f"{m['path']} ({m['reason']})" for m in probe.get("mounts", []) if not m.get("supported")]
            raise ValueError(f"Filesystem does not support reflink (FICLONE): {', '.join(bad) or 'no confirmed music_root'}")
    with db_tx() as conn:
        set_setting("dedup_cross_user", "1" if dedup_cross_user else "0", conn=conn)
        set_setting("dedup_cross_user_mode", eff_mode, conn=conn)
    return get_dedup_settings(probe_fs=True, force_probe=False)


def _try_reflink_copy(src: Path, dst: Path) -> tuple[bool, int]:
    """Creates a CoW reflink via Linux FICLONE without following symlinks."""
    src_fd = -1
    dst_fd = -1
    try:
        src_fd = os.open(str(src), os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        dst_fd = os.open(str(dst), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o644)
        fcntl.ioctl(dst_fd, _FICLONE_IOCTL, src_fd)
        with contextlib.suppress(OSError):
            os.fchmod(dst_fd, 0o644)
        return True, 0
    except OSError as exc:
        err_no = int(exc.errno or 0)
        if dst_fd >= 0:
            with contextlib.suppress(OSError):
                dst.unlink(missing_ok=True)
        return False, err_no
    finally:
        if dst_fd >= 0:
            with contextlib.suppress(OSError):
                os.close(dst_fd)
        if src_fd >= 0:
            with contextlib.suppress(OSError):
                os.close(src_fd)


def _safe_copy_regular_nofollow(src: Path, dst: Path) -> Path:
    src_fd = os.open(str(src), os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    try:
        st_s = os.fstat(src_fd)
        if not os.path.samestat(st_s, os.lstat(str(src))) or not stat.S_ISREG(st_s.st_mode):
            raise OSError(errno.ELOOP, "Source must be a regular non-symlink file")
        tmp_dst = dst.parent / f".dd_cp_{os.getpid()}_{os.urandom(3).hex()}{dst.suffix}"
        dst_fd = os.open(str(tmp_dst), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o644)
        try:
            while True:
                chunk = os.read(src_fd, 1024 * 1024)
                if not chunk:
                    break
                mv = memoryview(chunk)
                while mv:
                    written = os.write(dst_fd, mv)
                    if written <= 0:
                        raise OSError(errno.EIO, "Short write during file copy")
                    mv = mv[written:]
            with contextlib.suppress(OSError):
                os.fchmod(dst_fd, 0o644)
            os.fsync(dst_fd)
        except BaseException:
            os.close(dst_fd)
            with contextlib.suppress(OSError):
                tmp_dst.unlink(missing_ok=True)
            raise
        os.close(dst_fd)
        try:
            cand = dst
            idx = 0
            while True:
                try:
                    os.link(str(tmp_dst), str(cand))
                    return cand.resolve()
                except FileExistsError:
                    idx += 1
                    cand = dst.parent / f"{dst.stem}_{idx}{dst.suffix}"
        finally:
            with contextlib.suppress(OSError):
                tmp_dst.unlink(missing_ok=True)
    finally:
        os.close(src_fd)


def discover_navidrome_user_libraries() -> dict[str, list[dict]]:
    """Read-only lookup of per-user library mappings from navidrome.db (supports multi-library user_library table)."""
    db_path_str = env_str("NAVIDROME_DB_PATH", "")
    candidates = [Path(db_path_str)] if db_path_str else [
        Path("/var/lib/navidrome/navidrome.db"),
        Path("/opt/navidrome/navidrome.db"),
    ]
    out: dict[str, list[dict]] = {}
    for db_path in candidates:
        try:
            if not db_path.is_file():
                continue
            conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=5.0)
            conn.row_factory = sqlite3.Row
            try:
                tables = {str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
                if "library" not in tables:
                    continue
                if "user_library" in tables:
                    rows = conn.execute(
                        "SELECT ul.user_id, l.id, l.name, l.path "
                        "FROM user_library ul JOIN library l ON l.id = ul.library_id "
                        "ORDER BY l.id ASC"
                    ).fetchall()
                    for r in rows:
                        if r["path"]:
                            out.setdefault(str(r["user_id"]), []).append(
                                {"id": r["id"], "name": r["name"], "path": r["path"]}
                            )
                else:
                    all_libs = [
                        {"id": r["id"], "name": r["name"], "path": r["path"]}
                        for r in conn.execute("SELECT id, name, path FROM library ORDER BY id ASC").fetchall()
                        if r["path"]
                    ]
                    if all_libs and "user" in tables:
                        for ur in conn.execute("SELECT id FROM user").fetchall():
                            out[str(ur["id"])] = list(all_libs)
            finally:
                conn.close()
            if out:
                return out
        except Exception as exc:
            log_debug(f"Could not read user libraries from navidrome.db ({db_path}): {exc}")
    return out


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


def is_path_inside(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except Exception:
        return False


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


def get_trusted_occ_profiles() -> dict[str, str]:
    """Returns admin-defined trusted Nextcloud OCC commands keyed by profile name."""
    import json
    try:
        from discovery_modules.db import get_setting
        raw = get_setting("nc_occ_profiles", "{}")
        data = json.loads(raw or "{}")
        if isinstance(data, dict):
            return {
                str(k).strip(): str(v).strip()
                for k, v in data.items()
                if str(k).strip() and str(v).strip()
            }
    except Exception:
        pass
    return {}


def resolve_occ_cmd(storage: dict | str | None = None) -> str:
    """
    Resolves an OCC command strictly from trusted admin settings.
    Never executes arbitrary user_storage.nc_occ_cmd (even legacy rows).
    """
    profile_name = ""
    if isinstance(storage, dict):
        profile_name = str(storage.get("nc_occ_profile") or "").strip()
    elif isinstance(storage, str):
        profile_name = storage.strip()

    if profile_name:
        return get_trusted_occ_profiles().get(profile_name, "")

    try:
        from discovery_modules.db import get_setting
        glob = get_setting("global_nc_occ_cmd", "").strip()
        if glob:
            return glob
    except Exception:
        pass
    return env_str("NEXTCLOUD_OCC_CMD", "").strip()




_FORBIDDEN_CHMOD_ROOTS = (
    Path("/"),
    Path("/etc"),
    Path("/usr"),
    Path("/var"),
    Path("/bin"),
    Path("/sbin"),
    Path("/lib"),
    Path("/lib64"),
    Path("/boot"),
    Path("/proc"),
    Path("/sys"),
    Path("/dev"),
    Path("/root"),
    Path("/home"),
    Path("/srv"),
    Path("/mnt"),
    Path("/media"),
    Path("/opt"),
)

_FORBIDDEN_SYMLINK_SUBTREES = (
    Path("/etc"),
    Path("/proc"),
    Path("/sys"),
    Path("/dev"),
    Path("/root"),
)


def _is_forbidden_exec_path(raw_path: str) -> bool:
    p = Path(raw_path)
    if not p.is_absolute():
        return False
    res = p.resolve() if p.exists() else Path(os.path.abspath(raw_path))
    for bad in (Path("/tmp"), Path("/var/tmp"), Path("/dev/shm"), STATE_DIR.resolve(), LOGS_DIR.resolve(), SCRIPT_DIR.resolve()):
        if res == bad or res.is_relative_to(bad):
            return True
    return False


def _verify_host_nextcloud_occ(occ_raw: str, *, require_accessible: bool) -> tuple[bool, str]:
    occ_p = Path(occ_raw)
    if not occ_p.is_absolute() or _is_forbidden_exec_path(occ_raw):
        return False, "Host occ path must be an absolute path outside temporary/app directories."
    nc_dir = occ_p.parent
    if not os.access(nc_dir, os.R_OK | os.X_OK):
        if require_accessible:
            return False, f"Nextcloud directory is not accessible or missing: {nc_dir}"
        return True, ""
    if occ_p.is_symlink() or not occ_p.is_file():
        return False, f"occ must be a regular non-symlink file: {occ_raw}"
    missing = [req for req in ("console.php", "version.php") if not (nc_dir / req).is_file()]
    if not (nc_dir / "core").is_dir():
        missing.append("core/")
    if not (nc_dir / "config" / "config.php").is_file():
        missing.append("config/config.php")
    if missing:
        return False, f"Directory '{nc_dir}' does not look like a Nextcloud root (missing: {', '.join(missing)})."
    return True, ""


def _is_php_occ_tail(tokens: list[str], *, verify_host: bool = False, require_accessible: bool = True) -> tuple[bool, str]:
    if not tokens:
        return False, "Empty occ command."
    if len(tokens) == 1:
        p = tokens[0]
        if not (p.endswith("/occ") and ".." not in p.split("/") and not p.startswith("-")):
            return False, "occ path must end with '/occ'."
        if verify_host:
            return _verify_host_nextcloud_occ(p, require_accessible=require_accessible)
        return True, ""
    php_bin = tokens[0]
    exe = Path(php_bin).name
    if not re.fullmatch(r"php(?:\d+(?:\.\d+)?)?", exe):
        return False, "Executable must be php."
    if verify_host and Path(php_bin).is_absolute():
        if _is_forbidden_exec_path(php_bin):
            return False, "php binary path is in a forbidden directory."
        if os.access(Path(php_bin).parent, os.X_OK) and not Path(php_bin).is_file():
            return False, f"php binary not found: {php_bin}"
    rest = tokens[1:]
    if rest and rest[0] == "-f":
        rest = rest[1:]
    if len(rest) != 1:
        return False, "Unexpected arguments after occ."
    p = rest[0]
    if not ((p == "occ" or p.endswith("/occ")) and ".." not in p.split("/") and not p.startswith("-")):
        return False, "Target script must be occ."
    if verify_host:
        return _verify_host_nextcloud_occ(p, require_accessible=require_accessible)
    return True, ""


def validate_occ_command(occ_cmd: str) -> tuple[bool, str]:
    raw = (occ_cmd or "").strip()
    if not raw:
        return True, ""
    if any(ch in raw for ch in ("\x00", "\r", "\n")):
        return False, "occ command contains forbidden control characters."
    try:
        tokens = shlex.split(raw)
    except ValueError:
        return False, "Invalid quoting in occ command."
    if not tokens:
        return True, ""
    head = Path(tokens[0]).name
    if head == "sudo" and len(tokens) >= 4 and tokens[1] == "-u":
        sudo_user = tokens[2]
        if sudo_user == "root" or (sudo_user.startswith("#") and sudo_user[1:] == "0"):
            return False, "sudo -u root is not allowed for occ."
        if not (re.fullmatch(r"[A-Za-z_][A-Za-z0-9_-]*", sudo_user) or re.fullmatch(r"#[1-9][0-9]*", sudo_user)):
            return False, "Invalid sudo user in occ command."
        ok_t, err_t = _is_php_occ_tail(tokens[3:], verify_host=True, require_accessible=False)
        return (True, "") if ok_t else (False, f"sudo occ command rejected: {err_t}")
    if head in ("docker", "podman") and len(tokens) >= 4 and tokens[1] == "exec":
        idx = 2
        while idx < len(tokens) and tokens[idx].startswith("-"):
            opt = tokens[idx]
            if opt in ("-u", "--user"):
                if idx + 1 >= len(tokens):
                    return False, "Missing user argument after -u/--user."
                u_spec = tokens[idx + 1]
                u_parts = u_spec.split(":", 1)
                if (
                    not re.fullmatch(r"[A-Za-z0-9_.-]+(?::[A-Za-z0-9_.-]+)?", u_spec)
                    or u_parts[0] in ("0", "root")
                    or (u_parts[0].lstrip("+").isdigit() and int(u_parts[0]) == 0)
                    or (len(u_parts) == 2 and (u_parts[1] in ("0", "root") or (u_parts[1].lstrip("+").isdigit() and int(u_parts[1]) == 0)))
                ):
                    return False, "Invalid container user/group for occ."
                idx += 2
            elif opt in ("-i", "-T"):
                idx += 1
            else:
                return False, f"Unsupported docker/podman exec option: {opt}"
        if idx >= len(tokens):
            return False, "Missing container name in occ command."
        container = tokens[idx]
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", container):
            return False, "Invalid container name in occ command."
        ok_t, err_t = _is_php_occ_tail(tokens[idx + 1:], verify_host=False)
        return (True, "") if ok_t else (False, f"docker/podman exec rejected: {err_t}")
    ok_t, err_t = _is_php_occ_tail(tokens, verify_host=True, require_accessible=True)
    if ok_t:
        return True, ""
    return False, f"occ command rejected: {err_t}"


def is_no_new_privs_active() -> bool:
    """O04: Detects systemd NoNewPrivileges=true from /proc/self/status."""
    try:
        for line in Path("/proc/self/status").read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("NoNewPrivs:"):
                return line.split(":", 1)[1].strip() == "1"
    except OSError:
        pass
    return False


def check_occ_runtime_compatibility(occ_cmd: str) -> tuple[bool, str]:
    """O04: Warns when an OCC command relies on sudo under NoNewPrivileges=true."""
    raw = (occ_cmd or "").strip()
    if not raw:
        return True, ""
    try:
        tokens = shlex.split(raw)
    except ValueError:
        return False, "Invalid OCC command syntax."
    if tokens and Path(tokens[0]).name == "sudo" and is_no_new_privs_active():
        return (
            False,
            "OCC command uses 'sudo', which cannot switch users while systemd NoNewPrivileges=true is active. "
            "Use direct 'php .../occ' (as matching service user) or 'docker/podman exec'.",
        )
    return True, ""


def validate_nc_path(rel_path: str) -> tuple[bool, str]:
    raw = (rel_path or "").strip()
    if not raw:
        return True, ""
    if any(ch in raw for ch in ("\x00", "\r", "\n")) or raw.startswith("-"):
        return False, "Invalid Nextcloud path."
    if not raw.startswith("/") or ".." in raw.split("/"):
        return False, "Nextcloud path must start with '/' and must not contain '..'."
    return True, ""


def _is_forbidden_storage_dir(path: Path) -> bool:
    resolved = path.resolve()
    for protected_root in (SCRIPT_DIR.resolve(), STATE_DIR.resolve(), LOGS_DIR.resolve()):
        if resolved == protected_root or resolved.is_relative_to(protected_root):
            return True
    if resolved in {p.resolve() for p in _FORBIDDEN_CHMOD_ROOTS if p.exists()}:
        return True
    for sys_dir in (Path("/etc"), Path("/usr"), Path("/bin"), Path("/sbin"), Path("/lib"), Path("/lib64"), Path("/boot"), Path("/proc"), Path("/sys"), Path("/dev"), Path("/root")):
        if resolved == sys_dir or (sys_dir.exists() and resolved.is_relative_to(sys_dir)):
            return True
    return False


def _is_allowed_symlink_target(full_path: Path, username: str) -> bool:
    try:
        target_real = full_path.resolve(strict=True)
    except OSError:
        return False
    if not target_real.is_file() or target_real.suffix.lower() not in AUDIO_EXTS:
        return False
    for forbidden in (STATE_DIR.resolve(), LOGS_DIR.resolve(), SCRIPT_DIR.resolve(), *_FORBIDDEN_SYMLINK_SUBTREES):
        if target_real == forbidden or target_real.is_relative_to(forbidden):
            return False
    mpath = normalize_managed_path(full_path)
    conn = get_conn()
    try:
        uid = resolve_user_id(username, conn=conn)
        if not uid:
            return False
        row = conn.execute(
            "SELECT target_path FROM managed_files WHERE user_id=? AND file_path=?",
            (uid, mpath),
        ).fetchone()
        if row and row["target_path"]:
            try:
                return target_real == Path(str(row["target_path"])).resolve()
            except OSError:
                return False
        if get_dedup_settings(probe_fs=False)["dedup_cross_user"]:
            if conn.execute("SELECT 1 FROM global_library_index WHERE file_path=?", (str(target_real),)).fetchone():
                return os.access(target_real, os.R_OK)
        else:
            if conn.execute("SELECT 1 FROM global_library_index WHERE file_path=? AND user_id=?", (str(target_real), uid)).fetchone():
                return os.access(target_real, os.R_OK)
        st_row = conn.execute("SELECT music_root FROM user_storage WHERE user_id=?", (uid,)).fetchone()
        if st_row and st_row["music_root"]:
            with contextlib.suppress(OSError, ValueError):
                target_real.relative_to(Path(str(st_row["music_root"])).resolve())
                return True
    finally:
        conn.close()
    return False

def run_nextcloud_scan_for_user(storage: dict, rel_paths: list[str], tag: str = "NC", username: str = "") -> bool:
    if not storage.get("nextcloud_enabled"):
        return True
    occ_cmd = resolve_occ_cmd(storage)
    if not occ_cmd:
        log_msg(
            tr("nc_scan_warn", rel=",".join(p for p in rel_paths if p) or "-", err="No trusted OCC command configured"),
            level="ERROR",
            user=username,
        )
        return False
    clean_paths = [str(r).strip() for r in rel_paths if r and str(r).strip()]
    if not clean_paths:
        log_msg(tr("nc_scan_warn", rel="-", err="No Nextcloud scan paths provided"), level="ERROR", user=username)
        return False
    ok_cmd, cmd_err = validate_occ_command(occ_cmd)
    if not ok_cmd:
        log_msg(f"Rejected unsafe occ command: {cmd_err}", level="ERROR", user=username)
        return False
    base_cmd = shlex.split(occ_cmd)
    ok_all = True
    for rel in clean_paths:
        try:
            ok_rel, rel_err = validate_nc_path(rel)
            if not ok_rel:
                log_msg(f"Rejected invalid Nextcloud path '{rel}': {rel_err}", level="ERROR", user=username)
                ok_all = False
                continue
            proc = subprocess.run(
                base_cmd + ["files:scan", f"--path={rel}"],
                env=build_sanitized_subprocess_env(),
                capture_output=True,
                text=True,
                timeout=600,
            )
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


def invalidate_nc_url_cache() -> None:
    with contextlib.suppress(Exception):
        c_tmp = get_conn()
        try:
            c_tmp.execute("DELETE FROM app_settings WHERE key LIKE 'nc_url_cache:%'")
        finally:
            c_tmp.close()


def detect_nextcloud_public_url(storage: dict, *, force_refresh: bool = False) -> str:
    """Resolves public Nextcloud URL via NEXTCLOUD_PUBLIC_URL/NEXTCLOUD_URL env or `occ config:system:get` (cached in SQLite)."""
    explicit = (
        env_str("NEXTCLOUD_PUBLIC_URL", "")
        or env_str("NEXTCLOUD_URL", "")
        or str(storage.get("nc_url") or "").strip()
    )
    if explicit:
        return explicit.rstrip("/")
    if not storage.get("nextcloud_enabled"):
        return ""
    occ_cmd = resolve_occ_cmd(storage)
    if not occ_cmd:
        log_debug("Nextcloud public URL detection skipped: no trusted OCC command resolved")
        return ""
    ok_cmd, cmd_err = validate_occ_command(occ_cmd)
    if not ok_cmd:
        log_debug(f"Nextcloud public URL detection skipped: invalid OCC command ({cmd_err})")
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
                env=build_sanitized_subprocess_env(),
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
    nc_occ_profile: str = "",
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

    raw_paths = [
        ("music_root", Path(music_root)),
        ("discovery_dir", Path(discovery_dir)),
        ("various_dir", Path(various_dir)),
        ("various_albums_dir", Path(various_albums_dir)),
    ]
    for label, chk_p in raw_paths:
        if chk_p.is_symlink():
            msg = f"{label} must not be a symlink: {chk_p}"
            _report("error", 100, msg)
            return False, msg
        if _is_forbidden_storage_dir(chk_p):
            msg = f"{label} points to a forbidden system/application directory: {chk_p}"
            _report("error", 100, msg)
            return False, msg

    if nextcloud_enabled:
        for nc_p in (nc_path_music, nc_path_discovery, nc_path_various, nc_path_various_albums):
            ok_np, np_err = validate_nc_path(nc_p)
            if not ok_np:
                _report("error", 100, np_err)
                return False, np_err

    root_p = Path(music_root).resolve()
    disc_p = Path(discovery_dir).resolve()
    var_p = Path(various_dir).resolve()
    var_alb_p = Path(various_albums_dir).resolve()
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
    if var_p == disc_p or var_p.is_relative_to(disc_p) or disc_p.is_relative_to(var_p):
        msg = "various_dir and discovery_dir must not overlap"
        _report("error", 100, msg)
        return False, msg
    if var_alb_p == disc_p or var_alb_p.is_relative_to(disc_p) or disc_p.is_relative_to(var_alb_p):
        msg = "various_albums_dir and discovery_dir must not overlap"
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
                missing_chain: list[Path] = []
                cur_p = d
                while not cur_p.exists() and cur_p != cur_p.parent:
                    missing_chain.append(cur_p)
                    cur_p = cur_p.parent
                d.mkdir(parents=True, exist_ok=True)
                newly_created.extend(reversed(missing_chain))

        _report("setting_perms", 60, "Applying 1775 permissions...")
        for _, d in dirs_to_prepare:
            os.chmod(d, 0o1775)
            probe = d / f".dd_probe_{os.getpid()}_{os.urandom(3).hex()}"
            pfd = os.open(str(probe), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
            try:
                with os.fdopen(pfd, "wb") as pfh:
                    pfh.write(b"ok")
            finally:
                with contextlib.suppress(OSError):
                    probe.unlink(missing_ok=True)

        if nextcloud_enabled:
            _report("scanning_nc", 80, "Running Nextcloud occ scan...")
            test_storage = {
                "nextcloud_enabled": 1,
                "nc_occ_profile": nc_occ_profile.strip(),
            }
            if not resolve_occ_cmd(test_storage):
                note = rollback()
                msg = f"Nextcloud enabled but no trusted OCC command configured. {note}"
                _report("error", 100, msg)
                return False, msg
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
                nc_occ_cmd="",
                nc_occ_profile=nc_occ_profile.strip(),
                nc_path_music=nc_path_music,
                nc_path_discovery=nc_path_discovery,
                nc_path_various=nc_path_various,
                nc_path_various_albums=nc_path_various_albums,
                dirs_confirmed=1,
            )
        if nextcloud_enabled:
            invalidate_nc_url_cache()
        with contextlib.suppress(Exception):
            probe_music_reflink_support(force=False, extra_root=root_p)
        ok_msg = "Storage confirmed and configured (1775)."
        _report("done", 100, ok_msg)
        return True, ok_msg
    except Exception as exc:
        hint = ""
        if isinstance(exc, OSError) and exc.errno == errno.EROFS:
            hint = (
                f" (systemd ProtectSystem=strict blocked write; run as root: "
                f"systemctl edit discovery-web.service -> [Service]\\nReadWritePaths={root_p} "
                f"&& systemctl daemon-reload && systemctl restart discovery-web.service)"
            )
        elif isinstance(exc, OSError) and exc.errno in (errno.EACCES, errno.EPERM):
            hint = " (Check directory ownership/permissions for the service user.)"
        log_msg(f"Storage setup error: {exc}{hint}", level="ERROR", user=username, exc=exc)
        note = rollback()
        err_msg = f"{exc}{hint}. {note}"
        _report("error", 100, err_msg)
        return False, err_msg


def get_dir_size_bytes(
    path: Path,
    *,
    dedup_inodes: bool = True,
    managed_paths: set[str] | None = None,
) -> int:
    if not path.exists():
        return 0
    total = 0
    seen_inodes: set[tuple[int, int]] = set()
    for root, _, files in os.walk(path):
        for fn in files:
            fp = Path(root) / fn
            if managed_paths is not None and normalize_managed_path(fp) not in managed_paths:
                continue
            with contextlib.suppress(OSError):
                if fp.is_file() and not fp.is_symlink():
                    st = fp.stat()
                    if dedup_inodes:
                        ino_key = (int(st.st_dev), int(st.st_ino))
                        if ino_key in seen_inodes:
                            continue
                        seen_inodes.add(ino_key)
                    total += st.st_size
    return total


def get_discovery_usage_summary(username: str, discovery_dir: Path) -> tuple[int, int]:
    """Single-pass os.scandir returning (managed_bytes, total_dir_bytes) deduplicated by inode."""
    if not discovery_dir or not discovery_dir.exists():
        return 0, 0
    managed_set = {str(r["file_path"]) for r in list_managed_files_fifo(username)}
    seen_all: set[tuple[int, int]] = set()
    seen_managed: set[tuple[int, int]] = set()
    total_bytes = 0
    managed_bytes = 0
    stack: list[Path] = [discovery_dir]
    while stack:
        cur = stack.pop()
        try:
            cur_res = str(cur.resolve())
        except OSError:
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
                            st = entry.stat(follow_symlinks=False)
                            ino_key = (int(st.st_dev), int(st.st_ino))
                            fsize = int(st.st_size)
                            if ino_key not in seen_all:
                                seen_all.add(ino_key)
                                total_bytes += fsize
                            if managed_set and f"{cur_res}/{entry.name}" in managed_set and ino_key not in seen_managed:
                                seen_managed.add(ino_key)
                                managed_bytes += fsize
                    except OSError:
                        continue
        except OSError:
            continue
    return managed_bytes, total_bytes


def get_managed_discovery_usage_bytes(username: str, discovery_dir: Path) -> int:
    """Returns logical byte usage of managed_files inside discovery_dir (matches enforce_user_quota)."""
    if not discovery_dir or not discovery_dir.exists():
        return 0
    managed_rows = list_managed_files_fifo(username)
    managed_set = {str(r["file_path"]) for r in managed_rows}
    if not managed_set:
        return 0
    _, inode_size, _ = _scan_managed_scope_inodes(discovery_dir, managed_set)
    return int(sum(inode_size.values()))


def _scan_managed_scope_inodes(
    discovery_dir: Path,
    managed_paths: set[str],
) -> tuple[dict[tuple[int, int], set[str]], dict[tuple[int, int], int], dict[str, tuple[int, int]]]:
    inode_paths: dict[tuple[int, int], set[str]] = {}
    inode_size: dict[tuple[int, int], int] = {}
    path_to_inode: dict[str, tuple[int, int]] = {}
    if not discovery_dir.exists() or not managed_paths:
        return inode_paths, inode_size, path_to_inode
    for root, _, files in os.walk(discovery_dir):
        for fn in files:
            fp = Path(root) / fn
            mpath = normalize_managed_path(fp)
            if mpath not in managed_paths:
                continue
            with contextlib.suppress(OSError):
                if fp.is_file() and not fp.is_symlink():
                    st = fp.stat()
                    ino_key = (int(st.st_dev), int(st.st_ino))
                    inode_paths.setdefault(ino_key, set()).add(mpath)
                    inode_size[ino_key] = int(st.st_size)
                    path_to_inode[mpath] = ino_key
    return inode_paths, inode_size, path_to_inode


def verify_managed_file_identity(
    rec: dict | None,
    full_path: Path,
    username: str = "",
    *,
    persist_conflict: bool = True,
) -> tuple[bool, str]:
    """F01: Verifies managed_files fingerprint before move/unlink; blocks conflicts & unverified legacy rows."""
    if not rec:
        return False, "not_in_managed_files"
    id_status = str(rec.get("identity_status") or "verified")
    if id_status == "conflict":
        return False, "identity_conflict"
    if id_status == "legacy_unverified":
        if env_bool("MANAGED_ALLOW_LEGACY_UNVERIFIED", False):
            return True, "legacy_allowed"
        return False, "legacy_unverified"
    cur_ident = fingerprint_file_nofollow(full_path)
    if cur_ident is None:
        return False, "missing"
    c_dev, c_ino, c_size, c_mtime_ns, c_sha, c_sym = cur_ident
    rec_sym = str(rec.get("symlink_target") or "")
    rec_ino = int(rec.get("inode") or 0)
    if rec_ino <= 0:
        if env_bool("MANAGED_ALLOW_LEGACY_UNVERIFIED", False):
            return True, "legacy_allowed"
        return False, "legacy_unverified"
    mismatch = (
        c_dev != int(rec.get("dev_id") or 0)
        or c_ino != rec_ino
        or c_size != int(rec.get("size_bytes") or 0)
        or c_mtime_ns != int(rec.get("mtime_ns") or 0)
        or c_sym != rec_sym
        or (not c_sym and str(rec.get("sha256_prefix") or "") and c_sha != str(rec.get("sha256_prefix") or ""))
    )
    if mismatch:
        if persist_conflict:
            mark_managed_file_status(full_path, "conflict")
        suffix_note = "marked identity_status=conflict" if persist_conflict else "dry-run: DB unchanged"
        log_msg(
            f"[F01] Refusing action on replaced/modified managed file '{full_path.name}' ({suffix_note})",
            level="WARN",
            user=username,
        )
        return False, "identity_conflict"
    return True, "ok"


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
    import math
    if not math.isfinite(quota_gb):
        return False
    limit_bytes = int(quota_gb * (1024 ** 3))
    managed_rows = list_managed_files_fifo(username)
    managed_set = {str(r["file_path"]) for r in managed_rows}
    inode_paths, inode_size, path_to_inode = _scan_managed_scope_inodes(discovery_dir, managed_set)
    cur_bytes = sum(inode_size.values())
    if cur_bytes <= limit_bytes:
        return False

    protected_paths = set(active_song_paths)
    if active_song_ids and song_id_to_path:
        for sid in active_song_ids:
            if sid in song_id_to_path:
                protected_paths.add(song_id_to_path[sid])

    active_norms = active_song_norms or set()
    changed = False
    for entry in managed_rows:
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
            if not fp.exists() and not fp.is_symlink() and not dry_run:
                unregister_managed_file(fp)
            continue
        ok_id, id_reason = verify_managed_file_identity(entry, fp, username, persist_conflict=not dry_run)
        if not ok_id:
            if id_reason == "missing" and not dry_run:
                unregister_managed_file(fp)
            else:
                log_debug(f"[QUOTA] Skipping managed file ({id_reason}): {fp.name}", user=username)
            continue
        ino_key = path_to_inode.get(mpath)
        if fp.is_symlink() or ino_key is None:
            size_b = 0
        else:
            size_b = int(inode_size.get(ino_key, 0))
        log_msg(tr("quota_evict", mb=size_b / (1024 * 1024), name=fp.name), user=username)
        if not dry_run:
            ok_u, u_reason = _safe_unlink_managed_nofollow(fp, discovery_dir, entry, username=username)
            if not ok_u:
                if u_reason == "missing":
                    unregister_managed_file(fp)
                continue
            unregister_managed_file(fp)
            changed = True
        if ino_key is not None:
            refs = inode_paths.get(ino_key)
            if refs is not None:
                refs.discard(mpath)
                if not refs:
                    cur_bytes = max(0, cur_bytes - size_b)
    return changed


def index_library_songs(songs: list[dict], music_root: Path, username: str = "") -> None:
    if not songs or not music_root.exists():
        return
    uid = resolve_user_id(username) if username else ""
    now = time.time()
    mr_resolved = str(music_root.resolve())
    rows = []
    for s in songs:
        rel = (s.get("path") or "").lstrip("/")
        if not rel:
            continue
        fp = music_root / rel
        with contextlib.suppress(OSError):
            if not fp.is_symlink() and fp.is_file():
                fp_res = fp.resolve()
                if not is_path_inside(fp_res, Path(mr_resolved)):
                    continue
                st_f = fp_res.stat()
                dedup_key = s.get("dedup_norm") or s["norm"]
                rows.append((dedup_key, s["artist_norm"], str(fp_res), st_f.st_dev, st_f.st_size, now, uid, mr_resolved))
    if not rows:
        return
    conn = get_conn()
    try:
        conn.execute("BEGIN IMMEDIATE;")
        conn.executemany(
            "INSERT INTO global_library_index(norm, artist_norm, file_path, dev_id, size_bytes, updated_at, user_id, music_root) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(user_id, file_path) DO UPDATE SET norm=excluded.norm, artist_norm=excluded.artist_norm, "
            "dev_id=excluded.dev_id, size_bytes=excluded.size_bytes, updated_at=excluded.updated_at, "
            "music_root=excluded.music_root",
            rows,
        )
        if uid and mr_resolved:
            conn.execute(
                "DELETE FROM global_library_index WHERE user_id=? AND music_root=? AND updated_at < ?",
                (uid, mr_resolved, now),
            )
        conn.execute("COMMIT;")
    except Exception as exc:
        with contextlib.suppress(Exception):
            conn.execute("ROLLBACK;")
        log_debug(f"index_library_songs failed: {exc}", user=username)
    finally:
        conn.close()


def find_and_link_from_global_index(
    username: str,
    norm: str,
    discovery_dir: Path,
    *,
    nextcloud_enabled: bool,
    dry_run: bool = False,
    music_root: Path | None = None,
) -> Path | None:
    if not norm or not discovery_dir.exists():
        return None
    dedup_cfg = get_dedup_settings(probe_fs=False)
    allow_cross = bool(dedup_cfg["dedup_cross_user"])
    link_mode = str(dedup_cfg["mode"])  # copy | hardlink | reflink
    mr_str = str(music_root.resolve()) if (music_root and music_root.exists()) else ""
    if mr_str and not is_path_inside(discovery_dir, Path(mr_str)):
        log_msg(tr("dd_path_guard", path=str(discovery_dir), reason="discovery_outside_music_root"), level="WARN", user=username)
        return None
    conn = get_conn()
    try:
        uid = resolve_user_id(username, conn=conn)
        if allow_cross:
            rows = conn.execute(
                "SELECT file_path, dev_id, user_id, music_root FROM global_library_index WHERE norm=? ORDER BY (user_id = ?) DESC",
                (norm, uid),
            ).fetchall()
        elif mr_str:
            rows = conn.execute(
                "SELECT file_path, dev_id, user_id, music_root FROM global_library_index WHERE norm=? AND user_id=? AND music_root=?",
                (norm, uid, mr_str),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT file_path, dev_id, user_id, music_root FROM global_library_index WHERE norm=? AND user_id=?",
                (norm, uid),
            ).fetchall()
    finally:
        conn.close()

    if not rows:
        return None

    allowed_cross_roots = _confirmed_music_roots() if allow_cross else []
    all_discovery_dirs = _confirmed_discovery_dirs() if allow_cross else []
    target_dev = discovery_dir.stat().st_dev
    disc_res = discovery_dir.resolve()
    seen_srcs: set[str] = set()
    for r in rows:
        src = Path(r["file_path"])
        try:
            lst = os.lstat(str(src))
        except OSError:
            continue
        if not stat.S_ISREG(lst.st_mode) or not os.access(src, os.R_OK):
            continue
        if _is_forbidden_storage_dir(src.parent):
            continue
        src_res = src.resolve()
        src_key = str(src_res)
        if src_key in seen_srcs:
            continue
        seen_srcs.add(src_key)
        if mr_str and not allow_cross and not is_path_inside(src_res, Path(mr_str)):
            continue
        if allow_cross and not any(is_path_inside(src_res, rt) for rt in allowed_cross_roots):
            continue
        if is_path_inside(src_res, disc_res):
            continue
        if allow_cross and any(is_path_inside(src_res, dd_p) for dd_p in all_discovery_dirs):
            continue

        is_foreign = bool(not uid or not str(r["user_id"] or "") or str(r["user_id"]) != uid)
        eff_mode = link_mode if (allow_cross and is_foreign) else ("reflink" if link_mode == "reflink" else "hardlink")
        dst = pick_free_target(discovery_dir, src_res)
        src_dev = int(lst.st_dev)

        if eff_mode == "copy":
            log_msg(tr("dedup_copy", name=src_res.name), user=username)
            if not dry_run:
                actual_dst = _safe_copy_regular_nofollow(src_res, dst)
                register_managed_file(username, actual_dst, norm, "dedup_copy")
                return actual_dst
            return dst

        if eff_mode == "reflink" and src_dev == target_dev and (src_dev, target_dev) not in _REFLINK_FAIL_PAIRS:
            if dry_run:
                log_msg(f"[DEDUP] Reflink (CoW) from library: {src_res.name}", user=username)
                return dst
            cand_rf = dst
            rf_idx = 0
            while True:
                ok_rf, rf_err = _try_reflink_copy(src_res, cand_rf)
                if ok_rf:
                    log_msg(f"[DEDUP] Reflink (CoW) from library: {src_res.name}", user=username)
                    rf_res = cand_rf.resolve()
                    register_managed_file(username, rf_res, norm, "dedup_reflink")
                    return rf_res
                if rf_err == errno.EEXIST:
                    rf_idx += 1
                    cand_rf = dst.parent / f"{dst.stem}_{rf_idx}{dst.suffix}"
                    continue
                break
            _REFLINK_FAIL_PAIRS.add((src_dev, target_dev))
            log_msg(f"[DEDUP] FICLONE reflink failed (errno={rf_err}) for {src_res.name}; falling back to copy", level="WARN", user=username)
            actual_dst = _safe_copy_regular_nofollow(src_res, dst)
            register_managed_file(username, actual_dst, norm, "dedup_copy")
            return actual_dst

        if eff_mode == "hardlink" and src_dev == target_dev:
            if dry_run:
                log_msg(tr("dedup_hardlink", name=src_res.name), user=username)
                return dst
            cand_hl = dst
            hl_idx = 0
            while True:
                try:
                    os.link(str(src_res), str(cand_hl))
                    log_msg(tr("dedup_hardlink", name=src_res.name), user=username)
                    hl_res = cand_hl.resolve()
                    register_managed_file(username, hl_res, norm, "dedup_hardlink")
                    return hl_res
                except FileExistsError:
                    hl_idx += 1
                    cand_hl = dst.parent / f"{dst.stem}_{hl_idx}{dst.suffix}"
                except OSError as hl_exc:
                    if hl_exc.errno not in (errno.EPERM, errno.EXDEV, errno.EMLINK, errno.EACCES):
                        raise
                    log_msg(f"[DEDUP] Hardlink blocked (errno={hl_exc.errno}) for {src_res.name}; falling back to copy", level="WARN", user=username)
                    actual_dst = _safe_copy_regular_nofollow(src_res, dst)
                    register_managed_file(username, actual_dst, norm, "dedup_copy")
                    return actual_dst

        if not nextcloud_enabled and eff_mode == "hardlink":
            log_msg(tr("dedup_symlink", name=src_res.name), user=username)
            if not dry_run:
                cand_sl = dst
                sl_idx = 0
                while True:
                    try:
                        os.symlink(str(src_res), str(cand_sl))
                        register_managed_file(username, cand_sl, norm, "dedup_symlink", target_path=str(src_res))
                        return cand_sl
                    except FileExistsError:
                        sl_idx += 1
                        cand_sl = dst.parent / f"{dst.stem}_{sl_idx}{dst.suffix}"
            return dst

        log_msg(tr("dedup_copy", name=src_res.name), user=username)
        if not dry_run:
            actual_dst = _safe_copy_regular_nofollow(src_res, dst)
            register_managed_file(username, actual_dst, norm, "dedup_copy")
            return actual_dst
        return dst
    return None


def _safe_unlink_managed_nofollow(
    full_path: Path,
    discovery_dir: Path,
    rec: dict,
    *,
    username: str = "",
) -> tuple[bool, str]:
    """Verifies parent dir_fd + O_NOFOLLOW fingerprint right before unlinking inside discovery_dir."""
    dir_flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    f_flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        disc_rp = discovery_dir.resolve(strict=True)
        parent_rp = full_path.parent.resolve(strict=True)
        if parent_rp != disc_rp and not parent_rp.is_relative_to(disc_rp):
            return False, "outside_root"
        p_fd = os.open(str(parent_rp), dir_flags)
    except OSError:
        return False, "missing"
    try:
        id_status = str(rec.get("identity_status") or "verified")
        rec_ino = int(rec.get("inode") or 0)
        rec_sym = str(rec.get("symlink_target") or "")
        if id_status == "legacy_unverified" or rec_ino <= 0:
            if not env_bool("MANAGED_ALLOW_LEGACY_UNVERIFIED", False):
                return False, "legacy_unverified"
            try:
                lst = os.lstat(full_path.name, dir_fd=p_fd)
            except FileNotFoundError:
                return False, "missing"
            if not (stat.S_ISREG(lst.st_mode) or stat.S_ISLNK(lst.st_mode)):
                return False, "not_regular_file"
            os.unlink(full_path.name, dir_fd=p_fd)
            return True, "ok"

        if rec_sym:
            try:
                lst = os.lstat(full_path.name, dir_fd=p_fd)
            except FileNotFoundError:
                return False, "missing"
            if (
                not stat.S_ISLNK(lst.st_mode)
                or int(lst.st_dev) != int(rec.get("dev_id") or 0)
                or int(lst.st_ino) != rec_ino
                or int(lst.st_mtime_ns) != int(rec.get("mtime_ns") or 0)
            ):
                mark_managed_file_status(full_path, "conflict")
                return False, "identity_conflict"
            os.unlink(full_path.name, dir_fd=p_fd)
            return True, "ok"

        try:
            fd = os.open(full_path.name, f_flags, dir_fd=p_fd)
        except FileNotFoundError:
            return False, "missing"
        except OSError as oexc:
            if oexc.errno == errno.ELOOP:
                mark_managed_file_status(full_path, "conflict")
                return False, "identity_conflict"
            return False, "io_error"
        try:
            st_f = os.fstat(fd)
            if not stat.S_ISREG(st_f.st_mode):
                mark_managed_file_status(full_path, "conflict")
                return False, "identity_conflict"
            c_sha = hashlib.sha256(os.read(fd, 65536)).hexdigest()
            if (
                int(st_f.st_dev) != int(rec.get("dev_id") or 0)
                or int(st_f.st_ino) != rec_ino
                or int(st_f.st_size) != int(rec.get("size_bytes") or 0)
                or int(st_f.st_mtime_ns) != int(rec.get("mtime_ns") or 0)
                or (rec.get("sha256_prefix") and c_sha != str(rec.get("sha256_prefix")))
            ):
                mark_managed_file_status(full_path, "conflict")
                log_msg(f"[F01] Refusing unlink on modified/replaced file '{full_path.name}'", level="WARN", user=username)
                return False, "identity_conflict"
        finally:
            os.close(fd)
        os.unlink(full_path.name, dir_fd=p_fd)
        return True, "ok"
    except OSError:
        return False, "io_error"
    finally:
        os.close(p_fd)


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
    m_rec = get_managed_file(username, full_path)
    ok_id, id_reason = verify_managed_file_identity(m_rec, full_path, username)
    if not ok_id:
        log_msg(tr("dd_path_guard", path=str(full_path), reason=id_reason), level="WARN", user=username)
        return False

    if action == "move":
        various_dir.mkdir(parents=True, exist_ok=True)
        log_msg(tr("keep_liked", name=full_path.name), user=username)
        if full_path.is_symlink():
            if full_path.exists():
                if not _is_allowed_symlink_target(full_path, username):
                    log_msg(tr("dd_path_guard", path=str(full_path), reason="symlink_target_rejected"), level="WARN", user=username)
                    return False
                src_real = full_path.resolve(strict=True)
                _safe_copy_regular_nofollow(src_real, various_dir / full_path.name)
            ok_u, u_reason = _safe_unlink_managed_nofollow(full_path, discovery_dir, m_rec, username=username)
            if not ok_u and u_reason != "missing":
                return False
        else:
            move_file_unique_atomic(full_path, various_dir, full_path.stem, full_path.suffix)
        unregister_managed_file(full_path)
        return True
    elif action == "delete":
        ok_u, u_reason = _safe_unlink_managed_nofollow(full_path, discovery_dir, m_rec, username=username)
        if not ok_u:
            if u_reason == "missing":
                unregister_managed_file(full_path)
            return False
        unregister_managed_file(full_path)
        return True
    return False