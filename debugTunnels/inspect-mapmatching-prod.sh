#!/usr/bin/env bash
# Diagnostic interne map_matching_2 pour les tunnels LUZ.
#
# Usage :
#   sudo DATASET_ID=EB-Pyrenees ./inspect-mapmatching-prod.sh
set -Eeuo pipefail
IFS=$'\n\t'

DATASET_ID="${DATASET_ID:-EB-Pyrenees}"
HERMES_DIR="${HERMES_API_DIR:-/opt/hermes-api}"
DATASETS_DIR="${HERMES_DATASETS_DIR:-/srv/hermes/datasets}"
MM_BINARY="${MM_BINARY:-/opt/map-matching-2/map_matching_2.AppImage}"
DATASET_DIR="$DATASETS_DIR/$DATASET_ID"
PBF="$DATASET_DIR/merged.osm.pbf"
MM_DIR="$DATASET_DIR/mm"
INDEX_PATH="$DATASET_DIR/tunnels-logiques.json"
PYTHON="$HERMES_DIR/venv/bin/python"

if [[ ! -x "$PYTHON" ]]; then
    PYTHON="$(command -v python3)"
fi

for path in "$PBF" "$INDEX_PATH" "$MM_BINARY"; do
    [[ -f "$path" ]] || { echo "Fichier absent: $path" >&2; exit 1; }
done
[[ -d "$MM_DIR" ]] || { echo "Répertoire absent: $MM_DIR" >&2; exit 1; }
command -v osmium >/dev/null || { echo "osmium introuvable." >&2; exit 1; }

WORK_DIR="$(mktemp -d)"
trap 'rm -rf "$WORK_DIR"' EXIT

echo "[1/4] Extraction des géométries LUZ"
osmium getid -r "$PBF" \
    w153784143,w153784144,w153784146,w153833872 \
    -f opl -o "$WORK_DIR/luz-ways.opl" --overwrite

echo "[2/4] Construction de tracks.csv"
"$PYTHON" - "$WORK_DIR/luz-ways.opl" "$WORK_DIR/tracks.csv" <<'PY'
import csv
import sys
from pathlib import Path

opl_path = Path(sys.argv[1])
output_path = Path(sys.argv[2])
nodes = {}
ways = {}
for line in opl_path.read_text(encoding="utf-8").splitlines():
    fields = line.split()
    if not fields:
        continue
    if fields[0].startswith("n"):
        x = y = None
        for field in fields[1:]:
            if field.startswith("x"):
                x = float(field[1:])
            elif field.startswith("y"):
                y = float(field[1:])
        if x is not None and y is not None:
            nodes[int(fields[0][1:])] = (x, y)
    elif fields[0].startswith("w"):
        refs = []
        for field in fields[1:]:
            if field.startswith("N"):
                refs = [
                    int(node[1:])
                    for node in field[1:].split(",")
                    if node.startswith("n")
                ]
        ways[int(fields[0][1:])] = refs

with output_path.open("w", encoding="utf-8", newline="") as handle:
    writer = csv.writer(handle)
    writer.writerow(["id", "lon", "lat"])
    for way_id in sorted(ways):
        for node_id in ways[way_id]:
            lon, lat = nodes[node_id]
            writer.writerow([way_id, lon, lat])
print(f"{len(ways)} tracks, {sum(len(refs) for refs in ways.values())} points")
PY

echo "[3/4] Exécution de map_matching_2 --match"
set +e
"$MM_BINARY" --match \
    --input "$MM_DIR" \
    --tracks "$WORK_DIR/tracks.csv" \
    --output "$WORK_DIR" \
    --filename matches.csv \
    --x lon --y lat \
    --columns id,aborted \
    --candidates candidates.csv \
    --candidates-columns id,edge_id,projection,is_result \
    >"$WORK_DIR/mm.stdout" 2>"$WORK_DIR/mm.stderr"
MM_RC=$?
set -e

