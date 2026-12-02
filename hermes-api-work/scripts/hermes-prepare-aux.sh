#!/usr/bin/env bash
# /opt/hermes-api/scripts/hermes-prepare-aux.sh
# Usage : hermes-prepare-aux.sh <dataset_id> [--run-id ID] [--force] [--skip-mm]
#
# Génère les artefacts auxiliaires d'un dataset existant :
#   - communes.geojson         (PBF régionaux complets, export + clip Shapely)
#   - tunnels-logiques.json    (osmium tags-filter + group_tunnels.py)
#   - mm/                      (map_matching_2 --prepare)
#
# Idempotent : skip si l'artefact existe, sauf --force.
set -euo pipefail

DATASET_ID="${1:-}"
if [[ -z "$DATASET_ID" ]]; then
    echo "Usage: $0 <dataset_id> [--run-id ID] [--force] [--skip-mm]" >&2
    exit 2
fi
shift || true

FORCE=0
SKIP_MM=0
RUN_ID=""
while [[ $# -gt 0 ]]; do
    case "$1" in
        --force)   FORCE=1; shift ;;
        --skip-mm) SKIP_MM=1; shift ;;
        --run-id)
            [[ $# -ge 2 ]] || { echo "Valeur --run-id manquante" >&2; exit 2; }
            RUN_ID="$2"; shift 2 ;;
        *) echo "Option inconnue: $1" >&2; exit 2 ;;
    esac
done

DATASET="/srv/hermes/datasets/$DATASET_ID"
[[ -d "$DATASET" ]] || { echo "[aux] dataset '$DATASET_ID' inexistant" >&2; exit 1; }

PBF="$DATASET/merged.osm.pbf"
[[ -f "$PBF" ]] || { echo "[aux] PBF source manquant: $PBF" >&2; exit 1; }

APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PYTHON="${HERMES_PYTHON:-$APP_DIR/venv/bin/python}"
MM_BINARY="/opt/map-matching-2/map_matching_2.AppImage"
GROUP_SCRIPT="/opt/hermes-api/scripts/group_tunnels.py"

log() { echo "[aux] $*"; }

STATE_DIR="$DATASET/.state"
mkdir -p "$STATE_DIR"
RUN_ID="${RUN_ID:-manual-$(date -u +%Y%m%dT%H%M%SZ)}"
CURRENT_ARTIFACT=""

state_write() {
    local artifact="$1"
    local state="$2"
    local marker="$STATE_DIR/$artifact.json"
    local now started=""
    now="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
    if [[ -f "$marker" ]]; then
        started="$(
            grep -o '"startedAt"[[:space:]]*:[[:space:]]*"[^"]*"' "$marker" 2>/dev/null \
                | head -n1 \
                | sed 's/.*"\([^"]*\)"$/\1/' \
                || true
        )"
    fi
    if [[ "$state" == "building" && -z "$started" ]]; then
        started="$now"
    fi
    local tmp="$marker.tmp"
    if [[ "$state" == "ready" ]]; then
        printf '{"state":"ready","startedAt":"%s","completedAt":"%s","updatedAt":"%s","runId":"%s"}\n' \
            "${started:-$now}" "$now" "$now" "$RUN_ID" >"$tmp"
    elif [[ "$state" == "failed" ]]; then
        printf '{"state":"failed","startedAt":"%s","failedAt":"%s","updatedAt":"%s","runId":"%s","error":"script aux en échec"}\n' \
            "${started:-$now}" "$now" "$now" "$RUN_ID" >"$tmp"
    else
        printf '{"state":"%s","startedAt":"%s","updatedAt":"%s","runId":"%s"}\n' \
            "$state" "${started:-$now}" "$now" "$RUN_ID" >"$tmp"
    fi
    mv "$tmp" "$marker"
}

state_is_ready() {
    local marker="$STATE_DIR/$1.json"
    [[ -f "$marker" ]] && grep -Eq '"state"[[:space:]]*:[[:space:]]*"ready"' "$marker"
}

begin_stage() {
    CURRENT_ARTIFACT="$1"
    state_write "$CURRENT_ARTIFACT" building
}

finish_stage() {
    state_write "$CURRENT_ARTIFACT" ready
    CURRENT_ARTIFACT=""
}

on_error() {
    local rc="$?"
    if [[ -n "${CURRENT_ARTIFACT:-}" ]]; then
        state_write "$CURRENT_ARTIFACT" failed || true
    fi
    echo "[aux] échec à l'étape ${CURRENT_ARTIFACT:-inconnue} (rc=$rc)" >&2
    exit "$rc"
}
trap on_error ERR

