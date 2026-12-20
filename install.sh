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
    *) echo "Usage: $0 [--check | --dry-run | --update | --reconfigure | --remove | --lang <en|ru>]"; exit 1 ;;
  esac
done

log()  { printf "\n\033[1;34m==>\033[0m %s\n" "$*" >&2; }
ok()   { printf "\033[1;32m[OK]\033[0m %s\n" "$*" >&2; }
warn() { printf "\033[1;33m[WARN]\033[0m %s\n" "$*" >&2; }
err()  { printf "\033[1;31m[ERR]\033[0m %s\n" "$*" >&2; }

t() {
  local en="$1" ru="$2"
  if [[ "$UI_LANG" == "ru" ]]; then
    printf "%s" "$ru"
  else
    printf "%s" "$en"
  fi
}

read_tty() {
  local prompt="$1" silent="${2:-0}" out=""
  if [[ -r /dev/tty ]]; then
    if [[ "$silent" -eq 1 ]]; then
      read -r -s -p "$prompt" out < /dev/tty || true
      echo >&2
    else
      read -r -p "$prompt" out < /dev/tty || true
    fi
  else
    if [[ "$silent" -eq 1 ]]; then
      read -r -s -p "$prompt" out || true
      echo >&2
    else
      read -r -p "$prompt" out || true
    fi
  fi
  printf "%s" "$out"
}

ask() {
  local prompt="$1" default="${2:-}" var
  if [[ -n "$default" ]]; then
    var="$(read_tty "$prompt [$default]: " 0)"
    printf "%s\n" "${var:-$default}"
  else
    var="$(read_tty "$prompt: " 0)"
    printf "%s\n" "$var"
  fi
}

ask_secret() {
  local prompt="$1" default="${2:-}" var
  if [[ -n "$default" ]]; then
    var="$(read_tty "$prompt [Enter = keep]: " 1)"
    printf "%s\n" "${var:-$default}"
  else
    var="$(read_tty "$prompt: " 1)"
    printf "%s\n" "$var"
  fi
}

ask_yn() {
  local prompt="$1" default="${2:-y}" ans hint="[Y/n]"
  if [[ "$default" == "n" ]]; then
    hint="[y/N]"
  fi
  ans="$(read_tty "$prompt $hint: " 0)"
  ans="${ans:-$default}"
  [[ "$ans" =~ ^[YyДд]$ ]]
}

write_env_file() {
  local target="$1"
  python3 - "$target" <<'PY'
import os, sys
from pathlib import Path

target = Path(sys.argv[1])
keys = [
    "SVC_USER", "UI_LANG", "LANG", "LC_ALL",
    "NAVIDROME_URL", "ND_USER", "ND_PASS",
    "LISTENBRAINZ_USER", "LISTENBRAINZ_TOKEN", "MB_USER_AGENT",
    "WEB_USER", "WEB_PASS", "WEB_PORT",
    "YADAL_BIN", "YADAL_QUALITY", "TIDAL_COUNTRY",
    "NEXTCLOUD_ENABLED", "NEXTCLOUD_OCC_CMD", "NEXTCLOUD_USER",
    "NC_PATH_MUSIC", "NC_PATH_DISCOVERY", "NC_PATH_VARIOUS", "NC_PATH_VARIOUS_ALBUMS",
    "MUSIC_ROOT", "DISCOVERY_DIR", "VARIOUS_DIR", "VARIOUS_ALBUMS_DIR",
    "RETENTION_DAYS", "MB_RETRY_DELAY_MINUTES", "CRON_SLEEP_MAX_SEC",
]

def esc_double(val: str) -> str:
    return (
        val.replace("\\", "\\\\")
           .replace('"', '\\"')
           .replace("$", "\\$")
           .replace("`", "\\`")
           .replace("\n", "\\n")
    )

lines = [f'{k}="{esc_double(os.environ.get(k, ""))}"' for k in keys]
target.parent.mkdir(parents=True, exist_ok=True)
target.write_text("\n".join(lines) + "\n", encoding="utf-8")
PY
}

