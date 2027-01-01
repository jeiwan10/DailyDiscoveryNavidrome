const SUPPORTED_LANGS = ["en", "ru"];
const SUPPORTED_THEMES = ["retro", "light", "dark", "metro", "y2k"];
const WINDOW_IDS = ["main-window", "downloader-window", "logs-window"];

const I18N = {
  en: {
    title: "Daily Discovery – Web Portal",
    win_main: "📁 Daily Discovery – Control Portal",
    win_downloader: "⬇ Media Downloader & Search",
    win_logs: "📄 Execution Log (daily_discovery.log)",
    minimize: "Minimize",
    banner_title: "Daily Discovery & Lossless Manager",
    banner_sub_full: "Navidrome • ListenBrainz • yadal / yamdl / gamdl / ytdlp / deezer / qobuz",
    banner_sub_standalone: "Downloaders-Only Mode • yadal / yamdl / gamdl / ytdlp / deezer / qobuz",
    mode_standalone: "Downloaders Only",
    lang_label: "Lang:",
    theme_label: "Theme:",
    theme_retro: "Retro XP",
    theme_light: "Material Light",
    theme_dark: "Material Dark",
    theme_metro: "Metro Light",
    theme_y2k: "Y2K / Aero",
    tab_control: "Control",
    tab_profile: "Profile & Storage",
    tab_warmup: "LB Warm-Up",
    tab_providers: "Downloaders Auth",
    tab_admin: "Admin",
    tab_admin_jobs: "Jobs",
    sec_admin_jobs_all: "All Users Tasks & Control",
    col_aj_user: "User",
    col_aj_task: "Task",
    col_aj_status: "Status",
    col_aj_stop: "Stop",
    col_aj_del: "Delete",
    btn_aj_stop: "Stop",
    btn_aj_del: "Delete",
    aj_confirm_stop: "Stop this active task?",
    aj_confirm_del: "Delete this task record from database history? (Music files will NOT be deleted)",
    aj_stopped: "Task stop requested.",
    aj_deleted: "Task record deleted.",
    opt_aj_all: "All",
    lbl_aj_type: "Type",
    lbl_aj_sort: "Sort",
    opt_aj_newest: "Newest first",
    opt_aj_oldest: "Oldest first",
    opt_aj_user: "User (A–Z)",
    opt_aj_type: "Type (A–Z)",
    opt_aj_status: "Status (A–Z)",
    confirm_modal_title: "⚠ Confirm Action",
    btn_confirm_ok: "Confirm (Enter)",
    tip_admin_jobs: "Stop is enabled only when cancelling will not corrupt playlists, Nextcloud scans, or DB state (queued tasks, active provider_download before scan/finalize, and lb_warmup).\n\nDelete removes only finished/terminal history records from SQLite (disabled for active/live ZIP tasks). Music files on disk are NEVER deleted.",
    sec_admin_jobs_ret: "Task History Auto-Cleanup",
    lbl_jr_ok_days: "Keep successful tasks (days, min 10):",
    lbl_jr_err_days: "Keep failed/cancelled tasks (days, min 10):",
    btn_save_jr: "Save Cleanup Policy",
    jr_saved: "Task history auto-cleanup policy saved.",
    tip_jobs_retention: "Background worker automatically prunes old finished records every 60s (minimum 10 days).\n• Successful: done, downloaded, done_no_tracks, skipped_busy.\n• Failed/Cancelled: error, partial_error, done_scan_failed, cancelled, expired, interrupted.\nMusic files on disk are never touched.",
    sec_status: "Discovery Status & Quota",
    sec_playlists: "Playlists",
    sec_active_jobs: "Active Tasks & Queues",
    btn_rebuild: "Rebuild playlist",
    btn_init: "Initialize all 3 (--init)",
    btn_dryrun: "Preview (--dry-run)",
    btn_local_only: "Rebuild (local only)",
    sec_nc: "Nextcloud Scan (occ files:scan)",
    btn_scan_all: "Scan Nextcloud (all)",
    sec_dl: "Media Download (TIDAL / Yandex / Apple Music / Deezer / Qobuz / yt-dlp)",
    dl_advanced_title: "Advanced: Search in service",
    lbl_search_provider: "Search service:",
    lbl_search_type: "Type:",
    lbl_search_storefront: "Catalog region:",
    opt_storefront_auto: "Profile / Auto",
    opt_search_track: "Track",
    opt_search_album: "Album",
    lbl_search_query: "Query:",
    ph_search_query: "Artist, album or track title",
    btn_search: "Search",
    col_item: "Artist - Album - Track",
    col_year: "Year",
    col_link: "Link",
    col_dl: "Download",
    search_empty: "No results found.",
    search_loading: "Searching...",
    search_short: "Enter at least 2 characters.",
    dl_hint: "Search one service at a time or paste any supported URL.",
    lbl_provider: "Provider:",
    opt_auto: "Auto (by URL)",
    lbl_url: "URL or ID:",
    lbl_folder: "Folder (optional):",
    ph_folder: "Folder name to save tracks from a playlist or compilation",
    ph_url: "https://tidal.com/... | https://music.yandex.ru/... | https://music.apple.com/... | https://www.deezer.com/... | https://play.qobuz.com/... | https://youtube.com/... | isrc:...",
    lbl_target: "Destination:",
    opt_various: "Various",
    opt_various_albums: "Various Albums",
    opt_music: "music",
    opt_zip: "Download (file for track / ZIP for album)",
    opt_zip_force: "Download ZIP",
    btn_download: "Download »",
    sec_profile: "ListenBrainz & Service Settings",
    lbl_service_active: "Service active:",
    lbl_lb_user: "ListenBrainz user:",
    lbl_lb_token: "ListenBrainz token:",
    ph_lb_token_set: "Saved (leave blank to keep existing)",
    ph_lb_token_missing: "Not set — enter ListenBrainz token",
    ph_lb_token_decrypt_err: "⚠ Decrypt error — re-enter token",
    btn_lb_verify: "Verify",
    lb_verifying: "Checking ListenBrainz token...",
    lb_badge_ok: "ListenBrainz: OK",
    lb_badge_missing: "ListenBrainz: NO TOKEN",
    lb_badge_err: "ListenBrainz: ERROR",
    fav_apple_unsupported: "Automatic favorites export is not supported for Apple Music. Export your playlist as M3U/TXT/CSV/JSON and upload it above.",
    lbl_prio: "Downloader priority:",
    lbl_weekly: "Sync Weekly Exploration/Jams:",
    btn_save_profile: "Save profile",
    sec_activate: "Recommendation Service Activation",
    activate_explain: "Activation prepares DailyDiscovery, Various, and Various Albums inside your music library (1775) with two-level protection: existing folders and files are NEVER deleted. Until activated, playlist rotation stays paused.",
    btn_activate_svc: "Activate Recommendation Service",
    btn_deactivate_svc: "Stop Recommendations",
    sec_local_pwd: "Change Local Password",
    lbl_old_pass: "Current password:",
    lbl_new_pass: "New password (min 8):",
    lbl_conf_pass: "Confirm password:",
    btn_change_pwd: "Change password",
    pwd_mismatch: "New passwords do not match.",
    pwd_changed: "Password changed.",
    sec_warmup_text: "Import Track List",
    sec_warmup_file: "Upload Playlist File (.m3u, .m3u8, .txt, .csv, .json)",
    sec_warmup_fav: "Import Favorites (Liked Tracks)",
    sec_warmup_jobs: "Warm-Up History & Progress",
    warmup_notice: "Runs in its own isolated background thread and never blocks downloads, Nextcloud scans, or playlist rotation. Requires your ListenBrainz token saved in Profile.",
    ph_warmup_text: "Artist - Title\nArtist - Album - Title",
    btn_warmup_start: "Start Warm-Up »",
    btn_warmup_upload: "Upload & Warm Up",
    btn_fav_nd: "From Navidrome",
    btn_fav_tidal: "From TIDAL",
    btn_fav_yandex: "From Yandex Music",
    btn_fav_apple: "From Apple Music",
    warmup_pick_file: "Select a playlist file first.",
    warmup_started: "Warm-up started in background:",
    sec_storage: "Storage Folders & Confirmation (Admin)",
    storage_notice: "Folders DailyDiscovery, Various, and Various Albums are created ONLY after confirmation (1775). On error, permissions roll back; pre-existing folders are NEVER deleted.",
    btn_confirm_storage: "Confirm & Setup Folders (1775)",
    st_step_validating: "Validate paths",
    st_step_creating_dirs: "Create folders",
    st_step_setting_perms: "Permissions (1775)",
    st_step_scanning_nc: "Nextcloud scan",
    st_step_saving_db: "Save to DB",
    st_status_running: "Configuring storage...",
    st_status_done: "Storage configured & verified!",
    st_status_err: "Setup failed: ",
    privacy_notice: "Security & Privacy: All tokens/sessions are encrypted per user in state/users/id_<user_id>/ (HKDF-SHA256) and decrypted into /dev/shm RAM by default (set DD_REQUIRE_SHM=1 to forbid disk temp fallback). Temporary media staging (.yn_stage_*, .yadal_stage_*, .gamdl_stage_*) uses outdir on disk. Passwords are NEVER saved. See SECURITY.md.",
    tos_disclaimer_ui: "Notice: This software is NOT a DRM circumvention tool, protection bypass utility, or ToS violator. Using optional third-party provider adapters may violate those services' Terms of Service and may lead to token revocation or account restrictions. Where possible, consider using separate accounts.",
    yadal_auth_desc: "Processed locally by yadal via official TIDAL PKCE OAuth.",
    btn_start_yadal: "Start TIDAL PKCE Auth",
    yamdl_auth_desc: "Uses official Yandex OAuth Device Flow via MarshalX/yandex-music-api. Note: yamdl passes --token via CLI argv (/proc). Using unofficial clients may violate service terms and potentially affect the linked Yandex ID.",
    btn_start_yamdl: "Start Yandex Device Auth",
    gamdl_auth_desc: "Processed via gamdl Python API. Apple password and 2FA code are NEVER stored or logged.",
    btn_start_gamdl: "Sign in to Apple Music",
    sec_debug: "Diagnostics & Debug Mode",
    btn_diag: "Run System Diagnostics",
    sec_admin_local_users: "Local Accounts (Downloaders-Only Mode)",
    btn_save_local_user: "Save Local User",
    pl_params_title: "Playlist parameters",
    lbl_pl_total: "Tracks per playlist:",
    lbl_pl_artist: "Max per artist (0=unlim):",
    lbl_pl_ratio: "Own / Recs ratio:",
    lbl_pl_enhance_uniq: "Increase playlist uniqueness:",
    tip_pl_enhance_uniq: "Checks the other two Daily Discovery playlists before building a slot:\n• Local library tracks (e.g. 75): picks strictly unique tracks first (falls back to least-used only if your library is too small).\n• Recommendations (e.g. 75): reserves at least 50% (ceil, e.g. 38) strictly unique across all 3 playlists; the rest (37) may overlap if needed.",
    lbl_sso_enabled: "SSO Enabled:",
    lbl_quota_gb: "Quota (GB, 0=unlim):",
    btn_save_user_settings: "Save User Settings",
    ph_default: "default",
    ph_keep_password: "Leave blank to keep existing",
    lbl_nc_occ_preset: "NC occ preset:",
    lbl_nc_path_music: "NC music path:",
    lbl_nc_path_disc: "NC discovery path:",
    lbl_nc_path_var: "NC various path:",
    lbl_nc_path_varalb: "NC various albums:",
    quota_unlimited: "Quota: Unlimited",
    quota_lbl: "Quota",
    last_run_lbl: "Last run",
    mode_dl_only_lbl: "Mode: Downloaders Only",
    free_in_music_lbl: "Free in music",
    tok_expired_alert: "{name} token expired! Re-authenticate in Downloaders Auth tab.",
    msg_profile_saved: "Profile saved.",
    msg_user_updated: "User updated.",
    msg_global_nc_saved: "Global Nextcloud OCC saved.",
    msg_cancel_failed: "Cancel failed",
    msg_delete_failed: "Delete failed",
    msg_downloaded_short: "downloaded",
    msg_downloaded_prefix: "Downloaded",
    msg_conflict_preserved: "file conflict(s) in job_files will remain preserved.",
    msg_pair_cmd_hint: "One-time token valid for 10 minutes. Run on your PC, then click Verify session.",
    adm_tbl_user: "User",
    adm_tbl_sso: "SSO",
    adm_tbl_active: "Active",
    adm_tbl_dirs: "Dirs",
    adm_tbl_occ: "OCC",
    adm_tbl_quota: "Quota",
    adm_tbl_pl: "PL",
    adm_tbl_status: "Status",
    adm_tbl_root: "Root",
    adm_jobs_id: "ID",
    adm_jobs_progress: "Progress",
    adm_disk_free: "Disk: {free} GB free / {total} GB total | MB Cache: {cache}",
    btn_save_pl_params: "Save parameters",
    pl_params_saved: "Playlist parameters saved.",
    pl_unlim: "unlimited",
    sec_admin_pl_limits: "Global Playlist Limits",
    lbl_gl_max_total: "Max tracks per playlist:",
    lbl_gl_max_artist: "Max per artist (0=unlim):",
    lbl_gl_max_rec: "Max new/recs share (%):",
    btn_save_gl_limits: "Save Global Limits",
    gl_limits_saved: "Global playlist limits saved.",
    lbl_adm_pl_total: "Playlist tracks:",
    lbl_adm_pl_artist: "Max per artist (0=unlim):",
    lbl_adm_pl_local: "Own library (%):",
    pf_lbl_status: "Status",
    pf_lbl_last_ok: "Last full OK",
    pf_lbl_next: "Next",
    pf_lbl_queue: "Queue",
    pf_never: "never",
    pf_next_tick: "next tick",
    pf_queued_act: "queued (activation)",
    pf_retry_at: "retry @",
    pf_cont_batch: "continuing batch",
    sec_admin_prefetch: "MusicBrainz / ListenBrainz Cache Prefetcher",
    lbl_prefetch_interval: "Full run interval (hours, 1–168):",
    btn_save_prefetch: "Save Interval",
    btn_run_prefetch: "Run Now (--force)",
    pf_run_started: "Cache prefetch started in background (--force). Check Execution Log.",
    pf_saved: "Prefetch interval saved.",
    sec_admin_nc_global: "Global Server Nextcloud OCC",
    lbl_global_nc_en: "Server Nextcloud OCC enabled:",
    lbl_global_nc_cmd: "Default occ command:",
    lbl_global_nc_profiles: "Named OCC presets (name=command):",
    btn_save_global_nc: "Save Global OCC",
    opt_occ_global: "Global default",
    sec_admin_users: "Users, SSO, Quotas & Storage",
    sec_admin_jobs: "Worker Queue",
    status_ready: "Ready.",
    status_running: "Running: ",
    btn_copy: "Copy log",
    btn_dl_log: "Download .txt",
    btn_refresh: "Refresh",
    btn_logout: "Logout",
    btn_cancel: "Cancel",
    lbl_mine_only: "My logs",
    lbl_autorefresh: "Auto (30m)",
    log_select_hint: "Selection and copying enabled",
    log_truncated_hint: "scan cap reached",
    log_copied: "Log copied.",
    log_copy_err: "Copy failed.",
    log_interval: "Refresh: manual",
    log_interval_auto_min: "Auto: {m}m left",
    log_auto_expired: "Log auto-refresh turned off after 30 minutes.",
    yamdl_proxy_blocked_policy: "⚠ Saved personal proxy is blocked by administrator policy (private/loopback/link-local proxies disabled).",
    nd_temp_unreachable: "Navidrome is temporarily unreachable; your session was preserved. Retry in a few seconds.",
    log_empty: "(log is empty)",
    tb_main: "📁 Daily Discovery",
    tb_downloader: "⬇ Downloader",
    tb_logs: "📄 Log Viewer",
    zip_download: "Download ",
    zip_error: "Download/packaging failed",
    zip_building: "Processing...",
    zip_expired: "ZIP expired or removed.",
    zip_interrupted: "Interrupted by service restart.",
    zip_cancelled: "Job cancelled.",
    dl_done: "Download finished.",
    dl_scan_failed: "Files downloaded, but Nextcloud scan failed.",
    btn_retry_scan: "Retry Nextcloud Scan",
    jobs_empty: "No active or recent tasks.",
    job_queue_pos: "In queue: #",
    err_start: "Failed to start",
    login_title: "🔐 Sign In",
    login_hint: "Sign in with your account.",
    login_hint_sso: "Sign in with your Navidrome account.",
    login_hint_local: "Sign in with your local account (Downloaders-Only mode).",
    login_user: "Username:",
    login_pass: "Password:",
    login_btn: "Sign in »",
    login_failed: "Authentication failed",
    login_empty_fields: "Enter username and password.",
    reauth_title: "⚠ Navidrome Subsonic API",
    reauth_hint: "Your Navidrome Subsonic token is missing or invalid. Enter your password to generate a new encrypted token+salt.",
    reauth_pass_ph: "Password",
    reauth_btn: "Update token",
    auth_ok: "✔ LOGGED IN",
    auth_no: "✖ Not logged in",
    act_active: "✔ Recommendations active",
    act_stopped: "⏸ Recommendations stopped (files kept)",
    act_ready: "Ready! Click below to activate Daily Discovery.",
    act_need_setup: "To activate: 1) Save ListenBrainz user & token above, 2) Log in to at least one downloader.",
    gamdl_security_warn: "Transparency warning: Using third-party Apple Music clients may violate Apple Terms and carry higher risks for your Apple Account (device limits up to 90 days). Where possible, use a separate account and prefer local apple-auth.json import below.",
    gamdl_lbl_email: "Apple Account email:",
    gamdl_lbl_pass: "Password:",
    gamdl_lbl_reset_dev: "Reset device identity:",
    gamdl_lbl_2fa: "2FA verification code:",
    btn_gamdl_cancel: "Cancel",
    btn_gamdl_verify: "Verify session",
    btn_gamdl_send_2fa: "Verify",
    gamdl_alt_import_title: "Alternative: Import apple-auth.json (authenticate locally on your PC)",
    gamdl_alt_import_desc: "Run gamdl auth on your own computer so your Apple password and 2FA never reach this server, then upload or pair apple-auth.json. Delete the local copy after importing.",
    btn_gamdl_upload: "Upload file",
    btn_gamdl_pair: "Generate one-time upload command",
    btn_gamdl_copy_cmd: "Copy command",
    gamdl_legacy_pty_title: "Legacy terminal / PTY auth (deprecated)",
    btn_start_gamdl_pty: "Start legacy PTY auth",
    gamdl_cmd_copied: "Command copied (valid for 10 min, single use).",
    gamdl_pick_file: "Select an apple-auth.json file first.",
    gamdl_verifying: "Verifying saved session with Apple...",
    nav_docs: "Guide",
    docs_title: "📖 User Guide",
    btn_close: "Close",
    btn_back: "← Back",
    docs_loading: "Loading guide...",
    docs_error: "Failed to load guide.",
    yamdl_proxy_title: "Optional: HTTP / SOCKS5 proxy for Yandex Music",
    yamdl_proxy_lbl: "Proxy URL:",
    yamdl_proxy_ph: "http://host:port or socks5://user:pass@host:port",
    btn_save_proxy: "Save proxy",
    btn_clear_proxy: "Clear proxy",
    yamdl_proxy_saved: "Proxy saved (encrypted):",
    yamdl_proxy_cleared: "Personal proxy cleared.",
    yamdl_proxy_none: "No personal proxy configured (direct connection).",
    local_single_admin_note: "Downloaders-Only mode supports a single local administrator account. For multi-user access, upgrade to full Navidrome SSO mode (install.sh --update --activate-navidrome).",
    cancel_delete_prompt: "Cancel this running download?\nOK = Cancel and DELETE files downloaded by this task.\nCancel dialog = keep window open.",
    cancel_keep_prompt: "Stop this download and keep already downloaded files?",
    btn_cancel_del: "Stop & delete files",
    btn_delete_job_files: "Delete files",
    btn_delete_archive: "Delete archive",
    btn_delete_file: "Delete file",
    opt_dl_browser_video: "Download file (direct / ZIP for playlist)",
    zip_part_lbl: "Part",
    tip_playlists: "Rebuild rotates the oldest idle slot (1..3). --init refreshes all 3. --dry-run simulates without writing. Local-only skips downloads. Sync LB Weekly updates only LB Weekly Exploration & Jams.",
    tip_nc_scan: "Runs Nextcloud occ files:scan for the selected directory so newly downloaded files appear in Nextcloud.",
    tip_warmup: "Imports track history into ListenBrainz in an isolated background thread without blocking downloads or playlists.",
    tip_yadal_auth: "Official TIDAL PKCE OAuth flow processed locally. Tokens are encrypted per user and decrypted only in RAM (/dev/shm).",
    tip_yamdl_auth: "Official Yandex OAuth Device Flow. Note: yamdl CLI receives --token via argv (/proc) unless optional yamdl_native plugin is enabled.",
    tip_yamdl_proxy: "Optional proxy used for Yandex Music API search, downloads, and favorites import. Accepted formats: http://host:port, https://host:port, socks5://user:pass@host:port, socks5h://host:port. Stored encrypted per user.",
    tip_gamdl_auth: "Direct API auth processes password/2FA in server RAM only. For maximum isolation, prefer local apple-auth.json import below.",
    lossy_prompt_title: "No lossless available. Download lossy in max available quality?",
    btn_dl_lossy: "Download lossy (max)",
    btn_cancel_remove: "Cancel (remove job)",
    lossy_requeued: "Job re-queued with max available lossy quality.",
    lossy_cancel_confirm: "Cancel and remove this job from the list?",
    policy_modal_title: "⚠ Yandex Music Playlist",
    policy_modal_desc: "Not all tracks in a Yandex Music playlist may be available in lossless (FLAC). What should happen if a non-lossless track is encountered?",
    btn_policy_skip: "Skip non-lossless tracks",
    btn_policy_lossy: "Download in max available quality (lossless or lossy)",
    btn_sync_weekly: "Sync LB Weekly",
    lbl_weekly_dl: "Download missing Weekly tracks:",
    sec_admin_pl_schedule: "Playlist Auto-Build Schedule",
    lbl_sched_en: "Auto-build enabled:",
    lbl_sched_days: "Build interval (days, 1–30):",
    lbl_sched_jitter: "Random jitter window (hours, 0–48):",
    btn_save_sched: "Save Schedule",
    sched_saved: "Playlist auto-build schedule saved.",
    sched_every_d: "Auto-build: every",
    sched_days_unit: "d",
    sched_jitter_unit: "h jitter",
    sched_disabled: "Auto-build: paused by admin",
    sched_next: "Next",
    sched_last: "Last",
    sched_never: "never",
    lbl_prio_1: "1st priority:",
    lbl_prio_2: "2nd priority:",
    lbl_prio_3: "3rd priority:",
    opt_prio_none: "— Disabled —",
    lbl_apple_search_hint: "Apple Music search (exact names recommended):",
    tip_apple_search: "Fill in any 1, 2, or all 3 fields. Enter exact artist, album, or song titles for the most accurate Apple Music catalog results.",
    lbl_search_artist: "Artist:",
    lbl_search_album: "Album:",
    lbl_search_title: "Song title:",
    ph_search_artist: "Exact artist name (optional)",
    ph_search_album: "Exact album title (optional)",
    ph_search_title: "Exact song title (optional)",
    search_apple_short: "Enter at least 2 characters in Artist, Album, or Song title.",
    tip_prio: "Select the priority order for automated track downloads. Set any slot to Disabled to completely exclude that service from automatic downloads.",
    yamdl_lossy_lbl: "Download lossy if no lossless:",
    opt_yamdl_lossy_auto: "Automatically (default)",
    opt_yamdl_lossy_yes: "Yes",
    opt_yamdl_lossy_no: "No (strict lossless)",
    btn_save_yamdl_policy: "Save",
    yamdl_lossy_saved: "Yandex lossy policy saved:",
    tip_yamdl_lossy: "• Automatically (default):\nScheduled runs download the best available quality without asking. Manual downloads in UI ask once if lossless is missing.\n\n• Yes:\nNever asks; always falls back to max available lossy (both scheduled and manual).\n\n• No:\nNever asks; strictly skips tracks without lossless.",
    sec_admin_zip_limits: "Server Download & ZIP Limits",
    lbl_az_part: "Max ZIP part size (MB):",
    lbl_az_job: "Max size per job (MB, 0=unlim):",
    lbl_az_files: "Max files per job (0=unlim):",
    lbl_az_budget: "Total ZIP storage budget (MB, 0=unlim):",
    lbl_az_free: "Min free disk reserve (MB):",
    btn_save_zip_limits: "Save ZIP Limits",
    sec_admin_ytdlp: "yt-dlp: Updates & Global Limits",
    btn_ytdlp_update: "Check & Update yt-dlp",
    lbl_ytl_video: "Max video size (MB, 0=unlim):",
    lbl_ytl_audio: "Max audio size (MB, 0=unlim):",
    lbl_ytl_pl: "Max playlist items (1–500):",
    btn_save_ytl: "Save yt-dlp Limits",
    ytl_limits_saved: "yt-dlp global limits saved.",
    ytl_upd_triggered: "Update check requested via systemd.path (refreshing status shortly)...",
    ytl_upd_pending: "Update check is already pending.",
    tip_admin_ytdlp: "yt-dlp updates run as root via weekly systemd timer or systemd.path trigger (never writable by www-data), checking SHA2-256SUMS + pinned GPG key and testing --version as nobody.\n\nGlobal limits protect low-RAM/disk VPS hosts via --max-filesize and download watchdog.",
    lbl_prio_4: "4th priority:",
    lbl_prio_5: "5th priority:",
    providers_none_installed: "No optional downloader modules are currently installed. Run install.sh --update as root to install desired providers.",
    deezer_auth_desc: "Uses Deezer ARL cookie encrypted per user (passed via ephemeral /dev/shm config.toml).",
    tip_deezer_auth: "Public Deezer catalog search works without login. Downloading tracks requires an ARL cookie encrypted per user via HKDF-SHA256. Prefer a secondary account.",
    btn_how_get_arl: "How to get ARL",
    deezer_lbl_arl: "Deezer ARL cookie:",
    deezer_ph_arl: "Paste 192-char hex ARL cookie value",
    btn_deezer_save: "Save & Verify",
    btn_deezer_clear: "Clear ARL",
    deezer_lossy_lbl: "Lossy fallback if no FLAC:",
    opt_deezer_lossy_yes: "Yes (MP3 320/128 fallback)",
    deezer_verifying: "Verifying Deezer ARL...",
    deezer_arl_cleared: "Deezer ARL cleared.",
    ytdlp_auth_desc: "Public tracks and videos work without login. Optional Netscape cookies.txt are split by domain and merged without overwriting other services.",
    tip_ytdlp_auth: "YouTube Music / SoundCloud / Bandcamp public tracks work with zero login. Uploading cookies.txt splits entries into separate encrypted files per service (bandcamp, soundcloud, youtube) and merges keys without overwriting other services.",
    btn_how_get_cookies: "How to get cookies.txt",
    ytdlp_lbl_cookie_svc: "Cookies service:",
    opt_cookie_auto: "Auto (merge by domain)",
    ytdlp_lbl_cookies_file: "Upload cookies.txt:",
    btn_ytdlp_upload_cookies: "Upload",
    ytdlp_proxy_title: "Optional: HTTP / SOCKS5 proxy for yt-dlp",
    tip_ytdlp_proxy: "Optional proxy for yt-dlp (YouTube / YouTube Music / SoundCloud / Bandcamp) downloads and CLI search. Useful if YouTube blocks your VPS IP. Accepted formats: http://host:port, https://host:port, socks5://user:pass@host:port, socks5h://host:port. Stored encrypted per user.",
    ytdlp_pick_cookies: "Select a cookies.txt file first.",
    ytdlp_cookies_cleared: "Cookies cleared.",
    lbl_ytdlp_source: "Music source:",
    lbl_media_mode: "Media mode:",
    opt_media_audio: "Audio only",
    opt_media_video_sep: "Video: separate streams (no merge)",
    opt_media_video_remux: "Video: single file (no re-encoding)",
    opt_direct_separate_video: "Download separate files (video + audio)",
    opt_direct_single_video: "Download video file directly",
    lbl_video_container: "Container:",
    zip_limits_saved: "Server ZIP limits saved.",
    zip_usage_lbl: "Current ZIP storage used:",
    yamdl_probe_missing: "⚠ ffprobe missing (strict lossless verification unavailable)",
    yamdl_tag_missing: "⚠ ffmpeg missing (tracks saved without remux/tags)",
    logout_incomplete_warn: "Server logout could not be confirmed; your local browser token was removed, but the server session may remain active until expiry.",
    sso_disable_confirm: "Disable SSO access for user '{user}'?\n\nWhat will happen:\n• Web access is blocked immediately (auth_version bumped, sessions, pairing tokens, and ZIP grants revoked).\n• Queued background tasks (discovery, weekly, downloads, warm-up) will be cancelled and background runs suspended.\n• Music files, folder settings, and encrypted downloader sessions (TIDAL/Yandex/Apple) are NOT deleted and remain intact if you re-enable SSO later.",
    sso_disable_summary: "SSO disabled for '{user}': cancelled {total} queued task(s), revoked {pair} pairing token(s). Files and downloader sessions preserved.",
    sec_admin_dedup: "Space Saving & Cross-User Libraries",
    lbl_dedup_cross: "Use local files from other users' libraries when building recommendations?",
    lbl_dedup_links: "Save disk space with shared links (instead of copying)?",
    lbl_dedup_mode: "Link mode:",
    opt_dedup_hardlink: "hardlink (same inode, any POSIX FS)",
    opt_dedup_reflink: "reflink (CoW clone, Btrfs/XFS reflink)",
    btn_save_dedup: "Save Space-Saving Settings",
    btn_probe_fs: "Re-check FS",
    dedup_saved: "Space-saving settings saved.",
    dedup_fs_ok: "FS supports reflink (FICLONE).",
    dedup_fs_no: "reflink disabled: filesystem does not support FICLONE.",
    dedup_cross_dev_note: "Libraries are on different mounts — cross-mount tracks will use copy.",
    dedup_copy_note: "Mode: copy (matching tracks from other libraries are copied independently).",
    sec_admin_proxy_policy: "Downloader Proxy Policy",
    lbl_allow_priv_proxy: "Allow private/loopback/LAN proxies (SSRF risk):",
    btn_save_proxy_policy: "Save Proxy Policy",
    proxy_policy_saved: "Proxy policy saved.",
    tip_admin_proxy_policy: "By default, private, loopback (127.0.0.1/localhost), and link-local (169.254.x.x) proxy targets are blocked to prevent SSRF.\nEnable only if trusted users need a local/LAN proxy (e.g. 127.0.0.1:1080 or 192.168.x.x).",
    lbl_adm_nd_id: "Navidrome ID:",
    ph_adm_nd_id: "External Navidrome user ID",
    btn_adm_bind_nd: "Bind ID",
    adm_nd_id_bound: "Navidrome ID bound to user:",
    adm_nd_id_missing: "Enter Navidrome external user ID first.",
    confirm_deactivate_svc: "Stop recommendations for your account? Music files will NOT be deleted.",
    confirm_setup_storage: "Confirm creating/configuring DailyDiscovery, Various, Various Albums (1775)?",
    lbl_prio_6: "6th priority:",
    btn_submit: "Submit",
    ph_yadal_redirect: "Paste redirect URL (https://tidal.com/android/login/auth?code=...)",
    btn_send: "Send",
    ph_gamdl_pty: "Enter Apple ID / Password / 2FA code as prompted",
    qobuz_auth_desc: "Uses Qobuz user_id + user_auth_token encrypted per user (passed via ephemeral /dev/shm config.toml).",
    tip_qobuz_auth: "In play.qobuz.com DevTools (Network → Fetch/XHR → Request Headers), copy X-App-Id into Qobuz ID and X-User-Auth-Token into user_auth_token. (Alternatively, user.id from user/login Response also works.) Encrypted per user via HKDF-SHA256. Prefer a secondary account.",
    btn_how_get_qobuz: "How to get token",
    qobuz_lbl_uid: "Qobuz ID (X-App-Id / user.id):",
    qobuz_ph_uid: "X-App-Id or user.id from DevTools",
    qobuz_lbl_token: "user_auth_token:",
    qobuz_ph_token: "X-User-Auth-Token header value",
    qobuz_opt_app_title: "Optional: custom app_id / secrets",
    qobuz_ph_appid: "Optional numeric app_id",
    qobuz_ph_secrets: "Optional comma-separated secrets",
    btn_qobuz_clear: "Clear auth",
    qobuz_lbl_quality: "Max audio quality:",
    opt_qobuz_q4: "Hi-Res FLAC (24-bit / up to 192 kHz)",
    opt_qobuz_q3: "Hi-Res FLAC (24-bit / up to 96 kHz)",
    opt_qobuz_q2: "CD Lossless FLAC (16-bit / 44.1 kHz)",
    opt_qobuz_q1: "MP3 320 kbps",
    tip_qobuz_lossy: "Max quality applies to both manual downloads and automated playlists. Fallback from Hi-Res down to CD Lossless (16/44.1) happens automatically without asking.\n\n• Automatically (default): scheduled runs use best available without asking; manual UI downloads ask before saving lossy (MP3 320).\n• Yes: never asks, allows MP3 320 fallback.\n• No: strictly skips tracks without lossless.",
    qobuz_verifying: "Verifying Qobuz credentials...",
    qobuz_auth_cleared: "Qobuz credentials cleared.",
    qobuz_settings_saved: "Qobuz quality & policy saved.",
    lbl_adm_force_st: "Apply/re-apply 1775 folder permissions:",
    tip_adm_force_st: "Leave unchecked when editing only quota, SSO, or playlist limits. Check this only when you want to verify or re-apply 1775 sticky-bit folder permissions (requires the user's music_root in systemd ReadWritePaths).",
    btn_copy_code: "Copy code",
    msg_err_generic: "Error",
    msg_yadal_auth_ok: "✔ TIDAL auth succeeded!",
    msg_yamdl_auth_ok: "✔ Yandex Music token saved!",
    msg_gamdl_session_ok: "✔ Session OK",
    msg_search_failed: "Search failed",
    msg_verif_failed: "Verification failed",
    msg_import_failed: "Import failed",
    msg_local_admin_saved: "Local admin updated",
    msg_nd_db_libs: "Navidrome DB libraries: ",
    msg_debug_on: "Debug: ON",
    msg_debug_off: "Debug: OFF",
    msg_queue_lbl: "Queue:",
    msg_ui_error: "UI Error: ",
    ytl_st_binary: "Binary",
    ytl_st_installed: "installed",
    ytl_st_not_installed: "not installed",
    ytl_st_latest: "latest",
    ytl_st_status: "Status",
    ytl_st_pending: "[pending]",
    ytl_st_checked: "Checked",
    ytl_st_gpg_ok: "GPG ✔",
    ytl_st_gpg_lbl: "GPG",
    ytl_st_not_verified: "not verified",
    tip_dedup_settings: "• OFF (default): strictly isolated per user (user_id + music_root).\n• ON + links OFF → copy: finds matching tracks in other libraries and makes an independent copy.\n• ON + hardlink: 0 extra space on same FS; deleting/moving one copy never deletes the other, but in-place tag edits affect both users.\n• ON + reflink: 0 extra space via CoW (Btrfs / XFS with reflink=1 / bcachefs). Safe for Nextcloud and fully isolates in-place edits. Automatically disabled if FS lacks FICLONE."
  },
  ru: {
    title: "Daily Discovery – Веб-портал",
    win_main: "📁 Daily Discovery – Панель управления",
    win_downloader: "⬇ Загрузчик и поиск",
    win_logs: "📄 Журнал выполнения (daily_discovery.log)",
    minimize: "Свернуть",
    banner_title: "Daily Discovery & Lossless Manager",
    banner_sub_full: "Navidrome • ListenBrainz • yadal / yamdl / gamdl / ytdlp / deezer / qobuz",
    banner_sub_standalone: "Режим «только загрузчики» • yadal / yamdl / gamdl / ytdlp / deezer / qobuz",
    mode_standalone: "Только загрузчики",
    lang_label: "Язык:",
    theme_label: "Тема:",
    theme_retro: "Retro XP",
    theme_light: "Material Light",
    theme_dark: "Material Dark",
    theme_metro: "Metro Light",
    theme_y2k: "Y2K / Aero",
    tab_control: "Управление",
    tab_profile: "Профиль и папки",
    tab_warmup: "Прогрев LB",
    tab_providers: "Загрузчики",
    tab_admin: "Админ",
    tab_admin_jobs: "Задачи",
    sec_admin_jobs_all: "Задачи всех пользователей",
    col_aj_user: "Пользователь",
    col_aj_task: "Задача",
    col_aj_status: "Статус",
    col_aj_stop: "Остановить",
    col_aj_del: "Удалить",
    btn_aj_stop: "Стоп",
    btn_aj_del: "Удалить",
    aj_confirm_stop: "Остановить эту активную задачу?",
    aj_confirm_del: "Удалить запись задачи из истории БД? (Музыкальные файлы НЕ удаляются)",
    aj_stopped: "Запрос остановки отправлен.",
    aj_deleted: "Запись задачи удалена.",
    opt_aj_all: "Все",
    lbl_aj_type: "Тип",
    lbl_aj_sort: "Сортировка",
    opt_aj_newest: "Сначала новые",
    opt_aj_oldest: "Сначала старые",
    opt_aj_user: "Пользователь (A–Я)",
    opt_aj_type: "Тип задачи (A–Я)",
    opt_aj_status: "Статус (A–Я)",
    confirm_modal_title: "⚠ Подтверждение",
    btn_confirm_ok: "Подтвердить (Enter)",
    tip_admin_jobs: "Кнопка «Стоп» активна только там, где остановка безопасна (задачи в очереди queued, активные скачивания provider_download до стадии скана/финала и прогрев lb_warmup).\n\nКнопка «Удалить» активна только для завершённых задач и удаляет лишь запись из истории БД (активные и живые ZIP заблокированы). Музыкальные файлы на диске НИКОГДА не удаляются.",
    sec_admin_jobs_ret: "Автоочистка истории задач",
    lbl_jr_ok_days: "Хранить успешные задачи (дней, мин. 10):",
    lbl_jr_err_days: "Хранить задачи с ошибками/отменой (дней, мин. 10):",
    btn_save_jr: "Сохранить автоочистку",
    jr_saved: "Настройки автоочистки задач сохранены.",
    tip_jobs_retention: "Воркер каждые 60с автоматически удаляет старые записи из истории БД (минимум 10 дней).\n• Успешные: done, downloaded, done_no_tracks, skipped_busy.\n• Ошибки/отмена: error, partial_error, done_scan_failed, cancelled, expired, interrupted.\nМузыкальные файлы на диске не затрагиваются.",
    sec_status: "Статус и квота",
    sec_playlists: "Плейлисты",
    sec_active_jobs: "Активные задачи и очереди",
    btn_rebuild: "Пересобрать плейлист",
    btn_init: "Инициализировать все 3 (--init)",
    btn_dryrun: "Предпросмотр (--dry-run)",
    btn_local_only: "Обновить только из локальных файлов",
    sec_nc: "Сканирование Nextcloud (occ files:scan)",
    btn_scan_all: "Сканировать Nextcloud (всё)",
    sec_dl: "Загрузка (TIDAL / Яндекс.Музыка / Apple Music / Deezer / Qobuz / yt-dlp)",
    dl_advanced_title: "Дополнительно: поиск по сервису",
    lbl_search_provider: "Сервис поиска:",
    lbl_search_type: "Тип:",
    lbl_search_storefront: "Регион каталога:",
    opt_storefront_auto: "Профиль / Авто",
    opt_search_track: "Трек",
    opt_search_album: "Альбом",
    lbl_search_query: "Запрос:",
    ph_search_query: "Исполнитель, альбом или название трека",
    btn_search: "Найти",
    col_item: "Исполнитель - Альбом - Трек",
    col_year: "Год",
    col_link: "Ссылка",
    col_dl: "Скачать",
    search_empty: "Ничего не найдено.",
    search_loading: "Поиск...",
    search_short: "Введите минимум 2 символа.",
    dl_hint: "Ищите по одному сервису или вставьте любую поддерживаемую ссылку.",
    lbl_provider: "Провайдер:",
    opt_auto: "Авто (по ссылке)",
    lbl_url: "Ссылка или ID:",
    lbl_folder: "Папка (опционально):",
    ph_folder: "В какую папку добавить песни из плейлиста или сборника",
    ph_url: "https://tidal.com/... | https://music.yandex.ru/... | https://music.apple.com/... | https://www.deezer.com/... | https://play.qobuz.com/... | https://youtube.com/... | isrc:...",
    lbl_target: "Назначение:",
    opt_various: "Various",
    opt_various_albums: "Various Albums",
    opt_music: "music",
    opt_zip: "Скачать (трек файлом / альбом в ZIP)",
    opt_zip_force: "Скачать ZIP",
    btn_download: "Скачать »",
    sec_profile: "Настройки ListenBrainz и сервиса",
    lbl_service_active: "Сервис активен:",
    lbl_lb_user: "Пользователь ListenBrainz:",
    lbl_lb_token: "Токен ListenBrainz:",
    ph_lb_token_set: "Сохранён (оставьте пустым, чтобы не менять)",
    ph_lb_token_missing: "Не задан — введите токен ListenBrainz",
    ph_lb_token_decrypt_err: "⚠ Ошибка расшифровки — введите заново",
    btn_lb_verify: "Проверить",
    lb_verifying: "Проверка токена ListenBrainz...",
    lb_badge_ok: "ListenBrainz: OK",
    lb_badge_missing: "ListenBrainz: НЕТ ТОКЕНА",
    lb_badge_err: "ListenBrainz: ОШИБКА",
    fav_apple_unsupported: "Автоматический экспорт лайков из Apple Music не поддерживается. Экспортируйте плейлист в M3U/TXT/CSV/JSON и загрузите выше.",
    lbl_prio: "Приоритет загрузчиков:",
    lbl_weekly: "Синхронизация Weekly Exploration/Jams:",
    btn_save_profile: "Сохранить профиль",
    sec_activate: "Активация рекомендательного сервиса",
    activate_explain: "Активация подготовит папки DailyDiscovery, Various и Various Albums внутри вашей библиотеки (права 1775) с двухступенчатой защитой: существующие папки и файлы НИКОГДА не удаляются. Пока вы не нажмёте кнопку, задачи для вашего аккаунта не запускаются.",
    btn_activate_svc: "Активировать рекомендательный сервис",
    btn_deactivate_svc: "Остановить рекомендации",
    sec_local_pwd: "Смена локального пароля",
    lbl_old_pass: "Текущий пароль:",
    lbl_new_pass: "Новый пароль (мин. 8):",
    lbl_conf_pass: "Подтвердите пароль:",
    btn_change_pwd: "Сменить пароль",
    pwd_mismatch: "Новые пароли не совпадают.",
    pwd_changed: "Пароль изменён.",
    sec_warmup_text: "Импорт списка треков",
    sec_warmup_file: "Загрузить файл плейлиста (.m3u, .m3u8, .txt, .csv, .json)",
    sec_warmup_fav: "Выгрузить любимое (лайки)",
    sec_warmup_jobs: "История и прогресс прогрева",
    warmup_notice: "Работает в отдельном фоновом потоке и НЕ влияет на очереди скачиваний, сканы Nextcloud и ротации плейлистов. Требуется сохранённый токен ListenBrainz в профиле.",
    ph_warmup_text: "Исполнитель - Трек\nИсполнитель - Альбом - Трек",
    btn_warmup_start: "Запустить прогрев »",
    btn_warmup_upload: "Загрузить и прогреть",
    btn_fav_nd: "Из Navidrome",
    btn_fav_tidal: "Из TIDAL",
    btn_fav_yandex: "Из Яндекс.Музыки",
    btn_fav_apple: "Из Apple Music",
    warmup_pick_file: "Сначала выберите файл плейлиста.",
    warmup_started: "Прогрев запущен в фоне:",
    sec_storage: "Папки хранения и подтверждение (Админ)",
    storage_notice: "Папки DailyDiscovery, Various и Various Albums создаются ТОЛЬКО после подтверждения (1775). При ошибке права откатываются, ранее существовавшие папки НЕ удаляются.",
    btn_confirm_storage: "Подтвердить и настроить папки (1775)",
    st_step_validating: "Проверка путей",
    st_step_creating_dirs: "Создание папок",
    st_step_setting_perms: "Назначение прав 1775",
    st_step_scanning_nc: "Сканирование Nextcloud",
    st_step_saving_db: "Сохранение в БД",
    st_status_running: "Настройка папок и прав...",
    st_status_done: "Папки, права и сканирование успешно выполнены!",
    st_status_err: "Ошибка настройки: ",
    privacy_notice: "Безопасность: все токены и сессии зашифрованы индивидуально в state/users/id_<user_id>/ (HKDF-SHA256) и по умолчанию расшифровываются в RAM (/dev/shm; задайте DD_REQUIRE_SHM=1 для запрета fallback на диск). Временные медиафайлы (.yn_stage_*, .yadal_stage_*, .gamdl_stage_*) сохраняются в outdir на диске. Пароли НИКОГДА не сохраняются. Подробнее — в SECURITY.md.",
    tos_disclaimer_ui: "Примечание: наше ПО НЕ является средством обхода DRM, систем защиты или нарушителем ToS. Использование опциональных сторонних адаптеров может нарушать правила сервисов и потенциально привести к отзыву токенов или ограничениям аккаунта. По возможности используйте отдельные аккаунты.",
    yadal_auth_desc: "Обрабатывается локально бинарником yadal через официальный PKCE OAuth TIDAL.",
    btn_start_yadal: "Авторизация TIDAL (PKCE)",
    yamdl_auth_desc: "Использует официальный Yandex OAuth Device Flow через MarshalX/yandex-music-api. Примечание: yamdl передаёт --token через CLI (/proc). Неофициальные клиенты могут нарушать правила сервиса и потенциально затронуть связанный Яндекс ID.",
    btn_start_yamdl: "Авторизация Яндекс.Музыки",
    gamdl_auth_desc: "Обрабатывается через gamdl Python API. Пароль Apple и код 2FA никогда не сохраняются и не логируются.",
    btn_start_gamdl: "Войти в Apple Music",
    sec_debug: "Диагностика и режим отладки",
    btn_diag: "Запустить диагностику",
    sec_admin_local_users: "Локальные учётные записи (только загрузчики)",
    btn_save_local_user: "Сохранить пользователя",
    pl_params_title: "Параметры сборки плейлистов",
    lbl_pl_total: "Треков в плейлисте:",
    lbl_pl_artist: "Макс. на артиста (0=без лим.):",
    lbl_pl_ratio: "Своя / Рекомендации:",
    lbl_pl_enhance_uniq: "Повысить уникальность плейлистов:",
    tip_pl_enhance_uniq: "Перед сборкой проверяет два других плейлиста Daily Discovery:\n• Локальная библиотека (например 75): выбирает только треки, которых нет в других слотах (повторы допустимы лишь если библиотека слишком мала).\n• Рекомендации (например 75): не менее 50% (с округлением вверх, т.е. 38) уникальны между всеми 3 плейлистами; остальные (37) могут повторяться.",
    lbl_sso_enabled: "SSO включён:",
    lbl_quota_gb: "Квота (ГБ, 0=без лим.):",
    btn_save_user_settings: "Сохранить настройки пользователя",
    ph_default: "по умолч.",
    ph_keep_password: "Оставьте пустым, чтобы не менять",
    lbl_nc_occ_preset: "Пресет NC occ:",
    lbl_nc_path_music: "Путь NC music:",
    lbl_nc_path_disc: "Путь NC discovery:",
    lbl_nc_path_var: "Путь NC various:",
    lbl_nc_path_varalb: "Путь NC various albums:",
    quota_unlimited: "Квота: без лимита",
    quota_lbl: "Квота",
    last_run_lbl: "Последний запуск",
    mode_dl_only_lbl: "Режим: только загрузчики",
    free_in_music_lbl: "Свободно в music",
    tok_expired_alert: "Токен {name} истёк! Войдите заново во вкладке «Загрузчики».",
    msg_profile_saved: "Профиль сохранён.",
    msg_user_updated: "Пользователь обновлён.",
    msg_global_nc_saved: "Глобальный Nextcloud OCC сохранён.",
    msg_cancel_failed: "Ошибка отмены",
    msg_delete_failed: "Ошибка удаления",
    msg_downloaded_short: "скачано",
    msg_downloaded_prefix: "Скачано",
    msg_conflict_preserved: "конфликтующих записей в job_files останутся сохранёнными.",
    msg_pair_cmd_hint: "Одноразовый токен действует 10 минут. Выполните команду на ПК, затем нажмите «Проверить сессию».",
    adm_tbl_user: "Пользователь",
    adm_tbl_sso: "SSO",
    adm_tbl_active: "Активен",
    adm_tbl_dirs: "Папки",
    adm_tbl_occ: "OCC",
    adm_tbl_quota: "Квота",
    adm_tbl_pl: "PL",
    adm_tbl_status: "Статус",
    adm_tbl_root: "Корень",
    adm_jobs_id: "ID",
    adm_jobs_progress: "Прогресс",
    adm_disk_free: "Диск: {free} ГБ свободно / {total} ГБ всего | Кэш MB: {cache}",
    btn_save_pl_params: "Сохранить параметры",
    pl_params_saved: "Параметры сборки плейлистов сохранены.",
    pl_unlim: "без лимита",
    sec_admin_pl_limits: "Глобальные лимиты плейлистов",
    lbl_gl_max_total: "Макс. треков в плейлисте:",
    lbl_gl_max_artist: "Макс. на артиста (0=без лим.):",
    lbl_gl_max_rec: "Макс. доля новых песен (%):",
    btn_save_gl_limits: "Сохранить лимиты",
    gl_limits_saved: "Глобальные лимиты сохранены.",
    lbl_adm_pl_total: "Треков в плейлисте:",
    lbl_adm_pl_artist: "Макс. на артиста (0=без лим.):",
    lbl_adm_pl_local: "Своя библиотека (%):",
    pf_lbl_status: "Статус",
    pf_lbl_last_ok: "Последний полный OK",
    pf_lbl_next: "Следующий",
    pf_lbl_queue: "Очередь",
    pf_never: "никогда",
    pf_next_tick: "ближайший тик",
    pf_queued_act: "в очереди (активация)",
    pf_retry_at: "повтор в",
    pf_cont_batch: "продолжение пачки",
    sec_admin_prefetch: "Автопополнение кэша MusicBrainz / ListenBrainz",
    lbl_prefetch_interval: "Интервал полного запуска (часы, 1–168):",
    btn_save_prefetch: "Сохранить интервал",
    btn_run_prefetch: "Запустить сейчас (--force)",
    pf_run_started: "Прогрев кэша запущен в фоне (--force). Следите за журналом логов.",
    pf_saved: "Интервал автопополнения сохранён.",
    sec_admin_nc_global: "Глобальный Nextcloud OCC сервера",
    lbl_global_nc_en: "Включить Nextcloud OCC на сервере:",
    lbl_global_nc_cmd: "Команда occ по умолчанию:",
    lbl_global_nc_profiles: "Именованные пресеты OCC (имя=команда):",
    btn_save_global_nc: "Сохранить глобальный OCC",
    opt_occ_global: "По умолчанию (глобальная)",
    sec_admin_users: "Пользователи, SSO, квоты и папки",
    sec_admin_jobs: "Очередь задач",
    status_ready: "Готово.",
    status_running: "Выполняется: ",
    btn_copy: "Копировать лог",
    btn_dl_log: "Скачать .txt",
    btn_refresh: "Обновить",
    btn_logout: "Выход",
    btn_cancel: "Отмена",
    lbl_mine_only: "Мои логи",
    lbl_autorefresh: "Авто (30 мин)",
    log_select_hint: "Выделение и копирование включены",
    log_truncated_hint: "достигнут лимит глубины скана",
    log_copied: "Лог скопирован.",
    log_copy_err: "Ошибка копирования.",
    log_interval: "Обновление: вручную",
    log_interval_auto_min: "Авто: ост. {m} мин",
    log_auto_expired: "Автообновление лога отключено через 30 минут.",
    yamdl_proxy_blocked_policy: "⚠ Сохранённый личный прокси заблокирован политикой администратора (приватные/локальные адреса запрещены).",
    nd_temp_unreachable: "Navidrome временно недоступен; ваша сессия сохранена. Повторите через несколько секунд.",
    log_empty: "(лог пуст)",
    tb_main: "📁 Daily Discovery",
    tb_downloader: "⬇ Загрузчик",
    tb_logs: "📄 Журнал логов",
    zip_download: "Скачать ",
    zip_error: "Ошибка загрузки/упаковки",
    zip_building: "В процессе...",
    zip_expired: "ZIP истёк или удалён.",
    zip_interrupted: "Прервано перезапуском сервиса.",
    zip_cancelled: "Задача отменена.",
    dl_done: "Загрузка завершена.",
    dl_scan_failed: "Файлы скачаны, но сканирование Nextcloud завершилось с ошибкой.",
    btn_retry_scan: "Повторить скан Nextcloud",
    jobs_empty: "Нет активных или недавних задач.",
    job_queue_pos: "В очереди: #",
    err_start: "Ошибка запуска",
    login_title: "🔐 Вход в систему",
    login_hint: "Войдите под вашей учётной записью.",
    login_hint_sso: "Войдите под вашей учётной записью Navidrome.",
    login_hint_local: "Войдите под локальной учётной записью (режим «только загрузчики»).",
    login_user: "Логин:",
    login_pass: "Пароль:",
    login_btn: "Войти »",
    login_failed: "Ошибка авторизации",
    login_empty_fields: "Введите логин и пароль.",
    reauth_title: "⚠ Navidrome Subsonic API",
    reauth_hint: "Токен Navidrome отсутствует или устарел. Введите пароль для генерации нового зашифрованного токена+соли.",
    reauth_pass_ph: "Пароль",
    reauth_btn: "Обновить токен",
    auth_ok: "✔ ВХОД ВЫПОЛНЕН",
    auth_no: "✖ Не авторизован",
    act_active: "✔ Рекомендации активны",
    act_stopped: "⏸ Рекомендации остановлены (файлы сохранены)",
    act_ready: "Готово! Нажмите кнопку ниже для активации сервиса.",
    act_need_setup: "Для активации: 1) Сохраните логин и токен ListenBrainz выше, 2) Авторизуйтесь хотя бы в одном загрузчике.",
    gamdl_security_warn: "Предупреждение: сторонние клиенты Apple Music могут нарушать правила Apple и нести повышенные риски для Apple Account (лимиты устройств до 90 дней). По возможности используйте отдельный аккаунт и предпочитайте локальный импорт apple-auth.json ниже.",
    gamdl_lbl_email: "Email Apple Account:",
    gamdl_lbl_pass: "Пароль:",
    gamdl_lbl_reset_dev: "Сбросить ID устройства:",
    gamdl_lbl_2fa: "Код подтверждения 2FA:",
    btn_gamdl_cancel: "Отмена",
    btn_gamdl_verify: "Проверить сессию",
    btn_gamdl_send_2fa: "Подтвердить",
    gamdl_alt_import_title: "Альтернатива: импорт apple-auth.json (вход локально на вашем ПК)",
    gamdl_alt_import_desc: "Выполните gamdl auth на своём компьютере (пароль Apple ID и 2FA не попадут на сервер), затем загрузите или привяжите apple-auth.json. После импорта удалите локальную копию.",
    btn_gamdl_upload: "Загрузить файл",
    btn_gamdl_pair: "Создать одноразовую команду",
    btn_gamdl_copy_cmd: "Копировать команду",
    gamdl_legacy_pty_title: "Устаревшая терминальная / PTY-авторизация (deprecated)",
    btn_start_gamdl_pty: "Запустить legacy PTY",
    gamdl_cmd_copied: "Команда скопирована (действует 10 мин, одноразовая).",
    gamdl_pick_file: "Сначала выберите файл apple-auth.json.",
    gamdl_verifying: "Проверка сохранённой сессии в Apple...",
    nav_docs: "Инструкция",
    docs_title: "📖 Инструкция пользователя",
    btn_close: "Закрыть",
    btn_back: "← Назад",
    docs_loading: "Загрузка инструкции...",
    docs_error: "Не удалось загрузить инструкцию.",
    yamdl_proxy_title: "Опционально: HTTP / SOCKS5 прокси для Яндекс.Музыки",
    yamdl_proxy_lbl: "Адрес прокси:",
    yamdl_proxy_ph: "http://host:port или socks5://user:pass@host:port",
    btn_save_proxy: "Сохранить прокси",
    btn_clear_proxy: "Очистить прокси",
    yamdl_proxy_saved: "Прокси сохранён (зашифрован):",
    yamdl_proxy_cleared: "Персональный прокси очищен.",
    yamdl_proxy_none: "Персональный прокси не задан (прямое соединение).",
    local_single_admin_note: "Режим «только загрузчики» рассчитан на одну локальную учётную запись администратора. Для многопользовательской работы перейдите на полный режим с Navidrome SSO (install.sh --update --activate-navidrome).",
    cancel_delete_prompt: "Остановить загрузку?\nОК = Остановить и УДАЛИТЬ файлы, скачанные этой задачей.\nОтмена окна = не останавливать.",
    cancel_keep_prompt: "Остановить загрузку и сохранить уже скачанные файлы?",
    btn_cancel_del: "Стоп + удалить",
    btn_delete_job_files: "Удалить файлы",
    btn_delete_archive: "Удалить архив",
    btn_delete_file: "Удалить файл",
    opt_dl_browser_video: "Скачать файл (напрямую / ZIP для плейлиста)",
    zip_part_lbl: "Часть",
    tip_playlists: "Пересборка обновляет самый старый свободный слот (1..3). --init обновляет все 3. --dry-run — только проверка без записи. Локальный режим — без скачиваний. Обновить LB Weekly — принудительная сборка только LB Weekly Exploration и Jams.",
    tip_nc_scan: "Запускает Nextcloud occ files:scan для выбранной папки, чтобы новые треки сразу появились в Nextcloud.",
    tip_warmup: "Отправляет историю прослушиваний в ListenBrainz в отдельном фоновом потоке, не блокируя загрузки и плейлисты.",
    tip_yadal_auth: "Официальная PKCE OAuth авторизация TIDAL. Токены шифруются для каждого пользователя и расшифровываются только в RAM (/dev/shm).",
    tip_yamdl_auth: "Официальный Yandex OAuth Device Flow. Внимание: yamdl CLI принимает --token через аргумент CLI (/proc), если не включён плагин yamdl_native.",
    tip_yamdl_proxy: "Опциональный прокси для поиска, скачивания и импорта избранного Яндекс.Музыки. Форматы: http://host:port, https://host:port, socks5://user:pass@host:port, socks5h://host:port. Хранится зашифрованным.",
    tip_gamdl_auth: "Прямая авторизация обрабатывает пароль и 2FA только в RAM. Для максимальной изоляции используйте локальный импорт apple-auth.json ниже.",
    lossy_prompt_title: "Lossless не найден. Скачать lossy в максимальном доступном качестве?",
    btn_dl_lossy: "Скачать lossy (макс.)",
    btn_cancel_remove: "Отмена (удалить задачу)",
    lossy_requeued: "Задача возвращена в очередь (макс. доступное качество lossy).",
    lossy_cancel_confirm: "Отменить и удалить задачу из списка?",
    policy_modal_title: "⚠ Плейлист Яндекс.Музыки",
    policy_modal_desc: "Не все треки в плейлисте Яндекс.Музыки могут быть доступны в lossless (FLAC). Что делать, если попадётся трек не в lossless?",
    btn_policy_skip: "Пропустить треки без lossless",
    btn_policy_lossy: "Скачать в макс. доступном качестве (lossless или lossy)",
    btn_sync_weekly: "Обновить LB Weekly",
    lbl_weekly_dl: "Скачивать недостающие для Weekly:",
    sec_admin_pl_schedule: "Расписание автосборки плейлистов",
    lbl_sched_en: "Автосборка активна:",
    lbl_sched_days: "Период сборки (дней, 1–30):",
    lbl_sched_jitter: "Случайное окно задержки (часов, 0–48):",
    btn_save_sched: "Сохранить расписание",
    sched_saved: "Расписание автосборки плейлистов сохранено.",
    sched_every_d: "Автосборка: раз в",
    sched_days_unit: "дн.",
    sched_jitter_unit: "ч разброс",
    sched_disabled: "Автосборка: отключена админом",
    sched_next: "Следующая",
    sched_last: "Последняя",
    sched_never: "никогда",
    lbl_prio_1: "1-й приоритет:",
    lbl_prio_2: "2-й приоритет:",
    lbl_prio_3: "3-й приоритет:",
    opt_prio_none: "— Отключен —",
    lbl_apple_search_hint: "Поиск по Apple Music (лучше точные названия):",
    tip_apple_search: "Заполните любое 1, 2 или все 3 поля. Для наиболее точного результата в каталоге Apple Music указывайте точные названия.",
    lbl_search_artist: "Исполнитель:",
    lbl_search_album: "Альбом:",
    lbl_search_title: "Название песни:",
    ph_search_artist: "Точное имя исполнителя (опционально)",
    ph_search_album: "Точное название альбома (опционально)",
    ph_search_title: "Точное название песни (опционально)",
    search_apple_short: "Введите минимум 2 символа в поле «Исполнитель», «Альбом» или «Название песни».",
    tip_prio: "Порядок использования загрузчиков при автосборке плейлистов. Выберите «Отключен», чтобы полностью исключить сервис из автоматических загрузок.",
    yamdl_lossy_lbl: "Качать в lossy, если нет lossless:",
    opt_yamdl_lossy_auto: "Автоматически (по умолчанию)",
    opt_yamdl_lossy_yes: "Да",
    opt_yamdl_lossy_no: "Нет (только lossless)",
    btn_save_yamdl_policy: "Сохранить",
    yamdl_lossy_saved: "Политика lossy для Яндекса сохранена:",
    tip_yamdl_lossy: "• Автоматически (по умолчанию):\nПри автосборке по таймеру качает лучшее доступное качество без вопросов. При ручной загрузке в UI спрашивает 1 раз при отсутствии lossless.\n\n• Да:\nНикогда не спрашивает; всегда докачивает макс. доступный lossy (и по таймеру, и вручную).\n\n• Нет:\nНикогда не спрашивает; строго пропускает треки без lossless.",
    sec_admin_zip_limits: "Серверные квоты и лимиты ZIP",
    lbl_az_part: "Макс. размер части ZIP (МБ):",
    lbl_az_job: "Макс. размер задачи (МБ, 0=без лим.):",
    lbl_az_files: "Макс. файлов в задаче (0=без лим.):",
    lbl_az_budget: "Общий бюджет ZIP на сервере (МБ, 0=без лим.):",
    lbl_az_free: "Мин. резерв свободного места (МБ):",
    btn_save_zip_limits: "Сохранить лимиты ZIP",
    sec_admin_ytdlp: "yt-dlp: обновления и глобальные лимиты",
    btn_ytdlp_update: "Проверить и обновить yt-dlp",
    lbl_ytl_video: "Макс. размер видео (МБ, 0=без лим.):",
    lbl_ytl_audio: "Макс. размер аудио (МБ, 0=без лим.):",
    lbl_ytl_pl: "Макс. треков в плейлисте (1–500):",
    btn_save_ytl: "Сохранить лимиты yt-dlp",
    ytl_limits_saved: "Глобальные лимиты yt-dlp сохранены.",
    ytl_upd_triggered: "Запрос обновления отправлен в systemd.path (статус скоро обновится)...",
    ytl_upd_pending: "Проверка обновления уже ожидает выполнения.",
    tip_admin_ytdlp: "Обновления yt-dlp выполняются от root через недельный systemd timer или триггер systemd.path (www-data не имеет прав на запись бинарника), со сверкой SHA2-256SUMS + закреплённого GPG-ключа и тестом --version от nobody.\n\nГлобальные лимиты защищают VPS с малым RAM/диском через --max-filesize и watchdog.",
    lbl_prio_4: "4-й приоритет:",
    lbl_prio_5: "5-й приоритет:",
    providers_none_installed: "Сейчас не установлен ни один опциональный модуль загрузчика. Запустите install.sh --update от root для выбора нужных модулей.",
    deezer_auth_desc: "Использует cookie ARL, зашифрованный для каждого пользователя (передаётся только через временный config.toml в /dev/shm).",
    tip_deezer_auth: "Публичный поиск по Deezer работает без входа. Для скачивания треков нужен ARL cookie, который шифруется ключом HKDF-SHA256. Рекомендуется отдельный аккаунт.",
    btn_how_get_arl: "Как получить ARL",
    deezer_lbl_arl: "Cookie ARL Deezer:",
    deezer_ph_arl: "Вставьте значение ARL (192 hex-символа)",
    btn_deezer_save: "Сохранить и проверить",
    btn_deezer_clear: "Очистить ARL",
    deezer_lossy_lbl: "Качать lossy, если нет FLAC:",
    opt_deezer_lossy_yes: "Да (откат на MP3 320/128)",
    deezer_verifying: "Проверка Deezer ARL...",
    deezer_arl_cleared: "Deezer ARL удалён.",
    ytdlp_auth_desc: "Публичные треки и видео работают без входа. Опциональные cookies.txt автоматически делятся по доменам и дополняются без перезаписи других сервисов.",
    tip_ytdlp_auth: "YouTube Music / SoundCloud / Bandcamp для публичных релизов работают без логина. При загрузке cookies.txt сервер раскладывает куки в отдельные шифрованные файлы (bandcamp, soundcloud, youtube) и дополняет ключи без затирания других сервисов.",
    btn_how_get_cookies: "Как получить cookies.txt",
    ytdlp_lbl_cookie_svc: "Сервис cookies:",
    opt_cookie_auto: "Авто (дополнить по доменам)",
    ytdlp_lbl_cookies_file: "Загрузить cookies.txt:",
    btn_ytdlp_upload_cookies: "Загрузить",
    ytdlp_proxy_title: "Опционально: HTTP / SOCKS5 прокси для yt-dlp",
    tip_ytdlp_proxy: "Опциональный прокси для скачивания и поиска через yt-dlp (YouTube / YouTube Music / SoundCloud / Bandcamp). Полезен, если YouTube блокирует IP вашего VPS. Форматы: http://host:port, https://host:port, socks5://user:pass@host:port, socks5h://host:port. Хранится зашифрованным для каждого пользователя.",
    ytdlp_pick_cookies: "Сначала выберите файл cookies.txt.",
    ytdlp_cookies_cleared: "Cookies очищены.",
    lbl_ytdlp_source: "Музыкальный сервис:",
    lbl_media_mode: "Режим загрузки:",
    opt_media_audio: "Только аудио",
    opt_media_video_sep: "Видео: без склейки (отдельные потоки)",
    opt_media_video_remux: "Видео: склейка в один файл (без перекодирования)",
    opt_direct_separate_video: "Скачать раздельно (видео + аудио)",
    opt_direct_single_video: "Скачать видеофайлом напрямую",
    lbl_video_container: "Контейнер:",
    zip_limits_saved: "Серверные лимиты ZIP сохранены.",
    zip_usage_lbl: "Сейчас занято ZIP-архивами:",
    yamdl_probe_missing: "⚠ не найден ffprobe (строгая проверка потока недоступна)",
    yamdl_tag_missing: "⚠ не найден ffmpeg (файлы сохраняются без тегов)",
    logout_incomplete_warn: "Не удалось подтвердить выход на сервере: токен из браузера удалён, но серверная сессия может действовать до истечения срока.",
    sso_disable_confirm: "Отключить доступ SSO для пользователя «{user}»?\n\nЧто произойдёт:\n• Вход в веб-панель будет сразу заблокирован (auth_version увеличится, активные сессии, pairing-токены и ZIP-grants будут отозваны).\n• Задачи в очереди (плейлисты, weekly, загрузки, прогрев LB) будут отменены, фоновые запуски приостановятся.\n• Музыкальные файлы, настройки папок и зашифрованные авторизации загрузчиков (TIDAL/Яндекс/Apple) НЕ удаляются и сохранятся при повторном включении SSO.",
    sso_disable_summary: "SSO отключён для «{user}»: отменено задач в очереди — {total}, отозвано pairing-токенов — {pair}. Файлы и авторизации загрузчиков сохранены.",
    sec_admin_dedup: "Экономия места и чужие библиотеки",
    lbl_dedup_cross: "Использовать локальные файлы чужих библиотек при подготовке плейлиста по рекомендации?",
    lbl_dedup_links: "Экономить место (общие ссылки вместо копирования)?",
    lbl_dedup_mode: "Режим ссылки:",
    opt_dedup_hardlink: "hardlink (общий inode, любая POSIX ФС)",
    opt_dedup_reflink: "reflink (CoW-клон, Btrfs/XFS reflink)",
    btn_save_dedup: "Сохранить настройки экономии",
    btn_probe_fs: "Проверить ФС заново",
    dedup_saved: "Настройки экономии места сохранены.",
    dedup_fs_ok: "ФС поддерживает reflink (FICLONE).",
    dedup_fs_no: "reflink недоступен: ФС не поддерживает FICLONE.",
    dedup_cross_dev_note: "Библиотеки на разных разделах — между дисками будет использоваться copy.",
    dedup_copy_note: "Режим: copy (подходящие треки из чужих библиотек копируются независимо).",
    sec_admin_proxy_policy: "Политика прокси загрузчиков",
    lbl_allow_priv_proxy: "Разрешить локальные/приватные прокси (риск SSRF):",
    btn_save_proxy_policy: "Сохранить политику прокси",
    proxy_policy_saved: "Политика прокси сохранена.",
    tip_admin_proxy_policy: "По умолчанию приватные, loopback (127.0.0.1/localhost) и link-local (169.254.x.x) адреса прокси запрещены для защиты от SSRF.\nВключайте только если доверенным пользователям нужен локальный/LAN прокси (например 127.0.0.1:1080).",
    lbl_adm_nd_id: "Navidrome ID:",
    ph_adm_nd_id: "Внешний ID пользователя Navidrome",
    btn_adm_bind_nd: "Привязать ID",
    adm_nd_id_bound: "Navidrome ID привязан к пользователю:",
    adm_nd_id_missing: "Сначала введите внешний ID пользователя Navidrome.",
    confirm_deactivate_svc: "Остановить рекомендации для вашего аккаунта? Музыкальные файлы НЕ будут удалены.",
    confirm_setup_storage: "Подтвердить создание и настройку папок DailyDiscovery, Various, Various Albums (1775)?",
    lbl_prio_6: "6-й приоритет:",
    btn_submit: "Отправить",
    ph_yadal_redirect: "Вставьте URL перенаправления (https://tidal.com/android/login/auth?code=...)",
    btn_send: "Отправить",
    ph_gamdl_pty: "Введите Apple ID / Пароль / код 2FA по запросу",
    qobuz_auth_desc: "Использует Qobuz user_id + user_auth_token, зашифрованные для каждого пользователя (через временный config.toml в /dev/shm).",
    tip_qobuz_auth: "В DevTools на play.qobuz.com (Сеть → Fetch/XHR → Заголовки запроса) скопируйте X-App-Id в поле Qobuz ID и X-User-Auth-Token в поле user_auth_token. (Также подходит user.id из ответа user/login.) Шифруется ключом HKDF-SHA256. Рекомендуется отдельный аккаунт.",
    btn_how_get_qobuz: "Как получить токен",
    qobuz_lbl_uid: "Qobuz ID (X-App-Id / user.id):",
    qobuz_ph_uid: "X-App-Id или user.id из DevTools",
    qobuz_lbl_token: "user_auth_token:",
    qobuz_ph_token: "Значение заголовка X-User-Auth-Token",
    qobuz_opt_app_title: "Опционально: свой app_id / secrets",
    qobuz_ph_appid: "Опциональный числовой app_id",
    qobuz_ph_secrets: "Опциональные secrets через запятую",
    btn_qobuz_clear: "Очистить вход",
    qobuz_lbl_quality: "Макс. качество звука:",
    opt_qobuz_q4: "Hi-Res FLAC (24-bit / до 192 кГц)",
    opt_qobuz_q3: "Hi-Res FLAC (24-bit / до 96 кГц)",
    opt_qobuz_q2: "CD Lossless FLAC (16-bit / 44.1 кГц)",
    opt_qobuz_q1: "MP3 320 kbps",
    tip_qobuz_lossy: "Максимальное качество действует и для ручной загрузки, и для автосборки плейлистов. Откат от Hi-Res до CD Lossless (16/44.1) происходит автоматически без вопросов.\n\n• Автоматически (по умолчанию): автосборка качает лучшее доступное без вопросов; ручная загрузка спрашивает перед сохранением lossy (MP3 320).\n• Да: никогда не спрашивает, разрешает откат на MP3 320.\n• Нет: строго пропускает треки без lossless.",
    qobuz_verifying: "Проверка данных Qobuz...",
    qobuz_auth_cleared: "Данные Qobuz удалены.",
    qobuz_settings_saved: "Настройки качества и политики Qobuz сохранены.",
    lbl_adm_force_st: "Применить/обновить права 1775 на папки:",
    tip_adm_force_st: "Оставьте выключенным при изменении только квоты, SSO или лимитов. Включайте только когда нужно заново выставить права 1775 (требует наличия music_root пользователя в systemd ReadWritePaths).",
    btn_copy_code: "Копировать код",
    msg_err_generic: "Ошибка",
    msg_yadal_auth_ok: "✔ Авторизация TIDAL прошла успешно!",
    msg_yamdl_auth_ok: "✔ Токен Яндекс.Музыки сохранён!",
    msg_gamdl_session_ok: "✔ Сессия OK",
    msg_search_failed: "Ошибка поиска",
    msg_verif_failed: "Проверка не пройдена",
    msg_import_failed: "Ошибка импорта",
    msg_local_admin_saved: "Локальный администратор обновлён",
    msg_nd_db_libs: "Библиотеки в Navidrome DB: ",
    msg_debug_on: "Отладка: ВКЛ",
    msg_debug_off: "Отладка: ВЫКЛ",
    msg_queue_lbl: "Очередь:",
    msg_ui_error: "Ошибка интерфейса: ",
    ytl_st_binary: "Бинарник",
    ytl_st_installed: "установлен",
    ytl_st_not_installed: "не установлен",
    ytl_st_latest: "последняя",
    ytl_st_status: "Статус",
    ytl_st_pending: "[ожидает]",
    ytl_st_checked: "Проверено",
    ytl_st_gpg_ok: "GPG ✔",
    ytl_st_gpg_lbl: "GPG",
    ytl_st_not_verified: "не проверен",
    tip_dedup_settings: "• ВЫКЛ (по умолчанию): строгая изоляция (user_id + music_root).\n• ВКЛ + ссылки ВЫКЛ → copy: ищет трек в чужих библиотеках и делает независимую копию.\n• ВКЛ + hardlink: 0 доп. места на одной ФС; удаление/перенос одной ссылки не трогает оригинал, но правка тегов «на месте» затронет оба файла.\n• ВКЛ + reflink: 0 доп. места через CoW (Btrfs / XFS с reflink=1 / bcachefs). Безопасен для Nextcloud и изолирует любые правки. Автоматически блокируется на неподходящих ФС."
  }
};

