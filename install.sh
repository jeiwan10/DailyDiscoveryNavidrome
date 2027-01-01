#!/usr/bin/env bash
set -Eeuo pipefail

SELF_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SELF_ABS="${SELF_DIR}/$(basename "${BASH_SOURCE[0]}")"
SRC_DIR="$SELF_DIR"
cd /

APP_DIR="/opt/daily_discovery"
STATE_DIR="$APP_DIR/state"
LOGS_DIR="$APP_DIR/logs"
BACKUP_ROOT="/var/backups/daily_discovery"
BACKUP_SNAPSHOTS_DIR="$BACKUP_ROOT/snapshots"
BACKUP_KEYS_DIR="$BACKUP_ROOT/keys"
INSTALL_LOG_FILE="/var/log/daily_discovery_install.log"
BACKUP_ENC_PASS=""
ALLOW_PLAINTEXT_BACKUP=0
ACTIVE_BACKUP_STAGE_DIR=""
ACTIVE_BACKUP_OUT_FILE=""
ACTIVE_RESTORE_TMP=""
MAINT_LOCK_FILE="/var/lock/daily_discovery_maint.lock"
MAINT_LOCK_FD=""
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
LANG_PRE_SELECTED=0
SYS_LOCALE="C.UTF-8"
SCREEN_WRAP_DONE=0
BOOTSTRAPPED_FROM_GIT=0
REPO_URL="https://github.com/jeiwan10/DailyDiscoveryNavidrome"
YAMDL_NATIVE_REPO_URL="https://github.com/jeiwan10/DailyDiscoveryNavidrome-yamdl-native"
YADAL_PINNED_REV="683d16b6bd88c45bc3493411ee384a6fc9ea8b72"
YADAL_BIN_SELECTED="$APP_DIR/plugins/yadal/yadal"
YADAL_INSTALL_SOURCE="repo_jeiwan10"
YAMDL_BIN_SELECTED="$APP_DIR/plugins/yamdl/yamdl"
GAMDL_ENABLED_VAL="0"
YADAL_BUILT_BY_SCRIPT=0
INSTALLED_RUSTUP=0
INSTALLED_BUILD_PKGS=()
ORIG_ARGS=("$@")
SITE_URL_INPUT="https://example.com"
WEB_UI_URL=""
INSTALL_LOG_ACTIVE=0
TMP_FETCH_DIR=""
DETECTED_TIDAL_COUNTRY=""
LAST_SNAPSHOT_DIR=""
DOWNLOADERS_ONLY=0
ACTIVATE_NAVIDROME=0
PROVIDERS_DISCLAIMER_ACCEPTED=0

LANG_FLAG_VAL=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --check)                 MODE="check"; shift ;;
    --dry-run)               MODE="dry_run"; shift ;;
    --update)                MODE="update"; shift ;;
    --localupdate)           MODE="localupdate"; shift ;;
    --restore)               MODE="restore"; shift ;;
    --reconfigure)           MODE="reconfigure"; shift ;;
    --downloaders-only)      DOWNLOADERS_ONLY=1; shift ;;
    --activate-navidrome)    ACTIVATE_NAVIDROME=1; shift ;;
    --reset-admin-password)  MODE="reset_admin_password"; shift ;;
    --allow-plaintext-backup) ALLOW_PLAINTEXT_BACKUP=1; shift ;;
    --reniew-session|--renew-session) MODE="renew_session"; shift ;;
    --remove)                MODE="remove"; shift ;;
    --lang)
      [[ $# -ge 2 ]] || { echo "Usage: $0 ... --lang <en|ru>"; exit 1; }
      LANG_FLAG_VAL="$2"; UI_LANG_ARG="$2"
      if [[ "$2" == "en" || "$2" == "ru" ]]; then
        UI_LANG="$2"; LANG_PRE_SELECTED=1
      fi
      shift 2 ;;
    --ui-lang)
      [[ $# -ge 2 ]] || { echo "Usage: $0 ... --ui-lang <en|ru>"; exit 1; }
      UI_LANG="${2:-en}"; LANG_PRE_SELECTED=1; shift 2 ;;
    --screen-wrapped)        SCREEN_WRAP_DONE=1; shift ;;
    --bootstrapped-from-git) BOOTSTRAPPED_FROM_GIT=1; shift ;;
    *) echo "Usage: $0 [--check | --dry-run | --update | --localupdate | --restore | --reconfigure | --downloaders-only | --activate-navidrome | --reset-admin-password | --renew-session | --remove | --lang <en|ru>]"; exit 1 ;;
  esac
done
if [[ -n "$LANG_FLAG_VAL" && "$MODE" == "install" && "$DOWNLOADERS_ONLY" -eq 0 && "$ACTIVATE_NAVIDROME" -eq 0 && ( -f "$APP_DIR/.env" || -f "$APP_DIR/web_panel.py" ) ]]; then
  MODE="lang"
fi

log()  { printf "\n\033[1;34m==>\033[0m %s\n" "$*" >&2; }
ok()   { printf "\033[1;32m[OK]\033[0m %s\n" "$*" >&2; }
warn() { printf "\033[1;33m[WARN]\033[0m %s\n" "$*" >&2; }
err()  { printf "\033[1;31m[ERR]\033[0m %s\n" "$*" >&2; }

t() {
  local en="$1" ru="$2"
  if [[ "$UI_LANG" == "ru" ]]; then printf "%s" "$ru"; else printf "%s" "$en"; fi
}

explain() { printf "\033[0;36m[?]\033[0m %s\n" "$(t "$1" "$2")" >&2; }
security_warn() { printf "\033[1;33m[SECURITY]\033[0m %s\n" "$(t "$1" "$2")" >&2; }

release_maint_lock() {
  if [[ -n "${MAINT_LOCK_FD:-}" ]]; then
    if [[ "$MAINT_LOCK_FD" =~ ^[0-9]+$ ]]; then
      flock -u "$MAINT_LOCK_FD" 2>/dev/null || true
      eval "exec ${MAINT_LOCK_FD}>&-" 2>/dev/null || true
    fi
    MAINT_LOCK_FD=""
  fi
}

cleanup_tmp() {
  BACKUP_ENC_PASS=""
  unset BACKUP_ENC_PASS || true
  if [[ -n "${ACTIVE_BACKUP_STAGE_DIR:-}" && -d "$ACTIVE_BACKUP_STAGE_DIR" ]]; then
    rm -rf "$ACTIVE_BACKUP_STAGE_DIR" || true
  fi
  if [[ -n "${ACTIVE_BACKUP_OUT_FILE:-}" && -f "$ACTIVE_BACKUP_OUT_FILE" ]]; then
    rm -f "$ACTIVE_BACKUP_OUT_FILE" || true
  fi
  if [[ -n "${ACTIVE_RESTORE_TMP:-}" && -d "$ACTIVE_RESTORE_TMP" ]]; then
    rm -rf "$ACTIVE_RESTORE_TMP" || true
  fi
  release_maint_lock
  if [[ -n "$TMP_FETCH_DIR" && -d "$TMP_FETCH_DIR" ]]; then rm -rf "$TMP_FETCH_DIR" || true; fi
  if [[ -n "${PARENT_TMP_FETCH_DIR:-}" && -d "${PARENT_TMP_FETCH_DIR}" ]]; then rm -rf "${PARENT_TMP_FETCH_DIR}" || true; fi
}
trap cleanup_tmp EXIT
trap 'cleanup_tmp; exit 130' INT TERM

acquire_maint_lock() {
  if [[ -n "${MAINT_LOCK_FD:-}" ]]; then
    return 0
  fi
  local lock_p="${DD_MAINT_LOCK:-$MAINT_LOCK_FILE}"
  mkdir -p "$(dirname "$lock_p")"
  touch "$lock_p"
  if [[ -n "${SVC_GROUP:-}" ]] && getent group "$SVC_GROUP" >/dev/null 2>&1; then
    chown root:"$SVC_GROUP" "$lock_p" 2>/dev/null || true
    chmod 0640 "$lock_p" 2>/dev/null || chmod 0644 "$lock_p" 2>/dev/null || true
  else
    chmod 0644 "$lock_p" 2>/dev/null || true
  fi
  exec {MAINT_LOCK_FD}>"$lock_p"
  if ! flock -w 30 -x "$MAINT_LOCK_FD"; then
    release_maint_lock
    err "$(t "Failed to acquire maintenance lock ($lock_p)" "Не удалось захватить блокировку обслуживания ($lock_p)")"
    return 1
  fi
  return 0
}

run_as_svc() {
  if command -v sudo >/dev/null 2>&1; then sudo -u "$SVC_USER" "$@"
  elif command -v runuser >/dev/null 2>&1; then runuser -u "$SVC_USER" -- "$@"
  else su -s /bin/sh "$SVC_USER" -c "$(printf '%q ' "$@")"; fi
}

enable_install_log() {
  [[ "$INSTALL_LOG_ACTIVE" -eq 1 ]] && return 0
  local log_dir
  log_dir="$(dirname "$INSTALL_LOG_FILE")"
  mkdir -p "$log_dir"
  if [[ -L "$INSTALL_LOG_FILE" ]]; then
    err "Refusing to use symlinked install log: $INSTALL_LOG_FILE"
    return 1
  fi
  ( umask 077; touch "$INSTALL_LOG_FILE" )
  chown root:root "$INSTALL_LOG_FILE" 2>/dev/null || true
  chmod 0600 "$INSTALL_LOG_FILE" 2>/dev/null || true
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
  while [[ "$s" != "/" && "$s" == */ ]]; do s="${s%/}"; done
  printf "%s" "$s"
}

normalize_dir_path() { normalize_file_path "$1"; }

read_tty() {
  local prompt="$1" silent="${2:-0}" out=""
  if [[ -r /dev/tty ]]; then
    if [[ "$silent" -eq 1 ]]; then read -r -s -p "$prompt" out < /dev/tty || true; echo >&2
    else read -r -p "$prompt" out < /dev/tty || true; fi
  else
    if [[ "$silent" -eq 1 ]]; then read -r -s -p "$prompt" out || true; echo >&2
    else read -r -p "$prompt" out || true; fi
  fi
  printf "%s" "$out"
}

ask() {
  local prompt="$1" default="${2:-}" var
  if [[ -n "$default" ]]; then
    var="$(read_tty "$prompt [$default]: " 0)"; printf "%s\n" "${var:-$default}"
  else
    var="$(read_tty "$prompt: " 0)"; printf "%s\n" "$var"
  fi
}

ask_file() {
  local prompt="$1" default="${2:-}" var=""
  if [[ -r /dev/tty && -w /dev/tty ]]; then
    if [[ -n "$default" ]]; then IFS= read -e -r -i "$default" -p "$prompt (TAB): " var < /dev/tty > /dev/tty 2>&1 || true
    else IFS= read -e -r -p "$prompt (TAB): " var < /dev/tty > /dev/tty 2>&1 || true; fi
    normalize_file_path "${var:-$default}"; printf "\n"
  else
    normalize_file_path "$(ask "$prompt" "$default")"; printf "\n"
  fi
}

ask_dir() { ask_file "$1" "$2"; }

ask_secret() {
  local prompt="$1" default="${2:-}" var
  if [[ -n "$default" ]]; then
    var="$(read_tty "$prompt [Enter = keep]: " 1)"; printf "%s\n" "${var:-$default}"
  else
    var="$(read_tty "$prompt: " 1)"; printf "%s\n" "$var"
  fi
}

ask_yn() {
  local prompt="$1" default="${2:-y}" ans="" hint="[Y/n]"
  [[ "$default" == "n" ]] && hint="[y/N]"
  while true; do
    ans="$(read_tty "$prompt $hint: " 0)"
    ans="${ans//$'
'/}"
    ans="$(trim_spaces "$ans")"
    [[ -z "$ans" ]] && ans="$default"
    case "${ans,,}" in
      y|yes|д|да|у) return 0 ;;
      n|no|н|нет)   return 1 ;;
      *) warn "$(t "Please enter y (yes) or n (no)." "Пожалуйста, введите y (да) или n (нет).")" ;;
    esac
  done
}

_is_allowed_env_key() {
  case "$1" in
    SVC_USER|LANG|LC_ALL|APP_MODE|WEB_SESSION_TTL_HOURS|LOCAL_SESSION_TTL_HOURS|LOCAL_SCRYPT_N|UI_LANG|DD_REQUIRE_SHM|DD_MASTER_KEY_FILE|\
    STATE_DIR|STATE_FILE|BLACKLIST_FILE|MB_CACHE_FILE|RETRY_QUEUE_FILE|LOGS_DIR|LOG_FILE|DB_FILE|STATE_LOCK|MB_PREFETCH_LOCK|DD_MAINT_LOCK|\
    AUTH_CACHE_TTL_SEC|AWAITING_CONFIRM_TTL_HOURS|MAX_AWAITING_CONFIRM_PER_USER|\
    NAVIDROME_URL|NAVIDROME_PUBLIC_URL|NAVIDROME_DB_PATH|\
    ND_USER|ND_TOKEN|ND_SALT|NOW_PLAYING_MAX_MINUTES|SCAN_WAIT_SEC|SSO_AUTO_ALLOW|\
    DEFAULT_USER_QUOTA_GB|LISTENBRAINZ_USER|LISTENBRAINZ_TOKEN|LISTENBRAINZ_LIMIT|\
    SITE_URL|MB_USER_AGENT|MB_CACHE_ONLY|MB_PREFETCH_INTERVAL_HOURS|MB_PREFETCH_BATCH_SIZE|\
    MB_PREFETCH_SLEEP_SEC|MB_RETRY_DELAY_MINUTES|WEB_PORT|YADAL_TMP_DIR|\
    MAX_QUEUE_TOTAL|MAX_QUEUE_PER_USER|JOBS_RETENTION_HOURS|JOBS_MAX_HISTORY|\
    YADAL_BIN|YADAL_INSTALL_SOURCE|YADAL_RELEASE_TAG|YADAL_QUALITY|TIDAL_COUNTRY|\
    TIDAL_TOKEN|TIDAL_SESSION_FILES|YADAL_CONFIG_DIR|YADAL_SINGLE_CONFIG_HOME|YADAL_ALBUM_CONFIG_HOME|YADAL_TIMEOUT_SEC|YADAL_URL_TIMEOUT_SEC|\
    YADAL_DELAY_MIN_SEC|YADAL_DELAY_MAX_SEC|YADAL_BATCH_SIZE|YADAL_BATCH_PAUSE_MIN_SEC|\
    YADAL_BATCH_PAUSE_MAX_SEC|YAMDL_BIN|YAMDL_RELEASE_TAG|YAMDL_FORMAT|YAMDL_PROXY|YAMDL_ALLOW_PRIVATE_PROXY|\
    YAMDL_BACKEND|YAMDL_NATIVE_PLUGIN|YAMDL_TRACK_TIMEOUT_SEC|YAMDL_URL_TIMEOUT_SEC|\
    YAMDL_DELAY_MIN_SEC|YAMDL_DELAY_MAX_SEC|YAMDL_BATCH_SIZE|YAMDL_BATCH_PAUSE_MIN_SEC|\
    YAMDL_BATCH_PAUSE_MAX_SEC|GAMDL_BIN|GAMDL_ENABLED|GAMDL_STOREFRONT|GAMDL_CODEC_PRIORITY|\
    GAMDL_DRM_FALLBACK|GAMDL_PLAYREADY_DEVICE|GAMDL_CONCURRENT_DOWNLOADS|GAMDL_URL_TIMEOUT_SEC|GAMDL_MAX_AUTH_STATE_KB|\
    GAMDL_DELAY_MIN_SEC|GAMDL_DELAY_MAX_SEC|ZIP_PART_MAX_MB|ZIP_MAX_MB|ZIP_MAX_JOB_MB|ZIP_MAX_FILES_PER_JOB|ZIP_TOTAL_BUDGET_MB|ZIP_MIN_FREE_MB|ZIP_ALLOW_QUERY_TICKET|\
    YTDLP_BIN|YTDLP_MAX_VIDEO_MB|YTDLP_MAX_AUDIO_MB|YTDLP_MAX_PLAYLIST_ITEMS|YTDLP_TIMEOUT_SEC|YTDLP_URL_TIMEOUT_SEC|\
    DEEZER_RIP_BIN|DEEZER_TIMEOUT_SEC|DEEZER_URL_TIMEOUT_SEC|QOBUZ_TIMEOUT_SEC|QOBUZ_URL_TIMEOUT_SEC|\
    PROVIDER_PRIORITY|APPLE_ISRC_CACHE_TTL_DAYS|MAX_DOWNLOADS_PER_RUN|YADAL_MAX_FAILURES|MAX_RUN_MINUTES|\
    DRY_RUN_DOWNLOAD|TOTAL_TRACKS|MAX_PER_ARTIST|RETENTION_DAYS|CRON_SLEEP_MAX_SEC|\
    MUSIC_ROOT|DISCOVERY_DIR|VARIOUS_DIR|VARIOUS_ALBUMS_DIR|\
    NEXTCLOUD_ENABLED|NEXTCLOUD_URL|NEXTCLOUD_PUBLIC_URL|NEXTCLOUD_OCC_CMD|NEXTCLOUD_USER|\
    NC_PATH_MUSIC|NC_PATH_DISCOVERY|NC_PATH_VARIOUS|NC_PATH_VARIOUS_ALBUMS|\
    LOG_FORMAT|DEDUP_CROSS_USER|DEDUP_CROSS_USER_MODE|SUBSONIC_ALLOW_EMPTY_OWNER|\
    ALLOW_SYSTEM_STARTSCAN|APP_VERSION|LOG_LEVEL|DD_CLEAR_SITE_DATA|ENABLE_OPENAPI_DOCS|MANAGED_ALLOW_LEGACY_UNVERIFIED|BLACKLIST_TTL_DAYS|REVOKED_TOKEN_MAX_DAYS|REVOKED_VERIFIED_TOKEN_MAX_DAYS)
      return 0 ;;
    *)
      return 1 ;;
  esac
}

