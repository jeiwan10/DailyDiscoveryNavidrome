#!/usr/bin/env bash
set -euo pipefail

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd /

APP_DIR="/opt/daily_discovery"
STATE_DIR="$APP_DIR/state"
LOGS_DIR="$APP_DIR/logs"
INSTALL_LOG_FILE="$LOGS_DIR/install.log"
APP_LOG_FILE="$LOGS_DIR/daily_discovery.log"
SVC_USER="navidrome"
SVC_GROUP="navidrome"
PREV_SVC_USER=""
PREV_SVC_GROUP=""
USER_CHANGED=0
RATELIMIT_CONF="/etc/nginx/conf.d/discovery-ratelimit.conf"
MODE="install"
UI_LANG="en"
UI_LANG_ARG=""
SYS_LOCALE="C.UTF-8"
SCREEN_WRAP_DONE=0
BOOTSTRAPPED_FROM_GIT=0
REPO_URL="https://github.com/jeiwan10/DailyDiscoveryNavidrome"
YADAL_BIN_SELECTED="/usr/local/bin/yadal"
YADAL_BUILT_BY_SCRIPT=0
INSTALLED_RUSTUP=0
INSTALLED_BUILD_PKGS=()
ORIG_ARGS=("$@")
SITE_URL_INPUT="https://example.com"
WEB_UI_URL=""
INSTALL_LOG_ACTIVE=0
TMP_FETCH_DIR=""
DETECTED_TIDAL_COUNTRY=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --check)                 MODE="check"; shift ;;
    --dry-run)               MODE="dry_run"; shift ;;
    --update)                MODE="update"; shift ;;
    --reconfigure)           MODE="reconfigure"; shift ;;
    --reniew-session)        MODE="renew_session"; shift ;;
    --remove)                MODE="remove"; shift ;;
    --lang)                  MODE="lang"; UI_LANG_ARG="${2:-}"; shift 2 ;;
    --screen-wrapped)        SCREEN_WRAP_DONE=1; shift ;;
    --bootstrapped-from-git) BOOTSTRAPPED_FROM_GIT=1; shift ;;
    *) echo "Usage: $0 [--check | --dry-run | --update | --reconfigure | --reniew-session | --remove | --lang <en|ru>]"; exit 1 ;;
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

cleanup_tmp() {
  if [[ -n "$TMP_FETCH_DIR" && -d "$TMP_FETCH_DIR" ]]; then
    rm -rf "$TMP_FETCH_DIR" || true
  fi
}
trap cleanup_tmp EXIT

run_as_svc() {
  if command -v sudo >/dev/null 2>&1; then
    sudo -u "$SVC_USER" "$@"
  elif command -v runuser >/dev/null 2>&1; then
    runuser -u "$SVC_USER" -- "$@"
  else
    su -s /bin/sh "$SVC_USER" -c "$(printf '%q ' "$@")"
  fi
}

enable_install_log() {
  if [[ "$INSTALL_LOG_ACTIVE" -eq 1 ]]; then
    return 0
  fi
  mkdir -p "$LOGS_DIR"
  touch "$INSTALL_LOG_FILE"
  chmod 0640 "$INSTALL_LOG_FILE" || true
  if [[ -n "${SVC_USER:-}" ]] && id "$SVC_USER" >/dev/null 2>&1; then
    chown "$SVC_USER:$SVC_GROUP" "$LOGS_DIR" "$INSTALL_LOG_FILE" 2>/dev/null || true
  fi
  exec > >(tee -a "$INSTALL_LOG_FILE") 2>&1
  INSTALL_LOG_ACTIVE=1
}

trim_spaces() {
  local s="$1"
  s="${s#"${s%%[![:space:]]*}"}"
  s="${s%"${s##*[![:space:]]}"}"
  printf "%s" "$s"
}

normalize_file_path() {
  local s
  s="$(trim_spaces "$1")"
  while [[ "$s" != "/" && "$s" == */ ]]; do
    s="${s%/}"
  done
  printf "%s" "$s"
}

normalize_dir_path() {
  local s
  s="$(trim_spaces "$1")"
  while [[ "$s" != "/" && "$s" == */ ]]; do
    s="${s%/}"
  done
  printf "%s" "$s"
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

ask_file() {
  local prompt="$1" default="${2:-}" var=""
  if [[ -r /dev/tty ]]; then
    if [[ -n "$default" ]]; then
      IFS= read -e -r -i "$default" -p "$prompt (TAB): " var < /dev/tty || true
    else
      IFS= read -e -r -p "$prompt (TAB): " var < /dev/tty || true
    fi
    normalize_file_path "${var:-$default}"
    printf "\n"
  else
    normalize_file_path "$(ask "$prompt" "$default")"
    printf "\n"
  fi
}

ask_dir() {
  local prompt="$1" default="${2:-}" var=""
  if [[ -r /dev/tty ]]; then
    if [[ -n "$default" ]]; then
      IFS= read -e -r -i "$default" -p "$prompt (TAB): " var < /dev/tty || true
    else
      IFS= read -e -r -p "$prompt (TAB): " var < /dev/tty || true
    fi
    normalize_dir_path "${var:-$default}"
    printf "\n"
  else
    normalize_dir_path "$(ask "$prompt" "$default")"
    printf "\n"
  fi
}

ask_path() {
  ask_dir "$1" "$2"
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
  local drop_nd_pass="${2:-1}"
  local example_path=""
  local p
  for p in "$SRC_DIR/.env.example" "$APP_DIR/.env.example"; do
    if [[ -f "$p" ]]; then
      example_path="$p"
      break
    fi
  done

  python3 - "$target" "$example_path" "$drop_nd_pass" <<'PY'
import os, re, sys
from pathlib import Path

target = Path(sys.argv[1])
example = Path(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2] else None
drop_nd_pass = (sys.argv[3] == "1") if len(sys.argv) > 3 else True

obsolete_keys = {"WEB_USER", "WEB_PASS"}
if drop_nd_pass:
    obsolete_keys.add("ND_PASS")

fallback_keys = [
    "SVC_USER", "UI_LANG", "LANG", "LC_ALL",
    "STATE_DIR", "STATE_FILE", "BLACKLIST_FILE", "MB_CACHE_FILE", "RETRY_QUEUE_FILE", "STATE_LOCK",
    "LOGS_DIR", "LOG_FILE",
    "NAVIDROME_URL", "ND_USER", "ND_TOKEN", "ND_SALT", "NOW_PLAYING_MAX_MINUTES", "SCAN_WAIT_SEC",
    "LISTENBRAINZ_USER", "LISTENBRAINZ_TOKEN", "LISTENBRAINZ_LIMIT",
    "MB_USER_AGENT", "MB_CACHE_ONLY", "MB_PREFETCH_BATCH_SIZE", "MB_PREFETCH_SLEEP_SEC",
    "MB_RETRY_DELAY_MINUTES", "SITE_URL",
    "WEB_PORT", "YADAL_TMP_DIR",
    "YADAL_BIN", "YADAL_QUALITY", "TIDAL_COUNTRY", "TIDAL_TOKEN", "TIDAL_SESSION_FILES",
    "YADAL_CONFIG_DIR", "YADAL_SINGLE_CONFIG_HOME", "YADAL_ALBUM_CONFIG_HOME",
    "YADAL_CMD_TEMPLATE", "YADAL_SESSION_CMD_TEMPLATE",
    "YADAL_TIMEOUT_SEC", "YADAL_DELAY_MIN_SEC", "YADAL_DELAY_MAX_SEC",
    "YADAL_BATCH_SIZE", "YADAL_BATCH_PAUSE_MIN_SEC", "YADAL_BATCH_PAUSE_MAX_SEC",
    "MAX_DOWNLOADS_PER_RUN", "YADAL_MAX_FAILURES", "MAX_RUN_MINUTES", "DRY_RUN_DOWNLOAD",
    "TOTAL_TRACKS", "MAX_PER_ARTIST", "RETENTION_DAYS", "CRON_SLEEP_MAX_SEC",
    "MUSIC_ROOT", "DISCOVERY_DIR", "VARIOUS_DIR", "VARIOUS_ALBUMS_DIR",
    "NEXTCLOUD_ENABLED", "NEXTCLOUD_OCC_CMD", "NEXTCLOUD_USER",
    "NC_PATH_MUSIC", "NC_PATH_DISCOVERY", "NC_PATH_VARIOUS", "NC_PATH_VARIOUS_ALBUMS",
]

existing_vals: dict[str, str] = {}
if target.exists():
    for raw in target.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in ('"', "'"):
            v = v[1:-1]
        if k not in obsolete_keys:
            existing_vals[k] = v

def esc_double(val: str) -> str:
    return (
        val.replace("\\", "\\\\")
           .replace('"', '\\"')
           .replace("$", "\\$")
           .replace("`", "\\`")
           .replace("\n", "\\n")
    )

def resolve_value(key: str, default_val: str) -> str:
    if key in os.environ and os.environ[key] != "":
        return os.environ[key]
    if key in existing_vals and existing_vals[key] != "":
        return existing_vals[key]
    return os.environ.get(key, default_val)

lines: list[str] = []
seen_keys: set[str] = set()

if example and example.exists():
    key_re = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$")
    for raw in example.read_text(encoding="utf-8", errors="replace").splitlines():
        m = key_re.match(raw.strip())
        if not m:
            lines.append(raw)
            continue
        k, default_raw = m.group(1), m.group(2).strip()
        if k in obsolete_keys:
            continue
        if len(default_raw) >= 2 and default_raw[0] == default_raw[-1] and default_raw[0] in ('"', "'"):
            default_raw = default_raw[1:-1]
        val = resolve_value(k, default_raw)
        lines.append(f'{k}="{esc_double(val)}"')
        seen_keys.add(k)

for k in fallback_keys:
    if k not in seen_keys and k not in obsolete_keys:
        val = resolve_value(k, "")
        lines.append(f'{k}="{esc_double(val)}"')
        seen_keys.add(k)

for k, v in existing_vals.items():
    if k not in seen_keys and k not in obsolete_keys and re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", k):
        lines.append(f'{k}="{esc_double(v)}"')

target.parent.mkdir(parents=True, exist_ok=True)
target.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
PY
}

check_navidrome_token() {
  local nd_url="$1" nd_user="$2" nd_token="$3" nd_salt="$4"
  [[ -n "$nd_url" && -n "$nd_user" && -n "$nd_token" && -n "$nd_salt" ]] || return 1
  local tmp_json http_code status
  tmp_json="$(mktemp)"
  http_code="$(curl -s -G -o "$tmp_json" -w '%{http_code}' \
    --data-urlencode "u=${nd_user}" \
    --data-urlencode "t=${nd_token}" \
    --data-urlencode "s=${nd_salt}" \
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
      ok "$(t "Navidrome Subsonic token verified" "Токен Navidrome Subsonic API подтверждён")"
      return 0
      ;;
    failed\|*)
      warn "$(t "Navidrome auth failed: $status" "Ошибка входа в Navidrome: $status")"
      return 1
      ;;
    *)
      warn "$(t "Could not parse Navidrome response (HTTP $http_code)" "Не удалось разобрать ответ Navidrome (HTTP $http_code)")"
      return 1
      ;;
  esac
}

