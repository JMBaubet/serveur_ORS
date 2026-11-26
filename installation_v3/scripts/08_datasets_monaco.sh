#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# 08_datasets_monaco.sh — Phase 8 : premier dataset de bout en bout (Monaco).
#
# Ce script valide la chaîne complète « from scratch » :
#   1. téléchargement du PBF Monaco depuis Geofabrik (via l'API admin) ;
#   2. construction du dataset (osmium merge → ors-config.yml → graphe ORS) ;
#   3. génération des artefacts auxiliaires (communes, tunnels, mm/) ;
#   4. tests fonctionnels /communes/detect et /tunnels/detect.
#
# Monaco sert de référence : PBF ~700 Ko, build ORS ~15 s, aux ~1 min.
#
# Usage :
#   sudo ./08_datasets_monaco.sh
#   sudo ./08_datasets_monaco.sh --dataset Monaco --region monaco
#   sudo ./08_datasets_monaco.sh --skip-aux --skip-tests
#   sudo ./08_datasets_monaco.sh --skip-region   # PBF déjà téléchargé via /admin/
# ---------------------------------------------------------------------------

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/common.sh
source "$SCRIPT_DIR/lib/common.sh"

DATASET="Monaco"
REGION="monaco"
GEOFABRIK_ID="europe/monaco"
DO_AUX=1
DO_TESTS=1
SKIP_REGION=0
while [[ $# -gt 0 ]]; do
    case "$1" in
        --dataset) DATASET="$2"; shift 2 ;;
        --region) REGION="$2"; shift 2 ;;
        --geofabrik-id) GEOFABRIK_ID="$2"; shift 2 ;;
        --skip-aux) DO_AUX=0; shift ;;
        --skip-tests) DO_TESTS=0; shift ;;
        --skip-region) SKIP_REGION=1; shift ;;
        -h|--help) awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; exit 0 ;;
        *) die "Option inconnue : $1" ;;
    esac
done

require_root
load_env
require_paths /etc/hermes/hermes.conf
start_log "08_datasets_${DATASET}"
banner "Phase 8 — Dataset de référence : ${DATASET}"

CONF=/etc/hermes/hermes.conf
[[ -r "$CONF" ]] || die "$CONF illisible : exécuter la phase 6."
BIND_HOST="${TAILSCALE_IP:-127.0.0.1}"
API="http://${BIND_HOST}:${API_PORT}"
TOKEN="$(grep -E '^ADMIN_TOKEN=' "$CONF" | cut -d= -f2- || true)"
[[ -n "$TOKEN" ]] || die "ADMIN_TOKEN absent de $CONF."

require_cmd curl
require_cmd jq

api_get() { curl -fsS --max-time 30 "$API$1"; }
api_auth_get() {
    curl -fsS --max-time 60 -H "X-Admin-Token: ${TOKEN}" "$API$1"
}
api_post() {
    local path="$1" body="$2"
    curl -sS --max-time 60 -w '\n%{http_code}' \
        -X POST "$API$path" \
        -H "Content-Type: application/json" \
        -H "X-Admin-Token: ${TOKEN}" \
        -d "$body"
}

step "Contrôle de l'API"
if ! wait_http "$API/api/v1/ping" 20 2; then
    die "API injoignable sur $API. Vérifier systemctl status hermes-api."
fi
ok "API joignable : $API"

# ---------------------------------------------------------------------------
# 1. Téléchargement du PBF Monaco
# ---------------------------------------------------------------------------
if [[ "$SKIP_REGION" -eq 1 ]]; then
    PBF="/srv/hermes/pbf/${REGION}.osm.pbf"
    [[ -f "$PBF" ]] || die "PBF absent : $PBF
Télécharger la région via l'IHM /admin/ (token admin, filtre Monaco), ou retirer --skip-region."
    ok "PBF existant utilisé : $PBF"
else
step "Région ${REGION} (Geofabrik ${GEOFABRIK_ID})"
REGIONS_JSON="$(api_get /api/v1/regions || echo '{}')"
if jq -e --arg r "$REGION" 'has($r)' <<<"$REGIONS_JSON" >/dev/null 2>&1; then
    ok "Région déjà présente dans regions.json"
