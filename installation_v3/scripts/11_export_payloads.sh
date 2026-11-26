#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# 11_export_payloads.sh — Outil de transport (à lancer sur le serveur de
# DÉVELOPPEMENT, avec sudo).
#
# Ce script crée dans installation_v3/payload/ les archives de l'état réel
# du serveur, puis reconstruit installation_v3.tar.gz :
#
#   etc-hermes.tar.gz          /etc/hermes (hermes.conf, idle.conf, …)
#   srv-hermes-config.tar.gz   /srv/hermes sans les artefacts reconstructibles
#   opt-hermes-api.tar.gz      /opt/hermes-api sans venv ni caches
#   hermes-api-code.tar.gz     code propre au format attendu par la phase 6
#   system-extras.tar.gz       unités systemd, sudoers, SSH, Netplan, sysctl,
#                              modprobe, modules-load, hooks, wrappers
#   ors-jar.tar.gz             /srv/hermes/ors.jar
#   map-matching-2.tar.gz      /opt/map-matching-2
#
# Les archives contiennent des secrets (ADMIN_TOKEN, mot de passe Wi-Fi,
# clés SSH) : les manipuler comme des fichiers sensibles.
#
# Usage :
#   sudo ./11_export_payloads.sh
#   sudo ./11_export_payloads.sh --full-srv   # /srv/hermes complet (attention)
#   sudo ./11_export_payloads.sh --no-repack  # ne pas reconstruire le bundle
#
# Options :
#   --full-srv    inclut PBF, graphs, elevation_cache, mm/ (peut dépasser 4 Go)
#   --no-repack   ne reconstruit pas installation_v3.tar.gz
#   -h, --help
# ---------------------------------------------------------------------------

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/common.sh
source "$SCRIPT_DIR/lib/common.sh"

FULL_SRV=0
NO_REPACK=0
while [[ $# -gt 0 ]]; do
    case "$1" in
        --full-srv) FULL_SRV=1; shift ;;
        --no-repack) NO_REPACK=1; shift ;;
        -h|--help) awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; exit 0 ;;
        *) die "Option inconnue : $1" ;;
    esac
done

require_root
require_cmd tar
require_cmd sha256sum
start_log "11_export_payloads"
banner "Export des payloads Hermes"

BUNDLE_NAME="$(basename "$BUNDLE_DIR")"
PARENT_DIR="$(dirname "$BUNDLE_DIR")"
OUT="$PAYLOAD_DIR"
API_SOURCE="${HERMES_API_SOURCE:-/opt/hermes-api}"
mkdir -p "$OUT"

warn "Ce script doit être exécuté sur le serveur de DÉVELOPPEMENT."
warn "Les archives contiennent ADMIN_TOKEN, le mot de passe Wi-Fi et des"
warn "clés SSH : ne pas les diffuser."

# ---------------------------------------------------------------------------
# 1. /etc/hermes
# ---------------------------------------------------------------------------
step "Archive /etc/hermes"
[[ -d /etc/hermes ]] || die "/etc/hermes absent."
tar --acls --xattrs -C / -czf "$OUT/etc-hermes.tar.gz" etc/hermes
ok "etc-hermes.tar.gz — $(du -h "$OUT/etc-hermes.tar.gz" | cut -f1)"

# ---------------------------------------------------------------------------
# 2. /srv/hermes (configuration, sans artefacts reconstructibles)
# ---------------------------------------------------------------------------
step "Archive /srv/hermes"
[[ -d /srv/hermes ]] || die "/srv/hermes absent."
if [[ "$FULL_SRV" -eq 1 ]]; then
    warn "--full-srv : l'archive peut dépasser la limite FAT32 de 4 Go."
    tar --acls --xattrs -C / -czf "$OUT/srv-hermes-full.tar.gz" srv/hermes
    ok "srv-hermes-full.tar.gz — $(du -h "$OUT/srv-hermes-full.tar.gz" | cut -f1)"
