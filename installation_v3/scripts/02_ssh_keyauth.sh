#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# 02_ssh_keyauth.sh — Phase 2 : connexion SSH sans mot de passe.
#
# Objectif : installer la clé publique de l'administrateur, vérifier que
# sshd l'accepte, puis désactiver l'authentification par mot de passe.
#
# La clé peut être fournie de trois façons :
#   1. déjà présente dans ~/.ssh/authorized_keys (autoinstall) ;
#   2. variable ADMIN_PUBKEY dans /etc/hermes/hermes.env ;
#   3. option --pubkey "ssh-ed25519 AAAA... user@mac".
#
# Sécurité : le script REFUSE de désactiver les mots de passe s'il ne trouve
# aucune clé publique. Il ne coupe pas la session SSH en cours.
#
# Usage :
#   sudo ./02_ssh_keyauth.sh
#   sudo ./02_ssh_keyauth.sh --pubkey "ssh-ed25519 AAAA... mac"
#   sudo ./02_ssh_keyauth.sh --keep-password
# ---------------------------------------------------------------------------

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/common.sh
source "$SCRIPT_DIR/lib/common.sh"

PUBKEY_ARG=""
KEEP_PASSWORD=0
while [[ $# -gt 0 ]]; do
    case "$1" in
        --pubkey) PUBKEY_ARG="$2"; shift 2 ;;
        --keep-password) KEEP_PASSWORD=1; shift ;;
        -h|--help) awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; exit 0 ;;
        *) die "Option inconnue : $1" ;;
    esac
done

require_root
load_env
start_log "02_ssh_keyauth"
banner "Phase 2 — SSH par clé, sans mot de passe"

# ---------------------------------------------------------------------------
# 1. Compte administrateur
# ---------------------------------------------------------------------------
step "Compte administrateur"
if ! id "$ADMIN_USER" >/dev/null 2>&1; then
    die "Le compte '$ADMIN_USER' n'existe pas. Le créer (autoinstall) avant cette phase."
fi
if ! id -nG "$ADMIN_USER" | tr ' ' '\n' | grep -qx sudo; then
    usermod -aG sudo "$ADMIN_USER"
    ok "'$ADMIN_USER' ajouté au groupe sudo"
fi
ok "Compte : $(getent passwd "$ADMIN_USER")"

ADMIN_HOME="$(getent passwd "$ADMIN_USER" | cut -d: -f6)"
[[ -d "$ADMIN_HOME" ]] || die "Home de $ADMIN_USER introuvable : $ADMIN_HOME"
SSH_DIR="$ADMIN_HOME/.ssh"
AUTH_KEYS="$SSH_DIR/authorized_keys"

# ---------------------------------------------------------------------------
# 2. Clé publique
# ---------------------------------------------------------------------------
step "Clé publique SSH"
mkdir -p "$SSH_DIR"
chown "$ADMIN_USER:$ADMIN_USER" "$SSH_DIR"
chmod 700 "$SSH_DIR"
touch "$AUTH_KEYS"
chown "$ADMIN_USER:$ADMIN_USER" "$AUTH_KEYS"
chmod 600 "$AUTH_KEYS"

PUBKEY="${PUBKEY_ARG:-${ADMIN_PUBKEY:-}}"
if [[ -z "$PUBKEY" ]] && [[ ! -s "$AUTH_KEYS" ]]; then
    echo "Aucune clé publique trouvée."
    echo "Sur le poste client, générer une paire si nécessaire :"
    echo "  ssh-keygen -t ed25519 -C \"mac-hermes\""
    echo "Puis coller ci-dessous le contenu de ~/.ssh/id_ed25519.pub :"
    read -rp "Clé publique : " PUBKEY
fi

if [[ -n "$PUBKEY" ]]; then
    if [[ ! "$PUBKEY" =~ ^(ssh-ed25519|ssh-rsa|ecdsa-sha2-|sk-ssh-|sk-ecdsa-) ]]; then
        die "Format de clé non reconnu. Attendu : ssh-ed25519 AAAA... commentaire"
    fi
    # Ajout idempotent (déduplication sur le corps de la clé).
    key_body="$(awk '{print $2}' <<<"$PUBKEY")"
    if awk '{print $2}' "$AUTH_KEYS" | grep -qx "$key_body"; then
        ok "Clé déjà présente dans $AUTH_KEYS"
    else
        printf '%s\n' "$PUBKEY" >> "$AUTH_KEYS"
        ok "Clé ajoutée à $AUTH_KEYS"
    fi
    # Mémoriser pour les restaurations.
    save_env_var "ADMIN_PUBKEY" "$PUBKEY"
else
    log "Aucune nouvelle clé fournie ; conservation des clés existantes."
fi

if [[ ! -s "$AUTH_KEYS" ]]; then
    die "Aucune clé dans $AUTH_KEYS : désactivation du mot de passe refusée (risque de perte d'accès)."