load_env_safe() {
  local target="$1"
  [[ -f "$target" && ! -L "$target" ]] || return 0
  while IFS= read -r line || [[ -n "$line" ]]; do
    line="${line#"${line%%[![:space:]]*}"}"
    [[ -z "$line" || "${line:0:1}" == "#" || "$line" != *=* ]] && continue
    local k="${line%%=*}" v="${line#*=}"
    k="${k%"${k##*[![:space:]]}"}"
    [[ ! "$k" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] && continue
    _is_allowed_env_key "$k" || continue
    if [[ ${#v} -ge 2 && "${v:0:1}" == '"' && "${v: -1}" == '"' ]]; then
      v="${v:1:${#v}-2}"
      v="${v//\\\\/$'\x1f'}"; v="${v//\\n/$'\n'}"; v="${v//\\r/$'\r'}"; v="${v//\\t/$'\t'}"; v="${v//\\\"/\"}"; v="${v//\\\$/\$}"; v="${v//\\\`/\`}"; v="${v//$'\x1f'/\\}"
    elif [[ ${#v} -ge 2 && "${v:0:1}" == "'" && "${v: -1}" == "'" ]]; then
      v="${v:1:${#v}-2}"
    fi
    printf -v "$k" '%s' "$v"
    export "$k"
  done < "$target"
}

write_env_file() {
  local target="$1" drop_nd_pass="${2:-1}" example_path="" p
  for p in "$SRC_DIR/.env.example" "$APP_DIR/.env.example"; do [[ -f "$p" ]] && example_path="$p" && break; done
  python3 - "$target" "$example_path" "$drop_nd_pass" <<'PY'
import os, re, sys, tempfile
from pathlib import Path

target = Path(sys.argv[1])
example = Path(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2] else None
drop_nd_pass = (sys.argv[3] == "1") if len(sys.argv) > 3 else True
obsolete_keys = {"WEB_USER", "WEB_PASS"}
if drop_nd_pass:
    obsolete_keys.add("ND_PASS")

def unquote_env(val: str) -> str:
    val = val.strip()
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
        q = val[0]
        inner = val[1:-1]
        if q == '"':
            buf = []
            i = 0
            mp = {'"': '"', "\\": "\\", "$": "$", "`": "`", "n": "\n", "r": "\r", "t": "\t"}
            while i < len(inner):
                ch = inner[i]
                if ch == "\\" and i + 1 < len(inner) and inner[i + 1] in mp:
                    buf.append(mp[inner[i + 1]])
                    i += 2
                    continue
                buf.append(ch)
                i += 1
            return "".join(buf)
        return inner
    return val

existing_vals: dict[str, str] = {}
if target.exists():
    for raw in target.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = unquote_env(v)
        if k not in obsolete_keys:
            existing_vals[k] = v

def esc_double(val: str) -> str:
    return val.replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$").replace("`", "\\`").replace("\r", "\\r").replace("\n", "\\n")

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
        k, default_raw = m.group(1), unquote_env(m.group(2))
        if k in obsolete_keys:
            continue
        lines.append(f'{k}="{esc_double(resolve_value(k, default_raw))}"')
        seen_keys.add(k)

for k, v in existing_vals.items():
    if k not in seen_keys and k not in obsolete_keys and re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", k):
        lines.append(f'{k}="{esc_double(v)}"')

target.parent.mkdir(parents=True, exist_ok=True)
payload = ("\n".join(lines).rstrip() + "\n").encode("utf-8")
fd, tmp_name = tempfile.mkstemp(prefix=".env.tmp.", dir=str(target.parent))
tmp_p = Path(tmp_name)
try:
    with os.fdopen(fd, "wb") as fh:
        fh.write(payload)
        fh.flush()
        os.fsync(fh.fileno())
    os.chmod(tmp_p, 0o600)
    os.replace(tmp_p, target)
except BaseException:
    tmp_p.unlink(missing_ok=True)
    raise
PY
}

apply_app_permissions() {
  mkdir -p "$STATE_DIR/users" "$LOGS_DIR" "$APP_DIR/plugins/yamdl-native" "$APP_DIR/plugins/yadal" "$APP_DIR/plugins/yamdl" "$APP_DIR/plugins/ytdlp/trigger" "$APP_DIR/plugins/streamrip" "$APP_DIR/config/yadal/.cache" "$APP_DIR/config_single/yadal" "$APP_DIR/config_album/yadal"
  touch "$APP_LOG_FILE" "$INSTALL_LOG_FILE"

  # Least-privilege permissions: root:<SVC_GROUP> owns code & static assets (0750 dirs / 0640 files)
  chown -R root:"$SVC_GROUP" "$APP_DIR"
  find "$APP_DIR" -maxdepth 4 \( -path "$APP_DIR/venv" -o -path "$APP_DIR/plugins/streamrip/venv" \) -prune -o -type d -exec chmod 0750 {} + 2>/dev/null || true
  find "$APP_DIR" -maxdepth 4 \( -path "$APP_DIR/venv" -o -path "$APP_DIR/plugins/streamrip/venv" \) -prune -o -type f -exec chmod 0640 {} + 2>/dev/null || true

  for py_entry in daily_discovery.py mb_prefetch.py web_panel.py; do
    [[ -f "$APP_DIR/$py_entry" ]] && chmod 0750 "$APP_DIR/$py_entry"
  done
  for pbin in "$APP_DIR/plugins/yadal/yadal" "$APP_DIR/plugins/yamdl/yamdl" "$APP_DIR/plugins/ytdlp/yt-dlp"; do
    if [[ -f "$pbin" ]]; then
      chown root:"$SVC_GROUP" "$pbin"
      chmod 0750 "$pbin"
    fi
  done
  if [[ -f "$APP_DIR/plugins/ytdlp/update_ytdlp.sh" ]]; then
    chown root:root "$APP_DIR/plugins/ytdlp/update_ytdlp.sh"
    chmod 0700 "$APP_DIR/plugins/ytdlp/update_ytdlp.sh"
  fi
  if [[ -f "$APP_DIR/plugins/ytdlp/ytdlp.gpg" ]]; then
    chown root:root "$APP_DIR/plugins/ytdlp/ytdlp.gpg"
    chmod 0644 "$APP_DIR/plugins/ytdlp/ytdlp.gpg"
  fi
  if [[ -d "$APP_DIR/plugins/ytdlp/trigger" ]]; then
    chown "$SVC_USER:$SVC_GROUP" "$APP_DIR/plugins/ytdlp/trigger"
    chmod 0750 "$APP_DIR/plugins/ytdlp/trigger"
  fi
  if [[ -d "$APP_DIR/plugins/streamrip/venv" ]]; then
    chown -R root:"$SVC_GROUP" "$APP_DIR/plugins/streamrip/venv"
    chmod -R u+rwX,g+rX,g-w,o-rwx "$APP_DIR/plugins/streamrip/venv"
    [[ -d "$APP_DIR/plugins/streamrip/venv/bin" ]] && find "$APP_DIR/plugins/streamrip/venv/bin" -maxdepth 1 -type f -exec chmod 0750 {} + 2>/dev/null || true
  fi
  if [[ -f "$APP_DIR/install.sh" ]]; then
    chown root:root "$APP_DIR/install.sh"
    chmod 0700 "$APP_DIR/install.sh"
  fi
  if [[ -d "$APP_DIR/venv" ]]; then
    chown -R root:"$SVC_GROUP" "$APP_DIR/venv"
    chmod -R u+rwX,g+rX,g-w,o-rwx "$APP_DIR/venv"
    [[ -d "$APP_DIR/venv/bin" ]] && find "$APP_DIR/venv/bin" -maxdepth 1 -type f -exec chmod 0750 {} + 2>/dev/null || true
  fi

  chown -R "$SVC_USER:$SVC_GROUP" "$LOGS_DIR" "$STATE_DIR" "$APP_DIR/config" "$APP_DIR/config_single" "$APP_DIR/config_album"
  find "$STATE_DIR" -type d -exec chmod 0750 {} + 2>/dev/null || true
  find "$STATE_DIR" -type f -exec chmod 0600 {} + 2>/dev/null || true
  chmod 0750 "$LOGS_DIR"
  chmod 0640 "$APP_LOG_FILE" "$INSTALL_LOG_FILE" 2>/dev/null || true
  if [[ -f "$APP_DIR/.env" ]]; then
    chown "$SVC_USER:$SVC_GROUP" "$APP_DIR/.env"
    chmod 0600 "$APP_DIR/.env"
  fi
  if [[ -f "$STATE_DIR/.master.key" ]]; then
    chown "$SVC_USER:$SVC_GROUP" "$STATE_DIR/.master.key"
    chmod 0600 "$STATE_DIR/.master.key"
  fi
}
# --- Maintenance Lock + Encrypted Full Backup (SQLite Backup API + .master.key) & Restore ---
wait_for_active_jobs_lock() {
  local lock_file="$1" timeout_sec="${2:-60}"
  [[ -e "$lock_file" ]] || return 0
  if [[ -L "$lock_file" ]]; then
    warn "$(t "Ignoring symlinked lock file: $lock_file" "Пропуск симлинка lock-файла: $lock_file")"
    return 0
  fi
  [[ -f "$lock_file" ]] || return 0
  if ! python3 - "$lock_file" "$timeout_sec" <<'PY_WAIT_LOCK'
import errno, fcntl, os, sys, time
p = sys.argv[1]
timeout = max(0.0, float(sys.argv[2]))
flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
try:
    fd = os.open(p, flags)
except FileNotFoundError:
    sys.exit(0)
except OSError as exc:
    if exc.errno == errno.ELOOP:
        sys.exit(0)
    print(f"Cannot open lock file {p}: {exc}", file=sys.stderr)
    sys.exit(1)

start_t = time.monotonic()
deadline = start_t + timeout
is_tty = sys.stderr.isatty()
last_print = -1
name = os.path.basename(p)
try:
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(fd, fcntl.LOCK_UN)
            if is_tty and last_print >= 0:
                sys.stderr.write("\r" + (" " * 72) + "\r")
                sys.stderr.flush()
            sys.exit(0)
        except BlockingIOError:
            now = time.monotonic()
            if now >= deadline:
                if is_tty and last_print >= 0:
                    sys.stderr.write("\n")
                    sys.stderr.flush()
                sys.exit(2)
            elapsed = int(now - start_t)
            if is_tty and elapsed != last_print:
                sys.stderr.write(f"\r[WAIT] Waiting for active lock ({name})... {elapsed}s/{int(timeout)}s")
                sys.stderr.flush()
                last_print = elapsed
            elif not is_tty and elapsed > 0 and elapsed % 5 == 0 and elapsed != last_print:
                sys.stderr.write(f"[WAIT] Waiting for active lock ({name})... {elapsed}s/{int(timeout)}s\n")
                sys.stderr.flush()
                last_print = elapsed
            time.sleep(0.5)
finally:
    os.close(fd)
PY_WAIT_LOCK
  then
    err "$(t "Active job is holding lock ($lock_file) for >${timeout_sec}s; aborting maintenance to protect data." "Активная задача удерживает lock ($lock_file) >${timeout_sec}с; обслуживание отменено для защиты данных.")"
    return 1
  fi
  return 0
}

prompt_backup_encryption_passphrase() {
  BACKUP_ENC_PASS=""
  if [[ -n "${BACKUP_ENC_PASS_FILE:-}" && -r "${BACKUP_ENC_PASS_FILE}" ]]; then
    local pmode
    pmode="$(stat -c '%a' "$BACKUP_ENC_PASS_FILE" 2>/dev/null || echo "")"
    if [[ -n "$pmode" && "$pmode" != "600" && "$pmode" != "400" ]]; then
      err "$(t "BACKUP_ENC_PASS_FILE ($BACKUP_ENC_PASS_FILE) has unsafe permissions ($pmode); require 0600 or 0400." "Файл BACKUP_ENC_PASS_FILE ($BACKUP_ENC_PASS_FILE) имеет небезопасные права ($pmode); требуются 0600 или 0400.")"
      return 1
    fi
    BACKUP_ENC_PASS="$(tr -d '\r\n' < "$BACKUP_ENC_PASS_FILE")"
    [[ ${#BACKUP_ENC_PASS} -ge 8 ]] || { err "BACKUP_ENC_PASS_FILE password must be >= 8 chars"; return 1; }
    return 0
  fi
  local has_tty=0
  if { exec 9<>/dev/tty; } 2>/dev/null; then
    has_tty=1
    exec 9>&- 9<&-
  fi
  if [[ "$has_tty" -eq 0 ]]; then
    if [[ "$ALLOW_PLAINTEXT_BACKUP" -eq 1 ]]; then
      security_warn "No controlling TTY; proceeding with UNENCRYPTED backup because --allow-plaintext-backup was passed!" \
                    "Нет controlling TTY; создаётся НЕЗАШИФРОВАННЫЙ бэкап, так как указан --allow-plaintext-backup!"
      return 0
    fi
    err "$(t "No controlling TTY for backup encryption passphrase. Re-run interactively or pass --allow-plaintext-backup / BACKUP_ENC_PASS_FILE." "Нет интерактивного терминала (TTY) для ввода пароля шифрования бэкапа. Запустите интерактивно или передайте --allow-plaintext-backup / BACKUP_ENC_PASS_FILE.")"
    return 1
  fi
  echo
  if ask_yn "$(t "Encrypt full backup archive (includes .env & .master.key) with a password?" "Зашифровать полный архив бэкапа (включает .env и .master.key) паролем?")" "y"; then
    if ! command -v openssl >/dev/null 2>&1; then
      warn "$(t "openssl is not installed; cannot encrypt backup." "openssl не установлен; шифрование невозможно.")"
    else
      local p1="" p2=""
      while true; do
        p1="$(ask_secret "$(t 'Backup encryption password (min 8 chars)' 'Пароль шифрования бэкапа (мин. 8 символов)')" "")"
        if [[ ${#p1} -lt 8 ]]; then
          warn "$(t 'Password must be at least 8 characters.' 'Пароль должен быть не короче 8 символов.')"
          continue
        fi
        p2="$(ask_secret "$(t 'Confirm backup password' 'Подтвердите пароль бэкапа')" "")"
        if [[ "$p1" != "$p2" ]]; then
          warn "$(t 'Passwords do not match.' 'Пароли не совпадают.')"
          continue
        fi
        BACKUP_ENC_PASS="$p1"
        unset p1 p2 || true
        ok "$(t 'Backup will be encrypted with AES-256-CBC (PBKDF2 200k). Password kept only in RAM for rollback.' 'Бэкап будет зашифрован AES-256-CBC (PBKDF2 200k). Пароль хранится только в RAM на случай отката.')"
        return 0
      done
    fi
  fi
  security_warn "WARNING: Unencrypted backup archive will contain sensitive tokens (.env) AND .master.key!"                 "ВНИМАНИЕ: Незашифрованный бэкап содержит чувствительные токены (.env) И мастер-ключ (.master.key)!"
  if ! ask_yn "$(t 'Continue creating an UNENCRYPTED backup archive?' 'Продолжить создание НЕЗАШИФРОВАННОГО бэкапа?')" "n"; then
    err "$(t 'Backup cancelled by user.' 'Создание бэкапа отменено пользователем.')"
    return 1
  fi
  return 0
}

create_snapshot_backup() {
  [[ -d "$APP_DIR" ]] || return 0
  mkdir -p "$BACKUP_SNAPSHOTS_DIR" "$BACKUP_KEYS_DIR"
  chmod 0700 "$BACKUP_ROOT" "$BACKUP_SNAPSHOTS_DIR" "$BACKUP_KEYS_DIR"

  prompt_backup_encryption_passphrase || return 1

  local ts stage_dir db_path master_key_path out_archive="" tmp_archive=""
  ts="$(date +%Y%m%d_%H%M%S)"
  stage_dir="$(mktemp -d "${BACKUP_SNAPSHOTS_DIR}/.stage_${ts}_XXXXXX")"
  ACTIVE_BACKUP_STAGE_DIR="$stage_dir"
  chmod 0700 "$stage_dir"
  mkdir -p "$stage_dir/app" "$stage_dir/systemd"

  local -a ps=()
  tar -C "$APP_DIR"     --exclude='./venv'     --exclude='./plugins/streamrip/venv'     --exclude='**/__pycache__'     --exclude='./state/users/*/*.lock'     --exclude='./logs/*.gz'     --exclude='./state/daily_discovery.db*'     --exclude='./state/dailydiscoveryjobs'     --exclude='./state/dailydiscoveryjobs/*'     --exclude='./state/yadal_jobs'     --exclude='./state/yadal_jobs/*'     -cf - . | tar -C "$stage_dir/app" -xf -
  ps=("${PIPESTATUS[@]}")
  if [[ "${ps[0]:-1}" -ne 0 || "${ps[1]:-1}" -ne 0 ]]; then
    err "$(t 'Failed to copy application files into backup staging!' 'Ошибка копирования файлов приложения в staging бэкапа!')"
    return 1
  fi

  master_key_path="${DD_MASTER_KEY_FILE:-$STATE_DIR/.master.key}"
  local has_mk=0 has_ext_st=0 has_db=0 app_st_real="" ext_st_real=""
  if [[ -f "$master_key_path" ]]; then
    mkdir -p "$stage_dir/app/state" || { err "Failed to create staging state dir"; return 1; }
    install -m 0600 -o root -g root "$master_key_path" "$stage_dir/app/state/.master.key" || { err "Failed to copy .master.key into backup!"; return 1; }
    printf "%s\n" "$master_key_path" > "$stage_dir/master_key.path" || return 1
    has_mk=1
  fi
  app_st_real="$(readlink -f "$APP_DIR/state" 2>/dev/null || echo "$APP_DIR/state")"
  ext_st_real="$(readlink -f "$STATE_DIR" 2>/dev/null || echo "$STATE_DIR")"
  if [[ "$ext_st_real" != "$app_st_real" && -d "$STATE_DIR/users" ]]; then
    mkdir -p "$stage_dir/external_state_users" || return 1
    tar -C "$STATE_DIR/users" -cf - . | tar -C "$stage_dir/external_state_users" -xf -
    ps=("${PIPESTATUS[@]}")
    if [[ "${ps[0]:-1}" -ne 0 || "${ps[1]:-1}" -ne 0 ]]; then
      err "$(t 'Failed to copy external state users into backup!' 'Ошибка копирования внешнего каталога пользователей в бэкап!')"
      return 1
    fi
    printf "%s\n" "$STATE_DIR" > "$stage_dir/state_dir.path" || return 1
    has_ext_st=1
  fi

  db_path="${DB_FILE:-$STATE_DIR/daily_discovery.db}"
  printf "%s\n" "$db_path" > "$stage_dir/db_file.path" || return 1
  if [[ -f "$db_path" ]]; then
    if ! python3 - "$db_path" "$stage_dir/db.sqlite" <<'PY'
import sqlite3, sys
from pathlib import Path
src_p, dst_p = Path(sys.argv[1]), Path(sys.argv[2])
dst_p.parent.mkdir(parents=True, exist_ok=True)
src = sqlite3.connect(str(src_p), timeout=30.0)
dst = sqlite3.connect(str(dst_p))
with dst:
    src.backup(dst)
res = dst.execute("PRAGMA integrity_check;").fetchone()
dst.close()
src.close()
if not res or str(res[0]) != "ok":
    sys.exit(2)
PY
    then
      err "$(t 'SQLite backup failed or failed integrity check!' 'Ошибка резервного копирования SQLite или проверки целостности!')"
      return 1
    fi
    [[ -s "$stage_dir/db.sqlite" ]] || { err "Backup db.sqlite is missing or empty!"; return 1; }
    has_db=1
  fi

  python3 - "$stage_dir/manifest.json" "$ts" "$has_mk" "$has_ext_st" "$has_db" <<'PY_MAN_EOF' || { err "Failed to write backup manifest.json"; return 1; }
import json, sys
from pathlib import Path
Path(sys.argv[1]).write_text(json.dumps({
    "created_at": sys.argv[2],
    "has_master_key": sys.argv[3] == "1",
    "has_external_state": sys.argv[4] == "1",
    "has_db": sys.argv[5] == "1",
    "excludes_temp_zips": True,
}, indent=2), encoding="utf-8")
PY_MAN_EOF
  [[ -f "$APP_DIR/requirements.txt" ]] && cp -f "$APP_DIR/requirements.txt" "$stage_dir/requirements.txt"
  cp -a /etc/systemd/system/discovery-web.service "$stage_dir/systemd/" 2>/dev/null || true
  cp -a /etc/systemd/system/discovery-mb-prefetch.service "$stage_dir/systemd/" 2>/dev/null || true
  cp -a /etc/systemd/system/discovery-mb-prefetch.timer "$stage_dir/systemd/" 2>/dev/null || true
  if [[ -n "${SVC_USER:-}" ]] && command -v crontab >/dev/null 2>&1; then
    local cb_out cb_rc=0
    set +e
    cb_out="$(crontab -u "$SVC_USER" -l 2>&1)"
    cb_rc=$?
    set -e
    if [[ "$cb_rc" -eq 0 ]]; then
      printf "%s\n" "$cb_out" > "$stage_dir/crontab.bak"
      printf "ok\n" > "$stage_dir/crontab.status"
    elif printf "%s" "$cb_out" | grep -qi "no crontab"; then
      : > "$stage_dir/crontab.bak"
      printf "empty\n" > "$stage_dir/crontab.status"
    else
      printf "error\n" > "$stage_dir/crontab.status"
    fi
  fi

  local -a enc_ps=()
  local toc_list=""
  if [[ -n "$BACKUP_ENC_PASS" ]]; then
    out_archive="${BACKUP_SNAPSHOTS_DIR}/${ts}.tar.gz.enc"
    tmp_archive="${out_archive}.tmp.$$"
    ACTIVE_BACKUP_OUT_FILE="$tmp_archive"
    tar -C "$stage_dir" -czf - . | openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -salt -pass fd:3 -out "$tmp_archive" 3<<<"$BACKUP_ENC_PASS"
    enc_ps=("${PIPESTATUS[@]}")
    if [[ "${enc_ps[0]:-1}" -ne 0 || "${enc_ps[1]:-1}" -ne 0 || ! -s "$tmp_archive" ]]; then
      err "$(t 'Encrypted backup archive creation failed!' 'Не удалось создать зашифрованный архив бэкапа!')"
      return 1
    fi
    toc_list="$(openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass fd:3 -in "$tmp_archive" 3<<<"$BACKUP_ENC_PASS" | tar -tzf - 2>/dev/null || true)"
  else
    out_archive="${BACKUP_SNAPSHOTS_DIR}/${ts}.tar.gz"
    tmp_archive="${out_archive}.tmp.$$"
    ACTIVE_BACKUP_OUT_FILE="$tmp_archive"
    if ! tar -C "$stage_dir" -czf "$tmp_archive" . || [[ ! -s "$tmp_archive" ]]; then
      err "$(t 'Backup archive creation failed!' 'Не удалось создать архив бэкапа!')"
      return 1
    fi
    toc_list="$(tar -tzf "$tmp_archive" 2>/dev/null || true)"
  fi

  # Verify required archive entries BEFORE replacing/pruning previous backups!
  # Avoid `grep -q` under `set -o pipefail`: early close causes SIGPIPE (141) on large archives.
  for req_ent in "./app/web_panel.py" "./app/daily_discovery.py" "./app/discovery_modules" "./manifest.json"; do
    if ! printf "%s\n" "$toc_list" | grep -E "^(${req_ent}|${req_ent#./})(/|$)" >/dev/null; then
      err "$(t "Backup archive verification failed (missing ${req_ent})!" "Проверка архива бэкапа не пройдена (отсутствует ${req_ent})!")"
      return 1
    fi
  done
  if [[ "$has_db" -eq 1 ]] && ! printf "%s\n" "$toc_list" | grep -Fx -e "./db.sqlite" -e "db.sqlite" >/dev/null; then
    err "$(t 'Backup archive verification failed (missing db.sqlite)!' 'Проверка архива бэкапа не пройдена (отсутствует db.sqlite)!')"
    return 1
  fi

  chmod 0600 "$tmp_archive" || { err "Failed to chmod backup archive"; return 1; }
  mv -f "$tmp_archive" "$out_archive" || { err "Failed to finalize backup archive"; return 1; }
  ACTIVE_BACKUP_OUT_FILE=""
  if [[ -n "$BACKUP_ENC_PASS" ]]; then
    ok "$(t "Created and verified ENCRYPTED full backup: $out_archive" "Создан и проверен ЗАШИФРОВАННЫЙ полный бэкап: $out_archive")"
  else
    ok "$(t "Created and verified full backup archive: $out_archive" "Создан и проверен полный архив бэкапа: $out_archive")"
  fi
  rm -rf "$stage_dir"
  ACTIVE_BACKUP_STAGE_DIR=""
  LAST_SNAPSHOT_DIR="$out_archive"

  local snaps=() i
  mapfile -t snaps < <(ls -1dt "$BACKUP_SNAPSHOTS_DIR"/*.tar.gz.enc "$BACKUP_SNAPSHOTS_DIR"/*.tar.gz "$BACKUP_SNAPSHOTS_DIR"/*/ 2>/dev/null || true)
  if [[ ${#snaps[@]} -gt 3 ]]; then
    for ((i=3; i<${#snaps[@]}; i++)); do
      rm -rf "${snaps[$i]}"
      warn "$(t "Pruned old backup: ${snaps[$i]}" "Удалён старый бэкап: ${snaps[$i]}")"
    done
  fi
}

restore_crontab_entry() {
  local user="$1" snap_cron_file="$2" snap_status_file="" snap_status="unknown"
  snap_status_file="$(dirname "$snap_cron_file")/crontab.status"
  [[ -f "$snap_status_file" ]] && snap_status="$(tr -d '[:space:]' < "$snap_status_file")"
  command -v crontab >/dev/null 2>&1 || return 0
  id "$user" >/dev/null 2>&1 || return 0
  [[ "$snap_status" == "error" ]] && return 0

  local snap_line=""
  [[ -f "$snap_cron_file" ]] && snap_line="$(grep -F "${APP_DIR}/daily_discovery.py" "$snap_cron_file" | head -n1 || true)"
  if [[ "$snap_status" == "unknown" && -z "$snap_line" ]]; then return 0; fi

  local old_cron rc=0 had_cron=0 tmp_cron
  set +e
  old_cron="$(crontab -u "$user" -l 2>&1)"
  rc=$?
  set -e
  tmp_cron="$(mktemp)"
  if [[ "$rc" -eq 0 ]]; then
    had_cron=1
    printf "%s\n" "$old_cron" | grep -vF "${APP_DIR}/daily_discovery.py" > "$tmp_cron" || true
  elif printf "%s" "$old_cron" | grep -qi "no crontab"; then
    : > "$tmp_cron"
  else
    rm -f "$tmp_cron"
    return 1
  fi

  if [[ -n "$snap_line" ]]; then
    printf "%s\n" "$snap_line" >> "$tmp_cron"
    crontab -u "$user" "$tmp_cron"
  elif [[ "$had_cron" -eq 1 ]]; then
    if [[ -s "$tmp_cron" ]]; then crontab -u "$user" "$tmp_cron"
    else crontab -u "$user" -r 2>/dev/null || true; fi
  fi
  rm -f "$tmp_cron"
}

restore_from_snapshot() {
  local snap_ref="$1" snap_dir="$1" extract_tmp="" snap_ts=""
  if [[ -f "$snap_ref" ]]; then
    extract_tmp="$(mktemp -d "${BACKUP_SNAPSHOTS_DIR}/.restore_XXXXXX")"
    ACTIVE_RESTORE_TMP="$extract_tmp"
    chmod 0700 "$extract_tmp"
    trap 'trap - RETURN; [[ -n "${extract_tmp:-}" ]] && rm -rf "$extract_tmp" || true; ACTIVE_RESTORE_TMP=""' RETURN
    if [[ "$snap_ref" == *.tar.gz.enc ]]; then
      local dec_pass="${BACKUP_ENC_PASS:-}"
      if [[ -z "$dec_pass" ]]; then
        dec_pass="$(ask_secret "$(t 'Enter backup decryption password' 'Введите пароль для расшифровки бэкапа')" "")"
      fi
      if ! openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass fd:3 -in "$snap_ref" 3<<<"$dec_pass" | tar -C "$extract_tmp" -xzf -; then
        err "$(t 'Failed to decrypt or extract backup archive (wrong password?).' 'Не удалось расшифровать или распаковать бэкап (неверный пароль?).')"
        return 1
      fi
    else
      tar -C "$extract_tmp" -xzf "$snap_ref"
    fi
    snap_dir="$extract_tmp"
    snap_ts="$(basename "$snap_ref")"
    snap_ts="${snap_ts%.tar.gz.enc}"; snap_ts="${snap_ts%.tar.gz}"
  else
    snap_ts="$(basename "$snap_ref")"
  fi

  [[ -d "$snap_dir/app" ]] || { err "Invalid snapshot: $snap_ref"; return 1; }
  for req_f in web_panel.py daily_discovery.py; do
    if [[ ! -f "$snap_dir/app/$req_f" ]]; then
      err "$(t "Snapshot missing required file: $req_f" "В бэкапе отсутствует обязательный файл: $req_f")"
      return 1
    fi
  done
  if [[ ! -d "$snap_dir/app/discovery_modules" ]]; then
    err "$(t "Snapshot missing discovery_modules directory" "В бэкапе отсутствует каталог discovery_modules")"
    return 1
  fi
  local free_kb
  free_kb="$(df -Pk "$(dirname "$APP_DIR")" 2>/dev/null | awk 'NR==2{print $4}' || echo 0)"
  if [[ "${free_kb:-0}" -gt 0 && "${free_kb}" -lt 102400 ]]; then
    err "$(t "Insufficient free disk space (<100 MB) to restore safely." "Недостаточно свободного места (<100 МБ) для безопасного восстановления.")"
    return 1
  fi
  log "$(t "Restoring from snapshot: $snap_ref (note: temporary ZIP archives are excluded from backups)" "Восстановление из бэкапа: $snap_ref (временные ZIP-архивы исключаются из бэкапов)")"

  local snap_db="" manifest_expects_db=0
  if [[ -f "$snap_dir/manifest.json" ]]; then
    manifest_expects_db="$(python3 -c 'import json,sys; print("1" if json.load(open(sys.argv[1])).get("has_db") else "0")' "$snap_dir/manifest.json" 2>/dev/null || echo 0)"
  fi
  if [[ -f "$snap_dir/db.sqlite" ]]; then snap_db="$snap_dir/db.sqlite"
  elif [[ -f "$snap_dir/app/state/daily_discovery.db" ]]; then snap_db="$snap_dir/app/state/daily_discovery.db"; fi
  if [[ -z "$snap_db" && ( "$manifest_expects_db" -eq 1 || -f "${DB_FILE:-$STATE_DIR/daily_discovery.db}" ) ]]; then
    err "$(t "Snapshot is missing SQLite database! Aborting restore before touching live files." "В бэкапе отсутствует база SQLite! Восстановление отменено до изменения рабочих файлов.")"
    return 1
  fi
  if [[ -n "$snap_db" ]]; then
    if ! python3 - "$snap_db" <<'PY'
import sqlite3, sys
c = sqlite3.connect(sys.argv[1])
res = c.execute("PRAGMA integrity_check;").fetchone()
c.close()
if not res or res[0] != "ok":
    sys.exit(1)
PY
    then
      err "$(t "Snapshot SQLite integrity check failed!" "Проверка целостности SQLite в бэкапе не пройдена!")"
      return 1
    fi
    if [[ -f "$snap_dir/app/state/.master.key" && -f "$snap_dir/app/discovery_modules/security.py" ]]; then
      local key_chk_py="$APP_DIR/venv/bin/python"
      [[ -x "$key_chk_py" ]] || key_chk_py="python3"
      local key_rc=0
      set +e
      PYTHONPATH="$snap_dir/app" "$key_chk_py" - "$snap_db" "$snap_dir/app/state/.master.key" <<'PY_KEY_CHK_EOF'
import sys
from pathlib import Path
try:
    import cryptography  # noqa: F401
except ImportError as exc:
    print(f"Missing cryptography in {sys.executable}: {exc}", file=sys.stderr)
    sys.exit(3)
from discovery_modules.security import verify_master_key_sentinel
ok, st = verify_master_key_sentinel(Path(sys.argv[1]), Path(sys.argv[2]))
if not ok:
    print(f"Master key check failed: {st}", file=sys.stderr)
    sys.exit(1)
PY_KEY_CHK_EOF
      key_rc=$?
      set -e
      if [[ "$key_rc" -eq 3 ]]; then
        err "$(t "Python environment ($key_chk_py) lacks 'cryptography'! Install venv/dependencies before restoring." "В окружении Python ($key_chk_py) отсутствует библиотека 'cryptography'! Подготовьте venv перед восстановлением.")"
        return 1
      elif [[ "$key_rc" -ne 0 ]]; then
        err "$(t "Snapshot master key cannot decrypt snapshot database! Aborting restore before touching live files." "Мастер-ключ из бэкапа не подходит к БД из бэкапа! Восстановление отменено до изменения рабочих файлов.")"
        return 1
      fi
    fi
  fi

  if [[ -f "$APP_DIR/.env" ]]; then
    ( load_env_safe "$APP_DIR/.env"; check_music_overlap_with_app_dir ) || return 1
  fi

  # Synchronize maintenance: hold maint lock, remember active units, stop services & wait for locks
  acquire_maint_lock || return 1
  local was_web_active=0 was_timer_active=0
  systemctl is-active --quiet discovery-web.service 2>/dev/null && was_web_active=1 || true
  systemctl is-active --quiet discovery-mb-prefetch.timer 2>/dev/null && was_timer_active=1 || true
  if [[ -f "$APP_DIR/.env" ]]; then
    load_env_safe "$APP_DIR/.env"
  fi
  local pf_lock_p="${MB_PREFETCH_LOCK:-$STATE_DIR/mb_prefetch.lock}"
  systemctl stop discovery-web.service discovery-mb-prefetch.timer discovery-mb-prefetch.service discovery-ytdlp-update.timer discovery-ytdlp-update.path discovery-ytdlp-update.service discovery-ytdlp-trigger.service 2>/dev/null || true
  if ! wait_for_active_jobs_lock "${STATE_LOCK:-$STATE_DIR/daily_discovery.lock}" 60 || \
     ! wait_for_active_jobs_lock "/tmp/daily_discovery.lock" 60 || \
     ! wait_for_active_jobs_lock "$pf_lock_p" 30; then
    [[ "$was_web_active" -eq 1 ]] && systemctl start discovery-web.service 2>/dev/null || true
    [[ "$was_timer_active" -eq 1 ]] && systemctl start discovery-mb-prefetch.timer 2>/dev/null || true
    return 1
  fi

  detect_previous_service_user
  local rest_user="${PREV_SVC_USER:-navidrome}"
  local rest_group="${PREV_SVC_GROUP:-$(id -gn "$rest_user" 2>/dev/null || echo "$rest_user")}"
  local live_key="${DD_MASTER_KEY_FILE:-$STATE_DIR/.master.key}"
  local tmp_live_key=""
  if [[ -f "$live_key" && ! -f "$snap_dir/app/state/.master.key" ]]; then
    tmp_live_key="$(mktemp)"
    install -m 0600 "$live_key" "$tmp_live_key"
  fi

  mkdir -p "$APP_DIR"
  find "$APP_DIR" -mindepth 1 -maxdepth 1 ! -name 'venv' ! -name 'logs' -exec rm -rf {} +
  tar -C "$snap_dir/app" -cf - . | tar -C "$APP_DIR" -xf -

  mkdir -p "$STATE_DIR"
  local key_backup="$BACKUP_KEYS_DIR/.master.key.${snap_ts}"
  local target_key="$live_key"
  [[ -s "$snap_dir/master_key.path" ]] && target_key="$(head -n1 "$snap_dir/master_key.path" | tr -d '\r\n')"
  if [[ -f "$snap_dir/app/state/.master.key" ]]; then
    mkdir -p "$(dirname "$target_key")"
    install -m 0600 -o "$rest_user" -g "$rest_group" "$snap_dir/app/state/.master.key" "$target_key"
  elif [[ -n "$tmp_live_key" && -s "$tmp_live_key" ]]; then
    install -m 0600 -o "$rest_user" -g "$rest_group" "$tmp_live_key" "$live_key"
  elif [[ -f "$key_backup" ]]; then
    install -m 0600 -o "$rest_user" -g "$rest_group" "$key_backup" "$live_key"
    warn "$(t "Restored .master.key from legacy key backup: $key_backup" "Восстановлен .master.key из старого хранилища ключей: $key_backup")"
  fi
  [[ -n "$tmp_live_key" ]] && rm -f "$tmp_live_key"

  cp -a "$snap_dir/systemd/"*.service /etc/systemd/system/ 2>/dev/null || true
  cp -a "$snap_dir/systemd/"*.timer /etc/systemd/system/ 2>/dev/null || true

  detect_previous_service_user
  SVC_USER="${PREV_SVC_USER:-navidrome}"
  SVC_GROUP="${PREV_SVC_GROUP:-$(id -gn "$SVC_USER" 2>/dev/null || echo "$SVC_USER")}"

  local target_db=""
  [[ -s "$snap_dir/db_file.path" ]] && target_db="$(head -n1 "$snap_dir/db_file.path" | tr -d '\r\n')"
  if [[ -z "$target_db" ]]; then
    load_env_safe "$APP_DIR/.env"
    target_db="${DB_FILE:-$STATE_DIR/daily_discovery.db}"
  fi
  if [[ -n "$snap_db" && -n "$target_db" ]]; then
    mkdir -p "$(dirname "$target_db")"
    rm -f "${target_db}-wal" "${target_db}-shm"
    install -m 0600 -o "$SVC_USER" -g "$SVC_GROUP" "$snap_db" "$target_db"
    ok "$(t "Restored SQLite database to: $target_db" "База SQLite восстановлена в: $target_db")"
  fi

  restore_crontab_entry "$SVC_USER" "$snap_dir/crontab.bak" || true

  local pip_ok=1
  [[ -d "$APP_DIR/venv/bin" ]] && find "$APP_DIR/venv/bin" -maxdepth 1 -type f -exec chmod 0750 {} + 2>/dev/null || true
  if [[ -x "$APP_DIR/venv/bin/pip" && -f "$APP_DIR/requirements.txt" ]]; then
    if ! "$APP_DIR/venv/bin/pip" install --no-input -q -r "$APP_DIR/requirements.txt"; then
      err "$(t "pip install failed during restore!" "Ошибка pip install при восстановлении!")"
      pip_ok=0
    elif ! "$APP_DIR/venv/bin/pip" check >/dev/null 2>&1; then
      err "$(t "pip check failed after restore!" "Проверка pip check не пройдена после восстановления!")"
      pip_ok=0
    fi
  else
    err "$(t "Cannot verify Python environment during restore (missing venv/bin/pip or requirements.txt)!" "Невозможно проверить Python-окружение при восстановлении (отсутствует venv/bin/pip или requirements.txt)!")"
    pip_ok=0
  fi

  if [[ -d "$snap_dir/external_state_users" && -s "$snap_dir/state_dir.path" ]]; then
    local ext_target_st
    ext_target_st="$(head -n1 "$snap_dir/state_dir.path" | tr -d '\r\n')"
    if [[ -n "$ext_target_st" ]]; then
      mkdir -p "$ext_target_st/users"
      tar -C "$snap_dir/external_state_users" -cf - . | tar -C "$ext_target_st/users" -xf -
      chown -R "$SVC_USER:$SVC_GROUP" "$ext_target_st/users" 2>/dev/null || true
    fi
  fi
  apply_app_permissions
  if [[ -f "$target_key" ]]; then
    chown "$SVC_USER:$SVC_GROUP" "$target_key" 2>/dev/null || true
    chmod 0600 "$target_key" 2>/dev/null || true
    if ! run_as_svc test -r "$target_key"; then
      err "$(t "Service user '$SVC_USER' cannot read master key: $target_key" "Пользователь службы '$SVC_USER' не может прочитать мастер-ключ: $target_key")"
      return 1
    fi
  fi
  if [[ "$pip_ok" -ne 1 ]]; then
    err "$(t "Refusing to start discovery-web.service because Python dependency verification failed." "Отказ от запуска discovery-web.service: проверка Python-зависимостей не пройдена.")"
    return 1
  fi
  systemctl daemon-reload
  release_maint_lock
  systemctl enable --now discovery-web.service discovery-mb-prefetch.timer 2>/dev/null || true
  systemctl restart discovery-web.service || { err "Failed to restart discovery-web.service after restore!"; return 1; }
  systemctl is-active --quiet discovery-web.service || { err "discovery-web.service is not active"; return 1; }
  ok "$(t "Restored and verified successfully from $snap_ref" "Успешно восстановлено и проверено из $snap_ref")"
}

run_restore_menu() {
  if [[ "$EUID" -ne 0 ]]; then err "Run as root: sudo $0 --restore"; exit 1; fi
  local snaps=()
  mapfile -t snaps < <(ls -1dt "$BACKUP_SNAPSHOTS_DIR"/*.tar.gz.enc "$BACKUP_SNAPSHOTS_DIR"/*.tar.gz "$BACKUP_SNAPSHOTS_DIR"/*/ 2>/dev/null || true)
  if [[ ${#snaps[@]} -eq 0 ]]; then
    err "$(t "No snapshots found in $BACKUP_SNAPSHOTS_DIR" "Бэкапы не найдены в $BACKUP_SNAPSHOTS_DIR")"; exit 1
  fi
  echo "$(t "Available backup snapshots:" "Доступные бэкапы:")"
  local idx=1 s
  for s in "${snaps[@]}"; do echo "  $idx) $(basename "$s")"; idx=$((idx + 1)); done
  local ch
  ch="$(ask "$(t "Select snapshot number" "Выберите номер бэкапа")" "1")"
  if ! [[ "$ch" =~ ^[0-9]+$ ]] || [[ "$ch" -lt 1 || "$ch" -gt ${#snaps[@]} ]]; then err "Invalid selection"; exit 1; fi
  restore_from_snapshot "${snaps[$((ch-1))]%/}"
  exit $?
}

rollback_on_update_err() {
  local rc=$?
  [[ "${BASH_SUBSHELL:-0}" -eq 0 ]] || return "$rc"
  trap - ERR
  if [[ "$rc" -ne 0 && -n "$LAST_SNAPSHOT_DIR" && ( -f "$LAST_SNAPSHOT_DIR" || -d "$LAST_SNAPSHOT_DIR/app" ) ]]; then
    err "$(t "Update failed (rc=$rc)! Rolling back to $LAST_SNAPSHOT_DIR..." "Обновление завершилось ошибкой (rc=$rc)! Откат к $LAST_SNAPSHOT_DIR...")"
    restore_from_snapshot "$LAST_SNAPSHOT_DIR" || true
  fi
  exit "$rc"
}

check_navidrome_token() {
  local nd_url="$1" nd_user="$2" nd_token="$3" nd_salt="$4"
  [[ -n "$nd_url" && -n "$nd_user" && -n "$nd_token" && -n "$nd_salt" ]] || return 1
  local result=""
  result="$(python3 - "$nd_url" "$nd_user" 3< <(printf '%s\n%s\n' "$nd_token" "$nd_salt") <<'PY_ND_CHK' 2>/dev/null
import json, os, sys, urllib.error, urllib.request
from urllib.parse import urlencode
nd_url, nd_user = sys.argv[1].rstrip("/"), sys.argv[2]
with os.fdopen(3, "r", encoding="utf-8") as sf:
    lines = sf.read().splitlines()
if len(lines) < 2 or not lines[0] or not lines[1]:
    print("http|000|empty_creds"); sys.exit(0)
tok, salt = lines[0], lines[1]
body = urlencode([("u", nd_user), ("t", tok), ("s", salt), ("v", "1.16.1"), ("c", "DailyDiscovery"), ("f", "json")]).encode("utf-8")
req = urllib.request.Request(f"{nd_url}/rest/ping.view", data=body, headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"}, method="POST")
try:
    with urllib.request.urlopen(req, timeout=10) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="replace"))
        sr = data.get("subsonic-response", {})
        err = sr.get("error", {})
        print(f"api|{sr.get('status','')}|{err.get('code','')}|{err.get('message','')}")
except urllib.error.HTTPError as e:
    print(f"http|{e.code}")
except Exception as exc:
    print(f"http|000|{type(exc).__name__}: {exc}")
PY_ND_CHK
)" || result=""
  case "$result" in
    api\|ok\|*) ok "$(t "Navidrome Subsonic token verified" "Токен Navidrome Subsonic API подтверждён")"; return 0 ;;
    http\|*)   warn "$(t "Navidrome API unreachable or unauthorized (HTTP ${result#http|})" "Navidrome API недоступен или неверные данные (HTTP ${result#http|})")"; return 1 ;;
    *)         warn "$(t "Navidrome auth failed: ${result#api|}" "Ошибка входа в Navidrome: ${result#api|}")"; return 1 ;;
  esac
}

prompt_navidrome_token_auth() {
  local nd_url="$1" default_user="${2:-admin}" nd_user nd_pass nd_salt nd_token
  explain "Navidrome admin Subsonic token is used to trigger startScan after admin downloads." "Subsonic-токен администратора Navidrome нужен для запуска startScan после загрузок администратора."
  security_warn "Your Navidrome password is NEVER saved to disk. It is used once in RAM to compute MD5(password+salt) stored in .env (0600) and encrypted in SQLite." "Пароль Navidrome НИКОГДА не сохраняется на диск. Он используется один раз в памяти для вычисления MD5(пароль+соль) в .env (0600) и SQLite."
  while true; do
    nd_user="$(ask "Navidrome admin user" "$default_user")"
    nd_pass="$(ask_secret "Navidrome password (used only to generate Subsonic token, not stored)" "")"
    [[ -z "$nd_pass" ]] && { warn "$(t "Password cannot be empty" "Пароль не может быть пустым")"; continue; }
    read -r nd_salt nd_token < <(python3 - 3< <(printf '%s' "$nd_pass") <<'PY_ND_GEN'
import hashlib, os, secrets
with os.fdopen(3, "r", encoding="utf-8") as pf:
    pw = pf.read()
salt = secrets.token_hex(6)
print(salt, hashlib.md5((pw + salt).encode("utf-8")).hexdigest())
PY_ND_GEN
)
    unset nd_pass || true
    if check_navidrome_token "$nd_url" "$nd_user" "$nd_token" "$nd_salt"; then
      export ND_USER="$nd_user" ND_TOKEN="$nd_token" ND_SALT="$nd_salt"
      unset ND_PASS || true
      return 0
    fi
    ask_yn "$(t 'Retry Navidrome credentials?' 'Повторить ввод данных Navidrome?')" "y" || return 1
  done
}

sync_env_from_example() {
  local target="$APP_DIR/.env" example_path="" p
  for p in "$SRC_DIR/.env.example" "$APP_DIR/.env.example"; do [[ -f "$p" ]] && example_path="$p" && break; done
  [[ -n "$example_path" ]] || return 0
  local current_svc_user="$SVC_USER" chosen_lang="$UI_LANG"
  load_env_safe "$target"
  export SVC_USER="$current_svc_user" UI_LANG="$chosen_lang" LANG="$SYS_LOCALE" LC_ALL="$SYS_LOCALE"
  export LOGS_DIR="$LOGS_DIR" LOG_FILE="$APP_LOG_FILE"
  [[ -n "$DETECTED_TIDAL_COUNTRY" ]] && export TIDAL_COUNTRY="$DETECTED_TIDAL_COUNTRY"

  local drop_nd_pass="1" had_nd_pass="0"
  grep -qE '^ND_PASS=' "$target" 2>/dev/null && had_nd_pass="1"
  local nd_url="${NAVIDROME_URL:-http://127.0.0.1:4533}"
  if [[ "${APP_MODE:-full}" == "downloaders_only" && "$ACTIVATE_NAVIDROME" -eq 0 ]]; then
    ok "$(t "APP_MODE=downloaders_only: skipping Navidrome token verification" "APP_MODE=downloaders_only: пропуск проверки токена Navidrome")"
  elif ! check_navidrome_token "$nd_url" "${ND_USER:-}" "${ND_TOKEN:-}" "${ND_SALT:-}"; then
    warn "$(t "Navidrome Subsonic token (ND_TOKEN/ND_SALT) is missing or invalid." "Токен Navidrome Subsonic API (ND_TOKEN/ND_SALT) отсутствует или недействителен.")"
    if prompt_navidrome_token_auth "$nd_url" "${ND_USER:-admin}"; then drop_nd_pass="1"; else drop_nd_pass="0"; fi
  elif [[ "$had_nd_pass" == "1" ]]; then
    ok "$(t "Valid ND_TOKEN/ND_SALT found; removing deprecated ND_PASS" "Найден валидный ND_TOKEN/ND_SALT; удаляем устаревший ND_PASS")"
  fi
  write_env_file "$target" "$drop_nd_pass"
  chown "$SVC_USER:$SVC_GROUP" "$target"; chmod 0600 "$target"

  local missing_json count
  missing_json="$(python3 - "$target" "$example_path" <<'PY'
import json, re, sys
from pathlib import Path
target, example = Path(sys.argv[1]), Path(sys.argv[2])
existing = {}
if target.exists():
    for raw in target.read_text(encoding="utf-8", errors="replace").splitlines():
        s = raw.strip()
        if not s or s.startswith("#") or "=" not in s: continue
        k, v = s.split("=", 1)
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in ('"', "'"): v = v[1:-1]
        existing[k.strip()] = v
key_re = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$")
new_items, pending = [], ""
for raw in example.read_text(encoding="utf-8", errors="replace").splitlines():
    s = raw.strip()
    if s.startswith("#"): pending = s.lstrip("#").strip(); continue
    m = key_re.match(s)
    if not m: pending = ""; continue
    k, d = m.group(1), m.group(2).strip()
    if len(d) >= 2 and d[0] == d[-1] and d[0] in ('"', "'"): d = d[1:-1]
    if k == "NAVIDROME_DB_PATH" and not d: d = "/var/lib/navidrome/navidrome.db"
    if (k not in existing or existing[k] == "") and k in {"LISTENBRAINZ_TOKEN", "LISTENBRAINZ_USER", "TIDAL_SESSION_FILES", "SITE_URL", "NAVIDROME_DB_PATH"}:
        new_items.append({"key": k, "default": d, "desc": pending})
    pending = ""
print(json.dumps(new_items, ensure_ascii=False))
PY
)"
  count="$(python3 -c 'import json,sys; print(len(json.loads(sys.argv[1])))' "$missing_json")"
  if [[ "$count" -gt 0 ]] && ask_yn "$(t "Fill $count new/empty .env keys now?" "Заполнить $count новых/пустых ключей в .env сейчас?")" "n"; then
    while IFS=$'\t' read -r k def_val desc; do
      [[ -z "$k" ]] && continue
      echo; echo "$(t 'Key' 'Ключ'): $k"; [[ -n "$desc" ]] && echo "$desc"
      if [[ "$k" == "NAVIDROME_DB_PATH" ]] && command -v docker >/dev/null 2>&1; then
        local nd_c; nd_c="$(docker ps --format '{{.Names}} ({{.Image}})' 2>/dev/null | grep -i navidrome | head -n1 || true)"
        [[ -n "$nd_c" ]] && explain "Docker Navidrome detected ($nd_c): enter host bind-mount path to navidrome.db or leave empty." "Обнаружен Docker Navidrome ($nd_c): укажите путь на хосте к navidrome.db или оставьте пустым."
      fi
      local val
      case "$k" in
        LISTENBRAINZ_TOKEN) val="$(ask_secret "$k" "${!k:-$def_val}")" ;;
        TIDAL_SESSION_FILES|NAVIDROME_DB_PATH) val="$(ask_file "$k" "${!k:-$def_val}")" ;;
        *) val="$(ask "$k" "${!k:-$def_val}")" ;;
      esac
      export "$k=$val"
    done < <(python3 - "$missing_json" <<'PY'
import json, sys
for i in json.loads(sys.argv[1]):
    print(f"{i['key']}\t{i['default']}\t{i['desc']}")
PY
)
    write_env_file "$target" "$drop_nd_pass"
    chown "$SVC_USER:$SVC_GROUP" "$target"; chmod 0600 "$target"
  fi
}

detect_distro() {
  PKG_MGR="unknown"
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

map_sys_locale() { [[ "$1" == "ru" ]] && echo "ru_RU.UTF-8" || echo "C.UTF-8"; }

ensure_system_locale() {
  local lang="$1"
  SYS_LOCALE="$(map_sys_locale "$lang")"
  [[ "$lang" == "en" ]] && return 0
  if command -v locale >/dev/null 2>&1 && locale -a 2>/dev/null | grep -iqE "^ru_RU\.utf-?8$"; then return 0; fi
  if [[ "$PKG_MGR" == "apt" ]]; then
    apt-get install -y locales >/dev/null 2>&1 || true
    if [[ -f /etc/locale.gen ]]; then
      sed -i "s/^# *\(ru_RU.UTF-8 UTF-8\)/\1/" /etc/locale.gen || true
      grep -q "^ru_RU.UTF-8 UTF-8" /etc/locale.gen || echo "ru_RU.UTF-8 UTF-8" >> /etc/locale.gen
      locale-gen ru_RU.UTF-8 >/dev/null 2>&1 || true
    fi
  elif [[ "$PKG_MGR" == "dnf" ]]; then
    dnf install -y glibc-langpack-ru >/dev/null 2>&1 || true
  fi
  command -v locale >/dev/null 2>&1 && locale -a 2>/dev/null | grep -iqE "^ru_RU\.utf-?8$" || SYS_LOCALE="C.UTF-8"
}

choose_language() {
  if [[ "$LANG_PRE_SELECTED" -eq 1 ]]; then
    SYS_LOCALE="$(map_sys_locale "$UI_LANG")"
    return 0
  fi
  local current="en"
  load_env_safe "$APP_DIR/.env"
  [[ "${UI_LANG:-}" == "ru" || "${UI_LANG:-}" == "en" ]] && current="$UI_LANG"
  echo "1) en — English"
  echo "2) ru — Русский"
  local choice
  choice="$(ask "Language / Язык" "$current")"
  case "$choice" in 2|ru) UI_LANG="ru" ;; *) UI_LANG="en" ;; esac
  SYS_LOCALE="$(map_sys_locale "$UI_LANG")"
}

maybe_wrap_in_screen() {
  [[ "$SCREEN_WRAP_DONE" -eq 1 || -n "${STY:-}" || -n "${TMUX:-}" || ! -r /dev/tty ]] && return 0
  case "$MODE" in
    install|update|localupdate|reconfigure|restore) ;;
    *) [[ "$ACTIVATE_NAVIDROME" -eq 1 ]] || return 0 ;;
  esac
  explain "Screen keeps the installation running if your SSH connection drops." "Screen сохранит процесс установки при обрыве SSH-соединения."
  if ask_yn "Launch in screen to survive SSH disconnects? / Запустить в screen?" "y"; then
    if ! command -v screen >/dev/null 2>&1; then
      case "$PKG_MGR" in
        apt) apt-get update -qq && apt-get install -y screen ;;
        pacman) pacman -Sy --noconfirm --needed screen ;;
        dnf) dnf install -y screen ;;
        *) return 0 ;;
      esac
    fi
    echo "Reconnect: screen -r daily_discovery_install"
    exec screen -S daily_discovery_install bash "$SELF_ABS" "${ORIG_ARGS[@]}" --ui-lang "$UI_LANG" --screen-wrapped
  fi
}

hold_screen_before_exit() {
  if [[ "$SCREEN_WRAP_DONE" -eq 1 && -n "${STY:-}" && -r /dev/tty ]]; then
    echo
    while ! ask_yn "$(t "Exit screen session now?" "Выйти из сессии screen сейчас?")" "n"; do :; done
  fi
}

detect_previous_service_user() {
  PREV_SVC_USER="" PREV_SVC_GROUP=""
  if [[ -f /etc/systemd/system/discovery-web.service ]]; then
    PREV_SVC_USER="$(awk -F= '/^User=/{print $2; exit}' /etc/systemd/system/discovery-web.service | tr -d '[:space:]' || true)"
    PREV_SVC_GROUP="$(awk -F= '/^Group=/{print $2; exit}' /etc/systemd/system/discovery-web.service | tr -d '[:space:]' || true)"
  fi
  if [[ -z "$PREV_SVC_USER" ]]; then load_env_safe "$APP_DIR/.env"; PREV_SVC_USER="${SVC_USER:-}"; fi
  if [[ -n "$PREV_SVC_USER" && -z "$PREV_SVC_GROUP" ]]; then
    PREV_SVC_GROUP="$(id -gn "$PREV_SVC_USER" 2>/dev/null || echo "$PREV_SVC_USER")"
  fi
}

choose_service_user() {
  detect_previous_service_user
  local default_user="${PREV_SVC_USER:-navidrome}"
  id "$default_user" >/dev/null 2>&1 || default_user="www-data"
  id "$default_user" >/dev/null 2>&1 || default_user="root"
  log "$(t 'Service user selection' 'Выбор пользователя службы')"
  explain "Services and file permissions (1775) should run under the same user as Navidrome to avoid permission conflicts." "Службы и права на папки (1775) должны работать от пользователя Navidrome во избежание конфликтов прав доступа."
  local users chosen
  users="$(awk -F: '$3>=100 && $3<65534 {printf "%s ", $1}' /etc/passwd || true)"
  [[ -n "$users" ]] && echo "$(t 'Available users' 'Доступные пользователи'): $users"
  while true; do
    chosen="$(ask "$(t 'Service user' 'Пользователь службы')" "$default_user")"
    chosen="$(printf "%s" "$chosen" | tr -d '[:space:]')"
    [[ -z "$chosen" ]] && continue
    if id "$chosen" >/dev/null 2>&1; then
      SVC_USER="$chosen"; SVC_GROUP="$(id -gn "$SVC_USER")"; break
    fi
    if ask_yn "$(t "Create system user '$chosen'?" "Создать системного пользователя '$chosen'?")" "n"; then
      useradd --system --no-create-home --shell /usr/sbin/nologin "$chosen"
      SVC_USER="$chosen"; SVC_GROUP="$(id -gn "$SVC_USER")"; break
    fi
  done
  [[ -n "$PREV_SVC_USER" && "$PREV_SVC_USER" != "$SVC_USER" ]] && USER_CHANGED=1 || USER_CHANGED=0
  ok "$(t 'User' 'Пользователь'): ${SVC_USER}:${SVC_GROUP}"
}
run_check() {
  detect_previous_service_user
  load_env_safe "$APP_DIR/.env"
  local port="${WEB_PORT:-8765}"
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

  python3 - "${DB_FILE:-$STATE_DIR/daily_discovery.db}" <<'PY' 2>/dev/null || true
import sqlite3, sys, time
from pathlib import Path
p = Path(sys.argv[1])
if not p.exists():
    print(f"SQLite DB: missing ({p})")
else:
    c = sqlite3.connect(str(p))
    print(f"SQLite DB: {p}")
    for tbl in ("users", "mb_cache", "mb_retry_queue", "managed_files", "jobs_queue", "job_files", "web_sessions", "revoked_tokens", "apple_isrc_cache"):
        try:
            cnt = c.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
            print(f"  {tbl}: {cnt}")
        except Exception:
            pass
    try:
        ra = c.execute("SELECT MAX(retry_after) FROM mb_retry_queue").fetchone()[0]
        if ra and float(ra) > time.time():
            print("  MB backoff until:", time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime(float(ra))))
    except Exception:
        pass
PY

  for b in "${YADAL_BIN:-${APP_DIR}/plugins/yadal/yadal}" "${YAMDL_BIN:-${APP_DIR}/plugins/yamdl/yamdl}" "${APP_DIR}/venv/bin/gamdl" "${APP_DIR}/plugins/ytdlp/yt-dlp" "${APP_DIR}/plugins/streamrip/venv/bin/rip" "ffmpeg" "ffprobe" "gpg"; do
    if [[ -x "$b" ]] || command -v "$b" >/dev/null 2>&1; then
      echo "Binary ok: $b"
    else
      echo "Binary missing: $b"
    fi
  done
  if command -v deno >/dev/null 2>&1; then
    echo "JS runtime (deno): $(deno --version 2>/dev/null | head -n1 || echo ok)"
  elif command -v node >/dev/null 2>&1; then
    echo "JS runtime (node): $(node --version 2>/dev/null | head -n1 || echo ok)"
  else
    echo "JS runtime: missing (YouTube via yt-dlp requires deno >= 2.3 or node >= 20)"
  fi
  echo "yt-dlp GPG key: $([[ -f "${APP_DIR}/plugins/ytdlp/ytdlp.gpg" ]] && echo present || echo missing)"
  echo "discovery-ytdlp-update.timer: $(systemctl is-active discovery-ytdlp-update.timer 2>/dev/null || echo inactive)"
  echo "discovery-ytdlp-update.path: $(systemctl is-active discovery-ytdlp-update.path 2>/dev/null || echo inactive)" 
  echo "Maintenance lock: ${DD_MAINT_LOCK:-/var/lock/daily_discovery_maint.lock}"
  if [[ -x "${APP_DIR}/venv/bin/python" ]]; then
    PYTHONPATH="${APP_DIR}" "${APP_DIR}/venv/bin/python" -c "from discovery_modules.storage import probe_music_reflink_support; print('reflink_probe:', probe_music_reflink_support(force=False))" 2>/dev/null || true
  fi
  if [[ -x "${APP_DIR}/venv/bin/python" && -f "${APP_DIR}/plugins/yamdl-native/yamdl_native.py" ]]; then
    "${APP_DIR}/venv/bin/python" - "${APP_DIR}/plugins/yamdl-native/yamdl_native.py" <<'PY_CHK_YN' 2>/dev/null || true
import importlib.util, sys
spec = importlib.util.spec_from_file_location("yn_check", sys.argv[1])
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
print("yamdl_native:", mod.get_capabilities())
PY_CHK_YN
  fi
  if [[ -x "${APP_DIR}/venv/bin/python" && -f "${DB_FILE:-$STATE_DIR/daily_discovery.db}" ]]; then
    runuser -u "$check_user" -- env PYTHONPATH="${APP_DIR}" "${APP_DIR}/venv/bin/python" - <<'PY_CHK_LB' 2>/dev/null || true
from discovery_modules.config import env_str
from discovery_modules.db import get_user, list_users
from discovery_modules.local_auth import is_downloaders_only
if not is_downloaders_only():
    env_tok = bool(env_str("LISTENBRAINZ_TOKEN", ""))
    for row in list_users():
        u = get_user(row["user_id"]) or {}
        if not u.get("service_active") and not u.get("is_admin"):
            continue
        has_tok = bool(u.get("lb_token"))
        st = u.get("lb_token_decrypt_status", "empty")
        print(f"LB token ({u.get('username')}): lb_user={'set' if u.get('lb_user') else 'empty'}, token={'ok' if has_tok else st}")
        if u.get("is_admin") and env_tok and not has_tok:
            print("  [WARN] LISTENBRAINZ_TOKEN is set in .env, but admin lb_token_enc in SQLite is empty/unreadable!")
PY_CHK_LB
  fi

  if ss -tln 2>/dev/null | grep -F ":${port} " >/dev/null; then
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
    if printf "%s" "$old_cron" | grep -qi "no crontab"; then return 0; fi
    warn "Failed to read crontab for ${user}; leaving crontab untouched: ${old_cron}"
    return 1
  fi

  mkdir -p "$BACKUP_ROOT"
  printf "%s\n" "$old_cron" > "${BACKUP_ROOT}/crontab_${user}.$(date +%Y%m%d_%H%M%S).bak"

  local tmp_cron
  tmp_cron="$(mktemp)"
  printf "%s\n" "$old_cron" | grep -vF "${APP_DIR}/daily_discovery.py" > "$tmp_cron" || true
  if [[ -s "$tmp_cron" ]]; then crontab -u "$user" "$tmp_cron"
  else crontab -u "$user" -r 2>/dev/null || true; fi
  rm -f "$tmp_cron"
}

run_remove() {
  if [[ "$EUID" -ne 0 ]]; then err "Run as root: sudo $0 --remove"; exit 1; fi
  detect_previous_service_user
  local target_user="${PREV_SVC_USER:-navidrome}" music_root_hint="not set"
  if [[ -f "$APP_DIR/.env" ]]; then load_env_safe "$APP_DIR/.env"; music_root_hint="${MUSIC_ROOT:-not set}"; fi
  check_music_overlap_with_app_dir || exit 1

  log "Remove Daily Discovery / Удаление Daily Discovery"
  echo "Will be removed / Будет удалено:"
  echo "  - systemd: discovery-web.service, discovery-mb-prefetch.service, discovery-mb-prefetch.timer"
  echo "  - logrotate: /etc/logrotate.d/daily-discovery"
  echo "  - cron: daily_discovery.py for '${target_user}'"
  echo "  - directory: ${APP_DIR} (.env, logs, state, SQLite DB, config, venv, install.sh)"
  echo "  - untouched: music (${music_root_hint}), Nginx configs, backups (${BACKUP_ROOT})"
  echo
  ask_yn "Confirm removal? / Подтвердить удаление?" "n" || { warn "Cancelled / Отменено."; exit 0; }

  systemctl stop discovery-web.service discovery-mb-prefetch.timer discovery-mb-prefetch.service discovery-ytdlp-update.timer discovery-ytdlp-update.path discovery-ytdlp-update.service discovery-ytdlp-trigger.service 2>/dev/null || true
  systemctl disable discovery-web.service discovery-mb-prefetch.timer discovery-ytdlp-update.timer discovery-ytdlp-update.path 2>/dev/null || true
  rm -f /etc/systemd/system/discovery-web.service /etc/systemd/system/discovery-mb-prefetch.service /etc/systemd/system/discovery-mb-prefetch.timer /etc/systemd/system/discovery-ytdlp-update.service /etc/systemd/system/discovery-ytdlp-update.timer /etc/systemd/system/discovery-ytdlp-update.path /etc/systemd/system/discovery-ytdlp-trigger.service /etc/logrotate.d/daily-discovery
  systemctl daemon-reload
  remove_project_cron_for_user "$target_user" || true
  rm -rf "$APP_DIR" /tmp/daily_discovery.lock

  if [[ -f /usr/local/bin/yadal ]] && ask_yn "Remove /usr/local/bin/yadal? / Удалить бинарник yadal?" "n"; then rm -f /usr/local/bin/yadal; fi
  if [[ -f /usr/local/bin/yamdl ]] && ask_yn "Remove /usr/local/bin/yamdl? / Удалить бинарник yamdl?" "n"; then rm -f /usr/local/bin/yamdl; fi

  ok "Removed / Удалено. If you added an Nginx block, remove '# --- Daily Discovery BEGIN ---' ... '# --- Daily Discovery END ---' and ${RATELIMIT_CONF}, then run 'sudo nginx -t && sudo systemctl reload nginx'."
  exit 0
}

fetch_github_update_src() {
  local tmp_dir; tmp_dir="$(mktemp -d)"; TMP_FETCH_DIR="$tmp_dir"
  log "$(t "Fetching updates from GitHub (${REPO_URL})" "Загрузка обновлений с GitHub (${REPO_URL})")"
  if command -v git >/dev/null 2>&1 && git clone --depth 1 "${REPO_URL}.git" "$tmp_dir/repo" >/dev/null 2>&1; then
    SRC_DIR="$tmp_dir/repo"; ok "$(t "Downloaded latest sources via git" "Исходники загружены через git")"; return 0
  fi
  if curl --proto '=https' --tlsv1.2 -fsSL "${REPO_URL}/archive/refs/heads/main.tar.gz" -o "$tmp_dir/main.tar.gz" && tar -xzf "$tmp_dir/main.tar.gz" -C "$tmp_dir" && [[ -d "$tmp_dir/DailyDiscoveryNavidrome-main" ]]; then
    SRC_DIR="$tmp_dir/DailyDiscoveryNavidrome-main"; ok "$(t "Downloaded latest sources via archive" "Исходники загружены архивом")"; return 0
  fi
  err "$(t "Failed to fetch updates from GitHub" "Не удалось загрузить обновления с GitHub")"; return 1
}

check_listenbrainz_token() {
  local lb_token="$1"
  [[ -z "$lb_token" ]] && return 0
  local tmp_json http_code valid
  tmp_json="$(mktemp)"
  http_code="$(printf 'Authorization: Token %s\n' "$lb_token" | curl --proto '=https' --tlsv1.2 -s -o "$tmp_json" -w '%{http_code}' -H @- "https://api.listenbrainz.org/1/validate-token" || echo 000)"
  valid="$(python3 -c 'import json,sys; print("1" if json.load(open(sys.argv[1])).get("valid") else "0")' "$tmp_json" 2>/dev/null || echo 0)"
  rm -f "$tmp_json"
  if [[ "$http_code" == "200" && "$valid" == "1" ]]; then ok "$(t "ListenBrainz token verified" "Токен ListenBrainz подтверждён")"; return 0; fi
  warn "$(t "ListenBrainz token check failed (HTTP $http_code)" "Проверка токена ListenBrainz не прошла (HTTP $http_code)")"; return 1
}

sync_yadal_session_file() {
  local src_session="$1"
  local targets=("$APP_DIR/config/yadal/session.json" "$APP_DIR/config/yadal/.local/share/yadal/session.json" "$APP_DIR/config_single/yadal/session.json" "$APP_DIR/config_album/yadal/session.json")
  local dst
  for dst in "${targets[@]}"; do
    mkdir -p "$(dirname "$dst")"
    if [[ "$(readlink -f "$src_session")" != "$(readlink -f "$dst" 2>/dev/null || echo "$dst")" ]]; then cp -f "$src_session" "$dst"; fi
    chown "$SVC_USER:$SVC_GROUP" "$dst"; chmod 0600 "$dst"
  done
}

detect_tidal_country_from_session() {
  local session_path="${1:-}" p
  if [[ -z "$session_path" ]]; then
    for p in "$APP_DIR/config/yadal/session.json" "$APP_DIR/config/yadal/.local/share/yadal/session.json" "$APP_DIR/config_single/yadal/session.json" "$APP_DIR/config_album/yadal/session.json"; do
      [[ -s "$p" ]] && session_path="$p" && break
    done
  fi
  [[ -s "$session_path" ]] || return 1
  local country
  country="$(python3 - "$session_path" <<'PY' 2>/dev/null
import json, re, sys
from pathlib import Path
def find_cc(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k.lower() in ("country_code", "countrycode") and isinstance(v, str) and re.fullmatch(r"[A-Za-z]{2}", v.strip()):
                return v.strip().upper()
        for v in obj.values():
            res = find_cc(v)
            if res: return res
    elif isinstance(obj, list):
        for item in obj:
            res = find_cc(item)
            if res: return res
    return ""
try:
    print(find_cc(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8", errors="replace"))))
except Exception:
    pass
PY
)" || country=""
  if [[ -n "$country" ]]; then
    DETECTED_TIDAL_COUNTRY="$country"; TIDAL_COUNTRY="$country"; export TIDAL_COUNTRY
    ok "$(t "Detected TIDAL country from session: $TIDAL_COUNTRY" "Определён регион TIDAL из сессии: $TIDAL_COUNTRY")"
    return 0
  fi
  return 1
}

check_yadal_sessions() {
  local targets=("$APP_DIR/config/yadal/.local/share/yadal/session.json" "$APP_DIR/config/yadal/session.json" "$APP_DIR/config_single/yadal/session.json" "$APP_DIR/config_album/yadal/session.json")
  local found="" p
  for p in "${targets[@]}"; do [[ -s "$p" ]] && found="$p" && break; done
  [[ -z "$found" ]] && return 1
  sync_yadal_session_file "$found"
  detect_tidal_country_from_session "$found" || true
  ok "$(t "TIDAL session.json found ($found)" "Найден TIDAL session.json ($found)")"
  return 0
}

print_session_instructions() {
  echo
  warn "$(t "Installation continues without TIDAL session.json." "Установка продолжается без TIDAL session.json.")"
  echo "$(t "How to obtain session.json later:" "Как получить session.json позже:")"
  echo "  1) $(t "Use Web UI -> Downloaders Auth tab (per-user interactive PKCE)" "Используйте веб-панель -> вкладка «Загрузчики» (PKCE для каждого пользователя)")"
  echo "  2) $(t "Or run CLI: sudo ${APP_DIR}/install.sh --reniew-session" "Или через CLI: sudo ${APP_DIR}/install.sh --reniew-session")"
}

test_yadal_session_file() {
  local session_path="$1" tmp_out tmp_log ok_auth=0
  tmp_out="$(mktemp -d)"; tmp_log="$(mktemp)"; chown "$SVC_USER:$SVC_GROUP" "$tmp_out"
  set +e
  run_as_svc env HOME="$APP_DIR/config/yadal" XDG_CONFIG_HOME="$APP_DIR/config_single" XDG_CACHE_HOME="$APP_DIR/config/yadal/.cache" \
    "$YADAL_BIN_SELECTED" download --session-file "$session_path" --output "$tmp_out" https://tidal.com/track/437468401 >"$tmp_log" 2>&1
  set -e
  grep -qE "token refreshed successfully|logged in as:|using token from session file" "$tmp_log" && ok_auth=1
  rm -rf "$tmp_out" "$tmp_log"
  if [[ "$ok_auth" -eq 1 ]]; then ok "$(t "Session check passed" "Проверка сессии пройдена")"; return 0; fi
  warn "$(t "Check your account, active subscription, internet connection, and access to TIDAL." "Проверьте учётную запись, подписку, интернет и доступ к TIDAL.")"
  return 1
}

encrypt_and_purge_plaintext_yadal_sessions() {
  local overwrite_existing="${1:-0}"
  [[ -x "$APP_DIR/venv/bin/python" ]] || return 0
  local found="" p
  local targets=("$APP_DIR/config/yadal/.local/share/yadal/session.json" "$APP_DIR/config/yadal/session.json" "$APP_DIR/config_single/yadal/session.json" "$APP_DIR/config_album/yadal/session.json")
  for p in "${targets[@]}"; do
    [[ -s "$p" ]] && found="$p" && break
  done
  [[ -n "$found" ]] || return 0
  local enc_rc=0
  set +e
  run_as_svc env PYTHONPATH="$APP_DIR" "$APP_DIR/venv/bin/python" - "$found" "$overwrite_existing" "${ND_USER:-${LOCAL_ADMIN_USER:-}}" <<'PY_YADAL_V3'
import json, sys
from pathlib import Path
from discovery_modules.db import get_user, init_db, list_users
from discovery_modules.security import get_user_state_dir_by_id, read_encrypted_bytes_v3, write_encrypted_bytes_v3

src_p = Path(sys.argv[1])
overwrite = (sys.argv[2] == "1")
preferred_user = (sys.argv[3] if len(sys.argv) > 3 else "").strip()
raw = src_p.read_bytes()
doc = json.loads(raw.decode("utf-8", errors="strict"))
if not isinstance(doc, dict) or not doc:
    sys.exit(2)

init_db()
uid = ""
if preferred_user:
    u = get_user(preferred_user)
    if u and u.get("user_id"):
        uid = str(u["user_id"])
if not uid:
    for row in list_users():
        if row.get("is_admin") and row.get("user_id"):
            uid = str(row["user_id"])
            break
if not uid:
    sys.exit(3)

enc_p = get_user_state_dir_by_id(uid) / "yadal_session.enc"
if enc_p.is_file() and enc_p.stat().st_size > 10 and not overwrite:
    existing = read_encrypted_bytes_v3(enc_p, user_id=uid)
    if existing:
        print(f"kept:{uid}")
        sys.exit(0)

write_encrypted_bytes_v3(enc_p, raw, user_id=uid)
if read_encrypted_bytes_v3(enc_p, user_id=uid) != raw:
    sys.exit(4)
print(f"encrypted:{uid}")
PY_YADAL_V3
  enc_rc=$?
  set -e
  if [[ "$enc_rc" -eq 0 ]]; then
    for p in "${targets[@]}"; do
      rm -f "$p"
    done
    ok "$(t 'TIDAL session encrypted into state/users/id_<uid>/yadal_session.enc; plaintext copies removed.' 'Сессия TIDAL зашифрована в state/users/id_<uid>/yadal_session.enc; открытые копии удалены.')"
  elif [[ "$enc_rc" -eq 3 ]]; then
    warn "$(t 'Admin user not in DB yet; plaintext session.json kept temporarily until DB sync.' 'Админ ещё не создан в БД; открытый session.json временно сохранён до синхронизации БД.')"
  else
    warn "$(t "Failed to encrypt session.json to v3 state (rc=$enc_rc); plaintext kept for safety." "Не удалось зашифровать session.json в v3-хранилище (rc=$enc_rc); файл сохранён.")"
  fi
}

sync_admin_lb_from_env_if_missing() {
  [[ -x "$APP_DIR/venv/bin/python" ]] || return 0
  run_as_svc env PYTHONPATH="$APP_DIR" "$APP_DIR/venv/bin/python" - "${ND_USER:-}" <<'PY_SYNC_LB' || true
import sys
from discovery_modules.config import env_str
from discovery_modules.db import get_user, list_users, update_user_profile
from discovery_modules.local_auth import is_downloaders_only

if is_downloaders_only():
    sys.exit(0)
env_u = env_str("LISTENBRAINZ_USER", "")
env_t = env_str("LISTENBRAINZ_TOKEN", "")
if not (env_u or env_t):
    sys.exit(0)
preferred = (sys.argv[1] if len(sys.argv) > 1 else "").strip()
target = get_user(preferred) if preferred else None
if not target:
    for row in list_users():
        if row.get("is_admin"):
            target = get_user(row["user_id"])
            break
if not target:
    sys.exit(0)
kwargs = {}
if env_u and not (target.get("lb_user") or "").strip():
    kwargs["lb_user"] = env_u
if env_t and not (target.get("lb_token") or "").strip() and target.get("lb_token_decrypt_status") == "empty":
    kwargs["lb_token"] = env_t
if kwargs:
    update_user_profile(target["user_id"], **kwargs)
    print(f"[OK] Backfilled missing ListenBrainz settings from .env for admin '{target.get('username')}'")
PY_SYNC_LB
}

run_renew_session_menu() {
  if [[ -z "$YADAL_BIN_SELECTED" || ! -x "$YADAL_BIN_SELECTED" ]]; then
    if command -v yadal >/dev/null 2>&1; then YADAL_BIN_SELECTED="$(command -v yadal)"
    else warn "$(t "yadal binary not found" "Бинарник yadal не найден")"; print_session_instructions; return 1; fi
  fi
  security_warn "Plaintext session.json will be encrypted into state/ (overwriting existing encrypted session) and removed from disk." \
                "Открытый session.json будет зашифрован в state/ (с перезаписью текущей зашифрованной сессии) и удалён с диска."
  echo "  1) $(t "Interactive TIDAL PKCE authorization" "Авторизоваться в TIDAL в интерактивном режиме (PKCE)")"
  echo "  2) $(t "Specify existing session.json and test" "Указать существующий session.json и проверить")"
  local ch; ch="$(ask "$(t "Choice [1-2]" "Выбор [1-2]")" "1")"
  case "$ch" in
    2)
      local src_file
      while true; do
        src_file="$(ask_file "$(t "Path to existing session.json" "Путь к существующему session.json")" "$APP_DIR/config/yadal/session.json")"
        [[ -s "$src_file" ]] && break
        warn "$(t "File not found or empty: $src_file" "Файл не найден или пуст: $src_file")"
        ask_yn "$(t "Retry path?" "Повторить ввод пути?")" "y" || { print_session_instructions; return 1; }
      done
      if test_yadal_session_file "$src_file"; then
        sync_yadal_session_file "$src_file"
        detect_tidal_country_from_session "$src_file" || true
        return 0
      else
        print_session_instructions
        return 1
      fi ;;
    *)
      local tmp_out; tmp_out="$(mktemp -d)"; chown "$SVC_USER:$SVC_GROUP" "$tmp_out"
      log "$(t "Interactive TIDAL PKCE Authorization" "Интерактивная PKCE-авторизация TIDAL")"
      if [[ -r /dev/tty ]]; then
        set +e
        run_as_svc env HOME="$APP_DIR/config/yadal" XDG_CONFIG_HOME="$APP_DIR/config_single" XDG_CACHE_HOME="$APP_DIR/config/yadal/.cache" \
          "$YADAL_BIN_SELECTED" download --output "$tmp_out" https://tidal.com/track/437468401 < /dev/tty
        set -e
      fi
      rm -rf "$tmp_out"
      if check_yadal_sessions; then
        return 0
      else
        print_session_instructions
        return 1
      fi ;;
  esac
}

run_yadal_pkce_auth() {
  if [[ -z "$YADAL_BIN_SELECTED" || ! -x "$YADAL_BIN_SELECTED" ]]; then
    if command -v yadal >/dev/null 2>&1; then YADAL_BIN_SELECTED="$(command -v yadal)"
    else warn "$(t "yadal binary not found; skipping PKCE login" "Бинарник yadal не найден; пропуск PKCE")"; print_session_instructions; return 0; fi
  fi
  if check_yadal_sessions; then
    ask_yn "$(t "Re-run interactive TIDAL PKCE login anyway?" "Повторить интерактивный PKCE-вход в TIDAL?")" "n" || return 0
  else
    warn "$(t "No TIDAL session.json found" "Файл session.json не найден")"
    explain "TIDAL PKCE session allows downloading tracks via authenticated TIDAL API." "PKCE-сессия TIDAL нужна для поиска и скачивания треков через TIDAL API."
    security_warn "OAuth tokens are encrypted at rest; your TIDAL password is entered only on TIDAL's official login page." "OAuth-токены шифруются при хранении; пароль TIDAL вводится только на официальной странице входа TIDAL."
    ask_yn "$(t "Run interactive TIDAL PKCE login now?" "Выполнить интерактивный PKCE-вход в TIDAL сейчас?")" "y" || { print_session_instructions; return 0; }
  fi
  local tmp_out; tmp_out="$(mktemp -d)"; chown "$SVC_USER:$SVC_GROUP" "$tmp_out"
  if [[ -r /dev/tty ]]; then
    set +e
    run_as_svc env HOME="$APP_DIR/config/yadal" XDG_CONFIG_HOME="$APP_DIR/config_single" XDG_CACHE_HOME="$APP_DIR/config/yadal/.cache" \
      "$YADAL_BIN_SELECTED" download --output "$tmp_out" https://tidal.com/track/437468401 < /dev/tty
    set -e
  fi
  rm -rf "$tmp_out"
  check_yadal_sessions || print_session_instructions
}

confirm_providers_disclaimer() {
  [[ "$PROVIDERS_DISCLAIMER_ACCEPTED" -eq 1 ]] && return 0
  echo
  printf "\033[1;33m========================================================================\033[0m\n" >&2
  if [[ "$UI_LANG" == "ru" ]]; then
    cat >&2 <<'DISCRU'
ВАЖНОЕ ПРЕДУПРЕЖДЕНИЕ О ПРАВИЛАХ СЕРВИСОВ И РИСКАХ ДЛЯ АККАУНТОВ

Наше ПО (Daily Discovery) НЕ является средством обхода DRM, систем защиты
или нарушителем пользовательских соглашений (ToS). Это self-hosted система
управления плейлистами/библиотекой с опциональной поддержкой внешних
модулей-адаптеров (yadal, yamdl, gamdl, streamrip, yt-dlp).

Подключение внешних сервисов (TIDAL, Яндекс.Музыка, Apple Music, Deezer, Qobuz, YouTube/SoundCloud/Bandcamp) через
неофициальные клиенты МОЖЕТ НАРУШАТЬ условия использования этих сервисов
или применимое законодательство.

Возможные риски для учётных записей:
  • отзыв токенов/сессий, ограничения частоты запросов (rate-limit) или IP;
  • временная или постоянная блокировка аккаунта в соответствующем сервисе
    (для Яндекс.Музыки — потенциальный риск для связанного Яндекс ID;
     для Apple Music — риск для Apple Account и лимит устройств до 90 дней).

Рекомендация: по возможности используйте отдельные (второстепенные) аккаунты.
Ответственность за настройку и соблюдение правил сервисов лежит на пользователе.
DISCRU
  else
    cat >&2 <<'DISCEN'
IMPORTANT NOTICE REGARDING SERVICE TERMS & ACCOUNT RISKS

This software (Daily Discovery) is NOT a DRM circumvention tool, protection
bypass utility, or Terms-of-Service violator. It is a self-hosted playlist and
library manager with optional support for external provider adapters
(yadal, yamdl, gamdl, streamrip, yt-dlp).

Connecting external services (TIDAL, Yandex Music, Apple Music, Deezer, Qobuz, YouTube/SoundCloud/Bandcamp) via third-party
clients MAY VIOLATE those services' Terms of Service or applicable local laws.

Possible account risks include:
  • token/session revocation, rate limits, or IP restrictions;
  • temporary or permanent suspension of the service account
    (for Yandex Music — potential impact on linked Yandex ID;
     for Apple Music — impact on Apple Account and 90-day device limits).

Recommendation: where possible, consider using separate/secondary accounts.
The user assumes sole responsibility for compliance with service terms and laws.
DISCEN
  fi
  printf "\033[1;33m========================================================================\033[0m\n" >&2
  if ask_yn "$(t 'I understand these risks and wish to proceed with optional provider setup?' 'Я понимаю возможные риски и хочу продолжить настройку опциональных загрузчиков?')" "n"; then
    PROVIDERS_DISCLAIMER_ACCEPTED=1
    return 0
  fi
  warn "$(t 'Optional downloader installation skipped by user.' 'Установка опциональных загрузчиков пропущена пользователем.')"
  return 1
}

prompt_local_admin_auth() {
  log "$(t 'Built-in local admin account (downloaders-only mode)' 'Встроенная локальная учётная запись администратора (режим «только загрузчики»)')"
  explain "Password is stored ONLY as a salted scrypt hash in SQLite (local_auth), never in plaintext or .env." "Пароль сохраняется ТОЛЬКО в виде scrypt-хеша с солью в SQLite (local_auth), никогда в открытом виде или .env."
  local adm_u adm_p1 adm_p2
  while true; do
    adm_u="$(ask "$(t 'Local admin username' 'Логин локального администратора')" "admin")"
    adm_u="$(trim_spaces "$adm_u")"
    if [[ -z "$adm_u" || "$adm_u" == *" "* || "$adm_u" == *".."* ]]; then
      warn "$(t 'Invalid username' 'Недопустимое имя пользователя')"
      continue
    fi
    adm_p1="$(ask_secret "$(t 'Local admin password (min 8 chars)' 'Пароль локального администратора (мин. 8 символов)')" "")"
    if [[ ${#adm_p1} -lt 8 ]]; then
      warn "$(t 'Password must be at least 8 characters' 'Пароль должен содержать минимум 8 символов')"
      continue
    fi
    adm_p2="$(ask_secret "$(t 'Confirm password' 'Подтвердите пароль')" "")"
    if [[ "$adm_p1" != "$adm_p2" ]]; then
      warn "$(t 'Passwords do not match' 'Пароли не совпадают')"
      continue
    fi
    break
  done
  printf '%s\n%s\n' "$adm_u" "$adm_p1" | run_as_svc env PYTHONPATH="$APP_DIR" "$APP_DIR/venv/bin/python" -c '
import sys
from discovery_modules.db import init_db
from discovery_modules.local_auth import upsert_local_user
lines = sys.stdin.read().splitlines()
u, p = lines[0], lines[1]
init_db()
upsert_local_user(u, p, is_admin=True, must_change=False)
'
  unset adm_p1 adm_p2 || true
  export LOCAL_ADMIN_USER="$adm_u"
  ok "$(t "Local admin account '$adm_u' saved (scrypt hash)." "Локальный администратор '$adm_u' сохранён (scrypt-хеш).")"
}

collect_env_downloaders_only() {
  local current_svc_user="$SVC_USER" chosen_lang="$UI_LANG"
  load_env_safe "$APP_DIR/.env"
  SVC_USER="$current_svc_user"; UI_LANG="$chosen_lang"
  [[ -n "$DETECTED_TIDAL_COUNTRY" ]] && TIDAL_COUNTRY="$DETECTED_TIDAL_COUNTRY"

  explain "Localhost port for the FastAPI Web UI (proxied via Nginx)." "Локальный порт веб-панели FastAPI (проксируется через Nginx)."
  local web_port; web_port="$(ask "Web UI port" "${WEB_PORT:-8765}")"
  local ua_url; ua_url="$(ask "$(t 'Public Site URL (optional, for Nginx/pairing)' 'Публичный URL сайта (опционально, для Nginx/pairing)')" "${SITE_URL:-https://example.com}")"
  SITE_URL_INPUT="$(normalize_dir_path "$ua_url")"

  local nc_enabled="0" nc_occ="" nc_user="${NEXTCLOUD_USER:-}" nc_music="${NC_PATH_MUSIC:-}" nc_disc="${NC_PATH_DISCOVERY:-}" nc_var="${NC_PATH_VARIOUS:-}" nc_var_alb="${NC_PATH_VARIOUS_ALBUMS:-}"
  local nc_default="n"; [[ "${NEXTCLOUD_ENABLED:-0}" == "1" ]] && nc_default="y"
  if ask_yn "$(t 'Enable Nextcloud occ scan?' 'Включить сканирование Nextcloud (occ)?')" "$nc_default"; then
    nc_enabled="1"
    local nc_def="${NEXTCLOUD_OCC_CMD:-php /var/www/nextcloud/occ}"
    if command -v docker >/dev/null 2>&1; then
      local nc_c; nc_c="$(docker ps --format '{{.Names}}' 2>/dev/null | grep -i nextcloud | head -n1 || true)"
      if [[ -n "$nc_c" && -z "${NEXTCLOUD_OCC_CMD:-}" ]]; then nc_def="docker exec -u www-data ${nc_c} php /var/www/html/occ"; fi
    fi
    nc_occ="$(ask "occ command" "$nc_def")"
    nc_user="$(ask "Nextcloud user" "${NEXTCLOUD_USER:-admin}")"
    nc_music="$(ask_dir "Nextcloud path for music" "$nc_music")"
    nc_disc="$(ask_dir "Nextcloud path for DailyDiscovery" "$nc_disc")"
    nc_var="$(ask_dir "Nextcloud path for Various" "$nc_var")"
    nc_var_alb="$(ask_dir "Nextcloud path for Various Albums" "$nc_var_alb")"
  fi

  local music_root discovery_dir various_dir various_albums_dir
  music_root="$(ask_dir "$(t 'Music library directory' 'Директория с музыкальной библиотекой')" "${MUSIC_ROOT:-/srv/music}")"
  discovery_dir="$(ask_dir "$(t 'DailyDiscovery directory (required for storage check)' 'Директория DailyDiscovery (для структуры папок)')" "${DISCOVERY_DIR:-${music_root}/DailyDiscovery}")"
  various_dir="$(ask_dir "$(t 'Various directory' 'Директория Various')" "${VARIOUS_DIR:-${music_root}/Various}")"
  various_albums_dir="$(ask_dir "$(t 'Various Albums directory' 'Директория Various Albums')" "${VARIOUS_ALBUMS_DIR:-${music_root}/Various Albums}")"

  local audio_quality; audio_quality="$(choose_yadal_quality "${YADAL_QUALITY:-hi-res}")"
  naming_menu "$audio_quality"

  export SVC_USER UI_LANG LANG="$SYS_LOCALE" LC_ALL="$SYS_LOCALE"
  export APP_MODE="downloaders_only" LOCAL_SESSION_TTL_HOURS="${LOCAL_SESSION_TTL_HOURS:-168}"
  export STATE_DIR="$STATE_DIR" DB_FILE="$STATE_DIR/daily_discovery.db"
  export LOGS_DIR="$LOGS_DIR" LOG_FILE="$APP_LOG_FILE"
  export SITE_URL="$SITE_URL_INPUT" WEB_PORT="$web_port"
  export YADAL_BIN="$YADAL_BIN_SELECTED" YADAL_INSTALL_SOURCE="$YADAL_INSTALL_SOURCE" YADAL_QUALITY="$audio_quality" TIDAL_COUNTRY="${TIDAL_COUNTRY:-US}"
  export YAMDL_BIN="$YAMDL_BIN_SELECTED" GAMDL_ENABLED="$GAMDL_ENABLED_VAL"
  export NEXTCLOUD_ENABLED="$nc_enabled" NEXTCLOUD_OCC_CMD="$nc_occ" NEXTCLOUD_USER="$nc_user"
  export NC_PATH_MUSIC="$nc_music" NC_PATH_DISCOVERY="$nc_disc" NC_PATH_VARIOUS="$nc_var" NC_PATH_VARIOUS_ALBUMS="$nc_var_alb"
  export MUSIC_ROOT="$music_root" DISCOVERY_DIR="$discovery_dir" VARIOUS_DIR="$various_dir" VARIOUS_ALBUMS_DIR="$various_albums_dir"

  write_env_file "$APP_DIR/.env" "1"
  chown "$SVC_USER:$SVC_GROUP" "$APP_DIR/.env"; chmod 0600 "$APP_DIR/.env"
  configure_nginx_flow "$web_port"
}

sync_local_admin_storage_from_env() {
  local admin_u="${1:-admin}"
  run_as_svc env PYTHONPATH="$APP_DIR" "$APP_DIR/venv/bin/python" - "$admin_u" <<'PY_SYNC_ST'
import sys
from discovery_modules.db import init_db, set_setting, upsert_user_storage, ensure_user
from discovery_modules.config import env_str
from discovery_modules.storage import confirm_and_setup_user_storage
init_db()
u = sys.argv[1]
ensure_user(u, is_admin=True, sso_enabled=True)
mr = env_str("MUSIC_ROOT", "/srv/music")
dd = env_str("DISCOVERY_DIR", f"{mr}/DailyDiscovery")
vd = env_str("VARIOUS_DIR", f"{mr}/Various")
vad = env_str("VARIOUS_ALBUMS_DIR", f"{mr}/Various Albums")
nc_en = env_str("NEXTCLOUD_ENABLED", "0") == "1"
nc_cmd = env_str("NEXTCLOUD_OCC_CMD", "")
if nc_cmd:
    set_setting("global_nc_enabled", "1" if nc_en else "0")
    set_setting("global_nc_occ_cmd", nc_cmd)
ok, msg = confirm_and_setup_user_storage(
    u, music_root=mr, discovery_dir=dd, various_dir=vd, various_albums_dir=vad,
    nextcloud_enabled=nc_en, nc_occ_profile="",
    nc_path_music=env_str("NC_PATH_MUSIC", ""),
    nc_path_discovery=env_str("NC_PATH_DISCOVERY", ""),
    nc_path_various=env_str("NC_PATH_VARIOUS", ""),
    nc_path_various_albums=env_str("NC_PATH_VARIOUS_ALBUMS", ""),
)
if not ok:
    print(f"[WARN] Storage setup incomplete: {msg}")
    upsert_user_storage(u, music_root=mr, discovery_dir=dd, various_dir=vd, various_albums_dir=vad,
                        nextcloud_enabled=1 if nc_en else 0, dirs_confirmed=0)
PY_SYNC_ST
}

verify_file_sha256sums() {
  local sum_file="$1" target_file="$2" expected="" actual="" base_name=""
  base_name="$(basename "$target_file")"
  [[ -s "$sum_file" && -s "$target_file" ]] || return 1
  expected="$(awk -v f="$base_name" 'NF==2 {n=$2; sub(/^\*/,"",n); sub(/^.*\//,"",n); if(n==f){print tolower($1); exit}}' "$sum_file" 2>/dev/null || true)"
  if [[ -z "$expected" || ! "$expected" =~ ^[0-9a-f]{64}$ ]]; then
    warn "$(t "Entry for $base_name not found in SHA256SUMS" "Запись для $base_name не найдена в SHA256SUMS")"
    return 1
  fi
  actual="$(sha256sum "$target_file" | awk '{print tolower($1)}')"
  if [[ "$actual" != "$expected" ]]; then
    err "$(t "SHA256 mismatch for $base_name! Expected=$expected Actual=$actual" "Несовпадение SHA256 для $base_name! Ожидалось=$expected Получено=$actual")"
    return 1
  fi
  ok "$(t "SHA256 verified for $base_name" "Контрольная сумма SHA256 подтверждена для $base_name")"
  return 0
}

cargo_install_yadal_ref() {
  local suggested="${1:-$YADAL_PINNED_REV}" force_flag="${2:-0}" chosen=""
  local -a ref_args=()
  echo >&2
  explain "Default is the verified commit (${YADAL_PINNED_REV:0:12}). You may also enter a release tag (e.g. v0.1.0), full/short commit SHA, or 'latest' (HEAD, at your own risk)." \
          "По умолчанию собирается проверенный коммит (${YADAL_PINNED_REV:0:12}). Можно указать тег релиза, SHA коммита или 'latest' (свежий HEAD на свой риск)."
  while true; do
    chosen="$(ask "$(t 'yadal git ref [SHA / tag / latest]' 'Git ref для yadal [SHA / тег / latest]')" "$suggested")"
    chosen="$(trim_spaces "$chosen")"
    [[ -z "$chosen" ]] && chosen="$YADAL_PINNED_REV"
    if [[ "$chosen" == "latest" || "$chosen" == "HEAD" ]]; then
      security_warn "Building unpinned HEAD from codeberg.org/tomkoid/yadal — verify compatibility & supply-chain risk!" \
                    "Сборка незакреплённого HEAD из codeberg.org/tomkoid/yadal — проверьте совместимость и риски!"
      ask_yn "$(t 'Proceed with unpinned HEAD?' 'Продолжить сборку свежего HEAD?')" "n" || continue
      ref_args=()
      break
    elif [[ "$chosen" =~ ^[0-9a-fA-F]{7,40}$ ]]; then
      ref_args=(--rev "$chosen")
      break
    elif [[ "$chosen" =~ ^[A-Za-z0-9._-]+$ ]]; then
      ref_args=(--tag "$chosen")
      break
    else
      warn "$(t 'Invalid git ref format. Use SHA, tag, or latest.' 'Неверный формат ref. Укажите SHA, тег или latest.')"
    fi
  done
  local -a cmd=(cargo install --git https://codeberg.org/tomkoid/yadal "${ref_args[@]}" --locked)
  [[ "$force_flag" -eq 1 ]] && cmd+=(--force)
  ok "$(t "Building yadal (ref: $chosen)..." "Сборка yadal (ref: $chosen)...")"
  CARGO_PROFILE_RELEASE_DEBUG=0 CARGO_INCREMENTAL=0 "${cmd[@]}"
}

ensure_curl_installed() {
  if command -v curl >/dev/null 2>&1; then
    return 0
  fi
  log "$(t 'Installing curl...' 'Установка curl...')"
  case "$PKG_MGR" in
    apt)    apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y curl || warn "Failed to install curl via apt" ;;
    dnf)    dnf install -y curl || warn "Failed to install curl via dnf" ;;
    pacman) pacman -Sy --noconfirm --needed curl || warn "Failed to install curl via pacman" ;;
    *)      warn "$(t 'Please install curl manually.' 'Установите curl вручную.')" ;;
  esac
}

ensure_ffmpeg_installed() {
  if command -v ffmpeg >/dev/null 2>&1 && command -v ffprobe >/dev/null 2>&1; then
    return 0
  fi
  log "$(t 'Installing ffmpeg (includes ffprobe for mandatory audio stream verification)...' 'Установка ffmpeg (включает ffprobe для обязательной проверки аудиопотоков)...')"
  case "$PKG_MGR" in
    apt)    apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y ffmpeg || warn "Failed to install ffmpeg via apt" ;;
    dnf)    dnf install -y ffmpeg || warn "Failed to install ffmpeg via dnf" ;;
    pacman) pacman -Sy --noconfirm --needed ffmpeg || warn "Failed to install ffmpeg via pacman" ;;
    *)      warn "$(t 'Please install ffmpeg/ffprobe manually.' 'Установите ffmpeg/ffprobe вручную.')" ;;
  esac
}

ensure_yamdl_native_runtime_deps() {
  local plugin_py="${1:-$APP_DIR/plugins/yamdl-native/yamdl_native.py}"
  if [[ -x "$APP_DIR/venv/bin/pip" ]]; then
    if ! "$APP_DIR/venv/bin/python" - <<'PY_YM_VER' 2>/dev/null
import importlib.metadata as m, re, sys
v = m.version("yandex-music")
raw_nums = tuple(int(x) for x in re.findall(r"\d+", v)[:3])
nums = (raw_nums + (0, 0, 0))[:3]
sys.exit(0 if nums >= (3, 2, 0) else 1)
PY_YM_VER
    then
      log "$(t 'Upgrading yandex-music[crypto]>=3.2.0 in venv for yamdl_native...' 'Обновление yandex-music[crypto]>=3.2.0 в venv для yamdl_native...')"
      "$APP_DIR/venv/bin/pip" install --no-input -U "yandex-music[crypto]>=3.2.0" || true
    fi
  fi
  ensure_ffmpeg_installed
  if [[ -x "$APP_DIR/venv/bin/python" && -f "$plugin_py" ]]; then
    "$APP_DIR/venv/bin/python" - "$plugin_py" <<'PY_NP_CAPS_CHK' || warn "$(t 'yamdl_native capability check reported not ready; yamdl CLI fallback remains active.' 'Проверка готовности yamdl_native выявила недостающие зависимости; останется fallback на yamdl CLI.')"
import importlib.util, sys
spec = importlib.util.spec_from_file_location("yn_cap_chk", sys.argv[1])
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
caps = mod.get_capabilities()
print("[INFO] yamdl_native capabilities:", caps)
if not caps.get("ready"):
    sys.exit(1)
PY_NP_CAPS_CHK
  fi
}

acquire_yamdl_native_plugin() {
  local plugin_dir="$APP_DIR/plugins/yamdl-native"
  local plugin_py="$plugin_dir/yamdl_native.py"
  local plugin_man="$plugin_dir/manifest.json"
  local cur_ver="" cur_norm="" latest_tag="" latest_norm="" repo_slug="" is_installed=0

  if [[ -f "$plugin_py" ]]; then
    is_installed=1
    cur_ver="$(python3 - "$plugin_man" "$plugin_py" <<'PY_YN_VER' 2>/dev/null
import json, re, sys
from pathlib import Path
man_p, py_p = Path(sys.argv[1]), Path(sys.argv[2])
if man_p.is_file():
    try:
        v = str(json.loads(man_p.read_text(encoding="utf-8")).get("plugin_version") or "").strip()
        if v:
            print(v)
            raise SystemExit(0)
    except Exception:
        pass
if py_p.is_file():
    m = re.search(r'^\s*PLUGIN_VERSION\s*=\s*["\']([^"\']+)["\']', py_p.read_text(encoding="utf-8", errors="replace"), re.M)
    if m:
        print(m.group(1).strip())
PY_YN_VER
)" || cur_ver=""
  fi

  repo_slug="${YAMDL_NATIVE_REPO_URL#https://github.com/}"
  repo_slug="${repo_slug%.git}"
  repo_slug="${repo_slug%/}"
  if [[ -n "$repo_slug" ]]; then
    latest_tag="$(curl --proto '=https' --tlsv1.2 -fsSL --max-time 10 "https://api.github.com/repos/${repo_slug}/releases/latest" 2>/dev/null \
      | python3 -c 'import json,sys; print(str(json.load(sys.stdin).get("tag_name") or "").strip())' 2>/dev/null || true)"
  fi

  cur_norm="${cur_ver#v}"
  latest_norm="${latest_tag#v}"

  if [[ "$is_installed" -eq 1 ]]; then
    if [[ -z "$latest_norm" ]]; then
      warn "$(t "yamdl_native is installed (v${cur_norm:-unknown}); could not check latest release on GitHub. Skipping." "Плагин yamdl_native уже установлен (v${cur_norm:-неизвестна}); не удалось проверить последний релиз на GitHub. Пропуск.")"
      return 0
    fi
    if [[ -n "$cur_norm" && "$cur_norm" == "$latest_norm" ]]; then
      ensure_yamdl_native_runtime_deps "$plugin_py"
      ok "$(t "yamdl_native is already installed and up to date (v${cur_norm})" "Плагин для нативной загрузки Яндекс.Музыки (yamdl_native) установлен и актуален (v${cur_norm})")"
      return 0
    fi
  fi

  echo
  printf "\033[1;33m========================================================================\033[0m\n" >&2
  if [[ "$UI_LANG" == "ru" ]]; then
    cat >&2 <<'NPDISCRU'
ОПЦИОНАЛЬНЫЙ ПЛАГИН: DailyDiscoveryNavidrome-yamdl-native

Этот внешний плагин использует yandex-music-api для нативного скачивания
треков Яндекс.Музыки (включая расшифровку encraw-потоков) БЕЗ передачи
--token через аргументы командной строки (/proc/<pid>/cmdline).

Неофициальные клиенты могут нарушать правила сервиса и затронуть
связанный Яндекс ID. При любой ошибке или несовместимости плагина
Daily Discovery автоматически откатится на обычный бинарник yamdl CLI.
NPDISCRU
  else
    cat >&2 <<'NPDISCEN'
OPTIONAL PLUGIN: DailyDiscoveryNavidrome-yamdl-native

This external plugin uses yandex-music-api for native Yandex Music downloads
(including encraw decryption) WITHOUT passing --token via CLI argv (/proc).

Unofficial clients may violate service terms and impact your linked Yandex ID.
If missing or incompatible, Daily Discovery automatically falls back to yamdl CLI.
NPDISCEN
  fi
  printf "\033[1;33m========================================================================\033[0m\n" >&2

  local prompt_en="" prompt_ru=""
  if [[ "$is_installed" -eq 1 ]]; then
    prompt_en="New yamdl_native release (${latest_tag}) available (current: v${cur_norm:-unknown}). Update (with SHA256 check)?"
    prompt_ru="Доступен новый релиз yamdl_native (${latest_tag}, текущая: v${cur_norm:-неизвестна}). Обновить (с проверкой SHA256)?"
  elif [[ -n "$latest_tag" ]]; then
    prompt_en="Install optional yamdl_native plugin (${latest_tag}) from GitHub (with SHA256 check)?"
    prompt_ru="Установить опциональный плагин yamdl_native (${latest_tag}) с GitHub (с проверкой SHA256)?"
  else
    prompt_en="Install optional yamdl_native plugin from GitHub (with SHA256 check)?"
    prompt_ru="Установить опциональный плагин yamdl_native с GitHub (с проверкой SHA256)?"
  fi

  if ! ask_yn "$(t "$prompt_en" "$prompt_ru")" "n"; then
    return 0
  fi

  local tmp_dir base_dl
  tmp_dir="$(mktemp -d)"
  base_dl="${YAMDL_NATIVE_REPO_URL}/releases/latest/download"
  if ! curl --proto '=https' --tlsv1.2 -fsSL "${base_dl}/yamdl_native.py" -o "$tmp_dir/yamdl_native.py" || \
     ! curl --proto '=https' --tlsv1.2 -fsSL "${base_dl}/manifest.json" -o "$tmp_dir/manifest.json" || \
     ! curl --proto '=https' --tlsv1.2 -fsSL "${base_dl}/SHA256SUMS" -o "$tmp_dir/SHA256SUMS"; then
    rm -rf "$tmp_dir"
    warn "$(t 'Could not download yamdl_native plugin release (repo/release not published yet?). Skipping; yamdl CLI fallback remains active.' 'Не удалось скачать релиз плагина yamdl_native (релиз ещё не опубликован?). Пропуск; останется yamdl CLI.')"
    return 0
  fi

  if ! verify_file_sha256sums "$tmp_dir/SHA256SUMS" "$tmp_dir/yamdl_native.py"; then
    rm -rf "$tmp_dir"
    err "$(t 'Refusing to install yamdl_native.py: SHA256 check failed!' 'Отказ от установки yamdl_native.py: ошибка SHA256!')"
    return 1
  fi

  if ! verify_file_sha256sums "$tmp_dir/SHA256SUMS" "$tmp_dir/manifest.json"; then
    rm -rf "$tmp_dir"
    err "$(t 'Refusing to install yamdl_native: manifest.json SHA256 check failed or missing from SHA256SUMS!' 'Отказ от установки yamdl_native: отсутствует или не совпал SHA256 для manifest.json!')"
    return 1
  fi

  local np_chk_rc=0
  set +e
  python3 - "$tmp_dir/manifest.json" "$tmp_dir/yamdl_native.py" "${latest_norm}" <<'PY_NP_CHK'
import json, sys, py_compile
from pathlib import Path
man = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
if int(man.get("api_version", 0)) != 1:
    sys.exit("Incompatible plugin api_version")
pver = str(man.get("plugin_version") or "").strip()
if not pver:
    sys.exit("Missing plugin_version")
if man.get("target_project") != "DailyDiscoveryNavidrome":
    sys.exit("Unexpected target_project in manifest")
if man.get("entrypoint") != "yamdl_native.py":
    sys.exit("Unexpected entrypoint in manifest")
expected_ver = (sys.argv[3] if len(sys.argv) > 3 else "").strip().lstrip("v")
if expected_ver and pver.lstrip("v") != expected_ver:
    print(f"Manifest version mismatch: manifest={pver}, release_tag=v{expected_ver}", file=sys.stderr)
    sys.exit(42)
py_compile.compile(sys.argv[2], doraise=True)
PY_NP_CHK
  np_chk_rc=$?
  set -e
  if [[ "$np_chk_rc" -eq 42 ]]; then
    rm -rf "$tmp_dir"
    warn "$(t "Skipping yamdl_native update: manifest.json plugin_version does not match release tag (${latest_tag})! Fix the GitHub release asset." "Обновление yamdl_native пропущено: plugin_version в manifest.json не совпадает с тегом релиза (${latest_tag})! Исправьте ассет релиза на GitHub.")"
    return 0
  elif [[ "$np_chk_rc" -ne 0 ]]; then
    rm -rf "$tmp_dir"
    err "$(t 'yamdl_native manifest/syntax check failed!' 'Проверка manifest/синтаксиса yamdl_native не пройдена!')"
    return 1
  fi

  mkdir -p "$plugin_dir"
  install -m 0640 -o root -g "$SVC_GROUP" "$tmp_dir/yamdl_native.py" "$plugin_py"
  install -m 0640 -o root -g "$SVC_GROUP" "$tmp_dir/manifest.json" "$plugin_man"
  rm -rf "$tmp_dir"
  ensure_yamdl_native_runtime_deps "$plugin_py"
  ok "$(t "Installed verified yamdl_native plugin${latest_tag:+ ($latest_tag)} to plugins/yamdl-native/yamdl_native.py" "Проверенный плагин yamdl_native${latest_tag:+ ($latest_tag)} установлен в plugins/yamdl-native/yamdl_native.py")"
}

resolve_latest_yadal_release() {
  local target_repo="$1" target_arch="$2"
  python3 - "$target_repo" "$target_arch" <<'PY_REL_EOF'
import json, re, sys, urllib.error, urllib.request

repo_url = sys.argv[1].rstrip("/")
arch = sys.argv[2]
m = re.search(r"github\.com[/:]([^/]+/[^/]+?)(?:\.git)?$", repo_url)
if not m:
    sys.exit(1)
slug = m.group(1)
api_url = f"https://api.github.com/repos/{slug}/releases?per_page=100"
headers = {"Accept": "application/vnd.github.v3+json", "User-Agent": "DailyDiscovery-Installer"}
req = urllib.request.Request(api_url, headers=headers)
try:
    with urllib.request.urlopen(req, timeout=12) as resp:
        releases = json.loads(resp.read().decode("utf-8", errors="replace"))
except Exception:
    sys.exit(2)

if not isinstance(releases, list):
    sys.exit(2)

target_tar = f"yadal-linux-{arch}.tar.gz"
raw_bin = f"yadal-linux-{arch}"
candidates = []

for rel in releases:
    if not isinstance(rel, dict) or rel.get("draft"):
        continue
    tag = str(rel.get("tag_name") or "")
    if not tag.startswith("yadal-"):
        continue
    assets = rel.get("assets") or []
    arch_url = ""
    sums_url = ""
    for a in assets:
        aname = str(a.get("name") or "")
        durl = str(a.get("browser_download_url") or "")
        if aname == target_tar:
            arch_url = durl
        elif not arch_url and aname == raw_bin:
            arch_url = durl
        elif aname == "SHA256SUMS":
            sums_url = durl
    if arch_url:
        r_num = 0
        rm = re.search(r"-r(\d+)$", tag)
        if rm:
            r_num = int(rm.group(1))
        pub = str(rel.get("published_at") or rel.get("created_at") or "")
        candidates.append((r_num, pub, tag, arch_url, sums_url))

if not candidates:
    sys.exit(3)

candidates.sort(key=lambda x: (x[0], x[1]), reverse=True)
best = candidates[0]
print(f"{best[2]}	{best[3]}	{best[4]}")
PY_REL_EOF
}

acquire_yadal_binary() {
  detect_repo_url
  local arch pkg_arch; arch="$(uname -m)"
  case "$arch" in x86_64) pkg_arch="amd64" ;; aarch64) pkg_arch="arm64" ;; *) pkg_arch="$arch" ;; esac

  echo
  warn "$(t 'NOTE: Optional TIDAL adapter (yadal) may violate TIDAL Terms of Service and may lead to token revocation or account suspension. Where possible, consider a separate account.' 'ПРИМЕЧАНИЕ: опциональный адаптер TIDAL (yadal) может нарушать правила сервиса и потенциально привести к отзыву токена или блокировке аккаунта. По возможности используйте отдельный аккаунт.')"
  explain "yadal is used for downloading tracks from TIDAL." "yadal используется для скачивания треков и альбомов с TIDAL."

  if command -v yadal >/dev/null 2>&1; then
    if ask_yn "$(t "Use existing yadal at $(command -v yadal)?" "Использовать найденный yadal ($(command -v yadal))?")" "y"; then
      YADAL_BIN_SELECTED="$(command -v yadal)"; YADAL_INSTALL_SOURCE="${YADAL_INSTALL_SOURCE:-manual_path}"; return 0
    fi
  fi

  while true; do
    REPO_URL="$(normalize_dir_path "$REPO_URL")"
    echo
    echo "$(t 'How do you want to install yadal?' 'Как установить yadal?')"
    echo "  1) $(t "Download prebuilt binary from repository (${REPO_URL}, ${pkg_arch})" "Скачать готовый бинарник из репозитория (${REPO_URL}, ${pkg_arch})")"
    echo "  2) $(t 'Enter custom repository URL' 'Указать свой URL репозитория с релизом')"
    echo "  3) $(t 'Specify local binary path' 'Указать путь к локальному бинарнику вручную')"
    echo "  4) $(t 'Build from source (Rust / cargo, codeberg.org/tomkoid/yadal)' 'Собрать из исходников (Rust / cargo, codeberg.org/tomkoid/yadal)')"
    echo "  5) $(t 'Skip' 'Пропустить')"

    local choice; choice="$(ask "$(t 'Option [1-5]' 'Вариант [1-5]')" "1")"
    case "$choice" in
      1)
        local y_tag="" y_arch_url="" y_sums_url=""
        read -r y_tag y_arch_url y_sums_url < <(resolve_latest_yadal_release "$REPO_URL" "$pkg_arch" || true)
        if [[ -z "$y_tag" || -z "$y_arch_url" ]]; then
          warn "$(t "Could not find a published 'yadal-*' release in ${REPO_URL}." "Не удалось найти опубликованный релиз 'yadal-*' в ${REPO_URL}.")"
          continue
        fi
        local archive_name="yadal-linux-${pkg_arch}.tar.gz"
        local tmp_dir tmp_bin=""; tmp_dir="$(mktemp -d)"
        if curl --proto '=https' --tlsv1.2 -fsSL "$y_arch_url" -o "$tmp_dir/${archive_name}"; then
          if [[ -n "$y_sums_url" ]] && curl --proto '=https' --tlsv1.2 -fsSL "$y_sums_url" -o "$tmp_dir/SHA256SUMS"; then
            if ! verify_file_sha256sums "$tmp_dir/SHA256SUMS" "$tmp_dir/${archive_name}"; then
              rm -rf "$tmp_dir"; err "yadal SHA256 verification failed"; return 1
            fi
          else
            warn "$(t 'SHA256SUMS missing in yadal release; proceed only if you trust this release.' 'SHA256SUMS отсутствует в релизе yadal; продолжайте только если доверяете этому релизу.')"
            ask_yn "$(t 'Continue without SHA256 verification?' 'Продолжить без проверки SHA256?')" "n" || { rm -rf "$tmp_dir"; continue; }
          fi
          if tar -xzf "$tmp_dir/${archive_name}" -C "$tmp_dir" 2>/dev/null; then
            tmp_bin="$(find "$tmp_dir" -type f \( -name 'yadal' -o -name "yadal-linux-${pkg_arch}" \) | head -n1 || true)"
          elif [[ -s "$tmp_dir/${archive_name}" ]]; then
            tmp_bin="$tmp_dir/${archive_name}"
          fi
        fi
        if [[ -n "$tmp_bin" && -s "$tmp_bin" ]]; then
          mkdir -p "$APP_DIR/plugins/yadal"
          install -m 0750 -o root -g "$SVC_GROUP" "$tmp_bin" "$APP_DIR/plugins/yadal/yadal"; rm -rf "$tmp_dir"
          printf "%s\n" "$y_tag" > "$APP_DIR/plugins/yadal/.release_tag"
          chown root:"$SVC_GROUP" "$APP_DIR/plugins/yadal/.release_tag" && chmod 0640 "$APP_DIR/plugins/yadal/.release_tag"
          YADAL_BIN_SELECTED="$APP_DIR/plugins/yadal/yadal"; YADAL_INSTALL_SOURCE="repo_jeiwan10"; export YADAL_RELEASE_TAG="$y_tag"; ok "Installed yadal ($y_tag, $pkg_arch)"; return 0
        fi
        rm -rf "$tmp_dir"; warn "Failed to download yadal from ${y_arch_url}" ;;
      2) REPO_URL="$(normalize_dir_path "$(ask "$(t 'Repository URL' 'URL репозитория')" "$REPO_URL")")" ;;
      3)
        local p; p="$(ask_file "$(t 'Path to yadal binary' 'Путь к бинарнику yadal')" "")"
        if [[ -x "$p" ]]; then
          mkdir -p "$APP_DIR/plugins/yadal"
          install -m 0750 -o root -g "$SVC_GROUP" "$p" "$APP_DIR/plugins/yadal/yadal"; YADAL_BIN_SELECTED="$APP_DIR/plugins/yadal/yadal"; YADAL_INSTALL_SOURCE="manual_path"; ok "Installed yadal from $p"; return 0
        else warn "File not found or not executable: $p"; fi ;;
      4)
        case "$PKG_MGR" in
          apt) for pkg in build-essential pkg-config libssl-dev git; do dpkg -s "$pkg" >/dev/null 2>&1 || INSTALLED_BUILD_PKGS+=("$pkg"); done
               [[ ${#INSTALLED_BUILD_PKGS[@]} -gt 0 ]] && apt-get install -y "${INSTALLED_BUILD_PKGS[@]}" ;;
          dnf) for pkg in gcc gcc-c++ make pkgconfig openssl-devel git; do rpm -q "$pkg" >/dev/null 2>&1 || INSTALLED_BUILD_PKGS+=("$pkg"); done
               [[ ${#INSTALLED_BUILD_PKGS[@]} -gt 0 ]] && dnf install -y "${INSTALLED_BUILD_PKGS[@]}" ;;
        esac
        if ! command -v cargo >/dev/null 2>&1; then
          INSTALLED_RUSTUP=1; curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --default-toolchain stable --profile minimal --no-modify-path
          export PATH="$HOME/.cargo/bin:$PATH"
        fi
        cargo_install_yadal_ref "$YADAL_PINNED_REV" 0
        mkdir -p "$APP_DIR/plugins/yadal"
        install -m 0750 -o root -g "$SVC_GROUP" "$(command -v yadal)" "$APP_DIR/plugins/yadal/yadal"
        YADAL_BIN_SELECTED="$APP_DIR/plugins/yadal/yadal"; YADAL_INSTALL_SOURCE="source_codeberg"; YADAL_BUILT_BY_SCRIPT=1; return 0 ;;
      5) [[ ! -x "$YADAL_BIN_SELECTED" ]] && YADAL_BIN_SELECTED=""; return 0 ;;
    esac
  done
}
check_and_update_yadal() {
  local src="${YADAL_INSTALL_SOURCE:-repo_jeiwan10}" arch pkg_arch cur_ver=""
  arch="$(uname -m)"
  case "$arch" in x86_64) pkg_arch="amd64" ;; aarch64) pkg_arch="arm64" ;; *) pkg_arch="$arch" ;; esac
  [[ -x "$YADAL_BIN_SELECTED" ]] && cur_ver="$("$YADAL_BIN_SELECTED" --version 2>/dev/null | head -n1 || true)"

  if [[ "$src" == "repo_jeiwan10" ]]; then
    local latest_tag="" y_arch_url="" y_sums_url=""
    read -r latest_tag y_arch_url y_sums_url < <(resolve_latest_yadal_release "$REPO_URL" "$pkg_arch" || true)
    if [[ -z "$latest_tag" || -z "$y_arch_url" ]]; then
      warn "$(t "No yadal-* releases found in ${REPO_URL}; keeping current binary" "Релизы yadal-* в ${REPO_URL} не найдены; оставляем текущий бинарник")"
      return 0
    fi
    local saved_yadal_tag="${YADAL_RELEASE_TAG:-}"
    if [[ -z "$saved_yadal_tag" && -f "${APP_DIR}/plugins/yadal/.release_tag" ]]; then
      saved_yadal_tag="$(head -n1 "${APP_DIR}/plugins/yadal/.release_tag" 2>/dev/null | tr -d '[:space:]' || true)"
    fi
    if [[ "$latest_tag" == "$saved_yadal_tag" || "$cur_ver" == *"$latest_tag"* ]]; then
      export YADAL_RELEASE_TAG="$latest_tag"
      ok "$(t "yadal is already installed and up to date ($latest_tag)" "Пакет для загрузки с TIDAL (yadal) установлен и актуален ($latest_tag)")"
    elif [[ -n "$latest_tag" ]]; then
      if ask_yn "$(t "New yadal release ($latest_tag) found in ${REPO_URL}. Update?" "Найден новый релиз yadal ($latest_tag) в ${REPO_URL}. Обновить?")" "y"; then
        local tmp_dir tb="" arch_name="yadal-linux-${pkg_arch}.tar.gz"
        tmp_dir="$(mktemp -d)"
        if curl --proto '=https' --tlsv1.2 -fsSL "$y_arch_url" -o "$tmp_dir/${arch_name}"; then
          if [[ -n "$y_sums_url" ]] && curl --proto '=https' --tlsv1.2 -fsSL "$y_sums_url" -o "$tmp_dir/SHA256SUMS"; then
            if ! verify_file_sha256sums "$tmp_dir/SHA256SUMS" "$tmp_dir/${arch_name}"; then
              rm -rf "$tmp_dir"; err "yadal update aborted: SHA256 mismatch!"; return 1
            fi
          else
            warn "$(t 'SHA256SUMS missing in yadal update release.' 'SHA256SUMS отсутствует в релизе обновления yadal.')"
            if ! ask_yn "$(t 'Continue yadal update without SHA256 verification?' 'Продолжить обновление yadal без проверки SHA256?')" "n"; then
              rm -rf "$tmp_dir"; return 0
            fi
          fi
          if tar -xzf "$tmp_dir/${arch_name}" -C "$tmp_dir" 2>/dev/null; then
            tb="$(find "$tmp_dir" -type f \( -name 'yadal' -o -name "yadal-linux-${pkg_arch}" \) | head -n1 || true)"
          elif [[ -s "$tmp_dir/${arch_name}" ]]; then
            tb="$tmp_dir/${arch_name}"
          fi
        fi
        if [[ -n "$tb" ]]; then
          install -m 0750 -o root -g "$SVC_GROUP" "$tb" "$YADAL_BIN_SELECTED"
          printf "%s\n" "$latest_tag" > "${APP_DIR}/plugins/yadal/.release_tag"
          chown root:"$SVC_GROUP" "${APP_DIR}/plugins/yadal/.release_tag" && chmod 0640 "${APP_DIR}/plugins/yadal/.release_tag"
          export YADAL_RELEASE_TAG="$latest_tag"; ok "yadal updated ($latest_tag)"
        fi
        rm -rf "$tmp_dir"
      fi
    fi
  else
    local cb_tag
    cb_tag="$(curl --proto '=https' --tlsv1.2 -fsSL "https://codeberg.org/api/v1/repos/tomkoid/yadal/releases/latest" 2>/dev/null | python3 -c 'import json,sys; print(json.load(sys.stdin).get("tag_name",""))' 2>/dev/null || true)"
    if [[ -n "$cb_tag" && "$cur_ver" != *"$cb_tag"* ]]; then
      warn "$(t "Upstream yadal ($cb_tag) is available on codeberg.org/tomkoid/yadal (current: ${cur_ver:-unknown})." "Доступна новая версия yadal ($cb_tag) на codeberg.org/tomkoid/yadal (текущая: ${cur_ver:-неизвестна}).")"
      echo "  1) $(t "Rebuild from source (codeberg.org/tomkoid/yadal)" "Пересобрать из исходников")"
      echo "  2) $(t "Update manually in target folder" "Обновить вручную в папке")"
      echo "  3) $(t "Download prebuilt from jeiwan10/DailyDiscoveryNavidrome" "Скачать готовый бинарник из jeiwan10/DailyDiscoveryNavidrome")"
      echo "  4) $(t "Skip" "Пропустить")"
      local ch; ch="$(ask "$(t 'Choice [1-4]' 'Выбор [1-4]')" "4")"
      case "$ch" in
        1) export PATH="$HOME/.cargo/bin:$PATH"; cargo_install_yadal_ref "$cb_tag" 1 && install -m 0750 -o root -g "$SVC_GROUP" "$(command -v yadal)" "$YADAL_BIN_SELECTED" ;;
        2) local np; np="$(ask_file "$(t 'Path to updated yadal' 'Путь к обновлённому yadal')" "$YADAL_BIN_SELECTED")"; [[ -x "$np" ]] && install -m 0750 -o root -g "$SVC_GROUP" "$np" "$YADAL_BIN_SELECTED" ;;
        3) YADAL_INSTALL_SOURCE="repo_jeiwan10"; check_and_update_yadal ;;
      esac
    fi
  fi
}

