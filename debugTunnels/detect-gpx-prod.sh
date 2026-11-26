#!/usr/bin/env bash
# Rejoue un fichier GPX contre l'API tunnels Hermes.
#
# Usage :
#   ./detect-gpx-prod.sh "/chemin/2022 LUZ 130.gpx"
#
# Variables optionnelles :
#   HERMES_API_URL       défaut : http://100.118.62.10:9000
#   DATASET_ID           défaut : EB-Pyrenees
#   TUNNEL_MIN_LENGTH_M  défaut : 25
set -Eeuo pipefail

GPX_PATH="${1:-}"
if [[ -z "$GPX_PATH" || ! -f "$GPX_PATH" ]]; then
    echo "Usage: $0 /chemin/trace.gpx" >&2
    exit 2
fi

API_URL="${HERMES_API_URL:-http://100.118.62.10:9000}"
API_URL="${API_URL%/}"
DATASET_ID="${DATASET_ID:-EB-Pyrenees}"
MIN_LENGTH_M="${TUNNEL_MIN_LENGTH_M:-25}"
PYTHON="${PYTHON:-python3}"

"$PYTHON" - "$GPX_PATH" "$API_URL" "$DATASET_ID" "$MIN_LENGTH_M" <<'PY'
import json
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

gpx_path = Path(sys.argv[1])
api_url = sys.argv[2].rstrip("/")
dataset_id = sys.argv[3]
min_length_m = float(sys.argv[4])

root = ET.parse(gpx_path).getroot()


def find_points(tag):
    return [
        element
        for element in root.iter()
        if element.tag.rsplit("}", 1)[-1] == tag
    ]


raw_points = find_points("trkpt") or find_points("rtept")
if not raw_points:
    raise SystemExit("Aucun point track/route trouvé dans le GPX.")

points = [
    [float(point.attrib["lon"]), float(point.attrib["lat"])]
    for point in raw_points
]
payload = {
    "traceId": gpx_path.stem,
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

print(
    f"GPX : {gpx_path} ({len(points)} points), "
    f"minLengthM={min_length_m:g}"
)
try:
    with urllib.request.urlopen(request, timeout=180) as response:
        result = json.load(response)
except urllib.error.HTTPError as exc:
    body = exc.read().decode("utf-8", errors="replace")
    raise SystemExit(f"HTTP {exc.code}: {body[:1000]}")
except Exception as exc:
    raise SystemExit(f"Erreur API {type(exc).__name__}: {exc}")

tunnels = result.get("tunnels", [])
print(f"Détections : {len(tunnels)}")
for index, tunnel in enumerate(tunnels, start=1):
    print(
        f"{index:02d}. {tunnel.get('groupId')} "
        f"{tunnel.get('name') or ''} "
        f"start={tunnel.get('startKm')}km "
        f"end={tunnel.get('endKm')}km "
        f"length={tunnel.get('lengthM')}m "
        f"ways={','.join(tunnel.get('wayIds', []))}"
    )
PY