echo "Code retour map_matching_2 : $MM_RC"
if [[ -s "$WORK_DIR/mm.stdout" ]]; then
    echo "--- stdout ---"
    tail -n 80 "$WORK_DIR/mm.stdout"
fi
if [[ -s "$WORK_DIR/mm.stderr" ]]; then
    echo "--- stderr ---"
    tail -n 120 "$WORK_DIR/mm.stderr"
fi

for artifact in matches.csv candidates.csv; do
    [[ -f "$WORK_DIR/$artifact" ]] || {
        echo "Artefact manquant: $artifact" >&2
        exit 1
    }
done

echo "[4/4] Analyse des identifiants et résultats"
"$PYTHON" - \
    "$WORK_DIR/matches.csv" \
    "$WORK_DIR/candidates.csv" \
    "$INDEX_PATH" <<'PY'
import csv
import json
import sys

wanted = {
    "153784143", "153784144", "153784146", "153833872",
}

print("--- matches.csv ---")
with open(sys.argv[1], encoding="utf-8", newline="") as handle:
    matches = list(csv.DictReader(handle))
for row in matches:
    print(row)
if not matches:
    print("(aucune ligne)")

with open(sys.argv[2], encoding="utf-8", newline="") as handle:
    reader = csv.DictReader(handle)
    print("Colonnes candidates :", reader.fieldnames)
    candidates = list(reader)

print(f"Candidats : {len(candidates)}")
is_result_values = {}
edge_ids = set()
for row in candidates:
    value = (row.get("is_result") or "")
    is_result_values[value] = is_result_values.get(value, 0) + 1
    edge_id = (row.get("edge_id") or "").strip()
    if edge_id:
        edge_ids.add(edge_id)

print("--- candidates.csv complet ---")
for row in candidates:
    print(row)

print("Valeurs is_result :", is_result_values)
print(f"Edge IDs distincts : {len(edge_ids)}")
for edge_id in sorted(edge_ids)[:100]:
    wanted_inside = sorted(wid for wid in wanted if wid in edge_id)
    suffix = f"  <-- contient {wanted_inside}" if wanted_inside else ""
    print(f"  {edge_id}{suffix}")
if len(edge_ids) > 100:
    print(f"  ... {len(edge_ids) - 100} autres")

groups = json.load(open(sys.argv[3], encoding="utf-8"))
indexed = {
    way_id
    for group in groups
    for way_id in group.get("wayIds", [])
}
raw_hits = wanted & edge_ids
prefixed_hits = {
    way_id for way_id in wanted if f"w{way_id}" in edge_ids
}
substring_hits = {
    edge_id for edge_id in edge_ids if any(wid in edge_id for wid in wanted)
}

print("--- correspondances ---")
print("Intersection exacte wanted/edge_id :", sorted(raw_hits))
print("Intersection avec préfixe w :", sorted(prefixed_hits))
print("Edge IDs contenant une way LUZ :", sorted(substring_hits))
print("Ways LUZ dans l'index :", sorted(wanted & indexed))

if not candidates:
    print("CONCLUSION : map_matching_2 ne produit aucun candidat.")
elif substring_hits and not raw_hits:
    print(
        "CONCLUSION : les edge_id contiennent les ways OSM mais dans un "
        "format différent du lookup exact de TunnelIndex."
    )
elif raw_hits and not any(
    row.get("is_result", "").strip().lower() in {"true", "1"}
    and (row.get("edge_id") or "").strip() in raw_hits
    for row in candidates
):
    print(
        "CONCLUSION : les ways sont candidates mais aucune ligne retenue "
        "n'a un edge_id LUZ avec is_result=true."
    )
else:
    print(
        "CONCLUSION : les candidats sont exploitables avec is_result=true/1."
    )
PY

echo
echo "--- logs récents hermes-api ---"
journalctl -u hermes-api --since "-15 min" --no-pager 2>/dev/null \
    | grep -E "tunnels|map_matching|aux" \
    | tail -n 120 || true