load_env_safe() {
  local target="$1"
  if [[ ! -f "$target" ]]; then
    return 0
  fi
  while IFS= read -r line || [[ -n "$line" ]]; do
    line="${line#"${line%%[![:space:]]*}"}"
    if [[ -z "$line" || "${line:0:1}" == "#" || "$line" != *=* ]]; then
      continue
    fi
    local k="${line%%=*}"
    local v="${line#*=}"
    k="${k%"${k##*[![:space:]]}"}"
    if [[ ! "$k" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]]; then
      continue
    fi
    if [[ ${#v} -ge 2 && "${v:0:1}" == '"' && "${v: -1}" == '"' ]]; then
      v="${v:1:${#v}-2}"
      v="${v//\\n/$'\n'}"
      v="${v//\\\\/\\}"
      v="${v//\\\"/\"}"
      v="${v//\\\$/\$}"
      v="${v//\\\`/\`}"
    elif [[ ${#v} -ge 2 && "${v:0:1}" == "'" && "${v: -1}" == "'" ]]; then
      v="${v:1:${#v}-2}"
    fi
    printf -v "$k" '%s' "$v"
    export "$k"
  done < "$target"
}

detect_distro() {
  PKG_MGR="unknown"
  OS_ID="unknown"
  OS_LIKE=""
  if [[ -f /etc/os-release ]]; then
    # shellcheck disable=SC1091
    . /etc/os-release
    OS_ID="${ID:-unknown}"
    OS_LIKE="${ID_LIKE:-}"
  fi
  if command -v apt-get >/dev/null 2>&1; then
    PKG_MGR="apt"
  elif command -v pacman >/dev/null 2>&1; then
    PKG_MGR="pacman"
  elif command -v dnf >/dev/null 2>&1; then
    PKG_MGR="dnf"
  fi
}

detect_repo_url() {
  if git -C "$SRC_DIR" remote get-url origin >/dev/null 2>&1; then
    REPO_URL="$(git -C "$SRC_DIR" remote get-url origin | sed -E 's#\.git$##; s#^git@github\.com:#https://github.com/#')"
  fi
  REPO_URL="${REPO_URL%/}"
}

map_sys_locale() {
  case "$1" in
    ru) echo "ru_RU.UTF-8" ;;
    *)  echo "C.UTF-8" ;;
  esac
}

ensure_system_locale() {
  local lang="$1"
  SYS_LOCALE="$(map_sys_locale "$lang")"
  if [[ "$lang" == "en" ]]; then
    return 0
  fi
  if command -v locale >/dev/null 2>&1 && locale -a 2>/dev/null | grep -iqE "^ru_RU\.utf-?8$"; then
    return 0
  fi
  case "$PKG_MGR" in
    apt)
      apt-get install -y locales >/dev/null 2>&1 || true
      if [[ -f /etc/locale.gen ]]; then
        sed -i "s/^# *\(ru_RU.UTF-8 UTF-8\)/\1/" /etc/locale.gen || true
        if ! grep -q "^ru_RU.UTF-8 UTF-8" /etc/locale.gen; then
          echo "ru_RU.UTF-8 UTF-8" >> /etc/locale.gen
        fi
        locale-gen ru_RU.UTF-8 || locale-gen || true
      fi
      ;;
    dnf)
      dnf install -y glibc-langpack-ru || true
      ;;
  esac
}

choose_language() {
  local current="en"
  load_env_safe "$APP_DIR/.env"
  if [[ "${UI_LANG:-}" == "ru" || "${UI_LANG:-}" == "en" ]]; then
    current="$UI_LANG"
  fi
  echo "1) en — English"
  echo "2) ru — Русский"
  local choice
  choice="$(ask "Language / Язык" "$current")"
  case "$choice" in
    2|ru) UI_LANG="ru" ;;
    *)    UI_LANG="en" ;;
  esac
  SYS_LOCALE="$(map_sys_locale "$UI_LANG")"
}

maybe_wrap_in_screen() {
  if [[ "$MODE" != "install" || "$SCREEN_WRAP_DONE" -eq 1 ]]; then
    return 0
  fi
  if [[ -n "${STY:-}" || -n "${TMUX:-}" || ! -r /dev/tty ]]; then
    return 0
  fi
  if ask_yn "Launch in screen to survive SSH disconnects? / Запустить в screen?" "y"; then
    if ! command -v screen >/dev/null 2>&1; then
      case "$PKG_MGR" in
        apt)    apt-get update -qq && apt-get install -y screen ;;
        pacman) pacman -Sy --noconfirm --needed screen ;;
        dnf)    dnf install -y screen ;;
        *)      warn "screen unavailable; continuing directly"; return 0 ;;
      esac
    fi
    echo "Reconnect: screen -r daily_discovery_install"
    exec screen -S daily_discovery_install "$0" "${ORIG_ARGS[@]}" --screen-wrapped
  fi
}

detect_previous_service_user() {
  PREV_SVC_USER=""
  PREV_SVC_GROUP=""
  if [[ -f /etc/systemd/system/discovery-web.service ]]; then
    PREV_SVC_USER="$(awk -F= '/^User=/{print $2; exit}' /etc/systemd/system/discovery-web.service | tr -d '[:space:]' || true)"
    PREV_SVC_GROUP="$(awk -F= '/^Group=/{print $2; exit}' /etc/systemd/system/discovery-web.service | tr -d '[:space:]' || true)"
  fi
  if [[ -z "$PREV_SVC_USER" ]]; then
    load_env_safe "$APP_DIR/.env"
    PREV_SVC_USER="${SVC_USER:-}"
  fi
  if [[ -n "$PREV_SVC_USER" && -z "$PREV_SVC_GROUP" ]]; then
    PREV_SVC_GROUP="$(id -gn "$PREV_SVC_USER" 2>/dev/null || echo "$PREV_SVC_USER")"
  fi
}

choose_service_user() {
  detect_previous_service_user
  local default_user="${PREV_SVC_USER:-navidrome}"
  if ! id "$default_user" >/dev/null 2>&1; then
    if id "www-data" >/dev/null 2>&1; then
      default_user="www-data"
    else
      default_user="root"
    fi
  fi

  local users
  users="$(awk -F: '$3>=100 && $3<65534 {printf "%s ", $1}' /etc/passwd || true)"
  log "$(t 'Service user selection' 'Выбор пользователя службы')"
  if [[ -n "$users" ]]; then
    echo "$(t 'Available users' 'Доступные пользователи'): $users"
  fi

  local chosen
  while true; do
    chosen="$(ask "$(t 'Service user' 'Пользователь службы')" "$default_user")"
    chosen="$(printf "%s" "$chosen" | tr -d '[:space:]')"
    if [[ -z "$chosen" ]]; then
      continue
    fi
    if id "$chosen" >/dev/null 2>&1; then
      SVC_USER="$chosen"
      SVC_GROUP="$(id -gn "$SVC_USER")"
      break
    fi
    if ask_yn "$(t "Create system user '$chosen'?" "Создать системного пользователя '$chosen'?")" "n"; then
      useradd --system --no-create-home --shell /usr/sbin/nologin "$chosen"
      SVC_USER="$chosen"
      SVC_GROUP="$(id -gn "$SVC_USER")"
      break
    fi
  done

  if [[ -n "$PREV_SVC_USER" && "$PREV_SVC_USER" != "$SVC_USER" ]]; then
    USER_CHANGED=1
  else
    USER_CHANGED=0
  fi
  ok "$(t 'User' 'Пользователь'): ${SVC_USER}:${SVC_GROUP}"
}

