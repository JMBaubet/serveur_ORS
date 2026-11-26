#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# 01_base_system.sh — Phase 1 : base système Ubuntu Server, paquets, réglages.
#
# Ce script est idempotent. Il :
#   - vérifie Ubuntu 24.04 et le noyau GA ;
#   - met à jour le système ;
#   - installe strictement les paquets nécessaires au serveur (sans desktop) ;
#   - règle hostname, timezone, NTP, sysctl, journald ;
#   - désactive les services inutiles en contexte serveur ;
#   - prépare /etc/hermes/hermes.env.
#
# Usage :
#   sudo ./01_base_system.sh
#   sudo ./01_base_system.sh --no-upgrade     # saute apt full-upgrade
# ---------------------------------------------------------------------------

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/common.sh
source "$SCRIPT_DIR/lib/common.sh"

DO_UPGRADE=1
while [[ $# -gt 0 ]]; do
    case "$1" in
        --no-upgrade) DO_UPGRADE=0; shift ;;
        -h|--help) awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; exit 0 ;;
        *) die "Option inconnue : $1" ;;
    esac
done

require_root
check_ubuntu_2404
check_systemd
start_log "01_base_system"
banner "Phase 1 — Base système"

# ---------------------------------------------------------------------------
# 1. Fichier de configuration
# ---------------------------------------------------------------------------
if [[ ! -f "$HERMES_ENV" ]]; then
    mkdir -p /etc/hermes
    install -m 600 -o root -g root "$CONFIG_DIR/hermes.env.example" "$HERMES_ENV"
    warn "Fichier de configuration créé : $HERMES_ENV"
    warn "Adaptez-le (interfaces, IP, Tailscale, Wi-Fi) puis relancez ce script."
    exit 2
fi
load_env

# ---------------------------------------------------------------------------
# 2. Squelette de /etc/hermes/hermes.conf
# ---------------------------------------------------------------------------
# Créé dès la phase 1 pour que le template ors@.service (phase 5) trouve
# son EnvironmentFile sans dépendre d'une phase ultérieure. Le token admin
# et l'IP d'écoute sont complétés en phase 6.
step "Squelette de configuration /etc/hermes"
CONF=/etc/hermes/hermes.conf
mkdir -p /etc/hermes
if [[ ! -f "$CONF" ]]; then
    install -m 600 -o root -g root "$CONFIG_DIR/hermes.conf.template" "$CONF"
    sed -i \
        -e "s|__API_HOST__|127.0.0.1|g" \
        -e "s|__API_PORT__|${API_PORT}|g" \
        -e "s|__ADMIN_TOKEN__||g" \
        -e "s|__ORS_JAVA_XMX__|${ORS_JAVA_XMX}|g" \
        -e "s|__IDLE_GRACE_MINUTES__|${IDLE_GRACE_MINUTES}|g" \
        "$CONF"
    chown root:root "$CONF"
    chmod 600 "$CONF"
    ok "Squelette créé : $CONF (root:root 600, ADMIN_TOKEN vide)"
else
    ok "Configuration existante conservée : $CONF"
fi

# ---------------------------------------------------------------------------
# 3. APT : forcer IPv4 avant tout téléchargement
# ---------------------------------------------------------------------------
step "Configuration APT (IPv4 + retries)"
cat > /etc/apt/apt.conf.d/99force-ipv4 <<'EOF'
// Hermes : éviter les échecs IPv6 sur archive.ubuntu.com.
Acquire::ForceIPv4 "true";
Acquire::Retries "3";
EOF
chmod 644 /etc/apt/apt.conf.d/99force-ipv4
ok "APT configuré pour IPv4 avec 3 tentatives"

# ---------------------------------------------------------------------------
# 4. Identité de la machine
# ---------------------------------------------------------------------------
step "Identité, timezone et horloge"
current_host="$(hostname)"
if [[ "$current_host" != "$HOSTNAME" ]]; then
    hostnamectl set-hostname "$HOSTNAME"
    ok "Hostname : $current_host → $HOSTNAME"
