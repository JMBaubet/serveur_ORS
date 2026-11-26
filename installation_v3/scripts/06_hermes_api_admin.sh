#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# 06_hermes_api_admin.sh — Phase 6 : contrôleur hermes-api et IHM admin.
#
# Installe :
#   - le code applicatif depuis payload/hermes-api-code.tar.gz ;
#   - l'environnement virtuel Python et les dépendances figées ;
#   - map_matching_2 (AppImage) ;
#   - /etc/hermes/hermes.conf (token admin généré aléatoirement) ;
#   - hermes-api.service (écoute sur l'IP Tailscale uniquement) ;
#   - l'IHM admin /admin/ (servie par la même application).
#
# L'API a deux niveaux :
#   - user  : /api/v1/ping, /datasets, /communes/detect, /tunnels/detect… sans token ;
#   - admin : /api/v1/regions*, /api/v1/geofabrik/regions… avec X-Admin-Token.
#
# Usage :
#   sudo ./06_hermes_api_admin.sh
#   sudo ./06_hermes_api_admin.sh --bind-local   # 127.0.0.1 si Tailscale absent
#   sudo ./06_hermes_api_admin.sh --force-code   # réinstalle le code
#   sudo ./06_hermes_api_admin.sh --skip-tests
# ---------------------------------------------------------------------------

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/common.sh
source "$SCRIPT_DIR/lib/common.sh"

BIND_LOCAL=0
FORCE_CODE=0
SKIP_TESTS=0
while [[ $# -gt 0 ]]; do
    case "$1" in
        --bind-local) BIND_LOCAL=1; shift ;;
        --force-code) FORCE_CODE=1; shift ;;
        --skip-tests) SKIP_TESTS=1; shift ;;
        -h|--help) awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; exit 0 ;;
        *) die "Option inconnue : $1" ;;
    esac
done

require_root
load_env
check_systemd
start_log "06_hermes_api_admin"
banner "Phase 6 — Contrôleur hermes-api et IHM admin"

# ---------------------------------------------------------------------------
# 1. Hôte d'écoute
# ---------------------------------------------------------------------------
step "Détermination de l'hôte d'écoute"
if [[ -n "${TAILSCALE_IP:-}" ]]; then
    BIND_HOST="$TAILSCALE_IP"
    ok "Écoute sur l'IP Tailscale : $BIND_HOST"
elif [[ "$BIND_LOCAL" -eq 1 ]]; then
    BIND_HOST="127.0.0.1"
    warn "Tailscale absent : écoute locale uniquement (--bind-local)."
else
    die "TAILSCALE_IP est vide. Rejoindre le tailnet (phase 3) ou utiliser --bind-local."
fi
[[ "$BIND_HOST" != "0.0.0.0" ]] || die "Refus d'écouter sur 0.0.0.0 : l'API doit rester privée."

require_paths /etc/hermes/hermes.conf /srv/hermes/datasets /srv/hermes/pbf \
              /srv/hermes/polygons /srv/hermes/logs
getent passwd hermes-api >/dev/null 2>&1 || die "Compte hermes-api absent : exécuter 04_users_permissions.sh."
getent group hermes-datasets >/dev/null 2>&1 || die "Groupe hermes-datasets absent : exécuter 04_users_permissions.sh."

# ---------------------------------------------------------------------------
# 2. Code applicatif
# ---------------------------------------------------------------------------
step "Installation du code applicatif"
PAYLOAD="$PAYLOAD_DIR/hermes-api-code.tar.gz"
[[ -f "$PAYLOAD" ]] || die "Payload introuvable : $PAYLOAD"
mkdir -p /opt

if [[ -d /opt/hermes-api/app ]]; then
    if [[ "$FORCE_CODE" -eq 1 ]]; then
        BACKUP="/var/backups/hermes-api-code-$(date +%Y%m%d-%H%M%S)"
        mkdir -p "$BACKUP"
        cp -a /opt/hermes-api/app /opt/hermes-api/scripts /opt/hermes-api/tests \
              /opt/hermes-api/pytest.ini "$BACKUP/" 2>/dev/null || true
        warn "Code existant sauvegardé dans $BACKUP"
        rm -rf /opt/hermes-api/app /opt/hermes-api/scripts /opt/hermes-api/tests
        tar -xzf "$PAYLOAD" -C /opt
        ok "Code réinstallé"
    else
        ok "Code déjà présent : conservation (utiliser --force-code pour réinstaller)"
    fi
