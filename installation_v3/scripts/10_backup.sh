#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# 10_backup.sh — Phase 10 : sauvegarde minimale et reproductible.
#
# Sauvegarde uniquement ce qui n'est PAS reconstructible :
#   - configurations système (/etc/hermes, Netplan, systemd, SSH, sudoers) ;
#   - code applicatif et scripts ;
#   - configuration des datasets (ors-config.yml, manifest.json) ;
#   - notes et wrappers.
#
# Les artefacts reconstructibles (graphs/, elevation_cache/, merged.osm.pbf,
# communes.geojson, tunnels-logiques.json, mm/, pbf/, venv/) sont exclus.
#
# Usage :
#   sudo ./10_backup.sh
#   sudo ./10_backup.sh --dest /mnt/cidata/backup/hermes-$(date +%Y%m%d)
#   sudo ./10_backup.sh --with-ors-jar
# ---------------------------------------------------------------------------

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/common.sh
source "$SCRIPT_DIR/lib/common.sh"

DEST=""
WITH_JAR=0
while [[ $# -gt 0 ]]; do
    case "$1" in
        --dest) DEST="$2"; shift 2 ;;
        --with-ors-jar) WITH_JAR=1; shift ;;
        -h|--help) awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; exit 0 ;;
        *) die "Option inconnue : $1" ;;
    esac
done

require_root
load_env
require_paths /etc/hermes/hermes.conf
start_log "10_backup"
banner "Phase 10 — Sauvegarde"

DEST="${DEST:-/home/${ADMIN_USER}/backups/hermes-$(date +%Y%m%d-%H%M%S)}"
mkdir -p "$DEST"
chmod 700 "$DEST" 2>/dev/null || true
ok "Destination : $DEST"

# ---------------------------------------------------------------------------
# 1. Configurations système
# ---------------------------------------------------------------------------
step "Configurations système"
SYS_PATHS=(
    /etc/hermes/
    /etc/netplan/99-hermes.yaml
    /etc/systemd/system/ors@.service
    /etc/systemd/system/hermes-api.service
    /etc/systemd/system/hermes-api.service.d/
    /etc/systemd/system/hermes-idle.service
    /etc/systemd/system/hermes-idle.timer
    /etc/systemd/system/hermes-power-on.service
    /etc/systemd/system/wol.service
    /etc/ssh/sshd_config.d/99-hermes-hardening.conf
    /etc/sudoers.d/hermes-api
    /etc/sudoers.d/00-hermes-secure-path
    /etc/modprobe.d/broadcom-wl.conf
    /etc/modules-load.d/hermes-fuse.conf
    /etc/modules-load.d/hermes-tun.conf
    /etc/default/grub
    /etc/sysctl.d/99-hermes.conf
    /etc/apt/apt.conf.d/51-hermes-unattended.conf
    /etc/cloud/cloud.cfg.d/99-disable-network-config.cfg
    /etc/hosts
    /etc/fstab
    /etc/ssh/sshd_config
    /usr/local/sbin/shutdown
    /usr/local/sbin/poweroff
    /usr/local/sbin/halt
    /usr/local/sbin/hermes-tailscale-ready
    /usr/lib/systemd/system-sleep/50-hermes-resume
)
EXISTING=()
for p in "${SYS_PATHS[@]}"; do
    [[ -e "$p" ]] && EXISTING+=("$p")
done
tar --acls --xattrs -czf "$DEST/etc-hermes.tar.gz" "${EXISTING[@]}" 2>/dev/null
ok "etc-hermes.tar.gz ($(du -h "$DEST/etc-hermes.tar.gz" | cut -f1))"

# ---------------------------------------------------------------------------
# 2. Code applicatif
# ---------------------------------------------------------------------------
step "Code applicatif"
CODE_PATHS=()
for p in /opt/hermes-api/app /opt/hermes-api/scripts /opt/hermes-api/tests \
         /opt/hermes-api/pytest.ini /opt/hermes-api/requirements.txt; do
    [[ -e "$p" ]] && CODE_PATHS+=("$p")