let currentLang = "en";
let currentTheme = "retro";
let appMode = "full";
let appVersion = "";
let hasExplicitLang = false;
let hasExplicitThemeInSession = false;
let nextcloudEnabled = false;
let lastRunning = false;
let lastTask = "idle";
let lastStartedAt = null;
let lastQueueLen = 0;
let lastTruncatedScan = false;
const DISMISSED_JOBS_KEY = "dd_dismissed_jobs";
const dismissedJobIds = (() => {
  try {
    const arr = JSON.parse(localStorage.getItem(DISMISSED_JOBS_KEY) || "[]");
    return new Set(Array.isArray(arr) ? arr.slice(-200) : []);
  } catch (e) {
    return new Set();
  }
})();
function dismissJobUi(jobId) {
  dismissedJobIds.add(jobId);
  try {
    const arr = Array.from(dismissedJobIds).slice(-200);
    localStorage.setItem(DISMISSED_JOBS_KEY, JSON.stringify(arr));
  } catch (e) {}
  renderAllJobsViews();
}
let cachedAllJobs = [];
let zTop = 105;
let lastLogText = null;
let isAuthed = false;
let isAdmin = false;
let debugMode = false;
let yadalPoll = null;
let yamdlPoll = null;
let gamdlPoll = null;
let gamdlApiPoll = null;
let savedStorageState = {};
let yamdlLossyPolicy = "auto";
let installedProviders = ["yadal", "yamdl", "gamdl"];
const PROVIDER_LABELS = {
  yadal: "TIDAL (yadal)",
  yamdl: "Yandex Music (yamdl)",
  gamdl: "Apple Music (gamdl)",
  deezer: "Deezer (streamrip)",
  qobuz: "Qobuz (streamrip)",
  ytdlp: "yt-dlp (YT Music / SoundCloud / Bandcamp)",
};
let lastPlaylistParams = null;
let lastPlaylistSchedule = null;
const browserTz = Intl.DateTimeFormat().resolvedOptions().timeZone || "local";

