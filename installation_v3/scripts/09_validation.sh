#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# 09_validation.sh — Phase 9 : validation finale du serveur.
#
# Contrôle l'ensemble des invariants : système, réseau, permissions, services,
# API (niveaux user et admin), ORS, dataset, artefacts aux, veille et WoL.
#
# Produit un rapport dans /var/log/hermes/ et retourne un code non nul si un
# contrôle critique échoue.
#
# Usage :
#   sudo ./09_validation.sh
#   sudo ./09_validation.sh --dataset Monaco
#   sudo ./09_validation.sh --report /tmp/validation.txt
# ---------------------------------------------------------------------------

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/common.sh
source "$SCRIPT_DIR/lib/common.sh"

DATASET="Monaco"
REPORT=""
while [[ $# -gt 0 ]]; do
    case "$1" in
        --dataset) DATASET="$2"; shift 2 ;;
        --report) REPORT="$2"; shift 2 ;;
        -h|--help) awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; exit 0 ;;
        *) die "Option inconnue : $1" ;;
    esac
done

require_root
load_env
require_paths /etc/hermes/hermes.conf
mkdir -p "$LOG_DIR"
REPORT="${REPORT:-$LOG_DIR/validation-$(date +%Y%m%d-%H%M%S).txt}"
exec > >(tee "$REPORT") 2>&1

BIND_HOST="${TAILSCALE_IP:-127.0.0.1}"
API="http://${BIND_HOST}:${API_PORT}"
CONF=/etc/hermes/hermes.conf
TOKEN="$(grep -E '^ADMIN_TOKEN=' "$CONF" 2>/dev/null | cut -d= -f2- || true)"

FAIL=0
WARN=0
PASS=0

okc()  { PASS=$((PASS + 1)); printf '%s[ OK ]%s %s\n' "$C_GREEN" "$C_RESET" "$*"; }
warnc(){ WARN=$((WARN + 1)); printf '%s[WARN]%s %s\n' "$C_YELLOW" "$C_RESET" "$*"; }
failc(){ FAIL=$((FAIL + 1)); printf '%s[FAIL]%s %s\n' "$C_RED" "$C_RESET" "$*"; }

sec() { printf '\n═══ %s ═══\n' "$*"; }

banner "Phase 9 — Validation finale"
log "Rapport : $REPORT"
log "Hôte API : $BIND_HOST:$API_PORT"
log "Dataset  : $DATASET"

# ---------------------------------------------------------------------------
# 1. Système
# ---------------------------------------------------------------------------
sec "Système"
if [[ "$(hostname)" == "$HOSTNAME" ]]; then okc "hostname = $HOSTNAME"; else failc "hostname = $(hostname) (attendu $HOSTNAME)"; fi
if [[ -r /etc/os-release ]]; then
    # shellcheck disable=SC1091
    source /etc/os-release
    if [[ "$VERSION_ID" == "24.04" ]]; then okc "Ubuntu $VERSION_ID"; else failc "Ubuntu $VERSION_ID (attendu 24.04)"; fi
fi
okc "noyau $(uname -r)"
RAM_MB=$(awk '/MemTotal/{printf "%d", $2/1024}' /proc/meminfo)
if (( RAM_MB >= 3500 )); then okc "RAM ${RAM_MB} Mo"; else failc "RAM ${RAM_MB} Mo"; fi
SWAP=$(free -h | awk '/^Swap:/{print $2}')
if [[ "$SWAP" != "0B" ]]; then okc "swap $SWAP"; else warnc "swap absent"; fi
if command -v pvs >/dev/null 2>&1; then
    if pvs 2>/dev/null | grep -q "PV"; then warnc "LVM détecté"; else okc "pas de LVM"; fi
fi
if timedatectl show -p NTP --value | grep -qx yes; then okc "NTP actif"; else warnc "NTP inactif"; fi

# ---------------------------------------------------------------------------
# 2. Comptes, groupes, permissions
# ---------------------------------------------------------------------------
sec "Comptes et permissions"
for u in ors hermes-api; do
    if getent passwd "$u" >/dev/null; then okc "utilisateur $u : $(getent passwd "$u" | cut -d: -f3-7)"; else failc "utilisateur $u absent"; fi
done
if getent group hermes-datasets | grep -q 'ors' && getent group hermes-datasets | grep -q 'hermes-api'; then
    okc "groupe hermes-datasets : $(getent group hermes-datasets)"
else
    failc "hermes-datasets ne contient pas ors et hermes-api"
fi
for d in datasets pbf polygons logs; do
    if [[ -d "/srv/hermes/$d" ]]; then okc "/srv/hermes/$d présent ($(stat -c '%U:%G %a' "/srv/hermes/$d"))"; else failc "/srv/hermes/$d absent"; fi