else
    tar -xzf "$PAYLOAD" -C /opt
    ok "Code extrait dans /opt/hermes-api"
fi

chown -R root:hermes-api /opt/hermes-api
chmod -R g+rwX /opt/hermes-api
chmod 755 /opt/hermes-api/scripts/hermes-idle-check.sh \
           /opt/hermes-api/scripts/hermes-prepare-aux.sh
find /opt/hermes-api -type d -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null || true
find /opt/hermes-api -type d -name .pytest_cache -prune -exec rm -rf {} + 2>/dev/null || true

# ---------------------------------------------------------------------------
# 3. Environnement virtuel
# ---------------------------------------------------------------------------
step "Environnement virtuel Python"
if [[ ! -x /opt/hermes-api/venv/bin/python ]]; then
    sudo -u hermes-api python3 -m venv /opt/hermes-api/venv
    ok "venv créé"
else
    ok "venv déjà présent"
fi
REQ=/opt/hermes-api/requirements.txt
[[ -f "$REQ" ]] || REQ="$PAYLOAD_DIR/requirements.txt"
sudo -u hermes-api /opt/hermes-api/venv/bin/pip install --upgrade pip -q
sudo -u hermes-api /opt/hermes-api/venv/bin/pip install -r "$REQ" -q
ok "Dépendances installées : $(sudo -u hermes-api /opt/hermes-api/venv/bin/python -c 'import fastapi,shapely,uvicorn; print(f"fastapi {fastapi.__version__}, shapely {shapely.__version__}, uvicorn {uvicorn.__version__}")')"

# ---------------------------------------------------------------------------
# 4. map_matching_2
# ---------------------------------------------------------------------------
step "map_matching_2"
MM_DIR=/opt/map-matching-2
MM_BIN="$MM_DIR/map_matching_2.AppImage"
mkdir -p "$MM_DIR"
if [[ ! -x "$MM_BIN" ]]; then
    curl -fL --retry 3 -o "$MM_BIN" \
        "https://github.com/addy90/map-matching-2/releases/download/v1.2.1/map_matching_2-1.2.1-x86_64.AppImage"
    chmod 755 "$MM_BIN"
    ok "AppImage téléchargée : $(du -h "$MM_BIN" | cut -f1)"
else
    ok "AppImage déjà présente"
fi
chown root:hermes-api "$MM_BIN"
# Le module noyau fuse doit être disponible pour l'AppImage. Le charger
# explicitement évite un échec si ProtectKernelModules=yes empêche
# l'auto-chargement au premier usage.
modprobe fuse 2>/dev/null || true
echo fuse > /etc/modules-load.d/hermes-fuse.conf
MM_VERSION="$(sudo -u hermes-api env HOME=/opt/hermes-api "$MM_BIN" --version 2>&1 || true)"
if [[ -n "$MM_VERSION" ]]; then
    ok "map_matching_2 : $(head -n1 <<<"$MM_VERSION")"
else
    warn "map_matching_2 ne s'exécute pas. Vérifier FUSE (libfuse2t64)."
fi

# ---------------------------------------------------------------------------
# 5. /etc/hermes/hermes.conf
# ---------------------------------------------------------------------------
step "Configuration /etc/hermes/hermes.conf"
CONF=/etc/hermes/hermes.conf
mkdir -p /etc/hermes

conf_set() {
    local key="$1" val="$2"
    if grep -qE "^${key}=" "$CONF"; then
        sed -i "s|^${key}=.*|${key}=${val}|" "$CONF"
    else
        printf '%s=%s\n' "$key" "$val" >> "$CONF"
    fi
}

if [[ ! -f "$CONF" ]]; then
    ADMIN_TOKEN="$(openssl rand -hex 32)"
    install -m 640 -o root -g hermes-api "$CONFIG_DIR/hermes.conf.template" "$CONF"
    sed -i \
        -e "s|__API_HOST__|${BIND_HOST}|g" \
        -e "s|__API_PORT__|${API_PORT}|g" \
        -e "s|__ADMIN_TOKEN__|${ADMIN_TOKEN}|g" \
        -e "s|__ORS_JAVA_XMX__|${ORS_JAVA_XMX}|g" \
        -e "s|__IDLE_GRACE_MINUTES__|${IDLE_GRACE_MINUTES}|g" \
        "$CONF"
    ok "Configuration créée (token admin généré, 64 caractères hex)"
