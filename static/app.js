const SUPPORTED_LANGS = ["en", "ru"];
const SUPPORTED_THEMES = ["retro", "light", "dark"];

const I18N = {
  en: {
    title: "Daily Discovery – Web Portal",
    win_main: "📁 Daily Discovery – Control Portal",
    win_logs: "📄 Execution Log (daily_discovery.log)",
    minimize: "Minimize",
    banner_title: "Daily Discovery & Lossless Manager",
    banner_sub_full: "Navidrome • ListenBrainz • yadal / yamdl / gamdl",
    lang_label: "Page language:",
    theme_label: "Theme:",
    theme_retro: "Retro XP",
    theme_light: "Modern Light",
    theme_dark: "Modern Dark",
    tab_control: "Control",
    tab_profile: "Profile & Activation",
    tab_providers: "Downloaders Auth",
    tab_admin: "Admin",
    sec_status: "Discovery Status & Quota",
    sec_playlists: "Playlists",
    btn_rebuild: "Rebuild playlist",
    btn_init: "Initialize all 3 (--init)",
    btn_dryrun: "Preview (--dry-run)",
    btn_local_only: "Rebuild (local only)",
    sec_nc: "Nextcloud Scan (occ files:scan)",
    btn_scan_all: "Scan Nextcloud (all)",
    sec_dl: "Media Download (TIDAL / Yandex / Apple Music)",
    lbl_provider: "Provider:",
    opt_auto: "Auto (by URL)",
    lbl_url: "URL or ID:",
    lbl_folder: "Folder (optional):",
    ph_folder: "Folder name to save tracks from a playlist or compilation",
    ph_url: "https://tidal.com/... | https://music.yandex.ru/... | https://music.apple.com/... | isrc:...",
    lbl_target: "Destination:",
    opt_various: "Various",
    opt_various_albums: "Various Albums",
    opt_music: "music",
    opt_zip: "Download ZIP",
    btn_download: "Download »",
    sec_profile: "ListenBrainz & Service Settings",
    lbl_service_active: "Service active:",
    lbl_lb_user: "ListenBrainz user:",
    lbl_lb_token: "ListenBrainz token:",
    lbl_prio: "Downloader priority:",
    lbl_weekly: "Sync Weekly Exploration/Jams:",
    btn_save_profile: "Save profile",
    sec_activate: "Recommendation Service Activation",
    activate_explain: "Activation prepares DailyDiscovery, Various, and Various Albums inside your music library (1775) with two-level protection: existing folders and files are NEVER deleted. Until activated, playlist rotation stays paused.",
    btn_activate_svc: "Activate Recommendation Service",
    btn_deactivate_svc: "Stop Recommendations",
    sec_storage: "Storage Folders & Confirmation (Admin)",
    storage_notice: "Folders DailyDiscovery, Various, and Various Albums are created ONLY after confirmation (1775). On error, permissions roll back; pre-existing folders are NEVER deleted.",
    btn_confirm_storage: "Confirm & Setup Folders (1775)",
    privacy_notice: "Security & Privacy: All tokens/sessions are encrypted per user in state/users/<user>/ and decrypted only in RAM (/dev/shm). Passwords are NEVER saved. See SECURITY.md.",
    yadal_auth_desc: "Processed locally by yadal via official TIDAL PKCE OAuth.",
    btn_start_yadal: "Start TIDAL PKCE Auth",
    yamdl_auth_desc: "Uses official Yandex OAuth Device Flow via MarshalX/yandex-music-api.",
    btn_start_yamdl: "Start Yandex Device Auth",
    gamdl_auth_desc: "Processed directly by gamdl CLI (Kotone/Widevine DRM). Apple password is never stored.",
    btn_start_gamdl: "Start Apple Music Auth",
    sec_debug: "Diagnostics & Debug Mode",
    btn_diag: "Run System Diagnostics",
    sec_admin_users: "Users, SSO, Quotas & Storage",
    sec_admin_jobs: "Worker Queue",
    status_ready: "Ready.",
    status_running: "Running: ",
    btn_copy: "Copy log",
    btn_dl_log: "Download .txt",
    btn_refresh: "Refresh",
    lbl_mine_only: "My logs",
    lbl_autorefresh: "Auto",
    log_select_hint: "Selection and copying enabled",
    log_copied: "Log copied.",
    log_copy_err: "Copy failed.",
    log_interval: "Refresh: 2 sec",
    log_empty: "(log is empty)",
    tb_main: "📁 Daily Discovery",
    tb_logs: "📄 Log Viewer",
    zip_download: "Download ",
    zip_error: "Download/packaging failed — check logs.",
    zip_building: "Queued ZIP job ",
    zip_expired: "ZIP expired or already downloaded.",
    job_started: "Queued job ",
    err_start: "Failed to start",
    login_title: "🔐 Navidrome SSO Login",
    login_hint: "Sign in with your Navidrome account.",
    login_user: "Username:",
    login_pass: "Password:",
    login_btn: "Sign in »",
    login_failed: "Authentication failed",
    reauth_title: "⚠ Navidrome Subsonic API",
    reauth_hint: "Your Navidrome Subsonic token is missing or invalid. Enter your password to generate a new encrypted token+salt.",
    reauth_pass_ph: "Password",
    reauth_btn: "Update token",
    auth_ok: "✔ LOGGED IN",
    auth_no: "✖ Not logged in",
    act_active: "✔ Recommendations active",
    act_stopped: "⏸ Recommendations stopped (files kept)",
    act_ready: "Ready! Click below to activate Daily Discovery.",
    act_need_setup: "To activate: 1) Save ListenBrainz user & token above, 2) Log in to at least one downloader."
  },
  ru: {
    title: "Daily Discovery – Веб-портал",
    win_main: "📁 Daily Discovery – Панель управления",
    win_logs: "📄 Журнал выполнения (daily_discovery.log)",
    minimize: "Свернуть",
    banner_title: "Daily Discovery & Lossless Manager",
    banner_sub_full: "Navidrome • ListenBrainz • yadal / yamdl / gamdl",
    lang_label: "Язык страницы:",
    theme_label: "Тема:",
    theme_retro: "Retro XP",
    theme_light: "Светлая",
    theme_dark: "Тёмная",
    tab_control: "Управление",
    tab_profile: "Профиль и активация",
    tab_providers: "Загрузчики",
    tab_admin: "Админ",
    sec_status: "Статус и квота",
    sec_playlists: "Плейлисты",
    btn_rebuild: "Пересобрать плейлист",
    btn_init: "Инициализировать все 3 (--init)",
    btn_dryrun: "Предпросмотр (--dry-run)",
    btn_local_only: "Обновить только из локальных файлов",
    sec_nc: "Сканирование Nextcloud (occ files:scan)",
    btn_scan_all: "Сканировать Nextcloud (всё)",
    sec_dl: "Загрузка (TIDAL / Яндекс.Музыка / Apple Music)",
    lbl_provider: "Провайдер:",
    opt_auto: "Авто (по ссылке)",
    lbl_url: "Ссылка или ID:",
    lbl_folder: "Папка (опционально):",
    ph_folder: "В какую папку добавить песни, если вы качаете их из плейлиста или сборника",
    ph_url: "https://tidal.com/... | https://music.yandex.ru/... | https://music.apple.com/... | isrc:...",
    lbl_target: "Назначение:",
    opt_various: "Various",
    opt_various_albums: "Various Albums",
    opt_music: "music",
    opt_zip: "Скачать ZIP",
    btn_download: "Скачать »",
    sec_profile: "Настройки ListenBrainz и сервиса",
    lbl_service_active: "Сервис активен:",
    lbl_lb_user: "Пользователь ListenBrainz:",
    lbl_lb_token: "Токен ListenBrainz:",
    lbl_prio: "Приоритет загрузчиков:",
    lbl_weekly: "Синхронизация Weekly Exploration/Jams:",
    btn_save_profile: "Сохранить профиль",
    sec_activate: "Активация рекомендательного сервиса",
    activate_explain: "Активация подготовит папки DailyDiscovery, Various и Various Albums внутри вашей библиотеки (права 1775) с двухступенчатой защитой: существующие папки и файлы НИКОГДА не удаляются. Пока вы не нажмёте кнопку, задачи для вашего аккаунта не запускаются.",
    btn_activate_svc: "Активировать рекомендательный сервис",
    btn_deactivate_svc: "Остановить рекомендации",
    sec_storage: "Папки хранения и подтверждение (Админ)",
    storage_notice: "Папки DailyDiscovery, Various и Various Albums создаются ТОЛЬКО после подтверждения (1775). При ошибке права откатываются, ранее существовавшие папки НЕ удаляются.",
    btn_confirm_storage: "Подтвердить и настроить папки (1775)",
    privacy_notice: "Безопасность: все токены и сессии зашифрованы в state/users/<user>/ и расшифровываются только в RAM (/dev/shm). Пароли НИКОГДА не сохраняются. Подробнее — в SECURITY.md.",
    yadal_auth_desc: "Обрабатывается локально бинарником yadal через официальный PKCE OAuth TIDAL.",
    btn_start_yadal: "Авторизация TIDAL (PKCE)",
    yamdl_auth_desc: "Использует официальный Yandex OAuth Device Flow через MarshalX/yandex-music-api.",
    btn_start_yamdl: "Авторизация Яндекс.Музыки",
    gamdl_auth_desc: "Обрабатывается напрямую через gamdl (Kotone/Widevine DRM). Пароль Apple не сохраняется.",
    btn_start_gamdl: "Авторизация Apple Music",
    sec_debug: "Диагностика и режим отладки",
    btn_diag: "Запустить диагностику",
    sec_admin_users: "Пользователи, SSO, квоты и папки",
    sec_admin_jobs: "Очередь задач",
    status_ready: "Готово.",
    status_running: "Выполняется: ",
    btn_copy: "Копировать лог",
    btn_dl_log: "Скачать .txt",
    btn_refresh: "Обновить",
    lbl_mine_only: "Мои логи",
    lbl_autorefresh: "Авто",
    log_select_hint: "Выделение и копирование включены",
    log_copied: "Лог скопирован.",
    log_copy_err: "Ошибка копирования.",
    log_interval: "Обновление: 2 сек",
    log_empty: "(лог пуст)",
    tb_main: "📁 Daily Discovery",
    tb_logs: "📄 Журнал логов",
    zip_download: "Скачать ",
    zip_error: "Ошибка загрузки/упаковки — смотрите логи.",
    zip_building: "В очереди ZIP (job ",
    zip_expired: "ZIP истёк или уже скачан.",
    job_started: "Задача в очереди (job ",
    err_start: "Ошибка запуска",
    login_title: "🔐 Вход через Navidrome SSO",
    login_hint: "Войдите под вашей учётной записью Navidrome.",
    login_user: "Логин:",
    login_pass: "Пароль:",
    login_btn: "Войти »",
    login_failed: "Ошибка авторизации",
    reauth_title: "⚠ Navidrome Subsonic API",
    reauth_hint: "Токен Navidrome отсутствует или устарел. Введите пароль для генерации нового зашифрованного токена+соли.",
    reauth_pass_ph: "Пароль",
    reauth_btn: "Обновить токен",
    auth_ok: "✔ ВХОД ВЫПОЛНЕН",
    auth_no: "✖ Не авторизован",
    act_active: "✔ Рекомендации активны",
    act_stopped: "⏸ Рекомендации остановлены (файлы сохранены)",
    act_ready: "Готово! Нажмите кнопку ниже для активации сервиса.",
    act_need_setup: "Для активации: 1) Сохраните логин и токен ListenBrainz выше, 2) Авторизуйтесь хотя бы в одном загрузчике."
  }
};