cleanup_yadal_build_env() {
  [[ "$YADAL_BUILT_BY_SCRIPT" -eq 0 && "$INSTALLED_RUSTUP" -eq 0 && ${#INSTALLED_BUILD_PKGS[@]} -eq 0 ]] && return 0
  if ask_yn "$(t 'Clean up yadal build environment?' 'Очистить окружение сборки yadal?')" "y"; then
    if [[ "$INSTALLED_RUSTUP" -eq 1 ]]; then rustup self uninstall -y || true; rm -rf "$HOME/.rustup" "$HOME/.cargo"; fi
    if [[ ${#INSTALLED_BUILD_PKGS[@]} -gt 0 && "$PKG_MGR" == "apt" ]]; then apt-get purge -y "${INSTALLED_BUILD_PKGS[@]}" || true; apt-get autoremove -y || true; fi
  fi
}

acquire_yamdl_binary() {
  explain "yamdl (github.com/Stmol/yandex-music-downloader) enables optional Yandex Music integration." "yamdl (github.com/Stmol/yandex-music-downloader) обеспечивает опциональную интеграцию с Яндекс.Музыкой."
  security_warn "Using unofficial Yandex Music clients may violate service terms and potentially affect the linked Yandex ID. Also note yamdl passes --token via CLI argv (/proc). Where possible, use a separate account." "Использование неофициальных клиентов Яндекс.Музыки может нарушать правила сервиса и потенциально затронуть связанный Яндекс ID. Учтите также, что yamdl принимает --token через аргумент CLI (/proc). По возможности используйте отдельный аккаунт."
  local arch pkg_arch latest_tag="" cur_ver="" dl_url=""
  arch="$(uname -m)"
  case "$arch" in x86_64) pkg_arch="amd64" ;; aarch64) pkg_arch="arm64" ;; *) pkg_arch="amd64" ;; esac

  local rel_json=""
  rel_json="$(curl --proto '=https' --tlsv1.2 -fsSL "https://api.github.com/repos/Stmol/yandex-music-downloader/releases/latest" 2>/dev/null || true)"
  if [[ -n "$rel_json" ]]; then
    read -r latest_tag dl_url < <(REL_JSON="$rel_json" python3 - "$pkg_arch" <<'PY' 2>/dev/null
import json, os, sys
data = json.loads(os.environ.get("REL_JSON", "{}"))
tag = data.get("tag_name", "")
arch = sys.argv[1]
url = ""
for a in data.get("assets", []):
    n = a.get("name", "").lower()
    if f"linux_{arch}" in n and n.endswith(".zip"):
        url = a.get("browser_download_url", ""); break
print(f"{tag} {url}")
PY
) || true
  fi
  if [[ -z "$latest_tag" ]]; then
    local eff_url; eff_url="$(curl --proto '=https' --tlsv1.2 -fsSLI -o /dev/null -w '%{url_effective}' "https://github.com/Stmol/yandex-music-downloader/releases/latest" 2>/dev/null || true)"
    latest_tag="${eff_url##*/}"
  fi
  if [[ -z "$dl_url" && -n "$latest_tag" && "$latest_tag" != "latest" ]]; then
    dl_url="https://github.com/Stmol/yandex-music-downloader/releases/download/${latest_tag}/yamdl_${latest_tag}_linux_${pkg_arch}.zip"
  fi

  if [[ -x "${YAMDL_BIN_SELECTED}" ]]; then
    if "${YAMDL_BIN_SELECTED}" --version >/dev/null 2>&1; then
      cur_ver="$("${YAMDL_BIN_SELECTED}" --version 2>/dev/null | head -n1 || true)"
      if [[ -n "$latest_tag" && ( "$latest_tag" == "${YAMDL_RELEASE_TAG:-}" || "$cur_ver" == *"${latest_tag#v}"* ) ]]; then
        ok "$(t "yamdl is already installed and up to date ($latest_tag)" "Пакет для загрузки из Яндекс.Музыки (yamdl) установлен и актуален ($latest_tag)")"
        if ! command -v ffprobe >/dev/null 2>&1 && [[ "$PKG_MGR" == "apt" ]]; then apt-get install -y ffmpeg || true; fi
        return 0
      fi
    else
      warn "$(t "Existing ${YAMDL_BIN_SELECTED} is broken; will reinstall." "Существующий ${YAMDL_BIN_SELECTED} повреждён; будет переустановлен.")"
    fi
  fi

  ask_yn "$(t "Install/update Yandex Music downloader (yamdl ${latest_tag})?" "Установить/обновить загрузчик Яндекс.Музыки (yamdl ${latest_tag})?")" "y" || return 0
  [[ -z "$dl_url" ]] && { warn "Could not resolve yamdl URL"; return 0; }

  local tmp_dir dl_name sums_url; tmp_dir="$(mktemp -d)"
  dl_name="$(basename "${dl_url%%\?*}")"
  sums_url="https://github.com/Stmol/yandex-music-downloader/releases/download/${latest_tag}/SHA256SUMS"
  if curl --proto '=https' --tlsv1.2 -fsSL "$dl_url" -o "$tmp_dir/${dl_name}"; then
    if curl --proto '=https' --tlsv1.2 -fsSL "$sums_url" -o "$tmp_dir/SHA256SUMS"; then
      if ! verify_file_sha256sums "$tmp_dir/SHA256SUMS" "$tmp_dir/${dl_name}"; then
        rm -rf "$tmp_dir"; err "yamdl SHA256 verification failed"; return 1
      fi
    else
      warn "$(t 'Could not download yamdl SHA256SUMS.' 'Не удалось скачать SHA256SUMS для yamdl.')"
      ask_yn "$(t 'Continue yamdl install without SHA256 verification?' 'Продолжить установку yamdl без проверки SHA256?')" "n" || { rm -rf "$tmp_dir"; return 0; }
    fi
    cp -f "$tmp_dir/${dl_name}" "$tmp_dir/yamdl.zip"
    local yb=""
    yb="$(python3 - "$tmp_dir/yamdl.zip" "$tmp_dir" <<'PY'
import shutil, sys, tarfile, zipfile
from pathlib import Path
pkg, out = Path(sys.argv[1]), Path(sys.argv[2]).resolve()
def safe_dest(rel_name: str) -> Path | None:
    p = Path(rel_name)
    if not rel_name or p.is_absolute() or ".." in p.parts:
        return None
    dst = (out / p).resolve()
    try:
        dst.relative_to(out)
    except ValueError:
        return None
    return dst
if zipfile.is_zipfile(pkg):
    with zipfile.ZipFile(pkg) as zf:
        for info in zf.infolist():
            if info.is_dir() or ((info.external_attr >> 16) & 0o170000) == 0o120000:
                continue
            dst = safe_dest(info.filename)
            if dst is None:
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src_f, open(dst, "wb") as dst_f:
                shutil.copyfileobj(src_f, dst_f)
elif tarfile.is_tarfile(pkg):
    with tarfile.open(pkg) as tf:
        for member in tf.getmembers():
            if not member.isreg():
                continue
            dst = safe_dest(member.name)
            if dst is None:
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            src_f = tf.extractfile(member)
            if src_f is not None:
                with src_f, open(dst, "wb") as dst_f:
                    shutil.copyfileobj(src_f, dst_f)
for p in out.rglob("*"):
    if p.is_file() and not p.is_symlink() and p != pkg and p.name.startswith("yamdl") and p.read_bytes()[:4] == b"\x7fELF":
        print(p); break
else:
    if pkg.is_file() and pkg.read_bytes()[:4] == b"\x7fELF": print(pkg)
PY
)"
    if [[ -n "$yb" && -f "$yb" ]]; then
      mkdir -p "$APP_DIR/plugins/yamdl"
      install -m 0750 -o root -g "$SVC_GROUP" "$yb" "$APP_DIR/plugins/yamdl/yamdl"
      YAMDL_BIN_SELECTED="$APP_DIR/plugins/yamdl/yamdl"
      export YAMDL_RELEASE_TAG="$latest_tag"
      if ! command -v ffprobe >/dev/null 2>&1 && [[ "$PKG_MGR" == "apt" ]]; then apt-get install -y ffmpeg || true; fi
      ok "Installed yamdl (${latest_tag})"
    else warn "Extracted yamdl is not a valid Linux ELF binary"; fi
  fi
  rm -rf "$tmp_dir"
}

check_ytdlp_js_runtime() {
  if command -v deno >/dev/null 2>&1; then
    local d_ver
    d_ver="$(deno --version 2>/dev/null | awk 'NR==1{print $2}' || true)"
    ok "$(t "JS runtime deno (${d_ver}) detected for yt-dlp" "Обнаружен JS-рантайм deno (${d_ver}) для yt-dlp")"
    return 0
  fi
  if command -v node >/dev/null 2>&1; then
    local n_ver n_maj
    n_ver="$(node --version 2>/dev/null | head -n1 || true)"
    n_maj="$(printf '%s' "$n_ver" | sed -E 's/^v([0-9]+).*/\1/' || echo 0)"
    if [[ "$n_maj" =~ ^[0-9]+$ ]] && (( n_maj >= 20 )); then
      ok "$(t "JS runtime node (${n_ver}) detected for yt-dlp (--js-runtimes node)" "Обнаружен JS-рантайм node (${n_ver}) для yt-dlp (--js-runtimes node)")"
      return 0
    fi
    warn "$(t "Node.js ${n_ver} is < 20; YouTube EJS in yt-dlp requires node >= 20 or deno >= 2.3." "Node.js ${n_ver} < 20; для YouTube EJS в yt-dlp нужен node >= 20 или deno >= 2.3.")"
  else
    warn "$(t "Neither deno (>= 2.3) nor node (>= 20) found; YouTube downloads via yt-dlp require a JS runtime." "Не найден ни deno (>= 2.3), ни node (>= 20); для YouTube в yt-dlp нужен JS-рантайм.")"
  fi
  if ask_yn "$(t 'Attempt to install nodejs via system package manager now?' 'Попытаться установить nodejs через пакетный менеджер сейчас?')" "n"; then
    case "$PKG_MGR" in
      apt) apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y nodejs || true ;;
      dnf) dnf install -y nodejs || true ;;
      pacman) pacman -Sy --noconfirm --needed nodejs || true ;;
    esac
  fi
}

