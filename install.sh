#!/usr/bin/env bash
set -euo pipefail

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="/opt/daily_discovery"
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

# Отслеживание того, что установил сам скрипт для сборки yadal
INSTALLED_RUSTUP=0
INSTALLED_BUILD_PKGS=()
YADAL_BUILT_BY_SCRIPT=0
SCREEN_SESSION_NAME="daily_discovery_install"
ORIG_ARGS=("$@")

while [[ $# -gt 0 ]]; do
  case "$1" in
    --check|--dry-run) MODE="check"; shift ;;
    --update)          MODE="update"; shift ;;
    --reconfigure)     MODE="reconfigure"; shift ;;
    --lang)            MODE="lang"; UI_LANG_ARG="${2:-}"; shift 2 ;;
    *) echo "Usage: $0 [--check | --update | --reconfigure | --lang <en|de|es|ru|uk|zh|ja>]"; exit 1 ;;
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
  if [[ -n "$default" ]]; then read -r -s -p "$prompt [Enter = keep current]: " var || true; echo >&2; echo "${var:-$default}"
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

maybe_wrap_in_screen() {
  # Предлагаем screen только для интерактивной установки/реконфига, если мы ещё не в screen/tmux
  [[ "$MODE" != "install" ]] && return 0
  [[ -n "${STY:-}" || -n "${TMUX:-}" ]] && return 0
  [[ ! -t 0 ]] && return 0

  echo
  echo "Tip: building yadal from source can take 5-15+ minutes and may drop over SSH."
  echo "Подсказка: сборка yadal может занять 5-15+ минут, при обрыве SSH установка прервётся."
  if ask_yn "Launch installation inside 'screen' to protect against SSH disconnects? / Запустить установку через screen?" "y"; then
    if ! command -v screen >/dev/null 2>&1; then
      log "Installing screen..."
      case "$PKG_MGR" in
        apt)    apt-get update -qq && apt-get install -y screen ;;
        pacman) pacman -Sy --noconfirm --needed screen ;;
        dnf)    dnf install -y screen ;;
        *)      warn "Cannot install screen automatically; continuing without screen."; return 0 ;;
      esac
    fi
    echo
    ok "Starting screen session: $SCREEN_SESSION_NAME"
    echo "  If SSH disconnects, reconnect and run:  screen -r $SCREEN_SESSION_NAME"
    echo "  Если SSH оборвётся, вернитесь командой: screen -r $SCREEN_SESSION_NAME"
    echo "  List active sessions / Список сессий:   screen -ls"
    echo
    sleep 2
    exec screen -S "$SCREEN_SESSION_NAME" "$0" "${ORIG_ARGS[@]}"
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
  if [[ -n "$PREV_SVC_USER" && -z "$PREV_SVC_GROUP" ]]; then
    PREV_SVC_GROUP="$(id -gn "$PREV_SVC_USER" 2>/dev/null || echo "$PREV_SVC_USER")"
  fi
}

list_existing_users() {
  awk -F: '
    $3 >= 100 && $3 < 65534 && $1 !~ /^(nobody|systemd-|_|messagebus|syslog|uuidd|sshd|polkitd|rtkit|avahi|colord|geoclue|pulse|pipewire|cups|lp|mail|news|uucp|proxy|www-data|backup|irc|list|gnats|man|games)/ {
      printf "%s ", $1
    }
  ' /etc/passwd
  for common in navidrome www-data nextcloud jellyfin; do
    if id "$common" >/dev/null 2>&1; then
      printf "%s " "$common"
    fi
  done | awk '{for(i=1;i<=NF;i++) if(!seen[$i]++) out=out (out?" ":"") $i} END{print out}'
}

choose_service_user() {
  detect_previous_service_user
  local default_user="$SVC_USER"
  if [[ -n "$PREV_SVC_USER" ]]; then
    default_user="$PREV_SVC_USER"
  elif ! id "$default_user" >/dev/null 2>&1 && id "www-data" >/dev/null 2>&1; then
    default_user="www-data"
  fi

  local candidates
  candidates="$(list_existing_users || true)"
  if [[ "$UI_LANG" == "ru" ]]; then
    log "Выбор системного пользователя для сервисов и cron"
    [[ -n "$candidates" ]] && echo "  Найденные пользователи: $candidates"
    echo "  Можно выбрать из списка или ввести имя вручную."
  else
    log "Select system user for services and cron"
    [[ -n "$candidates" ]] && echo "  Found users: $candidates"
    echo "  Choose from the list or enter a username manually."
  fi

  local chosen
  while true; do
    local prompt_txt="Service user"
    [[ "$UI_LANG" == "ru" ]] && prompt_txt="Пользователь службы"
    chosen="$(ask "$prompt_txt" "$default_user")"
    chosen="$(echo "$chosen" | tr -d '[:space:]')"
    [[ -z "$chosen" ]] && continue
    if id "$chosen" >/dev/null 2>&1; then
      SVC_USER="$chosen"
      SVC_GROUP="$(id -gn "$SVC_USER")"
      break
    fi
    warn "User '$chosen' not found."
    local create_prompt="Create system user '$chosen'?"
    [[ "$UI_LANG" == "ru" ]] && create_prompt="Создать системного пользователя '$chosen'?"
    if ask_yn "$create_prompt" "n"; then
      useradd --system --no-create-home --shell /usr/sbin/nologin "$chosen"
      SVC_USER="$chosen"
      SVC_GROUP="$(id -gn "$SVC_USER")"
      ok "Created $SVC_USER:$SVC_GROUP"
      break
    fi
  done

  if [[ -n "$PREV_SVC_USER" && "$PREV_SVC_USER" != "$SVC_USER" ]]; then
    USER_CHANGED=1
    warn "Service user changed: $PREV_SVC_USER -> $SVC_USER"
  else
    USER_CHANGED=0
  fi
  ok "Using user: ${SVC_USER}:${SVC_GROUP}"
}

