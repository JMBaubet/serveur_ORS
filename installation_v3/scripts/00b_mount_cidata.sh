#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# 00b_mount_cidata.sh — Outil de préparation : monter la clé USB Hermes.
#
# La clé contient généralement :
#   - une partition CIDATA (label CIDATA), avec le bundle et/ou user-data ;
#   - une partition de sauvegarde (ex. /dev/sdb5) montée sur .../backup.
#
# Ce script détecte la partition CIDATA par son label, la monte sur
# /mnt/cidata, puis monte éventuellement la partition de sauvegarde.
#
# Usage :
#   sudo ./00b_mount_cidata.sh
#   sudo ./00b_mount_cidata.sh --backup-device /dev/sdb5
#   sudo ./00b_mount_cidata.sh --cidata-device /dev/sdb4 --backup-device /dev/sdb5
#
# Options :
#   --cidata-device DEV  force la partition CIDATA (défaut : label CIDATA)
#   --backup-device DEV  monte DEV sur /mnt/cidata/backup
#   --mount-root DIR     point de montage (défaut : /mnt/cidata)
#   --no-backup          ne monte pas de partition de sauvegarde
#   -h, --help
# ---------------------------------------------------------------------------

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/common.sh
source "$SCRIPT_DIR/lib/common.sh"

CIDATA_DEVICE=""
BACKUP_DEVICE=""
MOUNT_ROOT="/mnt/cidata"
DO_BACKUP=1
while [[ $# -gt 0 ]]; do
    case "$1" in
        --cidata-device) CIDATA_DEVICE="$2"; shift 2 ;;
        --backup-device) BACKUP_DEVICE="$2"; shift 2 ;;
        --mount-root) MOUNT_ROOT="$2"; shift 2 ;;
        --no-backup) DO_BACKUP=0; shift ;;
        -h|--help) awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; exit 0 ;;
        *) die "Option inconnue : $1" ;;
    esac
done

require_root
require_cmd mount
require_cmd findmnt
require_cmd lsblk

banner "Montage de la clé USB Hermes"

step "Périphériques visibles"
lsblk -o NAME,SIZE,FSTYPE,LABEL,MOUNTPOINT | sed 's/^/  /'

# ---------------------------------------------------------------------------
# 1. Partition CIDATA
# ---------------------------------------------------------------------------
step "Partition CIDATA"
if [[ -z "$CIDATA_DEVICE" ]]; then
    CIDATA_DEVICE="$(blkid -L CIDATA 2>/dev/null || true)"
fi
if [[ -z "$CIDATA_DEVICE" ]]; then
    err "Aucune partition de label CIDATA détectée."
    err "Repérer la partition dans lsblk, puis relancer avec :"
    err "  sudo $0 --cidata-device /dev/sdXN"
    exit 1
fi
ok "Partition CIDATA : $CIDATA_DEVICE"

mkdir -p "$MOUNT_ROOT"
if findmnt -M "$MOUNT_ROOT" >/dev/null 2>&1; then
    ok "$MOUNT_ROOT est déjà monté"
else
    mount "$CIDATA_DEVICE" "$MOUNT_ROOT"
    ok "Monté : $CIDATA_DEVICE → $MOUNT_ROOT"
fi

# ---------------------------------------------------------------------------
# 2. Partition de sauvegarde
# ---------------------------------------------------------------------------
if [[ "$DO_BACKUP" -eq 1 ]]; then
    step "Partition de sauvegarde"
    mkdir -p "$MOUNT_ROOT/backup"

    if [[ -z "$BACKUP_DEVICE" ]]; then
        BACKUP_DEVICE="$(blkid -L backup 2>/dev/null || true)"
    fi

    if [[ -n "$BACKUP_DEVICE" ]]; then
        if findmnt -M "$MOUNT_ROOT/backup" >/dev/null 2>&1; then
            ok "$MOUNT_ROOT/backup est déjà monté"
        else
            mount "$BACKUP_DEVICE" "$MOUNT_ROOT/backup"
            ok "Monté : $BACKUP_DEVICE → $MOUNT_ROOT/backup"
        fi
    elif [[ -n "$(ls -A "$MOUNT_ROOT/backup" 2>/dev/null)" ]]; then
        ok "$MOUNT_ROOT/backup contient déjà des fichiers (pas de montage séparé)"
    else
        warn "Aucune partition de sauvegarde détectée."
        warn "Si elle existe, relancer avec : --backup-device /dev/sdXN"
    fi
else
    warn "--no-backup : partition de sauvegarde ignorée."
fi

# ---------------------------------------------------------------------------
# 3. Vérification
# ---------------------------------------------------------------------------
step "Contenu"
findmnt "$MOUNT_ROOT" 2>/dev/null | sed 's/^/  /' || true
findmnt "$MOUNT_ROOT/backup" 2>/dev/null | sed 's/^/  /' || true
echo
ls -la "$MOUNT_ROOT" | sed 's/^/  /'
if [[ -d "$MOUNT_ROOT/backup" ]]; then
    echo
    ls -la "$MOUNT_ROOT/backup" | sed 's/^/  /'
fi

step "Suite"
if [[ -d "$MOUNT_ROOT/backup/installation_v3/scripts" ]]; then
    echo "  cd $MOUNT_ROOT/backup/installation_v3/scripts"
elif [[ -d "$MOUNT_ROOT/installation_v3/scripts" ]]; then
    echo "  cd $MOUNT_ROOT/installation_v3/scripts"
else
    warn "Bundle installation_v3 introuvable sur la clé."
    warn "Vérifier la copie du bundle ou le point de montage."
fi

ok "Clé USB prête."