run_check() {
  detect_previous_service_user
  load_env_safe "$APP_DIR/.env"
  local port="${WEB_PORT:-8765}"
  echo "Service user: ${PREV_SVC_USER:-none}"
  echo "discovery-web.service: $(systemctl is-active discovery-web.service 2>/dev/null || echo unknown)"
  systemctl show -p ActiveState,Result discovery-mb-prefetch.service 2>/dev/null || true
  systemctl list-timers --no-pager discovery-mb-prefetch.timer 2>/dev/null || true
  echo "Log path: $LOGS_DIR/daily_discovery.log"
  if [[ -f "$APP_DIR/mb_cache.json" ]]; then
    echo "Cache: present ($(stat -c %y "$APP_DIR/mb_cache.json" 2>/dev/null || true))"
  else
    echo "Cache: missing"
  fi
  if command -v "${YADAL_BIN:-/usr/local/bin/yadal}" >/dev/null 2>&1; then
    echo "yadal: ok (${YADAL_BIN:-/usr/local/bin/yadal})"
  else
    echo "yadal: missing"
  fi
  if ss -tln 2>/dev/null | grep -q ":${port} "; then
    echo "Port ${port}: listening"
  else
    echo "Port ${port}: closed"
  fi
  exit 0
}

run_remove() {
  if [[ "$EUID" -ne 0 ]]; then
    err "Run as root: sudo $0 --remove"
    exit 1
  fi
  detect_previous_service_user
  local target_user="${PREV_SVC_USER:-navidrome}"
  local music_root_hint="not set"
  if [[ -f "$APP_DIR/.env" ]]; then
    load_env_safe "$APP_DIR/.env"
    music_root_hint="${MUSIC_ROOT:-not set}"
  fi

  log "Remove Daily Discovery / Удаление Daily Discovery"
  echo "Will be removed / Будет удалено:"
  echo "  - systemd: discovery-web.service, discovery-mb-prefetch.service, discovery-mb-prefetch.timer"
  echo "  - cron: daily_discovery.py for '${target_user}'"
  echo "  - directory: ${APP_DIR} (.env, logs, cache, venv)"
  echo "  - untouched: music (${music_root_hint}), Nginx configs, ${HTPASSWD_FILE}"
  echo

  if ! ask_yn "Confirm removal? / Подтвердить удаление?" "n"; then
    warn "Cancelled / Отменено."
    exit 0
  fi

  systemctl stop discovery-web.service discovery-mb-prefetch.timer discovery-mb-prefetch.service 2>/dev/null || true
  systemctl disable discovery-web.service discovery-mb-prefetch.timer 2>/dev/null || true
  rm -f /etc/systemd/system/discovery-web.service \
        /etc/systemd/system/discovery-mb-prefetch.service \
        /etc/systemd/system/discovery-mb-prefetch.timer
  systemctl daemon-reload

  if id "$target_user" >/dev/null 2>&1; then
    local old_cron tmp_cron
    if old_cron="$(crontab -u "$target_user" -l 2>/dev/null)"; then
      tmp_cron="$(mktemp)"
      printf "%s\n" "$old_cron" | grep -vE '^\S+ \S+ \S+ \S+ \S+ .*daily_discovery\.py' > "$tmp_cron" || true
      if [[ -s "$tmp_cron" ]]; then
        crontab -u "$target_user" "$tmp_cron"
      else
        crontab -u "$target_user" -r 2>/dev/null || true
      fi
      rm -f "$tmp_cron"
    fi
  fi

  rm -rf "$APP_DIR" /tmp/daily_discovery.lock

  if [[ -f /usr/local/bin/yadal ]] && ask_yn "Remove /usr/local/bin/yadal? / Удалить бинарник yadal?" "n"; then
    rm -f /usr/local/bin/yadal
  fi

  ok "Removed / Удалено. If you added an Nginx block, remove '# --- Daily Discovery BEGIN ---' ... '# --- Daily Discovery END ---' and run 'sudo nginx -t && sudo systemctl reload nginx'."
  exit 0
}

check_api_credentials() {
  local nd_url="$1" nd_user="$2" nd_pass="$3" lb_token="$4"
  local tmp_json http_code status
  tmp_json="$(mktemp)"
  http_code="$(curl -s -G -o "$tmp_json" -w '%{http_code}' \
    --data-urlencode "u=${nd_user}" \
    --data-urlencode "p=${nd_pass}" \
    --data-urlencode "v=1.16.1" \
    --data-urlencode "c=DailyDiscovery" \
    --data-urlencode "f=json" \
    "${nd_url%/}/rest/ping.view" || echo 000)"

  if [[ "$http_code" == "401" || "$http_code" == "403" || "$http_code" == "000" ]]; then
    rm -f "$tmp_json"
    warn "$(t "Navidrome API unreachable or unauthorized (HTTP $http_code)" "Navidrome API недоступен или неверные данные (HTTP $http_code)")"
    return 1
  fi

  status="$(python3 - "$tmp_json" <<'PY' 2>/dev/null || true
import json, sys
try:
    data = json.load(open(sys.argv[1], encoding="utf-8"))
    resp = data.get("subsonic-response", {})
    st = resp.get("status", "")
    err = resp.get("error", {})
    print(f"{st}|{err.get('code','')}|{err.get('message','')}")
except Exception:
    print("unknown||")
PY
)"
  rm -f "$tmp_json"

  case "$status" in
    ok\|*)
      ok "$(t "Navidrome credentials verified" "Учётные данные Navidrome подтверждены")"
      ;;
    failed\|*)
      warn "$(t "Navidrome auth failed: $status" "Ошибка входа в Navidrome: $status")"
      return 1
      ;;
    *)
      warn "$(t "Could not parse Navidrome response (HTTP $http_code); verify manually" "Не удалось разобрать ответ Navidrome (HTTP $http_code)")"
      ;;
  esac

  if [[ -n "$lb_token" ]]; then
    http_code="$(curl -s -o /dev/null -w '%{http_code}' \
      -H "Authorization: Token ${lb_token}" \
      "https://api.listenbrainz.org/1/validate-token" || echo 000)"
    if [[ "$http_code" == "401" || "$http_code" == "403" ]]; then
      warn "$(t "ListenBrainz token rejected (HTTP $http_code)" "Токен ListenBrainz отклонён (HTTP $http_code)")"
      return 1
    fi
  fi
  return 0
}

