#!/usr/bin/env bash
set -euo pipefail

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="/opt/daily_discovery"
LOGS_DIR="$APP_DIR/logs"
SVC_USER="navidrome"
SVC_GROUP="navidrome"
PREV_SVC_USER=""
PREV_SVC_GROUP=""
USER_CHANGED=0
HTPASSWD_FILE="/etc/nginx/.htpasswd_discovery"
MODE="install"
UI_LANG="en"
UI_LANG_ARG=""
SYS_LOCALE="C.UTF-8"
SCREEN_WRAP_DONE=0
REPO_URL="https://github.com/jeiwan10/DailyDiscoveryNavidrome"
YADAL_BIN_SELECTED="/usr/local/bin/yadal"
YADAL_BUILT_BY_SCRIPT=0
INSTALLED_RUSTUP=0
INSTALLED_BUILD_PKGS=()
SESSION_FILES_LIST=()
ORIG_ARGS=("$@")

while [[ $# -gt 0 ]]; do
  case "$1" in
    --check)           MODE="check"; shift ;;
    --dry-run)         MODE="dry_run"; shift ;;
    --update)          MODE="update"; shift ;;
    --reconfigure)     MODE="reconfigure"; shift ;;
    --remove)          MODE="remove"; shift ;;
    --lang)            MODE="lang"; UI_LANG_ARG="${2:-}"; shift 2 ;;
    --screen-wrapped)  SCREEN_WRAP_DONE=1; shift ;;
    *) echo "Usage: $0 [--check | --dry-run | --update | --reconfigure | --remove | --lang <en|de|es|ru|uk|zh|ja>]"; exit 1 ;;
  esac
done

log()  { printf "\n\033[1;34m==>\033[0m %s\n" "$*"; }
ok()   { printf "\033[1;32m[OK]\033[0m %s\n" "$*"; }
warn() { printf "\033[1;33m[WARN]\033[0m %s\n" "$*"; }
err()  { printf "\033[1;31m[ERR]\033[0m %s\n" "$*" >&2; }

ask() {
  local prompt="$1" default="${2:-}" var
  if [[ -n "$default" ]]; then read -r -p "$prompt [$default]: " var || true; echo "${var:-$default}"
  else read -r -p "$prompt: " var || true; echo "$var"; fi
}
ask_secret() {
  local prompt="$1" default="${2:-}" var
  if [[ -n "$default" ]]; then read -r -s -p "$prompt [Enter = keep]: " var || true; echo >&2; echo "${var:-$default}"
  else read -r -s -p "$prompt: " var || true; echo >&2; echo "$var"; fi
}
ask_yn() {
  local prompt="$1" default="${2:-y}" ans hint="[Y/n]"
  [[ "$default" == "n" ]] && hint="[y/N]"
  read -r -p "$prompt $hint: " ans || true
  ans="${ans:-$default}"
  [[ "$ans" =~ ^[YyДд]$ ]]
}

detect_distro() {
  PKG_MGR="unknown"
  if [[ -f /etc/os-release ]]; then . /etc/os-release; OS_ID="${ID:-unknown}"; OS_LIKE="${ID_LIKE:-}"; else OS_ID="unknown"; OS_LIKE=""; fi
  if command -v apt-get >/dev/null 2>&1; then PKG_MGR="apt"
  elif command -v pacman >/dev/null 2>&1; then PKG_MGR="pacman"
  elif command -v dnf >/dev/null 2>&1; then PKG_MGR="dnf"; fi
}

detect_repo_url() {
  if git -C "$SRC_DIR" remote get-url origin >/dev/null 2>&1; then
    REPO_URL="$(git -C "$SRC_DIR" remote get-url origin | sed -E 's#\.git$##; s#^git@github\.com:#https://github.com/#')"
  fi
}

map_sys_locale() {
  case "$1" in
    de) echo "de_DE.UTF-8" ;; es) echo "es_ES.UTF-8" ;; ru) echo "ru_RU.UTF-8" ;;
    uk) echo "uk_UA.UTF-8" ;; zh) echo "zh_CN.UTF-8" ;; ja) echo "ja_JP.UTF-8" ;;
    *)  echo "C.UTF-8" ;;
  esac
}

