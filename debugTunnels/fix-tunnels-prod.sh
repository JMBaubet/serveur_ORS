#!/usr/bin/env bash
# Correctif tunnels pour une machine Hermes de développement/intégration.
#
# Usage :
#   sudo DATASET_ID=EB-Pyrenees ./fix-tunnels-prod.sh
#
# Variables optionnelles :
#   HERMES_API_URL          défaut : http://100.118.62.10:9000
#   HERMES_API_DIR          défaut : /opt/hermes-api
#   HERMES_DATASETS_DIR     défaut : /srv/hermes/datasets
#   HERMES_BACKUP_DIR       défaut : /var/backups/hermes-api
#   HERMES_SERVICE          défaut : hermes-api
#   HERMES_ADMIN_TOKEN      jeton envoyé dans X-Admin-Token s'il est défini
#   AUX_TIMEOUT_SECONDS     défaut : 2400
#
# Options :
#   --skip-prepare   applique et valide le code sans reconstruire le dataset
#   --skip-restart   ne redémarre pas hermes-api
#   --help
set -Eeuo pipefail
IFS=$'\n\t'

DATASET_ID="${DATASET_ID:-EB-Pyrenees}"
API_URL="${HERMES_API_URL:-http://100.118.62.10:9000}"
API_URL="${API_URL%/}"
HERMES_DIR="${HERMES_API_DIR:-/opt/hermes-api}"
DATASETS_DIR="${HERMES_DATASETS_DIR:-/srv/hermes/datasets}"
BACKUP_ROOT="${HERMES_BACKUP_DIR:-/var/backups/hermes-api}"
SERVICE="${HERMES_SERVICE:-hermes-api}"
AUX_TIMEOUT_SECONDS="${AUX_TIMEOUT_SECONDS:-2400}"

SKIP_PREPARE=0
SKIP_RESTART=0

usage() {
    sed -n '2,19p' "$0" | sed 's/^# \{0,1\}//'
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --skip-prepare) SKIP_PREPARE=1; shift ;;
        --skip-restart) SKIP_RESTART=1; shift ;;
        --help|-h) usage; exit 0 ;;
        *) echo "Option inconnue: $1" >&2; usage >&2; exit 2 ;;
    esac
done

if [[ ${EUID:-$(id -u)} -ne 0 ]]; then
    echo "Ce script doit être exécuté avec sudo/root." >&2
    exit 1
fi

PREPARE_SCRIPT="$HERMES_DIR/scripts/hermes-prepare-aux.sh"
GROUP_SCRIPT="$HERMES_DIR/scripts/group_tunnels.py"
TUNNELS_APP="$HERMES_DIR/app/tunnels.py"
VENV_PYTHON="$HERMES_DIR/venv/bin/python"
INDEX_PATH="$DATASETS_DIR/$DATASET_ID/tunnels-logiques.json"

for path in "$PREPARE_SCRIPT" "$GROUP_SCRIPT" "$TUNNELS_APP"; do
    [[ -f "$path" ]] || { echo "Fichier introuvable: $path" >&2; exit 1; }
done

PYTHON="$VENV_PYTHON"
if [[ ! -x "$PYTHON" ]]; then
    PYTHON="$(command -v python3)"
fi

command -v curl >/dev/null || { echo "curl introuvable." >&2; exit 1; }
command -v osmium >/dev/null || { echo "osmium introuvable." >&2; exit 1; }

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
BACKUP_DIR="$BACKUP_ROOT/tunnels-fix-$STAMP"
install -d -m 0700 "$BACKUP_ROOT" "$BACKUP_DIR"
cp -a "$PREPARE_SCRIPT" "$GROUP_SCRIPT" "$TUNNELS_APP" "$BACKUP_DIR/"
if [[ -f "$INDEX_PATH" ]]; then
    cp -a "$INDEX_PATH" "$BACKUP_DIR/tunnels-logiques.json"
fi

echo "[1/6] Sauvegarde : $BACKUP_DIR"

echo "[2/6] Application des correctifs dans $HERMES_DIR"
python3 - "$HERMES_DIR" <<'PY'
import os
import stat
import sys
import tempfile
from pathlib import Path

root = Path(sys.argv[1])
prepare_path = root / "scripts" / "hermes-prepare-aux.sh"
group_path = root / "scripts" / "group_tunnels.py"
app_path = root / "app" / "tunnels.py"


def read(path):
    return path.read_text(encoding="utf-8")


