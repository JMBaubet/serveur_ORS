"""Gestion des polygones custom (T51, T54).

Source de vérité : les fichiers .geojson sur disque. index.json est un
cache best-effort maintenu en écriture, reconstruit en cas de corruption.

Toute la validation sémantique lève ValueError (converti en 400 par les
handlers). FileExistsError / FileNotFoundError sont convertis en 409/404.
"""
import json
import logging
import math
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import config

logger = logging.getLogger(__name__)

# --- Constantes de validation ---
_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")
_RESERVED_IDS = frozenset({"index"})
MAX_VERTICES = 1000
NAME_MAX_LEN = 200
DESC_MAX_LEN = 2000
PRECISION = 5
INDEX_FILE = "index.json"


# --- Utilitaires ---
def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _round_coord(v: float) -> float:
    return round(float(v), PRECISION)


def _polygon_path(polygon_id: str) -> Path:
    return config.POLYGONS_DIR / f"{polygon_id}.geojson"


def _index_path() -> Path:
    return config.POLYGONS_DIR / INDEX_FILE


# --- Validation ---
def validate_id(polygon_id: str) -> None:
    if not isinstance(polygon_id, str):
        raise ValueError("id doit être une chaîne")
    if polygon_id in _RESERVED_IDS:
        raise ValueError(f"id réservé: {polygon_id}")
    if not _ID_RE.match(polygon_id):
        raise ValueError("id invalide (1-64 caractères [a-zA-Z0-9_-])")


def validate_metadata(name: str, description: str | None) -> None:
    if not isinstance(name, str) or not name.strip():
        raise ValueError("name obligatoire (non vide)")
    if len(name.strip()) > NAME_MAX_LEN:
        raise ValueError(f"name trop long (max {NAME_MAX_LEN})")
    if description is not None:
        if not isinstance(description, str):
            raise ValueError("description doit être une chaîne")
        if len(description) > DESC_MAX_LEN:
            raise ValueError(f"description trop longue (max {DESC_MAX_LEN})")


def validate_geometry(geometry: Any) -> dict:
    """Valide, arrondit et auto-ferme un Polygon. Retourne une copie normalisée."""
    if not isinstance(geometry, dict):
        raise ValueError("geometry doit être un objet")
    if geometry.get("type") != "Polygon":
        raise ValueError("geometry.type doit être 'Polygon'")
    coords = geometry.get("coordinates")
    if not isinstance(coords, list) or len(coords) != 1:
        raise ValueError("geometry.coordinates doit contenir exactement un anneau (pas de trous)")
    ring = coords[0]
    if not isinstance(ring, list):
        raise ValueError("geometry.coordinates[0] doit être une liste de points")
    if len(ring) < 3:
        raise ValueError("anneau: au moins 3 sommets")
    pts: list[list[float]] = []
    for p in ring:
        if not isinstance(p, (list, tuple)) or len(p) < 2:
            raise ValueError("chaque point doit être [lon, lat]")
        try:
            lon, lat = float(p[0]), float(p[1])
        except (TypeError, ValueError):
            raise ValueError("coordonnées non numériques")
        if not (-180.0 <= lon <= 180.0) or not (-90.0 <= lat <= 90.0):
            raise ValueError(f"coordonnées hors bornes WGS84: [{lon}, {lat}]")
        pts.append([_round_coord(lon), _round_coord(lat)])
    if pts[0] != pts[-1]:
        pts.append(list(pts[0]))
    if len(pts) < 4:
        raise ValueError("anneau: au moins 3 sommets distincts (fermeture)")
    if len(pts) > MAX_VERTICES:
        raise ValueError(f"trop de sommets (max {MAX_VERTICES})")
    return {"type": "Polygon", "coordinates": [pts]}


def compute_bbox(geometry: dict) -> list[float]:
    ring = geometry["coordinates"][0]
    lons = [p[0] for p in ring]
    lats = [p[1] for p in ring]
    return [min(lons), min(lats), max(lons), max(lats)]


# --- I/O ---
def _atomic_write(path: Path, content: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content)
    os.replace(tmp, path)


def _create_exclusive(path: Path, content: str) -> None:
    """O_CREAT|O_EXCL : atomique, lève FileExistsError si le fichier existe."""
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
    fd = os.open(path, flags, 0o640)
    try:
        with os.fdopen(fd, "w") as f:
            f.write(content)
    except Exception:
        try:
            os.unlink(path)
        except OSError:
            pass
        raise


def _read_index() -> dict[str, dict]:
    p = _index_path()
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text())
        if not isinstance(data, dict):
            return {}
        return data
    except (json.JSONDecodeError, OSError):
        return {}


def _write_index(index: dict[str, dict]) -> None:
    """Écrit index.json. Si l'index est vide, supprime le fichier (T57-C).

    Évite un fichier `index.json` résiduel contenant `{}` après suppression
    du dernier polygone. `_read_index()` retourne `{}` que le fichier existe
    ou soit absent — comportement fonctionnel inchangé.
    """
    if not index:
        try:
            _index_path().unlink()
        except FileNotFoundError:
            pass
        return
    try:
        _atomic_write(_index_path(), json.dumps(index, indent=2, ensure_ascii=False))
    except OSError as e:
        logger.warning("index.json non écrit: %s", e)