(function sanitizeLocationUrl() {
  try {
    if (window.location.search && /(?:username|password|token|lb_token|secret)=/i.test(window.location.search)) {
      window.history.replaceState({}, document.title, window.location.pathname + window.location.hash);
    }
  } catch (e) {}
})();

let cachedCsrfToken = "";

// Do NOT touch localStorage["token"] — Navidrome shares this origin and stores its JWT there.

function getCookie(name) {
  const parts = String(document.cookie || "").split(";");
  for (let i = 0; i < parts.length; i++) {
    const kv = parts[i].trim();
    const idx = kv.indexOf("=");
    if (idx > 0 && kv.slice(0, idx) === name) {
      return decodeURIComponent(kv.slice(idx + 1));
    }
  }
  return "";
}

function getCsrfToken() {
  return getCookie("dd_csrf") || cachedCsrfToken || "";
}

function apiFetch(url, opts = {}) {
  const headers = Object.assign({}, opts.headers || {});
  const method = String(opts.method || "GET").toUpperCase();
  if (["POST", "PUT", "PATCH", "DELETE"].includes(method)) {
    const csrf = getCsrfToken();
    if (csrf) headers["X-CSRF-Token"] = csrf;
  }
  return fetch(url, Object.assign({}, opts, { headers, credentials: "same-origin" }));
}

function handleUnauthorized(res) {
  if (res && res.status === 401) {
    isAuthed = false;
    showLogin(true);
    return true;
  }
  return false;
}

function isSafeHttpUrl(rawUrl) {
  try {
    const u = new URL(String(rawUrl || ""), window.location.origin);
    return u.protocol === "https:" || u.protocol === "http:";
  } catch (e) {
    return false;
  }
}

function showToast(message, kind = "info", timeoutMs = 0) {
  const text = String(message || "").trim();
  if (!text) return;
  const box = document.getElementById("dd-toast-container");
  if (!box) return;
  const effKind = ["ok", "info", "warn", "err"].includes(kind) ? kind : "info";
  const defaultMs = effKind === "err" ? 8000 : (effKind === "warn" ? 6500 : 4200);
  const ttl = timeoutMs > 0 ? timeoutMs : defaultMs;

  while (box.children.length >= 4) {
    box.firstElementChild?.remove();
  }

  const toast = document.createElement("div");
  toast.className = `dd-toast t-${effKind}`;

  const body = document.createElement("div");
  body.className = "dd-toast-body";
  const icon = effKind === "ok" ? "✔ " : (effKind === "err" ? "✖ " : (effKind === "warn" ? "⚠ " : "ℹ "));
  body.textContent = icon + text;

  const closeBtn = document.createElement("button");
  closeBtn.type = "button";
  closeBtn.className = "dd-toast-close";
  closeBtn.setAttribute("aria-label", "Close");
  closeBtn.textContent = "✕";

  toast.appendChild(body);
  toast.appendChild(closeBtn);
  box.appendChild(toast);

  let timer = null;
  const dismiss = () => {
    if (timer) { clearTimeout(timer); timer = null; }
    toast.remove();
  };
  const arm = () => {
    if (timer) clearTimeout(timer);
    timer = setTimeout(dismiss, ttl);
  };
  closeBtn.addEventListener("click", dismiss);
  toast.addEventListener("mouseenter", () => { if (timer) { clearTimeout(timer); timer = null; } });
  toast.addEventListener("mouseleave", arm);
  arm();
}

function formatApiError(detail, fallback = "") {
  if (typeof detail === "string" && detail.trim()) return detail;
  if (Array.isArray(detail)) {
    const parts = detail.map((item) => {
      if (typeof item === "string") return item;
      if (item && typeof item === "object") {
        const msg = item.msg || item.detail || "";
        const loc = Array.isArray(item.loc) ? item.loc.filter((x) => x !== "body").join(".") : "";
        return loc ? `${loc}: ${msg}` : String(msg || "");
      }
      return "";
    }).filter(Boolean);
    if (parts.length) return parts.join("; ");
  }
  if (detail && typeof detail === "object") {
    if (typeof detail.msg === "string" && detail.msg.trim()) return detail.msg;
    if (typeof detail.error === "string" && detail.error.trim()) return detail.error;
    try { return JSON.stringify(detail); } catch (_) {}
  }
  return fallback || t("msg_err_generic");
}

function showLogin(show) {
  document.body.classList.toggle("authed", !show);
  document.getElementById("login-overlay").style.display = show ? "flex" : "none";
  if (!show && currentTheme === "retro") {
    restoreWindowPositions();
  }
}

function t(key) {
  return (I18N[currentLang] && I18N[currentLang][key]) || I18N.en[key] || key;
}

function detectLanguage() {
  let saved = "";
  try {
    saved = localStorage.getItem("dd_lang") || "";
  } catch (e) {}
  if (saved && SUPPORTED_LANGS.includes(saved)) {
    hasExplicitLang = true;
    return saved;
  }
  const nav = (navigator.language || "en").toLowerCase().split("-")[0];
  return SUPPORTED_LANGS.includes(nav) ? nav : "en";
}

function applyAppModeVisibility() {
  const standalone = appMode === "downloaders_only";
  document.body.classList.toggle("mode-standalone", standalone);
  document.body.classList.toggle("mode-full", !standalone);
  const modeBadge = document.getElementById("app-mode-badge");
  if (modeBadge) {
    modeBadge.style.display = standalone ? "" : "none";
    modeBadge.textContent = standalone ? t("mode_standalone") : "";
  }
  const sub = document.getElementById("banner-subtitle");
  if (sub) {
    sub.textContent = standalone ? t("banner_sub_standalone") : t("banner_sub_full");
  }
  const loginHint = document.getElementById("login-hint-text");
  if (loginHint) {
    loginHint.textContent = standalone ? t("login_hint_local") : t("login_hint_sso");
  }
  const verEl = document.getElementById("app-version-label");
  if (verEl) verEl.textContent = appVersion || "";
  const mVerEl = document.getElementById("m-app-version");
  if (mVerEl) mVerEl.textContent = appVersion || "";
  syncMobileDrawerLinks();
}

function toggleMobileDrawer(open) {
  const drawer = document.getElementById("mobile-drawer");
  const backdrop = document.getElementById("mobile-drawer-backdrop");
  if (!drawer || !backdrop) return;
  const shouldOpen = Boolean(open);
  if (shouldOpen) syncMobileDrawerLinks();
  drawer.classList.toggle("open", shouldOpen);
  backdrop.classList.toggle("open", shouldOpen);
  drawer.setAttribute("aria-hidden", shouldOpen ? "false" : "true");
  document.body.classList.toggle("drawer-open", shouldOpen);
}

function syncMobileDrawerLinks() {
  const nav = document.getElementById("mobile-drawer-links");
  if (!nav) return;
  nav.replaceChildren();
  document.querySelectorAll(".desktop-icons .desktop-icon").forEach((srcEl) => {
    if (window.getComputedStyle(srcEl).display === "none") return;
    if (srcEl.tagName === "BUTTON") {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "mobile-drawer-link";
      btn.style.cssText = "background:transparent;border:none;width:100%;text-align:left;cursor:pointer;font:inherit;";
      const svg = srcEl.querySelector("svg");
      if (svg) btn.appendChild(svg.cloneNode(true));
      const sp = document.createElement("span");
      sp.textContent = srcEl.querySelector("span")?.textContent || "";
      btn.appendChild(sp);
      btn.addEventListener("click", () => {
        toggleMobileDrawer(false);
        if (srcEl.getAttribute("data-action") === "open-docs") openDocsModal();
      });
      nav.appendChild(btn);
      return;
    }
    const href = srcEl.getAttribute("href") || "";
    if (!href || href === "#" || !isSafeHttpUrl(href)) return;
    const a = document.createElement("a");
    a.className = "mobile-drawer-link";
    a.href = href;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    const svg = srcEl.querySelector("svg");
    if (svg) a.appendChild(svg.cloneNode(true));
    const sp = document.createElement("span");
    sp.textContent = srcEl.querySelector("span")?.textContent || href;
    a.appendChild(sp);
    a.addEventListener("click", () => toggleMobileDrawer(false));
    nav.appendChild(a);
  });
}

let uiConfirmResolver = null;

function openUiConfirm(message, opts = {}) {
  const modal = document.getElementById("dd-confirm-modal");
  const back = document.getElementById("dd-confirm-backdrop");
  const msgEl = document.getElementById("dd-confirm-msg");
  const yesBtn = document.getElementById("dd-confirm-yes-btn");
  if (!modal || !back || !msgEl || !yesBtn) {
    return Promise.resolve(window.confirm(String(message || "")));
  }
  if (uiConfirmResolver) {
    uiConfirmResolver(false);
    uiConfirmResolver = null;
  }
  hideHelpPopover();
  msgEl.textContent = String(message || "");
  yesBtn.textContent = opts.confirmLabel || t("btn_confirm_ok");
  yesBtn.className = opts.danger === false ? "btn-retro btn-primary" : "btn-retro btn-danger";
  modal.classList.add("open");
  back.classList.add("open");
  modal.setAttribute("aria-hidden", "false");
  back.setAttribute("aria-hidden", "false");
  setTimeout(() => yesBtn.focus(), 10);
  return new Promise((resolve) => {
    uiConfirmResolver = resolve;
  });
}

function closeUiConfirm(result) {
  const modal = document.getElementById("dd-confirm-modal");
  const back = document.getElementById("dd-confirm-backdrop");
  if (modal) { modal.classList.remove("open"); modal.setAttribute("aria-hidden", "true"); }
  if (back) { back.classList.remove("open"); back.setAttribute("aria-hidden", "true"); }
  if (uiConfirmResolver) {
    const fn = uiConfirmResolver;
    uiConfirmResolver = null;
    fn(Boolean(result));
  }
}

document.addEventListener("keydown", (e) => {
  const cm = document.getElementById("dd-confirm-modal");
  if (cm && cm.classList.contains("open")) {
    if (e.key === "Enter") {
      e.preventDefault();
      closeUiConfirm(true);
      return;
    }
    if (e.key === "Escape") {
      e.preventDefault();
      closeUiConfirm(false);
      return;
    }
  }
  if (e.key === "Escape") {
    hideHelpPopover();
    closeLosslessPolicyModal();
    closeDocsModal();
    toggleMobileDrawer(false);
  }
});

async function setTheme(theme, persist = true) {
  const th = SUPPORTED_THEMES.includes(theme) ? theme : "retro";
  if (persist) {
    hasExplicitThemeInSession = true;
  }
  currentTheme = th;
  SUPPORTED_THEMES.forEach((name) => document.body.classList.remove("theme-" + name));
  document.body.classList.add("theme-" + th);
  if (typeof toggleMobileDrawer === "function") toggleMobileDrawer(false);

  if (th !== "retro") {
    WINDOW_IDS.forEach((id) => {
      const el = document.getElementById(id);
      if (!el) return;
      el.style.left = "";
      el.style.top = "";
      el.style.zIndex = "";
      el.style.display = "";
    });
  } else {
    restoreWindowPositions();
  }

  document.getElementById("theme-select").value = th;
  const mTh = document.getElementById("m-theme-select"); if (mTh) mTh.value = th;
  if (persist) {
    try {
      localStorage.setItem("dd_theme", th);
    } catch (e) {}
  }
  if (persist && isAuthed) {
    try {
      const fd = new FormData();
      fd.append("theme", th);
      await apiFetch("./api/settings/theme", { method: "POST", body: fd });
    } catch (e) {}
  }
}

function switchTab(id, btn) {
  document.querySelectorAll(".tab-pane").forEach((p) => p.classList.remove("active"));
  document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
  document.getElementById(id).classList.add("active");
  if (btn) {
    btn.classList.add("active");
  }
}

function formatDuration(sec) {
  const s = Math.max(0, Math.floor(sec));
  return String(Math.floor(s / 60)).padStart(2, "0") + ":" + String(s % 60).padStart(2, "0");
}

function convertLogUtcToLocal(text) {
  return text.replace(/\[(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}:\d{2}) UTC\]/g, (_, d, tm) => {
    const dt = new Date(d + "T" + tm + "Z");
    if (Number.isNaN(dt.getTime())) {
      return `[${d} ${tm} UTC]`;
    }
    const p = (n) => String(n).padStart(2, "0");
    return `[${dt.getFullYear()}-${p(dt.getMonth() + 1)}-${p(dt.getDate())} ${p(dt.getHours())}:${p(dt.getMinutes())}:${p(dt.getSeconds())}]`;
  });
}

function updateLiveStatus() {
  const el = document.getElementById("status-text");
  if (!el) return;
  const parts = [];
  if (lastRunning) {
    const elapsed = lastStartedAt ? (Date.now() / 1000 - lastStartedAt) : 0;
    parts.push(t("status_running") + lastTask + " (" + formatDuration(elapsed) + ")");
  }
  if (lastQueueLen > 0) {
    parts.push(t("msg_queue_lbl") + " " + lastQueueLen);
  }
  el.textContent = parts.length ? parts.join(" • ") : t("status_ready");
}

function updateLogStatusBar() {
  const el = document.getElementById("log-status");
  if (!el) return;
  let msg = t("log_select_hint") + " • " + browserTz;
  if (lastTruncatedScan) {
    msg += " • ⚠ " + t("log_truncated_hint");
  }
  el.textContent = msg;
}

function applyTranslations() {
  document.documentElement.lang = currentLang;
  document.querySelectorAll("[data-i18n]").forEach((el) => {
    el.textContent = t(el.getAttribute("data-i18n"));
  });
  document.querySelectorAll("[data-i18n-placeholder]").forEach((el) => {
    el.placeholder = t(el.getAttribute("data-i18n-placeholder"));
  });
  document.querySelectorAll("[data-i18n-title]").forEach((el) => {
    el.title = t(el.getAttribute("data-i18n-title"));
  });
  applyAppModeVisibility();
  updateLiveStatus();
  updateLogStatusBar();
  if (typeof updateAutoRefreshLabel === "function") updateAutoRefreshLabel();
  if (lastPlaylistParams) renderUserPlaylistParams(lastPlaylistParams, true);
  if (lastPlaylistSchedule) renderPlaylistSchedule(lastPlaylistSchedule, true);
  if (cachedAdminJobs.length) { syncAdminJobFilterOptions(cachedAdminJobs); renderAdminJobsTable(); }
  renderAllJobsViews();
}

async function setLanguage(lang, persist = true) {
  currentLang = SUPPORTED_LANGS.includes(lang) ? lang : "en";
  if (persist) {
    hasExplicitLang = true;
    try {
      localStorage.setItem("dd_lang", currentLang);
    } catch (e) {}
  }
  document.getElementById("lang-select").value = currentLang; { const _ml = document.getElementById("m-lang-select"); if (_ml) _ml.value = currentLang; }
  applyTranslations();
  if (persist && isAuthed) {
    try {
      const fd = new FormData();
      fd.append("lang", currentLang);
      await apiFetch("./api/settings/lang", { method: "POST", body: fd });
    } catch (e) {}
  }
  if (isAuthed) {
    loadConfig({ preserveForms: true });
    refreshLogs(true);
  }
}

function focusWindow(id) {
  if (currentTheme !== "retro") return;
  const el = document.getElementById(id);
  if (el) {
    el.style.zIndex = ++zTop;
  }
}

function minimizeWindow(id) {
  if (currentTheme !== "retro") return;
  const el = document.getElementById(id);
  const tb = document.getElementById("tb-" + id);
  if (el) el.style.display = "none";
  if (tb) tb.classList.remove("active");
}

function toggleWindow(id) {
  if (currentTheme !== "retro") return;
  const el = document.getElementById(id);
  const tb = document.getElementById("tb-" + id);
  if (!el || !tb) return;
  if (el.style.display === "none") {
    el.style.display = "block";
    tb.classList.add("active");
    focusWindow(id);
  } else {
    minimizeWindow(id);
  }
}

async function logoutUser() {
  let serverOk = false;
  let errDetail = "";
  try {
    const res = await apiFetch("./api/auth/logout", { method: "POST" });
    serverOk = Boolean(res && res.ok);
    if (!serverOk && res) {
      const d = await res.json().catch(() => ({}));
      errDetail = d.detail || `HTTP ${res.status}`;
    }
  } catch (e) {
    errDetail = String(e && e.message ? e.message : e);
  }
  cachedCsrfToken = "";
  // Do NOT remove localStorage["token"] — it belongs to Navidrome on the shared origin.
  if (!serverOk) {
    showToast(t("logout_incomplete_warn") + (errDetail ? ` (${errDetail})` : ""), "warn", 9000);
  }
  clearInterval(yadalPoll);
  clearInterval(yamdlPoll);
  clearInterval(gamdlPoll);
  clearInterval(gamdlApiPoll);
  isAuthed = false;
  isAdmin = false;
  cachedAllJobs = [];
  cachedAdminJobs = [];
  adminUsersByName = {};
  lastPlaylistParams = null;
  lastPlaylistSchedule = null;
  savedStorageState = {};
  lastDedupProbe = null;
  dismissedJobIds.clear();
  try { localStorage.removeItem(DISMISSED_JOBS_KEY); } catch (_) {}
  lastLogText = null;
  document.getElementById("logs").textContent = "";
  const _lbS = document.getElementById("lb-token-status"); if (_lbS) { _lbS.removeAttribute("data-verified"); _lbS.textContent = ""; }
  [
    "prof-lb-user", "prof-lb-token", "warmup-text",
    "deezer-arl-input", "qobuz-uid-input", "qobuz-token-input", "qobuz-appid-input", "qobuz-secrets-input",
    "ytdlp-proxy-input", "yamdl-proxy-input", "yadal-redirect-input",
    "gamdl-email", "gamdl-password", "gamdl-2fa-code", "reauth-user", "reauth-pass",
    "adm-u", "adm-nd-id", "adm-mr", "adm-dd", "adm-vd", "adm-vad",
    "st-music", "st-disc", "st-var", "st-varalb", "glob-nc-cmd", "glob-nc-profiles",
    "tidal-url", "dl-folder", "search-query", "search-artist", "search-album", "search-title",
  ].forEach((id) => { const el = document.getElementById(id); if (el) el.value = ""; });
  [
    "search-results-body", "admin-users-wrap", "admin-jobs-all-body", "yadal-pty-out",
    "yamdl-auth-box", "gamdl-api-status", "gamdl-import-status", "deezer-auth-status",
    "qobuz-auth-status", "ytdlp-cookies-summary", "ytdlp-cookies-msg",
    "ytdlp-proxy-status", "yamdl-proxy-status", "diag-out", "gamdl-pair-cmd",
  ].forEach((id) => { const el = document.getElementById(id); if (el) el.replaceChildren(); });
  ["yadal-auth-box", "gamdl-2fa-box", "gamdl-pair-cmd", "gamdl-pair-copy", "diag-out", "search-results-wrap", "storage-progress-box"].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.style.display = "none";
  });
  renderAllJobsViews();
  toggleMobileDrawer(false);
  showLogin(true);
}