# ---------------------------------------------------------------------------
# Étape 0 : normalisation de merged.osm.pbf (tri et dédoublonnage si nécessaire)
# (indispensable : osmium tags-filter / extract échoue sur fichier désordonné
# ou contenant plusieurs versions d'un même objet)
# Idempotent : ne fait rien si le fichier est déjà propre et ordonné.
#
# Le backup merged.osm.pbf.orig est conservé pendant tout le run comme filet
# de sécurité, puis supprimé en fin de script si toutes les étapes ont réussi.
# ---------------------------------------------------------------------------
BACKUP_TO_CLEAN=""
CURRENT_ARTIFACT="pbf"

if ! FILEINFO=$(osmium fileinfo -e "$PBF" 2>&1); then
    echo "[aux] ERREUR: osmium fileinfo a échoué: $FILEINFO" >&2
    state_write pbf failed
    exit 1
else
    HAS_MULTIPLE_VERSIONS=0
    IS_UNORDERED=0
    grep -q 'Multiple versions of same object: yes' <<<"$FILEINFO" \
        && HAS_MULTIPLE_VERSIONS=1
    if ! grep -q 'Objects ordered (by type and id): yes' <<<"$FILEINFO"; then
        IS_UNORDERED=1
    fi

    if [[ $HAS_MULTIPLE_VERSIONS -eq 1 ]] || [[ $IS_UNORDERED -eq 1 ]]; then
        SORTED="$DATASET/merged_sorted.osm.pbf"
        FLAT="$DATASET/merged_flat.osm.pbf"
        BACKUP="$PBF.orig"
        PBF_INPUT="$PBF"
        NORMALIZED=""

        if [[ $IS_UNORDERED -eq 1 ]]; then
            log "tri merged.osm.pbf via osmium sort"
            if ! osmium sort "$PBF_INPUT" -o "$SORTED" --overwrite; then
                rm -f "$SORTED"
                echo "[aux] ERREUR: osmium sort a échoué" >&2
                state_write pbf failed
                exit 1
            fi
            PBF_INPUT="$SORTED"
        fi

        if [[ $HAS_MULTIPLE_VERSIONS -eq 1 ]]; then
            LAST_TS=$(
                awk '/^[[:space:]]*Last:/{print $2; exit}' <<<"$FILEINFO"
            )
            if [[ -z "$LAST_TS" ]]; then
                rm -f "$SORTED"
                echo "[aux] ERREUR: doublons détectés mais timestamp introuvable" >&2
                state_write pbf failed
                exit 1
            fi

            # Dernière timestamp + 1 seconde (rollover géré via epoch UTC).
            LAST_EPOCH=$(date -u -d "$LAST_TS" +%s)
            TARGET_TS=$(
                date -u -d "@$((LAST_EPOCH + 1))" +%Y-%m-%dT%H:%M:%SZ
            )
            log "dédoublonnage merged.osm.pbf via osmium time-filter (last=$LAST_TS, target=$TARGET_TS)"

            if ! osmium time-filter \
                --overwrite -o "$FLAT" "$PBF_INPUT" "$TARGET_TS"; then
                rm -f "$SORTED" "$FLAT"
                echo "[aux] ERREUR: osmium time-filter a échoué" >&2
                state_write pbf failed
                exit 1
            fi
            NORMALIZED="$FLAT"
        else
            NORMALIZED="$SORTED"
        fi

        # Le fichier remplaçant merged.osm.pbf doit être à la fois ordonné et
        # sans versions multiples, sinon les étapes osmium suivantes échouent.
        NORMALIZED_INFO=$(osmium fileinfo -e "$NORMALIZED" 2>&1 || true)
        if ! grep -q 'Objects ordered (by type and id): yes' \
            <<<"$NORMALIZED_INFO" \
            || grep -q 'Multiple versions of same object: yes' \
            <<<"$NORMALIZED_INFO"; then
            rm -f "$SORTED" "$FLAT"
            echo "[aux] ERREUR: normalisation PBF incomplète" >&2
            state_write pbf failed
            exit 1
        fi

        # Backup unique de l'original, puis remplacement atomique.
        if [[ ! -f "$BACKUP" ]]; then
            mv "$PBF" "$BACKUP"
            BACKUP_TO_CLEAN="$BACKUP"
        else
            rm -f "$PBF"
        fi
        mv "$NORMALIZED" "$PBF"
        rm -f "$SORTED"
        log "merged.osm.pbf normalisé (backup: $(basename "$BACKUP"))"
    else
        log "merged.osm.pbf déjà propre et ordonné"
    fi
fi
if ! state_is_ready pbf; then
    state_write pbf ready