ensure_system_locale() {
  local lang="$1"
  SYS_LOCALE="$(map_sys_locale "$lang")"
  [[ "$lang" == "en" ]] && return 0
  command -v locale >/dev/null 2>&1 && locale -a 2>/dev/null | grep -iqE "^${SYS_LOCALE%.UTF-8}\.utf-?8$" && return 0
  case "$PKG_MGR" in
    apt)
      apt-get install -y locales >/dev/null 2>&1 || true
      if [[ -f /etc/locale.gen ]]; then
        sed -i "s/^# *\(${SYS_LOCALE} UTF-8\)/\1/" /etc/locale.gen || true
        grep -q "^${SYS_LOCALE} UTF-8" /etc/locale.gen || echo "${SYS_LOCALE} UTF-8" >> /etc/locale.gen
        locale-gen "$SYS_LOCALE" || locale-gen || true
      fi ;;
    dnf) dnf install -y "glibc-langpack-${lang}" || true ;;
  esac
}

choose_language() {
  local current="en"
  if [[ -f "$APP_DIR/.env" ]]; then
    current="$(grep -E '^UI_LANG=' "$APP_DIR/.env" | head -n1 | cut -d= -f2- || echo en)"
  fi
  echo "1) en  2) de  3) es  4) ru  5) uk  6) zh  7) ja"
  local choice
  choice="$(ask "Language / Язык" "$current")"
  case "$choice" in
    1|en) UI_LANG="en" ;; 2|de) UI_LANG="de" ;; 3|es) UI_LANG="es" ;;
    4|ru) UI_LANG="ru" ;; 5|uk) UI_LANG="uk" ;; 6|zh) UI_LANG="zh" ;; 7|ja) UI_LANG="ja" ;;
    *) UI_LANG="en" ;;
  esac
  SYS_LOCALE="$(map_sys_locale "$UI_LANG")"
}

maybe_wrap_in_screen() {
  [[ "$MODE" != "install" || "$SCREEN_WRAP_DONE" -eq 1 ]] && return 0
  [[ -n "${STY:-}" || -n "${TMUX:-}" || ! -t 0 ]] && return 0
  if ask_yn "Launch in screen to survive SSH disconnects? / Запустить в screen?" "y"; then
    command -v screen >/dev/null 2>&1 || { apt-get update -qq && apt-get install -y screen; }
    echo "Reconnect: screen -r daily_discovery_install"
    exec screen -S daily_discovery_install "$0" "${ORIG_ARGS[@]}" --screen-wrapped
  fi
}

detect_previous_service_user() {
  PREV_SVC_USER=""
  PREV_SVC_GROUP=""
  if [[ -f /etc/systemd/system/discovery-web.service ]]; then
    PREV_SVC_USER="$(awk -F= '/^User=/{print $2; exit}' /etc/systemd/system/discovery-web.service | tr -d '[:space:]')"
    PREV_SVC_GROUP="$(awk -F= '/^Group=/{print $2; exit}' /etc/systemd/system/discovery-web.service | tr -d '[:space:]')"
  fi
  if [[ -z "$PREV_SVC_USER" && -f "$APP_DIR/.env" ]]; then
    PREV_SVC_USER="$(grep -E '^SVC_USER=' "$APP_DIR/.env" | head -n1 | cut -d= -f2- | tr -d '[:space:]' || true)"
  fi
  [[ -n "$PREV_SVC_USER" && -z "$PREV_SVC_GROUP" ]] && PREV_SVC_GROUP="$(id -gn "$PREV_SVC_USER" 2>/dev/null || echo "$PREV_SVC_USER")"
}

choose_service_user() {
  detect_previous_service_user
  local default_user="${PREV_SVC_USER:-navidrome}"
  id "$default_user" >/dev/null 2>&1 || default_user="www-data"
  local users
  users="$(awk -F: '$3>=100 && $3<65534 {printf "%s ", $1}' /etc/passwd)"
  echo "Users: $users"
  local chosen
  chosen="$(ask "Service user" "$default_user")"
  id "$chosen" >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin "$chosen"
  SVC_USER="$chosen"
  SVC_GROUP="$(id -gn "$SVC_USER")"
  [[ -n "$PREV_SVC_USER" && "$PREV_SVC_USER" != "$SVC_USER" ]] && USER_CHANGED=1 || USER_CHANGED=0
}