else
    ok "Hostname déjà correct : $HOSTNAME"
fi
if ! grep -qE "^127\.0\.1\.1[[:space:]]+${HOSTNAME}([[:space:]]|$)" /etc/hosts; then
    printf '127.0.1.1 %s\n' "$HOSTNAME" >> /etc/hosts
    ok "/etc/hosts : entrée 127.0.1.1 $HOSTNAME ajoutée"
fi

timedatectl set-timezone "$TIMEZONE"
timedatectl set-ntp true
ok "Timezone : $(timedatectl show -p Timezone --value), NTP : $(timedatectl show -p NTP --value)"

# Locale française (facultatif : n'échoue pas si déjà présente).
if command -v locale-gen >/dev/null 2>&1; then
    sed -i 's/^# *fr_FR.UTF-8 UTF-8/fr_FR.UTF-8 UTF-8/' /etc/locale.gen 2>/dev/null || true
    locale-gen >/dev/null 2>&1 || true
    update-locale LANG=fr_FR.UTF-8 >/dev/null 2>&1 || true
fi

# ---------------------------------------------------------------------------
# 5. Mise à jour et paquets
# ---------------------------------------------------------------------------
step "Mise à jour du système"
apt_update_once
if [[ "$DO_UPGRADE" -eq 1 ]]; then
    DEBIAN_FRONTEND=noninteractive apt-get "${APT_OPTS[@]}" full-upgrade -y -qq \
        -o Dpkg::Options::=--force-confdef \
        -o Dpkg::Options::=--force-confold
    ok "apt full-upgrade terminé"
else
    log "apt full-upgrade ignoré (--no-upgrade)"
fi

step "Paquets de base (serveur uniquement)"
BASE_PACKAGES=(
    apt-transport-https
    ca-certificates
    curl
    wget
    gnupg
    lsb-release
    ethtool
    mokutil
    dmidecode
    pciutils
    jq
    acl
    python3
    python3-pip
    python3-venv
    python3-yaml
    osmium-tool
    openjdk-17-jre-headless
    libfuse2t64
)
apt_install "${BASE_PACKAGES[@]}"
ok "Paquets de base installés"

# Noyau GA : la carte Broadcom BCM4331 n'est pas compatible avec le noyau HWE.
step "Contrôle du noyau"
if dpkg -l 'linux-generic-hwe-24.04' 2>/dev/null | grep -q '^ii'; then
    warn "linux-generic-hwe-24.04 est installé (noyau $(uname -r))."
    warn "Le pilote broadcom-sta-dkms 23ubuntu1.1 est incompatible avec le HWE 6.17."
    warn "Pour le Wi-Fi Broadcom, rester sur linux-generic (GA 6.8) ou passer"
    warn "broadcom-sta-dkms en 23ubuntu1.2. Ce script n'a pas supprimé le HWE"
    warn "(risque de supprimer le noyau en cours d'exécution)."
else
    ok "Noyau GA (pas de HWE installé) : $(uname -r)"
fi
if ! dpkg -l 'linux-generic' 2>/dev/null | grep -q '^ii'; then
    log "Installation de linux-generic (GA)…"
    apt_install linux-generic
fi

# ---------------------------------------------------------------------------
# 6. Paquets optionnels
# ---------------------------------------------------------------------------
if is_true "$WITH_MBPFAN"; then
    step "Contrôle ventilateur Mac mini (mbpfan)"
    product="$(dmidecode -s system-product-name 2>/dev/null || true)"
    if [[ "$product" == *"Macmini"* || "$product" == *"Mac mini"* ]]; then
        apt_install mbpfan
        systemctl enable --now mbpfan
        ok "mbpfan actif sur $product"
    else
        warn "Matériel détecté : '${product:-inconnu}'. mbpfan ignoré (non Apple)."
    fi
