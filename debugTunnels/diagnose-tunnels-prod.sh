#!/usr/bin/env bash
# Diagnostic non destructif de la détection tunnels sur Hermes.
#
# Usage :
#   sudo DATASET_ID=EB-Pyrenees ./diagnose-tunnels-prod.sh
#
# Variables optionnelles :
#   HERMES_API_URL          défaut : http://100.118.62.10:9000
#   HERMES_API_DIR          défaut : /opt/hermes-api
#   HERMES_DATASETS_DIR     défaut : /srv/hermes/datasets
#   TUNNEL_MIN_LENGTH_M     défaut : 25
#
# Le script :
#   1. vérifie l'index, les quatre ways LUZ et le réseau mm/ ;
#   2. extrait la géométrie réelle de ces ways depuis le PBF ;
#   3. appelle POST /tunnels/detect avec un passage synthétique sur chaque way ;
#   4. indique si le serveur détecte les tunnels.
set -Eeuo pipefail
IFS=$'\n\t'

DATASET_ID="${DATASET_ID:-EB-Pyrenees}"
API_URL="${HERMES_API_URL:-http://100.118.62.10:9000}"
API_URL="${API_URL%/}"
HERMES_DIR="${HERMES_API_DIR:-/opt/hermes-api}"
DATASETS_DIR="${HERMES_DATASETS_DIR:-/srv/hermes/datasets}"
MIN_LENGTH_M="${TUNNEL_MIN_LENGTH_M:-25}"

DATASET_DIR="$DATASETS_DIR/$DATASET_ID"
PBF="$DATASET_DIR/merged.osm.pbf"
INDEX_PATH="$DATASET_DIR/tunnels-logiques.json"
MM_DIR="$DATASET_DIR/mm"
PYTHON="$HERMES_DIR/venv/bin/python"

if [[ ! -x "$PYTHON" ]]; then
    PYTHON="$(command -v python3)"
fi

for path in "$PBF" "$INDEX_PATH"; do
    [[ -f "$path" ]] || { echo "Fichier absent: $path" >&2; exit 1; }
done
[[ -d "$MM_DIR" ]] || { echo "Répertoire absent: $MM_DIR" >&2; exit 1; }
command -v osmium >/dev/null || { echo "osmium introuvable." >&2; exit 1; }

WORK_DIR="$(mktemp -d)"
trap 'rm -rf "$WORK_DIR"' EXIT

echo "[1/4] Vérification de l'index"
"$PYTHON" - "$INDEX_PATH" <<'PY'
import json
import sys

wanted = {"153784143", "153784144", "153784146", "153833872"}
groups = json.load(open(sys.argv[1], encoding="utf-8"))
indexed = {
    way_id
    for group in groups
    for way_id in group.get("wayIds", [])
}
missing = wanted - indexed
if missing:
    raise SystemExit(f"Ways absentes de l'index: {sorted(missing)}")
print(f"{len(groups)} groupes, quatre ways LUZ présentes.")
PY

echo "[2/4] Vérification du réseau map-matching"
mm_count="$(find "$MM_DIR" -type f | wc -l)"
if (( mm_count == 0 )); then
    echo "$MM_DIR ne contient aucun fichier." >&2
    exit 1
fi
echo "$mm_count fichier(s) dans $MM_DIR."

echo "[3/4] Extraction de la géométrie OSM"
osmium getid -r "$PBF" \
    w153784143,w153784144,w153784146,w153833872 \
    -f opl -o "$WORK_DIR/luz-ways.opl" --overwrite

echo "[4/4] Appels directs à POST /tunnels/detect"
"$PYTHON" - \
    "$WORK_DIR/luz-ways.opl" \
    "$API_URL" \
    "$DATASET_ID" \
    "$MIN_LENGTH_M" <<'PY'
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

opl_path = Path(sys.argv[1])
api_url = sys.argv[2].rstrip("/")
dataset_id = sys.argv[3]
min_length_m = float(sys.argv[4])
wanted = {153784143, 153784144, 153784146, 153833872}

nodes = {}
ways = {}
for line in opl_path.read_text(encoding="utf-8").splitlines():
    fields = line.split()
    if not fields:
        continue
    if fields[0].startswith("n"):
        try:
            node_id = int(fields[0][1:])
        except ValueError:
            continue
        x = y = None
        for field in fields[1:]:
            if field.startswith("x"):
                x = float(field[1:])
            elif field.startswith("y"):
                y = float(field[1:])
        if x is not None and y is not None:
            nodes[node_id] = [x, y]
    elif fields[0].startswith("w"):
        try:
            way_id = int(fields[0][1:])
        except ValueError:
            continue
        refs = []
        for field in fields[1:]:
            if field.startswith("N"):
                refs = [
                    int(node[1:])
                    for node in field[1:].split(",")
                    if node.startswith("n")
                ]
        ways[way_id] = refs

missing_ways = wanted - ways.keys()
if missing_ways:
    raise SystemExit(f"Géométries OSM absentes: {sorted(missing_ways)}")

detected_total = 0
http_successes = 0
for way_id in sorted(wanted):
    points = [nodes[ref] for ref in ways[way_id] if ref in nodes]
    if len(points) < 2:
        print(f"way {way_id}: géométrie insuffisante ({len(points)} point(s))")
        continue

    payload = {
        "traceId": f"diag-luz-{way_id}",
        "datasetId": dataset_id,
        "points": points,
        "params": {"minLengthM": min_length_m},
    }
    request = urllib.request.Request(
        f"{api_url}/api/v1/tunnels/detect",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            body = json.load(response)
    except urllib.error.HTTPError as exc:
        message = exc.read().decode("utf-8", errors="replace")[:500]
        print(f"way {way_id}: HTTP {exc.code} {message}")
        continue
    except Exception as exc:
        print(f"way {way_id}: erreur API {type(exc).__name__}: {exc}")
        continue

    http_successes += 1
    tunnels = body.get("tunnels", [])
    detected_total += len(tunnels)
    if tunnels:
        details = ", ".join(
            f"{item.get('groupId')}={item.get('lengthM')}m"
            for item in tunnels
        )
        print(f"way {way_id}: {len(tunnels)} détection(s) [{details}]")
    else:
        print(f"way {way_id}: HTTP 200 mais tunnels=[]")

if detected_total:
    print(
        f"\nRÉSULTAT : serveur opérationnel, {detected_total} détection(s) "
        f"sur {http_successes}/4 appels HTTP réussis."
    )
    raise SystemExit(0)

if http_successes:
    print(
        "\nRÉSULTAT : API joignable mais aucune détection. "
        "Contrôler les logs hermes-api/map_matching_2."
    )
    raise SystemExit(2)

print("\nRÉSULTAT : API tunnels inaccessible ou en erreur.")
raise SystemExit(3)
PY