prompt_navidrome_token_auth() {
  local nd_url="$1" default_user="${2:-admin}"
  local nd_user nd_pass nd_salt nd_token
  while true; do
    nd_user="$(ask "Navidrome user" "$default_user")"
    nd_pass="$(ask_secret "Navidrome password (used only to generate Subsonic token, not stored)" "")"
    if [[ -z "$nd_pass" ]]; then
      warn "$(t "Password cannot be empty" "Пароль не может быть пустым")"
      continue
    fi
    read -r nd_salt nd_token < <(python3 - "$nd_pass" <<'PY'
import hashlib, secrets, sys
salt = secrets.token_hex(6)
tok = hashlib.md5((sys.argv[1] + salt).encode("utf-8")).hexdigest()
print(salt, tok)
PY
)
    if check_navidrome_token "$nd_url" "$nd_user" "$nd_token" "$nd_salt"; then
      export ND_USER="$nd_user" ND_TOKEN="$nd_token" ND_SALT="$nd_salt"
      unset ND_PASS || true
      return 0
    fi
    if ! ask_yn "$(t 'Retry Navidrome credentials?' 'Повторить ввод данных Navidrome?')" "y"; then
      return 1
    fi
  done
}

sync_env_from_example() {
  local target="$APP_DIR/.env"
  local example_path=""
  local p
  for p in "$SRC_DIR/.env.example" "$APP_DIR/.env.example"; do
    if [[ -f "$p" ]]; then
      example_path="$p"
      break
    fi
  done
  [[ -n "$example_path" ]] || return 0

  local current_svc_user="$SVC_USER"
  local chosen_lang="$UI_LANG"
  load_env_safe "$target"
  export SVC_USER="$current_svc_user"
  export UI_LANG="$chosen_lang"
  export LANG="$SYS_LOCALE" LC_ALL="$SYS_LOCALE"
  export LOGS_DIR="$LOGS_DIR"
  export LOG_FILE="$APP_LOG_FILE"
  if [[ -n "$DETECTED_TIDAL_COUNTRY" ]]; then
    export TIDAL_COUNTRY="$DETECTED_TIDAL_COUNTRY"
  fi

  local drop_nd_pass="1"
  local had_nd_pass="0"
  if grep -qE '^ND_PASS=' "$target" 2>/dev/null; then
    had_nd_pass="1"
  fi

  local nd_url="${NAVIDROME_URL:-http://127.0.0.1:4533}"
  if ! check_navidrome_token "$nd_url" "${ND_USER:-}" "${ND_TOKEN:-}" "${ND_SALT:-}"; then
    echo
    warn "$(t "Navidrome Subsonic token (ND_TOKEN/ND_SALT) is missing or invalid." "Токен Navidrome Subsonic API (ND_TOKEN/ND_SALT) отсутствует или недействителен.")"
    echo "$(t "Plaintext ND_PASS is deprecated. Please re-authenticate to generate a secure token." "Хранение открытого пароля ND_PASS устарело. Пройдите повторную авторизацию для генерации безопасного токена.")"
    if prompt_navidrome_token_auth "$nd_url" "${ND_USER:-admin}"; then
      if [[ "$had_nd_pass" == "1" ]]; then
        ok "$(t "New token verified; deprecated ND_PASS will be removed from .env" "Новый токен подтверждён; устаревший ND_PASS будет удалён из .env")"
      fi
      drop_nd_pass="1"
    else
      warn "$(t "Keeping existing .env Navidrome auth; you can re-authenticate later in the Web UI or via --update." "Оставлены текущие настройки Navidrome; переавторизоваться можно позже в веб-панели или через --update.")"
      drop_nd_pass="0"
    fi
  elif [[ "$had_nd_pass" == "1" ]]; then
    ok "$(t "Valid ND_TOKEN/ND_SALT found; removing deprecated ND_PASS from .env" "Найден валидный ND_TOKEN/ND_SALT; удаляем устаревший ND_PASS из .env")"
  fi

  write_env_file "$target" "$drop_nd_pass"
  chown "$SVC_USER:$SVC_GROUP" "$target"
  chmod 0600 "$target"

  local missing_json
  missing_json="$(python3 - "$target" "$example_path" <<'PY'
import json, re, sys
from pathlib import Path

target = Path(sys.argv[1])
example = Path(sys.argv[2])

existing = {}
if target.exists():
    for raw in target.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in ('"', "'"):
            v = v[1:-1]
        existing[k] = v

key_re = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$")
ex_lines = example.read_text(encoding="utf-8", errors="replace").splitlines()
new_items = []
pending_comment = ""

for raw in ex_lines:
    s = raw.strip()
    if s.startswith("#"):
        pending_comment = s.lstrip("#").strip()
        continue
    m = key_re.match(s)
    if not m:
        pending_comment = ""
        continue
    k, d = m.group(1), m.group(2).strip()
    if len(d) >= 2 and d[0] == d[-1] and d[0] in ('"', "'"):
        d = d[1:-1]
    if k not in existing or existing[k] == "":
        if k in {"LISTENBRAINZ_TOKEN", "LISTENBRAINZ_USER", "TIDAL_SESSION_FILES", "SITE_URL"}:
            new_items.append({"key": k, "default": d, "desc": pending_comment})
    pending_comment = ""

print(json.dumps(new_items, ensure_ascii=False))
PY
)"

  local count
  count="$(python3 - "$missing_json" <<'PY'
import json, sys
print(len(json.loads(sys.argv[1])))
PY
)"
  if [[ "$count" -eq 0 ]]; then
    ok "$(t ".env synced with .env.example (obsolete keys removed)" ".env синхронизирован с .env.example (устаревшие ключи удалены)")"
    return 0
  fi

  log "$(t "New or empty .env keys from .env.example" "Новые или пустые ключи в .env из .env.example")"
  if ! ask_yn "$(t "Fill $count new/empty .env keys now?" "Заполнить $count новых/пустых ключей в .env сейчас?")" "n"; then
    return 0
  fi

  while IFS=$'\t' read -r k def_val desc; do
    [[ -z "$k" ]] && continue
    echo
    echo "$(t "Key" "Ключ"): $k"
    [[ -n "$desc" ]] && echo "$(t "Expected" "Ожидается"): $desc"
    echo "$(t "Default" "По умолчанию"): ${def_val:-<empty>}"
    if ! ask_yn "$(t "Set value for $k?" "Заполнить значение для $k?")" "n"; then
      continue
    fi
    local val
    case "$k" in
      LISTENBRAINZ_TOKEN)
        val="$(ask_secret "$k" "${!k:-$def_val}")"
        ;;
      TIDAL_SESSION_FILES)
        val="$(ask_file "$k" "${!k:-$def_val}")"
        ;;
      *)
        val="$(ask "$k" "${!k:-$def_val}")"
        ;;
    esac
    export "$k=$val"
  done < <(python3 - "$missing_json" <<'PY'
import json, sys
for i in json.loads(sys.argv[1]):
    print(f"{i['key']}\t{i['default']}\t{i['desc']}")
PY
)

  write_env_file "$target" "$drop_nd_pass"
  chown "$SVC_USER:$SVC_GROUP" "$target"
  chmod 0600 "$target"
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
    if [[ "$k" == "LC_ALL" || "$k" == "LANG" ]]; then
      continue
    fi
    printf -v "$k" '%s' "$v"
    export "$k"
  done < "$target"
}

