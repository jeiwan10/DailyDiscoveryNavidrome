#!/usr/bin/env python3
import contextlib
import fcntl
import html as _html
from html.parser import HTMLParser
import inspect
import ipaddress
import json
import re
import socket
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from discovery_modules.config import SCRIPT_DIR, env_int, env_str
from discovery_modules.db import get_ytdlp_limits, resolve_user_id
from discovery_modules.logger import log_msg
from discovery_modules.providers.base import (
    AUDIO_EXTS,
    BaseProvider,
    DownloadResult,
    TrackQuery,
    VIDEO_EXTS,
    build_sanitized_subprocess_env,
    ensure_media_permissions,
    is_host_allowed_for_provider,
    is_valid_audio_file,
    move_file_unique_atomic,
    normalize_text as normalize,
    redact_secrets,
    run_cancellable_media_cmd,
    run_streaming_command,
    sanitize_filename_stem,
    sanitize_path_component,
    sanitize_relative_dir,
    verify_audio_file,
    verify_video_file,
)
from discovery_modules.providers.yamdl import (
    is_private_proxy_allowed,
    mask_proxy_url,
    validate_proxy_url,
)
from discovery_modules.security import (
    ephemeral_decrypted_file_v3,
    get_user_state_dir_by_id,
    read_encrypted_bytes_v3,
    write_encrypted_bytes_v3,
)

MAX_COOKIES_BYTES = 2 * 1024 * 1024


def _require_uid(identifier: str) -> str:
    uid = resolve_user_id(identifier)
    if not uid:
        raise ValueError(f"Unknown user identity: {identifier!r}")
    return uid


def _resolve_ytdlp_bin() -> str:
    cfg = env_str("YTDLP_BIN", "")
    if cfg and Path(cfg).is_file():
        return cfg
    for cand in (
        str(SCRIPT_DIR / "plugins" / "ytdlp" / "yt-dlp"),
        "/usr/local/bin/yt-dlp",
    ):
        if Path(cand).is_file():
            return cand
    found = shutil.which("yt-dlp")
    return found or (cfg or str(SCRIPT_DIR / "plugins" / "ytdlp" / "yt-dlp"))


_NODE_CHECK_CACHE: dict = {"checked": False, "ok": False}
_JS_RT_LOCK = threading.Lock()
_JS_RT_CACHE: dict = {"ts": 0.0, "val": ("", [])}


def detect_js_runtime() -> tuple[str, list[str]]:
    now_m = time.monotonic()
    with _JS_RT_LOCK:
        if (now_m - float(_JS_RT_CACHE["ts"])) < 60.0:
            name, args = _JS_RT_CACHE["val"]
            return str(name), list(args)
    res: tuple[str, list[str]] = ("", [])
    if shutil.which("deno"):
        res = ("deno", [])
    else:
        node_bin = shutil.which("node")
        if node_bin:
            if not _NODE_CHECK_CACHE["checked"]:
                ok_maj = False
                with contextlib.suppress(Exception):
                    rc, out_v, _ = run_cancellable_media_cmd([node_bin, "--version"], timeout=5)
                    if rc == 0:
                        m = re.match(r"^v?(\d+)", out_v.strip())
                        if m and int(m.group(1)) >= 20:
                            ok_maj = True
                _NODE_CHECK_CACHE["checked"] = True
                _NODE_CHECK_CACHE["ok"] = ok_maj
            if _NODE_CHECK_CACHE["ok"]:
                res = ("node", ["--js-runtimes", "node"])
    with _JS_RT_LOCK:
        _JS_RT_CACHE["ts"] = time.monotonic()
        _JS_RT_CACHE["val"] = (res[0], list(res[1]))
    return res[0], list(res[1])


def get_user_proxy(identifier: str) -> str:
    uid = resolve_user_id(identifier)
    if uid:
        pf = get_user_state_dir_by_id(uid) / "ytdlp_proxy.enc"
        if pf.is_file():
            val = read_encrypted_bytes_v3(pf, user_id=uid).decode("utf-8", errors="replace").strip()
            if val:
                ok_p, p_err = validate_proxy_url(val)
                if ok_p:
                    return val
                log_msg(f"[ytdlp] Ignoring user proxy blocked by policy ({mask_proxy_url(val)}): {p_err}", level="WARN", user=uid)
    return ""


def has_personal_proxy(identifier: str) -> bool:
    uid = resolve_user_id(identifier)
    if not uid:
        return False
    pf = get_user_state_dir_by_id(uid) / "ytdlp_proxy.enc"
    return pf.is_file() and pf.stat().st_size > 10


def is_personal_proxy_blocked_by_policy(identifier: str) -> bool:
    uid = resolve_user_id(identifier)
    if not uid:
        return False
    pf = get_user_state_dir_by_id(uid) / "ytdlp_proxy.enc"
    if not pf.is_file():
        return False
    val = read_encrypted_bytes_v3(pf, user_id=uid).decode("utf-8", errors="replace").strip()
    if not val:
        return False
    ok_p, _ = validate_proxy_url(val)
    return not ok_p


def save_user_proxy(identifier: str, raw_proxy: str) -> tuple[bool, str]:
    val = (raw_proxy or "").strip()
    ok, err = validate_proxy_url(val)
    if not ok:
        return False, err
    uid = _require_uid(identifier)
    pf = get_user_state_dir_by_id(uid) / "ytdlp_proxy.enc"
    if not val:
        with contextlib.suppress(OSError):
            pf.unlink(missing_ok=True)
        return True, ""
    write_encrypted_bytes_v3(pf, val.encode("utf-8"), user_id=uid)
    return True, mask_proxy_url(val)


COOKIE_SERVICES = ("bandcamp", "soundcloud", "youtube")
_COOKIE_DOMAIN_MAP = {
    "bandcamp": ("bandcamp.com",),
    "soundcloud": ("soundcloud.com",),
    "youtube": ("youtube.com", "youtu.be", "youtube-nocookie.com", "google.com"),
}


def _cookie_file_for(uid: str, service: str) -> Path:
    svc = (service or "").strip().lower()
    if svc not in COOKIE_SERVICES:
        raise ValueError(f"Unsupported cookie service: {service!r}")
    return get_user_state_dir_by_id(uid) / f"ytdlp_cookies_{svc}.enc"


def _classify_cookie_domain(raw_domain: str) -> str:
    dom = (raw_domain or "").strip().lower().lstrip(".")
    if not dom:
        return ""
    for svc, roots in _COOKIE_DOMAIN_MAP.items():
        for rt in roots:
            if dom == rt or dom.endswith("." + rt):
                return svc
    return ""


def _parse_netscape_cookie_lines(text: str) -> tuple[list[tuple[str, tuple[str, ...], str]], int]:
    """Parses Netscape cookie rows including #HttpOnly_ lines. Returns ([(service, key_tuple, raw_line)], total_rows)."""
    parsed: list[tuple[str, tuple[str, ...], str]] = []
    total_rows = 0
    for raw_ln in text.splitlines():
        ln = raw_ln.strip()
        if not ln:
            continue
        is_httponly = False
        body = ln
        if ln.startswith("#HttpOnly_"):
            is_httponly = True
            body = ln[len("#HttpOnly_"):]
        elif ln.startswith("#"):
            continue
        parts = body.split("\t")
        if len(parts) != 7:
            raise ValueError("cookies.txt must be in Netscape tab-separated format (7 columns per cookie line)")
        total_rows += 1
        dom, flag, path, sec, _exp, name, _val = parts
        svc = _classify_cookie_domain(dom)
        norm_line = f"#HttpOnly_{body}" if is_httponly else body
        key = (dom.lower(), flag.upper(), path, sec.upper(), name)
        parsed.append((svc, key, norm_line))
    return parsed, total_rows


def _detect_ytdlp_service_from_url(url: str) -> str:
    sp = urlsplit((url or "").strip())
    host = (sp.hostname or "").lower()
    if host == "bandcamp.com" or host.endswith(".bandcamp.com"):
        return "bandcamp"
    if host == "soundcloud.com" or host.endswith(".soundcloud.com"):
        return "soundcloud"
    return "youtube"