done
if sudo -u hermes-api test -w /srv/hermes/datasets && sudo -u hermes-api test -w /srv/hermes/pbf; then
    okc "hermes-api peut écrire dans les données"
else
    failc "hermes-api n'a pas les droits d'écriture (rejouer 04)"
fi
if sudo -u ors test -r /srv/hermes/ors.jar 2>/dev/null; then okc "ors peut lire ors.jar"; else failc "ors ne peut pas lire /srv/hermes/ors.jar"; fi
if [[ -f /etc/sudoers.d/hermes-api ]] && visudo -cf /etc/sudoers.d/hermes-api >/dev/null 2>&1; then
    okc "sudoers hermes-api valide"
else
    failc "sudoers hermes-api absent ou invalide"
fi

# ---------------------------------------------------------------------------
# 3. SSH
# ---------------------------------------------------------------------------
sec "SSH"
if systemctl is-active --quiet ssh; then okc "ssh actif"; else failc "ssh inactif"; fi
SSHD_T="$(sshd -T 2>/dev/null || true)"
if grep -qi '^passwordauthentication no' <<<"$SSHD_T"; then okc "authentification par mot de passe désactivée"; else failc "PasswordAuthentication n'est pas 'no'"; fi
if grep -qi '^permitrootlogin no' <<<"$SSHD_T"; then okc "PermitRootLogin no"; else failc "PermitRootLogin n'est pas 'no'"; fi
if grep -qi '^pubkeyauthentication yes' <<<"$SSHD_T"; then okc "PubkeyAuthentication yes"; else failc "PubkeyAuthentication n'est pas 'yes'"; fi
if ss -tln 2>/dev/null | awk '{print $4}' | grep -qE '[:.]22$'; then okc "port 22 en écoute"; else failc "port 22 non en écoute"; fi

# ---------------------------------------------------------------------------
# 4. Réseau et Tailscale
# ---------------------------------------------------------------------------
sec "Réseau et Tailscale"
ip -br addr show | sed 's/^/  /'
if ip route show default | grep -q default; then okc "route par défaut présente"; else failc "aucune route par défaut"; fi
if ping -c 2 -W 2 "$GATEWAY" >/dev/null 2>&1; then okc "passerelle $GATEWAY joignable"; else failc "passerelle $GATEWAY injoignable"; fi
if getent hosts download.geofabrik.de >/dev/null 2>&1; then okc "DNS OK"; else warnc "DNS en échec"; fi
if systemctl is-enabled --quiet tailscaled.service; then
    okc "tailscaled.service activé"
else
    failc "tailscaled.service non activé"
fi
if systemctl is-active --quiet tailscaled.service; then
    okc "tailscaled.service actif"
else
    failc "tailscaled.service inactif"
fi
TS_STATE="$(tailscale status --json 2>/dev/null | jq -r '.BackendState // empty' 2>/dev/null || true)"
if [[ "$TS_STATE" == "Running" ]]; then
    okc "tailnet connecté"
else
    failc "tailnet non connecté (BackendState=${TS_STATE:-inconnu})"
fi
if [[ -n "${TAILSCALE_IP:-}" ]]; then
    if ip -br addr show tailscale0 2>/dev/null | grep -q "$TAILSCALE_IP"; then
        okc "IP Tailscale $TAILSCALE_IP présente"
    else
        failc "IP Tailscale $TAILSCALE_IP absente"
    fi
    if [[ -n "${TAILSCALE_EXPECTED_IP:-}" \
          && "$TAILSCALE_IP" != "$TAILSCALE_EXPECTED_IP" ]]; then
        failc "IP Tailscale $TAILSCALE_IP différente de l'adresse attendue $TAILSCALE_EXPECTED_IP"
    fi
else
    failc "TAILSCALE_IP non renseignée"
fi

# ---------------------------------------------------------------------------
# 5. Services
# ---------------------------------------------------------------------------
sec "Services systemd"
for svc in hermes-api.service hermes-idle.timer wol.service hermes-power-on.service; do
    if systemctl is-active --quiet "$svc"; then okc "$svc actif"; else failc "$svc inactif"; fi
done
if systemctl list-unit-files 'ors@.service' --no-legend 2>/dev/null | grep -q 'ors@.service'; then
    okc "template ors@.service présent"
else
    failc "template ors@.service absent (phase 5)"
fi
if systemctl is-active --quiet "ors@${DATASET}.service"; then
    okc "ors@${DATASET}.service actif"
elif systemctl is-failed --quiet "ors@${DATASET}.service"; then
    failc "ors@${DATASET}.service en échec"
else
    warnc "ors@${DATASET}.service non démarré"
fi