detect_distro() {
  PKG_MGR="unknown"
  if [[ -f /etc/os-release ]]; then
    # shellcheck disable=SC1091
    . /etc/os-release
  fi
  if command -v apt-get >/dev/null 2>&1; then PKG_MGR="apt"
  elif command -v pacman >/dev/null 2>&1; then PKG_MGR="pacman"
  elif command -v dnf >/dev/null 2>&1; then PKG_MGR="dnf"; fi
}

detect_repo_url() {
  if command -v git >/dev/null 2>&1 && git -C "$SRC_DIR" remote get-url origin >/dev/null 2>&1; then
    REPO_URL="$(git -C "$SRC_DIR" remote get-url origin | sed -E 's#\.git$##; s#^git@github\.com:#https://github.com/#')"
  fi
  REPO_URL="$(normalize_dir_path "$REPO_URL")"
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
  [[ "$lang" == "en" ]] && return 0
  if command -v locale >/dev/null 2>&1 && locale -a 2>/dev/null | grep -iqE "^ru_RU\.utf-?8$"; then
    return 0
  fi
  if [[ "$PKG_MGR" == "apt" ]]; then
    apt-get install -y locales >/dev/null 2>&1 || true
    if [[ -f /etc/locale.gen ]]; then
      sed -i "s/^# *\(ru_RU.UTF-8 UTF-8\)/\1/" /etc/locale.gen || true
      grep -q "^ru_RU.UTF-8 UTF-8" /etc/locale.gen || echo "ru_RU.UTF-8 UTF-8" >> /etc/locale.gen
      locale-gen ru_RU.UTF-8 >/dev/null 2>&1 || locale-gen >/dev/null 2>&1 || true
    fi
  elif [[ "$PKG_MGR" == "dnf" ]]; then
    dnf install -y glibc-langpack-ru >/dev/null 2>&1 || true
  fi
  if ! (command -v locale >/dev/null 2>&1 && locale -a 2>/dev/null | grep -iqE "^ru_RU\.utf-?8$"); then
    SYS_LOCALE="C.UTF-8"
  fi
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

hold_screen_before_exit() {
  if [[ "$SCREEN_WRAP_DONE" -eq 1 && -n "${STY:-}" && -r /dev/tty ]]; then
    echo
    while true; do
      if ask_yn "$(t "Exit screen session now?" "Выйти из сессии screen сейчас?")" "n"; then
        break
      fi
    done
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
  id "$default_user" >/dev/null 2>&1 || default_user="www-data"
  id "$default_user" >/dev/null 2>&1 || default_user="root"

  local users
  users="$(awk -F: '$3>=100 && $3<65534 {printf "%s ", $1}' /etc/passwd || true)"
  log "$(t 'Service user selection' 'Выбор пользователя службы')"
  [[ -n "$users" ]] && echo "$(t 'Available users' 'Доступные пользователи'): $users"

  local chosen
  while true; do
    chosen="$(ask "$(t 'Service user' 'Пользователь службы')" "$default_user")"
    chosen="$(printf "%s" "$chosen" | tr -d '[:space:]')"
    [[ -z "$chosen" ]] && continue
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
  local cache_file="${MB_CACHE_FILE:-$STATE_DIR/mb_cache.json}"
  local queue_file="${RETRY_QUEUE_FILE:-$STATE_DIR/mb_retry_queue.json}"
  local check_user="${PREV_SVC_USER:-${SVC_USER:-navidrome}}"

  echo "Service user: ${check_user}"
  echo "discovery-web.service: $(systemctl is-active discovery-web.service 2>/dev/null || echo unknown)"
  systemctl show -p ActiveState,Result discovery-mb-prefetch.service 2>/dev/null || true
  systemctl list-timers --no-pager discovery-mb-prefetch.timer 2>/dev/null || true

  if command -v crontab >/dev/null 2>&1; then
    local cron_out
    cron_out="$(crontab -u "$check_user" -l 2>/dev/null | grep -F 'daily_discovery.py' || true)"
    if [[ -n "$cron_out" ]]; then
      echo "Weekly cron (${check_user}): present -> ${cron_out}"
    else
      echo "Weekly cron (${check_user}): missing"
    fi
    echo "Cron daemon: $(systemctl is-active cron 2>/dev/null || systemctl is-active crond 2>/dev/null || echo unknown)"
  else
    echo "Weekly cron: crontab command not installed"
  fi

  echo "Log path: ${LOG_FILE:-$APP_LOG_FILE}"
  echo "Install log: $INSTALL_LOG_FILE"

  python3 - "$cache_file" "$queue_file" <<'PY'
import json, sys, time
from pathlib import Path

cache_p, queue_p = Path(sys.argv[1]), Path(sys.argv[2])
if cache_p.exists():
    try:
        data = json.loads(cache_p.read_text(encoding="utf-8"))
        cnt = len(data) if isinstance(data, dict) else 0
        print(f"Cache: {cnt} entries ({cache_p})")
    except Exception as e:
        print(f"Cache: unreadable ({cache_p}: {e})")
else:
    print(f"Cache: missing ({cache_p})")

if queue_p.exists():
    try:
        q = json.loads(queue_p.read_text(encoding="utf-8"))
        mbids = q.get("mbids") or []
        ra = float(q.get("retry_after") or 0.0)
        if ra > time.time():
            ts = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime(ra))
            print(f"Retry queue: {len(mbids)} pending, next attempt at {ts} ({queue_p})")
        else:
            print(f"Retry queue: {len(mbids)} pending, ready now ({queue_p})")
    except Exception as e:
        print(f"Retry queue: unreadable ({queue_p}: {e})")
else:
    print(f"Retry queue: empty ({queue_p})")
PY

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

check_music_overlap_with_app_dir() {
  local app_real
  app_real="$(readlink -f "$APP_DIR" 2>/dev/null || echo "$APP_DIR")"
  local p real_p
  for p in "${MUSIC_ROOT:-}" "${DISCOVERY_DIR:-}" "${VARIOUS_DIR:-}" "${VARIOUS_ALBUMS_DIR:-}"; do
    [[ -z "$p" ]] && continue
    real_p="$(readlink -f "$p" 2>/dev/null || echo "$p")"
    if [[ "$real_p" == "$app_real" || "$real_p" == "$app_real/"* ]]; then
      err "Refusing to remove ${APP_DIR}: music path '${real_p}' is inside ${app_real}!"
      return 1
    fi
  done
  return 0
}

remove_project_cron_for_user() {
  local user="$1"
  id "$user" >/dev/null 2>&1 || return 0
  command -v crontab >/dev/null 2>&1 || return 0

  local old_cron rc=0
  set +e
  old_cron="$(crontab -u "$user" -l 2>&1)"
  rc=$?
  set -e
  if [[ "$rc" -ne 0 ]]; then
    if printf "%s" "$old_cron" | grep -qi "no crontab"; then
      return 0
    fi
    warn "Failed to read crontab for ${user}; leaving crontab untouched: ${old_cron}"
    return 1
  fi

  local backup_dir="/var/backups/daily_discovery"
  mkdir -p "$backup_dir"
  printf "%s\n" "$old_cron" > "${backup_dir}/crontab_${user}.$(date +%Y%m%d_%H%M%S).bak"

  local tmp_cron
  tmp_cron="$(mktemp)"
  printf "%s\n" "$old_cron" | grep -vF "${APP_DIR}/daily_discovery.py" > "$tmp_cron" || true
  if [[ -s "$tmp_cron" ]]; then
    crontab -u "$user" "$tmp_cron"
  else
    crontab -u "$user" -r 2>/dev/null || true
  fi
  rm -f "$tmp_cron"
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

  if ! check_music_overlap_with_app_dir; then
    exit 1
  fi

  log "Remove Daily Discovery / Удаление Daily Discovery"
  echo "Will be removed / Будет удалено:"
  echo "  - systemd: discovery-web.service, discovery-mb-prefetch.service, discovery-mb-prefetch.timer"
  echo "  - logrotate: /etc/logrotate.d/daily-discovery"
  echo "  - cron: daily_discovery.py for '${target_user}'"
  echo "  - directory: ${APP_DIR} (.env, logs, state, cache, venv, install.sh)"
  echo "  - untouched: music (${music_root_hint}), Nginx configs"
  echo

  if ! ask_yn "Confirm removal? / Подтвердить удаление?" "n"; then
    warn "Cancelled / Отменено."
    exit 0
  fi

  systemctl stop discovery-web.service discovery-mb-prefetch.timer discovery-mb-prefetch.service 2>/dev/null || true
  systemctl disable discovery-web.service discovery-mb-prefetch.timer 2>/dev/null || true
  rm -f /etc/systemd/system/discovery-web.service \
        /etc/systemd/system/discovery-mb-prefetch.service \
        /etc/systemd/system/discovery-mb-prefetch.timer \
        /etc/logrotate.d/daily-discovery
  systemctl daemon-reload

  remove_project_cron_for_user "$target_user" || true

  rm -rf "$APP_DIR" /tmp/daily_discovery.lock

  if [[ -f /usr/local/bin/yadal ]] && ask_yn "Remove /usr/local/bin/yadal? / Удалить бинарник yadal?" "n"; then
    rm -f /usr/local/bin/yadal
  fi

  ok "Removed / Удалено. If you added an Nginx block, remove '# --- Daily Discovery BEGIN ---' ... '# --- Daily Discovery END ---' and ${RATELIMIT_CONF}, then run 'sudo nginx -t && sudo systemctl reload nginx'."
  exit 0
}

fetch_github_update_src() {
  local repo="https://github.com/jeiwan10/DailyDiscoveryNavidrome"
  local tmp_dir
  tmp_dir="$(mktemp -d)"
  TMP_FETCH_DIR="$tmp_dir"
  log "$(t "Fetching updates from GitHub (${repo})" "Загрузка обновлений с GitHub (${repo})")"
  if command -v git >/dev/null 2>&1 && git clone --depth 1 "${repo}.git" "$tmp_dir/repo" >/dev/null 2>&1; then
    SRC_DIR="$tmp_dir/repo"
    ok "$(t "Downloaded latest sources via git" "Исходники загружены через git")"
    return 0
  fi
  if curl -fsSL "${repo}/archive/refs/heads/main.tar.gz" -o "$tmp_dir/main.tar.gz" \
     && tar -xzf "$tmp_dir/main.tar.gz" -C "$tmp_dir" \
     && [[ -d "$tmp_dir/DailyDiscoveryNavidrome-main" ]]; then
    SRC_DIR="$tmp_dir/DailyDiscoveryNavidrome-main"
    ok "$(t "Downloaded latest sources via archive" "Исходники загружены архивом")"
    return 0
  fi
  err "$(t "Failed to fetch updates from GitHub" "Не удалось загрузить обновления с GitHub")"
  return 1
}

check_listenbrainz_token() {
  local lb_token="$1"
  [[ -z "$lb_token" ]] && return 0
  local tmp_json http_code valid
  tmp_json="$(mktemp)"
  http_code="$(curl -s -o "$tmp_json" -w '%{http_code}' \
    -H "Authorization: Token ${lb_token}" \
    "https://api.listenbrainz.org/1/validate-token" || echo 000)"
  valid="$(python3 - "$tmp_json" <<'PY' 2>/dev/null || true
import json, sys
try:
    data = json.load(open(sys.argv[1], encoding="utf-8"))
    print("1" if data.get("valid") else "0")
except Exception:
    print("0")
PY
)"
  rm -f "$tmp_json"
  if [[ "$http_code" == "200" && "$valid" == "1" ]]; then
    ok "$(t "ListenBrainz token verified" "Токен ListenBrainz подтверждён")"
    return 0
  fi
  warn "$(t "ListenBrainz token check failed (HTTP $http_code)" "Проверка токена ListenBrainz не прошла (HTTP $http_code)")"
  return 1
}

