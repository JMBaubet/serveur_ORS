#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# 03_network_tailscale.sh — Phase 3 : réseau filaire, Wi-Fi optionnel, Tailscale.
#
# Ce script :
#   - écrit /etc/netplan/99-hermes.yaml (Ethernet statique, Wi-Fi en secours) ;
#   - neutralise la configuration réseau de cloud-init pour éviter les doublons ;
#   - applique Netplan après confirmation (risque de coupure SSH) ;
#   - installe Tailscale et rejoint le tailnet ;
#   - enregistre l'IP Tailscale dans /etc/hermes/hermes.env.
#
# Usage :
#   sudo ./03_network_tailscale.sh
#   sudo ./03_network_tailscale.sh --no-apply     # écrit sans appliquer
#   sudo ./03_network_tailscale.sh --skip-tailscale
#
# Authentification sans navigateur (clé ponctuelle, non persistée) :
#   sudo TAILSCALE_AUTHKEY=tskey-auth-... ./03_network_tailscale.sh
# ---------------------------------------------------------------------------

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/common.sh
source "$SCRIPT_DIR/lib/common.sh"

DO_APPLY=1
DO_TAILSCALE=1
while [[ $# -gt 0 ]]; do
    case "$1" in
        --no-apply) DO_APPLY=0; shift ;;
        --skip-tailscale) DO_TAILSCALE=0; shift ;;
        -h|--help) awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; exit 0 ;;
        *) die "Option inconnue : $1" ;;
    esac
done

require_root
load_env
check_systemd
start_log "03_network_tailscale"
banner "Phase 3 — Réseau et Tailscale"

# ---------------------------------------------------------------------------
# 1. Interface filaire
# ---------------------------------------------------------------------------
step "Détection de l'interface filaire"
if [[ "$ETH_IFACE" == "auto" ]]; then
    ETH_IFACE="$(detect_iface "en o eth" || true)"
    [[ -n "$ETH_IFACE" ]] || die "Aucune interface filaire détectée."
    save_env_var "ETH_IFACE" "$ETH_IFACE"
    ok "Interface détectée : $ETH_IFACE"
fi
iface_exists "$ETH_IFACE" || die "Interface $ETH_IFACE introuvable (ip -br link show)."
ok "Interface filaire : $ETH_IFACE ($(iface_mac "$ETH_IFACE"))"

# ---------------------------------------------------------------------------
# 2. Wi-Fi optionnel
# ---------------------------------------------------------------------------
WIFI_BLOCK=""
if is_true "$WITH_WIFI"; then
    step "Wi-Fi de secours"
    [[ -n "${WIFI_SSID:-}" && -n "${WIFI_PASS:-}" ]] \
        || die "WITH_WIFI=1 mais WIFI_SSID ou WIFI_PASS est vide dans $HERMES_ENV."

    # Netplan a besoin de wpa_supplicant pour les blocs wifis.
    apt_install wpasupplicant
    rfkill unblock wifi 2>/dev/null || true

    # -----------------------------------------------------------------------
    # 2.1. Installer le pilote AVANT de chercher l'interface.
    # Sur une installation fraîche, la carte Broadcom BCM4331 est visible
    # dans lspci mais aucune interface wl* n'existe tant que le module wl
    # n'est pas compilé/chargé. Chercher wl* d'abord ferait échouer à tort.
    # -----------------------------------------------------------------------
    WIFI_PCI="$(lspci -nn 2>/dev/null | grep -i -E 'network|wireless' || true)"
    if grep -qi '14e4' <<<"$WIFI_PCI"; then
        log "Carte Broadcom détectée : $WIFI_PCI"
        if [[ "$(mokutil --sb-state 2>/dev/null || true)" == *"enabled"* ]]; then
            warn "Secure Boot est actif : le module wl non signé ne se chargera pas."
            warn "Désactiver Secure Boot dans le firmware, ou signer le module."
        fi
        apt_install "linux-headers-$(uname -r)" broadcom-sta-dkms dkms
        cat > /etc/modprobe.d/broadcom-wl.conf <<'EOF'
