#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# 02b_power_recovery.sh — Phase 2.5 : reprise après coupure secteur.
#
# Ce script :
#   - active le démarrage du Mac mini au retour du courant via le registre LPC ;
#   - installe hermes-power-on.service pour réappliquer le réglage au boot ;
#   - ajoute fsck.repair=yes à la ligne noyau GRUB et reconstruit grub.cfg.
#
# Matériel pris en charge : Macmini6,1 et Macmini6,2 (Mac mini mi-2012),
# LPC 00:1f.0, registre 0xa4.b à 09 avant activation et 08 après activation.
#
# fsck.repair=yes répond oui lorsqu'un contrôle fsck est déclenché. Le script
# ne force PAS de contrôle complet à chaque démarrage.
#
# Usage :
#   sudo ./02b_power_recovery.sh
#   sudo ./02b_power_recovery.sh --dry-run
#   sudo ./02b_power_recovery.sh --skip-poweron
#   sudo ./02b_power_recovery.sh --skip-fsck
# ---------------------------------------------------------------------------

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/common.sh
source "$SCRIPT_DIR/lib/common.sh"

DRY_RUN=0
DO_POWERON=1
DO_FSCK=1
while [[ $# -gt 0 ]]; do
    case "$1" in
        --dry-run) DRY_RUN=1; shift ;;
        --skip-poweron) DO_POWERON=0; shift ;;
        --skip-fsck) DO_FSCK=0; shift ;;
        -h|--help) awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; exit 0 ;;
        *) die "Option inconnue : $1" ;;
    esac
done

require_root
load_env
check_systemd

POWER_UNIT=/etc/systemd/system/hermes-power-on.service
GRUB_FILE=/etc/default/grub
LPC_BDF=00:1f.0
LPC_REGISTER=0xa4.b
POWER_ON_VALUE=08

if [[ "$DRY_RUN" -eq 0 ]]; then
    start_log "02b_power_recovery"
fi
banner "Phase 2.5 — Reprise après coupure secteur"
[[ "$DRY_RUN" -eq 1 ]] && warn "Mode --dry-run : aucune modification ne sera effectuée."

# ---------------------------------------------------------------------------
# 1. Démarrage automatique après retour du courant
# ---------------------------------------------------------------------------
if [[ "$DO_POWERON" -eq 1 ]]; then
    step "Contrôle du matériel Mac mini"
    require_cmd dmidecode
    require_cmd lspci
    require_cmd setpci
    require_cmd systemctl

    PRODUCT="$(dmidecode -s system-product-name 2>/dev/null || true)"
    if [[ "$PRODUCT" != "Macmini6,1" && "$PRODUCT" != "Macmini6,2" ]]; then
        die "Matériel non pris en charge : '${PRODUCT:-inconnu}' (Macmini6,1 ou Macmini6,2 attendu).
Ce réglage PCI est spécifique au Mac mini mi-2012. Utiliser --skip-poweron
uniquement pour configurer fsck sur une autre machine."
    fi
    ok "Matériel : $PRODUCT"

    LPC_LINE="$(lspci -s "$LPC_BDF" 2>/dev/null || true)"
    [[ -n "$LPC_LINE" ]] || die "Contrôleur LPC $LPC_BDF introuvable."
    ok "Contrôleur LPC : $LPC_LINE"

    CURRENT_VALUE="$(setpci -s "$LPC_BDF" "$LPC_REGISTER" 2>/dev/null | tr '[:upper:]' '[:lower:]')"
    CURRENT_VALUE="${CURRENT_VALUE#0x}"
    printf -v CURRENT_HEX '%02s' "$CURRENT_VALUE"
    CURRENT_HEX="${CURRENT_HEX// /0}"
    echo "  Valeur actuelle de $LPC_BDF:$LPC_REGISTER : $CURRENT_HEX"

    case "$CURRENT_HEX" in
        09)
            if [[ "$DRY_RUN" -eq 1 ]]; then
                log "Dry-run : la valeur serait passée de 09 à $POWER_ON_VALUE."
            else
                setpci -s "$LPC_BDF" "$LPC_REGISTER=$POWER_ON_VALUE"
                ok "Démarrage automatique activé (09 → $POWER_ON_VALUE)"
            fi
            ;;
        08)
            ok "Démarrage automatique déjà activé (registre 08)"
            ;;
        *)
            die "Valeur PCI inattendue : ${CURRENT_HEX:-illisible} (09 ou 08 attendu).
