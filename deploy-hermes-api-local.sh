#!/usr/bin/env bash
# Déploie la version hermes-api v1.11 sur la machine de test locale.
set -euo pipefail

if [[ ${EUID:-$(id -u)} -ne 0 ]]; then
    echo "Ce script doit être exécuté avec sudo." >&2
    exit 1
fi

SRC="/home/jmbaubet/notes/serveur_ORS/hermes-api-work"
DST="/opt/hermes-api"
BACKUP_ROOT="/home/jmbaubet/notes/serveur_ORS/deploy-backups"
STAMP="$(date +%Y%m%d-%H%M%S)"
BACKUP="$BACKUP_ROOT/hermes-api-$STAMP"

[[ -d "$SRC/app" ]] || { echo "Source absente: $SRC" >&2; exit 1; }
[[ -d "$DST" ]] || { echo "Installation absente: $DST" >&2; exit 1; }
getent passwd hermes-api >/dev/null || { echo "Compte hermes-api absent." >&2; exit 1; }
getent group hermes-datasets >/dev/null || { echo "Groupe hermes-datasets absent." >&2; exit 1; }

mkdir -p "$BACKUP/app" "$BACKUP/scripts" "$BACKUP/tests"
cp -a "$DST/app/." "$BACKUP/app/"
cp -a "$DST/scripts/." "$BACKUP/scripts/"
cp -a "$DST/tests/." "$BACKUP/tests/"
cp -a "$DST/pytest.ini" "$BACKUP/pytest.ini" 2>/dev/null || true

# Chemins ReadWritePaths : ils doivent exister avant le démarrage du service.
mkdir -p /srv/hermes/datasets /srv/hermes/logs /srv/hermes/pbf /srv/hermes/polygons
chown hermes-api:hermes-datasets \
    /srv/hermes/datasets /srv/hermes/logs /srv/hermes/pbf /srv/hermes/polygons
chmod 2770 /srv/hermes/datasets /srv/hermes/logs /srv/hermes/polygons
chmod 2750 /srv/hermes/pbf

SERVING_DIR=/srv/hermes/datasets/.serving
SERVING_FILE="$SERVING_DIR/serving.json"
LEGACY_SERVING_FILE=/srv/hermes/serving.json
mkdir -p "$SERVING_DIR"
chown hermes-api:hermes-datasets "$SERVING_DIR"
chmod 2770 "$SERVING_DIR"
setfacl -m  g:hermes-datasets:rwX "$SERVING_DIR"
setfacl -d -m g:hermes-datasets:rwX "$SERVING_DIR"

# Migration certaine de l'ancien emplacement non inscriptible au sandbox.
if [[ ! -f "$SERVING_FILE" && -f "$LEGACY_SERVING_FILE" ]]; then
    install -o hermes-api -g hermes-datasets -m 640 \
        "$LEGACY_SERVING_FILE" "$SERVING_FILE"
    echo "Sélection migrée vers $SERVING_FILE"
fi

install -o root -g hermes-api -m 644 \
    "$SRC/app/aux.py" \
    "$SRC/app/communes.py" \
    "$SRC/app/communes_extract.py" \
    "$SRC/app/dataset_state.py" \
    "$SRC/app/datasets.py" \
    "$SRC/app/main.py" \
    "$SRC/app/models.py" \
    "$SRC/app/poly.py" \
    "$SRC/app/polygons.py" \
    "$SRC/app/regions_admin.py" \
    "$SRC/app/serving.py" \
    "$DST/app/"

install -o root -g hermes-api -m 755 \
    "$SRC/scripts/hermes-prepare-aux.sh" \
    "$DST/scripts/hermes-prepare-aux.sh"
install -o root -g hermes-api -m 755 \
    "$SRC/scripts/hermes-idle-check.sh" \
    "$DST/scripts/hermes-idle-check.sh"
install -o root -g hermes-api -m 644 \
    "$SRC/scripts/group_tunnels.py" \
    "$DST/scripts/group_tunnels.py"

install -o root -g hermes-api -m 644 \
    "$SRC/tests/asgi_client.py" \
    "$SRC/tests/test_aux.py" \
    "$SRC/tests/test_aux_script.py" \
    "$SRC/tests/test_communes.py" \
    "$SRC/tests/test_communes_extract.py" \
    "$SRC/tests/test_dataset_api.py" \
    "$SRC/tests/test_dataset_state.py" \
    "$SRC/tests/test_polygons.py" \
    "$SRC/tests/test_serving.py" \
    "$SRC/tests/test_region_download_api.py" \
    "$DST/tests/"

cd "$DST"
if ! "$DST/venv/bin/python" -m pytest -q; then
    echo "Tests en échec. Fichiers installés non redémarrés." >&2
    echo "Sauvegarde: $BACKUP" >&2
    exit 1
fi

systemctl restart hermes-api.service

API_HOST="${HERMES_API_HOST:-$(ip -4 -o addr show tailscale0 2>/dev/null | awk 'NR==1 {split($4, a, "/"); print a[1]}')}"
if [[ -z "$API_HOST" ]]; then
    API_HOST="$(ip -4 -o addr show ztcdcbdihw 2>/dev/null | awk 'NR==1 {split($4, a, "/"); print a[1]}')"
fi
if [[ -z "$API_HOST" ]]; then
    echo "Impossible de déterminer l'adresse privée de l'API." >&2
    exit 1
fi
API_URL="${HERMES_API_URL:-http://${API_HOST}:9000}"

ready=0
for _ in $(seq 1 30); do
    if curl -fsS --max-time 2 "$API_URL/api/v1/ping" >/dev/null; then
        ready=1
        break
    fi
    sleep 1
done
if [[ "$ready" -ne 1 ]]; then
    echo "API non disponible après redémarrage: $API_URL" >&2
    exit 1
fi

curl -fsS "$API_URL/api/v1/ping"; echo
curl -fsS "$API_URL/api/v1/serving"; echo
curl -fsS "$API_URL/api/v1/datasets" >/dev/null
echo "GET /api/v1/datasets : OK"

echo "Déploiement terminé: $API_URL"
echo "Sauvegarde: $BACKUP"
echo "Sélection persistée: $SERVING_FILE"