def replace_once(text, old, new, label):
    if new in text and old not in text:
        return text
    count = text.count(old)
    if count != 1:
        raise SystemExit(
            f"{label}: bloc attendu trouvé {count} fois. "
            "Le fichier diffère de la version prise en charge."
        )
    return text.replace(old, new, 1)


prepare = read(prepare_path)
prepare = replace_once(
    prepare,
    'osmium tags-filter "$PBF" w/tunnel=yes,highway -f opl \\',
    'osmium tags-filter "$PBF" w/tunnel -f opl \\',
    "filtre osmium",
)

group = read(group_path)
group = replace_once(
    group,
    "    osmium tags-filter <pbf> w/tunnel=yes,highway -f opl -o /tmp/tunnels.opl",
    "    osmium tags-filter <pbf> w/tunnel -f opl -o /tmp/tunnels.opl",
    "docstring group_tunnels",
)
old_group_filter = """\
            way_id, nodes, tags = parsed
            ways[way_id] = {"nodes": nodes, "tags": tags}
"""
new_group_filter = """\
            way_id, nodes, tags = parsed
            tunnel = tags.get("tunnel")
            if "highway" not in tags or tunnel in (None, "", "no"):
                continue
            ways[way_id] = {"nodes": nodes, "tags": tags}
"""
group = replace_once(
    group, old_group_filter, new_group_filter, "filtre tunnels routiers",
)

app = read(app_path)
old_helper = """\
def _tunnel_occurrences(
    candidates: list[dict],
    index: TunnelIndex,
    line: LineString,
    total_km: float,
) -> list[dict]:
    \"\"\"Regroupe les candidats en passages de tunnels consécutifs.

    Un même tunnel logique peut être traversé plusieurs fois. Il ne faut donc
    pas regrouper toutes ses positions : un candidat hors tunnel ferme le
    passage courant, et un changement de groupe en ouvre un nouveau.
    \"\"\"
    occurrences: list[dict] = []
    current: Optional[dict] = None

    for cand in candidates:
        group = index.by_way.get(cand["edge_id"])
        if group is None:
            current = None
            continue

        gid = group["groupId"]
        if current is None or current["group"]["groupId"] != gid:
            current = {"group": group, "kms": []}
            occurrences.append(current)

        d = line.project(Point(cand["lon"], cand["lat"]))
        current["kms"].append(d / line.length * total_km)

    return occurrences


"""
new_helpers = """\
def _cumulative_km(points: list[list[float]]) -> list[float]:
    offsets = [0.0]
    for i in range(1, len(points)):
        offsets.append(
            offsets[-1] + haversine_km(points[i - 1], points[i])
        )
    return offsets


def _tunnel_occurrences(
    candidates: list[dict],
    index: TunnelIndex,
    line: LineString,
    offsets_km: list[float],
) -> list[dict]:
    \"\"\"Regroupe les candidats en passages de tunnels consécutifs.

    Un même tunnel logique peut être traversé plusieurs fois. Il ne faut donc
    pas regrouper toutes ses positions : un candidat hors tunnel ferme le
    passage courant, et un changement de groupe en ouvre un nouveau.
    \"\"\"
    candidates = sorted(
        candidates,
        key=lambda c: (
            c.get("set_index")
            if c.get("set_index") is not None
            else float("inf")
        ),
    )
    occurrences: list[dict] = []
    current: Optional[dict] = None
    current_set: Optional[int] = None

    for cand in candidates:
        set_index = cand.get("set_index")
        same_set = set_index is not None and set_index == current_set
        if set_index is not None:
            current_set = set_index

        group = index.by_way.get(cand["edge_id"])
        if group is None:
            current = None
            continue

        gid = group["groupId"]
        if current is None or current["group"]["groupId"] != gid:
            current = {"group": group, "kms": []}
            occurrences.append(current)

        if same_set and current["kms"]:
            continue
        if set_index is not None and 0 <= set_index < len(offsets_km):
            km = offsets_km[set_index]
        else:
            d = line.project(Point(cand["lon"], cand["lat"]))
            km = d / line.length * offsets_km[-1]
        current["kms"].append(km)

    return occurrences


"""
if "def _cumulative_km(" not in app and old_helper in app:
    app = replace_once(
        app, old_helper, new_helpers, "mise à niveau des occurrences",
    )
elif "_tunnel_occurrences(" not in app:
    app = replace_once(
        app, "\ndef detect(\n", "\n" + new_helpers + "def detect(\n",
        "insertion _tunnel_occurrences",
    )