def _index_entry(obj: dict) -> dict:
    return {
        "id": obj["id"],
        "name": obj.get("name", ""),
        "updated_at": obj.get("updated_at"),
        "revision": obj.get("revision", 1),
    }


def rebuild_index() -> int:
    """Reconstruit index.json par scan du dossier. Retourne le nombre d'entrées."""
    index: dict[str, dict] = {}
    if config.POLYGONS_DIR.exists():
        for f in config.POLYGONS_DIR.glob("*.geojson"):
            try:
                obj = json.loads(f.read_text())
                pid = obj.get("id")
                if pid:
                    index[pid] = _index_entry(obj)
            except (json.JSONDecodeError, OSError):
                continue
    _write_index(index)
    return len(index)


# --- Opérations CRUD ---
def list_polygons() -> list[dict]:
    out: list[dict] = []
    if not config.POLYGONS_DIR.exists():
        return out
    for f in sorted(config.POLYGONS_DIR.glob("*.geojson")):
        try:
            obj = json.loads(f.read_text())
            obj.pop("color", None)
            out.append(obj)
        except (json.JSONDecodeError, OSError) as e:
            logger.warning("fichier polygone illisible: %s (%s)", f, e)
    return out


def get_polygon(polygon_id: str) -> dict | None:
    if not _ID_RE.match(polygon_id) or polygon_id in _RESERVED_IDS:
        return None
    p = _polygon_path(polygon_id)
    if not p.exists():
        return None
    try:
        obj = json.loads(p.read_text())
        obj.pop("color", None)
        return obj
    except (json.JSONDecodeError, OSError) as e:
        logger.warning("polygone %s illisible: %s", polygon_id, e)
        return None


def create_polygon(polygon_id: str, name: str, geometry: dict,
                    description: str | None = None) -> dict:
    """Crée un polygone. Lève ValueError (sémantique) ou FileExistsError (conflit)."""
    validate_id(polygon_id)
    validate_metadata(name, description)
    geom = validate_geometry(geometry)
    bbox = compute_bbox(geom)
    now = _utcnow_iso()
    obj = {
        "id": polygon_id,
        "name": name.strip(),
        "description": description,
        "geometry": geom,
        "bbox": bbox,
        "created_at": now,
        "updated_at": now,
        "revision": 1,
    }
    _create_exclusive(_polygon_path(polygon_id),
                       json.dumps(obj, indent=2, ensure_ascii=False))
    index = _read_index()
    index[polygon_id] = _index_entry(obj)
    _write_index(index)
    return obj


def replace_polygon(polygon_id: str, name: str, geometry: dict,
                     description: str | None = None) -> dict:
    """Remplace un polygone. Lève ValueError ou FileNotFoundError."""
    validate_id(polygon_id)
    validate_metadata(name, description)
    geom = validate_geometry(geometry)
    bbox = compute_bbox(geom)
    p = _polygon_path(polygon_id)
    if not p.exists():
        raise FileNotFoundError(f"polygone introuvable: {polygon_id}")
    try:
        old = json.loads(p.read_text())
    except (json.JSONDecodeError, OSError) as e:
        raise ValueError(f"fichier polygone corrompu: {e}")
    now = _utcnow_iso()
    obj = {
        "id": polygon_id,
        "name": name.strip(),
        "description": description,
        "geometry": geom,
        "bbox": bbox,
        "created_at": old.get("created_at", now),
        "updated_at": now,
        "revision": int(old.get("revision", 1)) + 1,
    }
    _atomic_write(p, json.dumps(obj, indent=2, ensure_ascii=False))
    index = _read_index()
    index[polygon_id] = _index_entry(obj)
    _write_index(index)
    return obj


def delete_polygon(polygon_id: str) -> None:
    """Supprime un polygone. Lève ValueError ou FileNotFoundError."""
    validate_id(polygon_id)
    p = _polygon_path(polygon_id)
    if not p.exists():
        raise FileNotFoundError(f"polygone introuvable: {polygon_id}")
    p.unlink()
    index = _read_index()
    index.pop(polygon_id, None)
    _write_index(index)




def polygon_area_km2(geometry: dict) -> float:
    """Aire approximative d'un Polygon en km² (Shoelace + cos(lat)).

    Précision < 0.1 % pour des zones < 100 km de côté.
    Suffisant pour un garde-fou anti-abus (MAX_DATASET_AREA_KM2), pas pour
    un calcul géodésique de précision.
    """
    ring = geometry["coordinates"][0]
    area_deg2 = 0.0
    n = len(ring)
    for i in range(n - 1):
        x1, y1 = ring[i]
        x2, y2 = ring[i + 1]
        area_deg2 += (x1 * y2 - x2 * y1)
    area_deg2 = abs(area_deg2) / 2.0
    lats = [p[1] for p in ring]
    lat_mean = sum(lats) / len(lats)
    return area_deg2 * (111.32 ** 2) * math.cos(math.radians(lat_mean))