done
if (( ${#CODE_PATHS[@]} > 0 )); then
    tar --acls --xattrs -czf "$DEST/hermes-api-code.tar.gz" "${CODE_PATHS[@]}"
    ok "hermes-api-code.tar.gz ($(du -h "$DEST/hermes-api-code.tar.gz" | cut -f1))"
else
    warn "Aucun code applicatif à sauvegarder."
fi

# ---------------------------------------------------------------------------
# 3. Configuration des datasets (sans artefacts)
# ---------------------------------------------------------------------------
step "Configuration des datasets"
DATASET_COUNT=0
if [[ -d /srv/hermes/datasets ]]; then
    for ds in /srv/hermes/datasets/*/; do
        [[ -d "$ds" ]] || continue
        name="$(basename "$ds")"
        files=()
        [[ -f "$ds/ors-config.yml" ]] && files+=("$ds/ors-config.yml")
        [[ -f "$ds/manifest.json" ]] && files+=("$ds/manifest.json")
        (( ${#files[@]} == 0 )) && continue
        tar --acls --xattrs -czf "$DEST/dataset-${name}-config.tar.gz" "${files[@]}"
        DATASET_COUNT=$((DATASET_COUNT + 1))
    done
fi
ok "$DATASET_COUNT dataset(s) sauvegardé(s) (configuration uniquement)"

# ---------------------------------------------------------------------------
# 4. Notes et wrappers
# ---------------------------------------------------------------------------
step "Notes et scripts locaux"
if [[ -d "/home/${ADMIN_USER}/notes" ]]; then
    tar --acls --xattrs -czf "$DEST/notes.tar.gz" -C "/home/${ADMIN_USER}" notes
    ok "notes.tar.gz ($(du -h "$DEST/notes.tar.gz" | cut -f1))"
fi
if [[ -f /usr/local/sbin/setup-hermes-network.sh ]]; then
    cp -a /usr/local/sbin/setup-hermes-network.sh "$DEST/" 2>/dev/null \
        || cp /usr/local/sbin/setup-hermes-network.sh "$DEST/" 2>/dev/null || true
fi
if [[ "$WITH_JAR" -eq 1 && -f /srv/hermes/ors.jar ]]; then
    cp -a /srv/hermes/ors.jar "$DEST/ors.jar"
    ok "ors.jar inclus ($(du -h "$DEST/ors.jar" | cut -f1))"
fi
if [[ -f /var/log/installer/autoinstall-user-data ]]; then
    cp -a /var/log/installer/autoinstall-user-data "$DEST/" 2>/dev/null \
        || cp /var/log/installer/autoinstall-user-data "$DEST/" 2>/dev/null || true
fi

# ---------------------------------------------------------------------------
# 5. Empreintes et vérification
# ---------------------------------------------------------------------------
step "Empreintes SHA256"
( cd "$DEST" && sha256sum ./* > SHA256SUMS )
sed 's/^/  /' "$DEST/SHA256SUMS"
ok "SHA256SUMS généré"

step "Vérification des archives"
for t in "$DEST"/*.tar.gz; do
    [[ -e "$t" ]] || continue
    tar -tzf "$t" >/dev/null || die "Archive corrompue : $t"
done
ok "Toutes les archives sont lisibles"

# ---------------------------------------------------------------------------
# 6. Synthèse et restauration
# ---------------------------------------------------------------------------
step "Synthèse"
ls -lh "$DEST" | sed 's/^/  /'
cat <<EOF

Sauvegarde terminée : $DEST

Contenu critique (ne pas diffuser) :
  - etc-hermes.tar.gz : contient ADMIN_TOKEN et le mot de passe Wi-Fi Netplan.
  - notes.tar.gz      : contient la documentation et les incidents.

Restauration (après réinstallation Ubuntu et phases 1 à 4) :
  sudo tar --acls --xattrs -xzf "$DEST/etc-hermes.tar.gz" -C /
  sudo systemctl daemon-reload
  sudo tar --acls --xattrs -xzf "$DEST/hermes-api-code.tar.gz" -C /
  sudo chown -R root:hermes-api /opt/hermes-api
  sudo -u hermes-api python3 -m venv /opt/hermes-api/venv
  sudo -u hermes-api /opt/hermes-api/venv/bin/pip install -r /opt/hermes-api/requirements.txt
  sudo systemctl restart hermes-api.service
  # Puis recréer les datasets via l'API (phase 8) : aucun graphe n'est sauvegardé.

Sur clé USB (FAT32), toujours conserver les tarballs (jamais cp -r) :
  sudo ./10_backup.sh --dest /mnt/cidata/backup/hermes-$(date +%Y%m%d-%H%M%S)
  sudo sync && sudo umount /mnt/cidata

EOF
ok "Phase 10 terminée."