sync_yadal_session_file() {
  local src_session="$1"
  local targets=(
    "$APP_DIR/config/yadal/session.json"
    "$APP_DIR/config/yadal/.local/share/yadal/session.json"
    "$APP_DIR/config_single/yadal/session.json"
    "$APP_DIR/config_album/yadal/session.json"
  )
  local dst
  for dst in "${targets[@]}"; do
    mkdir -p "$(dirname "$dst")"
    if [[ "$(readlink -f "$src_session")" != "$(readlink -f "$dst" 2>/dev/null || echo "$dst")" ]]; then
      cp -f "$src_session" "$dst"
    fi
    chown "$SVC_USER:$SVC_GROUP" "$dst"
    chmod 0600 "$dst"
  done
}

detect_tidal_country_from_session() {
  local session_path="${1:-}"
  if [[ -z "$session_path" ]]; then
    local p
    for p in \
      "$APP_DIR/config/yadal/session.json" \
      "$APP_DIR/config/yadal/.local/share/yadal/session.json" \
      "$APP_DIR/config_single/yadal/session.json" \
      "$APP_DIR/config_album/yadal/session.json"; do
      if [[ -s "$p" ]]; then
        session_path="$p"
        break
      fi
    done
  fi
  [[ -s "$session_path" ]] || return 1

  local country
  country="$(python3 - "$session_path" <<'PY' 2>/dev/null || true
import json, re, sys
from pathlib import Path

def find_cc(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k.lower() in ("country_code", "countrycode") and isinstance(v, str) and re.fullmatch(r"[A-Za-z]{2}", v.strip()):
                return v.strip().upper()
        for v in obj.values():
            res = find_cc(v)
            if res:
                return res
    elif isinstance(obj, list):
        for item in obj:
            res = find_cc(item)
            if res:
                return res
    return ""

try:
    data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8", errors="replace"))
    print(find_cc(data))
except Exception:
    pass
PY
)"
  if [[ -n "$country" ]]; then
    DETECTED_TIDAL_COUNTRY="$country"
    TIDAL_COUNTRY="$country"
    export TIDAL_COUNTRY
    ok "$(t "Detected TIDAL country from session: $TIDAL_COUNTRY" "Определён регион TIDAL из сессии: $TIDAL_COUNTRY")"
    return 0
  fi
  return 1
}

check_yadal_sessions() {
  local targets=(
    "$APP_DIR/config/yadal/.local/share/yadal/session.json"
    "$APP_DIR/config/yadal/session.json"
    "$APP_DIR/config_single/yadal/session.json"
    "$APP_DIR/config_album/yadal/session.json"
  )
  local found="" p
  for p in "${targets[@]}"; do
    if [[ -s "$p" ]]; then
      found="$p"
      break
    fi
  done
  if [[ -z "$found" ]]; then
    return 1
  fi
  sync_yadal_session_file "$found"
  detect_tidal_country_from_session "$found" || true
  ok "$(t "TIDAL session.json found ($found)" "Найден TIDAL session.json ($found)")"
  return 0
}

print_session_instructions() {
  echo
  warn "$(t "Installation continues without TIDAL session.json." "Установка продолжается без TIDAL session.json.")"
  echo "$(t "How to obtain session.json later:" "Как получить session.json позже:")"
  echo "  1) $(t "Run interactive PKCE auth: sudo ${APP_DIR}/install.sh --reniew-session" "Запустите интерактивный PKCE-вход: sudo ${APP_DIR}/install.sh --reniew-session")"
  echo "  2) $(t "Or copy an existing session.json to:" "Либо положите готовый session.json в:")"
  echo "     - ${APP_DIR}/config/yadal/session.json"
  echo "     - ${APP_DIR}/config_single/yadal/session.json"
  echo "     - ${APP_DIR}/config_album/yadal/session.json"
  echo "  3) $(t "Set ownership ${SVC_USER}:${SVC_GROUP} and chmod 0600." "Выдайте права ${SVC_USER}:${SVC_GROUP} и chmod 0600.")"
}

test_yadal_session_file() {
  local session_path="$1"
  local tmp_out tmp_log
  tmp_out="$(mktemp -d)"
  tmp_log="$(mktemp)"
  chown "$SVC_USER:$SVC_GROUP" "$tmp_out"

  set +e
  run_as_svc env \
    HOME="$APP_DIR/config/yadal" \
    XDG_CONFIG_HOME="$APP_DIR/config_single" \
    XDG_CACHE_HOME="$APP_DIR/config/yadal/.cache" \
    "$YADAL_BIN_SELECTED" download --session-file "$session_path" --output "$tmp_out" https://tidal.com/track/437468401 >"$tmp_log" 2>&1
  set -e

  local ok_auth=0
  if grep -qE "token refreshed successfully|logged in as:|using token from session file" "$tmp_log"; then
    ok_auth=1
  fi
  rm -rf "$tmp_out" "$tmp_log"

  if [[ "$ok_auth" -eq 1 ]]; then
    ok "$(t "Session check passed" "Проверка сессии пройдена")"
    return 0
  fi

  warn "$(t "Check your account, active subscription, internet connection, and access to TIDAL." "Проверьте учётную запись, активность подписки, соединение с интернетом и доступ к TIDAL.")"
  return 1
}