# ---------------------------------------------------------------------------
# 6. API — deux niveaux
# ---------------------------------------------------------------------------
sec "API hermes"
if wait_http "$API/api/v1/ping" 10 1; then
    okc "ping : $(curl -fsS "$API/api/v1/ping")"
else
    failc "API injoignable sur $API"
fi
code="$(http_code "$API/admin/")"
[[ "$code" == "200" ]] && okc "IHM /admin/ → 200" || failc "IHM /admin/ → $code"
code="$(http_code "$API/api/v1/datasets")"
[[ "$code" == "200" ]] && okc "user /api/v1/datasets → 200" || failc "user /api/v1/datasets → $code"
code="$(http_code "$API/api/v1/geofabrik/regions")"
[[ "$code" == "401" ]] && okc "admin sans token → 401" || failc "admin sans token → $code (attendu 401)"
if [[ -n "$TOKEN" ]]; then
    code="$(curl -sS -o /dev/null -w '%{http_code}' --max-time 20 -H "X-Admin-Token: $TOKEN" "$API/api/v1/geofabrik/regions" || true)"
    [[ "$code" == "200" ]] && okc "admin avec token → 200" || warnc "admin avec token → $code (503 si Geofabrik injoignable)"
else
    failc "ADMIN_TOKEN absent de $CONF"
fi
if ss -tln 2>/dev/null | awk '{print $4}' | grep -qE "[:.]${API_PORT}$"; then
    okc "port ${API_PORT} en écoute"
else
    failc "port ${API_PORT} non en écoute"
fi
# Vérifier que l'API n'écoute pas sur 0.0.0.0.
if ss -tln 2>/dev/null | awk '{print $4}' | grep -qE "^(\*|0\.0\.0\.0):${API_PORT}$"; then
    failc "l'API écoute sur 0.0.0.0:${API_PORT} (doit être $BIND_HOST)"
else
    okc "l'API n'écoute pas sur 0.0.0.0"
fi

# ---------------------------------------------------------------------------
# 7. ORS et dataset
# ---------------------------------------------------------------------------
sec "ORS et dataset ${DATASET}"
if curl -fsS --max-time 5 http://127.0.0.1:8002/ors/v2/health >/tmp/ors-health.json 2>/dev/null; then
    okc "ORS health : $(cat /tmp/ors-health.json)"
else
    warnc "ORS health indisponible (instance arrêtée ?)"
fi
if ss -tln 2>/dev/null | awk '{print $4}' | grep -qE '^(\*|0\.0\.0\.0):8002$'; then
    warnc "ORS écoute sur 0.0.0.0:8002 (préférer 127.0.0.1)"
elif ss -tln 2>/dev/null | awk '{print $4}' | grep -qE '^127\.0\.0\.1:8002$'; then
    okc "ORS écoute uniquement sur 127.0.0.1:8002"
fi
if [[ -f "/srv/hermes/datasets/${DATASET}/manifest.json" ]]; then
    okc "manifest ${DATASET} : $(jq -r '.status' "/srv/hermes/datasets/${DATASET}/manifest.json" 2>/dev/null || echo lisible)"
else
    failc "dataset ${DATASET} absent"
fi
if [[ -f "/srv/hermes/datasets/${DATASET}/ors-config.yml" ]]; then okc "ors-config.yml présent"; else failc "ors-config.yml absent"; fi
if [[ -d "/srv/hermes/datasets/${DATASET}/graphs" ]]; then okc "graphs/ présent ($(du -sh "/srv/hermes/datasets/${DATASET}/graphs" 2>/dev/null | cut -f1))"; else failc "graphs/ absent"; fi
if [[ -d "/srv/hermes/datasets/${DATASET}/mm" ]]; then okc "mm/ présent ($(du -sh "/srv/hermes/datasets/${DATASET}/mm" 2>/dev/null | cut -f1))"; else warnc "mm/ absent (aux non générés)"; fi

# ---------------------------------------------------------------------------
# 8. Tests fonctionnels
# ---------------------------------------------------------------------------
sec "Tests fonctionnels"
if [[ -f "/srv/hermes/datasets/${DATASET}/communes.geojson" ]]; then
    code="$(curl -sS --max-time 60 -o /tmp/communes.json -w '%{http_code}' \
        -X POST "$API/api/v1/communes/detect" -H 'Content-Type: application/json' \
        -d "{\"traceId\":\"validation\",\"datasetId\":\"${DATASET}\",\"points\":[[7.4200,43.7300],[7.4250,43.7350]]}" || true)"
    if [[ "$code" == "200" ]]; then okc "communes/detect → 200 ($(jq '.passages|length' /tmp/communes.json 2>/dev/null) passages)"; else failc "communes/detect → $code"; fi
else
    warnc "communes.geojson absent : test ignoré"
