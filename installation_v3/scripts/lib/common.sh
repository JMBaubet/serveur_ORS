#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# lib/common.sh — fonctions partagées par les scripts d'installation Hermes.
#
# Ce fichier est sourcé par chaque script 0x_*.sh. Il ne doit pas être
# exécuté directement.
# ---------------------------------------------------------------------------

set -euo pipefail

# Sorties d'outils (free, df, systemctl, dpkg…) stables pour l'analyse.
export LC_ALL=C

# --- Chemins ---------------------------------------------------------------
COMMON_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BUNDLE_DIR="$(cd "$COMMON_DIR/../.." && pwd)"
export CONFIG_DIR="$BUNDLE_DIR/config"
export PAYLOAD_DIR="$BUNDLE_DIR/payload"
HERMES_ENV="${HERMES_ENV:-/etc/hermes/hermes.env}"
LOG_DIR="${LOG_DIR:-/var/log/hermes}"

# --- Couleurs (désactivées si pas de terminal) -----------------------------
if [[ -t 1 ]]; then
    C_BLUE=$'\033[1;34m'
    C_GREEN=$'\033[1;32m'
    C_YELLOW=$'\033[1;33m'
    C_RED=$'\033[1;31m'
    C_MAGENTA=$'\033[1;35m'
    C_RESET=$'\033[0m'
else
    C_BLUE=""; C_GREEN=""; C_YELLOW=""; C_RED=""; C_MAGENTA=""; C_RESET=""
fi

log()  { printf '%s[INFO]%s %s\n' "$C_BLUE" "$C_RESET" "$*"; }
ok()   { printf '%s[ OK ]%s %s\n' "$C_GREEN" "$C_RESET" "$*"; }
warn() { printf '%s[WARN]%s %s\n' "$C_YELLOW" "$C_RESET" "$*" >&2; }
err()  { printf '%s[ERR ]%s %s\n' "$C_RED" "$C_RESET" "$*" >&2; }
step() { printf '\n%s==> %s%s\n' "$C_MAGENTA" "$*" "$C_RESET"; }

die() {
    err "$*"
    exit 1
}

# --- Exécution -------------------------------------------------------------
require_root() {
    [[ "${EUID:-$(id -u)}" -eq 0 ]] || die "Ce script doit être exécuté avec sudo (root)."
}

require_cmd() {
    command -v "$1" >/dev/null 2>&1 || die "Commande requise introuvable : $1"
}

# Vérifie qu'un ensemble de chemins existe déjà (créés par une phase
# antérieure). À utiliser au début de chaque phase pour interdire une
# exécution hors ordre.
require_paths() {
    local p
    for p in "$@"; do
        [[ -e "$p" ]] || die "Prérequis manquant : $p. Exécuter la phase précédente."
    done
}

need_cmd() {
    command -v "$1" >/dev/null 2>&1
}

# Crée le journal de la phase et redirige stdout/stderr vers tee.
# Usage : start_log 01_base_system
start_log() {
    local name="$1"
    mkdir -p "$LOG_DIR"
    local logfile
    logfile="$LOG_DIR/${name}-$(date +%Y%m%d-%H%M%S).log"
    # tee en arrière-plan pour conserver la sortie console et le fichier.
    exec > >(tee -a "$logfile") 2>&1
    log "Journal : $logfile"
}

# --- Configuration ---------------------------------------------------------
load_env() {
    if [[ ! -r "$HERMES_ENV" ]]; then
        die "Fichier de configuration absent : $HERMES_ENV
Copier config/hermes.env.example vers $HERMES_ENV, puis l'adapter."
    fi
    # shellcheck disable=SC1090
    source "$HERMES_ENV"

    : "${HOSTNAME:=hermes}"
    : "${ADMIN_USER:=jmbaubet}"
    : "${ETH_IFACE:=auto}"
    : "${ETH_CIDR:=192.168.1.210/24}"
    : "${GATEWAY:=192.168.1.254}"
    : "${DNS1:=223.5.5.5}"
    : "${DNS2:=8.8.8.8}"
    : "${WITH_WIFI:=0}"
    : "${WIFI_OPTIONAL:=0}"
    : "${STRICT_ETHERNET:=0}"
    : "${TAILSCALE_HOSTNAME:=hermes}"
    : "${TAILSCALE_EXPECTED_IP:=100.118.62.10}"
    : "${TAILSCALE_IP:=}"
    : "${API_PORT:=9000}"
    : "${ORS_VERSION:=9.9.0}"
    : "${ORS_JAVA_XMX:=-Xmx3g}"
    : "${IDLE_GRACE_MINUTES:=15}"
    : "${WITH_MBPFAN:=0}"
    : "${WITH_BLUETOOTH:=0}"
    : "${WITH_UNATTENDED_UPGRADES:=1}"
}

save_env_var() {
    local key="$1" value="$2"
    [[ -f "$HERMES_ENV" ]] || die "Fichier $HERMES_ENV absent"
    if grep -qE "^${key}=" "$HERMES_ENV"; then
        sed -i "s|^${key}=.*|${key}=\"${value}\"|" "$HERMES_ENV"
    else
        printf '%s="%s"\n' "$key" "$value" >> "$HERMES_ENV"
    fi
}

is_true() {
    case "${1,,}" in
        1|yes|true|on|y) return 0 ;;
        *) return 1 ;;
    esac
}

