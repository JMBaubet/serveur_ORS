"""Conversion .poly (OSM Polygon) → GeoJSON — T34 / T48."""
import json
from pathlib import Path


def poly_to_geojson(poly_path: Path) -> dict | None:
    """Parse un fichier .poly OSM et retourne une géométrie GeoJSON.

    Format .poly :
        <nom_fichier>
        <section_id>              # 1 = ring extérieur, 2+ = trous
           lon lat
           lon lat
           ...
        END
        END                       # fin du fichier

    Retourne un dict Geometry (Polygon) ou None en cas d'erreur.
    """
    try:
        lines = poly_path.read_text().splitlines()
    except (FileNotFoundError, PermissionError):
        return None

    rings = []
    current_section = None
    current_coords = []

    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        if line.upper() == "END":
            if current_section is not None and current_coords:
                rings.append((current_section, current_coords))
            current_section = None
            current_coords = []
            continue
        if current_section is None:
            try:
                current_section = int(line)
                continue
            except ValueError:
                continue
        parts = line.split()
        if len(parts) != 2:
            continue
        try:
            lon = float(parts[0])
            lat = float(parts[1])
            current_coords.append([lon, lat])
        except ValueError:
            continue

    if not rings:
        return None

    exterior = None
    holes = []
    for section_id, coords in rings:
        if section_id == 1 and exterior is None:
            exterior = coords
        else:
            holes.append(coords)
    if not exterior:
        return None

    def close(ring):
        return ring + [ring[0]] if ring[0] != ring[-1] else ring

    exterior = close(exterior)
    holes = [close(h) for h in holes if len(h) >= 3]
    return {"type": "Polygon", "coordinates": [exterior] + holes}


def bbox_to_geojson(bbox: list[float]) -> dict:
    """Convertit [minLon, minLat, maxLon, maxLat] en Polygon GeoJSON."""
    min_lon, min_lat, max_lon, max_lat = bbox
    return {
        "type": "Polygon",
        "coordinates": [[
            [min_lon, min_lat],
            [max_lon, min_lat],
            [max_lon, max_lat],
            [min_lon, max_lat],
            [min_lon, min_lat],
        ]],
    }


def region_geojson(info: dict, pbf_dir: Path) -> dict | None:
    """Géométrie GeoJSON pour une région : .poly prioritaire, sinon bbox."""
    if info.get("poly"):
        geom = poly_to_geojson(pbf_dir / info["poly"])
        if geom:
            return geom
    if info.get("bbox"):
        return bbox_to_geojson(info["bbox"])
    return None