fi
CURRENT_ARTIFACT=""

# --- Communes ---
COMMUNES="$DATASET/communes.geojson"
if [[ $FORCE -eq 1 ]] || [[ ! -f "$COMMUNES" ]]; then
    begin_stage communes
    log "extraction communes depuis les PBF régionaux complets..."
    PYTHONPATH="$APP_DIR${PYTHONPATH:+:$PYTHONPATH}" \
        "$PYTHON" -m app.communes_extract "$DATASET_ID" \
        --output "$COMMUNES"
    python3 -m json.tool "$COMMUNES" >/dev/null
    finish_stage
    log "communes.geojson ($(stat -c%s "$COMMUNES") octets)"
else
    python3 -m json.tool "$COMMUNES" >/dev/null
    state_write communes ready
    log "communes.geojson déjà présent (skip)"
fi

# --- Tunnels ---
TUNNELS="$DATASET/tunnels-logiques.json"
if [[ $FORCE -eq 1 ]] || [[ ! -f "$TUNNELS" ]]; then
    begin_stage tunnels
    log "extraction tunnels (tags-filter, opl)..."
    osmium tags-filter "$PBF" w/tunnel -f opl \
        -o "$DATASET/_tunnels.opl" --overwrite
    log "groupement ways connectés..."
    python3 "$GROUP_SCRIPT" "$DATASET/_tunnels.opl" "$TUNNELS.tmp"
    mv "$TUNNELS.tmp" "$TUNNELS"
    chmod 640 "$TUNNELS"
    python3 -c 'import json,sys; data=json.load(open(sys.argv[1])); assert isinstance(data, list)' "$TUNNELS"
    rm -f "$DATASET/_tunnels.opl"
    finish_stage
    log "tunnels-logiques.json ($(stat -c%s "$TUNNELS") octets)"
else
    python3 -c 'import json,sys; data=json.load(open(sys.argv[1])); assert isinstance(data, list)' "$TUNNELS"
    state_write tunnels ready
    log "tunnels-logiques.json déjà présent (skip)"
fi

# --- mm/ ---
if [[ $SKIP_MM -eq 0 ]]; then
    MM_DIR="$DATASET/mm"
    if [[ $FORCE -eq 1 ]] || ! state_is_ready mm || [[ ! -d "$MM_DIR" ]] || [[ -z "$(ls -A "$MM_DIR" 2>/dev/null)" ]]; then
        [[ -x "$MM_BINARY" ]] || { echo "[aux] map_matching_2 absent: $MM_BINARY" >&2; exit 1; }
        begin_stage mm
        log "préparation réseau map-matching (peut prendre 5-15 min)..."
        rm -rf "$MM_DIR"
        mkdir -p "$MM_DIR"
        "$MM_BINARY" --prepare \
            --file "$PBF" \
            --output "$MM_DIR" \
            --simplify osm-aware \
            --verbose
        [[ -n "$(ls -A "$MM_DIR" 2>/dev/null)" ]] || {
            echo "[aux] ERREUR: map_matching_2 n'a produit aucun fichier" >&2
            exit 1
        }
        chmod 750 "$MM_DIR"
        find "$MM_DIR" -type f -exec chmod 640 {} \;
        finish_stage
        log "mm/ prêt ($(du -sh "$MM_DIR" | cut -f1))"
    else
        state_write mm ready
        log "mm/ déjà présent (skip)"
    fi
else
    log "mm/ ignoré (--skip-mm)"
fi

log "préparation aux terminée pour dataset=$DATASET_ID"

# ---------------------------------------------------------------------------
# Nettoyage des backups
# ---------------------------------------------------------------------------
# 1) Backup créé pendant ce run : on le supprime, la reconstruction a été
#    validée et tous les artefacts ont été générés avec succès.
if [[ -n "$BACKUP_TO_CLEAN" ]] && [[ -f "$BACKUP_TO_CLEAN" ]]; then
    rm -f "$BACKUP_TO_CLEAN"
    log "backup $(basename "$BACKUP_TO_CLEAN") supprimé (dédoublonnage validé)"
fi

# 2) Backup orphelin d'un run précédent : si un ancien merged.osm.pbf.orig
#    traîne et que le PBF courant est propre, il n'a plus d'utilité.
if [[ -z "$BACKUP_TO_CLEAN" ]] && [[ -f "$PBF.orig" ]]; then
    if osmium fileinfo -e "$PBF" 2>/dev/null | grep -q 'Multiple versions of same object: no'; then
        rm -f "$PBF.orig"
        log "backup orphelin $(basename "$PBF.orig") supprimé (PBF déjà propre)"
    fi
fi