fi

if is_true "$WITH_BLUETOOTH"; then
    step "Bluetooth (clavier Apple)"
    apt_install bluez bluetooth
    systemctl enable --now bluetooth
    if [[ -f /etc/bluetooth/main.conf ]]; then
        sed -i 's/^#\?AutoEnable=.*/AutoEnable=true/' /etc/bluetooth/main.conf
    fi
    ok "Bluetooth activé"
fi

if is_true "$WITH_UNATTENDED_UPGRADES"; then
    step "Mises à jour de sécurité automatiques"
    apt_install unattended-upgrades
    cat > /etc/apt/apt.conf.d/20auto-upgrades <<'EOF'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
APT::Periodic::AutocleanInterval "7";
EOF
    cat > /etc/apt/apt.conf.d/51-hermes-unattended.conf <<'EOF'
// Hermes : appliquer les mises à jour de sécurité, ne jamais redémarrer seul.
Unattended-Upgrade::Automatic-Reboot "false";
Unattended-Upgrade::Remove-Unused-Kernel-Packages "false";
Unattended-Upgrade::Remove-Unused-Dependencies "false";
EOF
    systemctl enable --now unattended-upgrades >/dev/null 2>&1 || true
    ok "unattended-upgrades configuré (sans redémarrage automatique)"
fi

# ---------------------------------------------------------------------------
# 7. Réglages serveur
# ---------------------------------------------------------------------------
step "Réglages noyau (sysctl)"
cat > /etc/sysctl.d/99-hermes.conf <<'EOF'
# Hermes — réglages serveur
# Favorise le cache de pages plutôt que le swap (8 Go de RAM).
vm.swappiness = 10
vm.vfs_cache_pressure = 50
# Pas de routage IP : le serveur n'est pas une passerelle.
net.ipv4.ip_forward = 0
# Réduit le risque de saturation des files de connexions.
net.core.somaxconn = 1024
EOF
sysctl --system >/dev/null
ok "sysctl appliqué"

step "Limites journald"
mkdir -p /etc/systemd/journald.conf.d
cat > /etc/systemd/journald.conf.d/99-hermes.conf <<'EOF'
[Journal]
SystemMaxUse=500M
SystemMaxFileSize=50M
RuntimeMaxUse=100M
EOF
systemctl restart systemd-journald
ok "journald limité à 500 Mo"

# ---------------------------------------------------------------------------
# 8. Services inutiles en contexte serveur
# ---------------------------------------------------------------------------
step "Désactivation des services non nécessaires"
UNNEEDED=(ModemManager avahi-daemon cups cups-browsed whoopsie apport)
if ! is_true "$WITH_BLUETOOTH"; then
    UNNEEDED+=(bluetooth)
fi
for svc in "${UNNEEDED[@]}"; do
    if systemctl list-unit-files "${svc}.service" 2>/dev/null | grep -q "${svc}.service"; then
        systemctl disable --now "$svc" >/dev/null 2>&1 || true
        log "  désactivé : $svc"
    fi
done
ok "Services non nécessaires traités"

# ---------------------------------------------------------------------------
# 9. Inventaire et vérifications
# ---------------------------------------------------------------------------
step "Vérifications finales"
java -version 2>&1 | head -n1
osmium --version | head -n1
python3 --version
jq --version
log "Paquets installés manuellement : $(apt-mark showmanual | wc -l)"
apt-mark showmanual | sort > "$LOG_DIR/packages-manual.txt"

if [[ -n "${ADMIN_USER:-}" ]] && ! id "$ADMIN_USER" >/dev/null 2>&1; then
    warn "Le compte administrateur '$ADMIN_USER' n'existe pas encore."
fi

ok "Phase 1 terminée."
printf '\nProchaine étape : sudo %s/02_ssh_keyauth.sh\n' "$SCRIPT_DIR"