pin_ytdlp_gpg_key() {
  local gpg_dst="${APP_DIR}/plugins/ytdlp/ytdlp.gpg"
  [[ -f "$gpg_dst" ]] && return 0
  if ! command -v gpg >/dev/null 2>&1; then
    if ask_yn "$(t 'Install gnupg (gpg) to verify yt-dlp release signatures (SHA2-256SUMS.sig)?' 'Установить gnupg (gpg) для криптографической проверки подписей yt-dlp (SHA2-256SUMS.sig)?')" "y"; then
      case "$PKG_MGR" in
        apt) apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y gnupg || true ;;
        dnf) dnf install -y gnupg2 || true ;;
        pacman) pacman -Sy --noconfirm --needed gnupg || true ;;
      esac
    fi
  fi
  command -v gpg >/dev/null 2>&1 || { warn "$(t 'gpg unavailable; yt-dlp updater will verify SHA2-256SUMS only.' 'gpg недоступен; обновлятор yt-dlp будет проверять только SHA2-256SUMS.')"; return 0; }
  local tmp_k tmp_gh
  tmp_k="$(mktemp)"
  tmp_gh="$(mktemp -d)"
  chmod 0700 "$tmp_gh"
  if curl --proto '=https' --tlsv1.2 -fsSL --max-time 20 "https://github.com/yt-dlp/yt-dlp/raw/master/public.key" -o "$tmp_k" && [[ -s "$tmp_k" ]]; then
    echo
    GNUPGHOME="$tmp_gh" gpg --show-keys --with-fingerprint "$tmp_k" 2>/dev/null || true
    if ask_yn "$(t 'Pin this official yt-dlp GPG signing key to plugins/ytdlp/ytdlp.gpg?' 'Закрепить этот официальный GPG-ключ yt-dlp в plugins/ytdlp/ytdlp.gpg?')" "y"; then
      mkdir -p "$(dirname "$gpg_dst")"
      install -m 0644 -o root -g root "$tmp_k" "$gpg_dst"
      ok "$(t "Pinned yt-dlp GPG key: $gpg_dst" "GPG-ключ yt-dlp закреплён: $gpg_dst")"
    fi
  else
    warn "$(t 'Failed to download yt-dlp public.key; continuing with SHA2-256SUMS verification.' 'Не удалось скачать public.key yt-dlp; продолжаем с проверкой SHA2-256SUMS.')"
  fi
  rm -rf "$tmp_k" "$tmp_gh"
}