else
    tar --acls --xattrs -C / -czf "$OUT/srv-hermes-config.tar.gz" \
        --exclude='srv/hermes/pbf/*.osm.pbf' \
        --exclude='srv/hermes/ors.jar' \
        --exclude='srv/hermes/pbf/.tmp-*' \
        --exclude='srv/hermes/datasets/*/graphs' \
        --exclude='srv/hermes/datasets/*/elevation_cache' \
        --exclude='srv/hermes/datasets/*/merged.osm.pbf' \
        --exclude='srv/hermes/datasets/*/merged.osm.pbf.orig' \
        --exclude='srv/hermes/datasets/*/communes.geojson' \
        --exclude='srv/hermes/datasets/*/tunnels-logiques.json' \
        --exclude='srv/hermes/datasets/*/mm' \
        --exclude='srv/hermes/datasets/*/extracts' \
        --exclude='srv/hermes/logs/*' \
        --exclude='srv/hermes/datasets/*/logs/*' \
        srv/hermes
    ok "srv-hermes-config.tar.gz — $(du -h "$OUT/srv-hermes-config.tar.gz" | cut -f1)"
    log "Exclus : PBF, graphs/, elevation_cache/, merged.osm.pbf, communes,"
    log "tunnels, mm/, extracts/, logs/. Ils sont reconstruits en phase 8."
fi

# ---------------------------------------------------------------------------
# 3. /opt/hermes-api (sans venv ni caches)
# ---------------------------------------------------------------------------
step "Archive /opt/hermes-api"
[[ -d "$API_SOURCE" ]] || die "Source API absente: $API_SOURCE"
API_PARENT="$(dirname "$API_SOURCE")"
API_BASE="$(basename "$API_SOURCE")"
[[ "$API_PARENT" != "/" ]] || die "Source API invalide: $API_SOURCE"

REQUIRED_API_FILES=(
    app/main.py
    app/aux.py
    app/communes.py
    app/communes_extract.py
    app/dataset_state.py
    app/serving.py
    scripts/hermes-prepare-aux.sh
    scripts/group_tunnels.py
    scripts/hermes-idle-check.sh
)
for required_api_file in "${REQUIRED_API_FILES[@]}"; do
    [[ -f "$API_SOURCE/$required_api_file" ]] \
        || die "Fichier API obligatoire absent: $API_SOURCE/$required_api_file"
done

COMMON_EXCLUDES=(
    --exclude='*/venv'
    --exclude='*/.pytest_cache'
    --exclude='*/app/__pycache__'
    --exclude='*/tests/__pycache__'
    --exclude='*/app/*.bak*'
    --exclude='*/app/templates/*.bak*'
    --exclude='*/app/*.bck*'
    --exclude='*/app/*.broken*'
    --exclude='*/scripts/*.bak*'
    --exclude='*/scripts/*.bck*'
    --exclude='*/app/='
    --exclude='*/app/main.py.2026*'
)
tar --acls --xattrs -C "$API_PARENT" -czf "$OUT/opt-hermes-api.tar.gz" \
    --transform="s|^${API_BASE}|opt/hermes-api|" \
    "${COMMON_EXCLUDES[@]}" \
    "$API_BASE"
ok "opt-hermes-api.tar.gz — $(du -h "$OUT/opt-hermes-api.tar.gz" | cut -f1)"

# Archive attendue par 06_hermes_api_admin.sh : racine « hermes-api/ » et
# aucun cache. Elle est régénérée dans le même passage pour éviter qu'une
# ancienne version du code ne soit utilisée par la phase 6.
tar --acls --xattrs -C "$API_PARENT" -czf "$OUT/hermes-api-code.tar.gz" \
    --transform="s|^${API_BASE}|hermes-api|" \
    "${COMMON_EXCLUDES[@]}" \
    "$API_BASE"
ok "hermes-api-code.tar.gz — $(du -h "$OUT/hermes-api-code.tar.gz" | cut -f1)"
log "Le venv est exclu des deux archives : il est recréé par 06_hermes_api_admin.sh."

# ---------------------------------------------------------------------------
# 4. Éléments système hors paquets
# ---------------------------------------------------------------------------
step "Archive system-extras"
SYS_PATHS=(
    etc/systemd/system/ors@.service
    etc/systemd/system/hermes-idle.service
    etc/systemd/system/hermes-idle.timer
    etc/systemd/system/hermes-power-on.service
    etc/systemd/system/wol.service
    usr/lib/systemd/system-sleep/50-hermes-resume
    usr/local/sbin/shutdown
    usr/local/sbin/poweroff
    usr/local/sbin/halt
    usr/local/sbin/hermes-tailscale-ready
    usr/local/sbin/setup-hermes-network.sh
    etc/sudoers.d/hermes-api
    etc/sudoers.d/00-hermes-secure-path
    etc/netplan
    etc/ssh/sshd_config.d
    etc/sysctl.d/99-hermes.conf
    etc/modprobe.d/broadcom-wl.conf
    etc/modules-load.d/hermes-fuse.conf
    etc/modules-load.d/hermes-tun.conf
    etc/apt/apt.conf.d/51-hermes-unattended.conf
    etc/cloud/cloud.cfg.d/99-disable-network-config.cfg
    etc/bluetooth/main.conf
    var/log/installer/autoinstall-user-data
)
EXISTING=()
for p in "${SYS_PATHS[@]}"; do
    [[ -e "/$p" ]] && EXISTING+=("$p")