async function checkAuthAndBoot() {
  try {
    const res = await apiFetch("./api/auth/me");
    if (res.status === 401 || res.status === 403) {
      isAuthed = false;
      showLogin(true);
      return;
    }
    if (res.status === 503) {
      showToast(t("nd_temp_unreachable"), "warn", 9000);
      return;
    }
    if (!res.ok) return;
    const me = await res.json();
    isAuthed = true;
    isAdmin = Boolean(me.is_admin);
    appMode = me.app_mode || "full";
    appVersion = me.app_version || appVersion;
    showLogin(false);
    const uLabel = me.username + (isAdmin ? " (Admin)" : "");
    document.getElementById("user-badge").textContent = uLabel;
    const mUb = document.getElementById("m-user-badge"); if (mUb) mUb.textContent = uLabel;
    document.getElementById("btn-tab-admin").style.display = isAdmin ? "" : "none";
    const ajBtn = document.getElementById("btn-tab-admin-jobs"); if (ajBtn) ajBtn.style.display = isAdmin ? "" : "none";
    applyAppModeVisibility();
    if (me.must_change) {
      document.querySelectorAll(".tab-btn").forEach((b) => { b.style.display = b.getAttribute("data-tab") === "tab-profile" ? "" : "none"; });
      switchTab("tab-profile", document.querySelector('.tab-btn[data-tab="tab-profile"]'));
      const dlW = document.getElementById("downloader-window"); if (dlW) dlW.style.display = "none";
      const lgW = document.getElementById("logs-window"); if (lgW) lgW.style.display = "none";
      document.getElementById("lp-old")?.focus();
      showToast(currentLang === "ru" ? "Требуется сменить локальный пароль перед продолжением." : "Password change required before continuing.", "warn");
      return;
    }
    const _dlW = document.getElementById("downloader-window"); if (_dlW) _dlW.style.display = "";
    const _lgW = document.getElementById("logs-window"); if (_lgW) _lgW.style.display = "";
    document.querySelectorAll(".tab-btn").forEach((b) => { if ((b.id !== "btn-tab-admin" && b.id !== "btn-tab-admin-jobs") || isAdmin) b.style.display = ""; });
    await loadConfig({ preserveForms: false });
    await pollUnifiedJobs();
    await refreshLogs(true, true);
  } catch (e) {}
}

function makeBadge(text, isOk) {
  const sp = document.createElement("span");
  sp.className = isOk ? "badge-ok" : "badge-err";
  sp.textContent = text;
  return sp;
}

function populateOccProfileSelect(selectId, profileNames, currentVal) {
  const sel = document.getElementById(selectId);
  if (!sel) return;
  sel.replaceChildren();
  const defOpt = document.createElement("option");
  defOpt.value = "";
  defOpt.textContent = t("opt_occ_global");
  sel.appendChild(defOpt);
  (profileNames || []).forEach((name) => {
    const opt = document.createElement("option");
    opt.value = name;
    opt.textContent = name;
    sel.appendChild(opt);
  });
  sel.value = (profileNames || []).includes(currentVal) ? currentVal : "";
}

function deriveNextcloudPath(localDir, savedVal) {
  if (savedVal && savedVal.trim()) {
    return savedVal.trim();
  }
  const raw = (localDir || "").trim();
  if (!raw) return "";
  const m = raw.match(/\/([^/]+\/files(?:\/.*)?)$/);
  if (m) {
    return "/" + m[1];
  }
  return "";
}

function prefillNextcloudFieldsIfChecked() {
  const ncChecked = document.getElementById("st-nc").checked;
  if (!ncChecked) return;
  [
    ["st-nc-m", "st-music", "nc_path_music"],
    ["st-nc-d", "st-disc", "nc_path_discovery"],
    ["st-nc-v", "st-var", "nc_path_various"],
    ["st-nc-va", "st-varalb", "nc_path_various_albums"],
  ].forEach(([ncId, dirId, savedKey]) => {
    const ncEl = document.getElementById(ncId);
    const dirEl = document.getElementById(dirId);
    if (ncEl && !ncEl.value.trim()) {
      ncEl.value = deriveNextcloudPath(dirEl ? dirEl.value : "", savedStorageState[savedKey] || "");
    }
  });
}

document.getElementById("st-nc").addEventListener("change", prefillNextcloudFieldsIfChecked);

function renderStorageProgress(state, ncEnabled) {
  const box = document.getElementById("storage-progress-box");
  const bar = document.getElementById("storage-progress-bar");
  const txt = document.getElementById("storage-progress-text");
  const list = document.getElementById("storage-steps-list");
  if (!box) return;

  box.style.display = "block";
  const pct = Math.max(0, Math.min(100, Number(state.percent || 0)));
  bar.style.width = pct + "%";

  if (state.status === "done") {
    txt.textContent = "✔ " + t("st_status_done");
  } else if (state.status === "error") {
    txt.textContent = "✖ " + t("st_status_err") + (state.detail || "");
  } else {
    txt.textContent = t("st_status_running") + ` (${pct}%)`;
  }

  const allSteps = ["validating", "creating_dirs", "setting_perms"];
  if (ncEnabled) {
    allSteps.push("scanning_nc");
  }
  allSteps.push("saving_db");

  const doneSet = new Set(state.completed || []);
  list.replaceChildren();
  allSteps.forEach((stepKey) => {
    const li = document.createElement("li");
    let cls = "";
    let icon = "•";
    if (state.status === "done" || doneSet.has(stepKey)) {
      cls = "done";
      icon = "✔";
    } else if (state.status === "error" && state.step === stepKey) {
      cls = "error";
      icon = "✖";
    } else if (state.step === stepKey) {
      cls = "active";
      icon = "⏳";
    }
    if (cls) {
      li.className = cls;
    }
    li.textContent = `${icon} ${t("st_step_" + stepKey)}`;
    list.appendChild(li);
  });
}

async function loadConfig(opts = {}) {
  const preserveForms = Boolean(opts.preserveForms);
  try {
    const res = await apiFetch("./api/config");
    if (handleUnauthorized(res)) return;
    if (!res.ok) {
      document.getElementById("status-summary").textContent = "API /api/config error: HTTP " + res.status;
      return;
    }
    const cfg = await res.json();
    appMode = cfg.app_mode || "full";
    appVersion = cfg.app_version || appVersion;
    const standalone = appMode === "downloaders_only";
    nextcloudEnabled = Boolean(cfg.nextcloud_enabled);
    applyAppModeVisibility();

    document.querySelectorAll(".nc-only").forEach((el) => {
      el.style.display = nextcloudEnabled ? "" : "none";
    });
    const ndLink = document.getElementById("nd-desktop-link");
    if (ndLink && !standalone) {
      let ndHref = "/";
      const p = window.location.pathname || "";
      if (p.includes("/run/updatedailydiscovery")) {
        ndHref = window.location.origin + (p.split("/run/updatedailydiscovery")[0] || "") + "/";
      } else if (cfg.navidrome_public_url && isSafeHttpUrl(cfg.navidrome_public_url)) {
        ndHref = cfg.navidrome_public_url;
      }
      ndLink.href = ndHref;
    }
    const ncLink = document.getElementById("nc-desktop-link");
    if (ncLink) {
      if (nextcloudEnabled && cfg.nextcloud_public_url && isSafeHttpUrl(cfg.nextcloud_public_url)) {
        ncLink.href = cfg.nextcloud_public_url;
        ncLink.style.display = "";
      } else {
        ncLink.removeAttribute("href");
        ncLink.style.display = "none";
      }
    }

    const reauthBanner = document.getElementById("reauth-banner");
    if (reauthBanner) {
      reauthBanner.style.display = (!standalone && cfg.subsonic_ok === false) ? "block" : "none";
    }
    syncMobileDrawerLinks();
    if (cfg.nd_user) {
      document.getElementById("reauth-user").value = cfg.nd_user;
    }

    debugMode = Boolean(cfg.debug_logging);
    const dbgBtn = document.getElementById("btn-debug-toggle");
    if (dbgBtn) {
      dbgBtn.textContent = debugMode ? t("msg_debug_on") : t("msg_debug_off");
    }

    const prof = cfg.user_profile || {};
    const usedMb = ((prof.used_bytes || 0) / (1024 * 1024)).toFixed(1);
    const qGb = Number(prof.quota_gb ?? 5);
    const diskInfo = cfg.disk ? ` | ${t("free_in_music_lbl")}: ${cfg.disk.free_gb} GB / ${cfg.disk.total_gb} GB` : "";
    if (qGb <= 0) {
      const diskPct = cfg.disk && cfg.disk.total_gb > 0
        ? Math.round(((cfg.disk.total_gb - cfg.disk.free_gb) / cfg.disk.total_gb) * 100)
        : 0;
      document.getElementById("quota-bar").style.width = diskPct + "%";
      document.getElementById("quota-label").textContent = `${t("quota_unlimited")} (${usedMb} MB)${diskInfo}`;
    } else {
      const quotaMb = (qGb * 1024).toFixed(0);
      const pct = Math.min(100, Math.round(((prof.used_bytes || 0) / (qGb * 1024 ** 3)) * 100));
      document.getElementById("quota-bar").style.width = pct + "%";
      document.getElementById("quota-label").textContent = `${t("quota_lbl")}: ${usedMb} MB / ${quotaMb} MB (${pct}%)${diskInfo}`;
    }
    const lastTs = prof.last_run_at ? new Date(prof.last_run_at * 1000).toLocaleString() : t("sched_never");
    document.getElementById("status-summary").textContent = standalone
      ? `${t("mode_dl_only_lbl")}${diskInfo}`
      : `${t("last_run_lbl")}: ${lastTs} (${prof.last_run_status || "n/a"})`;

    if (!standalone && cfg.playlist_params) renderUserPlaylistParams(cfg.playlist_params, preserveForms);
    if (!standalone && cfg.playlist_schedule) renderPlaylistSchedule(cfg.playlist_schedule, preserveForms);
    if (!preserveForms) {
      document.getElementById("prof-active").checked = Boolean(prof.service_active);
      document.getElementById("prof-lb-user").value = prof.lb_user || "";
      const userPrio = Array.isArray(prof.provider_priority) ? prof.provider_priority : ["yadal", "yamdl", "gamdl"];
      renderProviderPrioritySlots(userPrio, preserveForms);
      document.getElementById("prof-weekly").checked = Boolean(prof.weekly_playlists_enabled);
      const wdlEl = document.getElementById("prof-weekly-dl");
      if (wdlEl) wdlEl.checked = Boolean(prof.weekly_download_missing ?? true);
    }

    document.getElementById("admin-storage-fieldset").style.display = isAdmin ? "" : "none";
    const st = prof.storage || {};
    savedStorageState = st;
    if (isAdmin) {
      if (!preserveForms) {
        document.getElementById("st-music").value = st.music_root || "";
        document.getElementById("st-disc").value = st.discovery_dir || "";
        document.getElementById("st-var").value = st.various_dir || "";
        document.getElementById("st-varalb").value = st.various_albums_dir || "";
        document.getElementById("st-nc").checked = Boolean(st.nextcloud_enabled);
        populateOccProfileSelect("st-nc-profile", cfg.occ_profile_names || [], st.nc_occ_profile || "");
        document.getElementById("st-nc-m").value = st.nc_path_music || "";
        document.getElementById("st-nc-d").value = st.nc_path_discovery || "";
        document.getElementById("st-nc-v").value = st.nc_path_various || "";
        document.getElementById("st-nc-va").value = st.nc_path_various_albums || "";
        if (st.nextcloud_enabled) {
          prefillNextcloudFieldsIfChecked();
        }
      }
      const libs = cfg.suggested_libraries || [];
      document.getElementById("suggested-libs").textContent = libs.length
        ? t("msg_nd_db_libs") + libs.map((l) => `${l.name} (${l.path})`).join(", ")
        : "";
    }

    const provList = Array.isArray(cfg.providers) ? cfg.providers : [];
    const availMap = {};
    provList.forEach((p) => { availMap[p.name] = Boolean(p.available); });
    installedProviders = provList.filter((p) => Boolean(p.available)).map((p) => p.name);
    syncInstalledProviderVisibility(availMap, provList);
    if (!preserveForms) {
      const userPrio2 = Array.isArray(prof.provider_priority) ? prof.provider_priority : ["yadal", "yamdl", "gamdl"];
      renderProviderPrioritySlots(userPrio2, preserveForms);
    }

    const overviewEl = document.getElementById("auth-overview-badges");
    const alertsEl = document.getElementById("token-alerts");
    overviewEl.replaceChildren();
    alertsEl.replaceChildren();

    if (!standalone) {
      overviewEl.appendChild(makeBadge(`Navidrome API: ${cfg.subsonic_ok ? "OK" : "ERROR"}`, Boolean(cfg.subsonic_ok)));
      const lbSt = prof.lb_token_status || (prof.has_lb_token ? "set" : "missing");
      if (lbSt === "set") overviewEl.appendChild(makeBadge(t("lb_badge_ok"), true));
      else if (lbSt === "decrypt_error") overviewEl.appendChild(makeBadge(t("lb_badge_err"), false));
      else overviewEl.appendChild(makeBadge(t("lb_badge_missing"), false));
      const lbInp = document.getElementById("prof-lb-token");
      if (lbInp) lbInp.placeholder = t(lbSt === "set" ? "ph_lb_token_set" : (lbSt === "decrypt_error" ? "ph_lb_token_decrypt_err" : "ph_lb_token_missing"));
      const lbStatusEl = document.getElementById("lb-token-status");
      if (lbStatusEl && !lbStatusEl.getAttribute("data-verified")) {
        lbStatusEl.textContent = lbSt === "set" ? "" : (lbSt === "decrypt_error" ? t("ph_lb_token_decrypt_err") : t("ph_lb_token_missing"));
      }
    }

    let anyProvAuth = false;
    (cfg.providers || []).forEach((p) => {
      if (p.available && p.authenticated) {
        anyProvAuth = true;
      }
      if (p.available) {
        overviewEl.appendChild(makeBadge(`${p.name}: ${p.authenticated ? "OK" : "NO"}`, Boolean(p.authenticated)));
      }
      if (p.name === "gamdl" && p.storefront) {
        const optAuto = document.getElementById("opt-storefront-auto");
        if (optAuto) {
          optAuto.textContent = `${t("opt_storefront_auto")} (${p.storefront.toUpperCase()})`;
        }
      }
      if (p.name === "yamdl") {
        renderYamdlProxyStatus(p);
        yamdlLossyPolicy = ["auto", "yes", "no"].includes(p.lossy_policy) ? p.lossy_policy : "auto";
        if (!preserveForms) {
          const lpSel = document.getElementById("yamdl-lossy-policy");
          if (lpSel) lpSel.value = yamdlLossyPolicy;
        }
        renderYamdlLossyStatus(yamdlLossyPolicy, p);
        const natLeg = document.getElementById("yamdl-native-legend");
        if (natLeg) natLeg.style.display = p.native_ready ? "" : "none";
      }
      if (p.name === "ytdlp") {
        renderYtdlpProxyStatus(p);
        renderYtdlpCookiesSummary(p.cookies_summary || {});
      }
      if (p.name === "deezer") {
        const dlpSel = document.getElementById("deezer-lossy-policy");
        if (dlpSel && !preserveForms) dlpSel.value = (p.lossy_policy === "no" ? "no" : "yes");
        renderDeezerLossyStatus(p.lossy_policy || "yes");
      }
      if (p.name === "qobuz") {
        const qQual = document.getElementById("qobuz-quality");
        const qPol = document.getElementById("qobuz-lossy-policy");
        if (qQual && !preserveForms) qQual.value = String(p.quality || 4);
        if (qPol && !preserveForms) qPol.value = ["auto", "yes", "no"].includes(p.lossy_policy) ? p.lossy_policy : "auto";
        renderQobuzSettingsStatus(p.quality || 4, p.lossy_policy || "auto");
      }

      const lineEl = document.getElementById(p.name + "-status-line");
      if (lineEl) {
        lineEl.replaceChildren();
        lineEl.appendChild(makeBadge(p.authenticated ? t("auth_ok") : t("auth_no"), Boolean(p.authenticated)));
        lineEl.appendChild(document.createTextNode("  Backend: "));
        const b = document.createElement("b");
        b.textContent = p.available ? "OK" : "missing";
        lineEl.appendChild(b);
        lineEl.appendChild(document.createTextNode(` (${p.detail || ""})`));
        if (p.name === "yamdl") {
          if (p.probe_ready === false) {
            lineEl.appendChild(document.createTextNode(" " + t("yamdl_probe_missing")));
          } else if (p.tag_ready === false) {
            lineEl.appendChild(document.createTextNode(" " + t("yamdl_tag_missing")));
          }
        }
      }
      if (p.available && p.expired) {
        const box = document.createElement("div");
        box.className = "notice-box";
        box.textContent = "⚠ " + t("tok_expired_alert").replace("{name}", p.display_name);
        alertsEl.appendChild(box);
      }
    });

    const uAct = document.getElementById("user-activate-fieldset");
    if (uAct && !standalone) {
      uAct.style.display = "";
      const isRunningForUser = Boolean(prof.service_active) && Boolean(st && st.dirs_confirmed);
      const needsRecs = Number(cfg.playlist_params?.effective?.rec_count ?? 1) > 0;
      const canAct = !needsRecs || (anyProvAuth && Boolean(prof.lb_user) && Boolean(prof.has_lb_token));
      document.getElementById("btn-activate-svc").style.display = isRunningForUser ? "none" : "";
      document.getElementById("btn-activate-svc").disabled = !canAct;
      document.getElementById("btn-deactivate-svc").style.display = isRunningForUser ? "" : "none";

      const hintEl = document.getElementById("user-activate-hint");
      hintEl.replaceChildren();
      if (isRunningForUser) {
        hintEl.appendChild(makeBadge(t("act_active"), true));
      } else if (!prof.service_active) {
        hintEl.appendChild(makeBadge(t("act_stopped"), false));
      } else {
        const sp = document.createElement("span");
        sp.style.color = canAct ? "#008800" : "#cc0000";
        sp.textContent = canAct ? t("act_ready") : t("act_need_setup");
        hintEl.appendChild(sp);
      }
    }

    if (!hasExplicitLang && cfg.default_lang && SUPPORTED_LANGS.includes(cfg.default_lang)) {
      currentLang = cfg.default_lang;
      document.getElementById("lang-select").value = currentLang; { const _ml = document.getElementById("m-lang-select"); if (_ml) _ml.value = currentLang; }
      applyTranslations();
    }
    if (!hasExplicitThemeInSession && prof.ui_theme && SUPPORTED_THEMES.includes(prof.ui_theme)) {
      if (prof.ui_theme !== currentTheme) {
        await setTheme(prof.ui_theme, false);
      }
      try {
        localStorage.setItem("dd_theme", prof.ui_theme);
      } catch (e) {}
    }
  } catch (e) {
    document.getElementById("status-summary").textContent = t("msg_ui_error") + e;
  }
}

async function verifyListenBrainzToken() {
  const stEl = document.getElementById("lb-token-status");
  if (stEl) {
    stEl.setAttribute("data-verified", "1");
    stEl.textContent = t("lb_verifying");
  }
  try {
    const res = await apiFetch("./api/user/listenbrainz/verify", { method: "POST" });
    if (handleUnauthorized(res)) return;
    const d = await res.json().catch(() => ({}));
    if (stEl) {
      stEl.replaceChildren();
      stEl.appendChild(makeBadge(res.ok && d.ok ? ("✔ " + (d.detail || "OK")) : ("✖ " + (d.detail || d.status || "Error")), Boolean(res.ok && d.ok)));
    }
    showToast(d.detail || (d.ok ? "OK" : "Error"), res.ok && d.ok ? "ok" : (d.status === "unreachable" ? "warn" : "err"));
  } catch (e) {
    if (stEl) stEl.textContent = "✖ " + e;
  }
}

async function activateUserService() {
  const res = await apiFetch("./api/user/activate", { method: "POST" });
  if (handleUnauthorized(res)) return;
  const d = await res.json().catch(() => ({}));
  showToast(d.message || d.detail || (d.ok ? "Activated!" : "Error"), res.ok && d.ok ? "ok" : "err");
  loadConfig();
}

async function deactivateUserService() {
  if (!(await openUiConfirm(t("confirm_deactivate_svc"), { danger: true }))) return;
  const res = await apiFetch("./api/user/deactivate", { method: "POST" });
  if (handleUnauthorized(res)) return;
  const d = await res.json().catch(() => ({}));
  showToast(d.message || d.detail || (d.ok ? "Stopped" : "Error"), res.ok && d.ok ? "info" : "err");
  loadConfig();
  pollUnifiedJobs();
}

async function triggerRebuild(isInit, isDryRun, isNoDownload = false) {
  const res = await apiFetch(`./api/rebuild?init=${isInit ? 1 : 0}&dry_run=${isDryRun ? 1 : 0}&no_download=${isNoDownload ? 1 : 0}`, { method: "POST" });
  if (handleUnauthorized(res)) return;
  const data = await res.json().catch(() => ({}));
  showToast((data.message || data.detail || t("err_start")) + (data.job_id ? ` (${data.job_id})` : ""), res.ok && data.ok ? "info" : "err");
  await pollUnifiedJobs();
  refreshLogs(true, true);
}

async function triggerWeeklySync() {
  const res = await apiFetch("./api/weekly/sync", { method: "POST" });
  if (handleUnauthorized(res)) return;
  const data = await res.json().catch(() => ({}));
  showToast((data.message || data.detail || t("err_start")) + (data.job_id ? ` (${data.job_id})` : ""), res.ok && data.ok ? "info" : "err");
  await pollUnifiedJobs();
  refreshLogs(true, true);
}

function renderPlaylistSchedule(sched, preserveInputs = false) {
  if (!sched) return;
  lastPlaylistSchedule = sched;
  const lastTxt = sched.last_run_at ? new Date(sched.last_run_at * 1000).toLocaleString() : t("sched_never");
  const nextTxt = sched.next_run_at ? new Date(sched.next_run_at * 1000).toLocaleString() : "-";
  const summary = sched.auto_enabled
    ? `${t("sched_every_d")} ${sched.interval_days} ${t("sched_days_unit")} (0–${sched.jitter_hours}${t("sched_jitter_unit")}) • ${t("sched_next")}: ${nextTxt} • ${t("sched_last")}: ${lastTxt}`
    : `${t("sched_disabled")} • ${t("sched_last")}: ${lastTxt}`;

  const uEl = document.getElementById("pl-schedule-info");
  if (uEl) uEl.textContent = summary;
  const gHint = document.getElementById("gl-sched-hint");
  if (gHint) gHint.textContent = summary;

  if (!preserveInputs) {
    const enEl = document.getElementById("gl-sched-en");
    const dEl = document.getElementById("gl-sched-days");
    const jEl = document.getElementById("gl-sched-jitter");
    if (enEl) enEl.checked = Boolean(sched.auto_enabled);
    if (dEl && document.activeElement !== dEl) dEl.value = String(sched.interval_days ?? 7);
    if (jEl && document.activeElement !== jEl) jEl.value = String(sched.jitter_hours ?? 36);
  }
}

async function triggerScan(scope) {
  const res = await apiFetch("./api/nextcloud/scan?scope=" + encodeURIComponent(scope), { method: "POST" });
  if (handleUnauthorized(res)) return;
  const data = await res.json().catch(() => ({}));
  showToast(data.message || data.detail || t("err_start"), res.ok && data.ok ? "info" : "err");
  await pollUnifiedJobs();
  refreshLogs(true, true);
}

async function cancelJob(jobId, deleteFiles = false) {
  const q = deleteFiles ? "?delete_files=1" : "";
  const res = await apiFetch("./api/jobs/" + encodeURIComponent(jobId) + "/cancel" + q, { method: "POST" });
  if (handleUnauthorized(res)) return;
  const d = await res.json().catch(() => ({}));
  if (!res.ok) {
    showToast(d.detail || t("msg_cancel_failed"), "err");
  }
  await pollUnifiedJobs();
}

async function deleteJobFiles(jobId) {
  if (!(await openUiConfirm(t("btn_delete_job_files") + "?", { danger: true }))) return;
  const res = await apiFetch("./api/jobs/" + encodeURIComponent(jobId) + "/files/delete", { method: "POST" });
  if (handleUnauthorized(res)) return;
  const d = await res.json().catch(() => ({}));
  if (!res.ok) {
    showToast(d.detail || t("msg_delete_failed"), "err");
  } else {
    const info = [`deleted: ${d.deleted ?? 0}`];
    if (d.missing) info.push(`missing: ${d.missing}`);
    if (d.conflict) info.push(`conflict: ${d.conflict}`);
    if (d.io_error) info.push(`io_error: ${d.io_error}`);
    showToast(info.join(", "), (d.conflict || d.io_error) ? "warn" : "ok");
  }
  await pollUnifiedJobs();
}

async function downloadZipPart(jobId, partNum) {
  const res = await apiFetch(
    `./api/tidal/zip/${encodeURIComponent(jobId)}/prepare-cookie?part=${encodeURIComponent(partNum)}`,
    { method: "POST" },
  );
  if (handleUnauthorized(res)) return;
  const d = await res.json().catch(() => ({}));
  if (!res.ok || !d.ok || !d.url) {
    showToast(d.detail || t("zip_expired"), "err");
    await pollUnifiedJobs();
    return;
  }
  window.location.assign(d.url);
  setTimeout(pollUnifiedJobs, 2500);
}

async function deleteZipArchive(jobId, partNum = 0) {
  const q = partNum > 0 ? `?part=${encodeURIComponent(partNum)}` : "";
  const res = await apiFetch(`./api/tidal/zip/${encodeURIComponent(jobId)}${q}`, { method: "DELETE" });
  if (handleUnauthorized(res)) return;
  if (!res.ok) {
    const d = await res.json().catch(() => ({}));
    showToast(d.detail || t("msg_delete_failed"), "err");
  }
  await pollUnifiedJobs();
}

function fmtBytesMB(bytes) {
  const b = Number(bytes || 0);
  if (b <= 0) return "";
  if (b >= 1024 * 1024 * 1024) return (b / (1024 * 1024 * 1024)).toFixed(2) + " GB";
  return (b / (1024 * 1024)).toFixed(1) + " MB";
}

function buildJobCard(job) {
  const card = document.createElement("div");
  card.className = "job-card";
  const st = String(job.status || "queued");
  const pct = Math.max(0, Math.min(100, Number(job.progress_pct || 0)));

  const head = document.createElement("div");
  head.className = "job-card-head";
  const titleSpan = document.createElement("span");
  const extraLabel = [job.provider, job.target].filter(Boolean).join(" → ");
  titleSpan.textContent = `[${job.job_id}] ${job.job_type}` + (extraLabel ? ` (${extraLabel})` : "");
  const stSpan = document.createElement("span");
  stSpan.textContent = st === "queued" && job.queue_pos > 0
    ? `${t("job_queue_pos")}${job.queue_pos}`
    : `${st} • ${Math.round(pct)}%`;
  head.appendChild(titleSpan);
  head.appendChild(stSpan);
  card.appendChild(head);

  const pWrap = document.createElement("div");
  pWrap.className = "progress-wrap job-progress-wrap";
  const pBar = document.createElement("div");
  pBar.className = `progress-bar job-progress-bar st-${st}`;
  pBar.style.width = `${st === "running" && pct < 5 ? 5 : pct}%`;
  pWrap.appendChild(pBar);
  card.appendChild(pWrap);

  const metaParts = [];
  if (job.progress_stage && job.progress_stage !== st) metaParts.push(job.progress_stage);
  if (job.progress_detail) metaParts.push(job.progress_detail);
  if (job.job_type === "lb_warmup") {
    metaParts.push(`${job.submitted_items || 0} ok / ${job.failed_items || 0} err / ${job.total_items || 0} total`);
  }
  if (job.error) metaParts.push(job.error);
  if (metaParts.length) {
    const meta = document.createElement("div");
    meta.className = "job-card-meta";
    meta.textContent = metaParts.join(" — ");
    card.appendChild(meta);
  }

  const actions = document.createElement("div");
  actions.className = "job-actions";

  if (job.partial_summary) {
    const pMeta = document.createElement("div");
    pMeta.className = "job-card-meta";
    pMeta.textContent = `${t("msg_downloaded_prefix")}: ${job.partial_summary}`;
    card.appendChild(pMeta);
  }

  if ((st === "ready" || st === "downloading") && Array.isArray(job.zip_parts) && job.zip_parts.length > 0) {
    const partsWrap = document.createElement("div");
    partsWrap.className = "zip-parts-wrap";
    job.zip_parts.forEach((pt) => {
      const row = document.createElement("div");
      row.className = "zip-part-row";
      if (!pt.expired) {
        const dlBtn = document.createElement("button");
        dlBtn.type = "button";
        dlBtn.className = "btn-retro btn-primary";
        const szTxt = fmtBytesMB(pt.size_bytes);
        dlBtn.textContent = `${t("zip_download")}${pt.zip_filename || `${t("zip_part_lbl")} ${pt.part}`}${szTxt ? ` (${szTxt})` : ""}`;
        dlBtn.addEventListener("click", () => downloadZipPart(job.job_id, pt.part));
        row.appendChild(dlBtn);
        const delArchBtn = document.createElement("button");
        delArchBtn.type = "button";
        delArchBtn.className = "btn-retro btn-tonal";
        const isZipPart = String(pt.zip_filename || "").toLowerCase().endsWith(".zip");
        delArchBtn.textContent = isZipPart ? t("btn_delete_archive") : t("btn_delete_file");
        delArchBtn.addEventListener("click", () => deleteZipArchive(job.job_id, pt.part));
        row.appendChild(delArchBtn);
      }
      if (pt.downloaded || pt.expired) {
        const meta = document.createElement("span");
        meta.className = "zip-part-meta";
        meta.textContent = pt.expired ? t("zip_expired") : "✔ " + t("msg_downloaded_short");
        row.appendChild(meta);
      }
      partsWrap.appendChild(row);
    });
    card.appendChild(partsWrap);
  } else if ((st === "ready" || st === "downloading") && (job.has_zip || job.download_ticket)) {
    const dlBtn = document.createElement("button");
    dlBtn.type = "button";
    dlBtn.className = "btn-retro btn-primary";
    dlBtn.textContent = t("zip_download") + (job.zip_filename || "download.zip");
    dlBtn.addEventListener("click", () => downloadZipPart(job.job_id, 1));
    actions.appendChild(dlBtn);
  }

  if (st === "awaiting_lossy_confirm") {
    const lBox = document.createElement("div");
    lBox.className = "job-card-meta";
    lBox.style.fontWeight = "bold";
    lBox.textContent = "⚠ " + t("lossy_prompt_title") + (job.lossless_reason ? " — " + job.lossless_reason : "");
    card.appendChild(lBox);

    const dlLossyBtn = document.createElement("button");
    dlLossyBtn.type = "button";
    dlLossyBtn.className = "btn-retro btn-primary";
    dlLossyBtn.textContent = t("btn_dl_lossy");
    dlLossyBtn.addEventListener("click", () => confirmLossyJob(job.job_id));
    actions.appendChild(dlLossyBtn);

    const cancelRemBtn = document.createElement("button");
    cancelRemBtn.type = "button";
    cancelRemBtn.className = "btn-retro btn-danger";
    cancelRemBtn.textContent = t("btn_cancel_remove");
    cancelRemBtn.addEventListener("click", async () => {
      if (!(await openUiConfirm(t("lossy_cancel_confirm"), { danger: true }))) return;
      cancelAndRemoveJob(job.job_id);
    });
    actions.appendChild(cancelRemBtn);
  }
  if (st === "done_scan_failed") {
    const retryBtn = document.createElement("button");
    retryBtn.type = "button";
    retryBtn.className = "btn-retro btn-tonal";
    retryBtn.textContent = t("btn_retry_scan");
    retryBtn.addEventListener("click", () => triggerScan(job.scope || "all"));
    actions.appendChild(retryBtn);
  }
  if (job.can_cancel && st !== "awaiting_lossy_confirm") {
    const cancelBtn = document.createElement("button");
    cancelBtn.type = "button";
    cancelBtn.className = "btn-retro btn-danger";
    cancelBtn.textContent = t("btn_cancel");
    cancelBtn.addEventListener("click", async () => {
      if (st === "running" && job.job_type === "provider_download") {
        if (!(await openUiConfirm(t("cancel_keep_prompt"), { danger: false }))) return;
        cancelJob(job.job_id, false);
      } else {
        cancelJob(job.job_id, false);
      }
    });
    actions.appendChild(cancelBtn);
    if (st === "running" && job.job_type === "provider_download") {
      const cancelDelBtn = document.createElement("button");
      cancelDelBtn.type = "button";
      cancelDelBtn.className = "btn-retro btn-danger";
      cancelDelBtn.textContent = t("btn_cancel_del");
      cancelDelBtn.addEventListener("click", async () => {
        if (!(await openUiConfirm(t("cancel_delete_prompt"), { danger: true }))) return;
        cancelJob(job.job_id, true);
      });
      actions.appendChild(cancelDelBtn);
    }
  }
  if (!["queued", "running"].includes(st) && job.job_type === "provider_download" && Number(job.created_files_count || 0) > 0) {
    const delFilesBtn = document.createElement("button");
    delFilesBtn.type = "button";
    delFilesBtn.className = "btn-retro btn-tonal";
    delFilesBtn.textContent = `${t("btn_delete_job_files")} (${job.created_files_count})`;
    delFilesBtn.addEventListener("click", () => deleteJobFiles(job.job_id));
    actions.appendChild(delFilesBtn);
  }
  if (!["queued", "running"].includes(st)) {
    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "btn-retro btn-tonal";
    closeBtn.textContent = "✕";
    closeBtn.style.padding = "2px 8px";
    closeBtn.addEventListener("click", () => {
      dismissJobUi(job.job_id);
    });
    actions.appendChild(closeBtn);
  }

  if (actions.childNodes.length) {
    card.appendChild(actions);
  }
  return card;
}