map_sys_locale() {
  case "$1" in
    de) echo "de_DE.UTF-8" ;;
    es) echo "es_ES.UTF-8" ;;
    ru) echo "ru_RU.UTF-8" ;;
    uk) echo "uk_UA.UTF-8" ;;
    zh) echo "zh_CN.UTF-8" ;;
    ja) echo "ja_JP.UTF-8" ;;
    *)  echo "C.UTF-8" ;;
  esac
}

ensure_system_locale() {
  local lang="$1"
  local target_loc
  target_loc="$(map_sys_locale "$lang")"
  SYS_LOCALE="$target_loc"
  [[ "$lang" == "en" ]] && return 0

  if command -v locale >/dev/null 2>&1 && locale -a 2>/dev/null | grep -iqE "^${target_loc%.UTF-8}\.utf-?8$"; then
    ok "System locale $target_loc is already available"
    return 0
  fi

  log "Installing/generating system locale: $target_loc"
  case "$PKG_MGR" in
    apt)
      apt-get install -y locales >/dev/null 2>&1 || true
      if [[ -f /etc/locale.gen ]]; then
        sed -i "s/^# *\(${target_loc} UTF-8\)/\1/" /etc/locale.gen || true
        grep -q "^${target_loc} UTF-8" /etc/locale.gen || echo "${target_loc} UTF-8" >> /etc/locale.gen
        locale-gen "$target_loc" || locale-gen || true
      fi
      ;;
    pacman)
      if [[ -f /etc/locale.gen ]]; then
        sed -i "s/^# *\(${target_loc} UTF-8\)/\1/" /etc/locale.gen || true
        grep -q "^${target_loc} UTF-8" /etc/locale.gen || echo "${target_loc} UTF-8" >> /etc/locale.gen
        locale-gen || true
      fi
      ;;
    dnf)
      local pkg="glibc-langpack-${lang}"
      dnf install -y "$pkg" || warn "Failed to install $pkg"
      ;;
  esac
}

choose_language() {
  local current="${UI_LANG:-en}"
  if [[ -f "$APP_DIR/.env" ]]; then
    local existing_lang
    existing_lang="$(grep -E '^UI_LANG=' "$APP_DIR/.env" | head -n1 | cut -d= -f2- || true)"
    [[ -n "$existing_lang" ]] && current="$existing_lang"
  fi
  echo
  echo "Select language / Sprache / Idioma / Язык / Мова / 语言 / 言語:"
  echo "  1) en — English (default)"
  echo "  2) de — Deutsch"
  echo "  3) es — Español"
  echo "  4) ru — Русский"
  echo "  5) uk — Українська"
  echo "  6) zh — 中文"
  echo "  7) ja — 日本語"
  echo "Note: this locale is used for logs, system messages, and as the web UI default."
  echo "To change it globally later, run: sudo $0 --lang <en|de|es|ru|uk|zh|ja>"
  local choice
  choice="$(ask "Language [1-7 or code]" "$current")"
  case "$choice" in
    1|en) UI_LANG="en" ;; 2|de) UI_LANG="de" ;; 3|es) UI_LANG="es" ;;
    4|ru) UI_LANG="ru" ;; 5|uk) UI_LANG="uk" ;; 6|zh) UI_LANG="zh" ;; 7|ja) UI_LANG="ja" ;;
    *) UI_LANG="en" ;;
  esac
  ensure_system_locale "$UI_LANG"
  ok "Selected locale: $UI_LANG ($SYS_LOCALE)"
}

set_locale_only() {
  detect_previous_service_user
  [[ -n "$PREV_SVC_USER" ]] && { SVC_USER="$PREV_SVC_USER"; SVC_GROUP="${PREV_SVC_GROUP:-$PREV_SVC_USER}"; }
  local lang="${1:-}"
  if [[ -z "$lang" ]]; then
    choose_language
  else
    case "$lang" in
      en|de|es|ru|uk|zh|ja) UI_LANG="$lang" ;;
      *) err "Unsupported locale: $lang (allowed: en, de, es, ru, uk, zh, ja)"; exit 1 ;;
    esac
    ensure_system_locale "$UI_LANG"
  fi
  mkdir -p "$APP_DIR"
  python3 - "$APP_DIR/.env" "$UI_LANG" "$SYS_LOCALE" "$SVC_USER" <<'PY'