write_ytdlp_updater_script() {
  local pdir="${APP_DIR}/plugins/ytdlp"
  local upd_sh="${pdir}/update_ytdlp.sh"
  mkdir -p "$pdir" "${pdir}/trigger"
  chown root:"$SVC_GROUP" "$pdir"
  chmod 0750 "$pdir"
  chown "$SVC_USER:$SVC_GROUP" "${pdir}/trigger"
  chmod 0750 "${pdir}/trigger"
  cat > "$upd_sh" <<YTDLP_UPD_EOF
#!/usr/bin/env bash
set -Eeuo pipefail

APP_DIR="${APP_DIR}"
SVC_USER="${SVC_USER}"
SVC_GROUP="${SVC_GROUP}"
PDIR="\${APP_DIR}/plugins/ytdlp"
BIN_PATH="\${PDIR}/yt-dlp"
GPG_KEY="\${PDIR}/ytdlp.gpg"
STATUS_FILE="\${PDIR}/ytdlp_update_status.json"
TRIGGER_FILE="\${PDIR}/trigger/.update.trigger"
LOCK_FILE="/var/lock/daily_discovery_ytdlp_update.lock"

FROM_TRIGGER=0
[[ "\${1:-}" == "--from-trigger" ]] && FROM_TRIGGER=1

exec 8>"\$LOCK_FILE"
if ! flock -n 8; then
  exit 0
fi

write_status() {
  local st="\$1" cur_v="\$2" lat_v="\$3" sha="\$4" gpg_ok="\$5" gpg_note="\$6" err="\$7"
  python3 - "\$STATUS_FILE" "\$st" "\$cur_v" "\$lat_v" "\$sha" "\$gpg_ok" "\$gpg_note" "\$err" <<'PY_ST'
import json, os, sys, tempfile, time
from pathlib import Path
dst = Path(sys.argv[1])
doc = {
    "status": sys.argv[2],
    "current_version": sys.argv[3],
    "latest_version": sys.argv[4],
    "sha256": sys.argv[5],
    "gpg_verified": sys.argv[6] == "1",
    "gpg_note": sys.argv[7],
    "error": sys.argv[8],
    "checked_at": time.time(),
}
fd, tmp = tempfile.mkstemp(prefix=".yt_st_", dir=str(dst.parent))
try:
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=2)
    os.chmod(tmp, 0o644)
    os.replace(tmp, dst)
except BaseException:
    if os.path.exists(tmp):
        os.unlink(tmp)
    raise
PY_ST
}

