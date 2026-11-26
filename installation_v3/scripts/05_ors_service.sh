#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# 05_ors_service.sh — Phase 5 : moteur de routage OpenRouteService.
#
# Ce script installe :
#   - /srv/hermes/ors.jar (ORS 9.9.0) ;
#   - /etc/systemd/system/ors@.service (template, PAS une unité par dataset).
#
# Le template est le point corrigé de l'incident du 18/11/2026 :
# sans lui, `systemctl start ors@<dataset>` renvoie rc=5 et tout build échoue.
#
# Le script ne démarre aucune instance : les datasets sont créés en phase 8.
#
# Usage :
#   sudo ./05_ors_service.sh
#   sudo ./05_ors_service.sh --force-download
# ---------------------------------------------------------------------------

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/common.sh
source "$SCRIPT_DIR/lib/common.sh"

FORCE=0
while [[ $# -gt 0 ]]; do
    case "$1" in
        --force-download) FORCE=1; shift ;;
        -h|--help) awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; exit 0 ;;
        *) die "Option inconnue : $1" ;;
    esac
done

require_root
load_env
check_systemd
start_log "05_ors_service"
banner "Phase 5 — Service de routage ORS"

require_cmd java
require_cmd curl
require_paths /etc/hermes/hermes.conf /srv/hermes

# ---------------------------------------------------------------------------
# 1. Prérequis de permissions
# ---------------------------------------------------------------------------
step "Contrôle des prérequis"
getent passwd ors >/dev/null || die "Compte ors absent : exécuter 04_users_permissions.sh."
getent group hermes-datasets >/dev/null || die "Groupe hermes-datasets absent : exécuter 04_users_permissions.sh."
[[ -d /srv/hermes ]] || die "/srv/hermes absent : exécuter 04_users_permissions.sh."
ok "Comptes et arborescence présents"

# ---------------------------------------------------------------------------
# 2. Téléchargement de ors.jar
# ---------------------------------------------------------------------------
JAR=/srv/hermes/ors.jar
ORS_URL="https://github.com/GIScience/openrouteservice/releases/download/v${ORS_VERSION}/ors.jar"

step "Téléchargement ORS ${ORS_VERSION}"
if [[ -s "$JAR" && "$FORCE" -eq 0 ]]; then
    ok "ors.jar déjà présent : $(du -h "$JAR" | cut -f1)"
else
    log "URL : $ORS_URL"
    tmp="$(mktemp /tmp/ors.jar.XXXXXX)"
    if ! curl -fL --retry 3 --retry-delay 5 -o "$tmp" "$ORS_URL"; then
        rm -f "$tmp"
        die "Téléchargement de ors.jar échoué (vérifier l'accès à GitHub)."
    fi
    size=$(stat -c%s "$tmp")
    if (( size < 50 * 1024 * 1024 )); then
        rm -f "$tmp"
        die "ors.jar suspect : $size octets (attendu ~87 Mo)."
    fi
    install -o ors -g ors -m 750 "$tmp" "$JAR"
    rm -f "$tmp"
    ok "ors.jar installé : $(du -h "$JAR" | cut -f1)"
fi
stat -c '  %n  %U:%G  %a  %s octets' "$JAR"

# ---------------------------------------------------------------------------
# 3. Template systemd ors@.service
# ---------------------------------------------------------------------------
step "Template systemd ors@.service"
UNIT=/etc/systemd/system/ors@.service
backup_file "$UNIT"
cat > "$UNIT" <<'EOF'
[Unit]
Description=OpenRouteService (dataset %i)
After=network-online.target
Wants=network-online.target
# Borne les boucles de crash : 5 redémarrages max en 5 minutes.
StartLimitIntervalSec=300
StartLimitBurst=5

[Service]
Type=simple
User=ors
# Groupe primaire = hermes-datasets : indispensable pour écrire dans
# /srv/hermes/datasets/%i (hermes-api:hermes-datasets 2770).
Group=hermes-datasets
WorkingDirectory=/srv/hermes/datasets/%i
EnvironmentFile=/etc/hermes/hermes.conf
ExecStart=/usr/bin/java $ORS_JAVA_XMX -jar /srv/hermes/ors.jar /srv/hermes/datasets/%i/ors-config.yml
Restart=on-failure
RestartSec=10
SuccessExitStatus=143

# Durcissement. Les trois chemins ReadWritePaths DOIVENT exister avant
# le premier démarrage, sinon systemd échoue en 226/NAMESPACE.
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
ReadWritePaths=/srv/hermes/datasets/%i/graphs /srv/hermes/datasets/%i/elevation_cache /srv/hermes/datasets/%i/logs
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
RestrictNamespaces=yes
LockPersonality=yes
RestrictRealtime=yes
RestrictSUIDSGID=yes
SystemCallArchitectures=native
CapabilityBoundingSet=

# MemoryDenyWriteExecute volontairement absent : la JVM utilise un JIT.

[Install]
WantedBy=multi-user.target
EOF
chown root:root "$UNIT"
chmod 644 "$UNIT"

systemctl daemon-reload
ok "Template installé et systemd rechargé"

step "Vérification de l'instanciation"
if systemctl cat ors@Monaco.service >/dev/null 2>&1; then
    ok "Le template s'instancie : ors@Monaco.service est reconnu"
else
    err "Le template ne s'instancie pas. Vérifier : systemctl cat ors@.service"
fi

if systemd-analyze verify ors@.service >/dev/null 2>&1; then
    ok "systemd-analyze verify : OK"
else
    warn "systemd-analyze verify a signalé un avertissement (souvent lié à un chemin absent)."
fi

# ---------------------------------------------------------------------------
# 4. Contrôle de la configuration ORS globale
# ---------------------------------------------------------------------------
step "Contrôle de /etc/hermes/hermes.conf"
if [[ -r /etc/hermes/hermes.conf ]]; then
    if grep -qE '^ORS_JAVA_XMX=' /etc/hermes/hermes.conf; then
        ok "ORS_JAVA_XMX : $(grep -E '^ORS_JAVA_XMX=' /etc/hermes/hermes.conf | cut -d= -f2-)"
    else
        warn "ORS_JAVA_XMX absent de hermes.conf : ajouter ORS_JAVA_XMX=-Xmx3g"
    fi
else
    warn "/etc/hermes/hermes.conf absent : il sera créé en phase 6."
fi

cat <<EOF

Le template ors@.service est prêt. Aucune instance n'est démarrée :
un dataset doit d'abord être créé par l'API (phase 8).

  Vérifier le template : systemctl cat ors@Monaco.service
  Démarrer un dataset  : sudo systemctl start ors@Monaco.service
  Journal              : sudo journalctl -u ors@Monaco.service -f

EOF
ok "Phase 5 terminée."
printf '\nProchaine étape : sudo %s/06_hermes_api_admin.sh\n' "$SCRIPT_DIR"