@contextlib.contextmanager
def _ytdlp_cookies_lock(uid: str):
    lock_path = get_user_state_dir_by_id(uid) / ".ytdlp_cookies.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fh = lock_path.open("a+", encoding="utf-8")
    try:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        yield
    finally:
        with contextlib.suppress(OSError):
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        with contextlib.suppress(OSError):
            fh.close()


def _save_user_cookies_locked(uid: str, raw_bytes: bytes, *, service: str = "auto") -> tuple[bool, str]:
    svc_arg = (service or "auto").strip().lower()
    if svc_arg != "auto" and svc_arg not in COOKIE_SERVICES:
        return False, f"Unsupported cookie service: {svc_arg}"

    if not raw_bytes:
        _clear_user_cookies_locked(uid, service="all" if svc_arg == "auto" else svc_arg)
        return True, "Cleared cookies.txt"

    ok, msg = validate_netscape_cookies(raw_bytes)
    if not ok:
        return False, msg

    rows, _ = _parse_netscape_cookie_lines(raw_bytes.decode("utf-8", errors="strict"))
    buckets: dict[str, list[tuple[tuple[str, ...], str]]] = {s: [] for s in COOKIE_SERVICES}
    for row_svc, key, line in rows:
        if svc_arg == "auto":
            if row_svc in buckets:
                buckets[row_svc].append((key, line))
        else:
            if row_svc == svc_arg:
                buckets[svc_arg].append((key, line))

    updated_summary: list[str] = []
    for target_svc, new_entries in buckets.items():
        if not new_entries:
            continue
        cf = _cookie_file_for(uid, target_svc)
        merged: dict[tuple[str, ...], str] = {}
        if cf.is_file():
            existing_raw = read_encrypted_bytes_v3(cf, user_id=uid)
            if existing_raw:
                with contextlib.suppress(Exception):
                    old_rows, _ = _parse_netscape_cookie_lines(existing_raw.decode("utf-8", errors="replace"))
                    for _, k, ln in old_rows:
                        merged[k] = ln
        for k, ln in new_entries:
            merged[k] = ln
        payload = ("# Netscape HTTP Cookie File\n" + "\n".join(merged.values()) + "\n").encode("utf-8")
        write_encrypted_bytes_v3(cf, payload, user_id=uid)
        updated_summary.append(f"{target_svc}:{len(merged)}")

    if not updated_summary:
        if svc_arg == "auto":
            return False, "No cookies matched Bandcamp, SoundCloud, or YouTube/Google domains"
        return False, f"No cookies in file matched {svc_arg} domain"
    return True, f"Merged & encrypted ({', '.join(updated_summary)})"


def _clear_user_cookies_locked(uid: str, *, service: str = "all") -> None:
    svc_arg = (service or "all").strip().lower()
    targets = COOKIE_SERVICES if svc_arg == "all" else ((svc_arg,) if svc_arg in COOKIE_SERVICES else ())
    for svc in targets:
        cf = _cookie_file_for(uid, svc)
        with contextlib.suppress(OSError):
            cf.unlink(missing_ok=True)
    if svc_arg == "all":
        leg = get_user_state_dir_by_id(uid) / "ytdlp_cookies.enc"
        with contextlib.suppress(OSError):
            leg.unlink(missing_ok=True)


def _migrate_legacy_cookies_locked(uid: str) -> None:
    leg = get_user_state_dir_by_id(uid) / "ytdlp_cookies.enc"
    if not leg.is_file():
        return
    try:
        raw = read_encrypted_bytes_v3(leg, user_id=uid)
        if not raw:
            leg.unlink(missing_ok=True)
            return
        ok_m, _ = _save_user_cookies_locked(uid, raw, service="auto")
        if ok_m:
            leg.unlink(missing_ok=True)
    except Exception as exc:
        log_msg(f"[ytdlp] Legacy cookies migration failed (file preserved): {exc}", level="WARN", user=uid)


def _migrate_legacy_cookies_if_present(uid: str) -> None:
    with _ytdlp_cookies_lock(uid):
        _migrate_legacy_cookies_locked(uid)


_COOKIES_SUM_LOCK = threading.Lock()
_COOKIES_SUM_CACHE: dict[tuple[str, str], tuple[int, int, dict]] = {}


def get_cookies_summary(identifier: str) -> dict[str, dict]:
    uid = resolve_user_id(identifier)
    out = {svc: {"present": False, "count": 0} for svc in COOKIE_SERVICES}
    if not uid:
        return out
    with _ytdlp_cookies_lock(uid):
        _migrate_legacy_cookies_locked(uid)
        for svc in COOKIE_SERVICES:
            cf = _cookie_file_for(uid, svc)
            if not cf.is_file():
                with _COOKIES_SUM_LOCK:
                    _COOKIES_SUM_CACHE.pop((uid, svc), None)
                continue
            try:
                st = cf.stat()
            except OSError:
                continue
            if st.st_size <= 10:
                continue
            sig_m, sig_s = int(st.st_mtime_ns), int(st.st_size)
            with _COOKIES_SUM_LOCK:
                hit = _COOKIES_SUM_CACHE.get((uid, svc))
                if hit is not None and hit[0] == sig_m and hit[1] == sig_s:
                    out[svc] = dict(hit[2])
                    continue
            raw = read_encrypted_bytes_v3(cf, user_id=uid)
            if not raw:
                continue
            with contextlib.suppress(Exception):
                rows, _ = _parse_netscape_cookie_lines(raw.decode("utf-8", errors="replace"))
                cnt = len(rows)
                info = {"present": cnt > 0, "count": cnt}
                out[svc] = info
                with _COOKIES_SUM_LOCK:
                    if len(_COOKIES_SUM_CACHE) > 256:
                        _COOKIES_SUM_CACHE.clear()
                    _COOKIES_SUM_CACHE[(uid, svc)] = (sig_m, sig_s, dict(info))
    return out


def has_user_cookies(identifier: str) -> bool:
    summary = get_cookies_summary(identifier)
    return any(v["present"] for v in summary.values())


def validate_netscape_cookies(raw_bytes: bytes) -> tuple[bool, str]:
    if not raw_bytes or len(raw_bytes) > MAX_COOKIES_BYTES:
        return False, f"cookies.txt must be 1..{MAX_COOKIES_BYTES // 1024} KB"
    try:
        text = raw_bytes.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        return False, "cookies.txt must be valid UTF-8 text"
    try:
        _, total_rows = _parse_netscape_cookie_lines(text)
    except ValueError as exc:
        return False, str(exc)
    if total_rows == 0:
        return False, "cookies.txt contains no cookie entries"
    return True, f"{total_rows} cookie entries"


def save_user_cookies(identifier: str, raw_bytes: bytes, *, service: str = "auto") -> tuple[bool, str]:
    uid = _require_uid(identifier)
    with _ytdlp_cookies_lock(uid):
        _migrate_legacy_cookies_locked(uid)
        return _save_user_cookies_locked(uid, raw_bytes, service=service)


def clear_user_cookies(identifier: str, *, service: str = "all") -> None:
    uid = resolve_user_id(identifier)
    if not uid:
        return
    with _ytdlp_cookies_lock(uid):
        _clear_user_cookies_locked(uid, service=service)


def _ytmusicapi_available() -> bool:
    import importlib.util
    return importlib.util.find_spec("ytmusicapi") is not None


