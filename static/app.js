const SUPPORTED_LANGS = ["en", "ru"];
const SUPPORTED_THEMES = ["retro", "light", "dark", "metro", "y2k"];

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
    theme_light: "Google Light",
    theme_dark: "Google Dark",
    theme_metro: "Metro Light",
    theme_y2k: "Y2K / Aero",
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
    st_step_validating: "Validate paths",
    st_step_creating_dirs: "Create folders",
    st_step_setting_perms: "Permissions (1775)",
    st_step_scanning_nc: "Nextcloud scan",
    st_step_saving_db: "Save to DB",
    st_status_running: "Configuring storage...",
    st_status_done: "Storage configured & verified!",
    st_status_err: "Setup failed: ",
    privacy_notice: "Security & Privacy: All tokens/sessions are encrypted per user in state/users/<user>/ and decrypted only in RAM (/dev/shm). Passwords are NEVER saved. See SECURITY.md.",
    yadal_auth_desc: "Processed locally by yadal via official TIDAL PKCE OAuth.",
    btn_start_yadal: "Start TIDAL PKCE Auth",
    yamdl_auth_desc: "Uses official Yandex OAuth Device Flow via MarshalX/yandex-music-api.",
    btn_start_yamdl: "Start Yandex Device Auth",
    gamdl_auth_desc: "Processed directly by gamdl CLI (Kotone/Widevine DRM). Apple password is never stored.",
    btn_start_gamdl: "Start Apple Music Auth",
    sec_debug: "Diagnostics & Debug Mode",
    btn_diag: "Run System Diagnostics",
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
    lbl_mine_only: "My logs",
    lbl_autorefresh: "Auto",
    log_select_hint: "Selection and copying enabled",
    log_truncated_hint: "scan cap reached",
    log_copied: "Log copied.",
    log_copy_err: "Copy failed.",
    log_interval: "Refresh: 2 sec",
    log_empty: "(log is empty)",
    tb_main: "📁 Daily Discovery",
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
    act_need_setup: "To activate: 1) Save ListenBrainz user & token above, 2) Log in to at least one downloader.",
    gamdl_security_warn: "Transparency warning: Apple does not offer OAuth/PKCE for lossless Apple Music (ALAC/FairPlay). In Direct Sign-In, your Apple Account password/2FA pass through this server's RAM once to obtain apple-auth.json, which is then encrypted per user (HKDF-SHA256). Use the alternative local import below if you do not want credentials sent to this server.",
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
    gamdl_verifying: "Verifying saved session with Apple..."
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
    theme_light: "Google Light",
    theme_dark: "Google Dark",
    theme_metro: "Metro Light",
    theme_y2k: "Y2K / Aero",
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
    st_step_validating: "Проверка путей",
    st_step_creating_dirs: "Создание папок",
    st_step_setting_perms: "Назначение прав 1775",
    st_step_scanning_nc: "Сканирование Nextcloud",
    st_step_saving_db: "Сохранение в БД",
    st_status_running: "Настройка папок и прав...",
    st_status_done: "Папки, права и сканирование успешно выполнены!",
    st_status_err: "Ошибка настройки: ",
    privacy_notice: "Безопасность: все токены и сессии зашифрованы в state/users/<user>/ и расшифровываются только в RAM (/dev/shm). Пароли НИКОГДА не сохраняются. Подробнее — в SECURITY.md.",
    yadal_auth_desc: "Обрабатывается локально бинарником yadal через официальный PKCE OAuth TIDAL.",
    btn_start_yadal: "Авторизация TIDAL (PKCE)",
    yamdl_auth_desc: "Использует официальный Yandex OAuth Device Flow через MarshalX/yandex-music-api.",
    btn_start_yamdl: "Авторизация Яндекс.Музыки",
    gamdl_auth_desc: "Обрабатывается напрямую через gamdl (Kotone/Widevine DRM). Пароль Apple не сохраняется.",
    btn_start_gamdl: "Авторизация Apple Music",
    sec_debug: "Диагностика и режим отладки",
    btn_diag: "Запустить диагностику",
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
    lbl_mine_only: "Мои логи",
    lbl_autorefresh: "Авто",
    log_select_hint: "Выделение и копирование включены",
    log_truncated_hint: "достигнут лимит глубины скана",
    log_copied: "Лог скопирован.",
    log_copy_err: "Ошибка копирования.",
    log_interval: "Обновление: 2 сек",
    log_empty: "(лог пуст)",
    tb_main: "📁 Daily Discovery",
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
    act_need_setup: "Для активации: 1) Сохраните логин и токен ListenBrainz выше, 2) Авторизуйтесь хотя бы в одном загрузчике.",
    gamdl_security_warn: "Предупреждение: у Apple нет OAuth/PKCE для lossless Apple Music (ALAC/FairPlay). При прямом входе пароль Apple ID и код 2FA однократно проходят через RAM этого сервера для получения apple-auth.json (затем файл шифруется ключом HKDF-SHA256). Если не хотите вводить пароль здесь, используйте альтернативный локальный импорт ниже.",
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
    gamdl_verifying: "Проверка сохранённой сессии в Apple..."
  }
};