blacklist b43
blacklist b43legacy
blacklist ssb
blacklist bcma
blacklist brcmfmac
blacklist brcmsmac
EOF
        update-initramfs -u >/dev/null
        for mod in b43 b43legacy ssb bcma brcmfmac brcmsmac; do
            modprobe -r "$mod" >/dev/null 2>&1 || true
        done
        if modprobe wl; then
            ok "Module wl chargé"
        else
            warn "Module wl non chargé : un redémarrage peut être nécessaire."
        fi
    else
        log "Carte Wi-Fi non Broadcom : pilote intégré au noyau."
    fi

    # -----------------------------------------------------------------------
    # 2.2. Détecter wl* APRÈS le chargement du pilote, avec une attente
    # de quelques secondes (l'interface peut apparaître en différé).
    # -----------------------------------------------------------------------
    if [[ "$WIFI_IFACE" == "auto" ]]; then
        WIFI_IFACE="$(detect_iface "wl" || true)"
    fi
    if [[ -z "$WIFI_IFACE" ]]; then
        for _ in $(seq 1 10); do
            sleep 1
            WIFI_IFACE="$(detect_iface "wl" || true)"
            [[ -n "$WIFI_IFACE" ]] && break
        done
    fi

    if [[ -z "$WIFI_IFACE" ]] || ! iface_exists "$WIFI_IFACE"; then
        if is_true "${WIFI_OPTIONAL:-0}"; then
            warn "Aucune interface Wi-Fi wl* détectée : Wi-Fi ignoré, poursuite en filaire."
            WITH_WIFI="0"
        else
            die "Aucune interface Wi-Fi wl* détectée après installation du pilote.
Diagnostic :
  lspci -nn | grep -i -E 'network|wireless'
  dmesg | grep -i -E 'wl|brcm' | tail -30
  mokutil --sb-state
  dkms status
Solutions :
  - désactiver Secure Boot dans le firmware ;
  - redémarrer puis relancer ce script ;
  - ou poursuivre sans Wi-Fi : mettre WITH_WIFI=\"0\" dans $HERMES_ENV,
    puis relancer 03_network_tailscale.sh."
        fi
    else
        save_env_var "WIFI_IFACE" "$WIFI_IFACE"
        ok "Interface Wi-Fi : $WIFI_IFACE ($(iface_mac "$WIFI_IFACE"))"

        WIFI_BLOCK=$(cat <<EOF
  wifis:
    ${WIFI_IFACE}:
      dhcp4: false
      dhcp6: false
      addresses:
        - "${WIFI_CIDR}"
      routes:
        - to: default
          via: "${GATEWAY}"
          metric: 600
      nameservers:
        addresses: ["${DNS1}", "${DNS2}"]
      access-points:
        "${WIFI_SSID}":
          password: "${WIFI_PASS}"
EOF
)
    fi
fi

# ---------------------------------------------------------------------------
# 3. Netplan
# ---------------------------------------------------------------------------
step "Écriture de la configuration Netplan"
NETPLAN_FILE=/etc/netplan/99-hermes.yaml
backup_file "$NETPLAN_FILE"