else
    ok "Configuration existante conservée"
    conf_set API_HOST "$BIND_HOST"
    conf_set API_PORT "$API_PORT"
    conf_set ORS_JAVA_XMX "$ORS_JAVA_XMX"
    conf_set IDLE_GRACE_MINUTES "$IDLE_GRACE_MINUTES"
    if ! grep -qE '^ADMIN_TOKEN=.+' "$CONF" \
       || grep -qE '^ADMIN_TOKEN=__ADMIN_TOKEN__$' "$CONF"; then
        conf_set ADMIN_TOKEN "$(openssl rand -hex 32)"
        ok "ADMIN_TOKEN absent ou non rendu : nouveau token généré"
    fi
fi
chown root:hermes-api "$CONF"
chmod 640 "$CONF"

# Contrôle de lecture par le compte de service.
if sudo -u hermes-api test -r "$CONF"; then
    ok "hermes-api peut lire $CONF"
else
    die "hermes-api ne peut pas lire $CONF (vérifier chown root:hermes-api, mode 640)."
fi

# ---------------------------------------------------------------------------
# 6. Service systemd hermes-api
# ---------------------------------------------------------------------------
step "Service systemd hermes-api"
UNIT=/etc/systemd/system/hermes-api.service
backup_file "$UNIT"
cat > "$UNIT" <<'EOF'
[Unit]
Description=Hermes API Controller (FastAPI)
After=network-online.target
Wants=network-online.target
__TAILSCALE_DEPENDENCIES__

[Service]
Type=simple
User=hermes-api
Group=hermes-api
WorkingDirectory=/opt/hermes-api
EnvironmentFile=/etc/hermes/hermes.conf
Environment="PYTHONDONTWRITEBYTECODE=1"
Environment="HOME=/opt/hermes-api"
__TAILSCALE_PREEXEC__
ExecStart=/opt/hermes-api/venv/bin/uvicorn app.main:app --host ${API_HOST} --port ${API_PORT}
Restart=on-failure
RestartSec=10
TimeoutStartSec=150

# État (verrous build/aux/download, last-activity)
RuntimeDirectory=hermes-api
RuntimeDirectoryMode=0755

# Durcissement. Les chemins inscriptibles doivent exister (phase 4).
# Le préfixe « - » tolère l'absence de /run/sudo et /var/lib/sudo au boot.
ProtectSystem=strict
ProtectHome=read-only
PrivateTmp=yes
ReadWritePaths=/srv/hermes/datasets /srv/hermes/logs /srv/hermes/pbf /srv/hermes/polygons
ReadWritePaths=-/run/sudo -/var/lib/sudo
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
# AF_NETLINK est requis par `ip -br addr` dans hermes-tailscale-ready.
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX AF_NETLINK
RestrictNamespaces=yes
LockPersonality=yes
RestrictRealtime=yes
SystemCallArchitectures=native

# NoNewPrivileges, RestrictSUIDSGID et CapabilityBoundingSet sont
# volontairement absents : incompatibles avec sudo (démarrage ORS).

[Install]
WantedBy=multi-user.target
EOF
if [[ "$BIND_HOST" != "127.0.0.1" ]]; then
    sed -i \
        -e 's|^__TAILSCALE_DEPENDENCIES__$|After=tailscaled.service\nWants=tailscaled.service|' \
        -e 's|^__TAILSCALE_PREEXEC__$|ExecStartPre=/usr/local/sbin/hermes-tailscale-ready|' \
        "$UNIT"
else
    sed -i '/^__TAILSCALE_DEPENDENCIES__$/d;/^__TAILSCALE_PREEXEC__$/d' "$UNIT"
fi
chown root:root "$UNIT"
chmod 644 "$UNIT"