function renderAllJobsViews() {
  const unifiedEl = document.getElementById("unified-jobs-list");
  const zipBox = document.getElementById("zipBox");
  const warmupEl = document.getElementById("warmup-jobs-list");

  const visible = cachedAllJobs.filter((j) => !dismissedJobIds.has(j.job_id) || ["queued", "running"].includes(j.status));

  if (unifiedEl) {
    unifiedEl.replaceChildren();
    if (!visible.length) {
      const em = document.createElement("div");
      em.className = "status-meta";
      em.textContent = t("jobs_empty");
      unifiedEl.appendChild(em);
    } else {
      visible.forEach((j) => unifiedEl.appendChild(buildJobCard(j)));
    }
  }

  if (zipBox) {
    zipBox.replaceChildren();
    visible
      .filter((j) => j.job_type === "provider_download")
      .forEach((j) => zipBox.appendChild(buildJobCard(j)));
  }

  if (warmupEl) {
    warmupEl.replaceChildren();
    const wJobs = visible.filter((j) => j.job_type === "lb_warmup");
    if (!wJobs.length) {
      const em = document.createElement("div");
      em.className = "status-meta";
      em.textContent = t("jobs_empty");
      warmupEl.appendChild(em);
    } else {
      wJobs.forEach((j) => warmupEl.appendChild(buildJobCard(j)));
    }
  }
}

async function pollUnifiedJobs() {
  if (!isAuthed) return;
  if (isJobsPollInFlight) {
    jobsPollQueued = true;
    return;
  }
  isJobsPollInFlight = true;
  lastJobsPollTs = Date.now();
  try {
    const res = await apiFetch("./api/jobs?limit=30");
    if (handleUnauthorized(res)) return;
    if (!res.ok) {
      jobsPollBackoffUntil = Date.now() + JOBS_IDLE_POLL_MS;
      return;
    }
    const data = await res.json();
    jobsPollBackoffUntil = 0;
    cachedAllJobs = Array.isArray(data.jobs) ? data.jobs : [];
    lastQueueLen = Number(data.queue_len || 0);
    updateLiveStatus();
    renderAllJobsViews();
  } catch (e) {
    jobsPollBackoffUntil = Date.now() + JOBS_IDLE_POLL_MS;
  } finally {
    isJobsPollInFlight = false;
    if (jobsPollQueued) {
      jobsPollQueued = false;
      if (isAuthed) pollUnifiedJobs();
    }
  }
}

async function loadWarmupJobs() {
  if (!isAuthed || appMode === "downloaders_only") return;
  await pollUnifiedJobs();
}

// --- Search inside Downloader Advanced Block ---
function syncSearchStorefrontVisibility() {
  const pSel = document.getElementById("search-provider");
  const pname = pSel ? pSel.value : "";
  const isApple = pname === "gamdl";
  const isYtdlp = pname === "ytdlp";
  const sfRow = document.getElementById("search-storefront-row");
  const ytRow = document.getElementById("search-ytdlp-source-row");
  const qRow = document.getElementById("search-query-row");
  const appleFields = document.getElementById("search-apple-fields");
  if (sfRow) sfRow.style.display = isApple ? "" : "none";
  if (ytRow) ytRow.style.display = isYtdlp ? "" : "none";
  if (qRow) qRow.style.display = isApple ? "none" : "";
  if (appleFields) appleFields.style.display = isApple ? "" : "none";
}
document.getElementById("search-provider")?.addEventListener("change", syncSearchStorefrontVisibility);
syncSearchStorefrontVisibility();

document.getElementById("searchForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const provider = document.getElementById("search-provider").value;
  const stype = document.getElementById("search-type").value;
  const statusEl = document.getElementById("search-status");
  const wrapEl = document.getElementById("search-results-wrap");
  const tbody = document.getElementById("search-results-body");
  let q = "";
  let extraQuery = "";

  if (provider === "gamdl") {
    const aVal = (document.getElementById("search-artist")?.value || "").trim();
    const alVal = (document.getElementById("search-album")?.value || "").trim();
    const tVal = (document.getElementById("search-title")?.value || "").trim();
    q = [aVal, alVal, tVal].filter(Boolean).join(" ").trim();
    if (q.length < 2) {
      statusEl.textContent = t("search_apple_short");
      return;
    }
    if (aVal) extraQuery += `&artist=${encodeURIComponent(aVal)}`;
    if (alVal) extraQuery += `&album=${encodeURIComponent(alVal)}`;
    if (tVal) extraQuery += `&title=${encodeURIComponent(tVal)}`;
  } else {
    q = (document.getElementById("search-query").value || "").trim();
    if (q.length < 2) {
      statusEl.textContent = t("search_short");
      return;
    }
  }
  statusEl.textContent = t("search_loading");
  wrapEl.style.display = "none";
  tbody.replaceChildren();

  try {
    const sfVal = document.getElementById("search-storefront")?.value || "";
    const sfQuery = (provider === "gamdl" && sfVal && sfVal !== "auto") ? `&storefront=${encodeURIComponent(sfVal)}` : "";
    const ytSrc = document.getElementById("search-ytdlp-source")?.value || "ytmusic";
    const ytQuery = (provider === "ytdlp") ? `&source=${encodeURIComponent(ytSrc)}` : "";
    const url = `./api/providers/${encodeURIComponent(provider)}/search?q=${encodeURIComponent(q)}&type=${encodeURIComponent(stype)}&limit=20${sfQuery}${ytQuery}${extraQuery}`;
    const res = await apiFetch(url);
    if (handleUnauthorized(res)) return;
    const d = await res.json().catch(() => ({}));
    if (!res.ok || !d.ok) {
      statusEl.textContent = "✖ " + formatApiError(d.detail, t("msg_search_failed"));
      return;
    }
    const items = d.results || [];
    if (!items.length) {
      statusEl.textContent = t("search_empty");
      return;
    }
    statusEl.textContent = `${provider}: ${items.length}`;
    items.forEach((it) => {
      const tr = document.createElement("tr");
      const label = [it.artist, it.album, it.title].filter(Boolean).join(" - ");
      const tdName = document.createElement("td");
      const scrollCell = document.createElement("div");
      scrollCell.className = "search-item-cell";
      scrollCell.textContent = label || it.url;
      scrollCell.title = label || it.url;
      tdName.appendChild(scrollCell);

      const tdYear = document.createElement("td");
      tdYear.textContent = it.year || "-";

      const tdLink = document.createElement("td");
      if (isSafeHttpUrl(it.url)) {
        const a = document.createElement("a");
        a.href = it.url;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        a.textContent = "↗";
        a.title = it.url;
        tdLink.appendChild(a);
      }

      const tdBtn = document.createElement("td");
      const dlBtn = document.createElement("button");
      dlBtn.type = "button";
      dlBtn.className = "btn-retro btn-primary btn-search-dl";
      dlBtn.textContent = t("col_dl");
      dlBtn.addEventListener("click", () => {
        document.getElementById("dl-provider").value = it.provider || provider;
        document.getElementById("tidal-url").value = it.url;
        const mm = document.getElementById("dl-media-mode");
        if (mm) mm.value = "audio";
        syncDlVideoModeVisibility();
        document.getElementById("dlForm").dispatchEvent(new Event("submit", { cancelable: true }));
      });
      tdBtn.appendChild(dlBtn);

      tr.appendChild(tdName);
      tr.appendChild(tdYear);
      tr.appendChild(tdLink);
      tr.appendChild(tdBtn);
      tbody.appendChild(tr);
    });
    wrapEl.style.display = "block";
  } catch (err) {
    statusEl.textContent = "✖ " + err;
  }
});

// --- ListenBrainz Warm-Up ---
document.getElementById("warmupTextForm")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const msgEl = document.getElementById("warmup-status-msg");
  const fd = new FormData();
  fd.append("text", document.getElementById("warmup-text").value);
  fd.append("source", "text");
  const res = await apiFetch("./api/lb/warmup/start", { method: "POST", body: fd });
  if (handleUnauthorized(res)) return;
  const d = await res.json().catch(() => ({}));
  if (msgEl) {
    msgEl.textContent = res.ok && d.ok
      ? `✔ ${t("warmup_started")} ${d.job.job_id} (${d.job.total_items})`
      : `✖ ${d.detail || t("msg_err_generic")}`;
  }
  await pollUnifiedJobs();
});

async function uploadWarmupFile() {
  const inp = document.getElementById("warmup-file");
  const msgEl = document.getElementById("warmup-status-msg");
  if (!inp || !inp.files || !inp.files[0]) {
    if (msgEl) msgEl.textContent = t("warmup_pick_file");
    return;
  }
  const fd = new FormData();
  fd.append("file", inp.files[0]);
  const res = await apiFetch("./api/lb/warmup/upload", { method: "POST", body: fd });
  if (handleUnauthorized(res)) return;
  const d = await res.json().catch(() => ({}));
  inp.value = "";
  if (msgEl) {
    msgEl.textContent = res.ok && d.ok
      ? `✔ ${t("warmup_started")} ${d.job.job_id} (${d.job.total_items})`
      : `✖ ${d.detail || t("msg_err_generic")}`;
  }
  await pollUnifiedJobs();
}

async function startWarmupFavorites(source) {
  if (source === "gamdl") {
    showToast(t("fav_apple_unsupported"), "info", 7000);
    return;
  }
  const msgEl = document.getElementById("warmup-status-msg");
  if (msgEl) msgEl.textContent = "...";
  const res = await apiFetch(`./api/lb/warmup/favorites/${encodeURIComponent(source)}/start`, { method: "POST" });
  if (handleUnauthorized(res)) return;
  const d = await res.json().catch(() => ({}));
  if (msgEl) {
    msgEl.textContent = res.ok && d.ok
      ? `✔ ${t("warmup_started")} ${d.job.job_id} (${d.job.total_items})`
      : `✖ ${d.detail || t("msg_err_generic")}`;
  }
  await pollUnifiedJobs();
}

// --- Logs & Poll Loop ---
const AUTO_REFRESH_MAX_MS = 30 * 60 * 1000;
const JOBS_IDLE_POLL_MS = 69000;
const JOBS_ACTIVE_POLL_MS = 5000;
const LOGS_AUTO_POLL_MS = 5000;
let autoRefreshUntilTs = 0;
let lastJobsPollTs = 0;
let lastLogsPollTs = 0;
let jobsPollBackoffUntil = 0;
let isJobsPollInFlight = false;
let jobsPollQueued = false;
let isLogsPollInFlight = false;

function updateAutoRefreshLabel() {
  const lbl = document.getElementById("log-interval-lbl");
  const chk = document.getElementById("autoRefresh");
  if (!lbl) return;
  if (chk && chk.checked && autoRefreshUntilTs > Date.now()) {
    const minsLeft = Math.max(1, Math.ceil((autoRefreshUntilTs - Date.now()) / 60000));
    lbl.textContent = t("log_interval_auto_min").replace("{m}", String(minsLeft));
  } else {
    lbl.textContent = t("log_interval");
  }
}

document.getElementById("autoRefresh")?.addEventListener("change", (ev) => {
  if (ev.target && ev.target.checked) {
    autoRefreshUntilTs = Date.now() + AUTO_REFRESH_MAX_MS;
    updateAutoRefreshLabel();
    refreshLogs(true);
  } else {
    autoRefreshUntilTs = 0;
    updateAutoRefreshLabel();
  }
});

function hasActiveJobs() {
  return cachedAllJobs.some((j) => ["queued", "running"].includes(String(j.status || "")));
}

function shouldPollJobsNow(nowMs) {
  if (nowMs < jobsPollBackoffUntil) return false;
  const minGapMs = hasActiveJobs() ? JOBS_ACTIVE_POLL_MS : JOBS_IDLE_POLL_MS;
  return (nowMs - lastJobsPollTs) >= minGapMs;
}

async function refreshLogs(force = false, skipJobsPoll = false) {
  if (!isAuthed) return;
  if (!force && document.hidden) return;
  const nowMs = Date.now();
  const autoRefreshEl = document.getElementById("autoRefresh");
  if (autoRefreshEl && autoRefreshEl.checked && autoRefreshUntilTs > 0 && nowMs >= autoRefreshUntilTs) {
    autoRefreshEl.checked = false;
    autoRefreshUntilTs = 0;
    updateAutoRefreshLabel();
    showToast(t("log_auto_expired"), "info");
  }
  if (!force && (!autoRefreshEl || !autoRefreshEl.checked)) {
    if (shouldPollJobsNow(nowMs)) {
      await pollUnifiedJobs();
    }
    return;
  }
  if (!force && (nowMs - lastLogsPollTs) < LOGS_AUTO_POLL_MS) {
    if (shouldPollJobsNow(nowMs)) {
      await pollUnifiedJobs();
    }
    return;
  }
  if (isLogsPollInFlight) return;
  isLogsPollInFlight = true;
  lastLogsPollTs = nowMs;
  updateAutoRefreshLabel();
  try {
    const sel = window.getSelection();
    const pre = document.getElementById("logs");
    const isSel = sel && sel.toString().length > 0 && pre.contains(sel.anchorNode);
    const mine = document.getElementById("log-mine-only").checked ? 1 : 0;
    const lvl = document.getElementById("log-level-filter").value || "ALL";
    const res = await apiFetch(`./api/logs?lines=200&mine=${mine}&level=${encodeURIComponent(lvl)}`);
    if (handleUnauthorized(res)) return;
    if (!res.ok) return;
    const data = await res.json();
    lastRunning = Boolean(data.running);
    lastTask = data.task || "idle";
    lastStartedAt = data.started_at || null;
    lastQueueLen = Number(data.queue_len || 0);
    lastTruncatedScan = Boolean(data.truncated_scan);
    updateLiveStatus();
    updateLogStatusBar();
    if (!isSel) {
      const nextText = data.logs ? convertLogUtcToLocal(data.logs) : t("log_empty");
      if (nextText !== lastLogText) {
        const atBottom = lastLogText === null || (pre.scrollHeight - pre.scrollTop - pre.clientHeight) <= 30;
        const prevTop = pre.scrollTop;
        pre.textContent = nextText;
        lastLogText = nextText;
        pre.scrollTop = atBottom ? pre.scrollHeight : prevTop;
      }
    }
    if (!skipJobsPoll && (force || shouldPollJobsNow(Date.now()))) {
      await pollUnifiedJobs();
    }
  } catch (e) {
  } finally {
    isLogsPollInFlight = false;
  }
}

// --- Provider Auth ---
async function startYadalAuth() {
  document.getElementById("yadal-auth-box").style.display = "block";
  const res = await apiFetch("./api/providers/yadal/auth/start", { method: "POST" });
  if (handleUnauthorized(res)) return;
  updateYadalBox(await res.json());
  clearInterval(yadalPoll);
  yadalPoll = setInterval(async () => {
    try {
      const r = await apiFetch("./api/providers/yadal/auth/status");
      if (handleUnauthorized(r)) { clearInterval(yadalPoll); return; }
      if (!r.ok) return;
      const s = await r.json();
      updateYadalBox(s);
      if (s.done) {
        clearInterval(yadalPoll);
        loadConfig({ preserveForms: true });
      }
    } catch (_) {}
  }, 2000);
}

function updateYadalBox(d) {
  const linkBox = document.getElementById("yadal-auth-link");
  linkBox.replaceChildren();
  if (d.done && d.ok) {
    linkBox.appendChild(makeBadge(t("msg_yadal_auth_ok"), true));
  } else if (d.url && isSafeHttpUrl(d.url)) {
    const a = document.createElement("a");
    a.href = d.url;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    a.textContent = d.url;
    linkBox.appendChild(a);
  }
  document.getElementById("yadal-pty-out").textContent = d.output || "";
}

async function sendYadalInput() {
  const inp = document.getElementById("yadal-redirect-input");
  const fd = new FormData();
  fd.append("text", inp ? inp.value : "");
  if (inp) inp.value = "";
  const res = await apiFetch("./api/providers/yadal/auth/input", { method: "POST", body: fd });
  if (handleUnauthorized(res)) return;
  updateYadalBox(await res.json());
}

async function startYamdlAuth() {
  const res = await apiFetch("./api/providers/yamdl/auth/start", { method: "POST" });
  if (handleUnauthorized(res)) return;
  updateYamdlBox(await res.json());
  clearInterval(yamdlPoll);
  yamdlPoll = setInterval(async () => {
    try {
      const r = await apiFetch("./api/providers/yamdl/auth/status");
      if (handleUnauthorized(r)) { clearInterval(yamdlPoll); return; }
      if (!r.ok) return;
      const s = await r.json();
      updateYamdlBox(s);
      if (s.done) {
        clearInterval(yamdlPoll);
        loadConfig({ preserveForms: true });
      }
    } catch (_) {}
  }, 2000);
}

function updateYamdlBox(d) {
  const box = document.getElementById("yamdl-auth-box");
  box.replaceChildren();
  if (d.ok) {
    box.appendChild(makeBadge(t("msg_yamdl_auth_ok"), true));
  } else if (d.user_code) {
    const card = document.createElement("div");
    card.style.cssText = "border:2px solid #0a246a; background:#fff; color:#000; padding:10px; text-align:center; margin-top:6px; border-radius:6px;";

    const row1 = document.createElement("div");
    row1.style.marginBottom = "6px";
    row1.appendChild(document.createTextNode("1) Open: "));
    if (isSafeHttpUrl(d.verification_url)) {
      const a = document.createElement("a");
      a.href = d.verification_url;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      a.textContent = d.verification_url;
      row1.appendChild(a);
    }

    const codeDiv = document.createElement("div");
    codeDiv.style.cssText = "font-size:24px; font-family:Consolas,monospace; font-weight:bold; letter-spacing:4px; color:#0a246a; margin:8px 0;";
    codeDiv.textContent = String(d.user_code);

    const copyBtn = document.createElement("button");
    copyBtn.type = "button";
    copyBtn.className = "btn-retro btn-primary";
    copyBtn.textContent = t("btn_copy_code");
    copyBtn.addEventListener("click", () => {
      if (navigator.clipboard) navigator.clipboard.writeText(String(d.user_code));
    });

    card.appendChild(row1);
    card.appendChild(codeDiv);
    card.appendChild(copyBtn);
    box.appendChild(card);
  } else if (d.error) {
    box.textContent = t("msg_err_generic") + ": " + d.error;
  }
}

async function startGamdlAuth() {
  document.getElementById("gamdl-auth-box").style.display = "block";
  const res = await apiFetch("./api/providers/gamdl/auth/start", { method: "POST" });
  if (handleUnauthorized(res)) return;
  document.getElementById("gamdl-pty-out").textContent = (await res.json()).output || "";
  clearInterval(gamdlPoll);
  gamdlPoll = setInterval(async () => {
    try {
      const r = await apiFetch("./api/providers/gamdl/auth/status");
      if (handleUnauthorized(r)) { clearInterval(gamdlPoll); return; }
      if (!r.ok) return;
      const s = await r.json();
      document.getElementById("gamdl-pty-out").textContent = s.output || "";
      if (s.done) {
        clearInterval(gamdlPoll);
        loadConfig({ preserveForms: true });
      }
    } catch (_) {}
  }, 2000);
}

async function sendGamdlInput() {
  const inp = document.getElementById("gamdl-pty-input");
  const fd = new FormData();
  fd.append("text", inp.value);
  inp.value = "";
  const res = await apiFetch("./api/providers/gamdl/auth/input", { method: "POST", body: fd });
  if (handleUnauthorized(res)) return;
  document.getElementById("gamdl-pty-out").textContent = (await res.json()).output || "";
}

function renderGamdlApiStatus(st) {
  const statusEl = document.getElementById("gamdl-api-status");
  const twoFaBox = document.getElementById("gamdl-2fa-box");
  const cancelBtn = document.getElementById("gamdl-api-cancel");
  const submitBtn = document.getElementById("gamdl-api-submit");
  if (!statusEl || !twoFaBox) return;

  const isActive = Boolean(st.active && !st.done);
  if (cancelBtn) cancelBtn.style.display = isActive ? "" : "none";
  if (submitBtn) submitBtn.disabled = isActive;
  twoFaBox.style.display = (isActive && st.step === "two_factor") ? "block" : "none";
  if (isActive && st.step === "two_factor") {
    document.getElementById("gamdl-2fa-code")?.focus();
  }

  statusEl.replaceChildren();
  if (st.done && st.ok) {
    statusEl.appendChild(makeBadge(st.message || "✔ Signed in", true));
  } else if (st.error) {
    statusEl.appendChild(makeBadge("✖ " + st.error, false));
  } else if (st.message) {
    statusEl.textContent = st.message;
  }
}

async function pollGamdlApiAuth() {
  clearInterval(gamdlApiPoll);
  gamdlApiPoll = setInterval(async () => {
    try {
      const r = await apiFetch("./api/providers/gamdl/auth/session/status");
      if (handleUnauthorized(r)) { clearInterval(gamdlApiPoll); return; }
      if (!r.ok) return;
      const st = await r.json();
      renderGamdlApiStatus(st);
      if (st.done) {
        clearInterval(gamdlApiPoll);
        loadConfig({ preserveForms: true });
      }
    } catch (_) {}
  }, 1500);
}

async function submitGamdl2fa() {
  const codeEl = document.getElementById("gamdl-2fa-code");
  const fd = new FormData();
  fd.append("code", codeEl.value);
  codeEl.value = "";
  const res = await apiFetch("./api/providers/gamdl/auth/session/submit", { method: "POST", body: fd });
  if (handleUnauthorized(res)) return;
  renderGamdlApiStatus(await res.json().catch(() => ({})));
}

async function cancelGamdlApiAuth() {
  const res = await apiFetch("./api/providers/gamdl/auth/session/cancel", { method: "POST" });
  if (handleUnauthorized(res)) return;
  renderGamdlApiStatus(await res.json().catch(() => ({})));
  clearInterval(gamdlApiPoll);
}

async function verifyGamdlSession() {
  const statusEl = document.getElementById("gamdl-api-status");
  if (statusEl) statusEl.textContent = t("gamdl_verifying");
  const res = await apiFetch("./api/providers/gamdl/auth/verify", { method: "POST" });
  if (handleUnauthorized(res)) return;
  const d = await res.json().catch(() => ({}));
  if (statusEl) {
    statusEl.replaceChildren();
    if (res.ok && d.ok) {
      const subTxt = d.active_subscription ? "active" : "not confirmed";
      statusEl.appendChild(makeBadge(`${t("msg_gamdl_session_ok")} (storefront=${d.storefront || "?"}, subscription=${subTxt})`, true));
    } else {
      statusEl.appendChild(makeBadge("✖ " + (d.error || d.detail || t("msg_verif_failed")), false));
    }
  }
}

async function uploadGamdlAuthFile() {
  const inp = document.getElementById("gamdl-import-file");
  const statusEl = document.getElementById("gamdl-import-status");
  if (!inp || !inp.files || !inp.files[0]) {
    if (statusEl) statusEl.textContent = t("gamdl_pick_file");
    return;
  }
  const fd = new FormData();
  fd.append("file", inp.files[0]);
  const res = await apiFetch("./api/providers/gamdl/auth/import", { method: "POST", body: fd });
  if (handleUnauthorized(res)) return;
  const d = await res.json().catch(() => ({}));
  inp.value = "";
  if (statusEl) {
    statusEl.replaceChildren();
    if (res.ok && d.ok) {
      statusEl.appendChild(makeBadge("✔ " + (d.message || "Imported"), true));
      loadConfig({ preserveForms: true });
    } else {
      statusEl.appendChild(makeBadge("✖ " + (d.error || d.detail || t("msg_import_failed")), false));
    }
  }
}

async function startGamdlPairing() {
  const cmdEl = document.getElementById("gamdl-pair-cmd");
  const copyBtn = document.getElementById("gamdl-pair-copy");
  const statusEl = document.getElementById("gamdl-import-status");
  const res = await apiFetch("./api/providers/gamdl/auth/pair/start", { method: "POST" });
  if (handleUnauthorized(res)) return;
  const d = await res.json().catch(() => ({}));
  if (!res.ok || !d.ok) {
    if (statusEl) statusEl.replaceChildren(makeBadge("✖ " + (d.detail || "Error"), false));
    return;
  }
  if (cmdEl) {
    cmdEl.style.display = "block";
    cmdEl.textContent = d.command || "";
  }
  if (copyBtn) copyBtn.style.display = "";
  if (statusEl) statusEl.textContent = t("msg_pair_cmd_hint");
}

async function copyGamdlPairCmd() {
  const cmdEl = document.getElementById("gamdl-pair-cmd");
  const statusEl = document.getElementById("gamdl-import-status");
  const text = cmdEl ? (cmdEl.textContent || "") : "";
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
    } else {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      document.body.removeChild(ta);
    }
    if (statusEl) statusEl.textContent = t("gamdl_cmd_copied");
  } catch (_) {}
}

// --- Admin ---
function buildAdminTable(headers) {
  const tbl = document.createElement("table");
  tbl.className = "admin-tbl";
  const theadRow = document.createElement("tr");
  headers.forEach((h) => {
    const th = document.createElement("th");
    th.textContent = h;
    theadRow.appendChild(th);
  });
  tbl.appendChild(theadRow);
  return tbl;
}

async function loadLocalUsersAdmin() {
  if (appMode !== "downloaders_only" || !isAdmin) return;
  const res = await apiFetch("./api/admin/local-users");
  if (handleUnauthorized(res) || !res.ok) return;
  const d = await res.json();
  const wrap = document.getElementById("local-users-wrap");
  if (!wrap) return;
  const users = d.users || [];
  if (users.length > 0) {
    const luName = document.getElementById("lu-name");
    if (luName) luName.value = users[0].username;
  }
  const tbl = buildAdminTable(["Username", "Role"]);
  users.forEach((u) => {
    const tr = document.createElement("tr");
    const tdU = document.createElement("td");
    tdU.textContent = u.username;
    const tdA = document.createElement("td");
    tdA.textContent = u.is_admin ? "Admin" : "User";
    tr.appendChild(tdU);
    tr.appendChild(tdA);
    tbl.appendChild(tr);
  });
  wrap.replaceChildren(tbl);
}

async function triggerAdminPrefetchRun() {
  const btn = document.getElementById("btn-prefetch-run");
  if (btn) btn.disabled = true;
  try {
    const res = await apiFetch("./api/admin/prefetch/run", { method: "POST" });
    if (handleUnauthorized(res)) return;
    const data = await res.json().catch(() => ({}));
    if (!res.ok || !data.ok) {
      showToast(data.detail || "Error", "err");
      return;
    }
    if (data.mb_prefetch) renderAdminPrefetchStatus(data.mb_prefetch);
    showToast(t("pf_run_started"), "info");
    refreshLogs(true);
    setTimeout(() => { if (isAuthed && isAdmin) loadAdminOverview(); }, 3000);
  } finally {
    if (btn) btn.disabled = false;
  }
}

let activeMinLocalPct = 25;
let activeMaxRecPct = 75;

function sliderPosToOwnPct(posVal, minPct) {
  const pos = Math.max(0, Math.min(100, Number(posVal)));
  const minP = Math.max(0, Math.min(100, Number(minPct)));
  if (minP >= 100) return 100;
  if (minP < 50) {
    if (pos <= 50) return Math.round(minP + (pos / 50) * (50 - minP));
    return Math.round(50 + ((pos - 50) / 50) * 50);
  }
  return Math.round(minP + (pos / 100) * (100 - minP));
}

function ownPctToSliderPos(ownVal, minPct) {
  const own = Math.max(0, Math.min(100, Number(ownVal)));
  const minP = Math.max(0, Math.min(100, Number(minPct)));
  if (minP >= 100) return 100;
  if (own <= minP) return 0;
  if (minP < 50) {
    if (own <= 50) return Math.round(((own - minP) / (50 - minP)) * 50);
    return Math.round(50 + ((own - 50) / 50) * 50);
  }
  return Math.round(((own - minP) / (100 - minP)) * 100);
}

function updatePlaylistRatioReadout() {
  const slider = document.getElementById("pl-local-pct");
  const hidden = document.getElementById("pl-local-pct-val");
  const totEl = document.getElementById("pl-total-tracks");
  const uniqEl = document.getElementById("pl-enhance-uniq");
  const out = document.getElementById("pl-ratio-readout");
  if (!slider || !out) return;
  const ownPct = sliderPosToOwnPct(slider.value, activeMinLocalPct);
  if (hidden) hidden.value = String(ownPct);
  const recPct = 100 - ownPct;
  const tot = Math.max(1, Number(totEl?.value || 150));
  const maxRecCnt = Math.floor((tot * activeMaxRecPct) / 100);
  const minLocalCnt = tot - maxRecCnt;
  const ownCnt = Math.max(minLocalCnt, Math.min(tot, Math.floor((tot * ownPct + 99) / 100)));
  const recCnt = tot - ownCnt;
  let txt = currentLang === "ru"
    ? `${ownPct}% своих / ${recPct}% рек. (${ownCnt} / ${recCnt})`
    : `${ownPct}% own / ${recPct}% recs (${ownCnt} / ${recCnt})`;
  if (uniqEl && uniqEl.checked) {
    const recUniq = Math.floor((recCnt + 1) / 2);
    const recOv = recCnt - recUniq;
    txt += currentLang === "ru"
      ? ` • Уник.: ${ownCnt} своих, ${recUniq} рек. / ${recOv} гибк.`
      : ` • Unique: ${ownCnt} own, ${recUniq} recs / ${recOv} flex.`;
  }
  out.textContent = txt;
}