cleanup() {
  [[ "\$FROM_TRIGGER" -eq 1 ]] && rm -f "\$TRIGGER_FILE" || true
  [[ -n "\${TMP_D:-}" && -d "\$TMP_D" ]] && rm -rf "\$TMP_D" || true
}
trap cleanup EXIT

CUR_V=""
if [[ -x "\$BIN_PATH" && ! -L "\$BIN_PATH" ]]; then
  CUR_V="\$(runuser -u "\$SVC_USER" -- timeout 10 "\$BIN_PATH" --version 2>/dev/null | head -n1 | tr -d '[:space:]' || true)"
fi

ARCH="\$(uname -m)"
ASSET_NAME="yt-dlp_linux"
[[ "\$ARCH" == "aarch64" ]] && ASSET_NAME="yt-dlp_linux_aarch64"

LATEST_V="\$(curl --proto '=https' --tlsv1.2 -fsSL --max-time 15 "https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest" 2>/dev/null | python3 -c 'import json,sys; print(str(json.load(sys.stdin).get("tag_name") or "").strip())' 2>/dev/null || true)"
if [[ -z "\$LATEST_V" ]]; then
  write_status "error" "\$CUR_V" "" "" "0" "check failed" "Failed to resolve latest yt-dlp release tag"
  exit 1
fi

if [[ -n "\$CUR_V" && "\$CUR_V" == "\$LATEST_V" ]]; then
  CUR_SHA="\$(sha256sum "\$BIN_PATH" 2>/dev/null | awk '{print tolower(\$1)}' || true)"
  write_status "up_to_date" "\$CUR_V" "\$LATEST_V" "\$CUR_SHA" "0" "\$([[ -f "\$GPG_KEY" ]] && echo 'key configured' || echo 'key not configured')" ""
  exit 0
fi

TMP_D="\$(mktemp -d)"
BASE_URL="https://github.com/yt-dlp/yt-dlp/releases/download/\${LATEST_V}"
if ! curl --proto '=https' --tlsv1.2 -fsSL --max-time 60 "\${BASE_URL}/\${ASSET_NAME}" -o "\${TMP_D}/\${ASSET_NAME}" || \
   ! curl --proto '=https' --tlsv1.2 -fsSL --max-time 20 "\${BASE_URL}/SHA2-256SUMS" -o "\${TMP_D}/SHA2-256SUMS"; then
  write_status "error" "\$CUR_V" "\$LATEST_V" "" "0" "" "Failed to download yt-dlp asset or SHA2-256SUMS"
  exit 1
fi

GPG_VERIFIED="0"
GPG_NOTE="key not configured"
if [[ -f "\$GPG_KEY" ]] && command -v gpg >/dev/null 2>&1; then
  if curl --proto '=https' --tlsv1.2 -fsSL --max-time 20 "\${BASE_URL}/SHA2-256SUMS.sig" -o "\${TMP_D}/SHA2-256SUMS.sig"; then
    TMP_GH="\${TMP_D}/gnupg"
    mkdir -p "\$TMP_GH" && chmod 0700 "\$TMP_GH"
    if GNUPGHOME="\$TMP_GH" gpg --batch --import "\$GPG_KEY" >/dev/null 2>&1 && \
       GNUPGHOME="\$TMP_GH" gpg --batch --verify "\${TMP_D}/SHA2-256SUMS.sig" "\${TMP_D}/SHA2-256SUMS" >/dev/null 2>&1; then
      GPG_VERIFIED="1"
      GPG_NOTE="signature verified"
    else
      write_status "error" "\$CUR_V" "\$LATEST_V" "" "0" "GPG verify failed" "GPG signature verification failed for SHA2-256SUMS.sig"
      exit 1
    fi
  else
    write_status "error" "\$CUR_V" "\$LATEST_V" "" "0" "sig download failed" "Failed to download SHA2-256SUMS.sig"
    exit 1
  fi
fi

EXPECTED_SHA="\$(awk -v f="\$ASSET_NAME" 'NF==2 {n=\$2; sub(/^\*/,"",n); sub(/^.*\//,"",n); if(n==f){print tolower(\$1); exit}}' "\${TMP_D}/SHA2-256SUMS" 2>/dev/null || true)"
ACTUAL_SHA="\$(sha256sum "\${TMP_D}/\${ASSET_NAME}" | awk '{print tolower(\$1)}')"
if [[ ! "\$EXPECTED_SHA" =~ ^[0-9a-f]{64}$ || "\$EXPECTED_SHA" != "\$ACTUAL_SHA" ]]; then
  write_status "error" "\$CUR_V" "\$LATEST_V" "\$ACTUAL_SHA" "\$GPG_VERIFIED" "\$GPG_NOTE" "SHA2-256SUMS mismatch for \${ASSET_NAME}"
  exit 1
fi

chmod 0755 "\$TMP_D" "\${TMP_D}/\${ASSET_NAME}"
TEST_V="\$(runuser -u nobody -- timeout 10 "\${TMP_D}/\${ASSET_NAME}" --version 2>/dev/null | head -n1 | tr -d '[:space:]' || true)"
if [[ -z "\$TEST_V" ]]; then
  write_status "error" "\$CUR_V" "\$LATEST_V" "\$ACTUAL_SHA" "\$GPG_VERIFIED" "\$GPG_NOTE" "Downloaded binary failed --version test as nobody"
  exit 1
fi

install -m 0750 -o root -g "\$SVC_GROUP" "\${TMP_D}/\${ASSET_NAME}" "\${BIN_PATH}.new"
mv -f "\${BIN_PATH}.new" "\$BIN_PATH"
write_status "updated" "\$TEST_V" "\$LATEST_V" "\$ACTUAL_SHA" "\$GPG_VERIFIED" "\$GPG_NOTE" ""
YTDLP_UPD_EOF
  chown root:root "$upd_sh"
  chmod 0700 "$upd_sh"
}

acquire_ytdlp_binary() {
  explain "Optional yt-dlp adapter (YouTube Music / SoundCloud / Bandcamp / YouTube video in ZIP). Disabled by default in automated playlists." "Опциональный адаптер yt-dlp (YouTube Music / SoundCloud / Bandcamp / видео YouTube в ZIP). В автосборке плейлистов по умолчанию отключён."
  local ytdlp_bin="${APP_DIR}/plugins/ytdlp/yt-dlp"
  local cur_v="" latest_v=""
  if [[ -x "$ytdlp_bin" && ! -L "$ytdlp_bin" ]]; then
    cur_v="$(runuser -u "$SVC_USER" -- timeout 10 "$ytdlp_bin" --version 2>/dev/null | head -n1 | tr -d '[:space:]' || true)"
    if [[ -z "$cur_v" && -f "${APP_DIR}/plugins/ytdlp/ytdlp_update_status.json" ]]; then
      cur_v="$(python3 -c 'import json,sys; print(str(json.load(open(sys.argv[1])).get("current_version") or "").strip())' "${APP_DIR}/plugins/ytdlp/ytdlp_update_status.json" 2>/dev/null || true)"
    fi
  fi
  latest_v="$(curl --proto '=https' --tlsv1.2 -fsSL --max-time 12 "https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest" 2>/dev/null | python3 -c 'import json,sys; print(str(json.load(sys.stdin).get("tag_name") or "").strip())' 2>/dev/null || true)"
  if [[ -n "$cur_v" && -n "$latest_v" && "$cur_v" == "$latest_v" ]]; then
    ok "$(t "yt-dlp is already installed and up to date ($cur_v)" "yt-dlp уже установлен и актуален ($cur_v)")"
    check_ytdlp_js_runtime
    pin_ytdlp_gpg_key
    write_ytdlp_updater_script
    return 0
  fi
  local prompt_en="" prompt_ru="" def_ans="n"
  if [[ -n "$cur_v" ]]; then
    def_ans="y"
    prompt_en="Update yt-dlp (${cur_v} -> ${latest_v:-latest}) with SHA-256/GPG check?"
    prompt_ru="Обновить yt-dlp (${cur_v} -> ${latest_v:-latest}) с проверкой SHA-256/GPG?"
  else
    prompt_en="Install optional yt-dlp binary (${latest_v:-latest}) with SHA-256/GPG check?"
    prompt_ru="Установить опциональный бинарник yt-dlp (${latest_v:-latest}) с проверкой SHA-256/GPG?"
  fi
  ask_yn "$(t "$prompt_en" "$prompt_ru")" "$def_ans" || return 0
  check_ytdlp_js_runtime
  pin_ytdlp_gpg_key
  write_ytdlp_updater_script
  "${APP_DIR}/plugins/ytdlp/update_ytdlp.sh" || warn "$(t 'yt-dlp install/update returned non-zero; check Admin UI.' 'Установка/обновление yt-dlp завершилось ошибкой; проверьте в Админке.')"
}

install_ytdlp_updater_units() {
  local upd_sh="${APP_DIR}/plugins/ytdlp/update_ytdlp.sh"
  local trig_path="${APP_DIR}/plugins/ytdlp/trigger/.update.trigger"
  [[ -x "$upd_sh" ]] || return 0

  cat > /etc/systemd/system/discovery-ytdlp-update.service <<EOF
[Unit]
Description=Daily Discovery yt-dlp Weekly Updater
After=network-online.target

[Service]
Type=oneshot
User=root
Group=root
ExecStart=${upd_sh}
NoNewPrivileges=true
PrivateTmp=true
EOF

  cat > /etc/systemd/system/discovery-ytdlp-trigger.service <<EOF
[Unit]
Description=Daily Discovery yt-dlp Manual UI Triggered Updater
After=network-online.target

[Service]
Type=oneshot
User=root
Group=root
ExecStart=${upd_sh} --from-trigger
NoNewPrivileges=true
PrivateTmp=true
EOF

  cat > /etc/systemd/system/discovery-ytdlp-update.timer <<EOF
[Unit]
Description=Weekly yt-dlp binary update check

[Timer]
OnCalendar=weekly
RandomizedDelaySec=1h
Persistent=true

[Install]
WantedBy=timers.target
EOF

  cat > /etc/systemd/system/discovery-ytdlp-update.path <<EOF
[Unit]
Description=Trigger yt-dlp update when UI creates .update.trigger

[Path]
PathExists=${trig_path}

[Install]
WantedBy=multi-user.target
EOF

  systemctl daemon-reload
  systemctl enable --now discovery-ytdlp-update.timer discovery-ytdlp-update.path 2>/dev/null || true
}

acquire_streamrip_deezer() {
  local sr_root="${APP_DIR}/plugins/streamrip"
  local sr_venv="${sr_root}/venv"
  local sr_rip="${sr_venv}/bin/rip"
  explain "Optional Deezer & Qobuz adapter (nathom/streamrip, GPL-3.0) installed in an isolated mini-venv (${sr_venv}) so it never conflicts with main venv dependencies." "Опциональный адаптер Deezer и Qobuz (nathom/streamrip, GPL-3.0) в изолированном мини-venv (${sr_venv}) — не конфликтует с пакетами основного venv."
  security_warn "Using third-party Deezer/Qobuz clients may violate their ToS. Consider using separate accounts." "Использование сторонних клиентов Deezer/Qobuz может нарушать правила сервисов. По возможности используйте отдельные аккаунты."

  if ! python3 -c 'import sys; sys.exit(0 if sys.version_info < (3, 14) else 1)' 2>/dev/null; then
    warn "$(t 'Python >= 3.14 detected: streamrip 2.2.x pins Pillow<11 (max Python 3.13); skipping streamrip cleanly.' 'Обнаружен Python >= 3.14: streamrip 2.2.x требует Pillow<11 (макс. Python 3.13); пропуск streamrip без ошибки.')"
    return 0
  fi

  local cur_v="" latest_v=""
  [[ -x "${sr_venv}/bin/pip" ]] && cur_v="$("${sr_venv}/bin/pip" show streamrip 2>/dev/null | awk '/^Version:/{print $2}' || true)"
  latest_v="$(curl --proto '=https' --tlsv1.2 -fsSL --max-time 10 "https://pypi.org/pypi/streamrip/json" 2>/dev/null | python3 -c 'import json,sys; print(str(json.load(sys.stdin)["info"]["version"]))' 2>/dev/null || true)"
  if [[ -n "$cur_v" && -n "$latest_v" && "$cur_v" == "$latest_v" ]]; then
    ok "$(t "streamrip (Deezer & Qobuz) is already installed and up to date ($cur_v)" "streamrip (Deezer и Qobuz) уже установлен и актуален ($cur_v)")"
    return 0
  fi

  local def_ans="n"
  [[ -n "$cur_v" ]] && def_ans="y"
  local p_en="Install/update streamrip (Deezer & Qobuz) in isolated mini-venv (${cur_v:-none} -> ${latest_v:-latest})?"
  local p_ru="Установить/обновить streamrip (Deezer и Qobuz) в изолированный мини-venv (${cur_v:-нет} -> ${latest_v:-latest})?"
  ask_yn "$(t "$p_en" "$p_ru")" "$def_ans" || return 0

  local had_venv=0
  [[ -d "$sr_venv" ]] && had_venv=1
  mkdir -p "$sr_root"
  if ! python3 -m venv "$sr_venv" || \
     ! "${sr_venv}/bin/pip" install --no-input -U "streamrip>=2.1,<3" || \
     ! "${sr_venv}/bin/pip" check >/dev/null 2>&1 || \
     ! "${sr_rip}" --help >/dev/null 2>&1; then
    warn "$(t 'Failed to install or verify streamrip in isolated mini-venv; continuing installation without Deezer/Qobuz.' 'Не удалось установить или проверить streamrip в мини-venv; установка продолжается без Deezer/Qobuz.')"
    [[ "$had_venv" -eq 0 ]] && rm -rf "$sr_venv" || true
    return 0
  fi

  chown -R root:"$SVC_GROUP" "$sr_root"
  chmod 0750 "$sr_root"
  chmod -R u+rwX,g+rX,g-w,o-rwx "$sr_venv"
  [[ -d "${sr_venv}/bin" ]] && find "${sr_venv}/bin" -maxdepth 1 -type f -exec chmod 0750 {} + 2>/dev/null || true
  ok "$(t "Installed streamrip (Deezer & Qobuz) cleanly into ${sr_venv}" "streamrip (Deezer и Qobuz) успешно установлен в ${sr_venv}")"
  return 0
}

acquire_gamdl() {
  explain "gamdl (github.com/glomatico/gamdl) enables optional Apple Music integration (requires Python >= 3.10 and ffmpeg)." "gamdl (github.com/glomatico/gamdl) обеспечивает опциональную интеграцию с Apple Music (требуется Python >= 3.10 и ffmpeg)."
  security_warn "Using third-party Apple Music clients may violate Apple Terms and carry higher risks for your Apple Account (device limits up to 90 days / account lock). Where possible, use a separate account and prefer local apple-auth.json import." "Использование сторонних клиентов Apple Music может нарушать правила Apple и нести повышенные риски для Apple Account (лимиты устройств до 90 дней / блокировка). По возможности используйте отдельный аккаунт и предпочитайте локальный импорт apple-auth.json."
  local cur_g="" latest_g=""
  if [[ -x "$APP_DIR/venv/bin/gamdl" ]]; then
    cur_g="$("$APP_DIR/venv/bin/pip" show gamdl 2>/dev/null | awk '/^Version:/{print $2}' || true)"
    latest_g="$(curl --proto '=https' --tlsv1.2 -fsSL "https://pypi.org/pypi/gamdl/json" 2>/dev/null | python3 -c 'import json,sys; print(json.load(sys.stdin)["info"]["version"])' 2>/dev/null || true)"
    if [[ -n "$cur_g" && -n "$latest_g" && "$cur_g" == "$latest_g" ]]; then
      ok "$(t "gamdl is already installed and up to date ($cur_g)" "Пакет для загрузки из Apple Music (gamdl) установлен и актуален ($cur_g)")"
      GAMDL_ENABLED_VAL="1"; return 0
    fi
  fi
  ask_yn "$(t "Install/update Apple Music downloader (gamdl[widevine] ${latest_g}) in venv?" "Установить/обновить загрузчик Apple Music (gamdl[widevine] ${latest_g}) в venv?")" "n" || return 0
  if ! python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)'; then
    warn "$(t 'Python >= 3.10 required for gamdl; skipping.' 'Для gamdl требуется Python >= 3.10; пропуск.')"; return 0
  fi
  if ! command -v ffmpeg >/dev/null 2>&1; then
    warn "$(t 'ffmpeg not found; installing ffmpeg...' 'ffmpeg не найден; устанавливаю...')"
    [[ "$PKG_MGR" == "apt" ]] && apt-get install -y ffmpeg || true
  fi
  "$APP_DIR/venv/bin/pip" install --no-input -U "gamdl[widevine]>=5,<6" && GAMDL_ENABLED_VAL="1" && ok "Installed gamdl[widevine] (>=5,<6)"
}

choose_yadal_quality() {
  local current="${1:-hi-res}"
  explain "Select target audio quality for TIDAL downloads via yadal." "Выберите желаемое качество аудио при загрузке с TIDAL через yadal."
  printf "\n\033[1;36m%s\033[0m\n" "$(t "Audio quality (yadal)" "Качество аудио (yadal)")" >&2
  printf "  \033[1;32m1)\033[0m hi-res   \033[0;90m(%s)\033[0m\n" "$(t "lossless / hi-res FLAC if available" "максимальное / Hi-Res FLAC при наличии")" >&2
  printf "  \033[1;32m2)\033[0m lossless \033[0;90m(%s)\033[0m\n" "$(t "CD-quality FLAC (16-bit/44.1kHz)" "FLAC CD-качества")" >&2
  printf "  \033[1;32m3)\033[0m high     \033[0;90m(%s)\033[0m\n" "$(t "320 kbps AAC/lossy" "320 kbps AAC/сжатый")" >&2
  printf "  \033[1;32m4)\033[0m low      \033[0;90m(%s)\033[0m\n" "$(t "compact / mobile" "компактный")" >&2
  local default_opt="1"
  case "$current" in lossless) default_opt="2" ;; high) default_opt="3" ;; low) default_opt="4" ;; esac
  local ch; ch="$(ask "$(t "Quality [1-4]" "Качество [1-4]")" "$default_opt")"
  case "$ch" in 2|lossless) printf "lossless\n" ;; 3|high) printf "high\n" ;; 4|low) printf "low\n" ;; *) printf "hi-res\n" ;; esac
}

read_yadal_template_from_toml() {
  local path="$1"
  [[ -f "$path" ]] || return 0
  python3 - "$path" <<'PY' 2>/dev/null || true
import pathlib, sys, tomllib
data = tomllib.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8", errors="replace"))
val = (data.get("download") or {}).get("output_template")
if isinstance(val, str): print(val)
PY
}

choose_template() {
  local title="$1" old="$2" standard="$3" example="$4" alt="$5" sample="$6"
  [[ -n "$old" ]] || old="$standard"
  local current_label="MiniJinja"
  [[ "$old" == "$standard" ]] && current_label="$example"
  [[ "$old" == "$alt" ]] && current_label="$sample"
  printf "\n\033[1;35m%s\033[0m\n" "$title" >&2
  printf "  \033[1;32m1)\033[0m %s \033[0;36m-> %s\033[0m\n" "$(t "Keep current" "Оставить текущий")" "$current_label" >&2
  printf "  \033[1;32m2)\033[0m %s\n" "$example" >&2
  printf "  \033[1;32m3)\033[0m %s\n" "$sample" >&2
  printf "  \033[1;32m4)\033[0m %s\n" "$(t "Edit MiniJinja" "Редактировать MiniJinja")" >&2
  while true; do
    local choice custom; choice="$(ask "$(t "Preset [1-4]" "Шаблон [1-4]")" "1")"
    case "$choice" in
      1) printf "%s\n" "$old"; return 0 ;;
      2) printf "%s\n" "$standard"; return 0 ;;
      3) printf "%s\n" "$alt"; return 0 ;;
      4)
        if [[ -r /dev/tty && -w /dev/tty ]]; then IFS= read -e -r -i "$old" -p "MiniJinja > " custom < /dev/tty > /dev/tty 2>&1 || true
        else custom="$(ask "MiniJinja" "$old")"; fi
        case "/$custom/" in *'/../'*|//*|*\\*) warn "$(t "Unsafe path pattern rejected" "Небезопасный шаблон пути отклонён")"; continue ;; esac
        [[ "$custom" != *'{{ track.extension }}'* ]] && { warn "$(t "Template must contain {{ track.extension }}" "Шаблон должен содержать {{ track.extension }}")"; continue; }
        printf "%s\n" "$custom"; return 0 ;;
      *) warn "$(t "Invalid option" "Неверный выбор")" ;;
    esac
  done
}

write_yadal_toml_if_safe() {
  local path="$1" tpl="$2" qual="$3"
  if [[ "$tpl" == *$'\n'* || "$tpl" == *$'\r'* ]]; then warn "Multiline template unsupported"; return 0; fi
  mkdir -p "$(dirname "$path")"
  python3 - "$path" "$tpl" "$qual" <<'PY'
import json, os, pathlib, re, sys, tomllib

def main() -> None:
    p, tpl, qual = pathlib.Path(sys.argv[1]), sys.argv[2], sys.argv[3]
    tpl_toml, qual_toml = json.dumps(tpl, ensure_ascii=False), json.dumps(qual, ensure_ascii=False)
    if p.exists():
        lines, out, in_dl, found_dl, seen_tpl, seen_qual = p.read_text(encoding="utf-8").splitlines(), [], False, False, False, False
        def flush() -> None:
            nonlocal seen_tpl, seen_qual
            if not seen_tpl: out.append(f"output_template = {tpl_toml}"); seen_tpl = True
            if not seen_qual: out.append(f"audio_quality = {qual_toml}"); seen_qual = True
        for line in lines:
            st = line.strip()
            if re.match(r"^\[.*\]$", st):
                if in_dl: flush()
                in_dl = (st == "[download]")
                if in_dl: found_dl = True
                out.append(line); continue
            if in_dl and re.match(r"^output_template\s*=", st): out.append(f"output_template = {tpl_toml}"); seen_tpl = True; continue
            if in_dl and re.match(r"^audio_quality\s*=", st): out.append(f"audio_quality = {qual_toml}"); seen_qual = True; continue
            out.append(line)
        if in_dl: flush()
        if not found_dl: out.extend(["", "[download]", f"output_template = {tpl_toml}", f"audio_quality = {qual_toml}"])
        cand = "\n".join(out).rstrip() + "\n"
    else:
        cand = f'[download]\noutput_path = "~/Music/yadal"\noutput_template = {tpl_toml}\naudio_quality = {qual_toml}\nmax_parallel = 5\n[tags]\nenable = true\n'
    tomllib.loads(cand)
    tmp = p.with_name(f".{p.name}.tmp.{os.getpid()}")
    tmp.write_text(cand, encoding="utf-8"); os.replace(tmp, p)

main()
PY
}