# Nettoyer un éventuel ancien drop-in qui écraserait l'ExecStart.
if [[ -d /etc/systemd/system/hermes-api.service.d ]]; then
    for dropin in /etc/systemd/system/hermes-api.service.d/*.conf; do
        [[ -e "$dropin" ]] || continue
        if grep -q '^ExecStart=' "$dropin"; then
            backup_file "$dropin"
            rm -f "$dropin"
            warn "Drop-in obsolète supprimé : $dropin"
        fi
    done
fi

systemctl daemon-reload
systemctl enable hermes-api.service >/dev/null
systemctl restart hermes-api.service
ok "Service redémarré"

step "Attente de l'API"
if wait_http "http://${BIND_HOST}:${API_PORT}/api/v1/ping" 45 2; then
    ok "API joignable : $(curl -fsS "http://${BIND_HOST}:${API_PORT}/api/v1/ping")"
else
    err "API injoignable après 45 s."
    journalctl -u hermes-api.service -n 60 --no-pager || true
    die "Corriger l'erreur ci-dessus avant de poursuivre."
fi

# ---------------------------------------------------------------------------
# 7. Validation fonctionnelle
# ---------------------------------------------------------------------------
step "Validation des deux niveaux d'API"
ADMIN_TOKEN_VALUE="$(grep -E '^ADMIN_TOKEN=' "$CONF" | cut -d= -f2-)"

code_admin="$(http_code "http://${BIND_HOST}:${API_PORT}/admin/")"
[[ "$code_admin" == "200" ]] && ok "/admin/ → 200" || warn "/admin/ → $code_admin"

code_user="$(http_code "http://${BIND_HOST}:${API_PORT}/api/v1/datasets")"
[[ "$code_user" == "200" ]] && ok "/api/v1/datasets (user) → 200" || warn "/api/v1/datasets → $code_user"

code_no_token="$(http_code "http://${BIND_HOST}:${API_PORT}/api/v1/geofabrik/regions")"
[[ "$code_no_token" == "401" ]] && ok "admin sans token → 401 (attendu)" || warn "admin sans token → $code_no_token"

code_token="$(curl -sS -o /dev/null -w '%{http_code}' --max-time 20 \
    -H "X-Admin-Token: ${ADMIN_TOKEN_VALUE}" \
    "http://${BIND_HOST}:${API_PORT}/api/v1/geofabrik/regions" || true)"
if [[ "$code_token" == "200" ]]; then
    ok "admin avec token → 200"
else
    warn "admin avec token → $code_token (503 si Geofabrik est injoignable)"
fi

# ---------------------------------------------------------------------------
# 8. Tests unitaires
# ---------------------------------------------------------------------------
if [[ "$SKIP_TESTS" -eq 0 ]]; then
    step "Tests unitaires"
    if sudo -u hermes-api env PYTHONDONTWRITEBYTECODE=1 \
        bash -c "cd /opt/hermes-api && venv/bin/python -m pytest tests/ -q -p no:cacheprovider"; then
        ok "Tests unitaires : OK"
    else
        die "Tests unitaires en échec : le service est démarré mais le code doit être corrigé."
    fi
else
    warn "Tests unitaires ignorés (--skip-tests)"
fi

# Le code n'a pas besoin d'être modifiable par le compte de service :
# le rendre non inscriptible au groupe (le venv reste gérable par root).
chmod -R g-w /opt/hermes-api/app /opt/hermes-api/scripts /opt/hermes-api/tests 2>/dev/null || true
chmod g-w /opt/hermes-api/pytest.ini /opt/hermes-api/requirements.txt 2>/dev/null || true

# ---------------------------------------------------------------------------
# 9. Synthèse
# ---------------------------------------------------------------------------
step "Synthèse"
echo "  Code        : /opt/hermes-api"
echo "  Config      : $CONF (root:hermes-api 640)"
echo "  Token admin : sudo grep '^ADMIN_TOKEN=' $CONF  (ne pas afficher en clair)"
echo "  Écoute      : ${BIND_HOST}:${API_PORT}"
echo "  IHM admin   : http://${BIND_HOST}:${API_PORT}/admin/"
echo
echo "Depuis un appareil du tailnet :"
echo "  curl -H \"X-Admin-Token: \$(sudo grep '^ADMIN_TOKEN=' $CONF | cut -d= -f2)\" \\"
echo "       http://${BIND_HOST}:${API_PORT}/api/v1/geofabrik/regions"
echo
echo "Depuis un Mac, tunnel SSH :"
echo "  ssh -N -L 9000:${BIND_HOST}:9000 ${ADMIN_USER}@${TAILSCALE_HOSTNAME:-hermes}"
echo "  puis http://localhost:9000/admin/"
ok "Phase 6 terminée."
printf '\nProchaine étape : sudo %s/07_idle_wol.sh\n' "$SCRIPT_DIR"