run_renew_session_menu() {
  if [[ -z "$YADAL_BIN_SELECTED" || ! -x "$YADAL_BIN_SELECTED" ]]; then
    if command -v yadal >/dev/null 2>&1; then
      YADAL_BIN_SELECTED="$(command -v yadal)"
    else
      warn "$(t "yadal binary not found; cannot run session check" "Бинарник yadal не найден; проверка сессии невозможна")"
      print_session_instructions
      return 0
    fi
  fi

  echo
  echo "$(t "TIDAL session setup:" "Настройка сессии TIDAL:")"
  echo "  1) $(t "Interactive TIDAL PKCE authorization" "Авторизоваться в TIDAL в интерактивном режиме (PKCE)")"
  echo "  2) $(t "Specify existing session.json and test" "Указать существующий session.json и проверить")"
  local ch
  ch="$(ask "$(t "Choice [1-2]" "Выбор [1-2]")" "1")"

  case "$ch" in
    2)
      local src_file
      while true; do
        src_file="$(ask_file "$(t "Path to existing session.json" "Путь к существующему session.json")" "$APP_DIR/config/yadal/session.json")"
        if [[ -s "$src_file" ]]; then
          break
        fi
        warn "$(t "File not found or empty: $src_file" "Файл не найден или пуст: $src_file")"
        if ! ask_yn "$(t "Retry path?" "Повторить ввод пути?")" "y"; then
          print_session_instructions
          return 0
        fi
      done

      if test_yadal_session_file "$src_file"; then
        sync_yadal_session_file "$src_file"
        detect_tidal_country_from_session "$src_file" || true
        ok "$(t "session.json synced to target directories" "session.json разложен по целевым папкам")"
      else
        print_session_instructions
      fi
      ;;
    *)
      local tmp_out
      tmp_out="$(mktemp -d)"
      chown "$SVC_USER:$SVC_GROUP" "$tmp_out"
      log "$(t "Interactive TIDAL PKCE Authorization" "Интерактивная PKCE-авторизация TIDAL")"
      echo "$(t "Open the URL from yadal, log in to TIDAL, copy the redirect URL from the browser address bar, and paste it here." "Откройте ссылку от yadal, войдите в TIDAL, скопируйте адрес редиректа из адресной строки и вставьте сюда.")"
      if [[ -r /dev/tty ]]; then
        set +e
        run_as_svc env \
          HOME="$APP_DIR/config/yadal" \
          XDG_CONFIG_HOME="$APP_DIR/config_single" \
          XDG_CACHE_HOME="$APP_DIR/config/yadal/.cache" \
          "$YADAL_BIN_SELECTED" download --output "$tmp_out" https://tidal.com/track/437468401 < /dev/tty
        set -e
      fi
      rm -rf "$tmp_out"
      if check_yadal_sessions; then
        ok "$(t "TIDAL session.json created and synced" "TIDAL session.json создан и синхронизирован")"
      else
        warn "$(t "Check your account, active subscription, internet connection, and access to TIDAL." "Проверьте учётную запись, активность подписки, соединение с интернетом и доступ к TIDAL.")"
        print_session_instructions
      fi
      ;;
  esac
}

run_yadal_pkce_auth() {
  if [[ -z "$YADAL_BIN_SELECTED" || ! -x "$YADAL_BIN_SELECTED" ]]; then
    if command -v yadal >/dev/null 2>&1; then
      YADAL_BIN_SELECTED="$(command -v yadal)"
    else
      warn "$(t "yadal binary not found; skipping PKCE login" "Бинарник yadal не найден; пропускаю PKCE-авторизацию")"
      print_session_instructions
      return 0
    fi
  fi

  if check_yadal_sessions; then
    if ! ask_yn "$(t "Re-run interactive TIDAL PKCE login anyway?" "Всё равно повторить интерактивный PKCE-вход в TIDAL?")" "n"; then
      return 0
    fi
  else
    warn "$(t "No TIDAL session.json found" "Файл session.json не найден")"
    if ! ask_yn "$(t "Run interactive TIDAL PKCE login now?" "Выполнить интерактивную PKCE-авторизацию TIDAL сейчас?")" "y"; then
      print_session_instructions
      return 0
    fi
  fi

  local tmp_out
  tmp_out="$(mktemp -d)"
  chown "$SVC_USER:$SVC_GROUP" "$tmp_out"

  if [[ -r /dev/tty ]]; then
    set +e
    run_as_svc env \
      HOME="$APP_DIR/config/yadal" \
      XDG_CONFIG_HOME="$APP_DIR/config_single" \
      XDG_CACHE_HOME="$APP_DIR/config/yadal/.cache" \
      "$YADAL_BIN_SELECTED" download --output "$tmp_out" https://tidal.com/track/437468401 < /dev/tty
    set -e
  else
    warn "$(t "No TTY available for interactive PKCE login" "Нет TTY для интерактивного PKCE-входа")"
  fi

  rm -rf "$tmp_out"

  if check_yadal_sessions; then
    ok "$(t "TIDAL session.json created and synced" "TIDAL session.json создан и синхронизирован")"
  else
    warn "$(t "Check your account, active subscription, internet connection, and access to TIDAL." "Проверьте учётную запись, активность подписки, соединение с интернетом и доступ к TIDAL.")"
    print_session_instructions
  fi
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
    REPO_URL="$(normalize_dir_path "$REPO_URL")"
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
        REPO_URL="$(normalize_dir_path "$(ask "$(t 'Repository URL' 'URL репозитория')" "$REPO_URL")")"
        ;;
      3)
        local p
        p="$(ask_file "$(t 'Path to yadal binary' 'Путь к бинарнику yadal')" "")"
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
        warn "$(t 'Building yadal from source: installs build tools, git, rustup (--profile minimal), and compiles release binary.' 'Сборка yadal из исходников: установит пакеты сборки, git, rustup (--profile minimal) и скомпилирует релизный бинарник.')"
        case "$PKG_MGR" in
          apt)
            local pkg
            for pkg in build-essential pkg-config libssl-dev git; do
              dpkg -s "$pkg" >/dev/null 2>&1 || INSTALLED_BUILD_PKGS+=("$pkg")
            done
            if [[ ${#INSTALLED_BUILD_PKGS[@]} -gt 0 ]]; then
              apt-get install -y "${INSTALLED_BUILD_PKGS[@]}"
            fi
            ;;
          dnf)
            local pkg
            for pkg in gcc gcc-c++ make pkgconfig openssl-devel git; do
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
        if [[ ! -x "$YADAL_BIN_SELECTED" ]]; then
          YADAL_BIN_SELECTED=""
        fi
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
import pathlib, sys, tomllib
p = pathlib.Path(sys.argv[1])
data = tomllib.loads(p.read_text(encoding="utf-8", errors="replace"))
val = (data.get("download") or {}).get("output_template")
if isinstance(val, str):
    print(val)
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
  python3 - "$path" "$tpl" "$qual" <<'PY'
import json, os, pathlib, re, sys, tomllib

def main() -> None:
    p = pathlib.Path(sys.argv[1])
    tpl = sys.argv[2]
    qual = sys.argv[3]

    tpl_toml = json.dumps(tpl, ensure_ascii=False)
    qual_toml = json.dumps(qual, ensure_ascii=False)

    if p.exists():
        lines = p.read_text(encoding="utf-8").splitlines()
        out: list[str] = []
        in_dl = False
        found_dl = False
        seen_tpl = False
        seen_qual = False

        def flush_missing() -> None:
            nonlocal seen_tpl, seen_qual
            if not seen_tpl:
                out.append(f"output_template = {tpl_toml}")
                seen_tpl = True
            if not seen_qual:
                out.append(f"audio_quality = {qual_toml}")
                seen_qual = True

        for line in lines:
            stripped = line.strip()
            if re.match(r"^\[.*\]$", stripped):
                if in_dl:
                    flush_missing()
                in_dl = (stripped == "[download]")
                if in_dl:
                    found_dl = True
                out.append(line)
                continue
            if in_dl and re.match(r"^output_template\s*=", stripped):
                out.append(f"output_template = {tpl_toml}")
                seen_tpl = True
                continue
            if in_dl and re.match(r"^audio_quality\s*=", stripped):
                out.append(f"audio_quality = {qual_toml}")
                seen_qual = True
                continue
            out.append(line)

        if in_dl:
            flush_missing()
        if not found_dl:
            out.extend(["", "[download]", f"output_template = {tpl_toml}", f"audio_quality = {qual_toml}"])
        candidate = "\n".join(out).rstrip() + "\n"
    else:
        candidate = (
            "[download]\n"
            'output_path = "~/Music/yadal"\n'
            f"output_template = {tpl_toml}\n"
            f"audio_quality = {qual_toml}\n"
            "max_parallel = 5\n"
            "[tags]\n"
            "enable = true\n"
        )

    tomllib.loads(candidate)
    tmp = p.with_name(f".{p.name}.tmp.{os.getpid()}")
    tmp.write_text(candidate, encoding="utf-8")
    os.replace(tmp, p)

main()
PY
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

print_manual_nginx_instructions() {
  local ratelimit_snippet="$1"
  local server_snippet="$2"
  echo
  log "$(t 'Manual Nginx configuration instructions' 'Инструкция по ручной настройке Nginx')"
  echo "1) $(t "Create file ${RATELIMIT_CONF} with the following content:" "Создайте файл ${RATELIMIT_CONF} со следующим содержимым:")"
  echo "----------------------------------------------------------------"
  printf "%s\n" "$ratelimit_snippet"
  echo "----------------------------------------------------------------"
  echo
  echo "2) $(t "Add the following block inside your Navidrome server { ... } config (e.g. /etc/nginx/sites-enabled/...):" "Добавьте следующий блок внутрь server { ... } вашего конфига Navidrome (например, /etc/nginx/sites-enabled/...):")"
  echo "----------------------------------------------------------------"
  printf "%s\n" "$server_snippet"
  echo "----------------------------------------------------------------"
  echo
  echo "3) $(t "Test and reload Nginx:" "Проверьте и перезагрузите Nginx:")"
  echo "   sudo nginx -t && sudo systemctl reload nginx"
  echo
}

configure_nginx_flow() {
  local port="$1"
  local footer_url
  footer_url="$(normalize_dir_path "$SITE_URL_INPUT")/run/updatedailydiscovery/"

  local ratelimit_snippet
  ratelimit_snippet="$(cat <<'EOF'
# /etc/nginx/conf.d/discovery-ratelimit.conf
limit_req_zone $binary_remote_addr zone=discovery_auth:10m rate=120r/m;
limit_req_zone $binary_remote_addr zone=discovery_login:10m rate=10r/m;
limit_conn_zone $binary_remote_addr zone=discovery_conn:10m;
EOF
)"

  local snippet
  snippet="$(cat <<EOF
# --- Daily Discovery BEGIN ---
sub_filter_once on;
sub_filter_types text/html;
sub_filter '</body>' '<script>(function(){if(document.getElementById("dd-footer-link"))return;var a=document.createElement("a");a.id="dd-footer-link";a.href="${footer_url}";a.target="_blank";a.rel="noopener noreferrer";a.textContent="daily update";a.style.cssText="position:fixed;right:10px;bottom:6px;z-index:9999;font-size:11px;opacity:.65;color:inherit;text-decoration:underline;";document.body.appendChild(a);})();</script></body>';

location = /run/updatedailydiscovery/api/auth/login {
    limit_req zone=discovery_login burst=5 nodelay;
    limit_conn discovery_conn 5;
    limit_req_status 429;
    add_header X-Robots-Tag "noindex, nofollow, noarchive" always;
    add_header X-Content-Type-Options "nosniff" always;
    add_header X-Frame-Options "DENY" always;
    add_header Referrer-Policy "no-referrer" always;
    add_header Cache-Control "no-store" always;

    proxy_pass http://127.0.0.1:${port}/api/auth/login;
    proxy_http_version 1.1;
    proxy_set_header Host \$host;
    proxy_set_header X-Real-IP \$remote_addr;
    proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto \$scheme;
    proxy_set_header X-Forwarded-Prefix /run/updatedailydiscovery;
}

location ^~ /run/updatedailydiscovery/ {
    limit_req zone=discovery_auth burst=60 nodelay;
    limit_conn discovery_conn 15;
    limit_req_status 429;
    add_header X-Robots-Tag "noindex, nofollow, noarchive" always;
    add_header X-Content-Type-Options "nosniff" always;
    add_header X-Frame-Options "DENY" always;
    add_header Referrer-Policy "no-referrer" always;
    add_header Cache-Control "no-store" always;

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
    print_manual_nginx_instructions "$ratelimit_snippet" "$snippet"
    warn "$(t 'No changes were made to the Nginx configuration.' 'Изменений в конфигурацию Nginx не было.')"
    return 0
  fi

  local ng_file real_ng
  while true; do
    ng_file="$(ask_file "$(t 'Nginx site config file' 'Файл конфигурации Nginx')" "/etc/nginx/sites-enabled/default")"
    real_ng="$(readlink -f "$ng_file" 2>/dev/null || echo "$ng_file")"
    if [[ -f "$real_ng" ]]; then
      break
    fi
    warn "$(t "Nginx file not found: $real_ng" "Файл конфигурации Nginx не найден: $real_ng")"
    if ! ask_yn "$(t 'Retry entering Nginx config path?' 'Повторить ввод пути к конфигу Nginx?')" "y"; then
      print_manual_nginx_instructions "$ratelimit_snippet" "$snippet"
      warn "$(t 'No changes were made to the Nginx configuration.' 'Изменений в конфигурацию Nginx не было.')"
      return 0
    fi
  done

  local server_count server_idx=1
  server_count="$(python3 - "$real_ng" <<'PY'
import pathlib, re, sys
txt = pathlib.Path(sys.argv[1]).read_text(encoding="utf-8", errors="replace")
matches = list(re.finditer(r"\bserver\s*\{", txt))
print(len(matches))
for i, m in enumerate(matches, 1):
    chunk = txt[m.start():m.start()+600]
    sn = re.findall(r"server_name\s+([^;]+);", chunk)
    lst = re.findall(r"listen\s+([^;]+);", chunk)
    print(f"SERVER|{i}|listen={','.join(lst[:2])}|server_name={','.join(sn[:2])}")
PY
)"
  local total_servers
  total_servers="$(printf "%s\n" "$server_count" | head -n1)"
  if [[ "${total_servers:-0}" -gt 1 ]]; then
    echo
    echo "$(t 'Found multiple server blocks:' 'Найдено несколько server-блоков:')"
    printf "%s\n" "$server_count" | tail -n +2 | while IFS='|' read -r _ idx lst sn; do
      echo "  $idx) $lst  [$sn]"
    done
    server_idx="$(ask "$(t 'Select server block number' 'Выберите номер server-блока')" "1")"
  fi

  local candidate
  candidate="$(mktemp)"
  python3 - "$real_ng" "$candidate" "$snippet" "$server_idx" <<'PY'
import pathlib, re, sys
src, dst, snippet = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]), sys.argv[3]
target_idx = int(sys.argv[4])
txt = src.read_text(encoding="utf-8")
txt = re.sub(r"# --- Daily Discovery BEGIN ---.*?# --- Daily Discovery END ---\n?", "", txt, flags=re.S)