naming_menu() {
  local audio_quality="$1"
  local single="$APP_DIR/config_single/yadal/config.toml"
  local album="$APP_DIR/config_album/yadal/config.toml"
  local music="$APP_DIR/config/yadal/config.toml"
  local tpl_single_def='{% if track.artists %}{{ track.artists | join(", ") }}{% elif album.artists %}{{ album.artists | join(", ") }}{% else %}Unknown Artist{% endif %} - {{ album.title }} - {{ track.title }}{% if track.version %} ({{ track.version }}){% endif %}{% if track.explicit %} (Explicit){% endif %}.{{ track.extension }}'
  local tpl_album_def='{% if album.artists %}{{ album.artists | join(", ") }}{% elif track.artists %}{{ track.artists | join(", ") }}{% else %}Unknown Artist{% endif %} - {{ album.title }}{% if album.version %} ({{ album.version }}){% endif %}/{{ "%02d"|format(track.number) }} {{ track.title }}{% if track.version %} ({{ track.version }}){% endif %}{% if track.explicit %} (Explicit){% endif %}.{{ track.extension }}'
  local tpl_music_def='{% if album.artists %}{{ album.artists | join(", ") }}{% elif track.artists %}{{ track.artists | join(", ") }}{% else %}Unknown Artist{% endif %}/{% if album.artists %}{{ album.artists | join(", ") }}{% elif track.artists %}{{ track.artists | join(", ") }}{% else %}Unknown Artist{% endif %} - {{ album.title }}{% if album.version %} ({{ album.version }}){% endif %}/{{ "%02d"|format(track.number) }} {{ track.title }}{% if track.version %} ({{ track.version }}){% endif %}{% if track.explicit %} (Explicit){% endif %}.{{ track.extension }}'
  local old_s old_a old_m
  old_s="$(read_yadal_template_from_toml "$single")"
  old_a="$(read_yadal_template_from_toml "$album")"
  old_m="$(read_yadal_template_from_toml "$music")"
  local tpl_single="${old_s:-$tpl_single_def}" tpl_album="${old_a:-$tpl_album_def}" tpl_music="${old_m:-$tpl_music_def}"
  local alt_single='{% if track.artists %}{{ track.artists | join(", ") }}{% elif album.artists %}{{ album.artists | join(", ") }}{% else %}Unknown Artist{% endif %} - {{ track.title }}{% if track.version %} ({{ track.version }}){% endif %}{% if track.explicit %} (Explicit){% endif %}.{{ track.extension }}'
  local alt_music='{% if album.artists %}{{ album.artists | join(", ") }}{% elif track.artists %}{{ track.artists | join(", ") }}{% else %}Unknown Artist{% endif %}/{{ album.title }}{% if album.version %} ({{ album.version }}){% endif %}/{{ "%02d"|format(track.number) }} {{ track.title }}{% if track.version %} ({{ track.version }}){% endif %}{% if track.explicit %} (Explicit){% endif %}.{{ track.extension }}'
  explain "Filename templates control how yadal names files and folders in DailyDiscovery, Various, and music." "Шаблоны имён определяют структуру файлов и папок при загрузке через yadal."
  if ask_yn "$(t "Choose file naming patterns?" "Настроить шаблоны имён файлов yadal?")" "n"; then
    tpl_single="$(choose_template "$(t "Singles (DailyDiscovery / Various)" "Синглы (DailyDiscovery / Various)")" "$tpl_single" "$tpl_single_def" "Muse - Origin - Bliss.flac" "$alt_single" "Muse - Bliss.flac")"
    tpl_album="$(choose_template "$(t "Albums (Various Albums / ZIP)" "Альбомы (Various Albums / ZIP)")" "$tpl_album" "$tpl_album_def" "Muse - Origin/02 Bliss.flac" "$tpl_music_def" "Muse/Muse - Origin/02 Bliss.flac")"
    tpl_music="$(choose_template "$(t "Music library (music)" "Музыкальная библиотека (music)")" "$tpl_music" "$tpl_music_def" "Muse/Muse - Origin/02 Bliss.flac" "$alt_music" "Muse/Origin/02 Bliss.flac")"
  fi
  write_yadal_toml_if_safe "$single" "$tpl_single" "$audio_quality"
  write_yadal_toml_if_safe "$album" "$tpl_album" "$audio_quality"
  write_yadal_toml_if_safe "$music" "$tpl_music" "$audio_quality"
}

print_manual_nginx_instructions() {
  local ratelimit_snippet="$1" server_snippet="$2"
  echo; log "$(t 'Manual Nginx configuration instructions' 'Инструкция по ручной настройке Nginx')"
  echo "1) Create ${RATELIMIT_CONF}:"
  printf "%s\n\n" "$ratelimit_snippet"
  echo "2) Add inside your Navidrome server { ... } block:"
  printf "%s\n\n" "$server_snippet"
  echo "3) sudo nginx -t && sudo systemctl reload nginx"
}