app = replace_once(
    app,
    "      4. Grouper par groupId : startKm=min, endKm=max",
    "      4. Découper chaque passage consécutif par groupId : startKm=min,\n"
    "         endKm=max",
    "docstring detect",
)

old_hits = """\
    # 2-3. Filtrer + projeter sur trace originale
    hits_by_group: dict[str, list[float]] = {}
    for cand in candidates:
        group = index.by_way.get(cand["edge_id"])
        if group is None:
            continue
        d = line.project(Point(cand["lon"], cand["lat"]))
        km = d / line.length * total_km
        hits_by_group.setdefault(group["groupId"], []).append(km)

    # 4. Construire les tunnels détectés
    out = []
    for i, (gid, kms) in enumerate(sorted(hits_by_group.items(),
                                          key=lambda kv: min(kv[1]))):
"""
new_hits = """\
    # 2-3. Filtrer, projeter et conserver chaque passage séparément.
    occurrences = _tunnel_occurrences(candidates, index, line, total_km)

    # 4. Construire les tunnels détectés
    out = []
    for occurrence in occurrences:
        group = occurrence["group"]
        gid = group["groupId"]
        kms = occurrence["kms"]
"""
if "candidates, index, line, offsets_km," not in app:
    app = replace_once(
        app, old_hits, new_hits, "découpage des passages de tunnels",
    )
app = replace_once(
    app,
    "    occurrences = _tunnel_occurrences(candidates, index, line, total_km)",
    "    occurrences = _tunnel_occurrences(\n"
    "        candidates, index, line, offsets_km,\n"
    "    )",
    "utilisation des offsets de trace",
)
app = replace_once(
    app,
    """\
    total_km = sum(haversine_km(points[i - 1], points[i])
                   for i in range(1, len(points)))
""",
    """\
    offsets_km = _cumulative_km(points)
    total_km = offsets_km[-1]
""",
    "calcul des kilomètres cumulés",
)

app = replace_once(
    app,
    """\
        group = next(g for g in index.groups if g["groupId"] == gid)

""",
    "",
    "suppression de la recherche de groupe",
)
app = replace_once(
    app,
    '            "id": f"t-{i+1:03d}",',
    '            "id": f"t-{len(out)+1:03d}",',
    "identifiants de résultats",
)
app = replace_once(
    app,
    '            if row.get("is_result") != "true":',
    '            is_result = (row.get("is_result") or "").strip().lower()\n'
    '            if is_result not in {"true", "1"}:',
    "lecture du résultat map_matching_2",
)
app = replace_once(
    app,
    '        "--candidates-columns", "id,edge_id,projection,is_result",',
    '        "--candidates-columns",\n'
    '        "id,part_index,set_index,candidate_index,edge_id,projection,is_result",\n'
    '        "--trajectory-simplification", "off",',
    "colonnes candidates map_matching_2",
)
if "from shapely import wkt\n" not in app:
    app = replace_once(
        app,
        "from shapely.geometry import LineString, Point\n",
        "from shapely import wkt\n"
        "from shapely.errors import ShapelyError\n"
        "from shapely.geometry import LineString, Point\n",
        "imports WKT Shapely",
    )
old_projection = """\
            proj = row.get("projection") or ""
            # projection = "POINT(lon lat)" WKT
            try:
                x = float(proj.split("(")[1].split()[0])
                y = float(proj.split("(")[1].split()[1].rstrip(")"))
            except (IndexError, ValueError):
                continue
            candidates.append({"edge_id": eid, "lon": x, "lat": y})
"""
new_projection = """\
            proj = row.get("projection") or ""
            # map_matching_2 utilise POINT ou LINESTRING en WKT.
            try:
                geometry = wkt.loads(proj)
                if geometry.is_empty:
                    continue
                if geometry.geom_type != "Point":
                    geometry = geometry.representative_point()
                x, y = geometry.x, geometry.y
            except (ShapelyError, TypeError):
                continue
            candidates.append({"edge_id": eid, "lon": x, "lat": y})
"""
if "geometry = wkt.loads(proj)" not in app:
    app = replace_once(
        app, old_projection, new_projection, "décodage WKT des projections",
    )