# Neutraliser TOUS les autres fichiers Netplan : sur une machine venant
# d'un autre contexte (NetworkManager, cloud-init), un fichier oublié peut
# conserver une route par défaut sur le Wi-Fi. Tailscale utilise la route
# système pour joindre ses pairs ; l'Ethernet doit rester la route principale.
shopt -s nullglob
for f in /etc/netplan/*.yaml; do
    [[ "$f" == "$NETPLAN_FILE" ]] && continue
    backup_file "$f"
    mv "$f" "$f.disabled"
    ok "Netplan neutralisé : $f"
done
shopt -u nullglob
mkdir -p /etc/cloud/cloud.cfg.d
cat > /etc/cloud/cloud.cfg.d/99-disable-network-config.cfg <<'EOF'
# Hermes : le réseau est géré par Netplan (99-hermes.yaml), pas par cloud-init.
network: {config: disabled}
EOF

cat > "$NETPLAN_FILE" <<EOF
# Généré par 03_network_tailscale.sh — ne pas éditer à la main.
network:
  version: 2
  renderer: networkd
  ethernets:
    ${ETH_IFACE}:
      dhcp4: false
      dhcp6: false
      addresses:
        - "${ETH_CIDR}"
      routes:
        - to: default
          via: "${GATEWAY}"
          metric: 100
      nameservers:
        addresses: ["${DNS1}", "${DNS2}"]
        search: []
${WIFI_BLOCK}
EOF
chmod 600 "$NETPLAN_FILE"
chown root:root "$NETPLAN_FILE"
ok "Fichier écrit : $NETPLAN_FILE (mode 600)"

netplan generate
ok "netplan generate : syntaxe valide"

if [[ "$DO_APPLY" -eq 1 ]]; then
    warn "L'application de Netplan peut interrompre la session SSH si l'adresse change."
    if confirm "Appliquer maintenant la configuration réseau ?"; then
        netplan apply
        sleep 2
        ok "Netplan appliqué"
    else
        warn "Application différée : lancer 'sudo netplan apply' manuellement."
    fi
else
    warn "--no-apply : configuration écrite mais non appliquée."
fi

step "Vérification réseau"
ip -br addr show "$ETH_IFACE" || true
ip route show default || true

if ip -br link show "$ETH_IFACE" 2>/dev/null | grep -q "UP"; then
    ok "Ethernet $ETH_IFACE UP"
else
    warn "Ethernet $ETH_IFACE DOWN : vérifier le câble et le firmware."
fi

DEFAULT_IFACE="$(ip route show default 2>/dev/null | awk '/default/{print $5; exit}')"
if [[ -z "$DEFAULT_IFACE" ]]; then
    warn "Aucune route par défaut."
elif [[ "$DEFAULT_IFACE" == "$ETH_IFACE" ]]; then
    ok "Route par défaut via $ETH_IFACE (attendu)"
else
    warn "Route par défaut via $DEFAULT_IFACE, pas $ETH_IFACE."
    warn "Tailscale utilisera la route par défaut via $DEFAULT_IFACE. Pour forcer Ethernet :"
    warn "  - vérifier le câble et Netplan ;"
    warn "  - désactiver le Wi-Fi ou mettre WITH_WIFI=\"0\" ;"
    warn "  - ou définir STRICT_ETHERNET=1 pour rendre ce cas bloquant."
    if is_true "${STRICT_ETHERNET:-0}"; then
        die "STRICT_ETHERNET=1 et route par défaut via $DEFAULT_IFACE."
    fi
fi

if ping -c 2 -W 2 "$GATEWAY" >/dev/null 2>&1; then
    ok "Passerelle $GATEWAY joignable"
else
    warn "Passerelle $GATEWAY injoignable"
fi
if getent hosts download.geofabrik.de >/dev/null 2>&1; then
    ok "Résolution DNS OK"
else
    warn "Résolution DNS en échec"
fi

# ---------------------------------------------------------------------------
# 4. Tailscale
# ---------------------------------------------------------------------------
if [[ "$DO_TAILSCALE" -eq 1 ]]; then
    step "Installation de Tailscale"
    if ! command -v tailscale >/dev/null 2>&1; then
        # Le script officiel est téléchargé puis exécuté ; on évite le pipe direct.
        curl -fsSL https://tailscale.com/install.sh -o /tmp/install-tailscale.sh
        log "Script d'installation Tailscale téléchargé : /tmp/install-tailscale.sh"
        log "(sha256 : $(sha256sum /tmp/install-tailscale.sh | awk '{print $1}'))"
        bash /tmp/install-tailscale.sh
    else
        ok "Tailscale déjà installé : $(tailscale version | head -n1)"
    fi
    modprobe tun
    printf 'tun\n' > /etc/modules-load.d/hermes-tun.conf
    chmod 644 /etc/modules-load.d/hermes-tun.conf
    systemctl enable --now tailscaled.service
    systemctl is-active --quiet tailscaled.service \
        || die "tailscaled.service ne démarre pas."
    ok "Service tailscaled actif"

    step "Connexion au tailnet"
    BACKEND_STATE="$(tailscale status --json 2>/dev/null | jq -r '.BackendState // empty' || true)"
    if [[ "$BACKEND_STATE" != "Running" ]]; then
        if [[ -n "${TAILSCALE_AUTHKEY:-}" ]]; then
            tailscale up \
                --auth-key="$TAILSCALE_AUTHKEY" \
                --hostname="$TAILSCALE_HOSTNAME" \
                --accept-dns=false \
                --timeout=2m
        else
            warn "Aucune clé ponctuelle fournie. Tailscale va afficher une URL de connexion."
            warn "Générer une clé auth key ponctuelle est recommandé pour un serveur."
            confirm "Ouvrir maintenant le parcours d'authentification Tailscale ?" \
                || die "Connexion Tailscale annulée."
            tailscale up --hostname="$TAILSCALE_HOSTNAME" --accept-dns=false --timeout=2m
        fi
    else
        ok "Nœud déjà connecté au tailnet"
        tailscale set --hostname="$TAILSCALE_HOSTNAME"
    fi

    step "Attente de l'adresse Tailscale (120 s max)"
    TAILSCALE_ADDR=""
    for _ in $(seq 1 120); do
        TAILSCALE_ADDR="$(tailscale ip -4 2>/dev/null | head -n1 || true)"
        if [[ -n "$TAILSCALE_ADDR" ]] \
           && ip -br addr show tailscale0 2>/dev/null | grep -q "$TAILSCALE_ADDR"; then
            break
        fi
        TAILSCALE_ADDR=""
        sleep 1
    done
    [[ -n "$TAILSCALE_ADDR" ]] \
        || die "Aucune adresse Tailscale obtenue. Vérifier : sudo tailscale status"

    if [[ -n "${TAILSCALE_EXPECTED_IP:-}" \
          && "$TAILSCALE_ADDR" != "$TAILSCALE_EXPECTED_IP" ]]; then
        die "Adresse Tailscale inattendue : $TAILSCALE_ADDR (attendu $TAILSCALE_EXPECTED_IP).
Supprimer ou renommer l'ancien nœud « $TAILSCALE_HOSTNAME » dans la console
Tailscale, puis relancer ce script. Pour accepter volontairement une autre
adresse, vider TAILSCALE_EXPECTED_IP dans $HERMES_ENV."
    fi
    TAILSCALE_IP="$TAILSCALE_ADDR"
    save_env_var "TAILSCALE_IP" "$TAILSCALE_IP"
    ok "IP Tailscale : $TAILSCALE_IP"
    tailscale status | sed 's/^/  /'
    ip -br addr show tailscale0 | sed 's/^/  /'

    # Installé pour ExecStartPre de hermes-api.service : gère un tailscaled
    # qui vient de démarrer après une coupure, avant le bind de l'API.
    cat > /usr/local/sbin/hermes-tailscale-ready <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
for _ in $(seq 1 120); do
    if systemctl is-active --quiet tailscaled.service; then
        ip_addr="$(tailscale ip -4 2>/dev/null | head -n1 || true)"
        if [[ -n "$ip_addr" ]] \
           && ip -br addr show tailscale0 2>/dev/null | grep -q "$ip_addr"; then
            exit 0
        fi
    fi
    sleep 1
done
echo "Tailscale n'est pas prêt après 120 s." >&2
exit 1
EOF
    chmod 755 /usr/local/sbin/hermes-tailscale-ready
    chown root:root /usr/local/sbin/hermes-tailscale-ready
    ok "Attente de démarrage installée : /usr/local/sbin/hermes-tailscale-ready"
else
    warn "--skip-tailscale : étape Tailscale ignorée."
fi

# ---------------------------------------------------------------------------
# 5. Synthèse
# ---------------------------------------------------------------------------
step "Synthèse"
echo "  ETH_IFACE      : $ETH_IFACE ($(iface_mac "$ETH_IFACE"))"
echo "  ETH_CIDR       : $ETH_CIDR"
echo "  Passerelle     : $GATEWAY"
[[ -n "${WIFI_IFACE:-}" ]] && echo "  WIFI_IFACE     : $WIFI_IFACE"
echo "  Route défaut   : ${DEFAULT_IFACE:-aucune}"
echo "  TAILSCALE_IP   : ${TAILSCALE_IP:-<non attribuée>}"
ok "Phase 3 terminée."
printf '\nProchaine étape : sudo %s/04_users_permissions.sh\n' "$SCRIPT_DIR"