fi

step "Clés autorisées"
while IFS= read -r line; do
    [[ -z "$line" || "$line" == \#* ]] && continue
    printf '  %s ... %s\n' "${line%% *}" "$(awk '{print $NF}' <<<"$line")"
done < "$AUTH_KEYS"

# ---------------------------------------------------------------------------
# 3. Durcissement sshd
# ---------------------------------------------------------------------------
step "Configuration sshd"
mkdir -p /etc/ssh/sshd_config.d
# cloud-init écrit 50-cloud-init.conf avec PasswordAuthentication yes ;
# comme les drop-ins sont lus par ordre alphabétique, il écraserait notre
# fichier 99-... Il est donc neutralisé après sauvegarde.
if [[ -f /etc/ssh/sshd_config.d/50-cloud-init.conf ]]; then
    backup_file /etc/ssh/sshd_config.d/50-cloud-init.conf
    mv /etc/ssh/sshd_config.d/50-cloud-init.conf \
       /etc/ssh/sshd_config.d/50-cloud-init.conf.disabled
    ok "50-cloud-init.conf neutralisé"
fi
DROPIN=/etc/ssh/sshd_config.d/99-hermes-hardening.conf
backup_file "$DROPIN"
install -m 644 -o root -g root \
    "$CONFIG_DIR/sshd_config.d/99-hermes-hardening.conf" "$DROPIN"
sed -i "s|__ADMIN_USER__|${ADMIN_USER}|g" "$DROPIN"

if [[ "$KEEP_PASSWORD" -eq 1 ]]; then
    sed -i 's/^PasswordAuthentication no/PasswordAuthentication yes/' "$DROPIN"
    warn "Authentification par mot de passe CONSERVÉE (--keep-password)."
fi

if ! sshd -t; then
    die "Configuration sshd invalide. Fichier en cause : $DROPIN"
fi
ok "sshd -t : syntaxe valide"

# Vérifier que l'Include est bien actif (Ubuntu 24.04 l'inclut en tête).
if ! grep -qiE '^\s*Include\s+/etc/ssh/sshd_config.d/\*\.conf' /etc/ssh/sshd_config; then
    warn "La directive Include des drop-ins est absente de /etc/ssh/sshd_config."
    warn "Ajouter en tête : Include /etc/ssh/sshd_config.d/*.conf"
fi

systemctl enable ssh >/dev/null 2>&1 || true
systemctl reload ssh
ok "sshd rechargé"

step "Configuration effective"
sshd -T 2>/dev/null | grep -Ei \
    '^(permitrootlogin|pubkeyauthentication|passwordauthentication|kbdinteractiveauthentication|allowusers|maxauthtries|clientaliveinterval) ' \
    | sed 's/^/  /'

# ---------------------------------------------------------------------------
# 4. Contrôle final
# ---------------------------------------------------------------------------
step "Contrôle"
if [[ "$KEEP_PASSWORD" -eq 0 ]]; then
    if sshd -T 2>/dev/null | grep -qi '^passwordauthentication no' \
       && sshd -T 2>/dev/null | grep -qi '^kbdinteractiveauthentication no'; then
        ok "Authentification par mot de passe désactivée."
    else
        die "PasswordAuthentication/KbdInteractiveAuthentication ne sont pas à 'no'.
Vérifier les autres fichiers de /etc/ssh/sshd_config.d/ (notamment 50-cloud-init.conf)."
    fi
fi

LAN_IP="${ETH_CIDR%%/*}"
cat <<EOF

IMPORTANT — avant de fermer cette session :
  Depuis un AUTRE terminal, tester :
      ssh -o PreferredAuthentications=publickey ${ADMIN_USER}@${LAN_IP}
  Attendu : session ouverte SANS demande de mot de passe.

  Si la connexion par clé échoue, garder cette session ouverte et corriger
  ${DROPIN} (remettre PasswordAuthentication yes), puis systemctl reload ssh.

  Réglage côté client (~/.ssh/config) — phase 2, réseau local :
      Host hermes-lan
          HostName ${LAN_IP}
          User ${ADMIN_USER}
          IdentityFile ~/.ssh/id_ed25519

  Après la phase 3 seulement (Tailscale) :
      Host hermes
          HostName ${TAILSCALE_HOSTNAME:-hermes}
          User ${ADMIN_USER}
          IdentityFile ~/.ssh/id_ed25519
          LocalForward 9000 ${TAILSCALE_IP:-<IP_TAILSCALE>}:9000
          ExitOnForwardFailure yes

  MagicDNS doit résoudre « hermes ». En secours, remplacer HostName par
  ${TAILSCALE_IP:-<IP_TAILSCALE>}. Le tunnel ne fonctionne pas avant la
  phase 3.

EOF
ok "Phase 2 terminée."