class YtdlpProvider(BaseProvider):
    name = "ytdlp"
    display_name = "yt-dlp (YT Music / SoundCloud / Bandcamp / YouTube)"
    repo_url = "https://github.com/yt-dlp/yt-dlp"
    auth_help = "Optional Netscape cookies.txt and HTTP/SOCKS5 proxy (encrypted per user, decrypted only in /dev/shm)."

    def is_available(self) -> bool:
        b = _resolve_ytdlp_bin()
        return Path(b).is_file() or shutil.which("yt-dlp") is not None

    def get_auth_status(self, username: str) -> dict:
        if not self.is_available():
            return {"authenticated": False, "expired": False, "detail": "yt-dlp binary not installed"}
        summary = get_cookies_summary(username)
        active_ck = [svc for svc in COOKIE_SERVICES if summary[svc]["present"]]
        px = get_user_proxy(username)
        js_name, _ = detect_js_runtime()
        parts = [f"cookies({','.join(active_ck)})" if active_ck else "public"]
        if px:
            parts.append(f"proxy={mask_proxy_url(px)}")
        parts.append(f"JS={js_name or 'none'}")
        return {"authenticated": True, "expired": False, "detail": ", ".join(parts)}

    @contextlib.contextmanager
    def _cookies_ctx(self, username: str, *, service: str = "youtube"):
        uid = resolve_user_id(username)
        if not uid:
            yield None
            return
        _migrate_legacy_cookies_if_present(uid)
        svc = service if service in COOKIE_SERVICES else "youtube"
        cf = _cookie_file_for(uid, svc)
        if not cf.is_file():
            yield None
            return
        with ephemeral_decrypted_file_v3(cf, uid, f"cookies_{svc}.txt", write_back=False) as tmp_c:
            yield str(tmp_c)

    def _base_cli_args(
        self,
        username: str,
        *,
        cookies_path: str | None = None,
        proxy_url: str = "",
        max_filesize_mb: int = 0,
        max_playlist_items: int = 0,
        allow_playlist: bool = False,
        extractor_args: str = "",
    ) -> tuple[list[str], list[str]]:
        bin_path = _resolve_ytdlp_bin()
        _, js_args = detect_js_runtime()
        cmd = [
            bin_path,
            "--ignore-config",
            "--no-exec",
            "--no-warnings",
            "--newline",
            "--retries", "5",
            "--fragment-retries", "5",
            "--file-access-retries", "3",
            "--retry-sleep", "http:2",
        ] + js_args
        if extractor_args:
            cmd.extend(["--extractor-args", extractor_args])
        if allow_playlist and max_playlist_items > 0:
            cmd.extend(["--playlist-items", f"1:{int(max_playlist_items)}"])
        elif not allow_playlist:
            cmd.append("--no-playlist")
        if max_filesize_mb > 0:
            cmd.extend(["--max-filesize", f"{int(max_filesize_mb)}M"])
        secrets_to_mask: list[str] = []
        if cookies_path:
            cmd.extend(["--cookies", cookies_path])
        if proxy_url:
            cmd.extend(["--proxy", proxy_url])
            secrets_to_mask.append(proxy_url)
        return cmd, secrets_to_mask

    def _search_ytmusic(self, query: str, stype: str, limit: int, username: str) -> list[dict]:
        from ytmusicapi import YTMusic
        proxy_url = get_user_proxy(username) if username else ""
        if proxy_url:
            if "requests_session" in inspect.signature(YTMusic.__init__).parameters:
                import requests
                sess = requests.Session()
                sess.proxies = {"http": proxy_url, "https": proxy_url}
                yt = YTMusic(requests_session=sess)
            else:
                return self._search_ytdlp_cli("ytsearch", query, stype, limit, username)
        else:
            yt = YTMusic()
        flt = "albums" if stype == "album" else "songs"
        raw = yt.search(query, filter=flt, limit=limit) or []
        results: list[dict] = []
        for it in raw[:limit]:
            if not isinstance(it, dict):
                continue
            artists_list = [str(a.get("name") or "").strip() for a in (it.get("artists") or []) if isinstance(a, dict) and a.get("name")]
            artist_str = ", ".join(artists_list)
            yr = str(it.get("year") or "").strip()
            yr = yr if (yr.isdigit() and len(yr) == 4) else ""
            if stype == "album":
                title_str = str(it.get("title") or "").strip()
                pl_id = str(it.get("playlistId") or "").strip()
                if not pl_id and it.get("browseId") and len(results) < 8:
                    with contextlib.suppress(Exception):
                        alb_info = yt.get_album(str(it["browseId"]))
                        pl_id = str((alb_info or {}).get("audioPlaylistId") or "").strip()
                        if not yr and alb_info and alb_info.get("year"):
                            yr_c = str(alb_info["year"]).strip()
                            if yr_c.isdigit() and len(yr_c) == 4:
                                yr = yr_c
                if not pl_id:
                    continue
                url = f"https://music.youtube.com/playlist?list={urllib.parse.quote(pl_id, safe='')}"
                results.append({
                    "provider": self.name,
                    "kind": "album",
                    "artist": artist_str,
                    "album": title_str,
                    "title": "",
                    "year": yr,
                    "url": url,
                })
            else:
                vid = str(it.get("videoId") or "").strip()
                if not vid:
                    continue
                alb_obj = it.get("album") if isinstance(it.get("album"), dict) else {}
                results.append({
                    "provider": self.name,
                    "kind": "track",
                    "artist": artist_str,
                    "album": str(alb_obj.get("name") or "").strip(),
                    "title": str(it.get("title") or "").strip(),
                    "year": yr,
                    "url": f"https://music.youtube.com/watch?v={urllib.parse.quote(vid, safe='')}",
                })
        return results

    @staticmethod
    def _is_fastly_challenge(text: str) -> bool:
        t = (text or "").lower()
        if not t:
            return False
        return (
            "sha256-o4vzfmm" in t
            or "_fs-ch-" in t
            or "client challenge" in t
            or ("javascript is disabled in your browser" in t and "bandcamp" in t)
            or (len(t) < 6000 and "content-security-policy" in t and "<script" in t)
        )

    @staticmethod
    def _is_safe_bandcamp_redirect(target_url: str) -> bool:
        sp = urlsplit((target_url or "").strip())
        if sp.scheme.lower() != "https" or sp.username is not None or sp.password is not None:
            return False
        try:
            if sp.port not in (None, 443):
                return False
        except ValueError:
            return False
        host = (sp.hostname or "").strip().lower()
        if not (host == "bandcamp.com" or (host.endswith(".bandcamp.com") and len(host) > len(".bandcamp.com"))):
            return False
        if not is_private_proxy_allowed():
            try:
                infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
                for info in infos:
                    ip_obj = ipaddress.ip_address(info[4][0].split("%", 1)[0])
                    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
                        ip_obj = ip_obj.ipv4_mapped
                    if (
                        ip_obj.is_private
                        or ip_obj.is_loopback
                        or ip_obj.is_link_local
                        or ip_obj.is_multicast
                        or ip_obj.is_reserved
                        or ip_obj.is_unspecified
                    ):
                        return False
            except OSError:
                return False
        return True

    @classmethod
    def _http_fetch_text(
        cls,
        url: str,
        *,
        data: bytes | None = None,
        headers: dict[str, str] | None = None,
        proxy_url: str = "",
        timeout: int = 12,
    ) -> tuple[int, str]:
        hdrs = dict(headers or {})
        if not cls._is_safe_bandcamp_redirect(url):
            raise RuntimeError("Blocked unsafe Bandcamp URL")
        if proxy_url:
            if not shutil.which("curl"):
                raise RuntimeError("Proxy is configured for yt-dlp, but curl is unavailable on host")
            cur_url = url
            cur_data = data
            for _ in range(4):
                with tempfile.TemporaryDirectory(prefix="dd_bc_") as td:
                    hdr_p = Path(td) / "hdr.txt"
                    body_p = Path(td) / "body.bin"
                    cmd = [
                        "curl", "-sS", "--proto", "=https", "--tlsv1.2",
                        "--max-time", str(timeout),
                        "--max-filesize", "2097152",
                        "-D", str(hdr_p),
                        "-o", str(body_p),
                        "-w", "%{http_code}",
                    ]
                    for hk, hv in hdrs.items():
                        cmd.extend(["-H", f"{hk}: {hv}"])
                    if cur_data is not None:
                        cmd.extend(["-X", "POST", "--data-binary", "@-"])
                    cmd.extend(["--", cur_url])
                    env = build_sanitized_subprocess_env({
                        "HTTPS_PROXY": proxy_url,
                        "HTTP_PROXY": proxy_url,
                        "ALL_PROXY": proxy_url,
                    })
                    proc = subprocess.run(cmd, input=cur_data, env=env, capture_output=True, timeout=timeout + 5)
                    code_raw = (proc.stdout or b"").decode("ascii", errors="ignore").strip()
                    code = int(code_raw) if code_raw.isdigit() else 0
                    body_bytes = body_p.read_bytes()[:2 * 1024 * 1024] if body_p.is_file() else b""
                    if code in (301, 302, 303, 307, 308) and hdr_p.is_file():
                        loc = ""
                        for hln in hdr_p.read_text(encoding="utf-8", errors="replace").splitlines():
                            if hln.lower().startswith("location:"):
                                loc = hln.split(":", 1)[1].strip()
                        if loc:
                            next_url = urllib.parse.urljoin(cur_url, loc)
                            if not cls._is_safe_bandcamp_redirect(next_url):
                                raise RuntimeError("Blocked unsafe Bandcamp redirect target")
                            cur_url = next_url
                            if code in (301, 302, 303):
                                cur_data = None
                            continue
                    return code, body_bytes.decode("utf-8", errors="replace")
            raise RuntimeError("Too many redirects from Bandcamp")

        class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers_in, newurl):
                abs_new = urllib.parse.urljoin(req.full_url, newurl)
                if not cls._is_safe_bandcamp_redirect(abs_new):
                    raise urllib.error.URLError("Blocked unsafe redirect target")
                return super().redirect_request(req, fp, code, msg, headers_in, abs_new)

        opener = urllib.request.build_opener(_SafeRedirectHandler)
        req = urllib.request.Request(url, data=data, headers=hdrs, method="POST" if data is not None else "GET")
        try:
            with opener.open(req, timeout=timeout) as resp:
                return int(getattr(resp, "status", 200) or 200), resp.read(2 * 1024 * 1024).decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            err_body = ""
            with contextlib.suppress(Exception):
                err_body = exc.read(65536).decode("utf-8", errors="replace")
            return int(exc.code), err_body

    @staticmethod
    def _parse_bandcamp_html_search(html_text: str) -> tuple[list[dict], list[dict], list[dict]]:
        class _BCParser(HTMLParser):
            def __init__(self) -> None:
                super().__init__()
                self.items: list[dict] = []
                self.cur: dict | None = None
                self.li_depth = 0
                self.in_itemtype = False
                self.in_heading = False
                self.in_heading_a = False
                self.in_subhead = False
                self.buf: list[str] = []

            def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
                attr_d = {k: (v or "") for k, v in attrs}
                cls_tokens = set(attr_d.get("class", "").split())
                if tag == "li" and "searchresult" in cls_tokens and self.cur is None:
                    self.cur = {"url": "", "itemtype": "", "heading": "", "subhead": ""}
                    self.li_depth = 1
                    return
                if self.cur is not None:
                    if tag == "li":
                        self.li_depth += 1
                    elif tag == "div" and "itemtype" in cls_tokens:
                        self.in_itemtype = True
                        self.buf = []
                    elif tag == "div" and "heading" in cls_tokens:
                        self.in_heading = True
                    elif tag == "a" and self.in_heading:
                        self.in_heading_a = True
                        self.cur["url"] = attr_d.get("href", "").split("?", 1)[0].strip()
                        self.buf = []
                    elif tag == "div" and "subhead" in cls_tokens:
                        self.in_subhead = True
                        self.buf = []

            def handle_endtag(self, tag: str) -> None:
                if self.cur is None:
                    return
                if tag == "div" and self.in_itemtype:
                    self.cur["itemtype"] = " ".join("".join(self.buf).split()).lower()
                    self.in_itemtype = False
                elif tag == "a" and self.in_heading_a:
                    self.cur["heading"] = " ".join("".join(self.buf).split())
                    self.in_heading_a = False
                elif tag == "div" and self.in_heading:
                    self.in_heading = False
                elif tag == "div" and self.in_subhead:
                    self.cur["subhead"] = " ".join("".join(self.buf).split())
                    self.in_subhead = False
                elif tag == "li":
                    self.li_depth -= 1
                    if self.li_depth <= 0:
                        self.items.append(self.cur)
                        self.cur = None

            def handle_data(self, data: str) -> None:
                if self.in_itemtype or self.in_heading_a or self.in_subhead:
                    self.buf.append(data)

        parser = _BCParser()
        parser.feed(html_text)
        tracks: list[dict] = []
        albums: list[dict] = []
        bands: list[dict] = []
        for raw_it in parser.items:
            url = (raw_it.get("url") or "").split("?", 1)[0].strip()
            sp = urlsplit(url)
            if sp.scheme != "https" or not is_host_allowed_for_provider(sp.hostname or "", "ytdlp"):
                continue
            itype = raw_it.get("itemtype") or ""
            heading = raw_it.get("heading") or ""
            subhead = raw_it.get("subhead") or ""
            path_l = sp.path.lower()
            if "/track/" in path_l or itype == "track":
                artist, album = "", ""
                if subhead.startswith("from ") and " by " in subhead:
                    mid, _, art_part = subhead[5:].rpartition(" by ")
                    album, artist = mid.strip(), art_part.strip()
                elif subhead.startswith("by "):
                    artist = subhead[3:].strip()
                elif " by " in subhead:
                    artist = subhead.rpartition(" by ")[2].strip()
                tracks.append({"provider": "ytdlp", "kind": "track", "artist": artist, "album": album, "title": heading, "year": "", "url": url})
            elif "/album/" in path_l or itype == "album":
                artist = subhead[3:].strip() if subhead.startswith("by ") else (subhead.rpartition(" by ")[2].strip() if " by " in subhead else "")
                albums.append({"provider": "ytdlp", "kind": "album", "artist": artist, "album": heading, "title": "", "year": "", "url": url})
            elif itype == "artist" or itype == "band" or path_l in ("", "/", "/music"):
                bands.append({"name": heading, "url": f"https://{sp.hostname}"})
        return tracks, albums, bands

    @staticmethod
    def _parse_bandcamp_music_grid(html_text: str, base_origin: str, band_name: str) -> tuple[list[dict], list[dict]]:
        """Extracts tracks & albums from a Bandcamp band's /music page."""
        class _GridParser(HTMLParser):
            def __init__(self) -> None:
                super().__init__()
                self.items: list[tuple[str, str]] = []
                self.in_li = False
                self.in_a = False
                self.in_title = False
                self.cur_href = ""
                self.buf: list[str] = []

            def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
                attr_d = {k: (v or "") for k, v in attrs}
                cls = set(attr_d.get("class", "").split())
                if tag == "li" and "music-grid-item" in cls:
                    self.in_li = True
                    self.cur_href = ""
                    self.buf = []
                elif self.in_li and tag == "a" and not self.cur_href:
                    self.in_a = True
                    self.cur_href = attr_d.get("href", "").strip()
                elif self.in_li and tag == "p" and "title" in cls:
                    self.in_title = True
                    self.buf = []

            def handle_endtag(self, tag: str) -> None:
                if tag == "p" and self.in_title:
                    self.in_title = False
                elif tag == "a" and self.in_a:
                    self.in_a = False
                elif tag == "li" and self.in_li:
                    title = " ".join("".join(self.buf).split())
                    if self.cur_href and title:
                        self.items.append((self.cur_href, title))
                    self.in_li = False

            def handle_data(self, data: str) -> None:
                if self.in_title:
                    self.buf.append(data)

        p = _GridParser()
        p.feed(html_text)
        tracks: list[dict] = []
        albums: list[dict] = []
        seen_urls: set[str] = set()
        for href, title in p.items:
            full = urllib.parse.urljoin(base_origin.rstrip("/") + "/", href).split("?", 1)[0]
            sp = urlsplit(full)
            if sp.scheme != "https" or not is_host_allowed_for_provider(sp.hostname or "", "ytdlp") or full in seen_urls:
                continue
            seen_urls.add(full)
            if "/track/" in sp.path.lower():
                tracks.append({"provider": "ytdlp", "kind": "track", "artist": band_name, "album": "", "title": title, "year": "", "url": full})
            elif "/album/" in sp.path.lower():
                albums.append({"provider": "ytdlp", "kind": "album", "artist": band_name, "album": title, "title": "", "year": "", "url": full})
        return tracks, albums

    @staticmethod
    def _parse_bandcamp_album_tracks(html_text: str, album_url: str, fallback_artist: str = "", fallback_album: str = "") -> list[dict]:
        """Extracts individual tracks from a Bandcamp album page via JSON-LD or track_row_view."""
        sp_alb = urlsplit(album_url)
        base_origin = f"https://{sp_alb.hostname}"
        tracks: list[dict] = []
        seen: set[str] = set()

        for m in re.finditer(r'<script[^>]+type=["\x27]application/ld\+json["\x27][^>]*>(.*?)</script>', html_text, re.S | re.I):
            with contextlib.suppress(Exception):
                doc = json.loads(m.group(1).strip())
                if not isinstance(doc, dict):
                    continue
                alb_name = str(doc.get("name") or fallback_album or "").strip()
                by_art = doc.get("byArtist")
                art_name = str((by_art.get("name") if isinstance(by_art, dict) else "") or fallback_artist or "").strip()
                yr_raw = str(doc.get("datePublished") or "")
                yr_m = re.search(r"\b(19\d{2}|20\d{2})\b", yr_raw)
                yr = yr_m.group(1) if yr_m else ""
                tr_list = ((doc.get("track") or {}).get("itemListElement") or [])
                for row in tr_list:
                    it = (row.get("item") if isinstance(row, dict) else None) or {}
                    t_url = str(it.get("@id") or "").split("?", 1)[0].strip()
                    if t_url and not t_url.startswith("http"):
                        t_url = urllib.parse.urljoin(base_origin + "/", t_url)
                    sp_t = urlsplit(t_url)
                    if sp_t.scheme != "https" or not is_host_allowed_for_provider(sp_t.hostname or "", "ytdlp") or t_url in seen:
                        continue
                    t_name = str(it.get("name") or "").strip()
                    if t_name and "/track/" in sp_t.path.lower():
                        seen.add(t_url)
                        tracks.append({
                            "provider": "ytdlp",
                            "kind": "track",
                            "artist": art_name,
                            "album": alb_name,
                            "title": t_name,
                            "year": yr,
                            "url": t_url,
                        })
                if tracks:
                    return tracks

        # Fallback HTML track_row_view
        class _TrkParser(HTMLParser):
            def __init__(self) -> None:
                super().__init__()
                self.rows: list[tuple[str, str]] = []
                self.in_row = False
                self.in_a = False
                self.href = ""
                self.buf: list[str] = []

            def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
                attr_d = {k: (v or "") for k, v in attrs}
                cls = set(attr_d.get("class", "").split())
                if tag == "tr" and "track_row_view" in cls:
                    self.in_row = True
                    self.href = ""
                    self.buf = []
                elif self.in_row and tag == "a" and "/track/" in (attr_d.get("href") or ""):
                    self.in_a = True
                    self.href = attr_d.get("href", "").strip()
                    self.buf = []

            def handle_endtag(self, tag: str) -> None:
                if tag == "a" and self.in_a:
                    self.in_a = False
                    title = " ".join("".join(self.buf).split())
                    if self.href and title:
                        self.rows.append((self.href, title))
                elif tag == "tr" and self.in_row:
                    self.in_row = False

            def handle_data(self, data: str) -> None:
                if self.in_a:
                    self.buf.append(data)

        tp = _TrkParser()
        tp.feed(html_text)
        for href, title in tp.rows:
            full = urllib.parse.urljoin(base_origin + "/", href).split("?", 1)[0]
            sp_t = urlsplit(full)
            if sp_t.scheme == "https" and is_host_allowed_for_provider(sp_t.hostname or "", "ytdlp") and full not in seen:
                seen.add(full)
                tracks.append({
                    "provider": "ytdlp",
                    "kind": "track",
                    "artist": fallback_artist,
                    "album": fallback_album,
                    "title": title,
                    "year": "",
                    "url": full,
                })
        return tracks

    def _expand_bandcamp_bands(
        self,
        bands: list[dict],
        stype: str,
        limit: int,
        headers: dict[str, str],
        proxy_url: str,
    ) -> list[dict]:
        collected: list[dict] = []
        seen_urls: set[str] = set()
        for b in bands[:2]:
            b_url = str(b.get("url") or "").split("?", 1)[0].rstrip("/")
            b_name = str(b.get("name") or "").strip()
            sp_b = urlsplit(b_url)
            if sp_b.scheme != "https" or not is_host_allowed_for_provider(sp_b.hostname or "", "ytdlp"):
                continue
            origin = f"https://{sp_b.hostname}"
            code_m, body_m = self._http_fetch_text(f"{origin}/music", headers=headers, proxy_url=proxy_url, timeout=12)
            if code_m != 200 or not body_m or self._is_fastly_challenge(body_m):
                continue
            m_title = re.search(r"<title>(?:Music\s*\|\s*)?(.*?)</title>", body_m, re.I)
            if m_title and m_title.group(1).strip().lower() not in ("", "music"):
                b_name = _html.unescape(m_title.group(1).strip())
            grid_tracks, grid_albums = self._parse_bandcamp_music_grid(body_m, origin, b_name)
            # Single-release Bandcamp pages sometimes redirect /music directly to an album page
            if not grid_tracks and not grid_albums and ("track_row_view" in body_m or "MusicAlbum" in body_m):
                direct_tracks = self._parse_bandcamp_album_tracks(body_m, origin, b_name, "")
                for dt in direct_tracks:
                    if dt["url"] not in seen_urls:
                        seen_urls.add(dt["url"])
                        collected.append(dt)
                        if len(collected) >= limit:
                            return collected
                continue

            if stype == "album":
                for al in (grid_albums or grid_tracks):
                    if al["url"] not in seen_urls:
                        seen_urls.add(al["url"])
                        collected.append(al)
                        if len(collected) >= limit:
                            return collected
            else:
                for tr_it in grid_tracks:
                    if tr_it["url"] not in seen_urls:
                        seen_urls.add(tr_it["url"])
                        collected.append(tr_it)
                        if len(collected) >= limit:
                            return collected
                for al in grid_albums[:2]:
                    if len(collected) >= limit:
                        break
                    code_a, body_a = self._http_fetch_text(al["url"], headers=headers, proxy_url=proxy_url, timeout=12)
                    if code_a == 200 and body_a:
                        for tr_it in self._parse_bandcamp_album_tracks(body_a, al["url"], b_name, al["album"]):
                            if tr_it["url"] not in seen_urls:
                                seen_urls.add(tr_it["url"])
                                collected.append(tr_it)
                                if len(collected) >= limit:
                                    return collected
                if not collected:
                    for al in grid_albums:
                        if al["url"] not in seen_urls:
                            seen_urls.add(al["url"])
                            collected.append(al)
                            if len(collected) >= limit:
                                return collected
        return collected[:limit]

    def _search_bandcamp(self, query: str, stype: str, limit: int, username: str = "") -> list[dict]:
        proxy_url = get_user_proxy(username) if username else ""
        ua = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        html_hdrs = {"Accept": "text/html", "Referer": "https://bandcamp.com/", "Accept-Language": "en-US,en;q=0.9", "User-Agent": ua}
        clean_q = (query or "").strip()
        if "bandcamp.com" in clean_q.lower():
            raw_u = (clean_q if clean_q.startswith(("http://", "https://")) else f"https://{clean_q}").split("?", 1)[0].rstrip("/")
            sp_q = urlsplit(raw_u)
            q_host = (sp_q.hostname or "").lower()
            try:
                q_port = sp_q.port
            except ValueError:
                q_port = -1
            if (
                sp_q.scheme in ("http", "https")
                and sp_q.username is None
                and sp_q.password is None
                and q_port in (None, 80 if sp_q.scheme == "http" else 443)
                and (q_host == "bandcamp.com" or (q_host.endswith(".bandcamp.com") and len(q_host) > len(".bandcamp.com")))
            ):
                origin = f"https://{q_host}"
                path_l = sp_q.path.lower()
                if "/album/" in path_l:
                    ca, ba = self._http_fetch_text(f"{origin}{sp_q.path}", headers=html_hdrs, proxy_url=proxy_url, timeout=15)
                    if ca == 200 and ba and not self._is_fastly_challenge(ba):
                        if stype == "track":
                            tl = self._parse_bandcamp_album_tracks(ba, f"{origin}{sp_q.path}")
                            if tl:
                                return tl[:limit]
                        return [{"provider": self.name, "kind": "album", "artist": q_host.split(".")[0], "album": sp_q.path.split("/album/")[-1].replace("-", " ").strip(), "title": "", "year": "", "url": f"{origin}{sp_q.path}"}]
                elif "/track/" in path_l:
                    return [{"provider": self.name, "kind": "track", "artist": q_host.split(".")[0], "album": "", "title": sp_q.path.split("/track/")[-1].replace("-", " ").strip(), "year": "", "url": f"{origin}{sp_q.path}"}]
                else:
                    ex = self._expand_bandcamp_bands([{"name": q_host.split(".")[0], "url": origin}], stype, limit, html_hdrs, proxy_url)
                    if ex:
                        return ex[:limit]
        payload = json.dumps({
            "search_text": clean_q,
            "search_filter": "",
            "full_page": True,
            "fan_id": None,
        }).encode("utf-8")
        code, raw = self._http_fetch_text(
            "https://bandcamp.com/api/bcsearch_public_api/1/autocomplete_elastic",
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "Origin": "https://bandcamp.com",
                "Referer": "https://bandcamp.com/",
                "Accept-Language": "en-US,en;q=0.9",
                "User-Agent": ua,
            },
            proxy_url=proxy_url,
            timeout=12,
        )

        tracks: list[dict] = []
        albums: list[dict] = []
        bands: list[dict] = []
        raw_s = raw.strip()
        if code == 200 and raw_s and not raw_s.startswith("<"):
            try:
                doc = json.loads(raw_s)
                items = ((doc or {}).get("auto") or {}).get("results") or []
                for it in items:
                    if not isinstance(it, dict):
                        continue
                    item_type = str(it.get("type") or "").lower()
                    url = str(it.get("url") or "").strip().split("?", 1)[0]
                    sp = urlsplit(url)
                    if sp.scheme != "https" or not is_host_allowed_for_provider(sp.hostname or "", "ytdlp"):
                        continue
                    if item_type in ("t", "track"):
                        tracks.append({
                            "provider": self.name,
                            "kind": "track",
                            "artist": str(it.get("band_name") or "").strip(),
                            "album": str(it.get("album_name") or "").strip(),
                            "title": str(it.get("name") or "").strip(),
                            "year": "",
                            "url": url,
                        })
                    elif item_type in ("a", "album"):
                        albums.append({
                            "provider": self.name,
                            "kind": "album",
                            "artist": str(it.get("band_name") or "").strip(),
                            "album": str(it.get("name") or "").strip(),
                            "title": "",
                            "year": "",
                            "url": url,
                        })
                    elif item_type in ("b", "band"):
                        bands.append({
                            "name": str(it.get("name") or it.get("band_name") or "").strip(),
                            "url": f"https://{sp.hostname}",
                        })
            except ValueError:
                pass

        if not tracks and not albums and not bands:
            qs = urllib.parse.urlencode({"q": clean_q})
            h_code, h_body = self._http_fetch_text(
                f"https://bandcamp.com/search?{qs}",
                headers=html_hdrs,
                proxy_url=proxy_url,
                timeout=15,
            )
            if h_code == 200 and "searchresult" in h_body:
                tracks, albums, bands = self._parse_bandcamp_html_search(h_body)
            elif self._is_fastly_challenge(raw) or self._is_fastly_challenge(h_body) or h_code in (403, 429) or code in (403, 429) or "just a moment" in h_body.lower():
                raise RuntimeError("Bandcamp blocked search from this server IP (Fastly Client Challenge); use proxy in yt-dlp settings or paste a Bandcamp URL (e.g. artist.bandcamp.com)")
            elif code != 200 and h_code != 200:
                raise RuntimeError(f"Bandcamp search HTTP error ({code}/{h_code})")

        primary = albums if stype == "album" else tracks
        secondary = tracks if stype == "album" else albums
        if len(primary) < 3 and bands:
            expanded = self._expand_bandcamp_bands(bands, stype, limit, html_hdrs, proxy_url)
            seen_u = {x["url"] for x in primary}
            for ex in expanded:
                if ex["url"] not in seen_u:
                    seen_u.add(ex["url"])
                    primary.append(ex)
        if not primary and secondary:
            return secondary[:limit]
        return primary[:limit]

    @staticmethod
    def _is_youtube_target(url: str) -> bool:
        low = (url or "").strip().lower()
        if low.startswith("ytsearch"):
            return True
        host = (urlsplit(low).hostname or "").lower()
        return host in ("youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be", "music.youtube.com")

    def _run_ytdlp_with_403_fallback(
        self,
        *,
        url: str,
        stage_dir: Path,
        username: str,
        cookies_path: str | None,
        proxy_url: str,
        max_filesize_mb: int,
        max_playlist_items: int,
        allow_playlist: bool,
        extra_args: list[str],
        timeout_sec: int,
        job_id: str = "",
        cancel_event: threading.Event | None = None,
    ) -> tuple[int, str, bool]:
        client_profiles = (
            ("", "youtube:player_client=tv_samsung,web", "youtube:player_client=android,web_embedded,-visionos")
            if self._is_youtube_target(url)
            else ("",)
        )
        rc, out_txt, timed_out = -1, "", False
        for idx, ext_arg in enumerate(client_profiles):
            if idx > 0:
                for p in list(stage_dir.iterdir()):
                    with contextlib.suppress(OSError):
                        if p.is_dir() and not p.is_symlink():
                            shutil.rmtree(p, ignore_errors=True)
                        else:
                            p.unlink(missing_ok=True)
                log_msg(f"[ytdlp] Retrying YouTube download with {ext_arg} after HTTP 403", level="WARN", user=username)
            base_cmd, secrets_list = self._base_cli_args(
                username,
                cookies_path=cookies_path,
                proxy_url=proxy_url,
                max_filesize_mb=max_filesize_mb,
                max_playlist_items=max_playlist_items,
                allow_playlist=allow_playlist,
                extractor_args=ext_arg,
            )
            cmd = base_cmd + extra_args + ["--", url]
            rc, out_txt, timed_out = run_streaming_command(
                cmd,
                cwd=stage_dir,
                env=build_sanitized_subprocess_env(),
                timeout=timeout_sec,
                username=username,
                redact_secrets_list=secrets_list,
                job_id=job_id,
                cancel_event=cancel_event,
            )
            if (cancel_event is not None and cancel_event.is_set()) or timed_out or rc == 0:
                return rc, out_txt, timed_out
            is_403 = ("403" in out_txt or "Forbidden" in out_txt or "nsig" in out_txt.lower())
            if not is_403 or idx + 1 >= len(client_profiles):
                return rc, out_txt, timed_out
        return rc, out_txt, timed_out

    def _search_ytdlp_cli(self, prefix: str, query: str, stype: str, limit: int, username: str) -> list[dict]:
        if not self.is_available():
            raise RuntimeError("yt-dlp binary not installed")
        proxy_url = get_user_proxy(username)
        svc_hint = "soundcloud" if prefix.startswith("sc") else "youtube"
        with self._cookies_ctx(username, service=svc_hint) as ck_p:
            base_cmd, secrets_list = self._base_cli_args(
                username, cookies_path=ck_p, proxy_url=proxy_url, allow_playlist=True,
            )
            cmd = base_cmd + ["--flat-playlist", "--dump-single-json", f"{prefix}{limit}:{query}"]
            rc, out_txt, _ = run_cancellable_media_cmd(cmd, timeout=30, max_output_bytes=4 * 1024 * 1024)
        if rc != 0 or not out_txt.strip():
            raise RuntimeError(f"yt-dlp search failed ({prefix}, rc={rc})")
        doc = json.loads(out_txt)
        entries = doc.get("entries") if isinstance(doc, dict) else []
        results: list[dict] = []
        for it in (entries or [])[:limit]:
            if not isinstance(it, dict):
                continue
            raw_url = str(it.get("webpage_url") or it.get("url") or "").strip()
            if not raw_url.startswith("https://") and it.get("id") and prefix.startswith("yt"):
                raw_url = f"https://www.youtube.com/watch?v={it['id']}"
            sp = urlsplit(raw_url)
            if sp.scheme != "https" or not is_host_allowed_for_provider(sp.hostname or "", "ytdlp"):
                continue
            yr_raw = str(it.get("release_year") or it.get("upload_date") or "")[:4]
            results.append({
                "provider": self.name,
                "kind": stype,
                "artist": str(it.get("artist") or it.get("uploader") or it.get("channel") or "").strip(),
                "album": str(it.get("album") or "").strip(),
                "title": str(it.get("track") or it.get("title") or "").strip(),
                "year": yr_raw if yr_raw.isdigit() else "",
                "url": raw_url,
            })
        return results

    def search(
        self,
        query: str,
        username: str,
        *,
        search_type: str = "track",
        limit: int = 20,
        source: str = "ytmusic",
    ) -> list[dict]:
        q = (query or "").strip()
        if not q:
            return []
        stype = "album" if search_type == "album" else "track"
        lim = max(1, min(int(limit), 30))
        src = (source or "ytmusic").strip().lower()
        if src == "ytmusic":
            if _ytmusicapi_available():
                return self._search_ytmusic(q, stype, lim, username)
            return self._search_ytdlp_cli("ytsearch", q, stype, lim, username)
        if src == "soundcloud":
            return self._search_ytdlp_cli("scsearch", q, stype, lim, username)
        if src == "bandcamp":
            return self._search_bandcamp(q, stype, lim, username=username)
        if src == "youtube":
            return self._search_ytdlp_cli("ytsearch", q, stype, lim, username)
        raise ValueError(f"Unsupported yt-dlp search source: {source}")

    def download_track(self, query: TrackQuery, outdir: Path, username: str, *, dry_run: bool = False) -> DownloadResult:
        if not self.is_available():
            return DownloadResult(ok=False, failed=True, provider=self.name, error="yt-dlp not installed", reason="provider_unavailable")

        target_url = ""
        if _ytmusicapi_available():
            try:
                hits = self._search_ytmusic(f"{query.artist} {query.title}", "track", 5, username)
                ta, tt = normalize(query.artist), normalize(query.title)
                for h in hits:
                    ha, ht = normalize(h.get("artist") or ""), normalize(h.get("title") or "")
                    if tt and (tt == ht or tt in ht) and (not ta or ta in ha or ha in ta):
                        target_url = str(h.get("url") or "")
                        break
            except Exception:
                target_url = ""

        if not target_url:
            if not _ytmusicapi_available():
                target_url = f"ytsearch1:{query.artist} - {query.title}"
            else:
                return DownloadResult(ok=False, not_found=True, provider=self.name, reason="not_in_catalog")

        if dry_run:
            log_msg(f"[DRY-RUN] ytdlp: {query.artist} - {query.title} ({target_url}) -> {outdir}", user=username)
            return DownloadResult(ok=False, provider=self.name)

        outdir.mkdir(parents=True, exist_ok=True)
        limits = get_ytdlp_limits()
        stage = Path(tempfile.mkdtemp(prefix=".ytdlp_track_", dir=str(outdir)))
        proxy_url = get_user_proxy(username)
        try:
            with self._cookies_ctx(username, service="youtube") as ck_p:
                rc, _, timed_out = self._run_ytdlp_with_403_fallback(
                    url=target_url,
                    stage_dir=stage,
                    username=username,
                    cookies_path=ck_p,
                    proxy_url=proxy_url,
                    max_filesize_mb=int(limits["max_audio_mb"]),
                    max_playlist_items=0,
                    allow_playlist=False,
                    extra_args=[
                        "-x",
                        "--audio-format", "best",
                        "--embed-metadata",
                        "-o", str(stage / "%(artist,uploader)s - %(title)s.%(ext)s"),
                    ],
                    timeout_sec=env_int("YTDLP_TIMEOUT_SEC", 180),
                )
            if timed_out:
                return DownloadResult(ok=False, failed=True, provider=self.name, error="timeout")
            if rc != 0:
                return DownloadResult(ok=False, failed=True, provider=self.name, error=f"rc={rc}")

            staged_audio = [p for p in sorted(stage.rglob("*")) if is_valid_audio_file(p)]
            moved: list[Path] = []
            for src in staged_audio:
                ok_v, v_info = verify_audio_file(src)
                if not ok_v:
                    log_msg(f"[ytdlp] Rejected invalid audio '{src.name}' ({v_info})", level="WARN", user=username)
                    continue
                dst = move_file_unique_atomic(src, outdir, sanitize_filename_stem(src.stem, "track"), src.suffix)
                ensure_media_permissions(dst)
                moved.append(dst)
            if not moved:
                return DownloadResult(ok=False, failed=True, provider=self.name, error="No valid audio file produced")
            return DownloadResult(ok=True, provider=self.name, downloaded_files=moved)
        finally:
            shutil.rmtree(stage, ignore_errors=True)

    @staticmethod
    def _is_collection_url(url: str) -> bool:
        sp = urlsplit(url)
        low = url.lower()
        return ("list=" in sp.query.lower()) or ("/sets/" in low) or ("/album/" in low)

    def _download_video_separate(
        self,
        url: str,
        dest: Path,
        stage: Path,
        username: str,
        limits: dict,
        cookies_path: str | None,
        proxy_url: str,
        job_id: str,
        cancel_event: threading.Event | None,
        created_files_out: list[Path] | None,
        *,
        write_merge_note: bool = True,
    ) -> tuple[bool, str]:
        allow_pl = self._is_collection_url(url)
        timeout_sec = env_int("YTDLP_URL_TIMEOUT_SEC", 1800)

        v_stage = stage / "v"
        a_stage = stage / "a"
        v_stage.mkdir(parents=True, exist_ok=True)
        a_stage.mkdir(parents=True, exist_ok=True)

        rc_v, _, to_v = self._run_ytdlp_with_403_fallback(
            url=url,
            stage_dir=v_stage,
            username=username,
            cookies_path=cookies_path,
            proxy_url=proxy_url,
            max_filesize_mb=int(limits["max_video_mb"]),
            max_playlist_items=int(limits["max_playlist_items"]),
            allow_playlist=allow_pl,
            extra_args=["-f", "bestvideo/best", "-o", str(v_stage / "%(title).120B [%(id)s].video.%(ext)s")],
            timeout_sec=timeout_sec,
            job_id=job_id,
            cancel_event=cancel_event,
        )
        if cancel_event is not None and cancel_event.is_set():
            return False, "cancelled"
        if to_v:
            return False, "timeout"
        if rc_v != 0:
            return False, f"rc={rc_v}"

        rc_a, _, to_a = self._run_ytdlp_with_403_fallback(
            url=url,
            stage_dir=a_stage,
            username=username,
            cookies_path=cookies_path,
            proxy_url=proxy_url,
            max_filesize_mb=int(limits["max_video_mb"]),
            max_playlist_items=int(limits["max_playlist_items"]),
            allow_playlist=allow_pl,
            extra_args=["-f", "bestaudio", "-o", str(a_stage / "%(title).120B [%(id)s].audio.%(ext)s")],
            timeout_sec=timeout_sec,
            job_id=job_id,
            cancel_event=cancel_event,
        )
        if cancel_event is not None and cancel_event.is_set():
            return False, "cancelled"
        if to_a:
            return False, "timeout"

        moved_v: list[Path] = []
        moved_a: list[Path] = []
        for src in sorted(v_stage.rglob("*")):
            if cancel_event is not None and cancel_event.is_set():
                return False, "cancelled"
            if not src.is_file() or src.is_symlink() or src.suffix.lower() not in VIDEO_EXTS:
                continue
            ok_v, v_info = verify_video_file(src, cancel_event=cancel_event)
            if v_info == "cancelled":
                return False, "cancelled"
            if not ok_v:
                log_msg(f"[ytdlp] Rejected invalid video '{src.name}' ({v_info})", level="WARN", user=username)
                continue
            dst = move_file_unique_atomic(src, dest, sanitize_filename_stem(src.stem, "video"), src.suffix)
            ensure_media_permissions(dst)
            moved_v.append(dst)
            if created_files_out is not None:
                created_files_out.append(dst)

        if rc_a == 0:
            for src in sorted(a_stage.rglob("*")):
                if cancel_event is not None and cancel_event.is_set():
                    return False, "cancelled"
                if not is_valid_audio_file(src):
                    continue
                ok_a, a_info = verify_audio_file(src, cancel_event=cancel_event)
                if a_info == "cancelled":
                    return False, "cancelled"
                if not ok_a:
                    log_msg(f"[ytdlp] Rejected invalid audio '{src.name}' ({a_info})", level="WARN", user=username)
                    continue
                dst = move_file_unique_atomic(src, dest, sanitize_filename_stem(src.stem, "audio"), src.suffix)
                ensure_media_permissions(dst)
                moved_a.append(dst)
                if created_files_out is not None:
                    created_files_out.append(dst)

        if not moved_v and not moved_a:
            return False, "No valid video/audio streams were downloaded"

        if write_merge_note and moved_v and moved_a:
            v_name = moved_v[0].name
            a_name = moved_a[0].name
            readme_p = dest / "merge_instructions.txt"
            readme_p.write_text(
                "Separate streams were downloaded to save VPS CPU/RAM.\n"
                "Merge losslessly on your PC in seconds with:\n"
                f'ffmpeg -i "{v_name}" -i "{a_name}" -c copy "merged.mkv"\n',
                encoding="utf-8",
            )
            ensure_media_permissions(readme_p)
            if created_files_out is not None:
                created_files_out.append(readme_p)
        return True, "ok" if (moved_v and moved_a) else "partial:video_only"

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
        media_mode: str = "audio",
        video_container: str = "mkv",
    ) -> tuple[bool, str]:
        if not self.is_available():
            return False, "yt-dlp binary is not installed"

        mode = (media_mode or "audio").strip().lower()
        if mode not in ("audio", "video_separate", "video_remux"):
            mode = "audio"
        if mode != "audio" and target_mode not in ("zip", "direct"):
            return False, "Video downloads are allowed only with Destination = Download file(s) or Download ZIP"

        cont = "mp4" if (video_container or "").strip().lower() == "mp4" else "mkv"
        clean_folder = sanitize_path_component(folder_name, fallback="") if folder_name.strip() else ""
        dest = (outdir / clean_folder) if clean_folder else outdir
        dest.mkdir(parents=True, exist_ok=True)
        stage = Path(tempfile.mkdtemp(prefix=".ytdlp_stage_", dir=str(dest)))
        limits = get_ytdlp_limits()
        proxy_url = get_user_proxy(username)
        allow_pl = self._is_collection_url(url)

        url_service = _detect_ytdlp_service_from_url(url)
        try:
            with self._cookies_ctx(username, service=url_service) as ck_p:
                if mode == "video_separate":
                    return self._download_video_separate(
                        url, dest, stage, username, limits, ck_p, proxy_url,
                        job_id, cancel_event, created_files_out,
                        write_merge_note=(target_mode == "zip" or allow_pl),
                    )

                if mode == "video_remux":
                    fmt_expr = (
                        "bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best"
                        if cont == "mp4"
                        else "bestvideo+bestaudio/best"
                    )
                    rc, _, timed_out = self._run_ytdlp_with_403_fallback(
                        url=url,
                        stage_dir=stage,
                        username=username,
                        cookies_path=ck_p,
                        proxy_url=proxy_url,
                        max_filesize_mb=int(limits["max_video_mb"]),
                        max_playlist_items=int(limits["max_playlist_items"]),
                        allow_playlist=allow_pl,
                        extra_args=[
                            "-f", fmt_expr,
                            "--merge-output-format", cont,
                            "-o", str(stage / "%(title).140B [%(id)s].%(ext)s"),
                        ],
                        timeout_sec=env_int("YTDLP_URL_TIMEOUT_SEC", 1800),
                        job_id=job_id,
                        cancel_event=cancel_event,
                    )
                    if cancel_event is not None and cancel_event.is_set():
                        return False, "cancelled"
                    if timed_out:
                        return False, "timeout"
                    if rc != 0:
                        return False, f"rc={rc}"

                    moved_v: list[Path] = []
                    bad_v = 0
                    for src in sorted(stage.rglob("*")):
                        if cancel_event is not None and cancel_event.is_set():
                            return False, "cancelled"
                        if not src.is_file() or src.is_symlink() or src.suffix.lower() not in VIDEO_EXTS:
                            continue
                        ok_v, v_info = verify_video_file(src, cancel_event=cancel_event)
                        if v_info == "cancelled":
                            return False, "cancelled"
                        if not ok_v:
                            bad_v += 1
                            log_msg(f"[ytdlp] Rejected invalid video '{src.name}' ({v_info})", level="WARN", user=username)
                            continue
                        dst = move_file_unique_atomic(src, dest, sanitize_filename_stem(src.stem, "video"), src.suffix)
                        ensure_media_permissions(dst)
                        moved_v.append(dst)
                        if created_files_out is not None:
                            created_files_out.append(dst)
                    if not moved_v:
                        return False, ("Downloaded video failed ffprobe verification" if bad_v > 0 else "No video files were downloaded")
                    return True, (f"partial:{len(moved_v)}/{len(moved_v) + bad_v}" if bad_v > 0 else "ok")

                # Default: audio mode
                if clean_folder:
                    tpl = "%(artist,uploader)s - %(title)s.%(ext)s"
                elif target_mode in ("various", "single"):
                    tpl = "%(artist,uploader)s - %(title)s.%(ext)s"
                elif target_mode in ("various_albums", "zip", "album"):
                    tpl = "%(artist,uploader)s - %(album,playlist_title,title)s/%(playlist_index&{:02d} |)s%(title)s.%(ext)s"
                else:
                    tpl = "%(artist,uploader)s/%(artist,uploader)s - %(album,playlist_title,title)s/%(playlist_index&{:02d} |)s%(title)s.%(ext)s"

                rc, _, timed_out = self._run_ytdlp_with_403_fallback(
                    url=url,
                    stage_dir=stage,
                    username=username,
                    cookies_path=ck_p,
                    proxy_url=proxy_url,
                    max_filesize_mb=int(limits["max_audio_mb"]),
                    max_playlist_items=int(limits["max_playlist_items"]),
                    allow_playlist=allow_pl,
                    extra_args=[
                        "-x",
                        "--audio-format", "best",
                        "--embed-metadata",
                        "-o", str(stage / tpl),
                    ],
                    timeout_sec=env_int("YTDLP_URL_TIMEOUT_SEC", 1800),
                    job_id=job_id,
                    cancel_event=cancel_event,
                )
                if cancel_event is not None and cancel_event.is_set():
                    return False, "cancelled"
                if timed_out:
                    return False, "timeout"
                if rc != 0:
                    return False, f"rc={rc}"

                staged_audio = [p for p in sorted(stage.rglob("*")) if is_valid_audio_file(p)]
                if not staged_audio:
                    return False, "No audio files were downloaded"
                ok_cnt = 0
                bad_cnt = 0
                for src in staged_audio:
                    if cancel_event is not None and cancel_event.is_set():
                        return False, "cancelled"
                    ok_a, a_info = verify_audio_file(src, cancel_event=cancel_event)
                    if a_info == "cancelled":
                        return False, "cancelled"
                    if not ok_a:
                        bad_cnt += 1
                        log_msg(f"[ytdlp] Rejected invalid audio '{src.name}' ({a_info})", level="WARN", user=username)
                        continue
                    rel = src.relative_to(stage)
                    safe_rel_dir = sanitize_relative_dir(rel.parent)
                    dst = move_file_unique_atomic(src, dest / safe_rel_dir, sanitize_filename_stem(src.stem, "track"), src.suffix)
                    ensure_media_permissions(dst)
                    if created_files_out is not None:
                        created_files_out.append(dst)
                    ok_cnt += 1
                if ok_cnt == 0:
                    return False, "Downloaded files failed audio stream verification"
                if bad_cnt > 0:
                    return True, f"partial:{ok_cnt}/{ok_cnt + bad_cnt}"
                return True, "ok"
        finally:
            shutil.rmtree(stage, ignore_errors=True)