function renderUserPlaylistParams(pp, preserveInputs = false) {
  if (!pp) return;
  lastPlaylistParams = pp;
  const lim = pp.limits || {};
  const sav = pp.saved || {};
  const eff = pp.effective || {};
  const cl = pp.clamped || {};
  activeMinLocalPct = Math.max(0, Math.min(100, Number(lim.min_local_pct ?? 25)));
  activeMaxRecPct = Math.max(0, Math.min(100, Number(lim.max_rec_pct ?? 75)));

  const totEl = document.getElementById("pl-total-tracks");
  const artEl = document.getElementById("pl-max-per-artist");
  const slEl = document.getElementById("pl-local-pct");
  const tMin = document.getElementById("pl-tick-min");
  const tMid = document.getElementById("pl-tick-mid");
  const tMax = document.getElementById("pl-tick-max");
  const hintEl = document.getElementById("pl-params-hint");

  if (totEl) {
    totEl.min = "1";
    if (lim.max_total) totEl.max = String(lim.max_total);
    if (!preserveInputs && document.activeElement !== totEl) totEl.value = sav.total_tracks ?? eff.total_tracks ?? 150;
  }
  if (artEl) {
    if (lim.max_per_artist > 0) {
      artEl.min = "1";
      artEl.max = String(lim.max_per_artist);
    } else {
      artEl.min = "0";
      artEl.removeAttribute("max");
    }
    if (!preserveInputs && document.activeElement !== artEl) artEl.value = sav.max_per_artist ?? eff.max_per_artist ?? 3;
  }
  if (slEl) {
    slEl.min = "0";
    slEl.max = "100";
    slEl.disabled = activeMinLocalPct >= 100;
    const targetOwn = Math.max(activeMinLocalPct, Number(sav.local_pct ?? eff.local_pct ?? 50));
    if (!preserveInputs && document.activeElement !== slEl) {
      slEl.value = String(ownPctToSliderPos(targetOwn, activeMinLocalPct));
    }
  }
  const uniqEl = document.getElementById("pl-enhance-uniq");
  if (uniqEl && !preserveInputs) {
    uniqEl.checked = Boolean(sav.enhance_uniqueness ?? eff.enhance_uniqueness ?? false);
  }
  if (tMin) tMin.textContent = `${activeMinLocalPct}%`;
  if (tMid) tMid.textContent = activeMinLocalPct < 50 ? "50 / 50" : `${Math.round((activeMinLocalPct + 100) / 2)}%`;
  if (tMax) tMax.textContent = "100%";
  updatePlaylistRatioReadout();

  if (hintEl) {
    const artLimTxt = lim.max_per_artist > 0 ? `<= ${lim.max_per_artist}` : t("pl_unlim");
    const parts = [
      currentLang === "ru"
        ? `Лимиты сервера: макс. ${lim.max_total || 200} треков, артист: ${artLimTxt}, макс. новых: ${lim.max_rec_pct ?? 75}%`
        : `Server limits: max ${lim.max_total || 200} tracks, artist: ${artLimTxt}, max new: ${lim.max_rec_pct ?? 75}%`,
    ];
    if (cl.any) {
      parts.push(
        currentLang === "ru"
          ? `⚠ Действует ограничение: ${eff.total_tracks} / ${eff.max_per_artist} / ${eff.local_pct}% своих`
          : `⚠ Effective (clamped): ${eff.total_tracks} / ${eff.max_per_artist} / ${eff.local_pct}% own`,
      );
    }
    hintEl.textContent = parts.join(" • ");
  }
}

function renderAdminPrefetchStatus(pf) {
  const stEl = document.getElementById("admin-prefetch-status");
  const inp = document.getElementById("pf-interval-hours");
  if (inp && pf.interval_hours != null && document.activeElement !== inp) {
    inp.value = pf.interval_hours;
  }
  if (!stEl) return;
  const lastOk = pf.last_success_at ? new Date(pf.last_success_at * 1000).toLocaleString() : t("pf_never");
  let nextTxt = t("pf_next_tick");
  if (pf.requested) {
    nextTxt = t("pf_queued_act");
  } else if (pf.retry_after && pf.retry_after > 0) {
    nextTxt = `${t("pf_retry_at")} ${new Date(pf.retry_after * 1000).toLocaleString()}`;
  } else if (pf.queue_count > 0) {
    nextTxt = `${t("pf_cont_batch")} (${pf.queue_count})`;
  } else if (pf.next_run_at && pf.next_run_at > 0) {
    nextTxt = new Date(pf.next_run_at * 1000).toLocaleString();
  }
  stEl.textContent = `${t("pf_lbl_status")}: ${pf.last_status || "idle"} | ${t("pf_lbl_last_ok")}: ${lastOk} | ${t("pf_lbl_next")}: ${nextTxt} | ${t("pf_lbl_queue")}: ${pf.queue_count || 0}`;
}

let cachedAdminJobs = [];
let adminUsersByName = {};
let prevAdminPlSet = { total: false, artist: false, local: false };

function syncAdminJobFilterOptions(jobs) {
  const uSel = document.getElementById("aj-filter-user");
  const sSel = document.getElementById("aj-filter-status");
  const tSel = document.getElementById("aj-filter-type");
  const allTxt = t("opt_aj_all");

  const repop = (sel, values) => {
    if (!sel) return;
    const prev = sel.value;
    sel.replaceChildren();
    const oAll = document.createElement("option");
    oAll.value = "";
    oAll.textContent = allTxt;
    sel.appendChild(oAll);
    values.forEach((v) => {
      const opt = document.createElement("option");
      opt.value = v;
      opt.textContent = v;
      sel.appendChild(opt);
    });
    sel.value = values.includes(prev) ? prev : "";
  };

  const users = Array.from(new Set(jobs.map((j) => j.username).filter(Boolean))).sort((a, b) => a.localeCompare(b));
  const statuses = Array.from(new Set(jobs.map((j) => j.status).filter(Boolean))).sort((a, b) => a.localeCompare(b));
  repop(uSel, users);
  repop(sSel, statuses);
  if (tSel && tSel.options[0]) tSel.options[0].textContent = allTxt;
}

function renderAdminJobsTable() {
  const tbody = document.getElementById("admin-jobs-all-body");
  const sumEl = document.getElementById("admin-jobs-summary");
  if (!tbody) return;

  const uF = document.getElementById("aj-filter-user")?.value || "";
  const tF = document.getElementById("aj-filter-type")?.value || "";
  const sF = document.getElementById("aj-filter-status")?.value || "";
  const sortBy = document.getElementById("aj-sort")?.value || "newest";

  let list = cachedAdminJobs.filter((j) => {
    if (uF && j.username !== uF) return false;
    if (tF && j.job_type !== tF) return false;
    if (sF && j.status !== sF) return false;
    return true;
  });

  list = list.slice().sort((a, b) => {
    if (sortBy === "oldest") return (a.created_at || 0) - (b.created_at || 0);
    if (sortBy === "user") return String(a.username || "").localeCompare(String(b.username || "")) || ((b.created_at || 0) - (a.created_at || 0));
    if (sortBy === "type") return String(a.job_type || "").localeCompare(String(b.job_type || "")) || ((b.created_at || 0) - (a.created_at || 0));
    if (sortBy === "status") return String(a.status || "").localeCompare(String(b.status || "")) || ((b.created_at || 0) - (a.created_at || 0));
    return (b.created_at || 0) - (a.created_at || 0);
  });

  if (sumEl) sumEl.textContent = `${list.length} / ${cachedAdminJobs.length}`;
  tbody.replaceChildren();
  if (!list.length) {
    const tr = document.createElement("tr");
    const td = document.createElement("td");
    td.colSpan = 5;
    td.textContent = t("jobs_empty");
    tr.appendChild(td);
    tbody.appendChild(tr);
    return;
  }

  list.forEach((j) => {
    const tr = document.createElement("tr");

    const tdUser = document.createElement("td");
    tdUser.textContent = j.username || "-";
    tdUser.title = j.username || "";

    const tdTask = document.createElement("td");
    const taskScroll = document.createElement("div");
    taskScroll.className = "search-item-cell";
    const taskTxt = `[${j.job_id}] ${j.display_task || j.job_type}`;
    taskScroll.textContent = taskTxt;
    taskScroll.title = taskTxt;
    tdTask.appendChild(taskScroll);

    const tdStatus = document.createElement("td");
    tdStatus.textContent = j.status === "running" ? `${j.status} (${Math.round(Number(j.progress_pct || 0))}%)` : j.status;
    tdStatus.title = tdStatus.textContent;

    const tdStop = document.createElement("td");
    const stopBtn = document.createElement("button");
    stopBtn.type = "button";
    stopBtn.className = "btn-retro btn-danger btn-aj-act";
    stopBtn.textContent = t("btn_aj_stop");
    stopBtn.disabled = !j.can_stop;
    if (!j.can_stop && j.stop_reason) stopBtn.title = j.stop_reason;
    else stopBtn.addEventListener("click", () => adminStopJob(j.job_id));
    tdStop.appendChild(stopBtn);

    const tdDel = document.createElement("td");
    const delBtn = document.createElement("button");
    delBtn.type = "button";
    delBtn.className = "btn-retro btn-tonal btn-aj-act";
    delBtn.textContent = t("btn_aj_del");
    delBtn.disabled = !j.can_delete;
    if (j.delete_reason) delBtn.title = j.delete_reason;
    if (j.can_delete) delBtn.addEventListener("click", () => adminDeleteJob(j.job_id, Number(j.conflict_files_count || 0)));
    tdDel.appendChild(delBtn);

    tr.appendChild(tdUser);
    tr.appendChild(tdTask);
    tr.appendChild(tdStatus);
    tr.appendChild(tdStop);
    tr.appendChild(tdDel);
    tbody.appendChild(tr);
  });
}

async function loadAdminJobs() {
  if (!isAuthed || !isAdmin) return;
  const res = await apiFetch("./api/admin/jobs?limit=200");
  if (handleUnauthorized(res) || !res.ok) return;
  const d = await res.json().catch(() => ({}));
  cachedAdminJobs = Array.isArray(d.jobs) ? d.jobs : [];
  syncAdminJobFilterOptions(cachedAdminJobs);
  renderAdminJobsTable();
}

async function adminStopJob(jobId) {
  const ok = await openUiConfirm(t("aj_confirm_stop"), { confirmLabel: t("btn_aj_stop"), danger: true });
  if (!ok) return;
  const res = await apiFetch(`./api/jobs/${encodeURIComponent(jobId)}/cancel`, { method: "POST" });
  if (handleUnauthorized(res)) return;
  const d = await res.json().catch(() => ({}));
  if (!res.ok) {
    showToast(d.detail || "Cancel failed", "err");
  } else {
    showToast(t("aj_stopped"), "info");
  }
  await loadAdminJobs();
  await pollUnifiedJobs();
}

async function adminDeleteJob(jobId, conflictCnt = 0) {
  const extra = conflictCnt > 0 ? `\n⚠ ${conflictCnt} ${t("msg_conflict_preserved")}` : "";
  const ok = await openUiConfirm(t("aj_confirm_del") + extra, { confirmLabel: t("btn_aj_del"), danger: true });
  if (!ok) return;
  const res = await apiFetch(`./api/admin/jobs/${encodeURIComponent(jobId)}`, { method: "DELETE" });
  if (handleUnauthorized(res)) return;
  const d = await res.json().catch(() => ({}));
  if (!res.ok) {
    showToast(d.detail || "Delete failed", "err");
  } else {
    showToast(t("aj_deleted"), "ok");
    dismissJobUi(jobId);
  }
  await loadAdminJobs();
  await pollUnifiedJobs();
}

async function loadAdminOverview() {
  const res = await apiFetch("./api/admin/overview");
  if (handleUnauthorized(res) || !res.ok) return;
  const d = await res.json();
  if (d.app_mode) {
    appMode = d.app_mode;
    applyAppModeVisibility();
  }
  if (appMode === "downloaders_only") {
    loadLocalUsersAdmin();
  }
  let occProfileNames = [];
  if (d.mb_prefetch) renderAdminPrefetchStatus(d.mb_prefetch);
  if (d.playlist_schedule) renderPlaylistSchedule(d.playlist_schedule, false);
  if (d.playlist_limits) {
    const gl = d.playlist_limits;
    const mt = document.getElementById("gl-max-total"); if (mt) mt.value = gl.max_total;
    const ma = document.getElementById("gl-max-artist"); if (ma) ma.value = gl.max_per_artist;
    const mr = document.getElementById("gl-max-rec"); if (mr) mr.value = gl.max_rec_pct;
    const gh = document.getElementById("gl-limits-hint");
    if (gh) gh.textContent = currentLang === "ru" ? `Мин. доля своей библиотеки: ${gl.min_local_pct}%` : `Min own library share: ${gl.min_local_pct}%`;
  }
  if (d.ytdlp_status || d.ytdlp_limits) {
    renderAdminYtdlp(d.ytdlp_status || null, d.ytdlp_limits || null);
  }
  if (d.zip_limits) {
    const zl = d.zip_limits;
    const pEl = document.getElementById("az-part-mb"); if (pEl && document.activeElement !== pEl) pEl.value = zl.zip_part_max_mb;
    const jEl = document.getElementById("az-job-mb"); if (jEl && document.activeElement !== jEl) jEl.value = zl.zip_max_job_mb;
    const fEl = document.getElementById("az-files"); if (fEl && document.activeElement !== fEl) fEl.value = zl.zip_max_files_per_job;
    const bEl = document.getElementById("az-budget-mb"); if (bEl && document.activeElement !== bEl) bEl.value = zl.zip_total_budget_mb;
    const rEl = document.getElementById("az-min-free-mb"); if (rEl && document.activeElement !== rEl) rEl.value = zl.zip_min_free_mb;
  }
  if (d.jobs_retention) {
    const jrOk = document.getElementById("jr-ok-days"); if (jrOk && document.activeElement !== jrOk) jrOk.value = d.jobs_retention.ok_days;
    const jrErr = document.getElementById("jr-err-days"); if (jrErr && document.activeElement !== jrErr) jrErr.value = d.jobs_retention.err_days;
  }
  if (d.dedup_settings) renderAdminDedupSettings(d.dedup_settings);
  const ppEl = document.getElementById("adm-allow-priv-proxy");
  if (ppEl) ppEl.checked = Boolean(d.yamdl_allow_private_proxy);
  const zuEl = document.getElementById("admin-zip-usage");
  if (zuEl && d.zip_usage) {
    zuEl.textContent = `${t("zip_usage_lbl")} ${d.zip_usage.used_mb} MB (${d.zip_usage.files} files)`;
  }
  if (d.global_nextcloud) {
    document.getElementById("glob-nc-en").checked = Boolean(d.global_nextcloud.enabled);
    document.getElementById("glob-nc-cmd").value = d.global_nextcloud.occ_cmd || "";
    const profMap = d.global_nextcloud.profiles || {};
    occProfileNames = Object.keys(profMap).sort();
    const lines = occProfileNames.map((k) => `${k}=${profMap[k]}`);
    const profArea = document.getElementById("glob-nc-profiles");
    if (profArea) profArea.value = lines.join("\n");
  }
  populateOccProfileSelect("adm-nc-profile", occProfileNames, document.getElementById("adm-nc-profile")?.value || "");

  document.getElementById("admin-disk-info").textContent = t("adm_disk_free")
    .replace("{free}", String(d.disk.free_gb || "?"))
    .replace("{total}", String(d.disk.total_gb || "?"))
    .replace("{cache}", String(d.mb_cache_count ?? 0));

  adminUsersByName = {};
  const usersWrap = document.getElementById("admin-users-wrap");
  const uTbl = buildAdminTable([
    t("adm_tbl_user"), t("adm_tbl_sso"), t("adm_tbl_active"), t("adm_tbl_dirs"),
    t("adm_tbl_occ"), t("adm_tbl_quota"), t("adm_tbl_pl"), t("adm_tbl_status"), t("adm_tbl_root"),
  ]);
  (d.users || []).forEach((u) => {
    adminUsersByName[String(u.username || "").toLowerCase()] = u;
    const st = u.storage || {};
    const tr = document.createElement("tr");
    tr.style.cursor = "pointer";
    [
      u.username + (u.is_admin ? " (A)" : "") + (appMode !== "downloaders_only" && !u.nd_external_id ? " [unbound]" : ""),
      u.sso_enabled ? "ON" : "OFF",
      u.service_active ? "ON" : "OFF",
      st.dirs_confirmed ? "OK" : "NO",
      st.nextcloud_enabled ? "ON" : "OFF",
      String(u.quota_gb) + "G",
      (() => { const ep = (u.playlist_params && u.playlist_params.effective) || {}; const cl = (u.playlist_params && u.playlist_params.clamped) || {}; return ep.total_tracks != null ? `${ep.total_tracks}${cl.total_tracks ? "*" : ""}/${ep.max_per_artist}${cl.max_per_artist ? "*" : ""}/${ep.local_pct}%${cl.local_pct ? "*" : ""}` : "-"; })(),
      u.last_run_status || "-",
      st.music_root || "-",
    ].forEach((val) => {
      const td = document.createElement("td");
      td.textContent = val;
      tr.appendChild(td);
    });
    tr.addEventListener("click", () => fillAdminUser(u, st, occProfileNames));
    uTbl.appendChild(tr);
  });
  usersWrap.replaceChildren(uTbl);

  const jobsWrap = document.getElementById("admin-jobs-wrap");
  const jTbl = buildAdminTable([t("adm_jobs_id"), t("adm_tbl_user"), t("lbl_aj_type"), t("adm_tbl_status"), t("adm_jobs_progress")]);
  (d.jobs || []).slice(0, 15).forEach((j) => {
    const tr = document.createElement("tr");
    [j.job_id, j.username, j.job_type, j.status, `${Math.round(Number(j.progress_pct || 0))}%`].forEach((val) => {
      const td = document.createElement("td");
      td.textContent = String(val || "");
      tr.appendChild(td);
    });
    jTbl.appendChild(tr);
  });
  jobsWrap.replaceChildren(jTbl);
}

function prefillAdminUserNcIfChecked() {
  if (!document.getElementById("adm-nc").checked) return;
  [
    ["adm-nc-m", "adm-mr"],
    ["adm-nc-d", "adm-dd"],
    ["adm-nc-v", "adm-vd"],
    ["adm-nc-va", "adm-vad"],
  ].forEach(([ncId, dirId]) => {
    const ncEl = document.getElementById(ncId);
    const dirEl = document.getElementById(dirId);
    if (ncEl && !ncEl.value.trim() && dirEl && dirEl.value.trim()) {
      ncEl.value = deriveNextcloudPath(dirEl.value, "");
    }
  });
}

document.getElementById("adm-nc").addEventListener("change", prefillAdminUserNcIfChecked);

document.getElementById("adm-u")?.addEventListener("input", (e) => {
  const bindRow = document.getElementById("adm-bind-nd-row");
  const ndIdInp = document.getElementById("adm-nd-id");
  const bindBtn = document.getElementById("btn-adm-bind-nd");
  if (!bindRow || !ndIdInp || !bindBtn || appMode === "downloaders_only") return;
  const uname = String(e.target?.value || "").trim().toLowerCase();
  const matched = uname ? adminUsersByName[uname] : null;
  if (matched) {
    bindRow.style.display = "";
    ndIdInp.value = matched.nd_external_id || "";
    ndIdInp.readOnly = Boolean(matched.nd_external_id);
    bindBtn.style.display = matched.nd_external_id ? "none" : "";
  } else {
    bindRow.style.display = uname ? "" : "none";
    ndIdInp.value = "";
    ndIdInp.readOnly = false;
    bindBtn.style.display = uname ? "" : "none";
  }
});

async function adminBindNavidromeId() {
  const uname = (document.getElementById("adm-u")?.value || "").trim();
  const ndId = (document.getElementById("adm-nd-id")?.value || "").trim();
  if (!uname || !ndId) {
    showToast(t("adm_nd_id_missing"), "warn");
    return;
  }
  const fd = new FormData();
  fd.append("username", uname);
  fd.append("nd_external_id", ndId);
  const res = await apiFetch("./api/admin/user/bind-nd-id", { method: "POST", body: fd });
  if (handleUnauthorized(res)) return;
  const d = await res.json().catch(() => ({}));
  if (!res.ok || !d.ok) {
    showToast(d.detail || "Bind failed", "err");
    return;
  }
  const ndInp = document.getElementById("adm-nd-id");
  const bindBtn = document.getElementById("btn-adm-bind-nd");
  if (ndInp) ndInp.readOnly = true;
  if (bindBtn) bindBtn.style.display = "none";
  showToast(`${t("adm_nd_id_bound")} ${uname} (${ndId})`, "ok");
  loadAdminOverview();
}

function fillAdminUser(u, st, occProfileNames = []) {
  document.getElementById("adm-u").value = u.username;
  const bindRow = document.getElementById("adm-bind-nd-row");
  const ndIdInp = document.getElementById("adm-nd-id");
  const bindBtn = document.getElementById("btn-adm-bind-nd");
  if (bindRow && ndIdInp && bindBtn) {
    if (appMode === "downloaders_only") {
      bindRow.style.display = "none";
    } else {
      bindRow.style.display = "";
      ndIdInp.value = u.nd_external_id || "";
      ndIdInp.readOnly = Boolean(u.nd_external_id);
      bindBtn.style.display = u.nd_external_id ? "none" : "";
    }
  }
  document.getElementById("adm-sso").checked = Boolean(u.sso_enabled);
  document.getElementById("adm-active").checked = Boolean(u.service_active);
  document.getElementById("adm-quota").value = u.quota_gb;
  prevAdminPlSet = {
    total: u.raw_pl_total_tracks != null,
    artist: u.raw_pl_max_per_artist != null,
    local: u.raw_pl_local_pct != null,
  };
  const _pt = document.getElementById("adm-pl-total"); if (_pt) _pt.value = u.raw_pl_total_tracks ?? "";
  const _pa = document.getElementById("adm-pl-artist"); if (_pa) _pa.value = u.raw_pl_max_per_artist ?? "";
  const _pl = document.getElementById("adm-pl-local"); if (_pl) _pl.value = u.raw_pl_local_pct ?? "";
  document.getElementById("adm-mr").value = st.music_root || "";
  const ndLibsEl = document.getElementById("adm-nd-libs-hint");
  if (ndLibsEl) {
    ndLibsEl.replaceChildren();
    const libs = Array.isArray(u.nd_libraries) ? u.nd_libraries : [];
    if (libs.length) {
      ndLibsEl.appendChild(document.createTextNode("Navidrome libraries: "));
      libs.forEach((lb) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "btn-retro btn-tonal";
        btn.style.cssText = "padding:1px 6px;font-size:10px;margin:2px;";
        btn.textContent = `${lb.name} (${lb.path})`;
        btn.addEventListener("click", () => {
          const base = String(lb.path || "").replace(/\/+$/, "");
          document.getElementById("adm-mr").value = base;
          if (!document.getElementById("adm-dd").value.trim()) document.getElementById("adm-dd").value = base + "/DailyDiscovery";
          if (!document.getElementById("adm-vd").value.trim()) document.getElementById("adm-vd").value = base + "/Various";
          if (!document.getElementById("adm-vad").value.trim()) document.getElementById("adm-vad").value = base + "/Various Albums";
        });
        ndLibsEl.appendChild(btn);
      });
    }
  }
  document.getElementById("adm-dd").value = st.discovery_dir || "";
  document.getElementById("adm-vd").value = st.various_dir || "";
  document.getElementById("adm-vad").value = st.various_albums_dir || "";
  document.getElementById("adm-nc").checked = Boolean(st.nextcloud_enabled);
  populateOccProfileSelect("adm-nc-profile", occProfileNames, st.nc_occ_profile || "");
  document.getElementById("adm-nc-m").value = st.nc_path_music || "";
  document.getElementById("adm-nc-d").value = st.nc_path_discovery || "";
  document.getElementById("adm-nc-v").value = st.nc_path_various || "";
  document.getElementById("adm-nc-va").value = st.nc_path_various_albums || "";
  const fSt = document.getElementById("adm-force-st");
  if (fSt) fSt.checked = false;
}

async function toggleDebugMode() {
  const fd = new FormData();
  fd.append("enabled", debugMode ? "0" : "1");
  const res = await apiFetch("./api/debug/toggle", { method: "POST", body: fd });
  if (handleUnauthorized(res)) return;
  debugMode = Boolean((await res.json()).debug_logging);
  document.getElementById("btn-debug-toggle").textContent = debugMode ? t("msg_debug_on") : t("msg_debug_off");
  refreshLogs(true);
}

async function runDiagnostics() {
  const res = await apiFetch("./api/debug/diagnostics");
  if (handleUnauthorized(res)) return;
  const el = document.getElementById("diag-out");
  el.style.display = "block";
  el.textContent = (await res.json()).report || "";
}

// --- Forms ---
document.getElementById("loginForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const errEl = document.getElementById("login-err");
  const passEl = document.getElementById("nd-pass");
  errEl.textContent = "";
  const fd = new FormData(e.target);
  const uVal = String(fd.get("username") || "").trim();
  const pVal = String(fd.get("password") || "");
  if (!uVal || !pVal) {
    errEl.textContent = t("login_empty_fields");
    return;
  }
  passEl.value = "";
  const res = await fetch("./api/auth/login", { method: "POST", body: fd, credentials: "same-origin" });
  const data = await res.json().catch(() => ({}));
  if (!res.ok || !data.ok) {
    errEl.textContent = formatApiError(data.detail, t("login_failed"));
    return;
  }
  cachedCsrfToken = data.csrf_token || "";
  await checkAuthAndBoot();
});

document.getElementById("reauthForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const fd = new FormData(e.target);
  document.getElementById("reauth-pass").value = "";
  const res = await apiFetch("./api/navidrome/reauth", { method: "POST", body: fd });
  if (handleUnauthorized(res)) return;
  const data = await res.json().catch(() => ({}));
  if (!res.ok || !data.ok) {
    showToast(data.detail || t("login_failed"), "err");
    return;
  }
  document.getElementById("reauth-banner").style.display = "none";
  loadConfig();
});

document.getElementById("localPwdForm")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const oldEl = document.getElementById("lp-old");
  const newEl = document.getElementById("lp-new");
  const confEl = document.getElementById("lp-conf");
  if (newEl.value !== confEl.value) {
    showToast(t("pwd_mismatch"), "warn");
    return;
  }
  const fd = new FormData();
  fd.append("old_password", oldEl.value);
  fd.append("new_password", newEl.value);
  oldEl.value = "";
  newEl.value = "";
  confEl.value = "";
  const res = await apiFetch("./api/auth/change-password", { method: "POST", body: fd });
  if (handleUnauthorized(res)) return;
  const d = await res.json().catch(() => ({}));
  if (!res.ok || !d.ok) {
    showToast(d.detail || "Error", "err");
    return;
  }
  if (d.csrf_token) {
    cachedCsrfToken = d.csrf_token;
  }
  showToast(t("pwd_changed"), "ok");
  await checkAuthAndBoot();
});

document.getElementById("localUserForm")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const fd = new FormData(e.target);
  fd.set("is_admin", "1");
  document.getElementById("lu-pass").value = "";
  const res = await apiFetch("./api/admin/local-users", { method: "POST", body: fd });
  if (handleUnauthorized(res)) return;
  const d = await res.json().catch(() => ({}));
  showToast(d.ok ? t("msg_local_admin_saved") : (d.detail || t("msg_err_generic")), res.ok && d.ok ? "ok" : "err");
  loadLocalUsersAdmin();
});

let dlPolicyConfirmedOnce = false;

function isYandexPlaylistSubmission(providerVal, urlVal) {
  const u = String(urlVal || "").trim();
  const isYm = providerVal === "yamdl" || (providerVal === "auto" && /^https:\/\/music\.yandex\.(?:ru|com|by|kz)\//i.test(u));
  return isYm && /\/playlists\/[^/?#]+/i.test(u);
}

function openLosslessPolicyModal() {
  const modal = document.getElementById("lossless-policy-modal");
  const back = document.getElementById("lossless-policy-backdrop");
  if (!modal || !back) return false;
  hideHelpPopover();
  modal.classList.add("open");
  back.classList.add("open");
  modal.setAttribute("aria-hidden", "false");
  back.setAttribute("aria-hidden", "false");
  return true;
}

function closeLosslessPolicyModal() {
  const modal = document.getElementById("lossless-policy-modal");
  const back = document.getElementById("lossless-policy-backdrop");
  if (!modal || !back) return;
  modal.classList.remove("open");
  back.classList.remove("open");
  modal.setAttribute("aria-hidden", "true");
  back.setAttribute("aria-hidden", "true");
}

function submitDlFormWithPolicy(policy) {
  const polInput = document.getElementById("dl-lossless-policy");
  if (polInput) polInput.value = policy;
  dlPolicyConfirmedOnce = true;
  closeLosslessPolicyModal();
  document.getElementById("dlForm")?.dispatchEvent(new Event("submit", { cancelable: true }));
}

document.getElementById("dlForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const provVal = document.getElementById("dl-provider")?.value || "auto";
  const urlVal = document.getElementById("tidal-url")?.value || "";
  const polInput = document.getElementById("dl-lossless-policy");

  if (!dlPolicyConfirmedOnce && yamdlLossyPolicy === "auto" && isYandexPlaylistSubmission(provVal, urlVal)) {
    if (openLosslessPolicyModal()) return;
  }
  dlPolicyConfirmedOnce = false;
  const fd = new FormData(e.target);
  if (polInput) polInput.value = "ask";

  const res = await apiFetch("./api/tidal/download", { method: "POST", body: fd });
  if (handleUnauthorized(res)) return;
  const data = await res.json().catch(() => ({}));
  if (!res.ok || !data.ok) {
    showToast(data.message || data.detail || t("err_start"), "err");
    return;
  }
  dismissedJobIds.delete(data.job_id);
  await pollUnifiedJobs();
  refreshLogs(true, true);
});

document.getElementById("profileForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const fd = new FormData(e.target);
  if (!document.getElementById("prof-active").checked) fd.set("service_active", "0");
  if (!document.getElementById("prof-weekly").checked) fd.set("weekly_playlists_enabled", "0");
  const wdlChk = document.getElementById("prof-weekly-dl");
  if (wdlChk && !wdlChk.checked) fd.set("weekly_download_missing", "0");
  document.getElementById("prof-lb-token").value = "";
  const res = await apiFetch("./api/user/profile", { method: "POST", body: fd });
  if (handleUnauthorized(res)) return;
  const data = await res.json().catch(() => ({}));
  if (res.ok && data.ok) {
    const _lbS = document.getElementById("lb-token-status");
    if (_lbS) { _lbS.removeAttribute("data-verified"); _lbS.textContent = ""; }
  }
  showToast(data.ok ? t("msg_profile_saved") : (data.detail || "Error"), res.ok && data.ok ? "ok" : "err");
  loadConfig();
});

