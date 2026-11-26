#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# 12_restore_payloads.sh — Outil de transport (à lancer sur le serveur de
# PRODUCTION, avec sudo, APRÈS la phase 4).
#
# Installe les archives produites par 11_export_payloads.sh :
#   - /etc/hermes
#   - /opt/hermes-api (code ; le venv est recréé par la phase 6)
#   - unités systemd, sudoers, SSH, sysctl, modprobe, hooks, wrappers
#   - ors.jar et map_matching_2 (si présents)
#   - /srv/hermes UNIQUEMENT avec --with-srv (reprise après sinistre)
#
# Par défaut :
#   - /srv/hermes n'est PAS restauré (from scratch : phase 4 + phase 8) ;
#   - /etc/hermes/hermes.env n'est PAS écrasé (valeurs du site de prod) ;
#   - /etc/netplan n'est PAS restauré (la phase 3 configure le réseau) ;
#   - /etc/bluetooth/main.conf n'est PAS restauré.
#
# Usage :
#   sudo ./12_restore_payloads.sh
#   sudo ./12_restore_payloads.sh --payload-dir /mnt/cidata/hermes/payload
#   sudo ./12_restore_payloads.sh --with-env --with-network
#   sudo ./12_restore_payloads.sh --with-srv          # reprise après sinistre
#
# Options :
#   --payload-dir DIR  répertoire des .tar.gz (défaut : bundle/payload)
#   --with-env         restaure aussi /etc/hermes/hermes.env
#   --with-network     restaure /etc/netplan et la désactivation cloud-init
#   --with-bluetooth   restaure /etc/bluetooth/main.conf
#   --with-srv         restaure /srv/hermes (reprise uniquement, avec confirmation)
#   --no-backup        ne sauvegarde pas l'état existant
#   -h, --help
# ---------------------------------------------------------------------------

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/common.sh
source "$SCRIPT_DIR/lib/common.sh"

PAYLOAD_ARG=""
WITH_ENV=0
WITH_NETWORK=0
WITH_BLUETOOTH=0
WITH_SRV=0
DO_BACKUP=1
while [[ $# -gt 0 ]]; do
    case "$1" in
        --payload-dir) PAYLOAD_ARG="$2"; shift 2 ;;
        --with-env) WITH_ENV=1; shift ;;
        --with-network) WITH_NETWORK=1; shift ;;
        --with-bluetooth) WITH_BLUETOOTH=1; shift ;;
        --with-srv) WITH_SRV=1; shift ;;
        --no-backup) DO_BACKUP=0; shift ;;
        -h|--help) awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; exit 0 ;;
        *) die "Option inconnue : $1" ;;
    esac
done

require_root
# hermes.env peut ne pas encore exister si l'on restaure avant la phase 1.
if [[ -r "$HERMES_ENV" ]]; then
    load_env
else
    : "${ADMIN_USER:=jmbaubet}"
fi

PAYLOAD="${PAYLOAD_ARG:-$PAYLOAD_DIR}"
[[ -d "$PAYLOAD" ]] || die "Répertoire de payloads introuvable : $PAYLOAD"
start_log "12_restore_payloads"
banner "Restauration des payloads Hermes"

require_cmd tar