let currentLang = "en";
let hasExplicitLang = false;
let nextcloudEnabled = false;
let lastRunning = false;
let lastTask = "idle";
let lastStartedAt = null;
let lastQueueLen = 0;
let activeZipJob = null;
let zTop = 105;
let lastLogText = null;
let isAuthed = false;
let isAdmin = false;
let debugMode = false;
let yadalPoll = null;
let yamdlPoll = null;
let gamdlPoll = null;
const browserTz = Intl.DateTimeFormat().resolvedOptions().timeZone || "local";

function getNdToken() {
  try {
    return localStorage.getItem("token") || "";
  } catch (e) {
    return "";
  }
}

function apiFetch(url, opts = {}) {
  const headers = Object.assign({}, opts.headers || {});
  const tok = getNdToken();
  if (tok) {
    headers["X-ND-Token"] = tok;
  }
  return fetch(url, Object.assign({}, opts, { headers }));
}

function showLogin(show) {
  document.body.classList.toggle("authed", !show);
  document.getElementById("login-overlay").style.display = show ? "flex" : "none";
  if (!show) {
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

function setTheme(theme, persist = true) {
  const th = SUPPORTED_THEMES.includes(theme) ? theme : "retro";
  document.body.classList.remove("theme-light", "theme-dark");
  if (th === "light") {
    document.body.classList.add("theme-light");
  }
  if (th === "dark") {
    document.body.classList.add("theme-dark");
  }
  document.getElementById("theme-select").value = th;
  if (persist) {
    try {
      localStorage.setItem("dd_theme", th);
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
    parts.push("Queue: " + lastQueueLen);
  }
  el.textContent = parts.length ? parts.join(" • ") : t("status_ready");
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
  updateLiveStatus();
  document.getElementById("log-status").textContent = t("log_select_hint") + " • " + browserTz;
}

function setLanguage(lang, persist = true) {
  currentLang = SUPPORTED_LANGS.includes(lang) ? lang : "en";
  if (persist) {
    hasExplicitLang = true;
    try {
      localStorage.setItem("dd_lang", currentLang);
    } catch (e) {}
  }
  document.getElementById("lang-select").value = currentLang;
  applyTranslations();
  if (isAuthed) {
    loadConfig();
  }
}

function focusWindow(id) {
  const el = document.getElementById(id);
  if (el) {
    el.style.zIndex = ++zTop;
  }
}

function minimizeWindow(id) {
  document.getElementById(id).style.display = "none";
  document.getElementById("tb-" + id).classList.remove("active");
}

function toggleWindow(id) {
  const el = document.getElementById(id);
  const tb = document.getElementById("tb-" + id);
  if (el.style.display === "none") {
    el.style.display = "block";
    tb.classList.add("active");
    focusWindow(id);
  } else {
    minimizeWindow(id);
  }
}

async function checkAuthAndBoot() {
  try {
    const res = await apiFetch("./api/auth/me");
    if (res.status === 401 || res.status === 403) {
      isAuthed = false;
      showLogin(true);
      return;
    }
    if (!res.ok) return;
    const me = await res.json();
    isAuthed = true;
    isAdmin = Boolean(me.is_admin);
    showLogin(false);
    document.getElementById("user-badge").textContent = me.username + (isAdmin ? " (Admin)" : "") + " • SQLite";
    document.getElementById("btn-tab-admin").style.display = isAdmin ? "" : "none";
    await loadConfig();
    await refreshLogs(true);
  } catch (e) {}
}

async function loadConfig() {
  try {
    const res = await apiFetch("./api/config");
    if (!res.ok) {
      document.getElementById("status-summary").textContent = "API /api/config error: HTTP " + res.status;
      return;
    }
    const cfg = await res.json();
    nextcloudEnabled = Boolean(cfg.nextcloud_enabled);
    document.querySelectorAll(".nc-only").forEach((el) => {
      el.style.display = nextcloudEnabled ? "" : "none";
    });
    document.getElementById("reauth-banner").style.display = cfg.subsonic_ok === false ? "block" : "none";
    if (cfg.nd_user) {
      document.getElementById("reauth-user").value = cfg.nd_user;
    }

    debugMode = Boolean(cfg.debug_logging);
    const dbgBtn = document.getElementById("btn-debug-toggle");
    if (dbgBtn) {
      dbgBtn.textContent = "Debug: " + (debugMode ? "ON" : "OFF");
    }

    const prof = cfg.user_profile || {};
    const usedMb = ((prof.used_bytes || 0) / (1024 * 1024)).toFixed(1);
    const qGb = Number(prof.quota_gb ?? 5);
    const diskInfo = cfg.disk ? ` | Free in music: ${cfg.disk.free_gb} GB / ${cfg.disk.total_gb} GB` : "";
    if (qGb <= 0) {
      const diskPct = cfg.disk && cfg.disk.total_gb > 0
        ? Math.round(((cfg.disk.total_gb - cfg.disk.free_gb) / cfg.disk.total_gb) * 100)
        : 0;
      document.getElementById("quota-bar").style.width = diskPct + "%";
      document.getElementById("quota-label").textContent = `Quota: Unlimited (${usedMb} MB)${diskInfo}`;
    } else {
      const quotaMb = (qGb * 1024).toFixed(0);
      const pct = Math.min(100, Math.round(((prof.used_bytes || 0) / (qGb * 1024 ** 3)) * 100));
      document.getElementById("quota-bar").style.width = pct + "%";
      document.getElementById("quota-label").textContent = `Quota: ${usedMb} MB / ${quotaMb} MB (${pct}%)${diskInfo}`;
    }
    const lastTs = prof.last_run_at ? new Date(prof.last_run_at * 1000).toLocaleString() : "never";
    document.getElementById("status-summary").textContent = `Last run: ${lastTs} (${prof.last_run_status || "n/a"})`;

    document.getElementById("prof-active").checked = Boolean(prof.service_active);
    document.getElementById("prof-lb-user").value = prof.lb_user || "";
    document.getElementById("prof-prio").value = (prof.provider_priority || ["yadal", "yamdl", "gamdl"]).join(",");
    document.getElementById("prof-weekly").checked = Boolean(prof.weekly_playlists_enabled);

    document.getElementById("admin-storage-fieldset").style.display = isAdmin ? "" : "none";
    const st = prof.storage || {};
    if (isAdmin) {
      document.getElementById("st-music").value = st.music_root || "";
      document.getElementById("st-disc").value = st.discovery_dir || "";
      document.getElementById("st-var").value = st.various_dir || "";
      document.getElementById("st-varalb").value = st.various_albums_dir || "";
      document.getElementById("st-nc").checked = Boolean(st.nextcloud_enabled);
      document.getElementById("st-nc-cmd").value = st.nc_occ_cmd || "";
      document.getElementById("st-nc-m").value = st.nc_path_music || "";
      document.getElementById("st-nc-d").value = st.nc_path_discovery || "";
      document.getElementById("st-nc-v").value = st.nc_path_various || "";
      document.getElementById("st-nc-va").value = st.nc_path_various_albums || "";
      const libs = cfg.suggested_libraries || [];
      document.getElementById("suggested-libs").textContent = libs.length
        ? "Navidrome DB libraries: " + libs.map((l) => `${l.name} (${l.path})`).join(", ")
        : "";
    }

    const alerts = [];
    const overviewBadges = [
      `<span class="${cfg.subsonic_ok ? "badge-ok" : "badge-err"}">Navidrome API: ${cfg.subsonic_ok ? "OK" : "ERROR"}</span>`
    ];
    let anyProvAuth = false;
    (cfg.providers || []).forEach((p) => {
      const lineEl = document.getElementById(p.name + "-status-line");
      if (p.authenticated) {
        anyProvAuth = true;
      }
      const badge = p.authenticated
        ? `<span class="badge-ok">${t("auth_ok")}</span>`
        : `<span class="badge-err">${t("auth_no")}</span>`;
      overviewBadges.push(`<span class="${p.authenticated ? "badge-ok" : "badge-err"}">${p.name}: ${p.authenticated ? "OK" : "NO"}</span>`);
      if (lineEl) {
        lineEl.innerHTML = `${badge} &nbsp; Binary: <b>${p.available ? "OK" : "missing"}</b> (${p.detail})`;
      }
      if (p.expired) {
        alerts.push(`<div class="notice-box">⚠ ${p.display_name} token expired! Re-authenticate in Downloaders Auth tab.</div>`);
      }
    });
    document.getElementById("auth-overview-badges").innerHTML = overviewBadges.join("");
    document.getElementById("token-alerts").innerHTML = alerts.join("");

    const uAct = document.getElementById("user-activate-fieldset");
    if (uAct) {
      uAct.style.display = "";
      const isRunningForUser = Boolean(prof.service_active) && Boolean(st && st.dirs_confirmed);
      const canAct = anyProvAuth && Boolean(prof.lb_user) && Boolean(prof.has_lb_token);
      document.getElementById("btn-activate-svc").style.display = isRunningForUser ? "none" : "";
      document.getElementById("btn-activate-svc").disabled = !canAct;
      document.getElementById("btn-deactivate-svc").style.display = isRunningForUser ? "" : "none";
      document.getElementById("user-activate-hint").innerHTML = isRunningForUser
        ? `<span class="badge-ok">${t("act_active")}</span>`
        : (!prof.service_active
            ? `<span class="badge-err">${t("act_stopped")}</span>`
            : (canAct
                ? `<span style="color:#008800;">${t("act_ready")}</span>`
                : `<span style="color:#cc0000;">${t("act_need_setup")}</span>`));
    }

    if (!hasExplicitLang && cfg.default_lang && SUPPORTED_LANGS.includes(cfg.default_lang)) {
      currentLang = cfg.default_lang;
      document.getElementById("lang-select").value = currentLang;
      applyTranslations();
    }
  } catch (e) {
    document.getElementById("status-summary").textContent = "UI Error: " + e;
  }
}

async function activateUserService() {
  const res = await apiFetch("./api/user/activate", { method: "POST" });
  const d = await res.json().catch(() => ({}));
  alert(d.message || d.detail || (d.ok ? "Activated!" : "Error"));
  loadConfig();
}

async function deactivateUserService() {
  if (!confirm("Stop recommendations for your account? Files will NOT be deleted.")) return;
  const res = await apiFetch("./api/user/deactivate", { method: "POST" });
  const d = await res.json().catch(() => ({}));
  alert(d.message || d.detail || (d.ok ? "Stopped" : "Error"));
  loadConfig();
}

async function triggerRebuild(isInit, isDryRun, isNoDownload = false) {
  const res = await apiFetch(`./api/rebuild?init=${isInit ? 1 : 0}&dry_run=${isDryRun ? 1 : 0}&no_download=${isNoDownload ? 1 : 0}`, { method: "POST" });
  if (res.status === 401) {
    showLogin(true);
    return;
  }
  const data = await res.json().catch(() => ({}));
  alert((data.message || data.detail || t("err_start")) + (data.job_id ? ` (${data.job_id})` : ""));
  refreshLogs(true);
}

async function triggerScan(scope) {
  const res = await apiFetch("./api/nextcloud/scan?scope=" + encodeURIComponent(scope), { method: "POST" });
  if (res.status === 401) {
    showLogin(true);
    return;
  }
  const data = await res.json().catch(() => ({}));
  alert(data.message || data.detail || t("err_start"));
  refreshLogs(true);
}

async function pollZipJob() {
  if (!activeZipJob || !isAuthed) return;
  const res = await apiFetch("./api/tidal/status/" + encodeURIComponent(activeZipJob));
  const box = document.getElementById("zipBox");
  if (res.status === 404) {
    box.textContent = t("zip_expired");
    activeZipJob = null;
    return;
  }
  if (!res.ok) return;
  const data = await res.json();
  if (data.status === "ready") {
    const qs = data.download_ticket ? ("?ticket=" + encodeURIComponent(data.download_ticket)) : "";
    box.innerHTML = `<a class="btn-retro" href="./api/tidal/zip/${encodeURIComponent(activeZipJob)}${qs}">${t("zip_download")}${data.zip_filename || "download.zip"}</a>`;
    activeZipJob = null;
  } else if (data.status === "error") {
    box.textContent = t("zip_error");
    activeZipJob = null;
  } else if (data.status === "expired" || data.status === "downloaded") {
    box.textContent = t("zip_expired");
    activeZipJob = null;
  }
}

async function refreshLogs(force = false) {
  if (!isAuthed) return;
  const autoRefreshEl = document.getElementById("autoRefresh");
  if (!force && autoRefreshEl && !autoRefreshEl.checked) {
    await pollZipJob();
    return;
  }
  try {
    const sel = window.getSelection();
    const pre = document.getElementById("logs");
    const isSel = sel && sel.toString().length > 0 && pre.contains(sel.anchorNode);
    const mine = document.getElementById("log-mine-only").checked ? 1 : 0;
    const lvl = document.getElementById("log-level-filter").value || "ALL";
    const res = await apiFetch(`./api/logs?lines=200&mine=${mine}&level=${encodeURIComponent(lvl)}`);
    if (res.status === 401) {
      isAuthed = false;
      showLogin(true);
      return;
    }
    if (!res.ok) return;
    const data = await res.json();
    lastRunning = Boolean(data.running);
    lastTask = data.task || "idle";
    lastStartedAt = data.started_at || null;
    lastQueueLen = Number(data.queue_len || 0);
    updateLiveStatus();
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
    await pollZipJob();
  } catch (e) {}
}

async function startYadalAuth() {
  document.getElementById("yadal-auth-box").style.display = "block";
  const res = await apiFetch("./api/providers/yadal/auth/start", { method: "POST" });
  updateYadalBox(await res.json());
  clearInterval(yadalPoll);
  yadalPoll = setInterval(async () => {
    const r = await apiFetch("./api/providers/yadal/auth/status");
    const s = await r.json();
    updateYadalBox(s);
    if (s.done) {
      clearInterval(yadalPoll);
      loadConfig();
    }
  }, 2000);
}

function updateYadalBox(d) {
  if (d.done && d.ok) {
    document.getElementById("yadal-auth-link").innerHTML = '<span class="badge-ok">✔ TIDAL auth succeeded!</span>';
  } else if (d.url) {
    document.getElementById("yadal-auth-link").innerHTML = `<a href="${d.url}" target="_blank" rel="noopener noreferrer">${d.url}</a>`;
  }
  document.getElementById("yadal-pty-out").textContent = d.output || "";
}

async function sendYadalInput() {
  const fd = new FormData();
  fd.append("text", document.getElementById("yadal-redirect-input").value);
  const res = await apiFetch("./api/providers/yadal/auth/input", { method: "POST", body: fd });
  updateYadalBox(await res.json());
}

async function startYamdlAuth() {
  const res = await apiFetch("./api/providers/yamdl/auth/start", { method: "POST" });
  updateYamdlBox(await res.json());
  clearInterval(yamdlPoll);
  yamdlPoll = setInterval(async () => {
    const r = await apiFetch("./api/providers/yamdl/auth/status");
    const s = await r.json();
    updateYamdlBox(s);
    if (s.done) {
      clearInterval(yamdlPoll);
      loadConfig();
    }
  }, 2000);
}

function updateYamdlBox(d) {
  const box = document.getElementById("yamdl-auth-box");
  if (d.ok) {
    box.innerHTML = '<span class="badge-ok">✔ Yandex Music token saved!</span>';
  } else if (d.user_code) {
    box.innerHTML = `<div style="border:2px solid #0a246a; background:#fff; color:#000; padding:10px; text-align:center; margin-top:6px; border-radius:6px;">
      <div style="margin-bottom:6px;">1) Open: <a href="${d.verification_url}" target="_blank" rel="noopener noreferrer">${d.verification_url}</a></div>
      <div style="font-size:24px; font-family:Consolas,monospace; font-weight:bold; letter-spacing:4px; color:#0a246a; margin:8px 0;">${d.user_code}</div>
      <button type="button" class="btn-retro" onclick="navigator.clipboard && navigator.clipboard.writeText('${d.user_code}')">Copy code</button>
    </div>`;
  } else if (d.error) {
    box.textContent = "Error: " + d.error;
  }
}

async function startGamdlAuth() {
  document.getElementById("gamdl-auth-box").style.display = "block";
  const res = await apiFetch("./api/providers/gamdl/auth/start", { method: "POST" });
  document.getElementById("gamdl-pty-out").textContent = (await res.json()).output || "";
  clearInterval(gamdlPoll);
  gamdlPoll = setInterval(async () => {
    const r = await apiFetch("./api/providers/gamdl/auth/status");
    const s = await r.json();
    document.getElementById("gamdl-pty-out").textContent = s.output || "";
    if (s.done) {
      clearInterval(gamdlPoll);
      loadConfig();
    }
  }, 2000);
}

async function sendGamdlInput() {
  const inp = document.getElementById("gamdl-pty-input");
  const fd = new FormData();
  fd.append("text", inp.value);
  inp.value = "";
  const res = await apiFetch("./api/providers/gamdl/auth/input", { method: "POST", body: fd });
  document.getElementById("gamdl-pty-out").textContent = (await res.json()).output || "";
}

async function loadAdminOverview() {
  const res = await apiFetch("./api/admin/overview");
  if (!res.ok) return;
  const d = await res.json();
  document.getElementById("admin-disk-info").textContent = `Disk: ${d.disk.free_gb || "?"} GB free / ${d.disk.total_gb || "?"} GB total | MB Cache: ${d.mb_cache_count}`;
  let uHtml = '<table class="admin-tbl"><tr><th>User</th><th>SSO</th><th>Active</th><th>Quota</th><th>Status</th><th>Root</th></tr>';
  (d.users || []).forEach((u) => {
    const mr = (u.storage.music_root || "").replace(/'/g, "");
    const dd = (u.storage.discovery_dir || "").replace(/'/g, "");
    const vd = (u.storage.various_dir || "").replace(/'/g, "");
    const vad = (u.storage.various_albums_dir || "").replace(/'/g, "");
    uHtml += `<tr onclick="fillAdminUser('${u.username}',${u.sso_enabled},${u.service_active},${u.quota_gb},'${mr}','${dd}','${vd}','${vad}')" style="cursor:pointer;">
      <td>${u.username}${u.is_admin ? " (A)" : ""}</td><td>${u.sso_enabled ? "ON" : "OFF"}</td><td>${u.service_active ? "ON" : "OFF"}</td><td>${u.quota_gb}G</td><td>${u.last_run_status || "-"}</td><td>${u.storage.music_root || "-"}</td></tr>`;
  });
  document.getElementById("admin-users-wrap").innerHTML = uHtml + "</table>";
  let jHtml = '<table class="admin-tbl"><tr><th>ID</th><th>User</th><th>Type</th><th>Status</th></tr>';
  (d.jobs || []).slice(0, 10).forEach((j) => {
    jHtml += `<tr><td>${j.job_id}</td><td>${j.username}</td><td>${j.job_type}</td><td>${j.status}</td></tr>`;
  });
  document.getElementById("admin-jobs-wrap").innerHTML = jHtml + "</table>";
}

function fillAdminUser(u, sso, act, q, mr, dd, vd, vad) {
  document.getElementById("adm-u").value = u;
  document.getElementById("adm-sso").checked = Boolean(sso);
  document.getElementById("adm-active").checked = Boolean(act);
  document.getElementById("adm-quota").value = q;
  document.getElementById("adm-mr").value = mr;
  document.getElementById("adm-dd").value = dd;
  document.getElementById("adm-vd").value = vd;
  document.getElementById("adm-vad").value = vad;
}

async function toggleDebugMode() {
  const fd = new FormData();
  fd.append("enabled", debugMode ? "0" : "1");
  const res = await apiFetch("./api/debug/toggle", { method: "POST", body: fd });
  debugMode = Boolean((await res.json()).debug_logging);
  document.getElementById("btn-debug-toggle").textContent = "Debug: " + (debugMode ? "ON" : "OFF");
  refreshLogs(true);
}

async function runDiagnostics() {
  const res = await apiFetch("./api/debug/diagnostics");
  const el = document.getElementById("diag-out");
  el.style.display = "block";
  el.textContent = (await res.json()).report || "";
}

document.getElementById("loginForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const errEl = document.getElementById("login-err");
  errEl.textContent = "";
  const res = await fetch("./api/auth/login", { method: "POST", body: new FormData(e.target) });
  const data = await res.json().catch(() => ({}));
  if (!res.ok || !data.token) {
    errEl.textContent = data.detail || t("login_failed");
    return;
  }
  try {
    localStorage.setItem("token", data.token);
  } catch (_) {}
  await checkAuthAndBoot();
});

document.getElementById("reauthForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const res = await apiFetch("./api/navidrome/reauth", { method: "POST", body: new FormData(e.target) });
  const data = await res.json().catch(() => ({}));
  if (!res.ok || !data.ok) {
    alert(data.detail || t("login_failed"));
    return;
  }
  document.getElementById("reauth-pass").value = "";
  document.getElementById("reauth-banner").style.display = "none";
  loadConfig();
});

document.getElementById("dlForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const res = await apiFetch("./api/tidal/download", { method: "POST", body: new FormData(e.target) });
  const data = await res.json().catch(() => ({}));
  if (!res.ok || !data.ok) {
    alert(data.message || data.detail || t("err_start"));
    return;
  }
  const box = document.getElementById("zipBox");
  if (data.target === "zip") {
    activeZipJob = data.job_id;
    box.textContent = t("zip_building") + data.job_id + ")...";
  } else {
    box.textContent = t("job_started") + data.job_id + ` (${data.provider || ""}).`;
  }
  refreshLogs(true);
});

document.getElementById("profileForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const fd = new FormData(e.target);
  if (!document.getElementById("prof-active").checked) {
    fd.set("service_active", "0");
  }
  if (!document.getElementById("prof-weekly").checked) {
    fd.set("weekly_playlists_enabled", "0");
  }
  const res = await apiFetch("./api/user/profile", { method: "POST", body: fd });
  const data = await res.json().catch(() => ({}));
  alert(data.ok ? "Profile saved" : (data.detail || "Error"));
  loadConfig();
});

document.getElementById("storageForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!confirm("Confirm creating/configuring DailyDiscovery, Various, Various Albums (1775)?")) return;
  const fd = new FormData(e.target);
  if (!document.getElementById("st-nc").checked) {
    fd.set("nextcloud_enabled", "0");
  }
  const res = await apiFetch("./api/user/storage/confirm", { method: "POST", body: fd });
  const data = await res.json().catch(() => ({}));
  alert(data.message || data.detail || (data.ok ? "OK" : "Error"));
  loadConfig();
});

document.getElementById("adminUserForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const fd = new FormData(e.target);
  if (!document.getElementById("adm-sso").checked) {
    fd.set("sso_enabled", "0");
  }
  if (!document.getElementById("adm-active").checked) {
    fd.set("service_active", "0");
  }
  ["music_root", "discovery_dir", "various_dir", "various_albums_dir"].forEach((k) => {
    if (!String(fd.get(k) || "").trim()) {
      fd.delete(k);
    }
  });
  const res = await apiFetch("./api/admin/user", { method: "POST", body: fd });
  const data = await res.json().catch(() => ({}));
  alert(data.ok ? "User updated" : (data.detail || "Error"));
  loadAdminOverview();
});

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
    alert(t("log_copy_err"));
  }
}