document.getElementById("storageForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!(await openUiConfirm(t("confirm_setup_storage"), { danger: false }))) return;
  const ncChecked = document.getElementById("st-nc").checked;
  if (ncChecked) prefillNextcloudFieldsIfChecked();
  const fd = new FormData(e.target);
  if (!ncChecked) fd.set("nextcloud_enabled", "0");
  const submitBtn = document.getElementById("btn-confirm-storage");
  submitBtn.disabled = true;
  renderStorageProgress({ status: "running", step: "validating", percent: 12, completed: [] }, ncChecked);

  const pollTimer = setInterval(async () => {
    try {
      const pr = await apiFetch("./api/user/storage/progress");
      if (pr.ok) {
        const pst = await pr.json();
        if (pst.status && pst.status !== "idle") renderStorageProgress(pst, ncChecked);
      }
    } catch (_) {}
  }, 250);

  try {
    const res = await apiFetch("./api/user/storage/confirm", { method: "POST", body: fd });
    if (handleUnauthorized(res)) return;
    const data = await res.json().catch(() => ({}));
    clearInterval(pollTimer);
    if (res.ok && data.ok) {
      const doneSteps = ["validating", "creating_dirs", "setting_perms"];
      if (ncChecked) doneSteps.push("scanning_nc");
      doneSteps.push("saving_db");
      renderStorageProgress({ status: "done", step: "done", percent: 100, completed: doneSteps, detail: data.message || "" }, ncChecked);
      loadConfig();
    } else {
      const prFinal = await apiFetch("./api/user/storage/progress").then((r) => r.json()).catch(() => ({}));
      renderStorageProgress({
        status: "error",
        step: prFinal.step || "validating",
        percent: 100,
        completed: prFinal.completed || [],
        detail: data.detail || data.message || "Error",
      }, ncChecked);
    }
  } finally {
    clearInterval(pollTimer);
    submitBtn.disabled = false;
  }
});

document.getElementById("pl-local-pct")?.addEventListener("input", updatePlaylistRatioReadout);
document.getElementById("pl-total-tracks")?.addEventListener("input", updatePlaylistRatioReadout);
document.getElementById("pl-enhance-uniq")?.addEventListener("change", updatePlaylistRatioReadout);

document.getElementById("plParamsForm")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const fd = new FormData(e.target);
  fd.set("enhance_uniqueness", document.getElementById("pl-enhance-uniq")?.checked ? "1" : "0");
  const res = await apiFetch("./api/user/playlist-settings", { method: "POST", body: fd });
  if (handleUnauthorized(res)) return;
  const data = await res.json().catch(() => ({}));
  if (!res.ok || !data.ok) {
    showToast(data.detail || "Error", "err");
    return;
  }
  if (data.playlist_params) renderUserPlaylistParams(data.playlist_params, false);
  showToast(t("pl_params_saved"), "ok");
});

document.getElementById("adminPlScheduleForm")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const fd = new FormData(e.target);
  if (!document.getElementById("gl-sched-en").checked) fd.set("auto_enabled", "0");
  const res = await apiFetch("./api/admin/playlist-schedule", { method: "POST", body: fd });
  if (handleUnauthorized(res)) return;
  const data = await res.json().catch(() => ({}));
  if (!res.ok || !data.ok) {
    showToast(data.detail || "Error", "err");
    return;
  }
  if (data.playlist_schedule) renderPlaylistSchedule(data.playlist_schedule, false);
  showToast(t("sched_saved"), "ok");
});

document.getElementById("adminPlLimitsForm")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const res = await apiFetch("./api/admin/playlist-limits", { method: "POST", body: new FormData(e.target) });
  if (handleUnauthorized(res)) return;
  const data = await res.json().catch(() => ({}));
  if (!res.ok || !data.ok) {
    showToast(data.detail || "Error", "err");
    return;
  }
  showToast(t("gl_limits_saved"), "ok");
  loadAdminOverview();
  loadConfig({ preserveForms: true });
});

let lastDedupProbe = null;

function syncDedupFormVisibility() {
  const crossOn = Boolean(document.getElementById("dd-cross-en")?.checked);
  const linksOn = Boolean(document.getElementById("dd-space-saving")?.checked);
  const linkRow = document.getElementById("dd-space-saving-row");
  const modeRow = document.getElementById("dd-mode-row");
  const modeSel = document.getElementById("dd-link-mode");
  if (linkRow) linkRow.style.display = crossOn ? "" : "none";
  if (modeRow) modeRow.style.display = (crossOn && linksOn) ? "" : "none";
  if (modeSel) {
    const rfOpt = modeSel.querySelector('option[value="reflink"]');
    const rfOk = Boolean(lastDedupProbe && lastDedupProbe.reflink_supported);
    if (rfOpt) {
      rfOpt.disabled = !rfOk;
      if (!rfOk && modeSel.value === "reflink") modeSel.value = "hardlink";
    }
  }
}

function renderAdminDedupSettings(ds) {
  if (!ds) return;
  lastDedupProbe = ds.fs_probe || null;
  const crossEl = document.getElementById("dd-cross-en");
  const linksEl = document.getElementById("dd-space-saving");
  const modeEl = document.getElementById("dd-link-mode");
  const infoEl = document.getElementById("dd-fs-probe-info");
  if (crossEl) crossEl.checked = Boolean(ds.dedup_cross_user);
  if (linksEl) linksEl.checked = Boolean(ds.space_saving_links);
  if (modeEl && (ds.mode === "hardlink" || ds.mode === "reflink")) modeEl.value = ds.mode;
  syncDedupFormVisibility();
  if (infoEl) {
    const parts = [];
    if (ds.dedup_cross_user && !ds.space_saving_links) parts.push(t("dedup_copy_note"));
    if (lastDedupProbe) {
      parts.push(lastDedupProbe.reflink_supported ? t("dedup_fs_ok") : t("dedup_fs_no"));
      if (lastDedupProbe.cross_device_roots) parts.push(t("dedup_cross_dev_note"));
      const mList = Array.isArray(lastDedupProbe.mounts) ? lastDedupProbe.mounts : [];
      if (mList.length) parts.push(mList.map((m) => `${m.path}: ${m.supported ? "reflink OK" : m.reason}`).join(" • "));
    }
    infoEl.textContent = parts.join(" | ");
  }
}

document.getElementById("dd-cross-en")?.addEventListener("change", syncDedupFormVisibility);
document.getElementById("dd-space-saving")?.addEventListener("change", syncDedupFormVisibility);

async function triggerAdminDedupProbe() {
  const res = await apiFetch("./api/admin/dedup-settings/probe", { method: "POST" });
  if (handleUnauthorized(res)) return;
  const d = await res.json().catch(() => ({}));
  if (!res.ok || !d.ok) {
    showToast(d.detail || "Probe failed", "err");
    return;
  }
  renderAdminDedupSettings(d.dedup_settings);
}

document.getElementById("adminProxyPolicyForm")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const fd = new FormData();
  fd.set("allow_private", document.getElementById("adm-allow-priv-proxy")?.checked ? "1" : "0");
  const res = await apiFetch("./api/admin/proxy-policy", { method: "POST", body: fd });
  if (handleUnauthorized(res)) return;
  const d = await res.json().catch(() => ({}));
  if (!res.ok || !d.ok) {
    showToast(d.detail || "Error", "err");
    return;
  }
  showToast(t("proxy_policy_saved"), "ok");
});

document.getElementById("adminDedupForm")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const fd = new FormData();
  const crossOn = Boolean(document.getElementById("dd-cross-en")?.checked);
  const linksOn = Boolean(document.getElementById("dd-space-saving")?.checked);
  const modeVal = (crossOn && linksOn) ? (document.getElementById("dd-link-mode")?.value || "hardlink") : "copy";
  fd.set("dedup_cross_user", crossOn ? "1" : "0");
  fd.set("space_saving_links", (crossOn && linksOn) ? "1" : "0");
  fd.set("mode", modeVal);
  const res = await apiFetch("./api/admin/dedup-settings", { method: "POST", body: fd });
  if (handleUnauthorized(res)) return;
  const d = await res.json().catch(() => ({}));
  if (!res.ok || !d.ok) {
    showToast(d.detail || "Error", "err");
    return;
  }
  renderAdminDedupSettings(d.dedup_settings);
  showToast(t("dedup_saved"), "ok");
});

document.getElementById("adminJobsRetentionForm")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const res = await apiFetch("./api/admin/jobs-retention", { method: "POST", body: new FormData(e.target) });
  if (handleUnauthorized(res)) return;
  const data = await res.json().catch(() => ({}));
  if (!res.ok || !data.ok) {
    showToast(data.detail || "Error", "err");
    return;
  }
  showToast(t("jr_saved"), "ok");
  loadAdminOverview();
});

function renderAdminYtdlp(st, lim) {
  const stEl = document.getElementById("admin-ytdlp-status");
  if (stEl && st) {
    const ver = st.current_version || (st.installed ? t("ytl_st_installed") : t("ytl_st_not_installed"));
    const lat = st.latest_version ? ` → ${t("ytl_st_latest")}: ${st.latest_version}` : "";
    const chk = st.checked_at ? new Date(st.checked_at * 1000).toLocaleString() : t("sched_never");
    const gpgTxt = st.gpg_verified ? t("ytl_st_gpg_ok") : `${t("ytl_st_gpg_lbl")}: ${st.gpg_note || t("ytl_st_not_verified")}`;
    const jsTxt = st.js_runtime ? `JS: ${st.js_runtime}` : "JS: missing!";
    const ytmTxt = `ytmusicapi: ${st.ytmusicapi_ready ? "OK" : "missing"}`;
    const lines = [
      `${t("ytl_st_binary")}: ${st.installed ? "OK" : "MISSING"} (${ver}${lat}) • ${t("ytl_st_status")}: ${st.status || "idle"}${st.trigger_pending ? " " + t("ytl_st_pending") : ""}`,
      `${gpgTxt} • ${jsTxt} • ${ytmTxt} • ${t("ytl_st_checked")}: ${chk}`,
    ];
    if (st.sha256) lines.push(`SHA-256: ${String(st.sha256).slice(0, 16)}...`);
    if (st.error) lines.push(`⚠ ${st.error}`);
    stEl.textContent = lines.join("\n");
  }
  if (lim) {
    const vEl = document.getElementById("ytl-video-mb"); if (vEl && document.activeElement !== vEl) vEl.value = lim.max_video_mb;
    const aEl = document.getElementById("ytl-audio-mb"); if (aEl && document.activeElement !== aEl) aEl.value = lim.max_audio_mb;
    const pEl = document.getElementById("ytl-pl-items"); if (pEl && document.activeElement !== pEl) pEl.value = lim.max_playlist_items;
  }
}

async function refreshAdminYtdlpStatus() {
  if (!isAuthed || !isAdmin) return;
  const res = await apiFetch("./api/admin/ytdlp/status");
  if (handleUnauthorized(res) || !res.ok) return;
  const d = await res.json().catch(() => ({}));
  renderAdminYtdlp(d.status || null, d.limits || null);
}

async function triggerAdminYtdlpUpdate() {
  const btn = document.getElementById("btn-ytdlp-update");
  if (btn) btn.disabled = true;
  try {
    const res = await apiFetch("./api/admin/ytdlp/update", { method: "POST" });
    if (handleUnauthorized(res)) return;
    const d = await res.json().catch(() => ({}));
    if (!res.ok || !d.ok) {
      showToast(d.detail || "Error", "err");
      return;
    }
    if (d.status) renderAdminYtdlp(d.status, null);
    showToast(d.already_pending ? t("ytl_upd_pending") : t("ytl_upd_triggered"), "info");
    setTimeout(refreshAdminYtdlpStatus, 3000);
    setTimeout(refreshAdminYtdlpStatus, 8000);
  } finally {
    if (btn) btn.disabled = false;
  }
}

document.getElementById("adminYtdlpLimitsForm")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const res = await apiFetch("./api/admin/ytdlp/limits", { method: "POST", body: new FormData(e.target) });
  if (handleUnauthorized(res)) return;
  const data = await res.json().catch(() => ({}));
  if (!res.ok || !data.ok) {
    showToast(data.detail || "Error", "err");
    return;
  }
  renderAdminYtdlp(null, data.limits || null);
  showToast(t("ytl_limits_saved"), "ok");
});

document.getElementById("adminZipLimitsForm")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const res = await apiFetch("./api/admin/zip-limits", { method: "POST", body: new FormData(e.target) });
  if (handleUnauthorized(res)) return;
  const data = await res.json().catch(() => ({}));
  if (!res.ok || !data.ok) {
    showToast(data.detail || "Error", "err");
    return;
  }
  showToast(t("zip_limits_saved"), "ok");
  loadAdminOverview();
});

document.getElementById("prefetchForm")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const res = await apiFetch("./api/admin/prefetch", { method: "POST", body: new FormData(e.target) });
  if (handleUnauthorized(res)) return;
  const data = await res.json().catch(() => ({}));
  if (!res.ok || !data.ok) {
    showToast(data.detail || "Error", "err");
    return;
  }
  if (data.mb_prefetch) renderAdminPrefetchStatus(data.mb_prefetch);
  showToast(t("pf_saved"), "ok");
});

document.getElementById("globalNcForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const fd = new FormData(e.target);
  if (!document.getElementById("glob-nc-en").checked) fd.set("enabled", "0");
  const profObj = {};
  (document.getElementById("glob-nc-profiles")?.value || "").split(/\r?\n/).forEach((ln) => {
    const idx = ln.indexOf("=");
    if (idx > 0) {
      const k = ln.slice(0, idx).trim();
      const v = ln.slice(idx + 1).trim();
      if (k && v) profObj[k] = v;
    }
  });
  fd.set("profiles_json", JSON.stringify(profObj));
  const res = await apiFetch("./api/admin/nextcloud/global", { method: "POST", body: fd });
  if (handleUnauthorized(res)) return;
  const data = await res.json().catch(() => ({}));
  if (data.ok) {
    const warns = Array.isArray(data.warnings) && data.warnings.length ? "\n\n⚠ " + data.warnings.join("\n⚠ ") : "";
    showToast(t("msg_global_nc_saved") + warns, warns ? "warn" : "ok");
  } else {
    showToast(data.detail || "Error", "err");
  }
  loadConfig();
  loadAdminOverview();
});

document.getElementById("adminUserForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const targetUser = (document.getElementById("adm-u")?.value || "").trim();
  const prevUser = adminUsersByName[targetUser.toLowerCase()];
  const ssoChecked = Boolean(document.getElementById("adm-sso")?.checked);
  if (prevUser && prevUser.sso_enabled && !ssoChecked) {
    const confirmed = await openUiConfirm(
      t("sso_disable_confirm").replace("{user}", targetUser),
      { danger: true },
    );
    if (!confirmed) return;
  }
  if (document.getElementById("adm-nc").checked) prefillAdminUserNcIfChecked();
  const fd = new FormData(e.target);
  if (!ssoChecked) fd.set("sso_enabled", "0");
  if (!document.getElementById("adm-active").checked) fd.set("service_active", "0");
  if (!document.getElementById("adm-nc").checked) fd.set("nextcloud_enabled", "0");
  fd.set("force_setup_storage", document.getElementById("adm-force-st")?.checked ? "1" : "0");
  ["music_root", "discovery_dir", "various_dir", "various_albums_dir"].forEach((k) => {
    if (!String(fd.get(k) || "").trim()) fd.delete(k);
  });
  [
    ["pl_total_tracks", prevAdminPlSet.total],
    ["pl_max_per_artist", prevAdminPlSet.artist],
    ["pl_local_pct", prevAdminPlSet.local],
  ].forEach(([k, wasSet]) => {
    if (!String(fd.get(k) || "").trim()) {
      if (wasSet) fd.set(k, "default");
      else fd.delete(k);
    }
  });
  const res = await apiFetch("./api/admin/user", { method: "POST", body: fd });
  if (handleUnauthorized(res)) return;
  const data = await res.json().catch(() => ({}));
  if (res.ok && data.ok && data.sso_report) {
    const sr = data.sso_report;
    const msg = t("sso_disable_summary")
      .replace("{user}", targetUser)
      .replace("{total}", String(sr.total ?? 0))
      .replace("{pair}", String(sr.revoked_pairing_tokens ?? 0));
    showToast(msg, "warn", 7500);
  } else {
    showToast(data.ok ? t("msg_user_updated") : (data.detail || "Error"), res.ok && data.ok ? "ok" : "err");
  }
  loadAdminOverview();
  loadConfig({ preserveForms: true });
});

document.getElementById("login-submit-btn").disabled = false;
document.getElementById("reauth-submit-btn").disabled = false;
const _gamdlApiForm = document.getElementById("gamdlApiForm");
if (_gamdlApiForm) {
  _gamdlApiForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const passEl = document.getElementById("gamdl-password");
    const fd = new FormData(e.target);
    if (!document.getElementById("gamdl-reset-device").checked) fd.set("reset_device", "0");
    passEl.value = "";
    const res = await apiFetch("./api/providers/gamdl/auth/session/start", { method: "POST", body: fd });
    if (handleUnauthorized(res)) return;
    const st = await res.json().catch(() => ({}));
    renderGamdlApiStatus(st);
    if (!st.done) pollGamdlApiAuth();
    else if (st.ok) loadConfig({ preserveForms: true });
  });
  const _gamdlApiBtn = document.getElementById("gamdl-api-submit");
  if (_gamdlApiBtn) _gamdlApiBtn.disabled = false;
  document.getElementById("gamdl-2fa-code")?.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter") { ev.preventDefault(); submitGamdl2fa(); }
  });
}

async function copyLogs() {
  const text = document.getElementById("logs").textContent || "";
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
    } else {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      document.body.removeChild(ta);
    }
    document.getElementById("log-status").textContent = t("log_copied");
  } catch (e) {
    showToast(t("log_copy_err"), "err");
  }
}

function downloadLogs() {
  const blob = new Blob([document.getElementById("logs").textContent || ""], { type: "text/plain;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "daily_discovery.log";
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

// --- Retro XP Window Dragging & Persistence ---
const WIN_POS_KEY = "dd_win_pos";

function saveWindowPositions() {
  if (currentTheme !== "retro") return;
  const pos = {};
  WINDOW_IDS.forEach((id) => {
    const el = document.getElementById(id);
    if (el && el.style.left && el.style.top) {
      pos[id] = { left: parseInt(el.style.left, 10) || 0, top: parseInt(el.style.top, 10) || 0 };
    }
  });
  try {
    localStorage.setItem(WIN_POS_KEY, JSON.stringify(pos));
  } catch (e) {}
}

function restoreWindowPositions() {
  if (currentTheme !== "retro" || window.innerWidth <= 720) return;
  let pos = {};
  try {
    pos = JSON.parse(localStorage.getItem(WIN_POS_KEY) || "{}");
  } catch (e) {}
  WINDOW_IDS.forEach((id) => {
    const el = document.getElementById(id);
    if (!el) return;
    const saved = pos[id];
    const maxX = Math.max(0, window.innerWidth - (el.offsetWidth || 640));
    const maxY = Math.max(0, window.innerHeight - (el.offsetHeight || 250) - 30);
    if (saved) {
      el.style.left = Math.max(0, Math.min(Number(saved.left) || 0, maxX)) + "px";
      el.style.top = Math.max(0, Math.min(Number(saved.top) || 0, maxY)) + "px";
    } else {
      const rect = el.getBoundingClientRect();
      if (rect.right > window.innerWidth || rect.bottom > (window.innerHeight - 30)) {
        el.style.left = Math.max(0, Math.min(rect.left, maxX)) + "px";
        el.style.top = Math.max(0, Math.min(rect.top, maxY)) + "px";
      }
    }
  });
}

let activeDrag = null;
let dragOffsetX = 0;
let dragOffsetY = 0;

document.querySelectorAll(".window-header").forEach((header) => {
  header.addEventListener("mousedown", (e) => {
    if (currentTheme !== "retro" || e.target.classList.contains("win-btn") || window.innerWidth <= 720) return;
    const winId = header.getAttribute("data-target");
    const win = document.getElementById(winId);
    if (!win) return;
    focusWindow(winId);
    const rect = win.getBoundingClientRect();
    activeDrag = win;
    dragOffsetX = e.clientX - rect.left;
    dragOffsetY = e.clientY - rect.top;
  });
});

document.addEventListener("mousemove", (e) => {
  if (!activeDrag || currentTheme !== "retro") return;
  const maxX = Math.max(0, window.innerWidth - activeDrag.offsetWidth);
  const maxY = Math.max(0, window.innerHeight - activeDrag.offsetHeight - 30);
  activeDrag.style.left = Math.max(0, Math.min(e.clientX - dragOffsetX, maxX)) + "px";
  activeDrag.style.top = Math.max(0, Math.min(e.clientY - dragOffsetY, maxY)) + "px";
});

document.addEventListener("mouseup", () => {
  if (activeDrag) {
    activeDrag = null;
    saveWindowPositions();
  }
});

window.addEventListener("resize", restoreWindowPositions);

function updateClock() {
  const now = new Date();
  const clkTxt = String(now.getHours()).padStart(2, "0") + ":" + String(now.getMinutes()).padStart(2, "0");
  document.getElementById("tray-clock").textContent = clkTxt;
  const mClk = document.getElementById("mobile-clock"); if (mClk) mClk.textContent = clkTxt;
  updateLiveStatus();
}

try {
  setTheme(localStorage.getItem("dd_theme") || "retro", false);
} catch (e) {
  setTheme("retro", false);
}
setLanguage(detectLanguage(), false);
setInterval(updateClock, 1000);
updateClock();
checkAuthAndBoot();
setInterval(() => refreshLogs(false), 2000);
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && isAuthed) {
    const chk = document.getElementById("autoRefresh");
    if (chk && chk.checked && autoRefreshUntilTs > Date.now()) {
      refreshLogs(true);
    } else if (Date.now() >= jobsPollBackoffUntil) {
      pollUnifiedJobs();
    }
  }
});

// ==========================================================================
// LOSSLESS -> LOSSY CONFIRMATION HELPERS
// ==========================================================================
async function confirmLossyJob(jobId) {
  const res = await apiFetch("./api/jobs/" + encodeURIComponent(jobId) + "/confirm-lossy", { method: "POST" });
  if (handleUnauthorized(res)) return;
  const d = await res.json().catch(() => ({}));
  if (!res.ok || !d.ok) {
    showToast(d.detail || "Failed to confirm lossy download", "err");
    return;
  }
  dismissedJobIds.delete(jobId);
  await pollUnifiedJobs();
  refreshLogs(true, true);
}

async function cancelAndRemoveJob(jobId) {
  const res = await apiFetch("./api/jobs/" + encodeURIComponent(jobId) + "/cancel?remove=1", { method: "POST" });
  if (handleUnauthorized(res)) return;
  const d = await res.json().catch(() => ({}));
  if (!res.ok) {
    showToast(d.detail || "Cancel failed", "err");
    return;
  }
  dismissedJobIds.add(jobId);
  await pollUnifiedJobs();
}

// ==========================================================================
// YANDEX MUSIC PERSONAL PROXY
// ==========================================================================

// ==========================================================================
// DOWNLOADER PRIORITY SLOTS (Smart Swap & Exclude)
// ==========================================================================
function syncInstalledProviderVisibility(availMap, provList) {
  const anyAvail = (installedProviders.length > 0);
  const noneNotice = document.getElementById("providers-none-notice");
  if (noneNotice) noneNotice.style.display = anyAvail ? "none" : "";

  document.querySelectorAll("[data-provider]").forEach((el) => {
    const p = el.getAttribute("data-provider");
    if (!p) return;
    el.style.display = availMap[p] ? "" : "none";
  });

  const filterSelectOptions = (selId, keepAuto) => {
    const sel = document.getElementById(selId);
    if (!sel) return;
    let firstVis = "";
    Array.from(sel.options).forEach((opt) => {
      if (keepAuto && opt.value === "auto") {
        opt.hidden = false;
        opt.disabled = false;
        return;
      }
      const vis = Boolean(availMap[opt.value]);
      opt.hidden = !vis;
      opt.disabled = !vis;
      if (vis && !firstVis) firstVis = opt.value;
    });
    const curOpt = sel.options[sel.selectedIndex];
    if (!curOpt || curOpt.disabled) {
      sel.value = keepAuto ? "auto" : (firstVis || "");
    }
  };
  filterSelectOptions("search-provider", false);
  filterSelectOptions("dl-provider", true);
  syncSearchStorefrontVisibility();
  syncDlVideoModeVisibility();
}

function renderProviderPrioritySlots(prioList, preserveInputs = false) {
  const hidden = document.getElementById("prof-prio");
  if (!hidden) return;
  const avail = installedProviders.length ? installedProviders : [];
  const valid = ["yadal", "yamdl", "gamdl", "deezer", "qobuz", "ytdlp"];
  const clean = (prioList || []).filter((p) => valid.includes(p) && avail.includes(p));
  if (!preserveInputs) {
    hidden.value = clean.length ? clean.join(",") : "none";
  }

  const slotCount = Math.max(1, Math.min(6, avail.length || 1));
  for (let idx = 1; idx <= 6; idx++) {
    const row = document.getElementById("prio-row-" + idx);
    const sel = document.getElementById("prio-slot-" + idx);
    if (!row || !sel) continue;
    if (idx > slotCount) {
      row.style.display = "none";
      sel.replaceChildren();
      continue;
    }
    row.style.display = "";
    const prevVal = sel.value;
    sel.replaceChildren();
    avail.forEach((pname) => {
      const opt = document.createElement("option");
      opt.value = pname;
      opt.textContent = PROVIDER_LABELS[pname] || pname;
      sel.appendChild(opt);
    });
    const noneOpt = document.createElement("option");
    noneOpt.value = "none";
    noneOpt.textContent = t("opt_prio_none");
    sel.appendChild(noneOpt);

    if (!preserveInputs) {
      sel.value = clean[idx - 1] || "none";
    } else if (avail.includes(prevVal) || prevVal === "none") {
      sel.value = prevVal;
    } else {
      sel.value = "none";
    }
  }
}

function onPrioritySlotChange(changedEl) {
  const hidden = document.getElementById("prof-prio");
  if (!hidden || !changedEl) return;
  const slots = [];
  for (let idx = 1; idx <= 6; idx++) {
    const row = document.getElementById("prio-row-" + idx);
    const sel = document.getElementById("prio-slot-" + idx);
    if (row && sel && row.style.display !== "none") slots.push(sel);
  }
  const changedVal = changedEl.value;
  if (changedVal !== "none") {
    slots.forEach((s) => {
      if (s !== changedEl && s.value === changedVal) {
        s.value = "none";
      }
    });
  }
  const active = slots.map((s) => s.value).filter((v) => v && v !== "none");
  hidden.value = active.length ? active.join(",") : "none";
}

function syncDlVideoModeVisibility() {
  const provSel = document.getElementById("dl-provider");
  const urlInp = document.getElementById("tidal-url");
  const wrap = document.getElementById("dl-ytdlp-media-wrap");
  const modeSel = document.getElementById("dl-media-mode");
  const contRow = document.getElementById("dl-video-container-row");
  const targetSel = document.getElementById("tidal-target");
  if (!wrap || !modeSel || !targetSel) return;

  const pVal = provSel ? provSel.value : "auto";
  const uVal = (urlInp ? urlInp.value : "").trim().toLowerCase();
  const isYtVideoUrl = /^https:\/\/(?:(?:www|m)\.)?(?:youtube\.com|youtu\.be)\//i.test(uVal);
  const isYtMusicUrl = /^https:\/\/music\.youtube\.com\//i.test(uVal);
  const showWrap = (pVal === "ytdlp") || (pVal === "auto" && (isYtVideoUrl || isYtMusicUrl));
  wrap.style.display = showWrap ? "" : "none";
  if (!showWrap) {
    modeSel.value = "audio";
  }

  const isVideo = showWrap && modeSel.value !== "audio";
  if (contRow) contRow.style.display = (showWrap && modeSel.value === "video_remux") ? "" : "none";
  Array.from(targetSel.options).forEach((opt) => {
    if (opt.value === "direct") {
      opt.disabled = !isVideo;
      opt.hidden = !isVideo;
      opt.style.display = isVideo ? "" : "none";
      if (isVideo) {
        opt.textContent = (modeSel.value === "video_remux")
          ? t("opt_direct_single_video")
          : t("opt_direct_separate_video");
      }
    } else if (opt.value !== "zip") {
      opt.disabled = isVideo;
      opt.hidden = isVideo;
    }
  });
  const zipOpt = targetSel.querySelector('option[value="zip"]');
  if (zipOpt) {
    zipOpt.textContent = isVideo ? t("opt_zip_force") : t("opt_zip");
  }
  if (isVideo && targetSel.value !== "direct" && targetSel.value !== "zip") {
    targetSel.value = "direct";
  } else if (!isVideo && targetSel.value === "direct") {
    targetSel.value = "various";
  }
}

document.getElementById("dl-provider")?.addEventListener("change", syncDlVideoModeVisibility);
document.getElementById("tidal-url")?.addEventListener("input", syncDlVideoModeVisibility);
document.getElementById("dl-media-mode")?.addEventListener("change", syncDlVideoModeVisibility);

function renderYamdlLossyStatus(pol, info = null) {
  const el = document.getElementById("yamdl-lossy-status");
  if (!el) return;
  const key = pol === "yes" ? "opt_yamdl_lossy_yes" : (pol === "no" ? "opt_yamdl_lossy_no" : "opt_yamdl_lossy_auto");
  let msg = `${t("yamdl_lossy_saved")} ${t(key)}`;
  if (info && info.probe_ready === false) msg += " • " + t("yamdl_probe_missing");
  else if (info && info.tag_ready === false) msg += " • " + t("yamdl_tag_missing");
  el.textContent = msg;
}

document.getElementById("yamdlLossyPolicyForm")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const fd = new FormData(e.target);
  const res = await apiFetch("./api/providers/yamdl/lossy-policy", { method: "POST", body: fd });
  if (handleUnauthorized(res)) return;
  const d = await res.json().catch(() => ({}));
  if (!res.ok || !d.ok) {
    showToast(d.detail || "Error", "err");
    return;
  }
  yamdlLossyPolicy = d.policy || "auto";
  renderYamdlLossyStatus(yamdlLossyPolicy);
});

function renderYamdlProxyStatus(info) {
  const el = document.getElementById("yamdl-proxy-status");
  if (!el) return;
  if (info && info.proxy_blocked_by_policy) {
    const base = (info.has_proxy && info.proxy_masked)
      ? `${t("yamdl_proxy_saved")} ${info.proxy_masked} • `
      : "";
    el.textContent = base + t("yamdl_proxy_blocked_policy");
    return;
  }
  if (info && info.has_proxy && info.proxy_masked) {
    el.textContent = `${t("yamdl_proxy_saved")} ${info.proxy_masked}`;
  } else {
    el.textContent = t("yamdl_proxy_none");
  }
}

document.getElementById("yamdlProxyForm")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const inp = document.getElementById("yamdl-proxy-input");
  const fd = new FormData();
  fd.append("proxy_url", (inp?.value || "").trim());
  const res = await apiFetch("./api/providers/yamdl/proxy", { method: "POST", body: fd });
  if (handleUnauthorized(res)) return;
  const d = await res.json().catch(() => ({}));
  if (!res.ok || !d.ok) {
    showToast(d.detail || "Error", "err");
    return;
  }
  if (inp) inp.value = "";
  renderYamdlProxyStatus(d);
  showToast(d.has_proxy ? `${t("yamdl_proxy_saved")} ${d.proxy_masked}` : t("yamdl_proxy_cleared"), "ok");
});

function renderDeezerLossyStatus(pol) {
  const el = document.getElementById("deezer-lossy-status");
  if (!el) return;
  el.textContent = `${t("deezer_lossy_lbl")} ${t(pol === "no" ? "opt_yamdl_lossy_no" : "opt_deezer_lossy_yes")}`;
}

document.getElementById("deezerAuthForm")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const inp = document.getElementById("deezer-arl-input");
  const stEl = document.getElementById("deezer-auth-status");
  const fd = new FormData();
  fd.append("arl", (inp?.value || "").trim());
  if (stEl) stEl.textContent = t("deezer_verifying");
  const res = await apiFetch("./api/providers/deezer/auth", { method: "POST", body: fd });
  if (handleUnauthorized(res)) return;
  const d = await res.json().catch(() => ({}));
  if (inp) inp.value = "";
  if (stEl) {
    stEl.replaceChildren();
    if (res.ok && d.ok) {
      if (d.authenticated) {
        stEl.appendChild(makeBadge(`✔ OK (${d.country || "?"}, lossless=${d.lossless ? "yes" : "no"})`, true));
      } else {
        stEl.textContent = t("deezer_arl_cleared");
      }
      loadConfig({ preserveForms: true });
    } else {
      stEl.appendChild(makeBadge("✖ " + (d.detail || "Error"), false));
    }
  }
});