# ---------------------------------------------------------------------------
# 1. Contrôle des archives
# ---------------------------------------------------------------------------
step "Archives disponibles dans $PAYLOAD"
ls -lh "$PAYLOAD"/*.tar.gz 2>/dev/null | sed 's/^/  /' || true

for required in etc-hermes.tar.gz system-extras.tar.gz; do
    [[ -f "$PAYLOAD/$required" ]] || die "Archive obligatoire absente : $PAYLOAD/$required
Générer les payloads sur le serveur de développement avec 11_export_payloads.sh."
done

# ---------------------------------------------------------------------------
# 2. Sauvegarde de l'état existant
# ---------------------------------------------------------------------------
if [[ "$DO_BACKUP" -eq 1 ]]; then
    BACKUP="/var/backups/hermes-restore-$(date +%Y%m%d-%H%M%S)"
    mkdir -p "$BACKUP"
    step "Sauvegarde de l'état existant : $BACKUP"
    [[ -d /etc/hermes ]] && cp -a /etc/hermes "$BACKUP/etc-hermes" 2>/dev/null || true
    if [[ -d /opt/hermes-api ]]; then
        mkdir -p "$BACKUP/opt-hermes-api"
        for p in app scripts tests pytest.ini requirements.txt; do
            [[ -e "/opt/hermes-api/$p" ]] && cp -a "/opt/hermes-api/$p" "$BACKUP/opt-hermes-api/" 2>/dev/null || true
        done
    fi
    if [[ -d /srv/hermes/datasets ]]; then
        mkdir -p "$BACKUP/datasets-config"
        while IFS= read -r -d '' f; do
            ds="$(basename "$(dirname "$f")")"
            mkdir -p "$BACKUP/datasets-config/$ds"
            cp -a "$f" "$BACKUP/datasets-config/$ds/" 2>/dev/null || true
        done < <(find /srv/hermes/datasets -maxdepth 2 -type f \( -name 'ors-config.yml' -o -name 'manifest.json' \) -print0 2>/dev/null)
    fi
    tar -C / -czf "$BACKUP/system-extras.tar.gz" \
        etc/systemd/system etc/sudoers.d etc/ssh/sshd_config.d etc/netplan \
        etc/sysctl.d etc/modprobe.d etc/modules-load.d \
        usr/local/sbin usr/lib/systemd/system-sleep \
        2>/dev/null || true
    ok "Sauvegarde créée"
else
    warn "--no-backup : aucune sauvegarde de l'état existant."
fi

if [[ "$WITH_SRV" -eq 1 ]]; then
    if ! confirm "Restaurer /srv/hermes (configurations, PAS les données) ?"; then
        warn "Restauration /srv/hermes annulée."
        WITH_SRV=0
    fi
fi

# ---------------------------------------------------------------------------
# 3. /etc/hermes
# ---------------------------------------------------------------------------
step "Restauration /etc/hermes"
TMP_ETC="$(mktemp -d)"
tar -xzf "$PAYLOAD/etc-hermes.tar.gz" -C "$TMP_ETC"
mkdir -p /etc/hermes
shopt -s nullglob
for f in "$TMP_ETC"/etc/hermes/*; do
    base="$(basename "$f")"
    if [[ "$base" == "hermes.env" && "$WITH_ENV" -eq 0 ]]; then
        warn "hermes.env non restauré (utiliser --with-env si c'est voulu)."
        continue
    fi
    cp -a "$f" /etc/hermes/
done
shopt -u nullglob
rm -rf "$TMP_ETC"
ok "/etc/hermes restauré"

# ---------------------------------------------------------------------------
# 4. Éléments système hors paquets
# ---------------------------------------------------------------------------
step "Restauration des éléments système"
TAR_EXCLUDES=()
if [[ "$WITH_NETWORK" -eq 0 ]]; then
    TAR_EXCLUDES+=(--exclude='etc/netplan' --exclude='etc/cloud/cloud.cfg.d/99-disable-network-config.cfg')
fi
if [[ "$WITH_BLUETOOTH" -eq 0 ]]; then
    TAR_EXCLUDES+=(--exclude='etc/bluetooth/main.conf')
fi
# Les unités de l'API sont toujours régénérées par la phase 6 : cela évite
# de restaurer un ExecStart ou des drop-ins propres au développement.
TAR_EXCLUDES+=(--exclude='etc/systemd/system/hermes-api.service' --exclude='etc/systemd/system/hermes-api.service.d')
tar -xzf "$PAYLOAD/system-extras.tar.gz" -C / "${TAR_EXCLUDES[@]}"
ok "Unités systemd, sudoers, SSH, sysctl, hooks et wrappers restaurés"
if [[ "$WITH_NETWORK" -eq 0 ]]; then
    log "Netplan non restauré (phase 3 le configure pour la production)."
fi

# ---------------------------------------------------------------------------
# 5. Code applicatif et données de configuration
# ---------------------------------------------------------------------------
step "Restauration /opt/hermes-api"
if [[ -f "$PAYLOAD/opt-hermes-api.tar.gz" ]]; then
    tar -xzf "$PAYLOAD/opt-hermes-api.tar.gz" -C /
    ok "Code restauré (venv exclu : recréé en phase 6)"
else
    warn "opt-hermes-api.tar.gz absent : la phase 6 utilisera payload/hermes-api-code.tar.gz."
fi

if [[ "$WITH_SRV" -eq 1 ]]; then
step "Restauration /srv/hermes"
if [[ -f "$PAYLOAD/srv-hermes-config.tar.gz" ]]; then
    tar -xzf "$PAYLOAD/srv-hermes-config.tar.gz" -C /
    ok "Structure et configurations restaurées (sans PBF/graphs/mm)"
elif [[ -f "$PAYLOAD/srv-hermes-full.tar.gz" ]]; then
    warn "Restauration de srv-hermes-full.tar.gz (peut être volumineuse)."
    tar -xzf "$PAYLOAD/srv-hermes-full.tar.gz" -C /
    ok "Arborescence complète restaurée"
else
    warn "Aucune archive /srv/hermes : la phase 4 créera l'arborescence."
fi

# Les manifestes restaurés peuvent dire "ready" alors que graphs/ et
# merged.osm.pbf ne sont pas dans l'archive. Les marquer "failed" évite
# un faux état ready et un blocage "build déjà en cours" si "preparing".
step "Marquage des datasets à reconstruire"
if command -v jq >/dev/null 2>&1; then
    shopt -s nullglob
    for m in /srv/hermes/datasets/*/manifest.json; do
        dsdir="$(dirname "$m")"
        if [[ ! -d "$dsdir/graphs" || ! -f "$dsdir/merged.osm.pbf" ]]; then
            tmp="$m.tmp"
            if jq '.status = "failed" | .last_log_tail = "Artefacts absents après restauration : reconstruire le dataset"' "$m" > "$tmp"; then
                mv "$tmp" "$m"
                chown hermes-api:hermes-datasets "$m" 2>/dev/null || true
                chmod 644 "$m" 2>/dev/null || true
                log "  $(basename "$dsdir") → failed (à reconstruire)"
            else
                rm -f "$tmp"
                warn "Impossible de mettre à jour $m"
            fi
        fi
    done
    shopt -u nullglob