if '"set_index": set_index,' not in app:
    app = replace_once(
        app,
        '            candidates.append({"edge_id": eid, "lon": x, "lat": y})',
        """\
            try:
                set_index = int(row.get("set_index") or "")
            except ValueError:
                set_index = None
            candidates.append({
                "edge_id": eid,
                "lon": x,
                "lat": y,
                "set_index": set_index,
            })
""",
        "index du point de trace",
    )

for label, text in (
    ("prepare", prepare),
    ("group", group),
    ("app", app),
):
    if label == "prepare":
        required = 'osmium tags-filter "$PBF" w/tunnel -f opl'
    elif label == "group":
        required = 'tunnel in (None, "", "no")'
    else:
        for required in (
            "geometry = wkt.loads(proj)",
            '"set_index": set_index,',
            "def _cumulative_km(",
            '"--trajectory-simplification", "off",',
        ):
            if required not in text:
                raise SystemExit(
                    f"Validation interne échouée: {label} ({required})"
                )
        continue
    if required not in text:
        raise SystemExit(f"Validation interne échouée: {label}")


def atomic_write(path, content):
    old_stat = path.stat()
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent,
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        os.chmod(tmp_name, stat.S_IMODE(old_stat.st_mode))
        os.chown(tmp_name, old_stat.st_uid, old_stat.st_gid)
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


atomic_write(prepare_path, prepare)
atomic_write(group_path, group)
atomic_write(app_path, app)
print("Correctifs appliqués.")
PY

echo "[3/6] Validation du code et des filtres OSM"
bash -n "$PREPARE_SCRIPT"
"$PYTHON" - "$TUNNELS_APP" "$GROUP_SCRIPT" <<'PY'
import sys
from pathlib import Path

for filename in sys.argv[1:]:
    path = Path(filename)
    compile(path.read_text(encoding="utf-8"), str(path), "exec")
print("Syntaxe Python valide.")
PY

VALIDATION_DIR="$(mktemp -d)"
trap 'rm -rf "$VALIDATION_DIR"' EXIT

cat >"$VALIDATION_DIR/test.osm" <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<osm version="0.6">
  <node id="1" lat="43.730" lon="7.420"/>
  <node id="2" lat="43.740" lon="7.420"/>
  <way id="100">
    <nd ref="1"/>
    <nd ref="2"/>
    <tag k="tunnel" v="avalanche_protector"/>
    <tag k="highway" v="secondary"/>
  </way>
</osm>
EOF

osmium tags-filter "$VALIDATION_DIR/test.osm" w/tunnel \
    -f opl -o "$VALIDATION_DIR/test.opl" --overwrite
grep -q 'w100 .*tunnel=avalanche_protector' "$VALIDATION_DIR/test.opl" || {
    echo "Échec : osmium ne conserve pas tunnel=avalanche_protector." >&2
    exit 1
}

cat >"$VALIDATION_DIR/test-tunnels.opl" <<'EOF'
w1 v1 dV c0 t i0 Ttunnel=avalanche_protector,highway=secondary Nn1,n2
w2 v1 dV c0 t i0 Ttunnel=yes,highway=primary Nn3,n4
w3 v1 dV c0 t i0 Ttunnel=yes,railway=rail Nn5,n6
w4 v1 dV c0 t i0 Ttunnel=no,highway=secondary Nn7,n8
w5 v1 dV c0 t i0 Thighway=secondary Nn9,n10
w6 v1 dV c0 t i0 Ttunnel=,highway=secondary Nn11,n12
EOF

"$PYTHON" "$GROUP_SCRIPT" \
    "$VALIDATION_DIR/test-tunnels.opl" "$VALIDATION_DIR/test-tunnels.json"
"$PYTHON" - "$VALIDATION_DIR/test-tunnels.json" <<'PY'
import json
import sys

groups = json.load(open(sys.argv[1], encoding="utf-8"))
way_ids = {wid for group in groups for wid in group["wayIds"]}
if way_ids != {"1", "2"}:
    raise SystemExit(f"Filtrage group_tunnels invalide: {way_ids}")
print("Filtrage group_tunnels valide.")
PY