confirm() {
    local prompt="$1"
    if [[ "${ASSUME_YES:-0}" -eq 1 ]]; then
        return 0
    fi
    local ans
    read -rp "$prompt [y/N] " ans
    [[ "$ans" =~ ^[Yy]$ ]]
}

# --- Paquets ---------------------------------------------------------------
# Force IPv4 : sur certains réseaux, archive.ubuntu.com répond en IPv6 mais
# la route IPv6 est absente, ce qui provoque « Connection failed [IP: 2620:…] ».
APT_OPTS=(-o Acquire::ForceIPv4=true -o Acquire::Retries=3)

apt_update_once() {
    if [[ "${_APT_UPDATED:-0}" -eq 0 ]]; then
        log "apt-get update (IPv4, 3 tentatives)"
        if ! DEBIAN_FRONTEND=noninteractive apt-get "${APT_OPTS[@]}" update -qq; then
            warn "apt update a échoué ; reprise après dpkg --configure -a"
            dpkg --configure -a || true
            DEBIAN_FRONTEND=noninteractive apt-get "${APT_OPTS[@]}" update -qq
        fi
        _APT_UPDATED=1
    fi
}

apt_install() {
    apt_update_once
    DEBIAN_FRONTEND=noninteractive apt-get "${APT_OPTS[@]}" install -y --no-install-recommends \
        -o Dpkg::Options::=--force-confdef \
        -o Dpkg::Options::=--force-confold "$@"
}

# --- Fichiers --------------------------------------------------------------
backup_file() {
    local path="$1"
    if [[ -e "$path" ]]; then
        local bak
        bak="${path}.bak.$(date +%Y%m%d-%H%M%S)"
        cp -a "$path" "$bak"
        log "Sauvegarde : $bak"
    fi
}

ensure_dir() {
    local path="$1" owner="${2:-root:root}" mode="${3:-755}"
    mkdir -p "$path"
    chown "$owner" "$path"
    chmod "$mode" "$path"
}

# Remplace __CLE__ par la valeur de la variable CLE dans un fichier.
render_template() {
    local src="$1" dst="$2"
    [[ -f "$src" ]] || die "Modèle introuvable : $src"
    cp "$src" "$dst"
    local key value
    for key in HOSTNAME ADMIN_USER ETH_IFACE ETH_CIDR GATEWAY DNS1 DNS2 \
               WIFI_IFACE WIFI_CIDR WIFI_SSID WIFI_PASS API_HOST API_PORT \
               ORS_JAVA_XMX IDLE_GRACE_MINUTES ADMIN_TOKEN; do
        value="${!key:-}"
        # Échappement des caractères spéciaux pour sed (&, |, \).
        value="${value//\\/\\\\}"
        value="${value//&/\\&}"
        value="${value//|/\\|}"
        sed -i "s|__${key}__|${value}|g" "$dst"
    done
}

# --- Réseau ----------------------------------------------------------------
# Retourne la première interface dont le nom commence par l'un des préfixes.
detect_iface() {
    local prefixes="$1"
    local iface
    for iface in /sys/class/net/*; do
        iface="$(basename "$iface")"
        [[ "$iface" == "lo" ]] && continue
        local p
        for p in $prefixes; do
            if [[ "$iface" == ${p}* ]]; then
                printf '%s\n' "$iface"
                return 0
            fi
        done
    done
    return 1
}

iface_mac() {
    cat "/sys/class/net/$1/address" 2>/dev/null || true
}

iface_exists() {
    [[ -d "/sys/class/net/$1" ]]
}

# --- Attentes --------------------------------------------------------------
wait_http() {
    local url="$1" timeout="${2:-60}" interval="${3:-2}"
    local deadline=$(( $(date +%s) + timeout ))
    while (( $(date +%s) < deadline )); do
        if curl -fsS --max-time 3 "$url" >/dev/null 2>&1; then
            return 0
        fi
        sleep "$interval"
    done
    return 1
}

http_code() {
    curl -sS -o /dev/null -w '%{http_code}' --max-time 5 "$1" 2>/dev/null || echo "000"
}

# --- JSON ------------------------------------------------------------------
json_get() {
    # json_get '<json>' key [default]
    python3 - "$@" <<'PY'
import json, sys
raw, key = sys.argv[1], sys.argv[2]
default = sys.argv[3] if len(sys.argv) > 3 else ""
try:
    obj = json.loads(raw)
    cur = obj
    for part in key.split("."):
        cur = cur[part]
    print(cur if cur is not None else default)
except Exception:
    print(default)
PY
}

# --- Vérifications ---------------------------------------------------------
check_ubuntu_2404() {
    if [[ -r /etc/os-release ]]; then
        # shellcheck disable=SC1091
        source /etc/os-release
        if [[ "${ID:-}" != "ubuntu" || "${VERSION_ID:-}" != "24.04" ]]; then
            warn "Système détecté : ${PRETTY_NAME:-inconnu}. Ce bundle cible Ubuntu 24.04."
            confirm "Continuer quand même ?" || exit 1
        fi
    fi
}

check_systemd() {
    [[ -d /run/systemd/system ]] || die "systemd n'est pas le gestionnaire de services actif."
}

# --- Résumé ----------------------------------------------------------------
banner() {
    printf '\n%s╔══════════════════════════════════════════════════════════════╗%s\n' "$C_MAGENTA" "$C_RESET"
    printf '%s║ %-60s ║%s\n' "$C_MAGENTA" "$1" "$C_RESET"
    printf '%s╚══════════════════════════════════════════════════════════════╝%s\n' "$C_MAGENTA" "$C_RESET"
}
