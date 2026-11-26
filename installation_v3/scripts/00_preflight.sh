#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# 00_preflight.sh — Phase 0 : inventaire et vérifications avant installation.
#
# Ce script ne modifie RIEN. Il relève l'état de la machine, détecte les
# interfaces, les adresses MAC, la RAM, le disque, Secure Boot, et produit
# un rapport lisible. Il permet de remplir config/hermes.env en connaissance
# de cause.
#
# Usage :
#   ./00_preflight.sh                 # rapport dans ./preflight-<date>.txt
#   ./00_preflight.sh --report FILE   # rapport dans FILE
#   ./00_preflight.sh --offline       # saute les tests réseau
# ---------------------------------------------------------------------------

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/common.sh
source "$SCRIPT_DIR/lib/common.sh"

REPORT="preflight-$(date +%Y%m%d-%H%M%S).txt"
OFFLINE=0
BLOCKERS=0
WARNINGS=0

while [[ $# -gt 0 ]]; do
    case "$1" in
        --report) REPORT="$2"; shift 2 ;;
        --offline) OFFLINE=1; shift ;;
        -h|--help)
            awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"
            exit 0 ;;
        *) die "Option inconnue : $1" ;;
    esac
done

# Redirige tout vers le rapport et la console.
if [[ "$REPORT" = /* ]]; then
    REPORT_DISPLAY="$REPORT"
else
    REPORT_DISPLAY="$(pwd)/$REPORT"
fi
exec > >(tee "$REPORT") 2>&1

banner "Phase 0 — Préflight serveur Hermes"
log "Date : $(date -Is)"
log "Hôte : $(hostname)"
log "Rapport : $REPORT_DISPLAY"

section() { printf '\n--- %s ---\n' "$1"; }
blocker() { err "BLOQUANT : $*"; BLOCKERS=$((BLOCKERS + 1)); }
warning() { warn "ATTENTION : $*"; WARNINGS=$((WARNINGS + 1)); }

# ---------------------------------------------------------------------------
# 1. Système
# ---------------------------------------------------------------------------
section "Système"
if [[ -r /etc/os-release ]]; then
    # shellcheck disable=SC1091
    source /etc/os-release
    echo "Distribution : ${PRETTY_NAME:-inconnue}"
    echo "Version ID   : ${VERSION_ID:-inconnue}"
    if [[ "${ID:-}" != "ubuntu" || "${VERSION_ID:-}" != "24.04" ]]; then
        blocker "Ubuntu 24.04 requis (détecté : ${PRETTY_NAME:-inconnu})."
    fi
else
    blocker "/etc/os-release illisible."
fi
echo "Noyau        : $(uname -r)"
echo "Architecture : $(uname -m)"
[[ "$(uname -m)" == "x86_64" ]] || blocker "Architecture x86_64 attendue."

section "Mémoire et disque"
echo "RAM totale   : $(free -h | awk '/^Mem:/{print $2}')"
SWAP_H="$(free -h | awk '/^Swap:/{print $2}')"
echo "Swap         : ${SWAP_H:-absent}"
[[ -z "$SWAP_H" || "$SWAP_H" == "0B" ]] && warning "Swap absent : l'autoinstall doit en créer 8 Go."
RAM_MB=$(awk '/MemTotal/{printf "%d", $2/1024}' /proc/meminfo)
if (( RAM_MB < 3500 )); then
    blocker "RAM insuffisante (${RAM_MB} Mo). Minimum pratique : 4 Go, recommandé : 8 Go."
elif (( RAM_MB < 7500 )); then
    warning "RAM ${RAM_MB} Mo : les gros datasets (PACA) peuvent être lents. Monaco reste confortable."
else
    echo "RAM          : ${RAM_MB} Mo — conforme."
fi

ROOT_SRC=$(findmnt -n -o SOURCE / 2>/dev/null || true)
ROOT_AVAIL=$(df -h / | awk 'NR==2{print $4}')
ROOT_SIZE=$(df -h / | awk 'NR==2{print $2}')
echo "Racine       : $ROOT_SRC ($ROOT_SIZE, $ROOT_AVAIL libres)"
ROOT_AVAIL_GB=$(df -BG --output=avail / | tail -1 | tr -dc '0-9')
if (( ROOT_AVAIL_GB < 20 )); then
    warning "Moins de 20 Go libres sur / : un dataset PACA (graphs + cache) peut ne pas tenir."
fi

section "Partitionnement / LVM"
lsblk -o NAME,SIZE,FSTYPE,MOUNTPOINT 2>/dev/null || true
if command -v pvs >/dev/null 2>&1; then
    if pvs 2>/dev/null | grep -q "PV"; then
        warning "LVM détecté. La procédure cible un partitionnement GPT simple."
    else
        echo "LVM          : absent (conforme)."
    fi
fi

# ---------------------------------------------------------------------------
# 2. Sécurité matérielle
# ---------------------------------------------------------------------------
section "Secure Boot"
if command -v mokutil >/dev/null 2>&1; then
    SB=$(mokutil --sb-state 2>/dev/null || true)
    echo "$SB"
    if grep -qi "enabled" <<<"$SB"; then
        warning "Secure Boot actif : le module Broadcom wl non signé ne se chargera pas."
        warning "Désactiver Secure Boot dans le firmware si le Wi-Fi Broadcom est utilisé."
    fi
else
    warning "mokutil absent (normal avant la phase 1)."
fi

# ---------------------------------------------------------------------------
# 3. Réseau
# ---------------------------------------------------------------------------
section "Interfaces réseau"
ip -br link show || true
printf '\nAdresses :\n'
ip -br addr show || true
printf '\nAdresses MAC :\n'
for i in /sys/class/net/*; do
    n=$(basename "$i")
    [[ "$n" == "lo" ]] && continue
    printf '  %-16s %s\n' "$n" "$(cat "$i/address")"
done

ETH_DETECTED=$(detect_iface "en o eth" || true)
WIFI_DETECTED=$(detect_iface "wl" || true)
echo
echo "Interface filaire détectée : ${ETH_DETECTED:-AUCUNE}"
echo "Interface Wi-Fi détectée   : ${WIFI_DETECTED:-AUCUNE}"
[[ -n "$ETH_DETECTED" ]] || warning "Aucune interface filaire détectée (le serveur doit être câblé)."
if [[ -n "$ETH_DETECTED" ]] && ! ip -br link show "$ETH_DETECTED" 2>/dev/null | grep -q "UP"; then
    warning "L'interface filaire $ETH_DETECTED est DOWN (câble débranché ?)."
fi
[[ -n "$WIFI_DETECTED" ]] || warning "Aucune interface Wi-Fi détectée (normal si pilote Broadcom non installé)."

printf '\nRoutes par défaut :\n'
ip route show default || true

if [[ "$OFFLINE" -eq 0 ]]; then
    section "Connectivité"
    GW=$(ip route show default | awk '/default/{print $3; exit}')
    if [[ -n "$GW" ]]; then
        echo "Passerelle : $GW"
        if ping -c 2 -W 2 "$GW" >/dev/null 2>&1; then
            echo "  ping passerelle : OK"
        else
            blocker "Passerelle $GW injoignable."
        fi
    else
        blocker "Aucune route par défaut."
    fi

    if getent hosts download.geofabrik.de >/dev/null 2>&1; then
        echo "DNS geofabrik.de : OK"
    else
        warning "Résolution DNS de download.geofabrik.de échouée."
    fi

    for url in https://download.geofabrik.de https://github.com https://tailscale.com; do
        if curl -fsS --max-time 8 -o /dev/null "$url"; then
            echo "  $url : OK"
        else
            warning "  $url : injoignable (nécessaire à l'installation)."
        fi
    done
else
    section "Connectivité"
    echo "(tests réseau ignorés : --offline)"
fi

# ---------------------------------------------------------------------------
# 4. Ports et services existants
# ---------------------------------------------------------------------------
section "Ports d'écoute"
ss -tlnp 2>/dev/null | awk 'NR==1 || /:(22|8002|9000)[[:space:]]/' || true
for p in 8002 9000; do
    if ss -tln 2>/dev/null | awk '{print $4}' | grep -qE "[:.]${p}$"; then
        warning "Le port $p est déjà utilisé : arrêter le service correspondant avant la phase concernée."
    fi
done

section "État Hermes existant (idempotence)"
for u in ors hermes-api; do
    if getent passwd "$u" >/dev/null 2>&1; then
        echo "Utilisateur $u : $(getent passwd "$u")"
    else
        echo "Utilisateur $u : absent (sera créé en phase 4)."
    fi
done
if getent group hermes-datasets >/dev/null 2>&1; then
    echo "Groupe hermes-datasets : $(getent group hermes-datasets)"
else
    echo "Groupe hermes-datasets : absent (sera créé en phase 4)."
fi
if [[ -e /srv/hermes ]]; then
    echo "/srv/hermes : présent"
    stat -c '  %n %U:%G %a' /srv/hermes 2>/dev/null || true
else
    echo "/srv/hermes : absent (sera créé en phase 4)."
fi
if command -v systemctl >/dev/null 2>&1; then
    systemctl list-unit-files 'ors@*' 'hermes-*' --no-legend 2>/dev/null || true
fi

# ---------------------------------------------------------------------------
# 5. Synthèse
# ---------------------------------------------------------------------------
section "Synthèse"
echo "Bloquants : $BLOCKERS"
echo "Avertissements : $WARNINGS"
if (( BLOCKERS > 0 )); then
    err "Le préflight a relevé $BLOCKERS bloquant(s). Corriger avant de poursuivre."
    exit 1
fi
if (( WARNINGS > 0 )); then
    warn "Le préflight a relevé $WARNINGS avertissement(s). Lire le rapport avant de poursuivre."
else
    ok "Préflight conforme."
fi
echo
echo "Valeurs à reporter dans config/hermes.env :"
echo "  ETH_IFACE=${ETH_DETECTED:-<à compléter>}"
echo "  WIFI_IFACE=${WIFI_DETECTED:-<aucune>}"
if [[ -n "${ETH_DETECTED:-}" ]]; then
    echo "  MAC filaire=$(iface_mac "$ETH_DETECTED")  (pour le Wake-on-LAN)"
fi
if [[ -n "${WIFI_DETECTED:-}" ]]; then
    echo "  MAC Wi-Fi=$(iface_mac "$WIFI_DETECTED")"
fi
echo
ok "Rapport écrit : $REPORT_DISPLAY"