Aucun registre n'a été modifié. Contrôler le modèle et la pile CMOS."
            ;;
    esac

    step "Service persistant hermes-power-on"
    if [[ "$DRY_RUN" -eq 1 ]]; then
        log "Dry-run : création de $POWER_UNIT et activation différées."
    else
        backup_file "$POWER_UNIT"
        cat > "$POWER_UNIT" <<'EOF'
[Unit]
Description=Activer le démarrage après retour du courant (Mac mini mi-2012)
After=local-fs.target

[Service]
Type=oneshot
ExecStart=/usr/bin/setpci -s 00:1f.0 0xa4.b=08
RemainAfterExit=yes

[Install]
WantedBy=multi-user.target
EOF
        chown root:root "$POWER_UNIT"
        chmod 644 "$POWER_UNIT"
        systemctl daemon-reload
        systemctl enable --now "$POWER_UNIT"
        ACTIVE_VALUE="$(setpci -s "$LPC_BDF" "$LPC_REGISTER" 2>/dev/null | tr '[:upper:]' '[:lower:]')"
        ACTIVE_VALUE="${ACTIVE_VALUE#0x}"
        [[ "$ACTIVE_VALUE" == "8" || "$ACTIVE_VALUE" == "08" ]] \
            || die "Le registre n'a pas la valeur 08 après application."
        ok "Service activé et registre vérifié"
    fi
else
    warn "--skip-poweron : démarrage après retour secteur ignoré."
fi

# ---------------------------------------------------------------------------
# 2. Réparation fsck ciblée
# ---------------------------------------------------------------------------
if [[ "$DO_FSCK" -eq 1 ]]; then
    step "Option noyau fsck.repair=yes"
    require_cmd update-grub
    [[ -f "$GRUB_FILE" ]] || die "$GRUB_FILE introuvable."
    if ! grep -qE '^GRUB_CMDLINE_LINUX_DEFAULT="[^"]*"$' "$GRUB_FILE"; then
        die "Ligne GRUB_CMDLINE_LINUX_DEFAULT absente ou non conforme dans $GRUB_FILE."
    fi

    if grep -qE '^GRUB_CMDLINE_LINUX_DEFAULT=".*fsck\.repair=' "$GRUB_FILE"; then
        if [[ "$DRY_RUN" -eq 1 ]]; then
            log "Dry-run : fsck.repair serait normalisé à 'yes'."
        else
            cp -a "$GRUB_FILE" "$GRUB_FILE.bak.$(date +%Y%m%d-%H%M%S)"
            sed -i -E \
                's/^GRUB_CMDLINE_LINUX_DEFAULT="(.*)"$/GRUB_CMDLINE_LINUX_DEFAULT="\1"/' \
                "$GRUB_FILE"
            sed -i -E \
                's/fsck\.repair=[^ "]+/fsck.repair=yes/g' \
                "$GRUB_FILE"
        fi
    else
        if [[ "$DRY_RUN" -eq 1 ]]; then
            log "Dry-run : fsck.repair=yes serait ajouté à GRUB."
        else
            cp -a "$GRUB_FILE" "$GRUB_FILE.bak.$(date +%Y%m%d-%H%M%S)"
            sed -i -E \
                's/^(GRUB_CMDLINE_LINUX_DEFAULT=".*)"$/\1 fsck.repair=yes"/' \
                "$GRUB_FILE"
        fi
    fi

    if [[ "$DRY_RUN" -eq 1 ]]; then
        log "Dry-run : update-grub différé."
    else
        update-grub
        grep -q 'fsck.repair=yes' /boot/grub/grub.cfg \
            || die "fsck.repair=yes absent de /boot/grub/grub.cfg après update-grub."
        if command -v grub-script-check >/dev/null 2>&1; then
            grub-script-check /boot/grub/grub.cfg >/dev/null
        fi
        ok "fsck.repair=yes présent dans GRUB"
    fi
else
    warn "--skip-fsck : réparation automatique fsck ignorée."
fi

# ---------------------------------------------------------------------------
# 3. Synthèse
# ---------------------------------------------------------------------------
step "Synthèse"
echo "  Démarrage secteur : $([[ "$DO_POWERON" -eq 1 ]] && echo 'activé' || echo 'ignoré')"
echo "  Réparation fsck   : $([[ "$DO_FSCK" -eq 1 ]] && echo 'fsck.repair=yes' || echo 'inchangée')"
if [[ "$DRY_RUN" -eq 0 ]]; then
    echo
    echo "Le paramètre noyau sera effectif au prochain démarrage."
    echo "Tester la coupure secteur uniquement après une sauvegarde complète."
fi
ok "Phase 2.5 terminée."
printf '\nProchaine étape : sudo %s/03_network_tailscale.sh\n' "$SCRIPT_DIR"
