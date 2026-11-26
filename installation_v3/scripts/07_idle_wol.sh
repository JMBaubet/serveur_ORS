#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# 07_idle_wol.sh — Phase 7 : veille automatique et réveil Wake-on-LAN.
#
# Installe :
#   - wol.service (ethtool wol g sur l'interface filaire) ;
#   - les wrappers shutdown/poweroff/halt qui suspendent au lieu d'éteindre ;
#   - hermes-idle.service + hermes-idle.timer (contrôle toutes les 5 min) ;
#   - le hook de réinitialisation de last-activity après reprise.
#
# La veille est un mécanisme de sécurité : une extinction réelle du Mac mini
# ne peut être annulée que par WoL (S3), d'où les wrappers.
#
# Usage :
#   sudo ./07_idle_wol.sh --help
#   sudo ./07_idle_wol.sh
#
# Options : -h, --help
# ---------------------------------------------------------------------------

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/common.sh
source "$SCRIPT_DIR/lib/common.sh"

if [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
    awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"
    exit 0
fi

require_root
load_env
check_systemd
start_log "07_idle_wol"
banner "Phase 7 — Veille et Wake-on-LAN"

iface_exists "$ETH_IFACE" || die "Interface $ETH_IFACE introuvable. Exécuter la phase 3."
require_cmd ethtool
require_paths /etc/hermes/hermes.conf /opt/hermes-api/scripts/hermes-idle-check.sh

# ---------------------------------------------------------------------------
# 1. Wake-on-LAN
# ---------------------------------------------------------------------------
step "Activation du Wake-on-LAN sur $ETH_IFACE"
current_wol="$(ethtool "$ETH_IFACE" 2>/dev/null | awk -F': ' '/Wake-on:/{print $2}' | head -n1)"
echo "  Wake-on actuel : ${current_wol:-inconnu}"
if [[ "$current_wol" != "g" ]]; then
    if ethtool --change "$ETH_IFACE" wol g; then
        ok "Wake-on-LAN activé (magic packet)"
    else
        warn "Impossible d'activer le WoL. Vérifier le firmware (Wake for network access)."
    fi
else
    ok "Wake-on-LAN déjà actif"
fi

WOL_UNIT=/etc/systemd/system/wol.service
backup_file "$WOL_UNIT"
cat > "$WOL_UNIT" <<EOF
[Unit]
Description=Enable Wake On Lan on ${ETH_IFACE}
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=$(command -v ethtool) --change ${ETH_IFACE} wol g
RemainAfterExit=yes

[Install]
WantedBy=multi-user.target
EOF
chmod 644 "$WOL_UNIT"
systemctl daemon-reload
systemctl enable --now wol.service
ok "wol.service actif"

# ---------------------------------------------------------------------------
# 2. Wrappers d'extinction
# ---------------------------------------------------------------------------
step "Wrappers shutdown / poweroff / halt"
for cmd in shutdown poweroff halt; do
    tee "/usr/local/sbin/$cmd" >/dev/null <<'EOF'
#!/bin/bash
# Wrapper Hermes : une extinction réelle rendrait le serveur inaccessible
# (le WoL ne fonctionne qu'en S3). On suspend à la place.
# Pour une extinction réelle et volontaire :
#     sudo /bin/systemctl poweroff
echo "Wrapper hermes : extinction désactivée. Utilisez 'sudo /bin/systemctl poweroff' pour une extinction réelle."
exec /bin/systemctl suspend
EOF
    chmod 755 "/usr/local/sbin/$cmd"
    chown root:root "/usr/local/sbin/$cmd"
done
ok "Wrappers installés dans /usr/local/sbin"

# secure_path : /usr/local/sbin doit précéder /usr/sbin.
step "secure_path sudoers"
SECURE_DROPIN=/etc/sudoers.d/00-hermes-secure-path
cat > "$SECURE_DROPIN" <<'EOF'
# Hermes : les wrappers /usr/local/sbin doivent primer sur /usr/sbin.
Defaults secure_path="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
EOF
chmod 440 "$SECURE_DROPIN"
chown root:root "$SECURE_DROPIN"
if visudo -cf "$SECURE_DROPIN" >/dev/null; then
    ok "secure_path configuré ($SECURE_DROPIN)"
else
    rm -f "$SECURE_DROPIN"
    die "Drop-in sudoers invalide ; fichier supprimé."
fi
if sudo -n sh -c 'command -v shutdown' 2>/dev/null | grep -q '^/usr/local/sbin/shutdown$'; then
    ok "Résolution de shutdown : /usr/local/sbin/shutdown"
else
    warn "La résolution de shutdown n'a pas pu être vérifiée (session sudo non interactive)."
fi

# ---------------------------------------------------------------------------
# 3. Script de veille
# ---------------------------------------------------------------------------
step "Script hermes-idle-check.sh"
IDLE_SCRIPT=/opt/hermes-api/scripts/hermes-idle-check.sh
[[ -f "$IDLE_SCRIPT" ]] || die "$IDLE_SCRIPT absent : exécuter la phase 6."
chown root:hermes-api "$IDLE_SCRIPT"
chmod 755 "$IDLE_SCRIPT"
bash -n "$IDLE_SCRIPT"
ok "Syntaxe du script valide"

# IDLE_GRACE_MINUTES est lu dans /etc/hermes/hermes.conf par le script.
CONF=/etc/hermes/hermes.conf
if grep -qE '^IDLE_GRACE_MINUTES=' "$CONF"; then
    sed -i "s|^IDLE_GRACE_MINUTES=.*|IDLE_GRACE_MINUTES=${IDLE_GRACE_MINUTES}|" "$CONF"
else
    printf 'IDLE_GRACE_MINUTES=%s\n' "$IDLE_GRACE_MINUTES" >> "$CONF"
fi
# sed -i peut changer le groupe du fichier : rétablir les droits attendus.
chown root:hermes-api "$CONF"
chmod 640 "$CONF"
ok "IDLE_GRACE_MINUTES=${IDLE_GRACE_MINUTES} dans $CONF"

# ---------------------------------------------------------------------------
# 4. Unités systemd
# ---------------------------------------------------------------------------
step "Unités hermes-idle"
cat > /etc/systemd/system/hermes-idle.service <<'EOF'
[Unit]
Description=Hermes Idle Check
After=network.target

[Service]
Type=oneshot
ExecStart=/opt/hermes-api/scripts/hermes-idle-check.sh
Nice=10
IOSchedulingClass=idle
EOF

cat > /etc/systemd/system/hermes-idle.timer <<'EOF'
[Unit]
Description=Run Hermes Idle Check every 5 minutes

[Timer]
OnBootSec=5min
OnUnitActiveSec=5min
AccuracySec=1s
Unit=hermes-idle.service

[Install]
WantedBy=timers.target
EOF
chmod 644 /etc/systemd/system/hermes-idle.service /etc/systemd/system/hermes-idle.timer

# Hook de reprise : réinitialise last-activity après un réveil.
step "Hook de reprise (systemd-sleep)"
SLEEP_HOOK=/usr/lib/systemd/system-sleep/50-hermes-resume
cat > "$SLEEP_HOOK" <<'EOF'
#!/bin/sh
# Appelé par systemd-sleep avec $1 = pre|post, $2 = suspend|hibernate...
case "$1" in
    post)
        mkdir -p /run/hermes-api
        touch /run/hermes-api/last-activity
        chown hermes-api:hermes-api /run/hermes-api/last-activity 2>/dev/null || true
        ;;