import pathlib, re, sys
p, lang, loc, svc_user = pathlib.Path(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[4]
txt = p.read_text(encoding="utf-8") if p.exists() else ""
for k, v in [("UI_LANG", lang), ("LANG", loc), ("LC_ALL", loc), ("SVC_USER", svc_user)]:
    if re.search(rf"^{k}=.*$", txt, flags=re.M):
        txt = re.sub(rf"^{k}=.*$", f"{k}={v}", txt, flags=re.M)
    else:
        txt = (txt.rstrip() + "\n" if txt else "") + f"{k}={v}\n"
p.write_text(txt, encoding="utf-8")
PY
  chown "$SVC_USER:$SVC_GROUP" "$APP_DIR/.env" 2>/dev/null || true
  chmod 0600 "$APP_DIR/.env" 2>/dev/null || true
  systemctl restart discovery-web.service 2>/dev/null || true
  ok "Global locale updated to $UI_LANG ($SYS_LOCALE)"
}

check_root() {
  if [[ "$MODE" != "check" && "$EUID" -ne 0 ]]; then err "Run as root (sudo $0 $*)"; exit 1; fi
}

run_check() {
  detect_distro
  detect_previous_service_user
  log "Dry-run check (--check)"
  echo "  OS: ${OS_ID} (like: ${OS_LIKE:-none}), PKG_MGR: ${PKG_MGR}"
  echo "  Current service user: ${PREV_SVC_USER:-none}"
  for bin in python3 pip3 ffmpeg curl git flock screen nginx htpasswd cargo rustc yadal; do
    command -v "$bin" >/dev/null 2>&1 && ok "$bin -> $(command -v "$bin")" || warn "$bin not found"
  done
  ss -tulpn 2>/dev/null | grep -q ":8765 " && warn "Port 8765 is in use" || ok "Port 8765 is free"
  [[ -f "$APP_DIR/.env" ]] && ok "Found $APP_DIR/.env" || warn "$APP_DIR/.env missing"
  exit 0
}

install_packages() {
  detect_distro
  log "Installing packages ($PKG_MGR)"
  case "$PKG_MGR" in
    apt)    apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y python3 python3-venv python3-pip ffmpeg curl git util-linux apache2-utils ca-certificates locales screen ;;
    pacman) pacman -Sy --noconfirm --needed python ffmpeg curl git util-linux apache ca-certificates screen ;;
    dnf)    dnf install -y python3 python3-pip ffmpeg curl git util-linux httpd-tools ca-certificates screen ;;
    *)      warn "Unknown package manager; install python3, venv, ffmpeg, curl, git, flock, htpasswd, screen manually." ;;
  esac
}

YADAL_BIN_SELECTED="/usr/local/bin/yadal"
SESSION_FILES_LIST=()

