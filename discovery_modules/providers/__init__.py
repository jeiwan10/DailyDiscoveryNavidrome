#!/usr/bin/env python3
from pathlib import Path

from discovery_modules.logger import log_debug, log_msg
from discovery_modules.providers.base import BaseProvider, DownloadResult, TrackQuery, ensure_media_permissions, is_valid_audio_file
from discovery_modules.providers.gamdl import GamdlProvider
from discovery_modules.providers.yadal import YadalProvider
from discovery_modules.providers.yamdl import YamdlProvider
from discovery_modules.providers.deezer import DeezerProvider
from discovery_modules.providers.qobuz import QobuzProvider
from discovery_modules.providers.ytdlp import YtdlpProvider

PROVIDERS: dict[str, BaseProvider] = {
    "yadal": YadalProvider(),
    "yamdl": YamdlProvider(),
    "gamdl": GamdlProvider(),
    "ytdlp": YtdlpProvider(),
    "deezer": DeezerProvider(),
    "qobuz": QobuzProvider(),
}


def get_provider(name: str) -> BaseProvider | None:
    return PROVIDERS.get(name.strip().lower())


def get_all_providers() -> list[BaseProvider]:
    return list(PROVIDERS.values())


def download_with_fallback(
    query: TrackQuery,
    outdir: Path,
    username: str,
    priority_list: list[str],
    *,
    dry_run: bool = False,
) -> DownloadResult:
    attempted_any = False
    any_error = False
    any_policy_rejected = False
    last_error = ""
    last_provider = ""
    last_error_provider = ""

    for pname in priority_list:
        prov = get_provider(pname)
        if not prov or not prov.is_available():
            log_debug(f"Provider {pname} unavailable; skipping", user=username)
            continue
        try:
            status = prov.get_auth_status(username)
        except Exception as exc:
            log_msg(f"Provider {pname} auth status error ({exc}); skipping", level="WARN", user=username)
            continue
        if not status.get("authenticated"):
            log_debug(f"Provider {pname} not authenticated for {username}; skipping", user=username)
            continue

        attempted_any = True
        last_provider = pname
        res = prov.download_track(query, outdir, username, dry_run=dry_run)
        if res.ok:
            valid_files = [p for p in res.downloaded_files if is_valid_audio_file(p)]
            if valid_files:
                for vf in valid_files:
                    ensure_media_permissions(vf)
                res.downloaded_files = valid_files
                return res
            any_error = True
            last_error = "No audio file produced"
            last_error_provider = pname
            log_msg(f"[{pname}] Reported success without audio file for {query.artist} - {query.title}; trying next provider", level="WARN", user=username)
            continue
        if dry_run and not res.failed and not res.not_found:
            return res
        if res.failed:
            any_error = True
            last_error = res.error
            last_error_provider = pname
            log_msg(f"[{pname}] Failed for {query.artist} - {query.title}: {res.error}; trying next provider", level="WARN", user=username)
            continue
        if res.reason == "policy_rejected":
            any_policy_rejected = True
            last_error = res.error or "lossless_unavailable"
            log_debug(f"[{pname}] Rejected by quality policy: {query.artist} - {query.title}", user=username)
            continue
        if res.not_found:
            log_debug(f"[{pname}] Not found: {query.artist} - {query.title}", user=username)

    if not attempted_any:
        return DownloadResult(
            ok=False, failed=True, not_found=False, provider="",
            error="No authenticated provider available", reason="provider_unavailable",
        )
    if any_error:
        return DownloadResult(
            ok=False, failed=True, not_found=False, provider=last_error_provider or last_provider,
            error=last_error or "Provider error", reason="temp_error",
        )
    if any_policy_rejected:
        return DownloadResult(
            ok=False, failed=False, not_found=False, provider=last_provider,
            error=last_error or "lossless_unavailable", reason="policy_rejected",
        )
    return DownloadResult(ok=False, failed=False, not_found=True, provider=last_provider, reason="not_in_catalog")