matches = list(re.finditer(r"\bserver\s*\{", txt))
if not matches:
    sys.exit(2)
if target_idx < 1 or target_idx > len(matches):
    target_idx = 1
start = matches[target_idx - 1].start()

depth = 0
in_single = False
in_double = False
escaped = False
insert_idx = -1

for i in range(start, len(txt)):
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

dst.write_text(txt[:insert_idx] + "\n" + snippet + "\n" + txt[insert_idx:], encoding="utf-8")
PY

  echo
  echo "=== $(t 'Preview Nginx config' 'Предпросмотр конфигурации Nginx'): $real_ng ==="
  cat "$candidate"
  echo "=========================================="

  if ! ask_yn "$(t 'Apply this Nginx configuration? (ok / not ok)' 'Применить эту конфигурацию Nginx? (ok / не ok)')" "y"; then
    rm -f "$candidate"
    print_manual_nginx_instructions "$ratelimit_snippet" "$snippet"
    warn "$(t 'No changes were made to the Nginx configuration.' 'Изменений в конфигурацию Nginx не было.')"
    return 0
  fi

  local backup_dir="/var/backups/daily_discovery"
  mkdir -p "$backup_dir"
  local ts
  ts="$(date +%Y%m%d_%H%M%S)"
  local backup="$backup_dir/$(basename "$real_ng").${ts}.bak"
  local rl_existed=0
  local rl_backup=""

  if [[ -f "$RATELIMIT_CONF" ]]; then
    rl_existed=1
    rl_backup="$backup_dir/$(basename "$RATELIMIT_CONF").${ts}.bak"
    cp -a "$RATELIMIT_CONF" "$rl_backup"
  fi
  cp -a "$real_ng" "$backup"

  mkdir -p "$(dirname "$RATELIMIT_CONF")"
  printf "%s\n" "$ratelimit_snippet" > "$RATELIMIT_CONF"
  cp -f "$candidate" "$real_ng"
  rm -f "$candidate"

  if nginx -t && systemctl reload nginx; then
    ok "Nginx reloaded (backup: $backup)"
  else
    cp -a "$backup" "$real_ng"
    if [[ "$rl_existed" -eq 1 ]]; then
      cp -a "$rl_backup" "$RATELIMIT_CONF"
    else
      rm -f "$RATELIMIT_CONF"
    fi
    nginx -t >/dev/null 2>&1 && systemctl reload nginx || true
    err "Nginx test/reload failed; all Nginx changes rolled back"
    print_manual_nginx_instructions "$ratelimit_snippet" "$snippet"
    warn "$(t 'No changes were made to the Nginx configuration.' 'Изменений в конфигурацию Nginx не было.')"
  fi
}