else
    warn "jq absent : les manifestes ne sont pas marqués à reconstruire."
fi

else
    step "Restauration /srv/hermes"
    log "/srv/hermes non restauré (installation from scratch)."
    log "La phase 4 crée la structure vide ; la phase 8 reconstruit les datasets."
    log "Pour une reprise après sinistre : --with-srv"
fi

if [[ -f "$PAYLOAD/ors-jar.tar.gz" ]]; then
    tar -xzf "$PAYLOAD/ors-jar.tar.gz" -C /
    ok "ors.jar restauré"
fi
if [[ -f "$PAYLOAD/map-matching-2.tar.gz" ]]; then
    tar -xzf "$PAYLOAD/map-matching-2.tar.gz" -C /
    ok "map_matching_2 restauré"
fi

# ---------------------------------------------------------------------------
# 6. Propriétaires et modes
# ---------------------------------------------------------------------------
step "Rétablissement des propriétaires et modes"
HAS_API_USER=0
HAS_API_GROUP=0
HAS_DATASETS_GROUP=0
HAS_ORS_USER=0
getent passwd hermes-api >/dev/null 2>&1 && HAS_API_USER=1
getent group hermes-api >/dev/null 2>&1 && HAS_API_GROUP=1
getent group hermes-datasets >/dev/null 2>&1 && HAS_DATASETS_GROUP=1
getent passwd ors >/dev/null 2>&1 && HAS_ORS_USER=1

# /etc/hermes
if [[ -f /etc/hermes/hermes.conf ]]; then
    if [[ "$HAS_API_GROUP" -eq 1 ]]; then
        chown root:hermes-api /etc/hermes/hermes.conf
        chmod 640 /etc/hermes/hermes.conf
    else
        chown root:root /etc/hermes/hermes.conf
        chmod 600 /etc/hermes/hermes.conf
        warn "Groupe hermes-api absent : hermes.conf en root:root 600 (phase 4 puis 06)."
    fi
fi
[[ -f /etc/hermes/hermes.env ]] && { chown root:root /etc/hermes/hermes.env; chmod 600 /etc/hermes/hermes.env; }

# /srv/hermes
mkdir -p /srv/hermes/datasets /srv/hermes/pbf /srv/hermes/logs /srv/hermes/polygons
if [[ "$HAS_DATASETS_GROUP" -eq 1 && "$HAS_API_USER" -eq 1 ]]; then
    chown root:root /srv/hermes
    chmod 755 /srv/hermes
    setfacl -m g:hermes-datasets:x /srv/hermes 2>/dev/null || warn "setfacl indisponible."

    for d in datasets polygons logs; do
        chown -R hermes-api:hermes-datasets "/srv/hermes/$d"
        chmod 2770 "/srv/hermes/$d"
        setfacl -m  g:hermes-datasets:rwX "/srv/hermes/$d" 2>/dev/null || true
        setfacl -d -m g:hermes-datasets:rwX "/srv/hermes/$d" 2>/dev/null || true
    done
    chown -R hermes-api:hermes-datasets /srv/hermes/pbf
    chmod 2750 /srv/hermes/pbf
    setfacl -m  g:hermes-datasets:rwX /srv/hermes/pbf 2>/dev/null || true
    setfacl -d -m g:hermes-datasets:rwX /srv/hermes/pbf 2>/dev/null || true
    ok "Permissions /srv/hermes rétablies"
else
    warn "Comptes/groupes hermes-api ou hermes-datasets absents."
    warn "Exécuter 04_users_permissions.sh puis rejouer ce script pour les droits."
fi

if [[ -f /srv/hermes/ors.jar && "$HAS_ORS_USER" -eq 1 ]]; then
    chown ors:ors /srv/hermes/ors.jar
    chmod 750 /srv/hermes/ors.jar
    ok "ors.jar : ors:ors 750"
fi

