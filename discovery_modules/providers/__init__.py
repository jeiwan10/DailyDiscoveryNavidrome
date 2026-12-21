#!/usr/bin/env python3
from pathlib import Path

from discovery_modules.logger import log_debug, log_msg
from discovery_modules.providers.base import BaseProvider, DownloadResult, TrackQuery
from discovery_modules.providers.gamdl import GamdlProvider
from discovery_modules.providers.yadal import YadalProvider
from discovery_modules.providers.yamdl import YamdlProvider

PROVIDERS: dict[str, BaseProvider] = {
    "yadal": YadalProvider(),
    "yamdl": YamdlProvider(),
    "gamdl": GamdlProvider(),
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
    last_result = DownloadResult(ok=False, not_found=True, provider="")
    any_error = False
    for pname in priority_list:
        prov = get_provider(pname)
        if not prov or not prov.is_available():
            log_debug(f"Provider {pname} unavailable; skipping", user=username)
            continue
        status = prov.get_auth_status(username)
        if not status.get("authenticated"):
            log_debug(f"Provider {pname} not authenticated for {username}; skipping", user=username)
            continue

        res = prov.download_track(query, outdir, username, dry_run=dry_run)
        if res.ok:
            return res
        if dry_run and not res.failed and not res.not_found:
            return res
        if res.failed:
            any_error = True
            last_result = res
            log_msg(f"[{pname}] Failed for {query.artist} - {query.title}: {res.error}; trying next provider", level="WARN", user=username)
            continue
        if res.not_found:
            log_debug(f"[{pname}] Not found: {query.artist} - {query.title}", user=username)
            last_result = res

    if any_error and last_result.not_found:
        return DownloadResult(ok=False, failed=True, not_found=False, provider=last_result.provider, error="All providers failed or missed")
    return last_result