deploy_files_and_perms() {
  mkdir -p "$APP_DIR" "$STATE_DIR" "$LOGS_DIR" "$APP_DIR/config/yadal/.cache" "$APP_DIR/config_single/yadal" "$APP_DIR/config_album/yadal"
  enable_install_log
  local f src_f dst_f
  for f in i18n.py daily_discovery.py mb_prefetch.py web_panel.py index.html requirements.txt install.sh .env.example; do
    src_f="$SRC_DIR/$f"
    dst_f="$APP_DIR/$f"
    if [[ -f "$src_f" ]]; then
      if [[ "$(readlink -f "$src_f")" != "$(readlink -f "$dst_f" 2>/dev/null || echo "$dst_f")" ]]; then
        cp -f "$src_f" "$dst_f"
      fi
    fi
  done
  if [[ -f "$APP_DIR/install.sh" ]]; then
    chmod 0755 "$APP_DIR/install.sh"
  fi
  for f in discovery_state.json discovery_blacklist.json mb_cache.json mb_retry_queue.json; do
    if [[ -f "$APP_DIR/$f" && ! -f "$STATE_DIR/$f" ]]; then
      mv -f "$APP_DIR/$f" "$STATE_DIR/$f"
    fi
  done
  touch "$APP_LOG_FILE" "$INSTALL_LOG_FILE"
  chown -R root:root "$APP_DIR"
  chmod 0755 "$APP_DIR"
  chown -R "$SVC_USER:$SVC_GROUP" "$LOGS_DIR" "$STATE_DIR" "$APP_DIR/config" "$APP_DIR/config_single" "$APP_DIR/config_album"
  chmod 0750 "$STATE_DIR"
  chmod 0640 "$APP_LOG_FILE" "$INSTALL_LOG_FILE" 2>/dev/null || true
  check_yadal_sessions || true
  if [[ -f "$APP_DIR/.env" ]]; then
    chown "$SVC_USER:$SVC_GROUP" "$APP_DIR/.env"
    chmod 0600 "$APP_DIR/.env"
  fi
}

setup_venv() {
  python3 -m venv "$APP_DIR/venv"
  if ! "$APP_DIR/venv/bin/pip" install --no-input -r "$APP_DIR/requirements.txt"; then
    "$APP_DIR/venv/bin/pip" install --no-input fastapi==0.115.6 uvicorn==0.34.0 python-multipart==0.0.20
  fi
  chown -R root:root "$APP_DIR/venv"
}