fi
if [[ -d "/srv/hermes/datasets/${DATASET}/mm" ]]; then
    code="$(curl -sS --max-time 120 -o /tmp/tunnels.json -w '%{http_code}' \
        -X POST "$API/api/v1/tunnels/detect" -H 'Content-Type: application/json' \
        -d "{\"traceId\":\"validation\",\"datasetId\":\"${DATASET}\",\"points\":[[7.4201,43.7382],[7.4215,43.7390],[7.4230,43.7399]]}" || true)"
    if [[ "$code" == "200" ]]; then okc "tunnels/detect → 200 ($(jq '.tunnels|length' /tmp/tunnels.json 2>/dev/null) tunnels)"; else failc "tunnels/detect → $code"; fi
else
    warnc "mm/ absent : test tunnels ignoré"
fi

# ---------------------------------------------------------------------------
# 9. Veille, WoL et reprise électrique
# ---------------------------------------------------------------------------
sec "Veille, WoL et reprise électrique"
if systemctl is-active --quiet hermes-idle.timer; then okc "hermes-idle.timer actif"; else failc "hermes-idle.timer inactif"; fi
if [[ -x /opt/hermes-api/scripts/hermes-idle-check.sh ]]; then
    if /opt/hermes-api/scripts/hermes-idle-check.sh --dry-run >/tmp/idle-dry.txt 2>&1; then
        okc "idle dry-run : $(head -n1 /tmp/idle-dry.txt)"
    else
        failc "idle dry-run en erreur"
    fi
else
    failc "hermes-idle-check.sh absent"
fi
WOL="$(ethtool "$ETH_IFACE" 2>/dev/null | awk -F': ' '/Wake-on:/{print $2}' | head -n1)"
if [[ "$WOL" == "g" ]]; then okc "Wake-on-LAN actif sur $ETH_IFACE"; else warnc "Wake-on-LAN : ${WOL:-inconnu}"; fi
for w in shutdown poweroff halt; do
    if [[ -x "/usr/local/sbin/$w" ]] && grep -q 'systemctl suspend' "/usr/local/sbin/$w"; then
        okc "wrapper $w présent"
    else
        failc "wrapper $w absent ou incorrect"
    fi
done
if grep -q '^Defaults secure_path=.*/usr/local/sbin' /etc/sudoers.d/00-hermes-secure-path 2>/dev/null; then
    okc "secure_path contient /usr/local/sbin"
else
    warnc "secure_path non vérifié"
fi
PRODUCT="$(dmidecode -s system-product-name 2>/dev/null || true)"
if [[ "$PRODUCT" == "Macmini6,1" || "$PRODUCT" == "Macmini6,2" ]]; then
    okc "matériel de production pris en charge : $PRODUCT"
else
    failc "matériel inattendu : ${PRODUCT:-inconnu} (Macmini6,1 ou Macmini6,2 attendu)"
fi
if command -v setpci >/dev/null 2>&1; then
    POWER_REG="$(setpci -s 00:1f.0 0xa4.b 2>/dev/null || true)"
    if [[ "$POWER_REG" == "08" || "$POWER_REG" == "8" ]]; then
        okc "démarrage après retour secteur activé (registre $POWER_REG)"
    else
        failc "registre de démarrage après coupure : ${POWER_REG:-illisible} (attendu 08)"
    fi
else
    failc "setpci absent"
fi
if systemctl is-enabled --quiet hermes-power-on.service; then
    okc "hermes-power-on.service activé"
else
    failc "hermes-power-on.service non activé"
fi
if grep -qw 'fsck.repair=yes' /proc/cmdline; then
    okc "fsck.repair=yes actif dans le noyau"
elif grep -q 'fsck.repair=yes' /etc/default/grub 2>/dev/null; then
    warnc "fsck.repair=yes configuré mais nécessite un redémarrage"
else
    failc "fsck.repair=yes absent de GRUB"
fi

# ---------------------------------------------------------------------------
# 10. Journal
# ---------------------------------------------------------------------------
sec "Journal récent"
ERRS="$(journalctl -u hermes-api --since '15 min ago' --no-pager 2>/dev/null | grep -iE 'traceback|permission denied|error' | tail -n 10 || true)"
if [[ -z "$ERRS" ]]; then
    okc "aucune erreur récente dans hermes-api"
else
    warnc "erreurs récentes dans hermes-api :"
    sed 's/^/  /' <<<"$ERRS"
fi

# ---------------------------------------------------------------------------
# Synthèse
# ---------------------------------------------------------------------------
sec "Synthèse"
echo "  Réussis        : $PASS"
echo "  Avertissements : $WARN"
echo "  Échecs         : $FAIL"
echo "  Rapport        : $REPORT"
if (( FAIL > 0 )); then
    err "Validation en échec : $FAIL contrôle(s) critique(s)."
    exit 1
fi
ok "Validation réussie."