print_colored_nginx_box() {
  local title="$1" body="$2"
  printf "\n\033[1;36m=== %s ===\033[0m\n" "$title" >&2
  printf "\033[0;90m------------------------------------------------------------------------\033[0m\n" >&2
  while IFS= read -r ln; do
    if [[ "$ln" =~ ^[[:space:]]*# ]]; then
      printf "\033[0;90m%s\033[0m\n" "$ln" >&2
    elif [[ "$ln" =~ ^[[:space:]]*(location|sub_filter|proxy_pass|proxy_set_header|add_header|limit_req|limit_conn|client_max_body_size) ]]; then
      printf "\033[1;32m%s\033[0m\n" "$ln" >&2
    else
      printf "%s\n" "$ln" >&2
    fi
  done <<< "$body"
  printf "\033[0;90m------------------------------------------------------------------------\033[0m\n\n" >&2
}

nginx_config_is_v2_current() {
  local cfg_file="$1"
  [[ -f "$cfg_file" && -f "$RATELIMIT_CONF" ]] || return 1
  grep -F "# --- Daily Discovery BEGIN (v3) ---" "$cfg_file" >/dev/null && \
  grep -F "burst=120" "$cfg_file" >/dev/null && \
  grep -F "rate=300r/m" "$RATELIMIT_CONF" >/dev/null && \
  grep -F "footer_link.js" "$cfg_file" >/dev/null && \
  grep -F "Content-Security-Policy" "$cfg_file" >/dev/null && \
  grep -F 'proxy_set_header Accept-Encoding "";' "$cfg_file" >/dev/null && \
  ! grep -E '^[[:space:]]*sub_filter[[:space:]]+off[[:space:]]*;' "$cfg_file" >/dev/null
}

find_existing_dd_nginx_file() {
  local f real_f
  for f in /etc/nginx/sites-enabled/* /etc/nginx/conf.d/*.conf; do
    [[ -e "$f" ]] || continue
    real_f="$(readlink -f "$f" 2>/dev/null || echo "$f")"
    [[ -f "$real_f" ]] || continue
    if grep -qF "# --- Daily Discovery BEGIN" "$real_f"; then
      printf "%s\n" "$real_f"
      return 0
    fi
  done
  return 1
}

configure_nginx_flow() {
  local port="$1" update_mode="${2:-0}"
  local ratelimit_snippet
  ratelimit_snippet="$(cat <<'EOF'
# /etc/nginx/conf.d/discovery-ratelimit.conf
limit_req_zone $binary_remote_addr zone=discovery_auth:10m rate=300r/m;
limit_req_zone $binary_remote_addr zone=discovery_login:10m rate=10r/m;
limit_conn_zone $binary_remote_addr zone=discovery_conn:10m;
EOF
)"
  local footer_snippet
  footer_snippet="$(cat <<'EOF'
    # --- Daily Discovery FOOTER BEGIN ---
    proxy_set_header Accept-Encoding "";
    sub_filter_once on;
    sub_filter_types text/html;
    sub_filter '</body>' '<script id="dd-footer-loader" src="/run/updatedailydiscovery/static/footer_link.js" defer></script></body>';
    # --- Daily Discovery FOOTER END ---
EOF
)"
  local snippet
  snippet="$(cat <<EOF
# --- Daily Discovery BEGIN (v3) ---
location = /run/updatedailydiscovery/api/auth/login {
    client_max_body_size 64k;
    limit_req zone=discovery_login burst=5 nodelay;
    limit_conn discovery_conn 5;
    limit_req_status 429;
    add_header X-Robots-Tag "noindex, nofollow, noarchive" always;
    add_header X-Content-Type-Options "nosniff" always;
    add_header X-Frame-Options "DENY" always;
    add_header Referrer-Policy "no-referrer" always;
    add_header Permissions-Policy "camera=(), microphone=(), geolocation=(), payment=()" always;
    add_header Content-Security-Policy "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'" always;
    add_header Cache-Control "no-store" always;
    proxy_pass http://127.0.0.1:${port}/api/auth/login;
    proxy_http_version 1.1;
    proxy_set_header Host \$http_host;
    proxy_set_header X-Real-IP \$remote_addr;
    proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto \$scheme;
    proxy_set_header X-Forwarded-Prefix /run/updatedailydiscovery;
}

location ^~ /run/updatedailydiscovery/ {
    gzip on;
    gzip_vary on;
    gzip_types text/css application/javascript application/json image/svg+xml;
    client_max_body_size 20m;
    limit_req zone=discovery_auth burst=120 nodelay;
    limit_conn discovery_conn 15;
    limit_req_status 429;
    add_header X-Robots-Tag "noindex, nofollow, noarchive" always;
    add_header X-Content-Type-Options "nosniff" always;
    add_header X-Frame-Options "DENY" always;
    add_header Referrer-Policy "no-referrer" always;
    add_header Permissions-Policy "camera=(), microphone=(), geolocation=(), payment=()" always;
    add_header Content-Security-Policy "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'" always;
    add_header Cache-Control "no-store" always;
    proxy_pass http://127.0.0.1:${port}/;
    proxy_http_version 1.1;
    proxy_set_header Host \$http_host;
    proxy_set_header X-Real-IP \$remote_addr;
    proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto \$scheme;
    proxy_set_header X-Forwarded-Prefix /run/updatedailydiscovery;
    proxy_read_timeout 1800s;
    proxy_send_timeout 1800s;
    proxy_buffering off;
}
location = /run/updatedailydiscovery { return 301 /run/updatedailydiscovery/; }
# --- Daily Discovery END ---
EOF
)"

  local detected_ng=""
  detected_ng="$(find_existing_dd_nginx_file || true)"
  if [[ "$update_mode" -eq 1 && -n "$detected_ng" ]] && nginx_config_is_v2_current "$detected_ng"; then
    ok "$(t "Nginx configuration ($detected_ng) is already up to date (v3 CSP + footer_link.js + rate=300r/m)." "Конфигурация Nginx ($detected_ng) уже актуальна (v3 CSP + footer_link.js + rate=300r/m).")"
    return 0
  fi

  mkdir -p "$BACKUP_ROOT"
  printf "%s\n\n# Inside Navidrome location / { ... }:\n%s\n\n%s\n" "$ratelimit_snippet" "$footer_snippet" "$snippet" > "$BACKUP_ROOT/nginx_daily_discovery_v2.conf.example"

  if [[ "$update_mode" -eq 1 ]]; then
    warn "$(t "Nginx configuration requires updating (strict CSP, static footer_link.js, no invalid 'sub_filter off;')." "В процессе обновления нужно обновить NGINX (строгий CSP, внешний footer_link.js, удаление невалидного 'sub_filter off;').")"
  fi
  print_colored_nginx_box "Nginx Rate-Limit (${RATELIMIT_CONF})" "$ratelimit_snippet"
  print_colored_nginx_box "Inside Navidrome location / { ... }" "$footer_snippet"
  print_colored_nginx_box "Nginx Server Block (Daily Discovery v3)" "$snippet"
  warn "$(t "Note: Nginx add_header inside location overrides server-level headers (e.g. Strict-Transport-Security/HSTS). Repeat HSTS inside these location blocks if your server block sets it." "Примечание: директива add_header внутри location переопределяет заголовки уровня server (например Strict-Transport-Security/HSTS). При необходимости продублируйте HSTS внутри этих location.")"

  if [[ "$update_mode" -eq 1 ]]; then
    while ! ask_yn "$(t 'Have you read the new Nginx configuration above?' 'Вы прочитали информацию и новый пример конфигурации Nginx выше?')" "n"; do
      warn "$(t 'Please review the highlighted Nginx changes before continuing.' 'Пожалуйста, ознакомьтесь с предлагаемыми изменениями Nginx перед продолжением.')"
    done
  fi

  if ! ask_yn "$(t 'Attempt to update Nginx configuration automatically (with backup & rollback)?' 'Попытаться обновить конфигурацию Nginx автоматически (с бэкапом и откатом при ошибке)?')" "n"; then
    warn "$(t "Recommended: update your Nginx configuration manually after updating the app. Saved example: $BACKUP_ROOT/nginx_daily_discovery_v2.conf.example" "Рекомендуем обновить конфигурацию Nginx самостоятельно после обновления приложения. Пример сохранён в: $BACKUP_ROOT/nginx_daily_discovery_v2.conf.example")"
    return 0
  fi

  local ng_file="$detected_ng" real_ng=""
  while true; do
    ng_file="$(ask_file "$(t 'Nginx site config file' 'Файл конфигурации Nginx')" "${ng_file:-/etc/nginx/sites-enabled/default}")"
    real_ng="$(readlink -f "$ng_file" 2>/dev/null || echo "$ng_file")"
    [[ -f "$real_ng" ]] && break
    warn "$(t "Nginx file not found: $real_ng" "Файл Nginx не найден: $real_ng")"
    ask_yn "$(t 'Retry?' 'Повторить?')" "y" || { warn "$(t "Saved example: $BACKUP_ROOT/nginx_daily_discovery_v2.conf.example" "Пример сохранён в: $BACKUP_ROOT/nginx_daily_discovery_v2.conf.example")"; return 0; }
  done

  local server_count server_idx=1 total_servers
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
  total_servers="$(printf "%s\n" "$server_count" | head -n1)"
  if [[ "${total_servers:-0}" -gt 1 ]]; then
    printf "%s\n" "$server_count" | tail -n +2 | while IFS='|' read -r _ idx lst sn; do echo "  $idx) $lst [$sn]"; done
    server_idx="$(ask "$(t 'Select server block number' 'Выберите номер server-блока')" "1")"
  fi

  local candidate; candidate="$(mktemp)"
  python3 - "$real_ng" "$candidate" "$snippet" "$footer_snippet" "$server_idx" <<'PY'
import pathlib, re, sys

src = pathlib.Path(sys.argv[1])
dst = pathlib.Path(sys.argv[2])
snippet = sys.argv[3]
footer_snippet = sys.argv[4]
target_idx = int(sys.argv[5])

def find_block_end(s: str, open_brace_pos: int) -> int:
    depth, in_s, in_d, esc = 0, False, False, False
    for i in range(open_brace_pos, len(s)):
        ch = s[i]
        if esc:
            esc = False
            continue
        if ch == "\\" and in_d:
            esc = True
            continue
        if ch == "'" and not in_d:
            in_s = not in_s
            continue
        if ch == '"' and not in_s:
            in_d = not in_d
            continue
        if in_s or in_d:
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i
    return -1

txt = src.read_text(encoding="utf-8")
# Remove previous Daily Discovery main and footer blocks cleanly
txt = re.sub(r"[ \t]*# --- Daily Discovery BEGIN(?: \(v\d+\))? ---.*?# --- Daily Discovery END ---\n?", "", txt, flags=re.S)
txt = re.sub(r"[ \t]*# --- Daily Discovery FOOTER BEGIN ---.*?# --- Daily Discovery FOOTER END ---\n?", "", txt, flags=re.S)
# Safety: strip any stray invalid 'sub_filter off;' lines inside DD edits
txt = re.sub(r"^[ \t]*sub_filter[ \t]+off[ \t]*;\n?", "", txt, flags=re.M)

matches = list(re.finditer(r"\bserver\s*\{", txt))
if not matches:
    sys.exit(2)
m_srv = matches[target_idx - 1 if 1 <= target_idx <= len(matches) else 0]
srv_open = m_srv.end() - 1
srv_end = find_block_end(txt, srv_open)
if srv_end == -1:
    sys.exit(2)

# Insert Daily Discovery locations just before closing brace of server block
srv_body = txt[srv_open + 1:srv_end]

# Inject footer sub_filter + Accept-Encoding "" strictly inside Navidrome's location / { ... }
loc_root_m = re.search(r"(^|\n)([ \t]*location[ \t]+/[ \t]*\{)", srv_body)
if loc_root_m:
    loc_open = loc_root_m.end() - 1
    loc_end = find_block_end(srv_body, loc_open)
    if loc_end != -1:
        srv_body = (
            srv_body[:loc_end].rstrip()
            + "\n"
            + footer_snippet
            + "\n"
            + srv_body[loc_end:]
        )
        print("[OK] Injected footer sub_filter & Accept-Encoding \"\" into Navidrome location /", file=sys.stderr)
else:
    print("[WARN] Could not find 'location / {' inside server block; add footer sub_filter manually to Navidrome location /.", file=sys.stderr)

new_txt = txt[:srv_open + 1] + srv_body.rstrip() + "\n\n" + snippet + "\n" + txt[srv_end:]
dst.write_text(new_txt, encoding="utf-8")
PY

  if ! ask_yn "$(t 'Apply this updated Nginx configuration now?' 'Применить эту обновлённую конфигурацию Nginx сейчас?')" "y"; then
    rm -f "$candidate"
    warn "$(t "Skipped applying Nginx change. Saved example: $BACKUP_ROOT/nginx_daily_discovery_v2.conf.example" "Применение отменено. Пример сохранён в: $BACKUP_ROOT/nginx_daily_discovery_v2.conf.example")"
    return 0
  fi

  local ts backup rl_existed=0 rl_backup=""
  ts="$(date +%Y%m%d_%H%M%S)"; backup="$BACKUP_ROOT/$(basename "$real_ng").${ts}.bak"
  if [[ -f "$RATELIMIT_CONF" ]]; then rl_existed=1; rl_backup="$BACKUP_ROOT/$(basename "$RATELIMIT_CONF").${ts}.bak"; cp -a "$RATELIMIT_CONF" "$rl_backup"; fi
  cp -a "$real_ng" "$backup"
  mkdir -p "$(dirname "$RATELIMIT_CONF")"
  printf "%s\n" "$ratelimit_snippet" > "$RATELIMIT_CONF"
  cp -f "$candidate" "$real_ng"; rm -f "$candidate"
  if nginx -t && systemctl reload nginx; then ok "Nginx reloaded (backup: $backup)"
  else
    cp -a "$backup" "$real_ng"
    if [[ "$rl_existed" -eq 1 ]]; then cp -a "$rl_backup" "$RATELIMIT_CONF"; else rm -f "$RATELIMIT_CONF"; fi
    nginx -t >/dev/null 2>&1 && systemctl reload nginx || true
    err "Nginx test/reload failed; rolled back"
  fi
}
deploy_files_and_perms() {
  mkdir -p "$APP_DIR" "$STATE_DIR/users" "$LOGS_DIR" "$APP_DIR/discovery_modules/providers" \
           "$APP_DIR/static" "$APP_DIR/config/yadal/.cache" "$APP_DIR/config_single/yadal" "$APP_DIR/config_album/yadal"
  enable_install_log
  local f src_f dst_f
  for f in daily_discovery.py mb_prefetch.py web_panel.py index.html requirements.txt install.sh .env.example README.md SECURITY.md THIRD_PARTY_NOTICES.md LICENSE LICENSE-yadal-GPL3.txt version.txt; do
    src_f="$SRC_DIR/$f"; dst_f="$APP_DIR/$f"
    if [[ -f "$src_f" && "$(readlink -f "$src_f")" != "$(readlink -f "$dst_f" 2>/dev/null || echo "$dst_f")" ]]; then
      cp -f "$src_f" "$dst_f"
    fi
  done
  if [[ -d "$SRC_DIR/discovery_modules" && "$(readlink -f "$SRC_DIR/discovery_modules")" != "$(readlink -f "$APP_DIR/discovery_modules")" ]]; then
    cp -rf "$SRC_DIR/discovery_modules/." "$APP_DIR/discovery_modules/"
  fi
  if [[ -d "$SRC_DIR/static" && "$(readlink -f "$SRC_DIR/static")" != "$(readlink -f "$APP_DIR/static")" ]]; then
    cp -rf "$SRC_DIR/static/." "$APP_DIR/static/"
  fi
  if [[ -d "$SRC_DIR/docs" && "$(readlink -f "$SRC_DIR/docs")" != "$(readlink -f "$APP_DIR/docs" 2>/dev/null || echo "$APP_DIR/docs")" ]]; then
    mkdir -p "$APP_DIR/docs"; cp -rf "$SRC_DIR/docs/." "$APP_DIR/docs/"
  fi
  if [[ -d "$SRC_DIR/licenses" && "$(readlink -f "$SRC_DIR/licenses")" != "$(readlink -f "$APP_DIR/licenses" 2>/dev/null || echo "$APP_DIR/licenses")" ]]; then
    mkdir -p "$APP_DIR/licenses"; cp -rf "$SRC_DIR/licenses/." "$APP_DIR/licenses/"
  fi

  # Write version.txt from source git commit message + short SHA
  if command -v git >/dev/null 2>&1 && git -C "$SRC_DIR" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    local _v_sha _v_subj _v_line
    _v_sha="$(git -C "$SRC_DIR" rev-parse --short HEAD 2>/dev/null || true)"
    _v_subj="$(git -C "$SRC_DIR" log -1 --format=%s 2>/dev/null || true)"
    _v_line="$(python3 - "$_v_subj" "$_v_sha" <<'PY_VER'
import re, sys
subj, sha = sys.argv[1].strip(), sys.argv[2].strip()
m = re.search(r"\bv?\d+\.\d+(?:\.\d+)?(?:-[A-Za-z0-9._-]+)?\b", subj)
if m:
    vt = m.group(0)
    if not vt.startswith("v"):
        vt = "v" + vt
    print(f"{vt} ({sha})" if sha else vt)
else:
    print(sha or "dev")
PY_VER
)"
    printf "%s\n" "$_v_line" > "$APP_DIR/version.txt"
    chmod 0640 "$APP_DIR/version.txt" || true
  fi
  rm -f "$APP_DIR/i18n.py"
  rm -rf "$APP_DIR/__pycache__"

  apply_app_permissions
  check_yadal_sessions || true
  apply_app_permissions
}

setup_venv() {
  log "$(t 'Preparing Python virtualenv and dependencies (may take 1-2 minutes)...' 'Подготовка Python venv и установка зависимостей (может занять 1–2 минуты)...')"
  python3 -m venv "$APP_DIR/venv"
  [[ -d "$APP_DIR/venv/bin" ]] && find "$APP_DIR/venv/bin" -maxdepth 1 -type f -exec chmod 0750 {} + 2>/dev/null || true
  local pip_pid hb_pid="" pip_rc=0
  "$APP_DIR/venv/bin/pip" install --no-input -r "$APP_DIR/requirements.txt" &
  pip_pid=$!
  (
    local sec=0
    while kill -0 "$pip_pid" 2>/dev/null; do
      sleep 10
      sec=$((sec + 10))
      if kill -0 "$pip_pid" 2>/dev/null; then
        printf "[..] %s (%ss)\n" "$(t 'Still installing Python dependencies...' 'Идёт установка Python-зависимостей...')" "$sec" >&2
      else
        break
      fi
    done
  ) &
  hb_pid=$!
  set +e
  wait "$pip_pid"
  pip_rc=$?
  set -e
  kill "$hb_pid" 2>/dev/null || true
  wait "$hb_pid" 2>/dev/null || true
  if [[ "$pip_rc" -ne 0 ]]; then
    return "$pip_rc"
  fi
  chown -R root:"$SVC_GROUP" "$APP_DIR/venv"
  chmod -R u+rwX,g+rX,g-w,o-rwx "$APP_DIR/venv"
  [[ -d "$APP_DIR/venv/bin" ]] && find "$APP_DIR/venv/bin" -maxdepth 1 -type f -exec chmod 0750 {} + 2>/dev/null || true
}

run_db_migration() {
  local force_sess="${1:-0}"
  local py_force="False"
  [[ "$force_sess" == "1" ]] && py_force="True"

  local report_json
  report_json="$(run_as_svc env PYTHONPATH="$APP_DIR" "$APP_DIR/venv/bin/python" -c \
    "import json; from discovery_modules.db import migrate_legacy_json_if_needed; print(json.dumps(migrate_legacy_json_if_needed(force_session_overwrite=${py_force}, on_corrupted='keep'), ensure_ascii=False))")"

  local repaired_list corrupted_list
  repaired_list="$(python3 -c 'import json,sys; d=json.loads(sys.argv[1]); print("\n".join(d.get("repaired") or []))' "$report_json" 2>/dev/null || true)"
  corrupted_list="$(python3 -c 'import json,sys; d=json.loads(sys.argv[1]); print("\n".join(d.get("corrupted") or []))' "$report_json" 2>/dev/null || true)"

  if [[ -n "$repaired_list" ]]; then
    warn "$(t "Automatically repaired and imported legacy JSON caches:" "Автоматически восстановлены и импортированы повреждённые кэши:")"
    printf "  %s\n" "$repaired_list"
  fi

  if [[ -n "$corrupted_list" ]]; then
    warn "$(t "The following legacy JSON cache files are corrupted and could not be auto-repaired:" "Обнаружены повреждённые JSON-файлы кэша, которые не удалось восстановить автоматически:")"
    printf "  %s\n" "$corrupted_list"
    if ask_yn "$(t "Clear corrupted caches (rename to .corrupted.bak) so they reset and rebuild cleanly?" "Очистить битые кэши (переименовать в .corrupted.bak), чтобы они обнулились и пересобрались при дальнейшей работе?")" "y"; then
      run_as_svc env PYTHONPATH="$APP_DIR" "$APP_DIR/venv/bin/python" -c \
        "from discovery_modules.db import migrate_legacy_json_if_needed; migrate_legacy_json_if_needed(force_session_overwrite=${py_force}, on_corrupted='reset')"
      ok "$(t 'Corrupted caches moved to .corrupted.bak; clean migration completed' 'Битые кэши перенесены в .corrupted.bak; миграция завершена')"
    else
      warn "$(t 'Corrupted files kept untouched. Fix them manually; migration will retry on next run.' 'Битые файлы оставлены без изменений. Исправьте их вручную — миграция повторится после исправления.')"
    fi
  fi

  ok "$(t 'SQLite DB initialized & sessions encrypted' 'База SQLite инициализирована, сессии зашифрованы')"
}

sync_admin_db_from_env() {
  local only_missing="${1:-0}" py_om="False"
  [[ "$only_missing" == "1" ]] && py_om="True"
  run_as_svc env PYTHONPATH="$APP_DIR" "$APP_DIR/venv/bin/python" -c "from discovery_modules.db import sync_admin_from_env; sync_admin_from_env(only_missing=${py_om})"
  ok "$(t 'Admin settings synchronized to SQLite DB' 'Настройки администратора синхронизированы в SQLite')"
}

collect_env() {
  local current_svc_user="$SVC_USER" chosen_lang="$UI_LANG" desired_app_mode="${APP_MODE:-full}"
  load_env_safe "$APP_DIR/.env"
  SVC_USER="$current_svc_user"; UI_LANG="$chosen_lang"; export APP_MODE="$desired_app_mode"
  [[ -n "$DETECTED_TIDAL_COUNTRY" ]] && TIDAL_COUNTRY="$DETECTED_TIDAL_COUNTRY"

  explain "Address of your Navidrome server (used for SSO login and Subsonic API)." "Адрес вашего сервера Navidrome (используется для SSO-входа и Subsonic API)."
  local nd_url; nd_url="$(ask "Navidrome URL" "${NAVIDROME_URL:-http://127.0.0.1:4533}")"
  if [[ -n "${ND_TOKEN:-}" && -n "${ND_SALT:-}" ]] && check_navidrome_token "$nd_url" "${ND_USER:-admin}" "$ND_TOKEN" "$ND_SALT"; then
    if ask_yn "$(t 'Re-authenticate Navidrome Subsonic token anyway?' 'Перевыпустить Subsonic-токен Navidrome заново?')" "n"; then
      prompt_navidrome_token_auth "$nd_url" "${ND_USER:-admin}" || { [[ "$ACTIVATE_NAVIDROME" -eq 1 ]] && return 1 || true; }
    fi
  else
    prompt_navidrome_token_auth "$nd_url" "${ND_USER:-admin}" || { [[ "$ACTIVATE_NAVIDROME" -eq 1 ]] && return 1 || true; }
  fi

  explain "Optional path to navidrome.db (opened strictly Read-Only to auto-suggest library paths)." "Необязательный путь к navidrome.db (открывается строго Read-Only для автоподсказки библиотек)."
  local nd_db; nd_db="$(ask_file "Navidrome DB path (optional)" "${NAVIDROME_DB_PATH:-/var/lib/navidrome/navidrome.db}")"

  explain "ListenBrainz username & token for personal recommendations and Weekly Exploration/Jams playlists." "Имя пользователя и токен ListenBrainz для рекомендаций и плейлистов Weekly Exploration/Jams."
  security_warn "ListenBrainz token is stored in .env (chmod 0600) and encrypted in SQLite." "Токен ListenBrainz хранится в .env (chmod 0600) и в зашифрованном виде в SQLite."
  local lb_user lb_token
  lb_user="$(ask "ListenBrainz user" "${LISTENBRAINZ_USER:-}")"
  while true; do
    lb_token="$(ask_secret "ListenBrainz token" "${LISTENBRAINZ_TOKEN:-}")"
    check_listenbrainz_token "$lb_token" && break
    ask_yn "$(t 'Retry ListenBrainz token?' 'Повторить ввод токена ListenBrainz?')" "y" || break
  done

  explain "Localhost port for the FastAPI Web UI (proxied via Nginx)." "Локальный порт веб-панели FastAPI (проксируется через Nginx)."
  local web_port; web_port="$(ask "Web UI port" "${WEB_PORT:-8765}")"

  explain "MusicBrainz API requires a contact site URL and email in User-Agent." "API MusicBrainz требует указывать URL сайта и email в заголовке User-Agent."
  local ua_url ua_email mb_ua
  ua_url="$(ask "Site URL" "${SITE_URL:-https://example.com}")"
  ua_email="$(ask "Contact email" "admin@example.com")"
  SITE_URL_INPUT="$(normalize_dir_path "$ua_url")"
  mb_ua="DailyDiscoveryYadal/1.0 (${SITE_URL_INPUT}; ${ua_email})"

  local nc_enabled="0" nc_occ="" nc_user="${NEXTCLOUD_USER:-}" nc_music="${NC_PATH_MUSIC:-}" nc_disc="${NC_PATH_DISCOVERY:-}" nc_var="${NC_PATH_VARIOUS:-}" nc_var_alb="${NC_PATH_VARIOUS_ALBUMS:-}"
  local nc_default="n"; [[ "${NEXTCLOUD_ENABLED:-0}" == "1" ]] && nc_default="y"
  explain "Enable Nextcloud occ files:scan if your music folders are inside Nextcloud." "Включите Nextcloud occ files:scan, если музыкальные папки находятся в Nextcloud."
  if ask_yn "$(t 'Enable Nextcloud occ scan?' 'Включить сканирование Nextcloud (occ)?')" "$nc_default"; then
    nc_enabled="1"
    local nc_def="${NEXTCLOUD_OCC_CMD:-php /var/www/nextcloud/occ}"
    if command -v docker >/dev/null 2>&1; then
      local nc_c; nc_c="$(docker ps --format '{{.Names}}' 2>/dev/null | grep -i nextcloud | head -n1 || true)"
      if [[ -n "$nc_c" && -z "${NEXTCLOUD_OCC_CMD:-}" ]]; then nc_def="docker exec -u www-data ${nc_c} php /var/www/html/occ"; fi
    fi
    nc_occ="$(ask "occ command" "$nc_def")"
    nc_user="$(ask "Nextcloud user" "${NEXTCLOUD_USER:-admin}")"
    nc_music="$(ask_dir "Nextcloud path for music" "$nc_music")"
    nc_disc="$(ask_dir "Nextcloud path for DailyDiscovery" "$nc_disc")"
    nc_var="$(ask_dir "Nextcloud path for Various" "$nc_var")"
    nc_var_alb="$(ask_dir "Nextcloud path for Various Albums" "$nc_var_alb")"
  fi

  explain "Default music directories for the admin user (other users configure theirs in Web UI)." "Папки библиотеки по умолчанию для администратора (остальные пользователи настраивают свои в веб-панели)."
  local music_root discovery_dir various_dir various_albums_dir
  music_root="$(ask_dir "$(t "Music library directory" "Директория с музыкальной библиотекой")" "${MUSIC_ROOT:-/srv/music}")"
  discovery_dir="$(ask_dir "$(t "DailyDiscovery directory" "Директория DailyDiscovery")" "${DISCOVERY_DIR:-${music_root}/DailyDiscovery}")"
  various_dir="$(ask_dir "$(t "Various directory" "Директория Various")" "${VARIOUS_DIR:-${music_root}/Various}")"
  various_albums_dir="$(ask_dir "$(t "Various Albums directory" "Директория Various Albums")" "${VARIOUS_ALBUMS_DIR:-${music_root}/Various Albums}")"

  local audio_quality; audio_quality="$(choose_yadal_quality "${YADAL_QUALITY:-hi-res}")"
  naming_menu "$audio_quality"

  export SVC_USER UI_LANG LANG="$SYS_LOCALE" LC_ALL="$SYS_LOCALE"
  export STATE_DIR="$STATE_DIR" DB_FILE="$STATE_DIR/daily_discovery.db"
  export STATE_FILE="$STATE_DIR/discovery_state.json" BLACKLIST_FILE="$STATE_DIR/discovery_blacklist.json"
  export MB_CACHE_FILE="$STATE_DIR/mb_cache.json" RETRY_QUEUE_FILE="$STATE_DIR/mb_retry_queue.json"
  export LOGS_DIR="$LOGS_DIR" LOG_FILE="$APP_LOG_FILE"
  export NAVIDROME_URL="$nd_url" NAVIDROME_DB_PATH="$nd_db"
  export LISTENBRAINZ_USER="$lb_user" LISTENBRAINZ_TOKEN="$lb_token" MB_USER_AGENT="$mb_ua" SITE_URL="$SITE_URL_INPUT"
  export WEB_PORT="$web_port"
  export YADAL_BIN="$YADAL_BIN_SELECTED" YADAL_INSTALL_SOURCE="$YADAL_INSTALL_SOURCE" YADAL_QUALITY="$audio_quality" TIDAL_COUNTRY="${TIDAL_COUNTRY:-US}"
  export YAMDL_BIN="$YAMDL_BIN_SELECTED" GAMDL_ENABLED="$GAMDL_ENABLED_VAL"
  export NEXTCLOUD_ENABLED="$nc_enabled" NEXTCLOUD_OCC_CMD="$nc_occ" NEXTCLOUD_USER="$nc_user"
  export NC_PATH_MUSIC="$nc_music" NC_PATH_DISCOVERY="$nc_disc" NC_PATH_VARIOUS="$nc_var" NC_PATH_VARIOUS_ALBUMS="$nc_var_alb"
  export MUSIC_ROOT="$music_root" DISCOVERY_DIR="$discovery_dir" VARIOUS_DIR="$various_dir" VARIOUS_ALBUMS_DIR="$various_albums_dir"
  export RETENTION_DAYS="${RETENTION_DAYS:-30}" MB_RETRY_DELAY_MINUTES="${MB_RETRY_DELAY_MINUTES:-15}" CRON_SLEEP_MAX_SEC="${CRON_SLEEP_MAX_SEC:-129600}"

  write_env_file "$APP_DIR/.env" "1"
  chown "$SVC_USER:$SVC_GROUP" "$APP_DIR/.env"; chmod 0600 "$APP_DIR/.env"
  configure_nginx_flow "$web_port"
}

install_logrotate() {
  [[ -d /etc/logrotate.d ]] || return 0
  cat > /etc/logrotate.d/daily-discovery <<EOF
${LOGS_DIR}/*.log {
    monthly
    maxsize 50M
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
  local music_root="${MUSIC_ROOT:-/srv/music}" web_port="${WEB_PORT:-8765}" log_file="$APP_LOG_FILE" state_lock="${STATE_LOCK:-$STATE_DIR/daily_discovery.lock}"
  local py_bin="${APP_DIR}/venv/bin/python"
  [[ -x "$py_bin" ]] || py_bin="/usr/bin/python3"
  local extra_rw_paths=""
  local db_for_rw="${DB_FILE:-$STATE_DIR/daily_discovery.db}"
  extra_rw_paths="$(python3 - "$db_for_rw" "$music_root" "${YADAL_TMP_DIR:-}" <<'PY_RW' 2>/dev/null || printf '%s' "$music_root"
import sqlite3, sys
from pathlib import Path
db_p = Path(sys.argv[1])
seen = []
def add_p(raw: str) -> None:
    s = (raw or "").strip()
    if not s or not s.startswith("/") or any(c in s for c in ("\n", "\r", "\x00")):
        return
    if s not in seen:
        seen.append(s)
add_p(sys.argv[2])
if sys.argv[3].strip():
    add_p(sys.argv[3].strip())
if db_p.is_file():
    try:
        conn = sqlite3.connect(f"file:{db_p}?mode=ro", uri=True, timeout=5.0)
        try:
            for (mr,) in conn.execute("SELECT DISTINCT music_root FROM user_storage WHERE music_root != ''").fetchall():
                add_p(str(mr or ""))
        finally:
            conn.close()
    except Exception:
        pass
out = []
for p in seen:
    if any(ch.isspace() for ch in p):
        out.append('"' + p.replace('\\', '\\\\').replace('"', '\\"') + '"')
    else:
        out.append(p)
print(" ".join(out))
PY_RW
)"

  mkdir -p "$LOGS_DIR" "$STATE_DIR"; touch "$log_file"
  chown -R "$SVC_USER:$SVC_GROUP" "$LOGS_DIR" "$STATE_DIR"; chmod 0750 "$STATE_DIR"; chmod 0640 "$log_file"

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
ExecStart=${APP_DIR}/venv/bin/uvicorn web_panel:app --host 127.0.0.1 --port ${web_port} --workers 1 --proxy-headers --forwarded-allow-ips=127.0.0.1
Restart=always
RestartSec=5
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
PrivateDevices=true
ProtectKernelTunables=true
ProtectKernelModules=true
ProtectControlGroups=true
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
LockPersonality=true
CapabilityBoundingSet=
UMask=0027
ReadWritePaths=${LOGS_DIR} ${STATE_DIR} ${APP_DIR}/plugins/ytdlp/trigger ${APP_DIR}/config ${APP_DIR}/config_single ${APP_DIR}/config_album /tmp /dev/shm ${extra_rw_paths}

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
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
PrivateDevices=true
ProtectKernelTunables=true
ProtectKernelModules=true
ProtectControlGroups=true
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
LockPersonality=true
CapabilityBoundingSet=
UMask=0027
ReadWritePaths=${LOGS_DIR} ${STATE_DIR} /tmp /dev/shm
ExecStart=${py_bin} -u ${APP_DIR}/mb_prefetch.py
EOF

  cat > /etc/systemd/system/discovery-mb-prefetch.timer <<EOF
[Unit]
Description=Prefetch MusicBrainz recording cache
[Timer]
OnCalendar=*:0/20
RandomizedDelaySec=5m
Persistent=true
[Install]
WantedBy=timers.target
EOF

  install_logrotate
  install_ytdlp_updater_units
  systemctl daemon-reload
  if [[ "${APP_MODE:-full}" == "downloaders_only" ]]; then
    systemctl stop discovery-mb-prefetch.timer discovery-mb-prefetch.service 2>/dev/null || true
    systemctl disable discovery-mb-prefetch.timer 2>/dev/null || true
    systemctl enable --now discovery-web.service
    systemctl restart discovery-web.service
    remove_project_cron_for_user "$SVC_USER" || true
    ok "$(t 'Standalone mode: web panel active; prefetch timer and discovery cron disabled.' 'Автономный режим: веб-панель активна; таймер прогрева и cron отключены.')"
    return 0
  fi

  systemctl enable --now discovery-web.service discovery-mb-prefetch.timer
  systemctl restart discovery-web.service

  command -v crontab >/dev/null 2>&1 || { warn "crontab not found"; return 0; }
  local cron_line="0 4 * * 2 cd ${APP_DIR} && ${py_bin} ${APP_DIR}/daily_discovery.py --cron >/dev/null 2>> ${log_file}"
  local old_cron rc=0 tmp_cron; tmp_cron="$(mktemp)"
  set +e; old_cron="$(crontab -u "$SVC_USER" -l 2>&1)"; rc=$?; set -e
  if [[ "$rc" -eq 0 ]]; then
    mkdir -p "$BACKUP_ROOT"
    printf "%s\n" "$old_cron" > "${BACKUP_ROOT}/crontab_${SVC_USER}.$(date +%Y%m%d_%H%M%S).bak"
    printf "%s\n" "$old_cron" | grep -vF "${APP_DIR}/daily_discovery.py" > "$tmp_cron" || true
  elif ! printf "%s" "$old_cron" | grep -qi "no crontab"; then rm -f "$tmp_cron"; return 0; fi
  echo "$cron_line" >> "$tmp_cron"
  crontab -u "$SVC_USER" "$tmp_cron"; rm -f "$tmp_cron"
  if [[ "$USER_CHANGED" -eq 1 && -n "$PREV_SVC_USER" && "$PREV_SVC_USER" != "$SVC_USER" ]]; then
    remove_project_cron_for_user "$PREV_SVC_USER" || true
  fi
}

print_final_summary() {
  load_env_safe "$APP_DIR/.env"
  local base_url; base_url="$(normalize_dir_path "${SITE_URL:-$SITE_URL_INPUT}")"
  WEB_UI_URL="${base_url}/run/updatedailydiscovery/"
  log "$(t 'Installation summary' 'Итоговая сводка установки')"
  echo "1. Systemd: discovery-web.service, discovery-mb-prefetch.{service,timer}, discovery-ytdlp-update.{service,timer,path}"
  echo "2. Web UI: ${WEB_UI_URL}"
  echo "3. Management: --check | --dry-run | --update | --localupdate | --restore | --reconfigure | --downloaders-only | --activate-navidrome | --reset-admin-password | --renew-session | --lang | --remove"
  echo "4. Logs: ${APP_LOG_FILE} | Install log: ${INSTALL_LOG_FILE}"
  echo "5. Backups: ${BACKUP_SNAPSHOTS_DIR} | Separate master keys: ${BACKUP_KEYS_DIR}"
}

[[ "$MODE" == "check" ]] && run_check
[[ "$MODE" == "remove" ]] && run_remove
[[ "$MODE" == "restore" ]] && run_restore_menu
if [[ "$MODE" == "dry_run" ]]; then detect_previous_service_user; SVC_USER="${PREV_SVC_USER:-navidrome}"; load_env_safe "$APP_DIR/.env"; run_as_svc "$APP_DIR/venv/bin/python" "$APP_DIR/daily_discovery.py" --dry-run; exit $?; fi

detect_distro

if [[ "$MODE" == "lang" ]]; then
  case "$UI_LANG_ARG" in en|ru) ;; *) err "Use en or ru"; exit 1 ;; esac
  detect_previous_service_user; SVC_USER="${PREV_SVC_USER:-navidrome}"; SVC_GROUP="$(id -gn "$SVC_USER" 2>/dev/null || echo "$SVC_USER")"
  load_env_safe "$APP_DIR/.env"; UI_LANG="$UI_LANG_ARG"; ensure_system_locale "$UI_LANG"
  export UI_LANG LANG="$SYS_LOCALE" LC_ALL="$SYS_LOCALE"
  if [[ -f "$APP_DIR/.env" ]]; then write_env_file "$APP_DIR/.env" "1"; chown "$SVC_USER:$SVC_GROUP" "$APP_DIR/.env"; chmod 0600 "$APP_DIR/.env"; fi
  if [[ -x "$APP_DIR/venv/bin/python" ]]; then
    run_as_svc env PYTHONPATH="$APP_DIR" "$APP_DIR/venv/bin/python" -c "from discovery_modules.db import init_db, set_setting; init_db(); set_setting('ui_lang', '${UI_LANG}')" || warn "Failed to sync ui_lang in SQLite"
  fi
  systemctl restart discovery-web.service || { err "Failed to restart discovery-web.service"; exit 1; }
  ok "Language set to ${UI_LANG}"; exit 0
fi

choose_language
maybe_wrap_in_screen

if [[ "$MODE" == "renew_session" ]]; then
  detect_previous_service_user; SVC_USER="${PREV_SVC_USER:-navidrome}"; SVC_GROUP="$(id -gn "$SVC_USER" 2>/dev/null || echo "$SVC_USER")"
  load_env_safe "$APP_DIR/.env"; YADAL_BIN_SELECTED="${YADAL_BIN:-$APP_DIR/plugins/yadal/yadal}"
  enable_install_log
  if run_renew_session_menu; then
    if detect_tidal_country_from_session && [[ -f "$APP_DIR/.env" ]]; then
      write_env_file "$APP_DIR/.env" "1"; chown "$SVC_USER:$SVC_GROUP" "$APP_DIR/.env"; chmod 0600 "$APP_DIR/.env"
    fi
    if [[ -x "$APP_DIR/venv/bin/python" ]]; then
      run_db_migration "1"
      encrypt_and_purge_plaintext_yadal_sessions "1"
    fi
    if systemctl is-active --quiet discovery-web.service 2>/dev/null; then
      systemctl restart discovery-web.service || true
    fi
  fi
  hold_screen_before_exit; exit 0
fi

if [[ "$MODE" == "reset_admin_password" ]]; then
  detect_previous_service_user; SVC_USER="${PREV_SVC_USER:-navidrome}"; SVC_GROUP="${PREV_SVC_GROUP:-$(id -gn "$SVC_USER")}"
  load_env_safe "$APP_DIR/.env"
  if [[ "${APP_MODE:-full}" != "downloaders_only" ]]; then
    warn "$(t 'Server is in full Navidrome SSO mode; passwords are managed by Navidrome.' 'Сервер работает в режиме Navidrome SSO; пароли управляются в Navidrome.')"
    exit 1
  fi
  prompt_local_admin_auth
  systemctl restart discovery-web.service || true
  exit 0
fi

activate_navidrome_flow() {
  detect_previous_service_user; SVC_USER="${PREV_SVC_USER:-navidrome}"; SVC_GROUP="${PREV_SVC_GROUP:-$(id -gn "$SVC_USER")}"; export SVC_USER
  load_env_safe "$APP_DIR/.env"
  local prev_local_admin=""
  prev_local_admin="$(run_as_svc env PYTHONPATH="$APP_DIR" "$APP_DIR/venv/bin/python" -c "from discovery_modules.db import init_db; from discovery_modules.local_auth import get_primary_local_admin; init_db(); print(get_primary_local_admin())" 2>/dev/null || true)"
  log "$(t 'Activating full Navidrome SSO mode...' 'Активация полного режима с Navidrome SSO...')"
  export APP_MODE="full"
  collect_env || { err "$(t 'Navidrome activation aborted; local authentication kept intact.' 'Активация Navidrome прервана; локальный вход сохранён без изменений.')"; return 1; }
  export APP_MODE="full"
  write_env_file "$APP_DIR/.env" "1" || { err "Failed to write .env"; return 1; }
  chown "$SVC_USER:$SVC_GROUP" "$APP_DIR/.env"; chmod 0600 "$APP_DIR/.env"

  if ! grep -qE '^APP_MODE="full"$' "$APP_DIR/.env"; then
    err "$(t 'APP_MODE="full" verification failed in .env; refusing to disable local auth!' 'Проверка APP_MODE="full" в .env не пройдена; отказ от отключения локальной авторизации!')"
    return 1
  fi
  if ! check_navidrome_token "${NAVIDROME_URL:-http://127.0.0.1:4533}" "${ND_USER:-}" "${ND_TOKEN:-}" "${ND_SALT:-}"; then
    err "$(t 'Navidrome admin token verification failed; refusing to disable local auth!' 'Проверка токена администратора Navidrome не пройдена; отказ от отключения локальной авторизации!')"
    return 1
  fi

  if [[ -n "$prev_local_admin" && -n "${ND_USER:-}" && "$prev_local_admin" != "$ND_USER" ]]; then
    log "$(t "Migrating storage & encrypted provider sessions: $prev_local_admin -> $ND_USER" "Перенос хранилища и перешифровка сессий провайдеров: $prev_local_admin -> $ND_USER")"
    if ! run_as_svc env PYTHONPATH="$APP_DIR" "$APP_DIR/venv/bin/python" - "$prev_local_admin" "$ND_USER" <<'PYMIG'
import json, sys
from discovery_modules.local_auth import migrate_user_identity
print(json.dumps(migrate_user_identity(sys.argv[1], sys.argv[2]), ensure_ascii=False))
PYMIG
    then
      err "$(t 'Identity migration failed; refusing to disable local auth!' 'Перенос учётной записи не удался; отказ от отключения локальной авторизации!')"
      return 1
    fi
  fi
  run_as_svc env PYTHONPATH="$APP_DIR" "$APP_DIR/venv/bin/python" -c "from discovery_modules.local_auth import disable_local_auth; disable_local_auth()"
  ok "$(t 'Built-in local authentication disabled; all local sessions revoked. Navidrome SSO is now active.' 'Встроенная локальная аутентификация отключена; все локальные сессии отозваны. Активен Navidrome SSO.')"
  sync_admin_db_from_env 1
  install_units_and_cron
}

if [[ "$MODE" == "install" ]]; then
  choose_service_user
  [[ "$PKG_MGR" == "apt" ]] && apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y python3 python3-venv curl cron logrotate sudo ca-certificates locales ffmpeg
  ensure_curl_installed
  ensure_ffmpeg_installed
  ensure_system_locale "$UI_LANG"
  deploy_files_and_perms
  setup_venv
  if confirm_providers_disclaimer; then
    acquire_yadal_binary
    acquire_yamdl_binary
    acquire_yamdl_native_plugin
    acquire_gamdl
    acquire_ytdlp_binary
    acquire_streamrip_deezer
    run_yadal_pkce_auth
  fi
  if [[ "$DOWNLOADERS_ONLY" -eq 1 ]]; then
    export APP_MODE="downloaders_only"
    collect_env_downloaders_only
    run_db_migration "1"
    prompt_local_admin_auth
    sync_local_admin_storage_from_env "${LOCAL_ADMIN_USER:-admin}"
    encrypt_and_purge_plaintext_yadal_sessions "1"
    install_units_and_cron
    cleanup_yadal_build_env
    print_final_summary
  else
    export APP_MODE="full"
    collect_env
    run_db_migration "1"
    sync_admin_db_from_env
    encrypt_and_purge_plaintext_yadal_sessions "1"
    install_units_and_cron
    cleanup_yadal_build_env
    print_final_summary
    if ask_yn "$(t 'Run --dry-run check now?' 'Запустить проверку --dry-run прямо сейчас?')" "y"; then
      run_as_svc "$APP_DIR/venv/bin/python" "$APP_DIR/daily_discovery.py" --dry-run || true
    fi
  fi
elif [[ "$MODE" == "update" || "$MODE" == "localupdate" ]]; then
  if [[ "$MODE" == "update" && "$BOOTSTRAPPED_FROM_GIT" -eq 0 ]]; then
    fetch_github_update_src
    if [[ -f "$SRC_DIR/install.sh" ]]; then
      chmod 0755 "$SRC_DIR/install.sh"
      EXTRA_FWD=(--ui-lang "$UI_LANG")
      [[ "$ACTIVATE_NAVIDROME" -eq 1 ]] && EXTRA_FWD+=(--activate-navidrome)
      [[ "$DOWNLOADERS_ONLY" -eq 1 ]] && EXTRA_FWD+=(--downloaders-only)
      [[ "$ALLOW_PLAINTEXT_BACKUP" -eq 1 ]] && EXTRA_FWD+=(--allow-plaintext-backup)
      [[ "$SCREEN_WRAP_DONE" -eq 1 ]] && EXTRA_FWD+=(--screen-wrapped)
      local pass_tmp="${TMP_FETCH_DIR:-}"
      TMP_FETCH_DIR=""
      exec env UI_LANG="$UI_LANG" PARENT_TMP_FETCH_DIR="$pass_tmp" "$SRC_DIR/install.sh" --update --bootstrapped-from-git "${EXTRA_FWD[@]}"
    fi
  fi
  detect_previous_service_user; SVC_USER="${PREV_SVC_USER:-navidrome}"; SVC_GROUP="${PREV_SVC_GROUP:-$(id -gn "$SVC_USER")}"; export SVC_USER
  load_env_safe "$APP_DIR/.env"
  acquire_maint_lock || exit 1
  pf_lock_p="${MB_PREFETCH_LOCK:-$STATE_DIR/mb_prefetch.lock}"
  was_web_active=0
  was_timer_active=0
  systemctl is-active --quiet discovery-web.service 2>/dev/null && was_web_active=1 || true
  systemctl is-active --quiet discovery-mb-prefetch.timer 2>/dev/null && was_timer_active=1 || true
  log "$(t 'Stopping services and checking active background locks...' 'Остановка служб и проверка активных фоновых блокировок...')"
  systemctl stop discovery-web.service discovery-mb-prefetch.timer discovery-mb-prefetch.service discovery-ytdlp-update.timer discovery-ytdlp-update.path discovery-ytdlp-update.service discovery-ytdlp-trigger.service 2>/dev/null || true
  if ! wait_for_active_jobs_lock "${STATE_LOCK:-$STATE_DIR/daily_discovery.lock}" 60 || \
     ! wait_for_active_jobs_lock "/tmp/daily_discovery.lock" 60 || \
     ! wait_for_active_jobs_lock "$pf_lock_p" 30; then
    [[ "$was_web_active" -eq 1 ]] && systemctl start discovery-web.service 2>/dev/null || true
    [[ "$was_timer_active" -eq 1 ]] && systemctl start discovery-mb-prefetch.timer 2>/dev/null || true
    err "$(t 'Update aborted cleanly because an active task holds the lock; services restarted.' 'Обновление безопасно отменено (активная задача удерживает lock); службы запущены обратно.')"
    exit 1
  fi
  if ! create_snapshot_backup; then
    [[ "$was_web_active" -eq 1 ]] && systemctl start discovery-web.service 2>/dev/null || true
    [[ "$was_timer_active" -eq 1 ]] && systemctl start discovery-mb-prefetch.timer 2>/dev/null || true
    err "$(t 'Backup cancelled or failed; services restarted without changes.' 'Создание бэкапа отменено или не удалось; службы запущены без изменений.')"
    exit 1
  fi
  trap rollback_on_update_err ERR
  ensure_curl_installed
  ensure_ffmpeg_installed
  ensure_system_locale "$UI_LANG"
  deploy_files_and_perms
  setup_venv
  if confirm_providers_disclaimer; then
    check_and_update_yadal
    acquire_yamdl_binary
    acquire_yamdl_native_plugin
    acquire_gamdl
    acquire_ytdlp_binary
    acquire_streamrip_deezer
  fi
  sync_env_from_example
  SVC_USER="${PREV_SVC_USER:-$SVC_USER}"; SVC_GROUP="${PREV_SVC_GROUP:-$(id -gn "$SVC_USER")}"; export SVC_USER
  if [[ -x "$APP_DIR/venv/bin/python" && -f "$APP_DIR/discovery_modules/migrate_v3.py" ]]; then
    mig_needs="0"
    mig_out=""
    if mig_out="$(run_as_svc env PYTHONPATH="$APP_DIR" "$APP_DIR/venv/bin/python" -m discovery_modules.migrate_v3 --check --json 2>&1)"; then
      mig_needs="$(printf '%s' "$mig_out" | python3 -c 'import json,sys; print("1" if json.load(sys.stdin).get("needs_migration") else "0")' 2>/dev/null || echo "ERR")"
    else
      mig_needs="ERR"
    fi
    if [[ "$mig_needs" == "ERR" ]]; then
      err "$(t "migrate_v3 --check failed: $mig_out" "Ошибка проверки migrate_v3 --check: $mig_out")"
      trap - ERR
      [[ -n "${LAST_SNAPSHOT_DIR:-}" ]] && restore_from_snapshot "$LAST_SNAPSHOT_DIR" || true
      exit 1
    fi
    if [[ "$mig_needs" == "1" ]]; then
      log "$(t 'Legacy v2 schema detected — v3 UUID migration required' 'Обнаружена старая схема v2 — требуется миграция на v3 (UUID)')"
      if ! ask_yn "$(t 'Migrate all accounts, tokens, proxies & sessions to v3 UUID schema now (shadow copy + round-trip verification + backup)?' 'Перенести все учётные записи, токены, прокси и сессии на схему v3 (UUID) с теневой копией, проверкой и бэкапом?')" "y"; then
        err "$(t 'Migration declined by user. Rolling back safely to keep v2 and all credentials intact.' 'Миграция отклонена. Выполняется безопасный откат с сохранением v2 и всех ключей.')"
        trap - ERR
        [[ -n "${LAST_SNAPSHOT_DIR:-}" ]] && restore_from_snapshot "$LAST_SNAPSHOT_DIR" || true
        exit 1
      fi
      run_as_svc env PYTHONPATH="$APP_DIR" "$APP_DIR/venv/bin/python" -m discovery_modules.migrate_v3 --dry-run
      run_as_svc env PYTHONPATH="$APP_DIR" "$APP_DIR/venv/bin/python" -m discovery_modules.migrate_v3 --migrate
    fi
  fi
  run_db_migration "0"
  sync_admin_lb_from_env_if_missing
  encrypt_and_purge_plaintext_yadal_sessions "0"
  configure_nginx_flow "${WEB_PORT:-8765}" 1
  if [[ "$ACTIVATE_NAVIDROME" -eq 1 ]]; then
    activate_navidrome_flow
  else
    install_units_and_cron
  fi
  release_maint_lock
  trap - ERR
  print_final_summary
elif [[ "$ACTIVATE_NAVIDROME" -eq 1 ]]; then
  detect_previous_service_user; SVC_USER="${PREV_SVC_USER:-navidrome}"; SVC_GROUP="${PREV_SVC_GROUP:-$(id -gn "$SVC_USER")}"; export SVC_USER
  load_env_safe "$APP_DIR/.env"
  acquire_maint_lock || exit 1
  pf_lock_p="${MB_PREFETCH_LOCK:-$STATE_DIR/mb_prefetch.lock}"
  was_web_active=0
  was_timer_active=0
  systemctl is-active --quiet discovery-web.service 2>/dev/null && was_web_active=1 || true
  systemctl is-active --quiet discovery-mb-prefetch.timer 2>/dev/null && was_timer_active=1 || true
  systemctl stop discovery-web.service discovery-mb-prefetch.timer discovery-mb-prefetch.service discovery-ytdlp-update.timer discovery-ytdlp-update.path discovery-ytdlp-update.service discovery-ytdlp-trigger.service 2>/dev/null || true
  if ! wait_for_active_jobs_lock "${STATE_LOCK:-$STATE_DIR/daily_discovery.lock}" 60 || \
     ! wait_for_active_jobs_lock "/tmp/daily_discovery.lock" 60 || \
     ! wait_for_active_jobs_lock "$pf_lock_p" 30; then
    [[ "$was_web_active" -eq 1 ]] && systemctl start discovery-web.service 2>/dev/null || true
    [[ "$was_timer_active" -eq 1 ]] && systemctl start discovery-mb-prefetch.timer 2>/dev/null || true
    err "$(t 'Activation aborted: active task holds lock; services restarted.' 'Активация отменена: активная задача удерживает lock; службы запущены.')"
    exit 1
  fi
  if ! create_snapshot_backup; then
    [[ "$was_web_active" -eq 1 ]] && systemctl start discovery-web.service 2>/dev/null || true
    [[ "$was_timer_active" -eq 1 ]] && systemctl start discovery-mb-prefetch.timer 2>/dev/null || true
    err "$(t 'Backup cancelled or failed; services restarted.' 'Бэкап отменён или не удался; службы запущены.')"
    exit 1
  fi
  trap rollback_on_update_err ERR
  activate_navidrome_flow
  release_maint_lock
  trap - ERR
  print_final_summary
elif [[ "$MODE" == "reconfigure" ]]; then
  choose_service_user; ensure_system_locale "$UI_LANG"
  if confirm_providers_disclaimer; then
    run_yadal_pkce_auth
  fi
  if [[ "$DOWNLOADERS_ONLY" -eq 1 ]]; then
    export APP_MODE="downloaders_only"
    collect_env_downloaders_only; deploy_files_and_perms; run_db_migration "1"
    prompt_local_admin_auth; sync_local_admin_storage_from_env "${LOCAL_ADMIN_USER:-admin}"
    encrypt_and_purge_plaintext_yadal_sessions "1"
    install_units_and_cron; print_final_summary
  else
    collect_env; deploy_files_and_perms; run_db_migration "1"; sync_admin_db_from_env; encrypt_and_purge_plaintext_yadal_sessions "1"; install_units_and_cron; print_final_summary
  fi
fi

ok "Done."
hold_screen_before_exit