collect_env() {
  local current_svc_user="$SVC_USER"
  local chosen_lang="$UI_LANG"
  load_env_safe "$APP_DIR/.env"
  SVC_USER="$current_svc_user"
  UI_LANG="$chosen_lang"
  if [[ -n "$DETECTED_TIDAL_COUNTRY" ]]; then
    TIDAL_COUNTRY="$DETECTED_TIDAL_COUNTRY"
  fi

  local nd_url lb_user lb_token web_port
  nd_url="$(ask "Navidrome URL" "${NAVIDROME_URL:-http://127.0.0.1:4533}")"
  if [[ -n "${ND_TOKEN:-}" && -n "${ND_SALT:-}" ]] && check_navidrome_token "$nd_url" "${ND_USER:-admin}" "$ND_TOKEN" "$ND_SALT"; then
    if ask_yn "$(t 'Re-authenticate Navidrome Subsonic token anyway?' 'Переавторизовать токен Navidrome Subsonic API заново?')" "n"; then
      prompt_navidrome_token_auth "$nd_url" "${ND_USER:-admin}" || true
    fi
  else
    prompt_navidrome_token_auth "$nd_url" "${ND_USER:-admin}" || true
  fi

  lb_user="$(ask "ListenBrainz user" "${LISTENBRAINZ_USER:-}")"
  while true; do
    lb_token="$(ask_secret "ListenBrainz token" "${LISTENBRAINZ_TOKEN:-}")"
    if check_listenbrainz_token "$lb_token"; then
      break
    fi
    if ! ask_yn "$(t 'Retry ListenBrainz token?' 'Повторить ввод токена ListenBrainz?')" "y"; then
      break
    fi
  done

  web_port="$(ask "Web UI port" "${WEB_PORT:-8765}")"

  local ua_url ua_email mb_ua
  ua_url="$(ask "$(t 'Site URL (recommended by MusicBrainz API User-Agent)' 'Адрес сайта (по рекомендациям MusicBrainz API User-Agent)')" "${SITE_URL:-https://example.com}")"
  ua_email="$(ask "$(t 'Contact email (recommended by MusicBrainz API User-Agent)' 'Контактный email (по рекомендациям MusicBrainz API User-Agent)')" "admin@example.com")"
  SITE_URL_INPUT="$(normalize_dir_path "$ua_url")"
  mb_ua="DailyDiscoveryYadal/1.0 (${SITE_URL_INPUT}; ${ua_email})"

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
    nc_music="$(ask_dir "Nextcloud path for music" "$nc_music")"
    nc_disc="$(ask_dir "Nextcloud path for DailyDiscovery" "$nc_disc")"
    nc_var="$(ask_dir "Nextcloud path for Various" "$nc_var")"
    nc_var_alb="$(ask_dir "Nextcloud path for Various Albums" "$nc_var_alb")"
  fi

  local music_root="${MUSIC_ROOT:-/srv/music}"
  music_root="$(ask_dir "$(t "Music library directory" "Директория с музыкальной библиотекой")" "$music_root")"
  local discovery_dir various_dir various_albums_dir
  discovery_dir="$(ask_dir "$(t "DailyDiscovery directory" "Директория DailyDiscovery")" "${DISCOVERY_DIR:-${music_root}/DailyDiscovery}")"
  various_dir="$(ask_dir "$(t "Various directory" "Директория Various")" "${VARIOUS_DIR:-${music_root}/Various}")"
  various_albums_dir="$(ask_dir "$(t "Various Albums directory" "Директория Various Albums")" "${VARIOUS_ALBUMS_DIR:-${music_root}/Various Albums}")"

  local audio_quality
  audio_quality="$(choose_yadal_quality "${YADAL_QUALITY:-hi-res}")"
  naming_menu "$audio_quality"

  export SVC_USER UI_LANG LANG="$SYS_LOCALE" LC_ALL="$SYS_LOCALE"
  export STATE_DIR="$STATE_DIR"
  export STATE_FILE="$STATE_DIR/discovery_state.json"
  export BLACKLIST_FILE="$STATE_DIR/discovery_blacklist.json"
  export MB_CACHE_FILE="$STATE_DIR/mb_cache.json"
  export RETRY_QUEUE_FILE="$STATE_DIR/mb_retry_queue.json"
  export LOGS_DIR="$LOGS_DIR"
  export LOG_FILE="$APP_LOG_FILE"
  export NAVIDROME_URL="$nd_url"
  export LISTENBRAINZ_USER="$lb_user" LISTENBRAINZ_TOKEN="$lb_token" MB_USER_AGENT="$mb_ua" SITE_URL="$SITE_URL_INPUT"
  export WEB_PORT="$web_port"
  export YADAL_BIN="$YADAL_BIN_SELECTED" YADAL_QUALITY="$audio_quality" TIDAL_COUNTRY="${TIDAL_COUNTRY:-US}"
  export NEXTCLOUD_ENABLED="$nc_enabled" NEXTCLOUD_OCC_CMD="$nc_occ" NEXTCLOUD_USER="$nc_user"
  export NC_PATH_MUSIC="$nc_music" NC_PATH_DISCOVERY="$nc_disc" NC_PATH_VARIOUS="$nc_var" NC_PATH_VARIOUS_ALBUMS="$nc_var_alb"
  export MUSIC_ROOT="$music_root" DISCOVERY_DIR="$discovery_dir"
  export VARIOUS_DIR="$various_dir" VARIOUS_ALBUMS_DIR="$various_albums_dir"
  export RETENTION_DAYS="${RETENTION_DAYS:-30}" MB_RETRY_DELAY_MINUTES="${MB_RETRY_DELAY_MINUTES:-15}" CRON_SLEEP_MAX_SEC="${CRON_SLEEP_MAX_SEC:-129600}"

  write_env_file "$APP_DIR/.env" "1"
  chown "$SVC_USER:$SVC_GROUP" "$APP_DIR/.env"
  chmod 0600 "$APP_DIR/.env"

  configure_nginx_flow "$web_port"
  echo "Summary: .env=$APP_DIR/.env (tokens: ND_TOKEN/ND_SALT, LISTENBRAINZ_TOKEN)"
  echo "Services: discovery-web.service, discovery-mb-prefetch.service, discovery-mb-prefetch.timer"
}

install_logrotate() {
  if [[ ! -d /etc/logrotate.d ]]; then
    warn "$(t '/etc/logrotate.d not found; skipping logrotate config' '/etc/logrotate.d не найден; настройка logrotate пропущена')"
    return 0
  fi
  cat > /etc/logrotate.d/daily-discovery <<EOF
${LOGS_DIR}/*.log {
    monthly
    rotate 12
    compress
    delaycompress
    missingok
    notifempty
    copytruncate
    create 0640 ${SVC_USER} ${SVC_GROUP}
}
EOF
  ok "$(t 'Configured logrotate (monthly, 12 archives)' 'Настроен logrotate (раз в месяц, 12 архивов)')"
}

install_units_and_cron() {
  local music_root="${MUSIC_ROOT:-/srv/music}"
  local web_port="${WEB_PORT:-8765}"
  local log_file="$APP_LOG_FILE"
  local state_lock="${STATE_LOCK:-/tmp/daily_discovery.lock}"
  local py_bin="${APP_DIR}/venv/bin/python"
  if [[ ! -x "$py_bin" ]]; then
    py_bin="/usr/bin/python3"
  fi

  mkdir -p "$LOGS_DIR" "$STATE_DIR"
  touch "$log_file"
  chown -R "$SVC_USER:$SVC_GROUP" "$LOGS_DIR" "$STATE_DIR"
  chmod 0750 "$STATE_DIR"
  chmod 0640 "$log_file"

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
Environment="LOGS_DIR=${LOGS_DIR}"
Environment="LOG_FILE=${log_file}"
Environment="STATE_LOCK=${state_lock}"
ExecStart=${APP_DIR}/venv/bin/uvicorn web_panel:app --host 127.0.0.1 --port ${web_port}
Restart=always
RestartSec=5
NoNewPrivileges=true
ReadWritePaths=${LOGS_DIR} ${STATE_DIR} ${APP_DIR}/config ${APP_DIR}/config_single ${APP_DIR}/config_album ${APP_DIR}/.env /tmp ${music_root}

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
Environment="LOGS_DIR=${LOGS_DIR}"
Environment="LOG_FILE=${log_file}"
Environment="STATE_LOCK=${state_lock}"
ExecStart=${py_bin} -u ${APP_DIR}/mb_prefetch.py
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

  install_logrotate
  systemctl daemon-reload
  systemctl enable --now discovery-web.service discovery-mb-prefetch.timer
  systemctl restart discovery-web.service

  if ! command -v crontab >/dev/null 2>&1; then
    warn "crontab not found; install 'cron' package to enable weekly rotation"
    return 0
  fi

  local cron_line="0 4 * * 2 cd ${APP_DIR} && ${py_bin} ${APP_DIR}/daily_discovery.py --cron >/dev/null 2>> ${log_file}"
  local old_cron rc=0
  set +e
  old_cron="$(crontab -u "$SVC_USER" -l 2>&1)"
  rc=$?
  set -e

  local tmp_cron
  tmp_cron="$(mktemp)"
  if [[ "$rc" -eq 0 ]]; then
    local backup_dir="/var/backups/daily_discovery"
    mkdir -p "$backup_dir"
    printf "%s\n" "$old_cron" > "${backup_dir}/crontab_${SVC_USER}.$(date +%Y%m%d_%H%M%S).bak"
    printf "%s\n" "$old_cron" | grep -vF "${APP_DIR}/daily_discovery.py" > "$tmp_cron" || true
  elif ! printf "%s" "$old_cron" | grep -qi "no crontab"; then
    rm -f "$tmp_cron"
    warn "Failed to read crontab for ${SVC_USER}; skipping cron update: ${old_cron}"
    return 0
  fi

  echo "$cron_line" >> "$tmp_cron"
  crontab -u "$SVC_USER" "$tmp_cron"
  rm -f "$tmp_cron"

  if [[ "$USER_CHANGED" -eq 1 && -n "$PREV_SVC_USER" && "$PREV_SVC_USER" != "$SVC_USER" ]]; then
    remove_project_cron_for_user "$PREV_SVC_USER" || true
  fi
}

print_final_summary() {
  load_env_safe "$APP_DIR/.env"
  local base_url="${SITE_URL:-$SITE_URL_INPUT}"
  base_url="$(normalize_dir_path "$base_url")"
  WEB_UI_URL="${base_url}/run/updatedailydiscovery/"

  log "$(t 'Installation summary' 'Итоговая сводка установки')"
  echo "1. $(t 'Created systemd services:' 'Созданные службы systemd:')"
  echo "   - discovery-web.service"
  echo "   - discovery-mb-prefetch.service"
  echo "   - discovery-mb-prefetch.timer"
  echo "2. $(t 'Web UI URL & Authentication:' 'Ссылка на веб-морду и авторизация:')"
  echo "   - ${WEB_UI_URL}"
  echo "   - $(t 'Web UI authentication uses your active Navidrome administrator session (Admin SSO).' 'Авторизация в веб-панели выполняется через сессию администратора Navidrome (Admin SSO).')"
  echo "3. $(t 'Management commands:' 'Команды управления (install.sh):')"
  echo "   - sudo ${APP_DIR}/install.sh --check"
  echo "   - sudo ${APP_DIR}/install.sh --dry-run"
  echo "   - sudo ${APP_DIR}/install.sh --update"
  echo "   - sudo ${APP_DIR}/install.sh --reconfigure"
  echo "   - sudo ${APP_DIR}/install.sh --reniew-session"
  echo "   - sudo ${APP_DIR}/install.sh --lang en|ru"
  echo "   - sudo ${APP_DIR}/install.sh --remove"
  echo "4. $(t 'Install log:' 'Лог установки:')"
  echo "   - ${INSTALL_LOG_FILE}"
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

detect_distro

if [[ "$MODE" == "lang" ]]; then
  case "$UI_LANG_ARG" in
    en|ru) ;;
    *) err "Use en or ru"; exit 1 ;;
  esac
  detect_previous_service_user
  SVC_USER="${PREV_SVC_USER:-navidrome}"
  SVC_GROUP="$(id -gn "$SVC_USER" 2>/dev/null || echo "$SVC_USER")"
  load_env_safe "$APP_DIR/.env"
  UI_LANG="$UI_LANG_ARG"
  ensure_system_locale "$UI_LANG"
  export UI_LANG LANG="$SYS_LOCALE" LC_ALL="$SYS_LOCALE"
  if [[ -f "$APP_DIR/.env" ]]; then
    write_env_file "$APP_DIR/.env" "1"
    chown "$SVC_USER:$SVC_GROUP" "$APP_DIR/.env"
    chmod 0600 "$APP_DIR/.env"
  fi
  if ! systemctl restart discovery-web.service; then
    err "Failed to restart discovery-web.service"
    exit 1
  fi
  ok "Language set to ${UI_LANG}"
  exit 0
fi

choose_language
maybe_wrap_in_screen

if [[ "$MODE" == "renew_session" ]]; then
  detect_previous_service_user
  SVC_USER="${PREV_SVC_USER:-navidrome}"
  SVC_GROUP="$(id -gn "$SVC_USER" 2>/dev/null || echo "$SVC_USER")"
  load_env_safe "$APP_DIR/.env"
  YADAL_BIN_SELECTED="${YADAL_BIN:-/usr/local/bin/yadal}"
  enable_install_log
  run_renew_session_menu
  if detect_tidal_country_from_session && [[ -f "$APP_DIR/.env" ]]; then
    write_env_file "$APP_DIR/.env" "1"
    chown "$SVC_USER:$SVC_GROUP" "$APP_DIR/.env"
    chmod 0600 "$APP_DIR/.env"
  fi
  hold_screen_before_exit
  exit 0
fi

if [[ "$MODE" == "install" ]]; then
  choose_service_user
  if [[ "$PKG_MGR" == "apt" ]]; then
    apt-get update -qq
    DEBIAN_FRONTEND=noninteractive apt-get install -y python3 python3-venv curl cron logrotate sudo ca-certificates locales
  fi
  ensure_system_locale "$UI_LANG"
  deploy_files_and_perms
  setup_venv
  acquire_yadal_binary
  run_yadal_pkce_auth
  collect_env
  install_units_and_cron
  cleanup_yadal_build_env
  print_final_summary
  echo
  warn "$(t 'Note: --dry-run will create/update local Navidrome playlists without downloading tracks from TIDAL.' 'Примечание: запуск --dry-run создаст/обновит локальные плейлисты в Navidrome (без скачивания треков из TIDAL).')"
  if ask_yn "$(t 'Run --dry-run check now?' 'Запустить проверку --dry-run прямо сейчас?')" "y"; then
    run_as_svc "$APP_DIR/venv/bin/python" "$APP_DIR/daily_discovery.py" --dry-run || true
    echo "Repeat later: sudo -u $SVC_USER $APP_DIR/venv/bin/python $APP_DIR/daily_discovery.py --dry-run"
  fi
elif [[ "$MODE" == "update" ]]; then
  if [[ "$BOOTSTRAPPED_FROM_GIT" -eq 0 ]]; then
    fetch_github_update_src
    if [[ -f "$SRC_DIR/install.sh" ]]; then
      chmod 0755 "$SRC_DIR/install.sh"
      exec env UI_LANG="$UI_LANG" "$SRC_DIR/install.sh" --update --bootstrapped-from-git
    fi
  fi
  detect_previous_service_user
  SVC_USER="${PREV_SVC_USER:-navidrome}"
  SVC_GROUP="$(id -gn "$SVC_USER")"
  export SVC_USER
  ensure_system_locale "$UI_LANG"
  deploy_files_and_perms
  sync_env_from_example
  SVC_USER="${PREV_SVC_USER:-$SVC_USER}"
  SVC_GROUP="$(id -gn "$SVC_USER")"
  export SVC_USER
  setup_venv
  install_units_and_cron
  print_final_summary
elif [[ "$MODE" == "reconfigure" ]]; then
  choose_service_user
  ensure_system_locale "$UI_LANG"
  run_yadal_pkce_auth
  collect_env
  deploy_files_and_perms
  install_units_and_cron
  print_final_summary
fi
ok "Done."
hold_screen_before_exit