function downloadLogs() {
  const blob = new Blob([document.getElementById("logs").textContent || ""], { type: "text/plain;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "daily_discovery.log";
  a.click();
  URL.revokeObjectURL(url);
}

const WIN_POS_KEY = "dd_win_pos";

function saveWindowPositions() {
  const pos = {};
  ["main-window", "logs-window"].forEach((id) => {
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
  if (window.innerWidth <= 720) return;
  let pos = {};
  try {
    pos = JSON.parse(localStorage.getItem(WIN_POS_KEY) || "{}");
  } catch (e) {}
  ["main-window", "logs-window"].forEach((id) => {
    const el = document.getElementById(id);
    const saved = pos[id];
    if (!el || !saved) return;
    const maxX = Math.max(0, window.innerWidth - (el.offsetWidth || 640));
    const maxY = Math.max(0, window.innerHeight - (el.offsetHeight || 250) - 30);
    el.style.left = Math.max(0, Math.min(Number(saved.left) || 0, maxX)) + "px";
    el.style.top = Math.max(0, Math.min(Number(saved.top) || 0, maxY)) + "px";
  });
}

let activeDrag = null;
let dragOffsetX = 0;
let dragOffsetY = 0;

document.querySelectorAll(".window-header").forEach((header) => {
  header.addEventListener("mousedown", (e) => {
    if (e.target.classList.contains("win-btn") || window.innerWidth <= 720) return;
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
  if (!activeDrag) return;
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
  document.getElementById("tray-clock").textContent =
    String(now.getHours()).padStart(2, "0") + ":" + String(now.getMinutes()).padStart(2, "0");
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