esac
exit 0
EOF
chmod 755 "$SLEEP_HOOK"
chown root:root "$SLEEP_HOOK"
ok "Hook installé : $SLEEP_HOOK"

# Supprimer l'ancien drop-in s'il existe (évite un doublon).
OLD_DROPIN=/etc/systemd/system/systemd-suspend.service.d/hermes-resume.conf
if [[ -f "$OLD_DROPIN" ]]; then
    backup_file "$OLD_DROPIN"
    rm -f "$OLD_DROPIN"
    rmdir /etc/systemd/system/systemd-suspend.service.d 2>/dev/null || true
    warn "Ancien drop-in supprimé : $OLD_DROPIN"
fi

systemctl daemon-reload
systemctl enable --now hermes-idle.timer
ok "hermes-idle.timer activé"

# ---------------------------------------------------------------------------
# 5. Vérifications
# ---------------------------------------------------------------------------
step "Vérification du cycle de veille"
if "$IDLE_SCRIPT" --dry-run; then
    ok "Dry-run du script de veille : OK"
else
    warn "Le dry-run a renvoyé une erreur."
fi

systemctl list-timers hermes-idle.timer --no-pager | sed 's/^/  /'
ethtool "$ETH_IFACE" 2>/dev/null | grep -i -E 'Wake-on|Supports Wake-on' | sed 's/^/  /'

cat <<EOF

Comportement :
  - inactivité > ${IDLE_GRACE_MINUTES} min → systemctl suspend ;
  - signaux d'activité : build.lock, aux-prepare.lock, download.lock,
    sessions SSH, connexions établies sur 8002/9000 ;
  - après reprise : last-activity réinitialisé par ${SLEEP_HOOK}.

Test du réveil depuis une autre machine du LAN :
  sudo apt install -y wakeonlan
  wakeonlan $(iface_mac "$ETH_IFACE")

Extinction réelle et volontaire :
  sudo /bin/systemctl poweroff

EOF
ok "Phase 7 terminée."
printf '\nProchaine étape : sudo %s/08_datasets_monaco.sh\n' "$SCRIPT_DIR"