acquire_yadal_binary() {
  detect_repo_url
  local arch pkg_arch
  arch="$(uname -m)"
  case "$arch" in
    x86_64)  pkg_arch="amd64" ;;
    aarch64) pkg_arch="arm64" ;;
    *)       pkg_arch="$arch" ;;
  esac

  echo
  warn "$(t 'DISCLAIMER: yadal downloads from TIDAL. Usage may violate ToS or local laws; you are solely responsible.' 'ДИСКЛЕЙМЕР: yadal скачивает музыку с TIDAL. Использование может нарушать условия сервиса (ToS) или местные законы; вся ответственность лежит исключительно на вас.')"

  if command -v yadal >/dev/null 2>&1; then
    if ask_yn "$(t "Use existing yadal at $(command -v yadal)?" "Использовать найденный yadal ($(command -v yadal))?")" "y"; then
      YADAL_BIN_SELECTED="$(command -v yadal)"
      return 0
    fi
  fi

  while true; do
    REPO_URL="${REPO_URL%/}"
    echo
    echo "$(t 'How do you want to install yadal?' 'Как установить yadal?')"
    echo "  1) $(t "Download prebuilt binary from repository (${REPO_URL}, ${pkg_arch})" "Скачать готовый бинарник из репозитория (${REPO_URL}, ${pkg_arch})")"
    echo "  2) $(t 'Enter custom repository URL' 'Указать свой URL репозитория с релизом')"
    echo "  3) $(t 'Specify local binary path' 'Указать путь к локальному бинарнику вручную')"
    echo "  4) $(t 'Build from source (Rust / cargo)' 'Собрать из исходников (Rust / cargo)')"
    echo "  5) $(t 'Skip' 'Пропустить')"

    local choice
    choice="$(ask "$(t 'Option [1-5]' 'Вариант [1-5]')" "1")"
    case "$choice" in
      1)
        local archive_url="${REPO_URL}/releases/latest/download/yadal-linux-${pkg_arch}.tar.gz"
        local raw_url="${REPO_URL}/releases/latest/download/yadal-linux-${pkg_arch}"
        local tmp_dir tmp_bin
        tmp_dir="$(mktemp -d)"
        tmp_bin=""

        if curl -fsSL "$archive_url" -o "$tmp_dir/yadal.tar.gz" && tar -xzf "$tmp_dir/yadal.tar.gz" -C "$tmp_dir"; then
          tmp_bin="$(find "$tmp_dir" -type f \( -name 'yadal' -o -name "yadal-linux-${pkg_arch}" \) | head -n1 || true)"
        elif curl -fsSL "$raw_url" -o "$tmp_dir/yadal" && [[ -s "$tmp_dir/yadal" ]]; then
          tmp_bin="$tmp_dir/yadal"
        fi

        if [[ -n "$tmp_bin" && -s "$tmp_bin" ]]; then
          install -m 0755 "$tmp_bin" /usr/local/bin/yadal
          rm -rf "$tmp_dir"
          YADAL_BIN_SELECTED="/usr/local/bin/yadal"
          ok "Installed yadal ($pkg_arch)"
          return 0
        fi
        rm -rf "$tmp_dir"
        warn "Failed to download yadal from ${archive_url} (or ${raw_url})"
        ;;
      2)
        REPO_URL="$(ask "$(t 'Repository URL' 'URL репозитория')" "$REPO_URL")"
        REPO_URL="${REPO_URL%/}"
        ;;
      3)
        local p
        p="$(ask "$(t 'Path to yadal binary' 'Путь к бинарнику yadal')" "")"
        if [[ -x "$p" ]]; then
          install -m 0755 "$p" /usr/local/bin/yadal
          YADAL_BIN_SELECTED="/usr/local/bin/yadal"
          ok "Installed yadal from $p"
          return 0
        else
          warn "File not found or not executable: $p"
        fi
        ;;
      4)
        warn "$(t 'Building yadal from source: installs build tools, rustup (--profile minimal), and compiles release binary.' 'Сборка yadal из исходников: установит пакеты сборки, rustup (--profile minimal) и скомпилирует релизный бинарник.')"
        case "$PKG_MGR" in
          apt)
            local pkg
            for pkg in build-essential pkg-config libssl-dev; do
              dpkg -s "$pkg" >/dev/null 2>&1 || INSTALLED_BUILD_PKGS+=("$pkg")
            done
            if [[ ${#INSTALLED_BUILD_PKGS[@]} -gt 0 ]]; then
              apt-get install -y "${INSTALLED_BUILD_PKGS[@]}"
            fi
            ;;
          dnf)
            local pkg
            for pkg in gcc gcc-c++ make pkgconfig openssl-devel; do
              rpm -q "$pkg" >/dev/null 2>&1 || INSTALLED_BUILD_PKGS+=("$pkg")
            done
            if [[ ${#INSTALLED_BUILD_PKGS[@]} -gt 0 ]]; then
              dnf install -y "${INSTALLED_BUILD_PKGS[@]}"
            fi
            ;;
        esac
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
      5)
        return 0
        ;;
      *)
        warn "Invalid choice: $choice"
        ;;
    esac
  done
}

cleanup_yadal_build_env() {
  if [[ "$YADAL_BUILT_BY_SCRIPT" -eq 0 && "$INSTALLED_RUSTUP" -eq 0 && ${#INSTALLED_BUILD_PKGS[@]} -eq 0 ]]; then
    return 0
  fi
  if ask_yn "$(t 'Clean up yadal build environment?' 'Очистить окружение сборки yadal?')" "y"; then
    if [[ "$INSTALLED_RUSTUP" -eq 1 ]]; then
      rustup self uninstall -y || true
      rm -rf "$HOME/.rustup" "$HOME/.cargo"
    fi
    if [[ ${#INSTALLED_BUILD_PKGS[@]} -gt 0 && "$PKG_MGR" == "apt" ]]; then
      apt-get purge -y "${INSTALLED_BUILD_PKGS[@]}" || true
      apt-get autoremove -y || true
    fi
  fi
}

choose_yadal_quality() {
  local current="${1:-hi-res}"
  printf "\n\033[1;36m%s\033[0m\n" "$(t "Audio quality (yadal)" "Качество аудио (yadal)")" >&2
  printf "  \033[1;32m1)\033[0m hi-res   \033[0;90m(%s)\033[0m\n" "$(t "lossless / hi-res FLAC if available" "максимальное / Hi-Res FLAC при наличии")" >&2
  printf "  \033[1;32m2)\033[0m lossless \033[0;90m(%s)\033[0m\n" "$(t "CD-quality FLAC (16-bit/44.1kHz)" "FLAC CD-качества")" >&2
  printf "  \033[1;32m3)\033[0m high     \033[0;90m(%s)\033[0m\n" "$(t "320 kbps AAC/lossy" "320 kbps AAC/сжатый")" >&2
  printf "  \033[1;32m4)\033[0m low      \033[0;90m(%s)\033[0m\n" "$(t "compact / mobile" "компактный")" >&2

  local default_opt="1"
  case "$current" in
    lossless) default_opt="2" ;;
    high)     default_opt="3" ;;
    low)      default_opt="4" ;;
  esac

  local ch
  ch="$(ask "$(t "Quality [1-4]" "Качество [1-4]")" "$default_opt")"
  case "$ch" in
    2|lossless) printf "lossless\n" ;;
    3|high)     printf "high\n" ;;
    4|low)      printf "low\n" ;;
    *)          printf "hi-res\n" ;;
  esac
}

read_yadal_template_from_toml() {
  local path="$1"
  [[ -f "$path" ]] || return 0
  python3 - "$path" <<'PY' 2>/dev/null || true
import pathlib, re, sys
p = pathlib.Path(sys.argv[1])
txt = p.read_text(encoding="utf-8", errors="replace")
m = re.search(r"(?m)^output_template\s*=\s*(?:'((?:''|[^'])*)'|\"((?:\\\"|[^\"])*)\")", txt)
if m:
    if m.group(1) is not None:
        print(m.group(1).replace("''", "'"))
    else:
        print(m.group(2).replace('\\"', '"').replace('\\\\', '\\'))
PY
}

choose_template() {
  local title="$1" old="$2" standard="$3" example="$4" alt="$5" sample="$6"
  [[ -n "$old" ]] || old="$standard"
  local current_label
  if [[ "$old" == "$standard" ]]; then
    current_label="$example"
  elif [[ "$old" == "$alt" ]]; then
    current_label="$sample"
  else
    current_label="MiniJinja"
  fi

  printf "\n\033[1;35m%s\033[0m\n" "$title" >&2
  printf "  \033[1;32m1)\033[0m %s \033[0;36m-> %s\033[0m\n" "$(t "Keep current" "Оставить текущий")" "$current_label" >&2
  printf "  \033[1;32m2)\033[0m %s\n" "$example" >&2
  printf "  \033[1;32m3)\033[0m %s\n" "$sample" >&2
  printf "  \033[1;32m4)\033[0m %s\n" "$(t "Edit MiniJinja" "Редактировать MiniJinja")" >&2

  while true; do
    local choice custom
    choice="$(ask "$(t "Preset [1-4]" "Шаблон [1-4]")" "1")"
    case "$choice" in
      1) printf "%s\n" "$old"; return 0 ;;
      2) printf "%s\n" "$standard"; return 0 ;;
      3) printf "%s\n" "$alt"; return 0 ;;
      4)
        if [[ -r /dev/tty ]]; then
          IFS= read -e -r -i "$old" -p "MiniJinja > " custom < /dev/tty || true
        else
          custom="$(ask "MiniJinja" "$old")"
        fi
        case "/$custom/" in
          *'/../'*|//*|*\\*)
            warn "$(t "Unsafe path pattern rejected" "Небезопасный шаблон пути отклонён")"
            continue
            ;;
        esac
        if [[ "$custom" != *'{{ track.extension }}'* ]]; then
          warn "$(t "Template must contain {{ track.extension }}" "Шаблон должен содержать {{ track.extension }}")"
          continue
        fi
        printf "%s\n" "$custom"
        return 0
        ;;
      *)
        warn "$(t "Invalid option" "Неверный выбор")"
        ;;
    esac
  done
}