done
(( ${#EXISTING[@]} > 0 )) || die "Aucun élément système trouvé."
tar --acls --xattrs -C / -czf "$OUT/system-extras.tar.gz" "${EXISTING[@]}"
ok "system-extras.tar.gz — $(du -h "$OUT/system-extras.tar.gz" | cut -f1)"
warn "Cette archive contient /etc/netplan (mot de passe Wi-Fi en clair)"
warn "et /etc/sudoers.d. Elle doit être protégée."

# ---------------------------------------------------------------------------
# 5. Binaires reconstructibles mais utiles hors ligne
# ---------------------------------------------------------------------------
step "Binaires ORS et map_matching_2"
if [[ -f /srv/hermes/ors.jar ]]; then
    tar --acls --xattrs -C / -czf "$OUT/ors-jar.tar.gz" srv/hermes/ors.jar
    ok "ors-jar.tar.gz — $(du -h "$OUT/ors-jar.tar.gz" | cut -f1)"
else
    warn "/srv/hermes/ors.jar absent : archive non créée."
fi
if [[ -d /opt/map-matching-2 ]]; then
    tar --acls --xattrs -C / -czf "$OUT/map-matching-2.tar.gz" opt/map-matching-2
    ok "map-matching-2.tar.gz — $(du -h "$OUT/map-matching-2.tar.gz" | cut -f1)"
else
    warn "/opt/map-matching-2 absent : archive non créée."
fi

# ---------------------------------------------------------------------------
# 6. Empreintes et contrôle FAT32
# ---------------------------------------------------------------------------
step "Empreintes et contrôle de taille"
( cd "$OUT" && sha256sum ./*.tar.gz > SHA256SUMS )
sed 's/^/  /' "$OUT/SHA256SUMS"
for t in "$OUT"/*.tar.gz; do
    size=$(stat -c%s "$t")
    if (( size > 4 * 1024 * 1024 * 1024 )); then
        warn "$(basename "$t") dépasse 4 Go : incompatible FAT32 en un seul fichier."
        warn "Utiliser une partition ext4/exFAT ou découper l'archive."
    fi
    tar -tzf "$t" >/dev/null || die "Archive corrompue : $t"
done
ok "Toutes les archives sont lisibles."

# ---------------------------------------------------------------------------
# 7. Reconstruction du bundle
# ---------------------------------------------------------------------------
if [[ "$NO_REPACK" -eq 0 ]]; then
    step "Reconstruction de $BUNDLE_NAME.tar.gz"
    tar -C "$PARENT_DIR" -czf "$PARENT_DIR/$BUNDLE_NAME.tar.gz" "$BUNDLE_NAME"
    ( cd "$PARENT_DIR" && sha256sum "$BUNDLE_NAME.tar.gz" > "$BUNDLE_NAME.tar.gz.sha256" )
    ok "Bundle : $PARENT_DIR/$BUNDLE_NAME.tar.gz"
    cat "$PARENT_DIR/$BUNDLE_NAME.tar.gz.sha256"
else
    warn "--no-repack : bundle non reconstruit."
fi

step "Synthèse"
ls -lh "$OUT" | sed 's/^/  /'
cat <<EOF

Payloads prêts dans : $OUT

Prochaine étape :
  1. copier le bundle ou le dossier payload/ sur la clé USB (FAT32) ;
  2. sur la production, après la phase 4, exécuter :
       sudo ./12_restore_payloads.sh --payload-dir <chemin_des_tarballs>
  3. puis les phases 5 à 8.

Rappel : etc-hermes.tar.gz et system-extras.tar.gz contiennent des secrets.
EOF
ok "Export terminé."