else
    RESP="$(api_post /api/v1/regions "{\"id\":\"${REGION}\",\"geofabrik_id\":\"${GEOFABRIK_ID}\"}")"
    BODY="$(sed '$d' <<<"$RESP")"
    CODE="$(tail -n1 <<<"$RESP")"
    if [[ "$CODE" == "400" ]] && grep -q "introuvable" <<<"$BODY"; then
        warn "Identifiant '${GEOFABRIK_ID}' introuvable ; tentative avec '${REGION}'."
        GEOFABRIK_ID="$REGION"
        RESP="$(api_post /api/v1/regions "{\"id\":\"${REGION}\",\"geofabrik_id\":\"${GEOFABRIK_ID}\"}")"
        BODY="$(sed '$d' <<<"$RESP")"
        CODE="$(tail -n1 <<<"$RESP")"
    fi
    if [[ "$CODE" != "202" && "$CODE" != "409" ]]; then
        err "POST /api/v1/regions → $CODE"
        echo "$BODY" | jq . 2>/dev/null || echo "$BODY"
        die "Ajout de la région impossible."
    fi
    JOB_ID="$(jq -r '.job_id // empty' <<<"$BODY" 2>/dev/null || true)"
    if [[ -n "$JOB_ID" ]]; then
        ok "Téléchargement lancé : job $JOB_ID"
        step "Suivi du téléchargement"
        for i in $(seq 1 120); do
            JOB="$(api_auth_get "/api/v1/regions/downloads/${JOB_ID}")"
            ST="$(jq -r '.status' <<<"$JOB")"
            PCT="$(jq -r '.progress_percent // empty' <<<"$JOB")"
            printf '\r  [%3d] statut=%-16s %s%%   ' "$i" "$ST" "${PCT:-0}"
            case "$ST" in
                done) echo; ok "Téléchargement terminé"; break ;;
                failed|cancelled|interrupted)
                    echo
                    jq -r '.error // .message // empty' <<<"$JOB" || true
                    die "Téléchargement en échec ($ST)."
                    ;;
            esac
            sleep 5
        done
        echo
    else
        ok "Région déjà en cours ou déjà présente (HTTP $CODE)"
    fi
fi

api_auth_get /api/v1/regions | jq --arg r "$REGION" '.[$r] // empty' || true
fi

# ---------------------------------------------------------------------------
# 2. Construction du dataset
# ---------------------------------------------------------------------------
step "Dataset ${DATASET}"
DATASET_JSON="$(api_get "/api/v1/datasets/${DATASET}" 2>/dev/null || echo '{}')"
EXISTING_STATE="$(jq -r '.state // empty' <<<"$DATASET_JSON" 2>/dev/null || true)"
EXISTING_STATUS="$(jq -r '.status // empty' <<<"$DATASET_JSON" 2>/dev/null || true)"
EXISTING_ORS_STATE="$(jq -r '.artifacts.ors.state // empty' <<<"$DATASET_JSON" 2>/dev/null || true)"

if [[ "$EXISTING_ORS_STATE" == "ready" ]]; then
    ok "Graphe ORS déjà prêt : ${DATASET} (dataset state=${EXISTING_STATE:-inconnu})"
elif [[ "$EXISTING_STATE" == "initializing" || "$EXISTING_STATE" == "building" ]]; then
    ok "Dataset déjà en construction : ${DATASET} (state=${EXISTING_STATE})"
else
    if [[ "$EXISTING_STATE" == "unavailable" || "$EXISTING_STATUS" == "failed" ]]; then
        warn "Dataset ${DATASET} indisponible : suppression puis reconstruction."
        curl -sS -X DELETE "$API/api/v1/datasets/${DATASET}" >/dev/null || true
    fi
    RESP="$(api_post /api/v1/datasets "{\"name\":\"${DATASET}\",\"regions\":[\"${REGION}\"]}")"
    BODY="$(sed '$d' <<<"$RESP")"
    CODE="$(tail -n1 <<<"$RESP")"
    if [[ "$CODE" != "202" && "$CODE" != "409" ]]; then
        err "POST /api/v1/datasets → $CODE"
        echo "$BODY" | jq . 2>/dev/null || echo "$BODY"
        die "Création du dataset impossible."
    fi
    ok "Construction lancée (HTTP $CODE)"
fi

step "Suivi de la construction ORS (jusqu'à 30 min)"
ORS_READY=0
for i in $(seq 1 180); do
    D="$(api_get "/api/v1/datasets/${DATASET}" 2>/dev/null || echo '{}')"
    ST="$(jq -r '.state // "inconnu"' <<<"$D")"
    PBF_STATE="$(jq -r '.artifacts.pbf.state // "inconnu"' <<<"$D")"
    ORS_STATE="$(jq -r '.artifacts.ors.state // "inconnu"' <<<"$D")"
    printf '\r  [%3d] state=%-18s pbf=%-8s ors=%-8s   ' \
        "$i" "$ST" "$PBF_STATE" "$ORS_STATE"
    if [[ "$ORS_STATE" == "ready" ]]; then
        echo
        ok "Graphe ORS prêt : ${DATASET}"
        ORS_READY=1
        break
    fi
    if [[ "$ST" == "unavailable" || "$PBF_STATE" == "failed" || "$ORS_STATE" == "failed" ]]; then
        echo
        jq -r '.last_log_tail // "aucun détail"' <<<"$D" || true
        die "Construction du dataset en échec."
    fi
    sleep 10
done
(( ORS_READY == 1 )) || die "Timeout de construction ORS."
echo