write_yadal_toml_if_safe() {
  local path="$1" tpl="$2" qual="$3"
  if [[ "$tpl" == *$'\n'* || "$tpl" == *$'\r'* ]]; then
    warn "Multiline output_template is not supported; keeping original for $path"
    return 0
  fi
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

naming_menu() {
  local audio_quality="$1"
  local single="$APP_DIR/config_single/yadal/config.toml"
  local album="$APP_DIR/config_album/yadal/config.toml"
  local music="$APP_DIR/config/yadal/config.toml"

  local tpl_single_def='{{ album.artists[0] }} - {{ album.title }} - {{ track.title }}{% if track.version %} ({{ track.version }}){% endif %}{% if track.explicit %} (Explicit){% endif %}.{{ track.extension }}'
  local tpl_album_def='{{ album.artists[0] }} - {{ album.title }}{% if album.version %} ({{ album.version }}){% endif %}/{{ "%02d"|format(track.number) }} {{ track.title }}{% if track.version %} ({{ track.version }}){% endif %}{% if track.explicit %} (Explicit){% endif %}.{{ track.extension }}'
  local tpl_music_def='{{ album.artists[0] }}/{{ album.artists[0] }} - {{ album.title }}{% if album.version %} ({{ album.version }}){% endif %}/{{ "%02d"|format(track.number) }} {{ track.title }}{% if track.version %} ({{ track.version }}){% endif %}{% if track.explicit %} (Explicit){% endif %}.{{ track.extension }}'

  local old_s old_a old_m
  old_s="$(read_yadal_template_from_toml "$single")"
  old_a="$(read_yadal_template_from_toml "$album")"
  old_m="$(read_yadal_template_from_toml "$music")"

  local tpl_single="$tpl_single_def"
  local tpl_album="$tpl_album_def"
  local tpl_music="$tpl_music_def"

  local alt_single='{{ album.artists[0] }} - {{ track.title }}{% if track.version %} ({{ track.version }}){% endif %}{% if track.explicit %} (Explicit){% endif %}.{{ track.extension }}'
  local alt_music='{{ album.artists[0] }}/{{ album.title }}{% if album.version %} ({{ album.version }}){% endif %}/{{ "%02d"|format(track.number) }} {{ track.title }}{% if track.version %} ({{ track.version }}){% endif %}{% if track.explicit %} (Explicit){% endif %}.{{ track.extension }}'

  if ask_yn "$(t "Choose file naming patterns?" "Настроить шаблоны имён файлов yadal?")" "n"; then
    tpl_single="$(choose_template "$(t "Singles (DailyDiscovery / Various)" "Синглы (DailyDiscovery / Various)")" "${old_s:-$tpl_single_def}" "$tpl_single_def" "Muse - Origin - Bliss.flac" "$alt_single" "Muse - Bliss.flac")"
    tpl_album="$(choose_template "$(t "Albums (Various Albums / ZIP)" "Альбомы (Various Albums / ZIP)")" "${old_a:-$tpl_album_def}" "$tpl_album_def" "Muse - Origin/02 Bliss.flac" "$tpl_music_def" "Muse/Muse - Origin/02 Bliss.flac")"
    tpl_music="$(choose_template "$(t "Music library (music)" "Музыкальная библиотека (music)")" "${old_m:-$tpl_music_def}" "$tpl_music_def" "Muse/Muse - Origin/02 Bliss.flac" "$alt_music" "Muse/Origin/02 Bliss.flac")"
  else
    tpl_single="${old_s:-$tpl_single_def}"
    tpl_album="${old_a:-$tpl_album_def}"
    tpl_music="${old_m:-$tpl_music_def}"
  fi

  write_yadal_toml_if_safe "$single" "$tpl_single" "$audio_quality"
  write_yadal_toml_if_safe "$album" "$tpl_album" "$audio_quality"
  write_yadal_toml_if_safe "$music" "$tpl_music" "$audio_quality"
}

write_htpasswd_user() {
  local file="$1" user="$2" pass="$3"
  if ! command -v htpasswd >/dev/null 2>&1 || [[ -z "$user" || -z "$pass" ]]; then
    return 0
  fi
  mkdir -p "$(dirname "$file")"
  if [[ -f "$file" ]]; then
    htpasswd -bB "$file" "$user" "$pass" >/dev/null
  else
    htpasswd -cbB "$file" "$user" "$pass" >/dev/null
  fi
  chmod 0640 "$file"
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
  if ! ask_yn "$(t 'Configure Nginx location block automatically?' 'Настроить блок location в Nginx автоматически?')" "n"; then
    echo "$snippet"
    return 0
  fi
  local ng_file real_ng
  ng_file="$(ask "$(t 'Nginx site file' 'Файл сайта Nginx')" "/etc/nginx/sites-enabled/default")"
  real_ng="$(readlink -f "$ng_file" 2>/dev/null || echo "$ng_file")"
  if [[ ! -f "$real_ng" ]]; then
    warn "Nginx file not found: $real_ng"
    echo "$snippet"
    return 0
  fi
  grep -n 'server_name' "$real_ng" || true
  local backup_dir="/var/backups/daily_discovery"
  mkdir -p "$backup_dir"
  local backup="$backup_dir/$(basename "$real_ng").$(date +%Y%m%d_%H%M%S).bak"
  cp -a "$real_ng" "$backup"
  python3 - "$real_ng" "$snippet" <<'PY'
import pathlib, re, sys
p, snippet = pathlib.Path(sys.argv[1]), sys.argv[2]
txt = p.read_text(encoding="utf-8")
txt = re.sub(r"# --- Daily Discovery BEGIN ---.*?# --- Daily Discovery END ---\n?", "", txt, flags=re.S)

server_match = re.search(r"\bserver\s*\{", txt)
if not server_match:
    sys.exit(2)

depth = 0
in_single = False
in_double = False
escaped = False
insert_idx = -1

for i in range(server_match.start(), len(txt)):
    ch = txt[i]
    if escaped:
        escaped = False
        continue
    if ch == "\\" and in_double:
        escaped = True
        continue
    if ch == "'" and not in_double:
        in_single = not in_single
        continue
    if ch == '"' and not in_single:
        in_double = not in_double
        continue
    if in_single or in_double:
        continue
    if ch == "{":
        depth += 1
    elif ch == "}":
        depth -= 1
        if depth == 0:
            insert_idx = i
            break

if insert_idx == -1:
    sys.exit(2)

p.write_text(txt[:insert_idx] + "\n" + snippet + "\n" + txt[insert_idx:], encoding="utf-8")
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
  local f
  for f in i18n.py daily_discovery.py mb_prefetch.py web_panel.py index.html requirements.txt; do
    if [[ -f "$SRC_DIR/$f" ]]; then
      cp -f "$SRC_DIR/$f" "$APP_DIR/$f"
    fi
  done
  chown -R root:root "$APP_DIR"
  chmod 0755 "$APP_DIR"
  chown -R "$SVC_USER:$SVC_GROUP" "$LOGS_DIR" "$APP_DIR/config" "$APP_DIR/config_single" "$APP_DIR/config_album"
  if [[ -f "$APP_DIR/.env" ]]; then
    chown "$SVC_USER:$SVC_GROUP" "$APP_DIR/.env"
    chmod 0600 "$APP_DIR/.env"
  fi
  for f in "$APP_DIR/discovery_state.json" "$APP_DIR/discovery_blacklist.json" "$APP_DIR/mb_cache.json"; do
    if [[ -f "$f" ]]; then
      chown "$SVC_USER:$SVC_GROUP" "$f"
      chmod 0660 "$f"
    fi
  done
}

setup_venv() {
  python3 -m venv "$APP_DIR/venv"
  if ! "$APP_DIR/venv/bin/pip" install --no-input -r "$APP_DIR/requirements.txt"; then
    "$APP_DIR/venv/bin/pip" install --no-input fastapi==0.115.6 uvicorn==0.34.0 python-multipart==0.0.20
  fi
  chown -R root:root "$APP_DIR/venv"
}

collect_env() {
  load_env_safe "$APP_DIR/.env"
  local nd_url nd_user nd_pass lb_user lb_token web_user web_pass web_port
  while true; do
    nd_url="$(ask "Navidrome URL" "${NAVIDROME_URL:-http://127.0.0.1:4533}")"
    nd_user="$(ask "Navidrome user" "${ND_USER:-admin}")"
    nd_pass="$(ask_secret "Navidrome password" "${ND_PASS:-}")"
    lb_user="$(ask "ListenBrainz user" "${LISTENBRAINZ_USER:-}")"
    lb_token="$(ask_secret "ListenBrainz token" "${LISTENBRAINZ_TOKEN:-}")"
    if check_api_credentials "$nd_url" "$nd_user" "$nd_pass" "$lb_token"; then
      break
    fi
    if ! ask_yn "$(t 'Retry credentials?' 'Повторить ввод данных?')" "y"; then
      break
    fi
  done

  web_user="$(ask "Web UI user" "${WEB_USER:-admin}")"
  web_pass="$(ask_secret "Web UI password" "${WEB_PASS:-}")"
  web_port="$(ask "Web UI port" "${WEB_PORT:-8765}")"

  local ua_url ua_email mb_ua
  ua_url="$(ask "Site URL (for MusicBrainz User-Agent)" "https://example.com")"
  ua_email="$(ask "Contact email (for MusicBrainz User-Agent)" "admin@example.com")"
  mb_ua="DailyDiscoveryYadal/1.0 (${ua_url}; ${ua_email})"

  local nc_enabled="0" nc_occ="" nc_user="${NEXTCLOUD_USER:-}"
  local nc_disc="${NC_PATH_DISCOVERY:-}" nc_var="${NC_PATH_VARIOUS:-}"
  local nc_var_alb="${NC_PATH_VARIOUS_ALBUMS:-}" nc_music="${NC_PATH_MUSIC:-}"
  local nc_default="n"
  if [[ "${NEXTCLOUD_ENABLED:-0}" == "1" ]]; then
    nc_default="y"
  fi
  if ask_yn "$(t 'Enable Nextcloud occ scan?' 'Включить сканирование Nextcloud (occ)?')" "$nc_default"; then
    nc_enabled="1"
    nc_occ="$(ask "occ command" "${NEXTCLOUD_OCC_CMD:-php /var/www/nextcloud/occ}")"
    nc_user="$(ask "Nextcloud user" "${NEXTCLOUD_USER:-admin}")"
    nc_music="$(ask "Nextcloud path for music" "$nc_music")"
    nc_disc="$(ask "Nextcloud path for DailyDiscovery" "$nc_disc")"
    nc_var="$(ask "Nextcloud path for Various" "$nc_var")"
    nc_var_alb="$(ask "Nextcloud path for Various Albums" "$nc_var_alb")"
  fi

  local music_root="${MUSIC_ROOT:-/srv/music}"
  music_root="$(ask "$(t "Music library directory" "Директория с музыкальной библиотекой")" "$music_root")"
  local discovery_dir various_dir various_albums_dir
  discovery_dir="$(ask "$(t "DailyDiscovery directory" "Директория DailyDiscovery")" "${DISCOVERY_DIR:-$music_root/DailyDiscovery}")"
  various_dir="$(ask "$(t "Various directory" "Директория Various")" "${VARIOUS_DIR:-$music_root/Various}")"
  various_albums_dir="$(ask "$(t "Various Albums directory" "Директория Various Albums")" "${VARIOUS_ALBUMS_DIR:-$music_root/Various Albums}")"

  local audio_quality
  audio_quality="$(choose_yadal_quality "${YADAL_QUALITY:-hi-res}")"
  naming_menu "$audio_quality"

  export SVC_USER UI_LANG LANG="$SYS_LOCALE" LC_ALL="$SYS_LOCALE"
  export NAVIDROME_URL="$nd_url" ND_USER="$nd_user" ND_PASS="$nd_pass"
  export LISTENBRAINZ_USER="$lb_user" LISTENBRAINZ_TOKEN="$lb_token" MB_USER_AGENT="$mb_ua"
  export WEB_USER="$web_user" WEB_PASS="$web_pass" WEB_PORT="$web_port"
  export YADAL_BIN="$YADAL_BIN_SELECTED" YADAL_QUALITY="$audio_quality" TIDAL_COUNTRY="${TIDAL_COUNTRY:-US}"
  export NEXTCLOUD_ENABLED="$nc_enabled" NEXTCLOUD_OCC_CMD="$nc_occ" NEXTCLOUD_USER="$nc_user"
  export NC_PATH_MUSIC="$nc_music" NC_PATH_DISCOVERY="$nc_disc" NC_PATH_VARIOUS="$nc_var" NC_PATH_VARIOUS_ALBUMS="$nc_var_alb"
  export MUSIC_ROOT="$music_root" DISCOVERY_DIR="$discovery_dir"
  export VARIOUS_DIR="$various_dir" VARIOUS_ALBUMS_DIR="$various_albums_dir"
  export RETENTION_DAYS="${RETENTION_DAYS:-30}" MB_RETRY_DELAY_MINUTES="${MB_RETRY_DELAY_MINUTES:-15}" CRON_SLEEP_MAX_SEC="${CRON_SLEEP_MAX_SEC:-129600}"

  write_env_file "$APP_DIR/.env"
  chown "$SVC_USER:$SVC_GROUP" "$APP_DIR/.env"
  chmod 0600 "$APP_DIR/.env"

  write_htpasswd_user "$HTPASSWD_FILE" "$web_user" "$web_pass"

  configure_nginx_flow "$web_port"
  echo "Summary: .env=$APP_DIR/.env (secrets: ND_PASS, WEB_PASS, LISTENBRAINZ_TOKEN)"
  echo "Services: discovery-web.service, discovery-mb-prefetch.service, discovery-mb-prefetch.timer"
}

install_units_and_cron() {
  local music_root="${MUSIC_ROOT:-/srv/music}"
  local web_port="${WEB_PORT:-8765}"
  local sleep_max="${CRON_SLEEP_MAX_SEC:-129600}"
  local py_bin="${APP_DIR}/venv/bin/python"
  if [[ ! -x "$py_bin" ]]; then
    py_bin="/usr/bin/python3"
  fi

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
ExecStart=/usr/bin/flock -n /tmp/daily_discovery.lock ${py_bin} -u ${APP_DIR}/mb_prefetch.py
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

  local cron_line="0 4 * * 2 sleep \$((RANDOM * 4 % ${sleep_max})) && cd ${APP_DIR} && /usr/bin/flock -n /tmp/daily_discovery.lock ${py_bin} ${APP_DIR}/daily_discovery.py >> ${LOGS_DIR}/cron.log 2>&1"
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
      if [[ -s "$tmp_cron" ]]; then
        crontab -u "$PREV_SVC_USER" "$tmp_cron"
      else
        crontab -u "$PREV_SVC_USER" -r 2>/dev/null || true
      fi
      rm -f "$tmp_cron"
    fi
  fi
}

if [[ "$MODE" == "check" ]]; then
  run_check
fi
if [[ "$MODE" == "remove" ]]; then
  run_remove
fi
if [[ "$MODE" == "dry_run" ]]; then
  load_env_safe "$APP_DIR/.env"
  python3 "$APP_DIR/daily_discovery.py" --dry-run
  exit $?
fi

choose_language
detect_distro
maybe_wrap_in_screen

if [[ "$MODE" == "lang" ]]; then
  case "$UI_LANG_ARG" in
    en|ru) UI_LANG="$UI_LANG_ARG" ;;
    *) err "Use en or ru"; exit 1 ;;
  esac
  ensure_system_locale "$UI_LANG"
  detect_previous_service_user
  load_env_safe "$APP_DIR/.env"
  export UI_LANG LANG="$(map_sys_locale "$UI_LANG")" LC_ALL="$(map_sys_locale "$UI_LANG")"
  if [[ -f "$APP_DIR/.env" ]]; then
    write_env_file "$APP_DIR/.env"
  fi
  systemctl restart discovery-web.service || true
  exit 0
fi

if [[ "$MODE" == "install" ]]; then
  choose_service_user
  if [[ "$PKG_MGR" == "apt" ]]; then
    apt-get update -qq
    DEBIAN_FRONTEND=noninteractive apt-get install -y python3 python3-venv python3-pip ffmpeg curl git util-linux apache2-utils ca-certificates locales
  fi
  ensure_system_locale "$UI_LANG"
  deploy_files_and_perms
  setup_venv
  acquire_yadal_binary
  collect_env
  install_units_and_cron
  cleanup_yadal_build_env
  if ask_yn "$(t 'Run read-only --dry-run check now?' 'Запустить проверку --dry-run прямо сейчас?')" "y"; then
    sudo -u "$SVC_USER" "$APP_DIR/venv/bin/python" "$APP_DIR/daily_discovery.py" --dry-run || true
    echo "Repeat later: sudo -u $SVC_USER $APP_DIR/venv/bin/python $APP_DIR/daily_discovery.py --dry-run"
  fi
elif [[ "$MODE" == "update" ]]; then
  detect_previous_service_user
  SVC_USER="${PREV_SVC_USER:-navidrome}"
  SVC_GROUP="$(id -gn "$SVC_USER")"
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