run_check() {
  detect_previous_service_user
  [[ -f "$APP_DIR/.env" ]] && { set -a; . "$APP_DIR/.env"; set +a; }
  local port="${WEB_PORT:-8765}"
  echo "Service user: ${PREV_SVC_USER:-none}"
  systemctl is-active discovery-web.service 2>/dev/null || true
  systemctl show -p ActiveState,Result discovery-mb-prefetch.service 2>/dev/null || true
  systemctl list-timers --no-pager discovery-mb-prefetch.timer 2>/dev/null || true
  echo "Log path: $LOGS_DIR/daily_discovery.log"
  [[ -f "$APP_DIR/mb_cache.json" ]] && echo "Cache: present ($(stat -c %y "$APP_DIR/mb_cache.json" 2>/dev/null || true))" || echo "Cache: missing"
  command -v "${YADAL_BIN:-/usr/local/bin/yadal}" >/dev/null 2>&1 && echo "yadal: ok" || echo "yadal: missing"
  ss -tln 2>/dev/null | grep -q ":${port} " && echo "Port ${port}: listening" || echo "Port ${port}: closed"
  exit 0
}

run_remove() {
  if [[ "$EUID" -ne 0 ]]; then
    err "Run as root: sudo $0 --remove"
    exit 1
  fi

  detect_previous_service_user
  local target_user="${PREV_SVC_USER:-navidrome}"

  log "Удаление Daily Discovery / Remove Daily Discovery"
  echo "Будет удалено / Will be removed:"
  echo "  - systemd: discovery-web.service, discovery-mb-prefetch.service, discovery-mb-prefetch.timer"
  echo "  - cron: задача daily_discovery.py у пользователя '${target_user}'"
  echo "  - каталог приложения: ${APP_DIR} (включая .env, логи, кэш и venv)"
  echo "  - музыка (${MUSIC_ROOT:-не указан}) и конфиги Nginx затронуты НЕ будут."
  echo

  if ! ask_yn "Точно удалить Daily Discovery? / Are you sure you want to remove Daily Discovery?" "n"; then
    warn "Удаление отменено / Removal cancelled."
    exit 0
  fi

  systemctl stop discovery-web.service discovery-mb-prefetch.timer discovery-mb-prefetch.service 2>/dev/null || true
  systemctl disable discovery-web.service discovery-mb-prefetch.timer 2>/dev/null || true
  rm -f /etc/systemd/system/discovery-web.service \
        /etc/systemd/system/discovery-mb-prefetch.service \
        /etc/systemd/system/discovery-mb-prefetch.timer
  systemctl daemon-reload

  if id "$target_user" >/dev/null 2>&1; then
    local tmp_cron old_cron
    if old_cron="$(crontab -u "$target_user" -l 2>/dev/null)"; then
      tmp_cron="$(mktemp)"
      printf "%s\n" "$old_cron" | grep -vE '^\S+ \S+ \S+ \S+ \S+ .*daily_discovery\.py' > "$tmp_cron" || true
      if [[ -s "$tmp_cron" ]]; then
        crontab -u "$target_user" "$tmp_cron"
      else
        crontab -u "$target_user" -r 2>/dev/null || true
      fi
      rm -f "$tmp_cron"
      ok "Cron очищен для ${target_user}"
    fi
  fi

  if [[ -d "$APP_DIR" ]]; then
    rm -rf "$APP_DIR"
    ok "Удалён каталог ${APP_DIR}"
  fi
  rm -f /tmp/daily_discovery.lock

  if [[ -f "$HTPASSWD_FILE" ]] && ask_yn "Удалить файл паролей Nginx (${HTPASSWD_FILE})?" "n"; then
    rm -f "$HTPASSWD_FILE"
    ok "Удалён ${HTPASSWD_FILE}"
  fi

  if [[ -f /usr/local/bin/yadal ]] && ask_yn "Удалить бинарник /usr/local/bin/yadal?" "n"; then
    rm -f /usr/local/bin/yadal
    ok "Удалён /usr/local/bin/yadal"
  fi

  echo
  ok "Готово. Если добавляли блок в Nginx, удалите участок '# --- Daily Discovery BEGIN ---' ... '# --- Daily Discovery END ---' и выполните 'sudo nginx -t && sudo systemctl reload nginx'."
  exit 0
}