# ---------------------------------------------------------------------------
# 3. Artefacts auxiliaires
# ---------------------------------------------------------------------------
if [[ "$DO_AUX" -eq 1 ]]; then
    step "Artefacts auxiliaires (communes, tunnels, mm/)"
    AUX="$(api_get "/api/v1/datasets/${DATASET}/aux")"
    if jq -e '
        .preparing == false
        and .communes.state == "ready"
        and .tunnels.state == "ready"
        and .mm.state == "ready"
    ' \
        <<<"$AUX" >/dev/null 2>&1; then
        ok "Artefacts auxiliaires déjà prêts"
    else
        RESP="$(api_post "/api/v1/datasets/${DATASET}/aux/prepare" '{"force":false}')"
        BODY="$(sed '$d' <<<"$RESP")"
        CODE="$(tail -n1 <<<"$RESP")"
        if [[ "$CODE" != "200" && "$CODE" != "202" && "$CODE" != "409" ]]; then
            err "POST /aux/prepare → $CODE"
            echo "$BODY" | jq . 2>/dev/null || echo "$BODY"
            die "Préparation aux impossible."
        fi
        AUX_STATUS="$(jq -r '.status // empty' <<<"$BODY" 2>/dev/null || true)"
        case "$AUX_STATUS" in
            preparing|already_preparing)
                ok "Préparation aux : $AUX_STATUS (HTTP $CODE)" ;;
            *)
                ok "Préparation aux lancée (HTTP $CODE)" ;;
        esac

        for i in $(seq 1 180); do
            AUX="$(api_get "/api/v1/datasets/${DATASET}/aux")"
            PREP="$(jq -r '.preparing' <<<"$AUX")"
            printf '\r  [%3d] preparing=%-5s communes=%-7s tunnels=%-7s mm=%-7s   ' \
                "$i" "$PREP" \
                "$(jq -r '.communes.state // "pending"' <<<"$AUX")" \
                "$(jq -r '.tunnels.state // "pending"' <<<"$AUX")" \
                "$(jq -r '.mm.state // "pending"' <<<"$AUX")"
            [[ "$PREP" == "false" ]] && { echo; break; }
            sleep 10
        done
        echo
        if jq -e '.lastError != null' <<<"$AUX" >/dev/null 2>&1; then
            jq -r '.lastError' <<<"$AUX"
            die "Préparation aux en échec."
        fi
        if ! jq -e '
            .communes.state == "ready"
            and .tunnels.state == "ready"
            and .mm.state == "ready"
        ' <<<"$AUX" >/dev/null 2>&1; then
            jq '{communes, tunnels, mm, preparing, lastError}' <<<"$AUX"
            die "Artefacts auxiliaires incomplets."
        fi
        jq '{communes, tunnels, mm, preparing, lastError}' <<<"$AUX"
    fi
else
    warn "Artefacts aux ignorés (--skip-aux)"
fi

# ---------------------------------------------------------------------------
# 4. Tests fonctionnels
# ---------------------------------------------------------------------------
if [[ "$DO_TESTS" -eq 1 ]]; then
    step "ORS health"
    if curl -fsS --max-time 5 http://127.0.0.1:8002/ors/v2/health; then
        echo; ok "ORS ready"
    else
        warn "ORS health indisponible (l'instance est peut-être arrêtée)."
    fi

    step "Test communes/detect (Monaco)"
    CResp="$(curl -sS --max-time 60 -w '\n%{http_code}' \
        -X POST "$API/api/v1/communes/detect" \
        -H "Content-Type: application/json" \
        -d "{\"traceId\":\"t-monaco\",\"datasetId\":\"${DATASET}\",\"points\":[[7.4200,43.7300],[7.4250,43.7350],[7.4300,43.7400]]}")"
    CBody="$(sed '$d' <<<"$CResp")"
    CCode="$(tail -n1 <<<"$CResp")"
    if [[ "$CCode" == "200" ]]; then
        ok "communes/detect → 200"
        jq '.passages | length' <<<"$CBody" 2>/dev/null | sed 's/^/  passages : /' || true
    else
        warn "communes/detect → $CCode"
        echo "$CBody" | head -c 500; echo
    fi

    step "Test tunnels/detect (Monaco)"
    TResp="$(curl -sS --max-time 120 -w '\n%{http_code}' \
        -X POST "$API/api/v1/tunnels/detect" \
        -H "Content-Type: application/json" \
        -d "{\"traceId\":\"t-monaco\",\"datasetId\":\"${DATASET}\",\"points\":[[7.4201,43.7382],[7.4215,43.7390],[7.4230,43.7399]]}")"
    TBody="$(sed '$d' <<<"$TResp")"
    TCode="$(tail -n1 <<<"$TResp")"
    if [[ "$TCode" == "200" ]]; then
        ok "tunnels/detect → 200"
        jq '.tunnels | length' <<<"$TBody" 2>/dev/null | sed 's/^/  tunnels : /' || true
    else
        warn "tunnels/detect → $TCode"
        echo "$TBody" | head -c 500; echo
    fi

    step "Instances ORS"
    api_get /api/v1/instances | jq .
fi

step "Synthèse"
echo "  Dataset : ${DATASET} (région ${REGION})"
echo "  API     : ${API}"
echo "  IHM     : ${API}/admin/"
echo "  Logs    : /srv/hermes/logs/${DATASET}.log"
echo "  ORS     : sudo journalctl -u ors@${DATASET}.service -f"
ok "Phase 8 terminée."
printf '\nProchaine étape : sudo %s/09_validation.sh\n' "$SCRIPT_DIR"