(
    cd "$HERMES_DIR"
    PYTHONDONTWRITEBYTECODE=1 "$PYTHON" - <<'PY'
from app.tunnels import TunnelIndex, _cumulative_km, _tunnel_occurrences
from shapely.geometry import LineString

index = TunnelIndex.from_groups([
    {"groupId": "g-100", "name": "Test", "wayIds": ["100"]},
])
points = [(7.42, 43.73), (7.42, 43.755)]
line = LineString(points)
offsets_km = _cumulative_km(points)
candidates = [
    {"edge_id": "100", "lon": 7.42, "lat": 43.739, "set_index": 0},
    {"edge_id": "999", "lon": 7.42, "lat": 43.744, "set_index": 1},
    {"edge_id": "100", "lon": 7.42, "lat": 43.748, "set_index": 2},
]
occurrences = _tunnel_occurrences(candidates, index, line, offsets_km)
if len(occurrences) != 2:
    raise SystemExit(
        f"Découpage des passages invalide: {len(occurrences)} occurrence(s)"
    )
print("Découpage des passages répétés valide.")
PY
)

if [[ $SKIP_RESTART -eq 0 ]]; then
    echo "[4/6] Redémarrage de $SERVICE"
    systemctl restart "$SERVICE"
    systemctl is-active --quiet "$SERVICE" || {
        echo "Le service $SERVICE n'est pas actif après redémarrage." >&2
        exit 1
    }
    for _ in $(seq 1 30); do
        if curl -fsS --max-time 3 "$API_URL/api/v1/ping" >/dev/null; then
            break
        fi
        sleep 1
    done
    curl -fsS --max-time 3 "$API_URL/api/v1/ping" >/dev/null || {
        echo "API non joignable après redémarrage: $API_URL" >&2
        exit 1
    }
else
    echo "[4/6] Redémarrage ignoré (--skip-restart)"
fi

if [[ $SKIP_PREPARE -eq 1 ]]; then
    echo "[5/6] Reconstruction ignorée (--skip-prepare)"
    echo "[6/6] Correctif installé, dataset non régénéré."
    echo "Sauvegarde : $BACKUP_DIR"
    exit 0
fi

CURL_AUTH=()
if [[ -n "${HERMES_ADMIN_TOKEN:-}" ]]; then
    CURL_AUTH=(-H "X-Admin-Token: $HERMES_ADMIN_TOKEN")
fi

echo "[5/6] Reconstruction de $DATASET_ID (force=true)"
curl -fsS --max-time 30 -X POST \
    "${CURL_AUTH[@]}" \
    -H 'Content-Type: application/json' \
    -d '{"force":true}' \
    "$API_URL/api/v1/datasets/$DATASET_ID/aux/prepare" \
    >"$VALIDATION_DIR/prepare.json"

deadline=$((SECONDS + AUX_TIMEOUT_SECONDS))
while true; do
    if ! curl -fsS --max-time 10 \
        "${CURL_AUTH[@]}" \
        "$API_URL/api/v1/datasets/$DATASET_ID/aux" \
        -o "$VALIDATION_DIR/aux.json"; then
        echo "Statut aux indisponible, nouvelle tentative..." >&2
    else
        state="$("$PYTHON" - "$VALIDATION_DIR/aux.json" <<'PY'
import json
import sys

data = json.load(open(sys.argv[1], encoding="utf-8"))
if data.get("lastError"):
    print("error:" + str(data["lastError"]))
elif not data.get("preparing") and all(
    data.get(name, {}).get("state") == "ready"
    for name in ("communes", "tunnels", "mm")
):
    print("ready")
else:
    print("preparing")
PY
)"
        case "$state" in
            ready) break ;;
            error:*) echo "Reconstruction en échec: ${state#error:}" >&2; exit 1 ;;
            preparing) ;;
            *) echo "Statut aux inattendu: $state" >&2; exit 1 ;;
        esac
    fi
    if (( SECONDS >= deadline )); then
        echo "Timeout de reconstruction après ${AUX_TIMEOUT_SECONDS}s." >&2
        exit 1
    fi
    sleep 5
done

echo "[6/6] Vérification de l'index et des ways LUZ"
"$PYTHON" - "$INDEX_PATH" <<'PY'
import json
import sys

path = sys.argv[1]
wanted = {"153784143", "153784144", "153784146", "153833872"}
groups = json.load(open(path, encoding="utf-8"))
indexed = {
    way_id
    for group in groups
    for way_id in group.get("wayIds", [])
}
missing = wanted - indexed
if missing:
    raise SystemExit(
        f"Ways attendues absentes de {path}: {sorted(missing)}"
    )
print(f"Index valide : {len(groups)} groupes, 4 ways LUZ présentes.")
PY

echo
echo "Terminé. Relancer maintenant la détection Tunnels de '2022 LUZ 130'"
echo "avec minLengthM=25 depuis le client."
echo "Sauvegarde : $BACKUP_DIR"