check_api_credentials() {
  local nd_url="$1" nd_user="$2" nd_pass="$3" lb_user="$4" lb_token="$5"
  local code
  code="$(curl -s -o /dev/null -w '%{http_code}' "${nd_url%/}/rest/ping.view?u=${nd_user}&p=${nd_pass}&v=1.16.1&c=DailyDiscovery&f=json" || echo 000)"
  if [[ "$code" == "403" || "$code" == "401" ]]; then
    warn "Navidrome API returned HTTP $code"
    return 1
  fi
  if [[ -n "$lb_token" ]]; then
    code="$(curl -s -o /dev/null -w '%{http_code}' -H "Authorization: Token ${lb_token}" "https://api.listenbrainz.org/1/validate-token" || echo 000)"
    if [[ "$code" == "403" || "$code" == "401" ]]; then
      warn "ListenBrainz API returned HTTP $code"
      return 1
    fi
  fi
  return 0
}

acquire_yadal_binary() {
  detect_repo_url
  local arch pkg_arch url tmp_bin
  arch="$(uname -m)"
  case "$arch" in
    x86_64)  pkg_arch="amd64" ;;
    aarch64) pkg_arch="arm64" ;;
    *)       pkg_arch="$arch" ;;
  esac
  if command -v yadal >/dev/null 2>&1 && ask_yn "Use existing yadal at $(command -v yadal)?" "y"; then
    YADAL_BIN_SELECTED="$(command -v yadal)"
    return 0
  fi
  while true; do
    url="${REPO_URL}/releases/latest/download/yadal-linux-${pkg_arch}"
    tmp_bin="$(mktemp)"
    if curl -fsSL "$url" -o "$tmp_bin" && [[ -s "$tmp_bin" ]]; then
      install -m 0755 "$tmp_bin" /usr/local/bin/yadal
      rm -f "$tmp_bin"
      YADAL_BIN_SELECTED="/usr/local/bin/yadal"
      ok "Downloaded yadal ($pkg_arch)"
      return 0
    fi
    rm -f "$tmp_bin"
    warn "Failed to download yadal from $url"
    echo "1) Enter custom repo URL  2) Specify local binary path  3) Build from source  4) Skip"
    local choice
    choice="$(ask "Option [1-4]" "3")"
    case "$choice" in
      1) REPO_URL="$(ask "Repository URL" "$REPO_URL")" ;;
      2)
        local p
        p="$(ask "Path to yadal binary" "")"
        if [[ -x "$p" ]]; then install -m 0755 "$p" /usr/local/bin/yadal; YADAL_BIN_SELECTED="/usr/local/bin/yadal"; return 0; fi
        ;;
      3)
        for pkg in build-essential pkg-config libssl-dev; do
          dpkg -s "$pkg" >/dev/null 2>&1 || INSTALLED_BUILD_PKGS+=("$pkg")
        done
        [[ ${#INSTALLED_BUILD_PKGS[@]} -gt 0 ]] && apt-get install -y "${INSTALLED_BUILD_PKGS[@]}"
        if ! command -v cargo >/dev/null 2>&1; then
          INSTALLED_RUSTUP=1
          curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --default-toolchain stable --profile minimal --no-modify-path
          export PATH="$HOME/.cargo/bin:$PATH"
        fi
        CARGO_PROFILE_RELEASE_DEBUG=0 CARGO_INCREMENTAL=0 cargo install --git https://codeberg.org/tomkoid/yadal --locked
        install -m 0755 "$(command -v yadal)" /usr/local/bin/yadal
        YADAL_BIN_SELECTED="/usr/local/bin/yadal"
        YADAL_BUILT_BY_SCRIPT=1
        return 0
        ;;
      4) return 0 ;;
    esac
  done
}

cleanup_yadal_build_env() {
  [[ "$YADAL_BUILT_BY_SCRIPT" -eq 0 && "$INSTALLED_RUSTUP" -eq 0 && ${#INSTALLED_BUILD_PKGS[@]} -eq 0 ]] && return 0
  if ask_yn "Clean up yadal build environment? / Очистить окружение сборки yadal?" "y"; then
    [[ "$INSTALLED_RUSTUP" -eq 1 ]] && { rustup self uninstall -y || true; rm -rf "$HOME/.rustup" "$HOME/.cargo"; }
    [[ ${#INSTALLED_BUILD_PKGS[@]} -gt 0 ]] && { apt-get purge -y "${INSTALLED_BUILD_PKGS[@]}" || true; apt-get autoremove -y || true; }
  fi
}

write_yadal_toml_if_safe() {
  local path="$1" tpl="$2" qual="$3"
  mkdir -p "$(dirname "$path")"
  if [[ -f "$path" ]]; then
    if ! grep -q '^\[download\]' "$path"; then
      warn "Unsupported TOML format in $path; keeping original"
      return 0
    fi
    python3 - "$path" "$tpl" "$qual" <<'PY'
import pathlib, re, sys
p, tpl, qual = pathlib.Path(sys.argv[1]), sys.argv[2], sys.argv[3]
txt = p.read_text(encoding="utf-8")
tpl_esc = tpl.replace("'", "''")
txt = re.sub(r"(?m)^output_template\s*=.*$", f"output_template = '{tpl_esc}'", txt)
txt = re.sub(r"(?m)^audio_quality\s*=.*$", f'audio_quality = "{qual}"', txt)
p.write_text(txt, encoding="utf-8")
PY
    return 0
  fi
  cat > "$path" <<EOF
[download]
output_path = "~/Music/yadal"
output_template = '${tpl}'
audio_quality = "${qual}"
max_parallel = 5
[tags]
enable = true
EOF
}

configure_nginx_flow() {
  local port="$1"
  local snippet
  snippet="$(cat <<EOF
# --- Daily Discovery BEGIN ---
location ^~ /run/updatedailydiscovery/ {
    auth_basic "Restricted";
    auth_basic_user_file ${HTPASSWD_FILE};
    proxy_pass http://127.0.0.1:${port}/;
    proxy_http_version 1.1;
    proxy_set_header Host \$host;
    proxy_set_header X-Real-IP \$remote_addr;
    proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto \$scheme;
    proxy_set_header X-Forwarded-Prefix /run/updatedailydiscovery;
    proxy_read_timeout 1600s;
    proxy_send_timeout 1600s;
    proxy_buffering off;
}
location = /run/updatedailydiscovery { return 301 /run/updatedailydiscovery/; }
# --- Daily Discovery END ---
EOF
)"
  if ! ask_yn "Configure Nginx location block automatically?" "n"; then
    echo "$snippet"
    return 0
  fi
  local ng_file
  ng_file="$(ask "Nginx site file" "/etc/nginx/sites-enabled/default")"
  local real_ng
  real_ng="$(readlink -f "$ng_file" 2>/dev/null || echo "$ng_file")"
  local matches
  matches="$(grep -n 'server_name' "$real_ng" || true)"
  echo "$matches"
  local backup_dir="/var/backups/daily_discovery"
  mkdir -p "$backup_dir"
  local backup="$backup_dir/$(basename "$real_ng").$(date +%Y%m%d_%H%M%S).bak"
  cp -a "$real_ng" "$backup"
  python3 - "$real_ng" "$snippet" <<'PY'
import pathlib, re, sys
p, snippet = pathlib.Path(sys.argv[1]), sys.argv[2]
txt = p.read_text(encoding="utf-8")
txt = re.sub(r"# --- Daily Discovery BEGIN ---.*?# --- Daily Discovery END ---\n?", "", txt, flags=re.S)
idx = txt.rfind("}")
if idx == -1: sys.exit(2)
p.write_text(txt[:idx] + "\n" + snippet + "\n" + txt[idx:], encoding="utf-8")
PY
  if nginx -t && systemctl reload nginx; then
    ok "Nginx reloaded (backup: $backup)"
  else
    cp -a "$backup" "$real_ng"
    systemctl reload nginx || true
    err "Nginx reload failed; rolled back from $backup"
    echo "$snippet"
  fi
}

deploy_files_and_perms() {
  mkdir -p "$APP_DIR" "$LOGS_DIR" "$APP_DIR/config/yadal/.cache" "$APP_DIR/config_single/yadal" "$APP_DIR/config_album/yadal"
  for f in i18n.py daily_discovery.py mb_prefetch.py web_panel.py index.html requirements.txt; do
    [[ -f "$SRC_DIR/$f" ]] && cp -f "$SRC_DIR/$f" "$APP_DIR/$f"
  done
  chown -R root:root "$APP_DIR"
  chmod 0755 "$APP_DIR"
  chown -R "$SVC_USER:$SVC_GROUP" "$LOGS_DIR" "$APP_DIR/config" "$APP_DIR/config_single" "$APP_DIR/config_album"
  [[ -f "$APP_DIR/.env" ]] && { chown "$SVC_USER:$SVC_GROUP" "$APP_DIR/.env"; chmod 0600 "$APP_DIR/.env"; }
  for f in "$APP_DIR/discovery_state.json" "$APP_DIR/discovery_blacklist.json" "$APP_DIR/mb_cache.json"; do
    [[ -f "$f" ]] && { chown "$SVC_USER:$SVC_GROUP" "$f"; chmod 0660 "$f"; }
  done
}

setup_venv() {
  python3 -m venv "$APP_DIR/venv"
  if ! "$APP_DIR/venv/bin/pip" install --no-input -r "$APP_DIR/requirements.txt"; then
    "$APP_DIR/venv/bin/pip" install --no-input fastapi==0.115.6 uvicorn==0.34.0 python-multipart==0.0.20
  fi
  chown -R root:root "$APP_DIR/venv"
}

install_units_and_cron() {
  local music_root="${MUSIC_ROOT:-/srv/music}"
  local web_port="${WEB_PORT:-8765}"
  local sleep_max="${CRON_SLEEP_MAX_SEC:-129600}"

  cat > /etc/systemd/system/discovery-web.service <<EOF
[Unit]
Description=Daily Discovery Web Panel
After=network.target

[Service]
Type=simple
User=${SVC_USER}
Group=${SVC_GROUP}
WorkingDirectory=${APP_DIR}
EnvironmentFile=-${APP_DIR}/.env
ExecStart=${APP_DIR}/venv/bin/uvicorn web_panel:app --host 127.0.0.1 --port ${web_port}
Restart=always
RestartSec=5
NoNewPrivileges=true
ReadWritePaths=${LOGS_DIR} ${APP_DIR}/config ${APP_DIR}/config_single ${APP_DIR}/config_album ${APP_DIR}/.env /tmp ${music_root}

[Install]
WantedBy=multi-user.target
EOF

  cat > /etc/systemd/system/discovery-mb-prefetch.service <<EOF
[Unit]
Description=Daily Discovery MusicBrainz Cache Prefetcher
After=network-online.target

[Service]
Type=oneshot
User=${SVC_USER}
Group=${SVC_GROUP}
WorkingDirectory=${APP_DIR}
EnvironmentFile=-${APP_DIR}/.env
ExecStart=/usr/bin/flock -n /tmp/daily_discovery.lock /usr/bin/python3 -u ${APP_DIR}/mb_prefetch.py
EOF

  cat > /etc/systemd/system/discovery-mb-prefetch.timer <<EOF
[Unit]
Description=Prefetch MusicBrainz recording cache
[Timer]
OnCalendar=*:0/20
RandomizedDelaySec=15m
Persistent=true
[Install]
WantedBy=timers.target
EOF

  systemctl daemon-reload
  systemctl enable --now discovery-web.service discovery-mb-prefetch.timer
  systemctl restart discovery-web.service

  local cron_line="0 4 * * 2 sleep \$((RANDOM * 4 % ${sleep_max})) && cd ${APP_DIR} && /usr/bin/flock -n /tmp/daily_discovery.lock /usr/bin/python3 ${APP_DIR}/daily_discovery.py >> ${LOGS_DIR}/cron.log 2>&1"
  local tmp_cron old_cron
  tmp_cron="$(mktemp)"
  if old_cron="$(crontab -u "$SVC_USER" -l 2>/dev/null)"; then
    printf "%s\n" "$old_cron" | grep -vE '^\S+ \S+ \S+ \S+ \S+ .*daily_discovery\.py' > "$tmp_cron" || true
  fi
  echo "$cron_line" >> "$tmp_cron"
  crontab -u "$SVC_USER" "$tmp_cron"
  rm -f "$tmp_cron"

  if [[ "$USER_CHANGED" -eq 1 && -n "$PREV_SVC_USER" && "$PREV_SVC_USER" != "$SVC_USER" ]]; then
    if old_cron="$(crontab -u "$PREV_SVC_USER" -l 2>/dev/null)"; then
      tmp_cron="$(mktemp)"
      printf "%s\n" "$old_cron" | grep -vE '^\S+ \S+ \S+ \S+ \S+ .*daily_discovery\.py' > "$tmp_cron" || true
      if [[ -s "$tmp_cron" ]]; then crontab -u "$PREV_SVC_USER" "$tmp_cron"; else crontab -u "$PREV_SVC_USER" -r 2>/dev/null || true; fi
      rm -f "$tmp_cron"
    fi
  fi
}

collect_env() {
  [[ -f "$APP_DIR/.env" ]] && { set -a; . "$APP_DIR/.env"; set +a; }
  local nd_url nd_user nd_pass lb_user lb_token web_user web_pass web_port
  while true; do
    nd_url="$(ask "Navidrome URL" "${NAVIDROME_URL:-http://127.0.0.1:4533}")"
    nd_user="$(ask "Navidrome user" "${ND_USER:-admin}")"
    nd_pass="$(ask_secret "Navidrome password" "${ND_PASS:-}")"
    lb_user="$(ask "ListenBrainz user" "${LISTENBRAINZ_USER:-}")"
    lb_token="$(ask_secret "ListenBrainz token" "${LISTENBRAINZ_TOKEN:-}")"
    check_api_credentials "$nd_url" "$nd_user" "$nd_pass" "$lb_user" "$lb_token" && break
    ask_yn "Retry credentials?" "y" || break
  done
  web_user="$(ask "Web UI user" "${WEB_USER:-admin}")"
  web_pass="$(ask_secret "Web UI password" "${WEB_PASS:-}")"
  web_port="$(ask "Web UI port" "${WEB_PORT:-8765}")"
  local ua_url ua_email mb_ua
  ua_url="$(ask "Site URL" "https://example.com")"
  ua_email="$(ask "Contact email" "admin@example.com")"
  mb_ua="DailyDiscoveryYadal/1.0 (${ua_url}; ${ua_email})"
  local nc_enabled="0" nc_occ="" nc_user="${NEXTCLOUD_USER:-}" nc_disc="${NC_PATH_DISCOVERY:-}" nc_var="${NC_PATH_VARIOUS:-}" nc_var_alb="${NC_PATH_VARIOUS_ALBUMS:-}" nc_music="${NC_PATH_MUSIC:-}"
  if ask_yn "Enable Nextcloud scan?" "${NEXTCLOUD_ENABLED:+y}"; then
    nc_enabled="1"
    nc_occ="$(ask "occ command" "${NEXTCLOUD_OCC_CMD:-php /var/www/nextcloud/occ}")"
    nc_user="$(ask "Nextcloud user" "${NEXTCLOUD_USER:-admin}")"
    nc_music="$(ask "Nextcloud path for music" "$nc_music")"
    nc_disc="$(ask "Nextcloud path for DailyDiscovery" "$nc_disc")"
    nc_var="$(ask "Nextcloud path for Various" "$nc_var")"
    nc_var_alb="$(ask "Nextcloud path for Various Albums" "$nc_var_alb")"
  fi
  local music_root="${MUSIC_ROOT:-/srv/music}"
  music_root="$(ask "Music root" "$music_root")"
  local discovery_dir="${DISCOVERY_DIR:-$music_root/DailyDiscovery}"
  local various_dir="${VARIOUS_DIR:-$music_root/Various}"
  local various_albums_dir="${VARIOUS_ALBUMS_DIR:-$music_root/Various Albums}"
  local audio_quality
  audio_quality="$(ask "yadal quality" "hi-res")"
  local tpl_single='{{ album.artists[0] }} - {{ album.title }} - {{ track.title }}{% if track.version %} ({{ track.version }}){% endif %}{% if track.explicit %} (Explicit){% endif %}.{{ track.extension }}'
  local tpl_album='{{ album.artists[0] }} - {{ album.title }}{% if album.version %} ({{ album.version }}){% endif %}/{{ "%02d"|format(track.number) }} {{ track.title }}{% if track.version %} ({{ track.version }}){% endif %}{% if track.explicit %} (Explicit){% endif %}.{{ track.extension }}'
  local tpl_music='{{ album.artists[0] }}/{{ album.artists[0] }} - {{ album.title }}{% if album.version %} ({{ album.version }}){% endif %}/{{ "%02d"|format(track.number) }} {{ track.title }}{% if track.version %} ({{ track.version }}){% endif %}{% if track.explicit %} (Explicit){% endif %}.{{ track.extension }}'
  write_yadal_toml_if_safe "$APP_DIR/config_single/yadal/config.toml" "$tpl_single" "$audio_quality"
  write_yadal_toml_if_safe "$APP_DIR/config_album/yadal/config.toml" "$tpl_album" "$audio_quality"
  write_yadal_toml_if_safe "$APP_DIR/config/yadal/config.toml" "$tpl_music" "$audio_quality"

  cat > "$APP_DIR/.env" <<EOF
SVC_USER=${SVC_USER}
UI_LANG=${UI_LANG}
LANG=${SYS_LOCALE}
LC_ALL=${SYS_LOCALE}
NAVIDROME_URL=${nd_url}
ND_USER=${nd_user}
ND_PASS=${nd_pass}
LISTENBRAINZ_USER=${lb_user}
LISTENBRAINZ_TOKEN=${lb_token}
MB_USER_AGENT=${mb_ua}
WEB_USER=${web_user}
WEB_PASS=${web_pass}
WEB_PORT=${web_port}
YADAL_BIN=${YADAL_BIN_SELECTED}
TIDAL_COUNTRY=${TIDAL_COUNTRY:-US}
NEXTCLOUD_ENABLED=${nc_enabled}
NEXTCLOUD_OCC_CMD=${nc_occ}
NEXTCLOUD_USER=${nc_user}
NC_PATH_MUSIC=${nc_music}
NC_PATH_DISCOVERY=${nc_disc}
NC_PATH_VARIOUS=${nc_var}
NC_PATH_VARIOUS_ALBUMS=${nc_var_alb}
MUSIC_ROOT=${music_root}
DISCOVERY_DIR=${discovery_dir}
VARIOUS_DIR=${various_dir}
VARIOUS_ALBUMS_DIR=${various_albums_dir}
RETENTION_DAYS=${RETENTION_DAYS:-30}
MB_RETRY_DELAY_MINUTES=${MB_RETRY_DELAY_MINUTES:-15}
CRON_SLEEP_MAX_SEC=${CRON_SLEEP_MAX_SEC:-129600}
EOF
  chmod 0600 "$APP_DIR/.env" && chown "$SVC_USER:$SVC_GROUP" "$APP_DIR/.env"

  if command -v htpasswd >/dev/null 2>&1 && [[ -n "$web_user" && -n "$web_pass" ]]; then
    mkdir -p "$(dirname "$HTPASSWD_FILE")"
    if [[ -f "$HTPASSWD_FILE" ]]; then
      printf "%s\n" "$web_pass" | htpasswd -i -b "$HTPASSWD_FILE" "$web_user" >/dev/null
    else
      printf "%s\n" "$web_pass" | htpasswd -i -c -b "$HTPASSWD_FILE" "$web_user" >/dev/null
    fi
  fi
  configure_nginx_flow "$web_port"
  echo "Summary: .env=$APP_DIR/.env (secrets: ND_PASS, WEB_PASS, LISTENBRAINZ_TOKEN)"
  echo "Services: discovery-web.service, discovery-mb-prefetch.service, discovery-mb-prefetch.timer"
}

[[ "$MODE" == "check" ]] && run_check
[[ "$MODE" == "remove" ]] && run_remove
[[ "$MODE" == "dry_run" ]] && { [[ -f "$APP_DIR/.env" ]] && { set -a; . "$APP_DIR/.env"; set +a; }; python3 "$APP_DIR/daily_discovery.py" --dry-run; exit $?; }

choose_language
maybe_wrap_in_screen

if [[ "$MODE" == "lang" ]]; then
  detect_distro
  ensure_system_locale "$UI_LANG"
  detect_previous_service_user
  sed -i "s/^UI_LANG=.*/UI_LANG=${UI_LANG}/" "$APP_DIR/.env"
  systemctl restart discovery-web.service || true
  exit 0
fi

detect_distro
if [[ "$MODE" == "install" ]]; then
  choose_service_user
  apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y python3 python3-venv python3-pip ffmpeg curl git util-linux apache2-utils ca-certificates locales
  ensure_system_locale "$UI_LANG"
  deploy_files_and_perms
  setup_venv
  acquire_yadal_binary
  collect_env
  install_units_and_cron
  cleanup_yadal_build_env
  if ask_yn "Run read-only --dry-run check now?" "y"; then
    sudo -u "$SVC_USER" "$APP_DIR/venv/bin/python" "$APP_DIR/daily_discovery.py" --dry-run || true
    echo "Repeat later: sudo -u $SVC_USER $APP_DIR/venv/bin/python $APP_DIR/daily_discovery.py --dry-run"
  fi
elif [[ "$MODE" == "update" ]]; then
  detect_previous_service_user
  SVC_USER="${PREV_SVC_USER:-navidrome}"; SVC_GROUP="$(id -gn "$SVC_USER")"
  ensure_system_locale "$UI_LANG"
  deploy_files_and_perms
  setup_venv
  install_units_and_cron
elif [[ "$MODE" == "reconfigure" ]]; then
  choose_service_user
  ensure_system_locale "$UI_LANG"
  collect_env
  deploy_files_and_perms
  install_units_and_cron
fi
ok "Done."