# /opt/hermes-api
if [[ -d /opt/hermes-api ]]; then
    if [[ "$HAS_API_GROUP" -eq 1 ]]; then
        chown -R root:hermes-api /opt/hermes-api
        chmod -R g+rX /opt/hermes-api
        for s in /opt/hermes-api/scripts/*.sh; do
            [[ -e "$s" ]] && chmod 755 "$s"
        done
        chmod -R g-w /opt/hermes-api/app /opt/hermes-api/scripts /opt/hermes-api/tests 2>/dev/null || true
        ok "/opt/hermes-api : root:hermes-api"
    else
        chown -R root:root /opt/hermes-api
        warn "Groupe hermes-api absent : /opt/hermes-api en root:root (phase 4 puis 06)."
    fi
fi

# Unités et fichiers système
step "Modes des fichiers système"
while IFS= read -r -d '' f; do
    chown root:root "$f"
    chmod 644 "$f"
done < <(find /etc/systemd/system -maxdepth 1 -type f \( -name 'ors@.service' -o -name 'hermes-*.service' -o -name 'hermes-*.timer' -o -name 'wol.service' \) -print0 2>/dev/null)
[[ -f /etc/sudoers.d/hermes-api ]] && { chown root:root /etc/sudoers.d/hermes-api; chmod 440 /etc/sudoers.d/hermes-api; }
[[ -f /etc/sudoers.d/00-hermes-secure-path ]] && { chown root:root /etc/sudoers.d/00-hermes-secure-path; chmod 440 /etc/sudoers.d/00-hermes-secure-path; }
[[ -f /etc/ssh/sshd_config.d/99-hermes-hardening.conf ]] && { chown root:root /etc/ssh/sshd_config.d/99-hermes-hardening.conf; chmod 644 /etc/ssh/sshd_config.d/99-hermes-hardening.conf; }
[[ -f /etc/netplan/99-hermes.yaml ]] && chmod 600 /etc/netplan/99-hermes.yaml 2>/dev/null || true
[[ -f /etc/sysctl.d/99-hermes.conf ]] && chmod 644 /etc/sysctl.d/99-hermes.conf
[[ -f /etc/modprobe.d/broadcom-wl.conf ]] && chmod 644 /etc/modprobe.d/broadcom-wl.conf
[[ -f /etc/modules-load.d/hermes-fuse.conf ]] && chmod 644 /etc/modules-load.d/hermes-fuse.conf
[[ -f /etc/modules-load.d/hermes-tun.conf ]] && chmod 644 /etc/modules-load.d/hermes-tun.conf
for w in shutdown poweroff halt setup-hermes-network.sh; do
    [[ -f "/usr/local/sbin/$w" ]] && chmod 755 "/usr/local/sbin/$w"
done
[[ -f /usr/lib/systemd/system-sleep/50-hermes-resume ]] && chmod 755 /usr/lib/systemd/system-sleep/50-hermes-resume

# ---------------------------------------------------------------------------
# 7. Contrôles de syntaxe
# ---------------------------------------------------------------------------
step "Contrôles de syntaxe"
visudo -cf /etc/sudoers.d/hermes-api >/dev/null 2>&1 && ok "sudoers valide" || warn "sudoers à vérifier (visudo -c)"
sshd -t 2>/dev/null && ok "sshd valide" || warn "sshd à vérifier (sshd -t)"
if command -v netplan >/dev/null 2>&1 && [[ "$WITH_NETWORK" -eq 1 ]]; then
    netplan generate && ok "netplan valide" || warn "netplan à vérifier (interface du site ?)"
fi
systemctl daemon-reload
ok "systemd rechargé"

# ---------------------------------------------------------------------------
# 8. Synthèse
# ---------------------------------------------------------------------------
step "Synthèse"
echo "  /etc/hermes       : restauré (hermes.env $([[ $WITH_ENV -eq 1 ]] && echo 'inclus' || echo 'conservé'))"
echo "  /srv/hermes       : $([[ $WITH_SRV -eq 1 ]] && echo 'restauré (configurations)' || echo 'non restauré (from scratch)')"
echo "  /opt/hermes-api   : code (venv à recréer)"
echo "  system-extras     : unités, sudoers, SSH, hooks"
echo "  Netplan           : $([[ $WITH_NETWORK -eq 1 ]] && echo 'restauré' || echo 'non restauré (phase 3)')"
echo
cat <<EOF
Prochaines étapes, dans cet ordre :
  sudo ./04_users_permissions.sh     # si les comptes/groupes n'existaient pas
  sudo ./05_ors_service.sh           # détecte ors.jar déjà restauré
  sudo ./06_hermes_api_admin.sh      # recrée le venv, complète hermes.conf
  sudo ./07_idle_wol.sh
  sudo ./08_datasets_monaco.sh       # reconstruit Monaco depuis Geofabrik
  sudo ./09_validation.sh
EOF
ok "Restauration des payloads terminée."