install_yadal_flow() {
  if [[ "$UI_LANG" == "ru" ]]; then
    warn "ДИСКЛЕЙМЕР: yadal скачивает музыку с TIDAL. Использование может нарушать условия сервиса (ToS) или местные законы; вся ответственность лежит исключительно на вас."
    echo
    echo "Что произойдёт при сборке yadal из исходников:"
    echo "  1. Через пакетный менеджер ($PKG_MGR) установятся компилятор и системные библиотеки для сборки (build-essential/base-devel, pkg-config, libssl-dev/openssl-devel)."
    echo "  2. Если в системе ещё нет Cargo/Rust, скачается минимальный профиль Rust (rustup --profile minimal, без лишних доков и clippy; ~1 ГБ на диске во время сборки)."
    echo "  3. Команда 'cargo install --git https://codeberg.org/tomkoid/yadal --locked' скачает исходный код yadal и скомпилирует только релизный бинарник (обычно 3–15 минут в зависимости от CPU)."
    echo "  4. Готовый бинарник скопируется в указанный путь (по умолчанию /usr/local/bin/yadal)."
    echo "  5. В конце установки скрипт предложит удалить окружение сборки (Rust и временные пакеты)."
    echo
    ask_yn "Собрать и установить yadal из исходников?" "n" || return
  else
    warn "DISCLAIMER: yadal downloads from TIDAL. Usage may violate ToS or local laws; you are solely responsible."
    echo
    echo "What happens when building yadal from source:"
    echo "  1. System build tools and TLS headers are installed via $PKG_MGR (build-essential/base-devel, pkg-config, libssl-dev/openssl-devel)."
    echo "  2. If Cargo/Rust is missing, a minimal Rust toolchain (rustup --profile minimal, no docs/clippy) is installed (~1 GB during build)."
    echo "  3. 'cargo install --git https://codeberg.org/tomkoid/yadal --locked' fetches the source code and compiles only the release binary (typically 3–15 minutes depending on CPU)."
    echo "  4. The compiled binary is installed to the chosen destination (default: /usr/local/bin/yadal)."
    echo "  5. At the end of installation, you will be asked if you want to clean up the build environment."
    echo
    ask_yn "Build and install yadal from source?" "n" || return
  fi

  case "$PKG_MGR" in
    apt)
      for pkg in build-essential pkg-config libssl-dev; do
        dpkg -s "$pkg" >/dev/null 2>&1 || INSTALLED_BUILD_PKGS+=("$pkg")
      done
      [[ ${#INSTALLED_BUILD_PKGS[@]} -gt 0 ]] && apt-get install -y "${INSTALLED_BUILD_PKGS[@]}"
      ;;
    pacman)
      for pkg in base-devel pkgconf openssl; do
        pacman -Qi "$pkg" >/dev/null 2>&1 || INSTALLED_BUILD_PKGS+=("$pkg")
      done
      [[ ${#INSTALLED_BUILD_PKGS[@]} -gt 0 ]] && pacman -S --noconfirm --needed "${INSTALLED_BUILD_PKGS[@]}"
      ;;
    dnf)
      for pkg in gcc gcc-c++ make pkgconfig openssl-devel; do
        rpm -q "$pkg" >/dev/null 2>&1 || INSTALLED_BUILD_PKGS+=("$pkg")
      done
      [[ ${#INSTALLED_BUILD_PKGS[@]} -gt 0 ]] && dnf install -y "${INSTALLED_BUILD_PKGS[@]}"
      ;;
  esac

  if ! command -v cargo >/dev/null 2>&1; then
    INSTALLED_RUSTUP=1
    curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --default-toolchain stable --profile minimal --no-modify-path
    export PATH="$HOME/.cargo/bin:$PATH"
  fi

  # Экономим место и немного ускоряем сборку: без debug-символов и incremental кэша
  CARGO_PROFILE_RELEASE_DEBUG=0 CARGO_INCREMENTAL=0 \
    cargo install --git https://codeberg.org/tomkoid/yadal --locked

  YADAL_BUILT_BY_SCRIPT=1
  local built_bin dest_bin
  built_bin="$(command -v yadal || echo "$HOME/.cargo/bin/yadal")"
  if [[ "$UI_LANG" == "ru" ]]; then
    dest_bin="$(ask "Путь для установки бинарника yadal" "/usr/local/bin/yadal")"
  else
    dest_bin="$(ask "Destination path for yadal binary" "/usr/local/bin/yadal")"
  fi
  install -m 0755 "$built_bin" "$dest_bin"
  YADAL_BIN_SELECTED="$dest_bin"

  local auth_prompt="Run interactive PKCE authentication for TIDAL now?"
  local another_prompt="Add another TIDAL account for rotation?"
  [[ "$UI_LANG" == "ru" ]] && auth_prompt="Запустить интерактивную PKCE-авторизацию в TIDAL прямо сейчас?"
  [[ "$UI_LANG" == "ru" ]] && another_prompt="Добавить ещё один аккаунт TIDAL для ротации?"

  if ask_yn "$auth_prompt" "y"; then
    mkdir -p "$APP_DIR/config/yadal"
    local acc_num=1
    while true; do
      local tmp_home tmp_out src_session target_session
      tmp_home="$(mktemp -d)"; tmp_out="$(mktemp -d)"
      HOME="$tmp_home" XDG_DATA_HOME="$tmp_home/.local/share" XDG_CONFIG_HOME="$tmp_home/.config" \
        "$YADAL_BIN_SELECTED" download --output "$tmp_out" "https://tidal.com/track/437468401" || true
      src_session="$tmp_home/.local/share/yadal/session.json"
      if [[ -f "$src_session" ]]; then
        target_session="$APP_DIR/config/yadal/session_acc${acc_num}.json"
        cp -f "$src_session" "$target_session"
        chown "$SVC_USER:$SVC_GROUP" "$target_session" && chmod 0660 "$target_session"
        SESSION_FILES_LIST+=("$target_session")
        if [[ "$UI_LANG" == "ru" ]]; then ok "Сохранена сессия #${acc_num}: $target_session"
        else ok "Saved session #${acc_num}: $target_session"; fi
      else
        if [[ "$UI_LANG" == "ru" ]]; then warn "Файл session.json не найден для аккаунта #${acc_num}"
        else warn "session.json not found for account #${acc_num}"; fi
      fi
      rm -rf "$tmp_home" "$tmp_out"
      ask_yn "$another_prompt" "n" || break
      acc_num=$((acc_num + 1))
    done
  fi
}

cleanup_yadal_build_env() {
  [[ "$YADAL_BUILT_BY_SCRIPT" -eq 0 && "$INSTALLED_RUSTUP" -eq 0 && ${#INSTALLED_BUILD_PKGS[@]} -eq 0 ]] && return 0

  local prompt_msg="Clean up yadal build environment (Rust toolchain / temporary build packages)? Ready binary at $YADAL_BIN_SELECTED will be kept."
  [[ "$UI_LANG" == "ru" ]] && prompt_msg="Очистить систему от окружения для сборки yadal? Готовый бинарник $YADAL_BIN_SELECTED останется работать."

  echo
  if ! ask_yn "$prompt_msg" "y"; then
    return 0
  fi

  log "Cleaning up yadal build environment..."
  if [[ "$INSTALLED_RUSTUP" -eq 1 ]]; then
    if command -v rustup >/dev/null 2>&1; then
      rustup self uninstall -y || true
    fi
    rm -rf "$HOME/.rustup" "$HOME/.cargo"
    ok "Removed Rust/Cargo toolchain installed by this script"
  else
    rm -rf "$HOME/.cargo/registry/cache" "$HOME/.cargo/git/checkouts" 2>/dev/null || true
    ok "Cleared Cargo temporary caches (kept existing Rust toolchain)"
  fi

  if [[ ${#INSTALLED_BUILD_PKGS[@]} -gt 0 ]]; then
    case "$PKG_MGR" in
      apt)
        apt-get purge -y "${INSTALLED_BUILD_PKGS[@]}" || true
        apt-get autoremove -y || true
        ;;
      pacman)
        pacman -Rs --noconfirm "${INSTALLED_BUILD_PKGS[@]}" || true
        ;;
      dnf)
        dnf remove -y "${INSTALLED_BUILD_PKGS[@]}" || true
        ;;
    esac
    ok "Removed temporary build packages: ${INSTALLED_BUILD_PKGS[*]}"
  fi
}

write_yadal_toml() {
  local path="$1" output_template="$2" quality="$3"
  mkdir -p "$(dirname "$path")"
  cat > "$path" <<EOF
[download]
output_path = "~/Music/yadal"
output_template = '${output_template}'
audio_quality = "${quality}"
max_parallel = 5
force_download = false
no_stream_check = false
skip_transcode = false

[tags]
enable = true
album = true
album_artist = true
artist = true
bpm = true
copyright = true
cover = true
date = true
disc_number = true
isrc = true
initial_key_and_key_scale = true
lyrics = "unsynced-and-synced"
replaygain = "track-and-album"
title = true
total_discs = true
total_tracks = true
track_number = true
track_version = true
url = true

[ui]
show_user_info = true
EOF
}

collect_and_write_config() {
  log "Configuring .env and yadal profiles"
  [[ -f "$APP_DIR/.env" ]] && { set -a; . "$APP_DIR/.env"; set +a; }
  local navidrome_url nd_user nd_pass lb_user lb_token
  navidrome_url="$(ask "Navidrome URL" "${NAVIDROME_URL:-http://127.0.0.1:4533}")"
  nd_user="$(ask "Navidrome username" "${ND_USER:-admin}")"
  nd_pass="$(ask_secret "Navidrome password" "${ND_PASS:-}")"
  lb_user="$(ask "ListenBrainz username (optional)" "${LISTENBRAINZ_USER:-}")"
  lb_token="$(ask_secret "ListenBrainz token" "${LISTENBRAINZ_TOKEN:-}")"
  echo "ListenBrainz/MusicBrainz API requires a User-Agent with server URL and contact email."
  echo "Stored locally in .env only; sent solely in User-Agent headers to those APIs."
  local ua_url ua_email mb_user_agent
  ua_url="$(ask "Server/site URL" "https://example.com")"
  ua_email="$(ask "Contact email" "admin@example.com")"
  mb_user_agent="DailyDiscoveryYadal/1.0 (${ua_url}; ${ua_email})"
  local web_user web_pass web_port yadal_bin tidal_country audio_quality
  web_user="$(ask "Web UI & Nginx username" "${WEB_USER:-admin}")"
  web_pass="$(ask_secret "Web UI & Nginx password" "${WEB_PASS:-}")"
  web_port="$(ask "Web UI port (127.0.0.1)" "${WEB_PORT:-8765}")"
  yadal_bin="$(ask "yadal binary path" "${YADAL_BIN:-$YADAL_BIN_SELECTED}")"
  tidal_country="$(ask "TIDAL country code" "${TIDAL_COUNTRY:-US}")"
  audio_quality="$(ask "yadal quality (low/high/lossless/hi-res)" "hi-res")"
  local nc_enabled="0" nc_occ="" nc_user="${NEXTCLOUD_USER:-your_user}"
  if ask_yn "Use Nextcloud (music inside Nextcloud)?" "y"; then
    nc_enabled="1"
    local nc_root
    nc_root="$(ask "Path to occ" "/var/www/nextcloud/occ")"
    [[ "$nc_root" == php* ]] && nc_occ="$nc_root" || nc_occ="php $nc_root"
    nc_user="$(ask "Nextcloud username" "$nc_user")"
  fi
  local session_csv=""
  if [[ ${#SESSION_FILES_LIST[@]} -gt 0 ]]; then
    session_csv="$(IFS=,; echo "${SESSION_FILES_LIST[*]}")"
  elif [[ -n "${TIDAL_SESSION_FILES:-}" ]]; then
    session_csv="$TIDAL_SESSION_FILES"
  else
    local existing_sess
    existing_sess="$(ask "Existing session.json path (optional)" "")"
    if [[ -n "$existing_sess" && -f "$existing_sess" ]]; then
      mkdir -p "$APP_DIR/config/yadal"
      cp -f "$existing_sess" "$APP_DIR/config/yadal/session_acc1.json"
      chown "$SVC_USER:$SVC_GROUP" "$APP_DIR/config/yadal/session_acc1.json" && chmod 0660 "$APP_DIR/config/yadal/session_acc1.json"
      session_csv="$APP_DIR/config/yadal/session_acc1.json"
    fi
  fi
  local music_root discovery_dir various_dir various_albums_dir
  music_root="$(ask "Music root directory" "${MUSIC_ROOT:-/srv/music}")"
  discovery_dir="$(ask "DailyDiscovery directory" "${DISCOVERY_DIR:-$music_root/DailyDiscovery}")"
  various_dir="$(ask "Various directory" "${VARIOUS_DIR:-$music_root/Various}")"
  various_albums_dir="$(ask "Various Albums directory" "${VARIOUS_ALBUMS_DIR:-$music_root/Various Albums}")"
  mkdir -p "$music_root" "$discovery_dir" "$various_dir" "$various_albums_dir"
  echo "Anti-ban preset: 1) Gentle  2) Balanced (default)  3) Aggressive  4) Custom"
  local ab_choice max_dl batch_sz d_min d_max bp_min bp_max cron_sleep
  ab_choice="$(ask "Preset [1-4]" "2")"
  case "$ab_choice" in
    1) max_dl=12; batch_sz=4;  d_min=10.0; d_max=25.0; bp_min=90.0; bp_max=120.0; cron_sleep=129600 ;;
    3) max_dl=40; batch_sz=10; d_min=3.0;  d_max=8.0;  bp_min=30.0; bp_max=45.0;  cron_sleep=43200  ;;
    4)
      max_dl="$(ask "MAX_DOWNLOADS_PER_RUN" "${MAX_DOWNLOADS_PER_RUN:-20}")"
      batch_sz="$(ask "YADAL_BATCH_SIZE" "${YADAL_BATCH_SIZE:-6}")"
      d_min="$(ask "Min delay (sec)" "${YADAL_DELAY_MIN_SEC:-5.0}")"
      d_max="$(ask "Max delay (sec)" "${YADAL_DELAY_MAX_SEC:-20.0}")"
      bp_min="$(ask "Min batch pause (sec)" "${YADAL_BATCH_PAUSE_MIN_SEC:-60.0}")"
      bp_max="$(ask "Max batch pause (sec)" "${YADAL_BATCH_PAUSE_MAX_SEC:-79.0}")"
      cron_sleep="$(ask "Max cron sleep (sec)" "${CRON_SLEEP_MAX_SEC:-129600}")"
      ;;
    *) max_dl=20; batch_sz=6;  d_min=5.0;  d_max=20.0; bp_min=60.0; bp_max=79.0;  cron_sleep=129600 ;;
  esac
  local retention_days
  retention_days="$(ask "Retention days before removing unliked DailyDiscovery tracks" "${RETENTION_DAYS:-30}")"
  local tpl_single='{{ album.artists[0] }} - {{ album.title }} - {{ track.title }}{% if track.version %} ({{ track.version }}){% endif %}{% if track.explicit %} (Explicit){% endif %}.{{ track.extension }}'
  local tpl_album='{{ album.artists[0] }} - {{ album.title }}{% if album.version %} ({{ album.version }}){% endif %}/{{ "%02d"|format(track.number) }} {{ track.title }}{% if track.version %} ({{ track.version }}){% endif %}{% if track.explicit %} (Explicit){% endif %}.{{ track.extension }}'
  local tpl_music='{{ album.artists[0] }}/{{ album.artists[0] }} - {{ album.title }}{% if album.version %} ({{ album.version }}){% endif %}/{{ "%02d"|format(track.number) }} {{ track.title }}{% if track.version %} ({{ track.version }}){% endif %}{% if track.explicit %} (Explicit){% endif %}.{{ track.extension }}'
  if ask_yn "Customize MiniJinja naming templates?" "n"; then
    tpl_single="$(ask "config_single template" "$tpl_single")"
    tpl_album="$(ask "config_album template" "$tpl_album")"
    tpl_music="$(ask "config (music) template" "$tpl_music")"
  fi
  write_yadal_toml "$APP_DIR/config_single/yadal/config.toml" "$tpl_single" "$audio_quality"
  write_yadal_toml "$APP_DIR/config_album/yadal/config.toml"  "$tpl_album"  "$audio_quality"
  write_yadal_toml "$APP_DIR/config/yadal/config.toml"        "$tpl_music"  "$audio_quality"

  cat > "$APP_DIR/.env" <<EOF
SVC_USER=${SVC_USER}
UI_LANG=${UI_LANG}
LANG=${SYS_LOCALE}
LC_ALL=${SYS_LOCALE}
NAVIDROME_URL=${navidrome_url}
ND_USER=${nd_user}
ND_PASS=${nd_pass}
LISTENBRAINZ_USER=${lb_user}
LISTENBRAINZ_TOKEN=${lb_token}
MB_USER_AGENT=${mb_user_agent}
WEB_USER=${web_user}
WEB_PASS=${web_pass}
WEB_PORT=${web_port}
YADAL_BIN=${yadal_bin}
YADAL_CMD_TEMPLATE=${yadal_bin} download --output {outdir} {url}
NEXTCLOUD_ENABLED=${nc_enabled}
NEXTCLOUD_OCC_CMD=${nc_occ}
NEXTCLOUD_USER=${nc_user}
MUSIC_ROOT=${music_root}
DISCOVERY_DIR=${discovery_dir}
VARIOUS_DIR=${various_dir}
VARIOUS_ALBUMS_DIR=${various_albums_dir}
TIDAL_SESSION_FILES=${session_csv}
TIDAL_COUNTRY=${tidal_country}
MAX_DOWNLOADS_PER_RUN=${max_dl}
YADAL_MAX_FAILURES=3
YADAL_DELAY_MIN_SEC=${d_min}
YADAL_DELAY_MAX_SEC=${d_max}
YADAL_BATCH_SIZE=${batch_sz}
YADAL_BATCH_PAUSE_MIN_SEC=${bp_min}
YADAL_BATCH_PAUSE_MAX_SEC=${bp_max}
CRON_SLEEP_MAX_SEC=${cron_sleep}
RETENTION_DAYS=${retention_days}
MB_RETRY_DELAY_MINUTES=15
EOF
  chmod 0600 "$APP_DIR/.env" && chown "$SVC_USER:$SVC_GROUP" "$APP_DIR/.env"
  if command -v htpasswd >/dev/null 2>&1; then
    mkdir -p "$(dirname "$HTPASSWD_FILE")"
    [[ -f "$HTPASSWD_FILE" ]] && htpasswd -b "$HTPASSWD_FILE" "$web_user" "$web_pass" >/dev/null || htpasswd -cb "$HTPASSWD_FILE" "$web_user" "$web_pass" >/dev/null
    ok "Updated $HTPASSWD_FILE for '$web_user'"
  fi
  local nginx_snippet
  nginx_snippet="$(cat <<EOF
# --- Daily Discovery BEGIN ---
location ^~ /run/updatedailydiscovery/ {
    auth_basic "Restricted";
    auth_basic_user_file ${HTPASSWD_FILE};
    proxy_pass http://127.0.0.1:${web_port}/;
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
  if ask_yn "Add location block to Nginx automatically?" "n"; then
    local ng_file
    ng_file="$(ask "Nginx config path" "/etc/nginx/sites-enabled/default")"
    if [[ -f "$ng_file" ]]; then
      local backup="${ng_file}.bak.$(date +%Y%m%d_%H%M%S)"
      cp -a "$ng_file" "$backup"
      python3 - "$ng_file" "$nginx_snippet" <<'PY'
import pathlib, re, sys
p, snippet = pathlib.Path(sys.argv[1]), sys.argv[2]
txt = re.sub(r"# --- Daily Discovery BEGIN ---.*?# --- Daily Discovery END ---\n?", "", p.read_text(encoding="utf-8"), flags=re.S)
idx = txt.rfind("}")
if idx == -1: sys.exit(2)
p.write_text(txt[:idx] + "\n" + snippet + "\n" + txt[idx:], encoding="utf-8")
PY
      if command -v nginx >/dev/null 2>&1 && nginx -t; then
        systemctl reload nginx || true
        ok "Nginx updated (backup: $backup)"
      else
        cp -a "$backup" "$ng_file"
        err "Failed: nginx -t failed, rolled back from $backup"
        echo "$nginx_snippet"
      fi
    fi
  else
    echo "$nginx_snippet"
  fi
}

apply_ownership_and_cron() {
  log "Updating permissions and cron for ${SVC_USER}:${SVC_GROUP}"
  local music_root="/srv/music" cron_sleep="129600"
  if [[ -f "$APP_DIR/.env" ]]; then
    set -a; . "$APP_DIR/.env"; set +a
    music_root="${MUSIC_ROOT:-$music_root}"
    cron_sleep="${CRON_SLEEP_MAX_SEC:-$cron_sleep}"
  fi

  mkdir -p "$APP_DIR/config/yadal/.cache" "$APP_DIR/config_single/yadal" "$APP_DIR/config_album/yadal" "$APP_DIR/.cache"
  chown -R "$SVC_USER:$SVC_GROUP" "$APP_DIR"
  [[ -f "$APP_DIR/.env" ]] && chmod 0600 "$APP_DIR/.env" && chown "$SVC_USER:$SVC_GROUP" "$APP_DIR/.env"
  if [[ "$USER_CHANGED" -eq 1 && -d "$music_root" ]]; then
    if ask_yn "Change ownership of music directory '$music_root' to ${SVC_USER}:${SVC_GROUP}?" "n"; then
      chown -R "$SVC_USER:$SVC_GROUP" "$music_root"
      ok "Updated ownership of $music_root"
    fi
  fi

  local cron_line="0 4 * * 2 sleep \$((RANDOM * 4 % ${cron_sleep})) && cd ${APP_DIR} && /usr/bin/flock -n /tmp/daily_discovery.lock /usr/bin/python3 ${APP_DIR}/daily_discovery.py >> ${APP_DIR}/cron.log 2>&1"
  local tmp_cron
  tmp_cron="$(mktemp)"
  (crontab -u "$SVC_USER" -l 2>/dev/null || true) | grep -v "daily_discovery.py" > "$tmp_cron" || true
  echo "$cron_line" >> "$tmp_cron"
  crontab -u "$SVC_USER" "$tmp_cron"
  rm -f "$tmp_cron"

  if [[ "$USER_CHANGED" -eq 1 && -n "$PREV_SVC_USER" && "$PREV_SVC_USER" != "$SVC_USER" ]] && id "$PREV_SVC_USER" >/dev/null 2>&1; then
    tmp_cron="$(mktemp)"
    (crontab -u "$PREV_SVC_USER" -l 2>/dev/null || true) | grep -v "daily_discovery.py" > "$tmp_cron" || true
    if [[ -s "$tmp_cron" ]]; then crontab -u "$PREV_SVC_USER" "$tmp_cron"
    else crontab -u "$PREV_SVC_USER" -r 2>/dev/null || true; fi
    rm -f "$tmp_cron"
    ok "Removed old cron job from $PREV_SVC_USER"
  fi
  ok "Cron updated for $SVC_USER"
}

install_systemd_units() {
  log "Updating systemd units for ${SVC_USER}:${SVC_GROUP}"
  local music_root="/srv/music"
  if [[ -f "$APP_DIR/.env" ]]; then set -a; . "$APP_DIR/.env"; set +a; music_root="${MUSIC_ROOT:-$music_root}"; fi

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
Environment="PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
Environment="HOME=${APP_DIR}/config/yadal"
Environment="XDG_CONFIG_HOME=${APP_DIR}/config_single"
Environment="XDG_CACHE_HOME=${APP_DIR}/config/yadal/.cache"
ExecStart=/bin/sh -c 'exec ${APP_DIR}/venv/bin/uvicorn web_panel:app --host 127.0.0.1 --port \${WEB_PORT:-8765}'
Restart=always
RestartSec=5
NoNewPrivileges=true
ReadWritePaths=${APP_DIR} ${APP_DIR}/config_single ${APP_DIR}/config_album ${APP_DIR}/config/yadal/.cache /tmp ${music_root}

[Install]
WantedBy=multi-user.target
EOF

  cat > /etc/systemd/system/discovery-mb-prefetch.service <<EOF
[Unit]
Description=Daily Discovery MusicBrainz Cache Prefetcher
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
User=${SVC_USER}
Group=${SVC_GROUP}
WorkingDirectory=${APP_DIR}
EnvironmentFile=-${APP_DIR}/.env
Environment="HOME=${APP_DIR}/config/yadal"
Environment="XDG_CONFIG_HOME=${APP_DIR}/config_single"
Environment="XDG_CACHE_HOME=${APP_DIR}/config/yadal/.cache"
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
  ok "Systemd units updated and restarted"
}

deploy_files() {
  mkdir -p "$APP_DIR/config/yadal/.cache" "$APP_DIR/config_single/yadal" "$APP_DIR/config_album/yadal" "$APP_DIR/.cache"
  for f in i18n.py daily_discovery.py mb_prefetch.py web_panel.py index.html requirements.txt; do
    [[ -f "$SRC_DIR/$f" ]] && cp -f "$SRC_DIR/$f" "$APP_DIR/$f"
  done
  chmod +x "$APP_DIR/daily_discovery.py" "$APP_DIR/mb_prefetch.py" 2>/dev/null || true
  chown -R "$SVC_USER:$SVC_GROUP" "$APP_DIR"
}

setup_venv() {
  [[ -d "$APP_DIR/venv" ]] || python3 -m venv "$APP_DIR/venv"
  "$APP_DIR/venv/bin/pip" install -q --upgrade pip
  [[ -f "$APP_DIR/requirements.txt" ]] && "$APP_DIR/venv/bin/pip" install -q -r "$APP_DIR/requirements.txt" || "$APP_DIR/venv/bin/pip" install -q fastapi uvicorn python-multipart
  chown -R "$SVC_USER:$SVC_GROUP" "$APP_DIR/venv"
}

optional_test_run() {
  python3 -m py_compile "$APP_DIR/i18n.py" "$APP_DIR/daily_discovery.py" "$APP_DIR/mb_prefetch.py" "$APP_DIR/web_panel.py"
  ok "py_compile OK"
  if ask_yn "Run dry-run test (DRY_RUN_DOWNLOAD=1)?" "n"; then
    sudo -u "$SVC_USER" env DRY_RUN_DOWNLOAD=1 python3 "$APP_DIR/daily_discovery.py" || warn "Dry-run exited with error"
  fi
}

[[ "$MODE" == "check" ]] && run_check
check_root "$@"
detect_distro
maybe_wrap_in_screen

if [[ "$MODE" == "lang" ]]; then
  set_locale_only "$UI_LANG_ARG"
  exit 0
fi

choose_language
case "$MODE" in
  install)
    choose_service_user
    install_packages
    deploy_files
    setup_venv
    install_yadal_flow
    collect_and_write_config
    apply_ownership_and_cron
    install_systemd_units
    optional_test_run
    cleanup_yadal_build_env
    ;;
  update)
    detect_previous_service_user
    [[ -n "$PREV_SVC_USER" ]] && { SVC_USER="$PREV_SVC_USER"; SVC_GROUP="${PREV_SVC_GROUP:-$PREV_SVC_USER}"; }
    deploy_files
    setup_venv
    apply_ownership_and_cron
    install_systemd_units
    optional_test_run
    ;;
  reconfigure)
    choose_service_user
    collect_and_write_config
    apply_ownership_and_cron
    install_systemd_units
    optional_test_run
    ;;
esac
ok "Done."