let currentLang = "en";
let currentTheme = "retro";
let hasExplicitLang = false;
let hasExplicitThemeInSession = false;
let nextcloudEnabled = false;
let lastRunning = false;
let lastTask = "idle";
let lastStartedAt = null;
let lastQueueLen = 0;
let lastTruncatedScan = false;
const activeDownloadJobs = new Map();
let zTop = 105;
let lastLogText = null;
let isAuthed = false;
let isAdmin = false;
let debugMode = false;
let yadalPoll = null;
let yamdlPoll = null;
let gamdlPoll = null;
let savedStorageState = {};
const browserTz = Intl.DateTimeFormat().resolvedOptions().timeZone || "local";

(function sanitizeLocationUrl() {
  try {
    if (window.location.search && /(?:username|password|token|lb_token|secret)=/i.test(window.location.search)) {
      window.history.replaceState({}, document.title, window.location.pathname + window.location.hash);
    }
  } catch (e) {}
})();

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

function isSafeHttpUrl(rawUrl) {
  try {
    const u = new URL(String(rawUrl || ""), window.location.origin);
    return u.protocol === "https:" || u.protocol === "http:";
  } catch (e) {
    return false;
  }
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

async function setTheme(theme, persist = true) {
  const th = SUPPORTED_THEMES.includes(theme) ? theme : "retro";
  if (persist) {
    hasExplicitThemeInSession = true;
  }
  currentTheme = th;
  SUPPORTED_THEMES.forEach((name) => document.body.classList.remove("theme-" + name));
  document.body.classList.add("theme-" + th);

  const mainWin = document.getElementById("main-window");
  const logsWin = document.getElementById("logs-window");
  if (th !== "retro") {
    [mainWin, logsWin].forEach((el) => {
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
    parts.push("Queue: " + lastQueueLen);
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
  updateLiveStatus();
  updateLogStatusBar();
  renderDownloadJobsBox();
}

async function setLanguage(lang, persist = true) {
  currentLang = SUPPORTED_LANGS.includes(lang) ? lang : "en";
  if (persist) {
    hasExplicitLang = true;
    try {
      localStorage.setItem("dd_lang", currentLang);
    } catch (e) {}
  }
  document.getElementById("lang-select").value = currentLang;
  applyTranslations();
  if (persist && isAuthed) {
    try {
      const fd = new FormData();
      fd.append("lang", currentLang);
      await apiFetch("./api/settings/lang", { method: "POST", body: fd });
    } catch (e) {}
  }
  if (isAuthed) {
    loadConfig();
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
  document.getElementById(id).style.display = "none";
  document.getElementById("tb-" + id).classList.remove("active");
}

function toggleWindow(id) {
  if (currentTheme !== "retro") return;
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

async function restoreActiveDownloadJobs() {
  try {
    const res = await apiFetch("./api/tidal/jobs");
    if (!res.ok) return;
    const data = await res.json();
    (data.jobs || []).forEach((j) => {
      const prev = activeDownloadJobs.get(j.job_id);
      if (prev && prev.dismissed) return;
      activeDownloadJobs.set(j.job_id, Object.assign({}, j, { dismissed: false }));
    });
    renderDownloadJobsBox();
  } catch (e) {}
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
    await restoreActiveDownloadJobs();
    await refreshLogs(true);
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
    const ndLink = document.getElementById("nd-desktop-link");
    if (ndLink) {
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
    savedStorageState = st;
    if (isAdmin) {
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
      const libs = cfg.suggested_libraries || [];
      document.getElementById("suggested-libs").textContent = libs.length
        ? "Navidrome DB libraries: " + libs.map((l) => `${l.name} (${l.path})`).join(", ")
        : "";
    }

    const overviewEl = document.getElementById("auth-overview-badges");
    const alertsEl = document.getElementById("token-alerts");
    overviewEl.replaceChildren();
    alertsEl.replaceChildren();

    overviewEl.appendChild(makeBadge(`Navidrome API: ${cfg.subsonic_ok ? "OK" : "ERROR"}`, Boolean(cfg.subsonic_ok)));

    let anyProvAuth = false;
    (cfg.providers || []).forEach((p) => {
      if (p.authenticated) {
        anyProvAuth = true;
      }
      overviewEl.appendChild(makeBadge(`${p.name}: ${p.authenticated ? "OK" : "NO"}`, Boolean(p.authenticated)));

      const lineEl = document.getElementById(p.name + "-status-line");
      if (lineEl) {
        lineEl.replaceChildren();
        lineEl.appendChild(makeBadge(p.authenticated ? t("auth_ok") : t("auth_no"), Boolean(p.authenticated)));
        lineEl.appendChild(document.createTextNode("  Binary: "));
        const b = document.createElement("b");
        b.textContent = p.available ? "OK" : "missing";
        lineEl.appendChild(b);
        lineEl.appendChild(document.createTextNode(` (${p.detail || ""})`));
      }
      if (p.expired) {
        const box = document.createElement("div");
        box.className = "notice-box";
        box.textContent = `⚠ ${p.display_name} token expired! Re-authenticate in Downloaders Auth tab.`;
        alertsEl.appendChild(box);
      }
    });

    const uAct = document.getElementById("user-activate-fieldset");
    if (uAct) {
      uAct.style.display = "";
      const isRunningForUser = Boolean(prof.service_active) && Boolean(st && st.dirs_confirmed);
      const canAct = anyProvAuth && Boolean(prof.lb_user) && Boolean(prof.has_lb_token);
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
      document.getElementById("lang-select").value = currentLang;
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

function renderDownloadJobsBox() {
  const box = document.getElementById("zipBox");
  if (!box) return;
  box.replaceChildren();
  activeDownloadJobs.forEach((job, jobId) => {
    if (job.dismissed) return;
    const row = document.createElement("div");
    row.className = "dl-job-item";
    row.style.cssText = "display:flex; align-items:center; gap:8px; flex-wrap:wrap; margin-top:6px;";

    const st = job.status || "queued";
    const label = document.createElement("span");
    label.textContent = `[${jobId}${job.provider ? " • " + job.provider : ""}] `;
    row.appendChild(label);

    if (st === "ready" || st === "downloading") {
      const qs = job.download_ticket ? ("?ticket=" + encodeURIComponent(job.download_ticket)) : "";
      const link = document.createElement("a");
      link.className = "btn-retro btn-primary";
      link.href = `./api/tidal/zip/${encodeURIComponent(jobId)}${qs}`;
      link.textContent = t("zip_download") + (job.zip_filename || "download.zip");
      row.appendChild(link);
    } else if (st === "queued" || st === "running") {
      const span = document.createElement("span");
      span.textContent = t("zip_building");
      row.appendChild(span);
    } else if (st === "done") {
      const span = document.createElement("span");
      span.textContent = t("dl_done");
      row.appendChild(span);
    } else if (st === "done_scan_failed") {
      const warn = document.createElement("span");
      warn.textContent = t("dl_scan_failed");
      const retryBtn = document.createElement("button");
      retryBtn.type = "button";
      retryBtn.className = "btn-retro btn-tonal";
      retryBtn.textContent = t("btn_retry_scan");
      retryBtn.addEventListener("click", () => triggerScan(job.scope || "all"));
      row.appendChild(warn);
      row.appendChild(retryBtn);
    } else if (st === "error") {
      const span = document.createElement("span");
      span.textContent = t("zip_error") + (job.error ? ` (${job.error})` : "");
      row.appendChild(span);
    } else if (st === "interrupted") {
      const span = document.createElement("span");
      span.textContent = t("zip_interrupted");
      row.appendChild(span);
    } else if (st === "cancelled") {
      const span = document.createElement("span");
      span.textContent = t("zip_cancelled");
      row.appendChild(span);
    } else {
      const span = document.createElement("span");
      span.textContent = t("zip_expired");
      row.appendChild(span);
    }

    if (st !== "queued" && st !== "running") {
      const closeBtn = document.createElement("button");
      closeBtn.type = "button";
      closeBtn.className = "btn-retro btn-tonal";
      closeBtn.textContent = "✕";
      closeBtn.style.padding = "2px 8px";
      closeBtn.addEventListener("click", () => {
        job.dismissed = true;
        renderDownloadJobsBox();
      });
      row.appendChild(closeBtn);
    }

    box.appendChild(row);
  });
}

async function pollDownloadJobs() {
  if (!isAuthed || activeDownloadJobs.size === 0) return;
  let changed = false;
  for (const [jobId, job] of activeDownloadJobs.entries()) {
    if (job.dismissed) continue;
    if (!["queued", "running", "ready", "downloading"].includes(job.status)) continue;
    try {
      const res = await apiFetch("./api/tidal/status/" + encodeURIComponent(jobId));
      if (res.status === 404) {
        if (job.status !== "expired") {
          job.status = "expired";
          changed = true;
        }
        continue;
      }
      if (!res.ok) continue;
      const data = await res.json();
      if (
        data.status !== job.status ||
        data.zip_filename !== job.zip_filename ||
        data.download_ticket !== job.download_ticket ||
        data.error !== job.error
      ) {
        job.status = data.status;
        job.zip_filename = data.zip_filename;
        job.download_ticket = data.download_ticket;
        job.error = data.error || "";
        job.scan_failed = Boolean(data.scan_failed);
        job.scope = data.scope || "";
        changed = true;
      }
    } catch (e) {}
  }
  if (changed) {
    renderDownloadJobsBox();
  }
}

async function refreshLogs(force = false) {
  if (!isAuthed) return;
  const autoRefreshEl = document.getElementById("autoRefresh");
  if (!force && autoRefreshEl && !autoRefreshEl.checked) {
    await pollDownloadJobs();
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
    await pollDownloadJobs();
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
  const linkBox = document.getElementById("yadal-auth-link");
  linkBox.replaceChildren();
  if (d.done && d.ok) {
    linkBox.appendChild(makeBadge("✔ TIDAL auth succeeded!", true));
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
  box.replaceChildren();
  if (d.ok) {
    box.appendChild(makeBadge("✔ Yandex Music token saved!", true));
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
    copyBtn.textContent = "Copy code";
    copyBtn.addEventListener("click", () => {
      if (navigator.clipboard) {
        navigator.clipboard.writeText(String(d.user_code));
      }
    });

    card.appendChild(row1);
    card.appendChild(codeDiv);
    card.appendChild(copyBtn);
    box.appendChild(card);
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

let gamdlApiPoll = null;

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
    const codeInp = document.getElementById("gamdl-2fa-code");
    if (codeInp) codeInp.focus();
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
      if (!r.ok) return;
      const st = await r.json();
      renderGamdlApiStatus(st);
      if (st.done) {
        clearInterval(gamdlApiPoll);
        loadConfig();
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
  renderGamdlApiStatus(await res.json().catch(() => ({})));
}

async function cancelGamdlApiAuth() {
  const res = await apiFetch("./api/providers/gamdl/auth/session/cancel", { method: "POST" });
  renderGamdlApiStatus(await res.json().catch(() => ({})));
  clearInterval(gamdlApiPoll);
}

async function verifyGamdlSession() {
  const statusEl = document.getElementById("gamdl-api-status");
  if (statusEl) statusEl.textContent = t("gamdl_verifying");
  const res = await apiFetch("./api/providers/gamdl/auth/verify", { method: "POST" });
  const d = await res.json().catch(() => ({}));
  if (statusEl) {
    statusEl.replaceChildren();
    if (res.ok && d.ok) {
      const subTxt = d.active_subscription ? "active" : "not confirmed";
      statusEl.appendChild(makeBadge(`✔ Session OK (storefront=${d.storefront || "?"}, subscription=${subTxt})`, true));
    } else {
      statusEl.appendChild(makeBadge("✖ " + (d.error || d.detail || "Verification failed"), false));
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
  const d = await res.json().catch(() => ({}));
  inp.value = "";
  if (statusEl) {
    statusEl.replaceChildren();
    if (res.ok && d.ok) {
      statusEl.appendChild(makeBadge("✔ " + (d.message || "Imported"), true));
      loadConfig();
    } else {
      statusEl.appendChild(makeBadge("✖ " + (d.error || d.detail || "Import failed"), false));
    }
  }
}

async function startGamdlPairing() {
  const cmdEl = document.getElementById("gamdl-pair-cmd");
  const copyBtn = document.getElementById("gamdl-pair-copy");
  const statusEl = document.getElementById("gamdl-import-status");
  const res = await apiFetch("./api/providers/gamdl/auth/pair/start", { method: "POST" });
  const d = await res.json().catch(() => ({}));
  if (!res.ok || !d.ok) {
    if (statusEl) {
      statusEl.replaceChildren(makeBadge("✖ " + (d.detail || "Error"), false));
    }
    return;
  }
  if (cmdEl) {
    cmdEl.style.display = "block";
    cmdEl.textContent = d.command || "";
  }
  if (copyBtn) copyBtn.style.display = "";
  if (statusEl) statusEl.textContent = "One-time token valid for 10 minutes. Run on your PC, then click Verify session.";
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

async function loadAdminOverview() {
  const res = await apiFetch("./api/admin/overview");
  if (!res.ok) return;
  const d = await res.json();
  let occProfileNames = [];
  if (d.global_nextcloud) {
    document.getElementById("glob-nc-en").checked = Boolean(d.global_nextcloud.enabled);
    document.getElementById("glob-nc-cmd").value = d.global_nextcloud.occ_cmd || "";
    const profMap = d.global_nextcloud.profiles || {};
    occProfileNames = Object.keys(profMap).sort();
    const lines = occProfileNames.map((k) => `${k}=${profMap[k]}`);
    const profArea = document.getElementById("glob-nc-profiles");
    if (profArea) {
      profArea.value = lines.join("\n");
    }
  }
  populateOccProfileSelect("adm-nc-profile", occProfileNames, document.getElementById("adm-nc-profile")?.value || "");

  document.getElementById("admin-disk-info").textContent =
    `Disk: ${d.disk.free_gb || "?"} GB free / ${d.disk.total_gb || "?"} GB total | MB Cache: ${d.mb_cache_count}`;

  const usersWrap = document.getElementById("admin-users-wrap");
  const uTbl = buildAdminTable(["User", "SSO", "Active", "Dirs", "OCC", "Quota", "Status", "Root"]);
  (d.users || []).forEach((u) => {
    const st = u.storage || {};
    const tr = document.createElement("tr");
    tr.style.cursor = "pointer";
    [
      u.username + (u.is_admin ? " (A)" : ""),
      u.sso_enabled ? "ON" : "OFF",
      u.service_active ? "ON" : "OFF",
      st.dirs_confirmed ? "OK" : "NO",
      st.nextcloud_enabled ? "ON" : "OFF",
      String(u.quota_gb) + "G",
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
  const jTbl = buildAdminTable(["ID", "User", "Type", "Status"]);
  (d.jobs || []).slice(0, 15).forEach((j) => {
    const tr = document.createElement("tr");
    [j.job_id, j.username, j.job_type, j.status].forEach((val) => {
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

function fillAdminUser(u, st, occProfileNames = []) {
  document.getElementById("adm-u").value = u.username;
  document.getElementById("adm-sso").checked = Boolean(u.sso_enabled);
  document.getElementById("adm-active").checked = Boolean(u.service_active);
  document.getElementById("adm-quota").value = u.quota_gb;
  document.getElementById("adm-mr").value = st.music_root || "";
  document.getElementById("adm-dd").value = st.discovery_dir || "";
  document.getElementById("adm-vd").value = st.various_dir || "";
  document.getElementById("adm-vad").value = st.various_albums_dir || "";
  document.getElementById("adm-nc").checked = Boolean(st.nextcloud_enabled);
  populateOccProfileSelect("adm-nc-profile", occProfileNames, st.nc_occ_profile || "");
  document.getElementById("adm-nc-m").value = st.nc_path_music || "";
  document.getElementById("adm-nc-d").value = st.nc_path_discovery || "";
  document.getElementById("adm-nc-v").value = st.nc_path_various || "";
  document.getElementById("adm-nc-va").value = st.nc_path_various_albums || "";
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
  const passEl = document.getElementById("nd-pass");
  errEl.textContent = "";
  const fd = new FormData(e.target);
  passEl.value = "";
  const res = await fetch("./api/auth/login", { method: "POST", body: fd });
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
  const fd = new FormData(e.target);
  document.getElementById("reauth-pass").value = "";
  const res = await apiFetch("./api/navidrome/reauth", { method: "POST", body: fd });
  const data = await res.json().catch(() => ({}));
  if (!res.ok || !data.ok) {
    alert(data.detail || t("login_failed"));
    return;
  }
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
  activeDownloadJobs.set(data.job_id, {
    job_id: data.job_id,
    target: data.target,
    provider: data.provider || "",
    status: "queued",
    zip_filename: "",
    download_ticket: null,
    error: "",
    dismissed: false,
  });
  renderDownloadJobsBox();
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
  document.getElementById("prof-lb-token").value = "";
  const res = await apiFetch("./api/user/profile", { method: "POST", body: fd });
  const data = await res.json().catch(() => ({}));
  alert(data.ok ? "Profile saved" : (data.detail || "Error"));
  loadConfig();
});

document.getElementById("storageForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!confirm("Confirm creating/configuring DailyDiscovery, Various, Various Albums (1775)?")) return;
  const ncChecked = document.getElementById("st-nc").checked;
  if (ncChecked) {
    prefillNextcloudFieldsIfChecked();
  }
  const fd = new FormData(e.target);
  if (!ncChecked) {
    fd.set("nextcloud_enabled", "0");
  }
  const submitBtn = document.getElementById("btn-confirm-storage");
  submitBtn.disabled = true;
  renderStorageProgress({ status: "running", step: "validating", percent: 12, completed: [] }, ncChecked);

  const pollTimer = setInterval(async () => {
    try {
      const pr = await apiFetch("./api/user/storage/progress");
      if (pr.ok) {
        const pst = await pr.json();
        if (pst.status && pst.status !== "idle") {
          renderStorageProgress(pst, ncChecked);
        }
      }
    } catch (_) {}
  }, 250);

  try {
    const res = await apiFetch("./api/user/storage/confirm", { method: "POST", body: fd });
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

document.getElementById("globalNcForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const fd = new FormData(e.target);
  if (!document.getElementById("glob-nc-en").checked) {
    fd.set("enabled", "0");
  }
  const profObj = {};
  const rawLines = (document.getElementById("glob-nc-profiles")?.value || "").split(/\r?\n/);
  rawLines.forEach((ln) => {
    const idx = ln.indexOf("=");
    if (idx > 0) {
      const k = ln.slice(0, idx).trim();
      const v = ln.slice(idx + 1).trim();
      if (k && v) profObj[k] = v;
    }
  });
  fd.set("profiles_json", JSON.stringify(profObj));
  const res = await apiFetch("./api/admin/nextcloud/global", { method: "POST", body: fd });
  const data = await res.json().catch(() => ({}));
  alert(data.ok ? "Global Nextcloud OCC saved" : (data.detail || "Error"));
  loadConfig();
  loadAdminOverview();
});

document.getElementById("adminUserForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (document.getElementById("adm-nc").checked) {
    prefillAdminUserNcIfChecked();
  }
  const fd = new FormData(e.target);
  if (!document.getElementById("adm-sso").checked) {
    fd.set("sso_enabled", "0");
  }
  if (!document.getElementById("adm-active").checked) {
    fd.set("service_active", "0");
  }
  if (!document.getElementById("adm-nc").checked) {
    fd.set("nextcloud_enabled", "0");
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

document.getElementById("login-submit-btn").disabled = false;
document.getElementById("reauth-submit-btn").disabled = false;
const _gamdlApiForm = document.getElementById("gamdlApiForm");
if (_gamdlApiForm) {
  _gamdlApiForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const passEl = document.getElementById("gamdl-password");
    const fd = new FormData(e.target);
    if (!document.getElementById("gamdl-reset-device").checked) {
      fd.set("reset_device", "0");
    }
    passEl.value = "";
    const res = await apiFetch("./api/providers/gamdl/auth/session/start", { method: "POST", body: fd });
    const st = await res.json().catch(() => ({}));
    renderGamdlApiStatus(st);
    if (!st.done) {
      pollGamdlApiAuth();
    } else if (st.ok) {
      loadConfig();
    }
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
    alert(t("log_copy_err"));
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

const WIN_POS_KEY = "dd_win_pos";

function saveWindowPositions() {
  if (currentTheme !== "retro") return;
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
  if (currentTheme !== "retro" || window.innerWidth <= 720) return;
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