#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# 04_users_permissions.sh — Phase 4 : comptes de service, groupes, permissions.
#
# Cette phase corrige la cause racine de l'incident « 500 sur /admin/ » :
#   - création du groupe hermes-datasets ;
#   - création des comptes système ors et hermes-api (nologin) ;
#   - arborescence /srv/hermes avec setgid et ACL ;
#   - sudoers minimal pour que hermes-api puisse démarrer/arrêter ors@*.
#
# Le script est idempotent : il ne supprime aucune donnée.
#
# Usage :
#   sudo ./04_users_permissions.sh --help
#   sudo ./04_users_permissions.sh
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
start_log "04_users_permissions"
banner "Phase 4 — Utilisateurs, groupes et permissions"

# ---------------------------------------------------------------------------
# 1. Groupe hermes-datasets
# ---------------------------------------------------------------------------
step "Groupe hermes-datasets"
if getent group hermes-datasets >/dev/null 2>&1; then
    ok "Groupe déjà présent : $(getent group hermes-datasets)"
else
    groupadd --system hermes-datasets
    ok "Groupe créé : $(getent group hermes-datasets)"
fi

# ---------------------------------------------------------------------------
# 2. Comptes de service
# ---------------------------------------------------------------------------
step "Compte ors"
if ! getent group ors >/dev/null 2>&1; then
    groupadd --system ors
    ok "Groupe ors créé"
fi
if ! getent passwd ors >/dev/null 2>&1; then
    useradd --system --gid ors --no-create-home \
        --home-dir /nonexistent --shell /usr/sbin/nologin ors
    ok "Compte ors créé"
else
    ok "Compte ors déjà présent : $(getent passwd ors)"
    current_shell="$(getent passwd ors | cut -d: -f7)"
    if [[ "$current_shell" != "/usr/sbin/nologin" ]]; then
        usermod -s /usr/sbin/nologin ors
        warn "Shell de ors changé : $current_shell → /usr/sbin/nologin"
    fi
fi

step "Compte hermes-api"
if ! getent group hermes-api >/dev/null 2>&1; then
    groupadd --system hermes-api
    ok "Groupe hermes-api créé"
fi
if ! getent passwd hermes-api >/dev/null 2>&1; then
    useradd --system --gid hermes-api --no-create-home \
        --home-dir /nonexistent --shell /usr/sbin/nologin hermes-api
    ok "Compte hermes-api créé"
else
    ok "Compte hermes-api déjà présent : $(getent passwd hermes-api)"
    current_shell="$(getent passwd hermes-api | cut -d: -f7)"
    if [[ "$current_shell" != "/usr/sbin/nologin" ]]; then
        usermod -s /usr/sbin/nologin hermes-api
        warn "Shell de hermes-api changé : $current_shell → /usr/sbin/nologin"
    fi
fi

step "Appartenance au groupe hermes-datasets"
usermod -aG hermes-datasets ors
usermod -aG hermes-datasets hermes-api
ok "ors et hermes-api sont membres de hermes-datasets"
echo "  $(getent group hermes-datasets)"

# ---------------------------------------------------------------------------
# 3. Arborescence /srv/hermes
# ---------------------------------------------------------------------------
step "Arborescence /srv/hermes"
mkdir -p /srv/hermes/datasets /srv/hermes/pbf /srv/hermes/logs /srv/hermes/polygons

# Racine : traversée seule pour hermes-datasets, pas de droit en écriture.
chown root:root /srv/hermes
chmod 755 /srv/hermes
setfacl -m g:hermes-datasets:x /srv/hermes

# Données : hermes-api propriétaire, groupe hermes-datasets, setgid.
for d in datasets polygons logs; do
    chown hermes-api:hermes-datasets "/srv/hermes/$d"
    chmod 2770 "/srv/hermes/$d"
    setfacl -m  g:hermes-datasets:rwX "/srv/hermes/$d"
    setfacl -d -m g:hermes-datasets:rwX "/srv/hermes/$d"
done

# PBF : lecture pour ors, écriture pour hermes-api (téléchargements).
chown hermes-api:hermes-datasets /srv/hermes/pbf
chmod 2750 /srv/hermes/pbf
setfacl -m  g:hermes-datasets:rwX /srv/hermes/pbf
setfacl -d -m g:hermes-datasets:rwX /srv/hermes/pbf

ok "Permissions appliquées"
stat -c '  %n  %U:%G  %a' /srv/hermes /srv/hermes/datasets /srv/hermes/pbf /srv/hermes/polygons /srv/hermes/logs
getfacl -p -c /srv/hermes /srv/hermes/datasets /srv/hermes/pbf 2>/dev/null | sed 's/^/  /'

# ---------------------------------------------------------------------------
# 4. Sudoers minimal
# ---------------------------------------------------------------------------
step "Sudoers hermes-api"
SUDOERS=/etc/sudoers.d/hermes-api
backup_file "$SUDOERS"
cat > "$SUDOERS" <<'EOF'
# Hermes — droits minimaux du compte de service hermes-api.
# Uniquement démarrer/arrêter les instances ORS. Aucun autre droit root.
Cmnd_Alias HERMES_ORS = /usr/bin/systemctl start ors@*, \
                        /usr/bin/systemctl stop ors@*
hermes-api ALL=(root) NOPASSWD: HERMES_ORS
EOF
chown root:root "$SUDOERS"
chmod 440 "$SUDOERS"
visudo -cf "$SUDOERS" >/dev/null
ok "Sudoers valide : $SUDOERS"

step "Contrôle des droits"
sudo -u hermes-api sudo -n -l 2>/dev/null | sed 's/^/  /' || \
    warn "Impossible de lister les droits de hermes-api (normal si sudo -l est filtré)."

# ---------------------------------------------------------------------------
# 5. Vérification d'accès effective
# ---------------------------------------------------------------------------
step "Vérification d'accès des comptes de service"
if sudo -u hermes-api test -w /srv/hermes/datasets \
   && sudo -u hermes-api test -w /srv/hermes/pbf \
   && sudo -u hermes-api test -w /srv/hermes/polygons \
   && sudo -u hermes-api test -w /srv/hermes/logs; then
    ok "hermes-api peut écrire dans datasets/, pbf/, polygons/ et logs/"
else
    err "hermes-api n'a pas les droits attendus sur /srv/hermes."
fi

if sudo -u ors test -r /srv/hermes/pbf; then
    ok "ors peut lire /srv/hermes/pbf"
else
    err "ors ne peut pas lire /srv/hermes/pbf"
fi

cat <<'EOF'

Rappel des règles de permissions (à rejouer après toute restauration) :
  /srv/hermes                 root:root              755 + ACL g:hermes-datasets:x
  /srv/hermes/datasets        hermes-api:hermes-datasets 2770
  /srv/hermes/polygons        hermes-api:hermes-datasets 2770
  /srv/hermes/logs            hermes-api:hermes-datasets 2770
  /srv/hermes/pbf             hermes-api:hermes-datasets 2750
  /srv/hermes/ors.jar         ors:ors                750 (phase 5)

Ne JAMAIS faire « chown -R ors:ors /srv/hermes » : cela casse l'accès de
hermes-api et provoque des erreurs 500 sur /admin/ (incident du 18/11/2026).
EOF

ok "Phase 4 terminée."
printf '\nProchaine étape : sudo %s/05_ors_service.sh\n' "$SCRIPT_DIR"