async function verifyDeezerSession() {
  const stEl = document.getElementById("deezer-auth-status");
  if (stEl) stEl.textContent = t("deezer_verifying");
  const res = await apiFetch("./api/providers/deezer/auth/verify", { method: "POST" });
  if (handleUnauthorized(res)) return;
  const d = await res.json().catch(() => ({}));
  if (stEl) {
    stEl.replaceChildren();
    if (res.ok && d.ok) {
      stEl.appendChild(makeBadge(`✔ OK (${d.country || "?"}, lossless=${d.lossless ? "yes" : "no"})`, true));
    } else {
      stEl.appendChild(makeBadge("✖ " + (d.error || d.detail || "Error"), false));
    }
  }
}

async function clearDeezerArl() {
  const res = await apiFetch("./api/providers/deezer/auth", { method: "DELETE" });
  if (handleUnauthorized(res)) return;
  const stEl = document.getElementById("deezer-auth-status");
  if (stEl) stEl.textContent = t("deezer_arl_cleared");
  showToast(t("deezer_arl_cleared"), "info");
  loadConfig({ preserveForms: true });
}

document.getElementById("deezerLossyPolicyForm")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const res = await apiFetch("./api/providers/deezer/lossy-policy", { method: "POST", body: new FormData(e.target) });
  if (handleUnauthorized(res)) return;
  const d = await res.json().catch(() => ({}));
  if (!res.ok || !d.ok) {
    showToast(d.detail || t("msg_err_generic"), "err");
    return;
  }
  renderDeezerLossyStatus(d.policy || "yes");
});

function renderQobuzSettingsStatus(qual, pol) {
  const el = document.getElementById("qobuz-settings-status");
  if (!el) return;
  const qKey = "opt_qobuz_q" + String([1, 2, 3, 4].includes(Number(qual)) ? Number(qual) : 4);
  const pKey = pol === "yes" ? "opt_yamdl_lossy_yes" : (pol === "no" ? "opt_yamdl_lossy_no" : "opt_yamdl_lossy_auto");
  el.textContent = `${t("qobuz_lbl_quality")} ${t(qKey)} • ${t("yamdl_lossy_lbl")} ${t(pKey)}`;
}

document.getElementById("qobuzAuthForm")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const stEl = document.getElementById("qobuz-auth-status");
  const fd = new FormData(e.target);
  if (stEl) stEl.textContent = t("qobuz_verifying");
  const res = await apiFetch("./api/providers/qobuz/auth", { method: "POST", body: fd });
  if (handleUnauthorized(res)) return;
  const d = await res.json().catch(() => ({}));
  ["qobuz-token-input", "qobuz-secrets-input"].forEach((id) => { const el = document.getElementById(id); if (el) el.value = ""; });
  if (stEl) {
    stEl.replaceChildren();
    if (res.ok && d.ok) {
      if (d.authenticated) {
        stEl.appendChild(makeBadge(`✔ OK (ID ${d.user_id_masked || "?"})`, true));
      } else {
        stEl.textContent = t("qobuz_auth_cleared");
      }
      loadConfig({ preserveForms: true });
    } else {
      stEl.appendChild(makeBadge("✖ " + (d.detail || t("msg_err_generic")), false));
    }
  }
});

async function verifyQobuzSession() {
  const stEl = document.getElementById("qobuz-auth-status");
  if (stEl) stEl.textContent = t("qobuz_verifying");
  const res = await apiFetch("./api/providers/qobuz/auth/verify", { method: "POST" });
  if (handleUnauthorized(res)) return;
  const d = await res.json().catch(() => ({}));
  if (stEl) {
    stEl.replaceChildren();
    if (res.ok && d.ok) {
      stEl.appendChild(makeBadge(`✔ OK (ID ${d.user_id_masked || "?"})`, true));
    } else {
      stEl.appendChild(makeBadge("✖ " + (d.error || d.detail || t("msg_verif_failed")), false));
    }
  }
}

async function clearQobuzAuth() {
  const res = await apiFetch("./api/providers/qobuz/auth", { method: "DELETE" });
  if (handleUnauthorized(res)) return;
  const stEl = document.getElementById("qobuz-auth-status");
  if (stEl) stEl.textContent = t("qobuz_auth_cleared");
  ["qobuz-uid-input", "qobuz-token-input", "qobuz-appid-input", "qobuz-secrets-input"].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.value = "";
  });
  showToast(t("qobuz_auth_cleared"), "info");
  loadConfig({ preserveForms: true });
}

document.getElementById("qobuzSettingsForm")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const res = await apiFetch("./api/providers/qobuz/settings", { method: "POST", body: new FormData(e.target) });
  if (handleUnauthorized(res)) return;
  const d = await res.json().catch(() => ({}));
  if (!res.ok || !d.ok) {
    showToast(d.detail || t("msg_err_generic"), "err");
    return;
  }
  renderQobuzSettingsStatus(d.quality || 4, d.lossy_policy || "auto");
  showToast(t("qobuz_settings_saved"), "ok");
});

function renderYtdlpCookiesSummary(summary) {
  const wrap = document.getElementById("ytdlp-cookies-summary");
  if (!wrap) return;
  wrap.replaceChildren();
  const labels = { bandcamp: "Bandcamp", soundcloud: "SoundCloud", youtube: "YouTube" };
  ["bandcamp", "soundcloud", "youtube"].forEach((svc) => {
    const info = (summary && summary[svc]) || { present: false, count: 0 };
    const pill = document.createElement("span");
    pill.style.cssText = "display:inline-flex;align-items:center;gap:4px;";
    pill.appendChild(makeBadge(`${labels[svc]}: ${info.present ? `✔ (${info.count})` : "✖"}`, Boolean(info.present)));
    if (info.present) {
      const clrBtn = document.createElement("button");
      clrBtn.type = "button";
      clrBtn.className = "btn-retro btn-tonal";
      clrBtn.style.cssText = "padding:1px 6px;font-size:10px;";
      clrBtn.textContent = "✕";
      clrBtn.title = `Clear ${labels[svc]}`;
      clrBtn.addEventListener("click", () => clearYtdlpCookies(svc));
      pill.appendChild(clrBtn);
    }
    wrap.appendChild(pill);
  });
}

async function uploadYtdlpCookies() {
  const inp = document.getElementById("ytdlp-cookies-file");
  const svcSel = document.getElementById("ytdlp-cookie-service");
  const msgEl = document.getElementById("ytdlp-cookies-msg");
  if (!inp || !inp.files || !inp.files[0]) {
    if (msgEl) msgEl.textContent = t("ytdlp_pick_cookies");
    return;
  }
  const fd = new FormData();
  fd.append("file", inp.files[0]);
  fd.append("service", svcSel ? svcSel.value : "auto");
  const res = await apiFetch("./api/providers/ytdlp/cookies", { method: "POST", body: fd });
  if (handleUnauthorized(res)) return;
  const d = await res.json().catch(() => ({}));
  inp.value = "";
  if (res.ok && d.ok) {
    renderYtdlpCookiesSummary(d.cookies_summary || {});
    if (msgEl) msgEl.textContent = "✔ " + (d.message || "Saved");
    loadConfig({ preserveForms: true });
  } else {
    if (msgEl) msgEl.textContent = "✖ " + (d.detail || "Error");
  }
}

async function clearYtdlpCookies(service = "all") {
  const res = await apiFetch(`./api/providers/ytdlp/cookies?service=${encodeURIComponent(service)}`, { method: "DELETE" });
  if (handleUnauthorized(res)) return;
  const d = await res.json().catch(() => ({}));
  const msgEl = document.getElementById("ytdlp-cookies-msg");
  if (res.ok && d.ok) {
    renderYtdlpCookiesSummary(d.cookies_summary || {});
    if (msgEl) msgEl.textContent = `${t("ytdlp_cookies_cleared")} (${service})`;
    loadConfig({ preserveForms: true });
  }
}

function renderYtdlpProxyStatus(info) {
  const el = document.getElementById("ytdlp-proxy-status");
  if (!el) return;
  if (info && info.proxy_blocked_by_policy) {
    el.textContent = ((info.has_proxy && info.proxy_masked) ? `${t("yamdl_proxy_saved")} ${info.proxy_masked} • ` : "") + t("yamdl_proxy_blocked_policy");
    return;
  }
  if (info && info.has_proxy && info.proxy_masked) {
    el.textContent = `${t("yamdl_proxy_saved")} ${info.proxy_masked}`;
  } else {
    el.textContent = t("yamdl_proxy_none");
  }
}

document.getElementById("ytdlpProxyForm")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const inp = document.getElementById("ytdlp-proxy-input");
  const fd = new FormData();
  fd.append("proxy_url", (inp?.value || "").trim());
  const res = await apiFetch("./api/providers/ytdlp/proxy", { method: "POST", body: fd });
  if (handleUnauthorized(res)) return;
  const d = await res.json().catch(() => ({}));
  if (!res.ok || !d.ok) {
    showToast(d.detail || "Error", "err");
    return;
  }
  if (inp) inp.value = "";
  renderYtdlpProxyStatus(d);
  showToast(d.has_proxy ? `${t("yamdl_proxy_saved")} ${d.proxy_masked}` : t("yamdl_proxy_cleared"), "ok");
  loadConfig({ preserveForms: true });
});

async function clearYtdlpProxy() {
  const fd = new FormData();
  fd.append("proxy_url", "");
  const res = await apiFetch("./api/providers/ytdlp/proxy", { method: "POST", body: fd });
  if (handleUnauthorized(res)) return;
  const d = await res.json().catch(() => ({}));
  if (!res.ok || !d.ok) {
    showToast(d.detail || "Error", "err");
    return;
  }
  const inp = document.getElementById("ytdlp-proxy-input");
  if (inp) inp.value = "";
  renderYtdlpProxyStatus(d);
  showToast(t("yamdl_proxy_cleared"), "info");
  loadConfig({ preserveForms: true });
}

async function clearYamdlProxy() {
  const fd = new FormData();
  fd.append("proxy_url", "");
  const res = await apiFetch("./api/providers/yamdl/proxy", { method: "POST", body: fd });
  if (handleUnauthorized(res)) return;
  const d = await res.json().catch(() => ({}));
  if (!res.ok || !d.ok) {
    showToast(d.detail || "Error", "err");
    return;
  }
  const inp = document.getElementById("yamdl-proxy-input");
  if (inp) inp.value = "";
  renderYamdlProxyStatus(d);
  showToast(t("yamdl_proxy_cleared"), "info");
}

// ==========================================================================
// (?) HELP TOOLTIP POPOVER (Desktop hover/focus + Mobile tap)
// ==========================================================================
let activeHelpTipBtn = null;

function positionHelpPopover(btn, pop) {
  const r = btn.getBoundingClientRect();
  pop.style.left = "8px";
  pop.style.top = "8px";
  const pw = pop.offsetWidth || 260;
  const ph = pop.offsetHeight || 60;
  let left = r.left + r.width / 2 - pw / 2;
  left = Math.max(8, Math.min(left, window.innerWidth - pw - 8));
  let top = r.bottom + 6;
  if (top + ph > window.innerHeight - 8) {
    top = Math.max(8, r.top - ph - 6);
  }
  pop.style.left = Math.round(left) + "px";
  pop.style.top = Math.round(top) + "px";
}

function showHelpPopover(btn) {
  const pop = document.getElementById("dd-help-popover");
  if (!pop || !btn) return;
  const key = btn.getAttribute("data-tip") || "";
  const txt = t(key);
  if (!txt || txt === key) return;
  pop.textContent = txt;
  pop.classList.add("open");
  pop.setAttribute("aria-hidden", "false");
  activeHelpTipBtn = btn;
  positionHelpPopover(btn, pop);
}

function hideHelpPopover() {
  const pop = document.getElementById("dd-help-popover");
  if (!pop) return;
  pop.classList.remove("open");
  pop.setAttribute("aria-hidden", "true");
  activeHelpTipBtn = null;
}

document.addEventListener("mouseover", (e) => {
  const btn = e.target.closest?.(".help-tip");
  if (btn && !window.matchMedia("(hover: none)").matches) {
    showHelpPopover(btn);
  }
});
document.addEventListener("mouseout", (e) => {
  const btn = e.target.closest?.(".help-tip");
  if (btn && !window.matchMedia("(hover: none)").matches) {
    hideHelpPopover();
  }
});
document.addEventListener("focusin", (e) => {
  const btn = e.target.closest?.(".help-tip");
  if (btn) showHelpPopover(btn);
});
document.addEventListener("focusout", (e) => {
  const btn = e.target.closest?.(".help-tip");
  if (btn && activeHelpTipBtn === btn) hideHelpPopover();
});
window.addEventListener("scroll", () => { if (activeHelpTipBtn) hideHelpPopover(); }, true);

// ==========================================================================
// GUIDE / README POPUP MODAL (Safe DOM Markdown + Local Doc Navigation & Back Stack)
// ==========================================================================
const ALLOWED_LOCAL_DOCS = new Set([
  "README.md",
  "SECURITY.md",
  "docs/DOCUMENTATION_EN.md",
  "docs/DOCUMENTATION_RU.md",
  "docs/COOKIES_GUIDE_EN.md",
  "docs/COOKIES_GUIDE_RU.md",
  "docs/DEEZER_ARL_EN.md",
  "docs/DEEZER_ARL_RU.md",
  "docs/QOBUZ_AUTH_EN.md",
  "docs/QOBUZ_AUTH_RU.md",
  "LICENSE",
  "licenses/yadal.txt",
  "licenses/streamrip.txt",
  "licenses/yt-dlp.txt",
  "licenses/ytmusicapi.txt",
  "licenses/yamdl-native.txt",
  "LICENSE-yadal-GPL3.txt",
]);

let docsHistory = [];
let currentDocPath = "README.md";
let currentDocLang = "";

function normalizeLocalDocHref(baseDocPath, rawHref) {
  const clean = String(rawHref || "").trim().split("?")[0];
  const hashIdx = clean.indexOf("#");
  const pathPart = hashIdx >= 0 ? clean.slice(0, hashIdx) : clean;
  const anchorPart = hashIdx >= 0 ? clean.slice(hashIdx + 1) : "";
  if (!pathPart) {
    return { kind: "anchor", anchor: anchorPart };
  }
  const baseParts = String(baseDocPath || "README.md").split("/");
  baseParts.pop();
  const segments = baseParts.concat(pathPart.split("/"));
  const resolved = [];
  for (const seg of segments) {
    if (!seg || seg === ".") continue;
    if (seg === "..") {
      if (resolved.length > 0) resolved.pop();
    } else {
      resolved.push(seg);
    }
  }
  const rel = resolved.join("/");
  if (ALLOWED_LOCAL_DOCS.has(rel)) {
    return { kind: "local", path: rel, anchor: anchorPart };
  }
  return { kind: "unknown", raw: rawHref };
}

function slugifyHeading(text) {
  return String(text || "")
    .toLowerCase()
    .replace(/[^\p{L}\p{N}\s\-]/gu, "")
    .trim()
    .replace(/\s+/g, "-");
}

function updateDocsBackButton() {
  const backBtn = document.getElementById("docs-back-btn");
  if (!backBtn) return;
  backBtn.style.display = docsHistory.length > 0 ? "inline-flex" : "none";
}

function scrollDocsToAnchor(anchorId) {
  const body = document.querySelector("#docs-modal .docs-modal-body");
  const content = document.getElementById("docs-content");
  if (!body || !content || !anchorId) return;
  let decodedAnchor = anchorId;
  try { decodedAnchor = decodeURIComponent(anchorId); } catch (_) {}
  const targetSlug = slugifyHeading(decodedAnchor);
  if (!targetSlug) return;
  const headings = content.querySelectorAll("h1, h2, h3, h4");
  for (const h of headings) {
    const hid = h.getAttribute("data-doc-id") || "";
    if (hid === targetSlug || hid.includes(targetSlug) || targetSlug.includes(hid)) {
      const det = h.closest("details");
      if (det) det.open = true;
      h.scrollIntoView({ behavior: "smooth", block: "start" });
      return;
    }
  }
}

function appendInlineMarkdown(parent, text) {
  const re = /(`[^`]+`|\*\*[^*]+\*\*|\[[^\]]+\]\([^)]+\))/g;
  let lastIdx = 0;
  let m;
  while ((m = re.exec(text)) !== null) {
    if (m.index > lastIdx) {
      parent.appendChild(document.createTextNode(text.slice(lastIdx, m.index)));
    }
    const tok = m[0];
    if (tok.startsWith("`") && tok.endsWith("`")) {
      const code = document.createElement("code");
      code.textContent = tok.slice(1, -1);
      parent.appendChild(code);
    } else if (tok.startsWith("**") && tok.endsWith("**")) {
      const strong = document.createElement("strong");
      strong.textContent = tok.slice(2, -2);
      parent.appendChild(strong);
    } else if (tok.startsWith("[")) {
      const lm = tok.match(/^\[([^\]]+)\]\(([^)]+)\)$/);
      if (lm) {
        const href = lm[2].trim();
        const label = lm[1];
        if (/^https?:\/\//i.test(href) && isSafeHttpUrl(href)) {
          const a = document.createElement("a");
          a.href = href;
          a.target = "_blank";
          a.rel = "noopener noreferrer";
          a.textContent = label;
          parent.appendChild(a);
        } else {
          const nav = normalizeLocalDocHref(currentDocPath, href);
          if (nav.kind === "anchor") {
            const a = document.createElement("a");
            a.className = "docs-local-link";
            a.href = "#";
            a.textContent = label;
            a.addEventListener("click", (ev) => {
              ev.preventDefault();
              const lowA = String(nav.anchor || "").toLowerCase();
              if (lowA.includes("русская") || lowA === "ru") {
                loadDocIntoModal(currentDocPath, { pushHistory: true, langOverride: "ru" });
              } else if (lowA.includes("english") || lowA === "what-it-does-in-plain-words") {
                if (currentDocLang !== "en") {
                  loadDocIntoModal(currentDocPath, { pushHistory: true, langOverride: "en" });
                } else {
                  scrollDocsToAnchor(nav.anchor);
                }
              } else {
                scrollDocsToAnchor(nav.anchor);
              }
            });
            parent.appendChild(a);
          } else if (nav.kind === "local") {
            const a = document.createElement("a");
            a.className = "docs-local-link";
            a.href = "#";
            a.textContent = label;
            a.addEventListener("click", (ev) => {
              ev.preventDefault();
              loadDocIntoModal(nav.path, { pushHistory: true, anchor: nav.anchor });
            });
            parent.appendChild(a);
          } else {
            parent.appendChild(document.createTextNode(label));
          }
        }
      } else {
        parent.appendChild(document.createTextNode(tok));
      }
    }
    lastIdx = re.lastIndex;
  }
  if (lastIdx < text.length) {
    parent.appendChild(document.createTextNode(text.slice(lastIdx)));
  }
}

function renderSafeMarkdown(container, markdown) {
  container.replaceChildren();
  const lines = String(markdown || "").replace(/\r\n/g, "\n").split("\n");
  const stack = [container];
  let inCode = false;
  let codeBuf = [];
  let listEl = null;
  let tableBuf = [];

  const cur = () => stack[stack.length - 1];
  const flushList = () => { listEl = null; };
  const flushTable = () => {
    if (!tableBuf.length) return;
    const wrap = document.createElement("div");
    wrap.className = "table-scroll";
    const tbl = document.createElement("table");
    const rows = tableBuf.filter((ln) => !/^\s*\|?[\s:\-|]+\|?\s*$/.test(ln));
    rows.forEach((rowLn, rIdx) => {
      const tr = document.createElement("tr");
      const cells = rowLn.trim().replace(/^\|/, "").replace(/\|$/, "").split("|");
      cells.forEach((cTxt) => {
        const cell = document.createElement(rIdx === 0 ? "th" : "td");
        appendInlineMarkdown(cell, cTxt.trim());
        tr.appendChild(cell);
      });
      tbl.appendChild(tr);
    });
    wrap.appendChild(tbl);
    cur().appendChild(wrap);
    tableBuf = [];
  };

  for (let i = 0; i < lines.length; i++) {
    const raw = lines[i];
    const trimmed = raw.trim();

    if (trimmed.startsWith("```")) {
      flushList();
      flushTable();
      if (!inCode) {
        inCode = true;
        codeBuf = [];
      } else {
        const pre = document.createElement("pre");
        const code = document.createElement("code");
        code.textContent = codeBuf.join("\n");
        pre.appendChild(code);
        cur().appendChild(pre);
        inCode = false;
        codeBuf = [];
      }
      continue;
    }
    if (inCode) {
      codeBuf.push(raw);
      continue;
    }
    if (trimmed.startsWith("|") && trimmed.includes("|")) {
      flushList();
      tableBuf.push(raw);
      continue;
    } else if (tableBuf.length) {
      flushTable();
    }

    if (!trimmed) {
      flushList();
      continue;
    }
    if (/<details\b/i.test(trimmed)) {
      flushList();
      const det = document.createElement("details");
      cur().appendChild(det);
      stack.push(det);
      continue;
    }
    if (/<\/details>/i.test(trimmed)) {
      flushList();
      if (stack.length > 1) stack.pop();
      continue;
    }
    const sumMatch = trimmed.match(/<summary>(.*?)<\/summary>/i);
    if (sumMatch) {
      const sum = document.createElement("summary");
      const cleanSum = sumMatch[1].replace(/<[^>]+>/g, "").trim();
      appendInlineMarkdown(sum, cleanSum);
      cur().appendChild(sum);
      continue;
    }
    if (/^<(?:\/?(?:div|p|img|a|br|center)\b|<!--)/i.test(trimmed)) {
      continue;
    }
    if (/^---+$/.test(trimmed)) {
      flushList();
      cur().appendChild(document.createElement("hr"));
      continue;
    }
    const hMatch = trimmed.match(/^(#{1,4})\s+(.*)$/);
    if (hMatch) {
      flushList();
      const cleanHeading = hMatch[2].replace(/<[^>]+>/g, "");
      const h = document.createElement("h" + hMatch[1].length);
      h.setAttribute("data-doc-id", slugifyHeading(cleanHeading));
      appendInlineMarkdown(h, cleanHeading);
      cur().appendChild(h);
      continue;
    }
    if (trimmed.startsWith(">")) {
      flushList();
      const bq = document.createElement("blockquote");
      appendInlineMarkdown(bq, trimmed.replace(/^>\s?/, "").replace(/^\[!\w+\]\s*/, ""));
      cur().appendChild(bq);
      continue;
    }
    const ulMatch = trimmed.match(/^[-*]\s+(.*)$/);
    if (ulMatch) {
      if (!listEl || listEl.tagName !== "UL") {
        listEl = document.createElement("ul");
        cur().appendChild(listEl);
      }
      const li = document.createElement("li");
      appendInlineMarkdown(li, ulMatch[1]);
      listEl.appendChild(li);
      continue;
    }
    const olMatch = trimmed.match(/^\d+\.\s+(.*)$/);
    if (olMatch) {
      if (!listEl || listEl.tagName !== "OL") {
        listEl = document.createElement("ol");
        cur().appendChild(listEl);
      }
      const li = document.createElement("li");
      appendInlineMarkdown(li, olMatch[1]);
      listEl.appendChild(li);
      continue;
    }
    flushList();
    const p = document.createElement("p");
    appendInlineMarkdown(p, trimmed);
    cur().appendChild(p);
  }
  flushTable();
}

async function loadDocIntoModal(docPath, opts = {}) {
  const content = document.getElementById("docs-content");
  const titleEl = document.getElementById("docs-modal-title");
  const bodyEl = document.querySelector("#docs-modal .docs-modal-body");
  if (!content) return;

  const pushHistory = Boolean(opts.pushHistory);
  const langToUse = opts.langOverride || currentLang;
  const restoreScroll = Number(opts.restoreScroll || 0);

  if (pushHistory && currentDocPath) {
    docsHistory.push({
      path: currentDocPath,
      lang: currentDocLang || currentLang,
      scrollTop: bodyEl ? bodyEl.scrollTop : 0,
    });
  }
  currentDocPath = docPath;
  currentDocLang = langToUse;
  updateDocsBackButton();
  content.textContent = t("docs_loading");

  try {
    const res = await apiFetch(
      `./api/docs/file?path=${encodeURIComponent(docPath)}&lang=${encodeURIComponent(langToUse)}`,
    );
    if (handleUnauthorized(res)) {
      closeDocsModal();
      return;
    }
    if (!res.ok) {
      const errD = await res.json().catch(() => ({}));
      content.textContent = errD.detail || t("docs_error");
      return;
    }
    const d = await res.json();
    if (titleEl && d.title) titleEl.textContent = "📖 " + d.title;
    renderSafeMarkdown(content, d.markdown || "");
    if (opts.anchor) {
      setTimeout(() => scrollDocsToAnchor(opts.anchor), 30);
    } else if (bodyEl) {
      bodyEl.scrollTop = restoreScroll;
    }
  } catch (e) {
    content.textContent = t("docs_error");
  }
}

async function goDocsBack() {
  if (!docsHistory.length) return;
  const prev = docsHistory.pop();
  updateDocsBackButton();
  await loadDocIntoModal(prev.path, {
    pushHistory: false,
    langOverride: prev.lang,
    restoreScroll: prev.scrollTop || 0,
  });
}

async function openDocsModal(initialPath = "README.md") {
  const modal = document.getElementById("docs-modal");
  const back = document.getElementById("docs-modal-backdrop");
  if (!modal || !back) return;
  const targetDoc = ALLOWED_LOCAL_DOCS.has(initialPath) ? initialPath : "README.md";
  hideHelpPopover();
  toggleMobileDrawer(false);
  docsHistory = [];
  currentDocPath = targetDoc;
  currentDocLang = currentLang;
  updateDocsBackButton();
  modal.classList.add("open");
  back.classList.add("open");
  modal.setAttribute("aria-hidden", "false");
  back.setAttribute("aria-hidden", "false");
  document.body.classList.add("docs-open");
  await loadDocIntoModal(targetDoc, { pushHistory: false, langOverride: currentLang });
}

function closeDocsModal() {
  const modal = document.getElementById("docs-modal");
  const back = document.getElementById("docs-modal-backdrop");
  if (!modal || !back) return;
  modal.classList.remove("open");
  back.classList.remove("open");
  modal.setAttribute("aria-hidden", "true");
  back.setAttribute("aria-hidden", "true");
  document.body.classList.remove("docs-open");
}

// ==========================================================================
// DELEGATED EVENT LISTENERS (Strict CSP — zero inline handlers in index.html)
// ==========================================================================
document.addEventListener("mousedown", (e) => {
  const win = e.target.closest?.("[data-win-focus]");
  if (win) focusWindow(win.getAttribute("data-win-focus"));
});

document.addEventListener("click", (e) => {
  const tipBtn = e.target.closest?.(".help-tip");
  if (tipBtn) {
    e.preventDefault();
    e.stopPropagation();
    if (activeHelpTipBtn === tipBtn) hideHelpPopover();
    else showHelpPopover(tipBtn);
    return;
  }
  if (!e.target.closest?.("#dd-help-popover")) {
    hideHelpPopover();
  }

  const tabBtn = e.target.closest?.("[data-tab]");
  if (tabBtn) {
    const tabId = tabBtn.getAttribute("data-tab");
    switchTab(tabId, tabBtn);
    if (tabId === "tab-warmup") loadWarmupJobs();
    if (tabId === "tab-admin") loadAdminOverview();
    if (tabId === "tab-admin-jobs") loadAdminJobs();
    return;
  }

  const el = e.target.closest?.("[data-action]");
  if (!el) return;
  const act = el.getAttribute("data-action");
  const arg = el.getAttribute("data-arg") || "";

  switch (act) {
    case "drawer-open": toggleMobileDrawer(true); break;
    case "drawer-close": toggleMobileDrawer(false); break;
    case "logout": logoutUser(); break;
    case "open-docs": openDocsModal("README.md"); break;
    case "open-doc-file": {
      const targetDoc = (currentLang === "ru" ? el.getAttribute("data-doc-ru") : el.getAttribute("data-doc-en")) || "README.md";
      openDocsModal(targetDoc);
      break;
    }
    case "close-docs": closeDocsModal(); break;
    case "docs-back": goDocsBack(); break;
    case "close-policy": closeLosslessPolicyModal(); break;
    case "policy-skip": submitDlFormWithPolicy("skip"); break;
    case "policy-lossy": submitDlFormWithPolicy("lossy"); break;
    case "minimize": minimizeWindow(arg); break;
    case "toggle-win": toggleWindow(arg); break;
    case "rebuild":
      if (arg === "init") triggerRebuild(true, false);
      else if (arg === "dry") triggerRebuild(false, true, false);
      else if (arg === "local") triggerRebuild(false, false, true);
      else triggerRebuild(false, false);
      break;
    case "sync-weekly": triggerWeeklySync(); break;
    case "scan": triggerScan(arg || "all"); break;
    case "activate-svc": activateUserService(); break;
    case "deactivate-svc": deactivateUserService(); break;
    case "lb-verify": verifyListenBrainzToken(); break;
    case "warmup-upload": uploadWarmupFile(); break;
    case "warmup-fav": startWarmupFavorites(arg); break;
    case "yadal-auth": startYadalAuth(); break;
    case "yadal-send": sendYadalInput(); break;
    case "yamdl-auth": startYamdlAuth(); break;
    case "yamdl-proxy-clear": clearYamdlProxy(); break;
    case "gamdl-cancel": cancelGamdlApiAuth(); break;
    case "gamdl-verify": verifyGamdlSession(); break;
    case "gamdl-2fa": submitGamdl2fa(); break;
    case "gamdl-upload": uploadGamdlAuthFile(); break;
    case "gamdl-pair": startGamdlPairing(); break;
    case "gamdl-copy-cmd": copyGamdlPairCmd(); break;
    case "gamdl-pty-start": startGamdlAuth(); break;
    case "gamdl-pty-send": sendGamdlInput(); break;
    case "debug-toggle": toggleDebugMode(); break;
    case "run-diag": runDiagnostics(); break;
    case "prefetch-run": triggerAdminPrefetchRun(); break;
    case "dedup-probe-fs": triggerAdminDedupProbe(); break;
    case "ytdlp-update": triggerAdminYtdlpUpdate(); break;
    case "ytdlp-refresh": refreshAdminYtdlpStatus(); break;
    case "deezer-verify": verifyDeezerSession(); break;
    case "deezer-clear": clearDeezerArl(); break;
    case "qobuz-verify": verifyQobuzSession(); break;
    case "qobuz-clear": clearQobuzAuth(); break;
    case "ytdlp-cookies-upload": uploadYtdlpCookies(); break;
    case "ytdlp-proxy-clear": clearYtdlpProxy(); break;
    case "adm-bind-nd": adminBindNavidromeId(); break;
    case "copy-logs": copyLogs(); break;
    case "dl-logs": downloadLogs(); break;
    case "refresh-logs": refreshLogs(true); break;
    case "refresh-admin-jobs": loadAdminJobs(); break;
    case "ui-confirm-yes": closeUiConfirm(true); break;
    case "ui-confirm-no": closeUiConfirm(false); break;
    default: break;
  }
});

document.addEventListener("change", (e) => {
  const el = e.target.closest?.("[data-change]");
  if (!el) return;
  const kind = el.getAttribute("data-change");
  if (kind === "theme") setTheme(el.value);
  else if (kind === "lang") setLanguage(el.value);
  else if (kind === "logs-filter") refreshLogs(true);
  else if (kind === "prio-slot") onPrioritySlotChange(el);
  else if (kind === "aj-filter") renderAdminJobsTable();
});
