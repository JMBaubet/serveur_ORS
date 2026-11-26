#!/usr/bin/env bash
# Diagnostic interne de app/tunnels.py sur Hermes.
#
# Usage :
#   sudo DATASET_ID=EB-Pyrenees ./inspect-app-detection-prod.sh
set -Eeuo pipefail
IFS=$'\n\t'

DATASET_ID="${DATASET_ID:-EB-Pyrenees}"
HERMES_DIR="${HERMES_API_DIR:-/opt/hermes-api}"
DATASETS_DIR="${HERMES_DATASETS_DIR:-/srv/hermes/datasets}"
DATASET_DIR="$DATASETS_DIR/$DATASET_ID"
PBF="$DATASET_DIR/merged.osm.pbf"
MM_DIR="$DATASET_DIR/mm"
INDEX_PATH="$DATASET_DIR/tunnels-logiques.json"
PYTHON="$HERMES_DIR/venv/bin/python"
WORK_DIR="$(mktemp -d)"
trap 'rm -rf "$WORK_DIR"' EXIT

echo "[1/3] Service actif"
systemctl --no-pager show hermes-api \
    -p ActiveState -p SubState -p MainPID \
    -p WorkingDirectory -p ExecStart
main_pid="$(systemctl --no-pager show hermes-api -p MainPID --value)"
if [[ "$main_pid" =~ ^[0-9]+$ && "$main_pid" -gt 0 ]]; then
    ps -fp "$main_pid"
fi

echo "[2/3] Extraction des géométries LUZ"
osmium getid -r "$PBF" \
    w153784143,w153784144,w153784146,w153833872 \
    -f opl -o "$WORK_DIR/luz-ways.opl" --overwrite

echo "[3/3] Exécution interne de app.tunnels"
(
    cd "$HERMES_DIR"
    PYTHONDONTWRITEBYTECODE=1 "$PYTHON" - \
        "$WORK_DIR/luz-ways.opl" \
        "$MM_DIR" \
        "$INDEX_PATH" \
        "$DATASET_ID" <<'PY'
import inspect
import json
import sys
import tempfile
from pathlib import Path

from app import tunnels
from shapely.geometry import LineString

opl_path = Path(sys.argv[1])
mm_dir = Path(sys.argv[2])
index_path = Path(sys.argv[3])
dataset_id = sys.argv[4]

print("module :", tunnels.__file__)
print("mtime  :", tunnels.__file__ and Path(tunnels.__file__).stat().st_mtime)
source = inspect.getsource(tunnels._run_map_matching)
for line in source.splitlines():
    if "is_result" in line:
        print("filtre :", line.strip())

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
            nodes[int(fields[0][1:])] = [x, y]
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

index = tunnels.TunnelIndex.from_json(index_path)
print("index :", index.count, "groupes")

for way_id in (153784143, 153784144, 153784146, 153833872):
    point_ids = ways[way_id]
    points = [nodes[node_id] for node_id in point_ids]
    print(f"\n--- way {way_id}: {len(points)} points ---")

    with tempfile.TemporaryDirectory(prefix="hermes-diag-") as tmp:
        candidates = tunnels._run_map_matching(points, mm_dir, Path(tmp))

    print("candidats retenus :", len(candidates))
    for candidate in candidates:
        print(
            " ",
            candidate["edge_id"],
            "set=", candidate.get("set_index"),
            candidate["lon"],
            candidate["lat"],
            "index=", candidate["edge_id"] in index.by_way,
        )

    line = LineString([(lon, lat) for lon, lat in points])
    offsets_km = tunnels._cumulative_km(points)
    total_km = offsets_km[-1]
    print(f"longueur trace={total_km:.3f}km")
    occurrences = tunnels._tunnel_occurrences(
        candidates, index, line, offsets_km,
    )
    print("occurrences :", len(occurrences))
    for occurrence in occurrences:
        kms = occurrence["kms"]
        length_m = (max(kms) - min(kms)) * 1000
        print(
            " ",
            occurrence["group"]["groupId"],
            f"start={min(kms):.3f}",
            f"end={max(kms):.3f}",
            f"length={length_m:.1f}m",
        )

    detected = tunnels.detect(
        points,
        dataset_id,
        index,
        tunnels.TunnelParams(minLengthM=0),
    )
    print("résultat detect(minLengthM=0) :", json.dumps(detected, indent=2))
PY
)
