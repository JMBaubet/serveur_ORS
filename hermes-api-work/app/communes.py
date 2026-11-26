"""Détection des communes traversées par une trace GPX.

Décisions appliquées :
  - A4  : mapping admin_level par pays (Monaco=4 par défaut, à confirmer A'.2)
  - A5  : fallback `admin_level=8` + WARNING si pays non mappé
  - A6  : shapely seul (pas de geopandas/pyproj)
  - A7  : unload_dataset() exposé pour main.py (handler stop)
  - A8  : filtre min_segment_km appliqué AVANT fusion
  - A9  : fusion gap < gap_max_m (50 m défaut), filtre avant fusion
  - A10 : adminLevel optionnel côté client, défaut = mapping pays
"""
from __future__ import annotations

import json
import logging
import math
import threading
from pathlib import Path
from typing import Iterable, Optional

from pydantic import BaseModel, ConfigDict, Field
from shapely import STRtree
from shapely.geometry import LineString, Point, shape
from shapely.validation import make_valid

logger = logging.getLogger("hermes.communes")

_POSITION_EPSILON_KM = 1e-6

# Handler explicite pour que les INFO sortent dans journald
# (le root logger reste à WARNING, configuré par uvicorn)
if not logger.handlers:
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("[%(name)s] %(message)s"))
    logger.addHandler(_h)
    logger.setLevel(logging.INFO)

# ← AJOUT : set global pour ne logger qu'une fois par pays manquant (A5)
_warned_countries: set[str] = set()


# ---------------------------------------------------------------------------
# Mapping admin_level par pays (A4, A5)
# ---------------------------------------------------------------------------

COUNTRY_ADMIN_LEVELS = {
    "FR": "8",   # commune
    "ES": "8",   # municipio
    "IT": "8",   # comune
    "CH": "8",   # commune / Gemeinde
    "MC": "8",   # Monaco (commune, pas admin_level=4 — confirmé 9 nov. 2026)
}


# ---------------------------------------------------------------------------
# Schémas Pydantic v2 (alias camelCase côté JSON)
# ---------------------------------------------------------------------------

class CommuneParams(BaseModel):
    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)

    admin_level: Optional[str] = Field(
        default=None, alias="adminLevel",
        description="Force un admin_level OSM. Défaut : mapping par pays.")
    min_segment_km: float = Field(
        default=0.005, alias="minSegmentKm", ge=0.0,
        description="Longueur minimale d'une intersection pour être retenue (km).")
    gap_max_m: float = Field(
        default=50.0, alias="gapMaxM", ge=0.0,
        description="Tolérance de fusion de passages contigus (mètres).")


class CommunePassage(BaseModel):
    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)

    commune: str
    passage: int
    nb_passages_total: int = Field(alias="nbPassagesTotal")
    km_entree: float = Field(alias="kmEntree")
    km_sortie: float = Field(alias="kmSortie")
    longueur_km: float = Field(alias="longueurKm")
    ambiguous: bool = False


class CommunesDetectRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    trace_id: str = Field(alias="traceId")
    dataset_id: str = Field(alias="datasetId")
    points: list[list[float]] = Field(..., description="[lon, lat] ou [lon, lat, ele]")
    params: CommuneParams = Field(default_factory=CommuneParams)


class CommunesDetectResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)

    trace_id: str = Field(alias="traceId")
    dataset_id: str = Field(alias="datasetId")
    detected_at: str = Field(alias="detectedAt")
    passages: list[CommunePassage]


# ---------------------------------------------------------------------------
# Chargement du GeoJSON (parseur maison, pas de geopandas — A6)
# ---------------------------------------------------------------------------

def _load_relations(path: Path) -> list[dict]:
    with path.open() as f:
        fc = json.load(f)

    out: list[dict] = []
    skipped = 0
    for feat in fc.get("features", []):
        props = feat.get("properties") or {}
        # Skip les features sans admin_level (jamais utilisables)
        if not props.get("admin_level"):
            skipped += 1
            continue
        geom_json = feat.get("geometry")
        if not geom_json:
            skipped += 1
            continue
        try:
            geom = shape(geom_json)
        except Exception as exc:
            logger.warning("[aux] geometry parse failed: %s", exc)
            skipped += 1
            continue
        if geom.is_empty:
            skipped += 1
            continue
        if not geom.is_valid:
            try:
                geom = make_valid(geom)
            except Exception as exc:
                logger.warning("[aux] make_valid failed: %s", exc)
                skipped += 1
                continue
        out.append({
            "name": props.get("name") or "",
            "admin_level": str(props.get("admin_level") or ""),
            "country": (props.get("ISO3166-1:alpha2") or ""),
            "geometry": geom,
        })
    if skipped:
        logger.info("[aux] %d feature(s) sans admin_level ou invalides ignorées dans %s", skipped, path)
    return out

# ---------------------------------------------------------------------------
# Index en mémoire (STRtree, filtre à la requête — A10)
# ---------------------------------------------------------------------------

class CommuneIndex:
    """Index spatial des relations administratives d'un dataset.

    Le filtrage admin_level + pays est fait **à la requête**, ce qui permet
    de forcer `adminLevel` côté client (A10) sans reconstruire l'index.
    """

    def __init__(self, relations: list[dict]):
        self.names = [r["name"] for r in relations]
        self.admin_levels = [r["admin_level"] for r in relations]
        self.countries = [r["country"] for r in relations]
        self.geometries = [r["geometry"] for r in relations]
        self.tree = STRtree(self.geometries)
        self.count = len(relations)

    @classmethod
    def from_geojson(cls, path: Path) -> "CommuneIndex":
        return cls(_load_relations(path))

    @classmethod
    def from_relations(cls, relations: list[dict]) -> "CommuneIndex":
        """Pour les tests : relations passées telles quelles."""
        return cls(relations)

    def _accept(self, i: int, forced_level: Optional[str]) -> bool:
        if forced_level is not None:
            return self.admin_levels[i] == forced_level
        country = self.countries[i]
        expected = COUNTRY_ADMIN_LEVELS.get(country)
        if expected is None:
            expected = "8"
            # ← AJOUT : ne logger qu'une fois par pays manquant (évite 900 warnings)
            if country not in _warned_countries:
                _warned_countries.add(country)
                logger.warning(
                    "[aux] pays '%s' non mappé, fallback admin_level=8 "
                    "(warning affiché une seule fois par pays)",
                    country or "<vide>",
                )
        return self.admin_levels[i] == expected


    def query(self, line: LineString, forced_level: Optional[str] = None
              ) -> Iterable[tuple[int, str, "shapely.Geometry"]]:
        # 1) bbox filter via STRtree (rapide)
        # 2) filtre admin_level / pays
        # 3) intersects exact
        for i in self.tree.query(line):
            if not self._accept(i, forced_level):
                continue
            if not self.geometries[i].intersects(line):
                continue
            yield i, self.names[i], self.geometries[i]


# ---------------------------------------------------------------------------
# État global — un seul dataset en mémoire (cohérent avec ORS)
# ---------------------------------------------------------------------------

_lock = threading.Lock()
_active_dataset: Optional[str] = None
_commune_index: Optional[CommuneIndex] = None


def load_dataset(dataset_id: str) -> None:
    """Charge (ou conserve) l'index du dataset demandé. Idempotent."""
    global _active_dataset, _commune_index
    with _lock:
        if dataset_id == _active_dataset and _commune_index is not None:
            return
        path = Path(f"/srv/hermes/datasets/{dataset_id}/communes.geojson")
        if not path.exists():
            raise FileNotFoundError(
                f"communes.geojson absent pour dataset '{dataset_id}'")
        # Décharge explicite pour libérer la mémoire avant reconstruction
        _commune_index = None
        _commune_index = CommuneIndex.from_geojson(path)
        _active_dataset = dataset_id
        logger.info("[aux] communes index loaded dataset=%s (%d relations)",
                    dataset_id, _commune_index.count)


def unload_dataset() -> None:
    """Libère l'index. Appelé par POST /instances/{id}/stop (A7)."""
    global _active_dataset, _commune_index
    with _lock:
        if _commune_index is None:
            return
        logger.info("[aux] communes index unloaded dataset=%s", _active_dataset)
        _commune_index = None
        _active_dataset = None


def get_commune_index(dataset_id: str) -> CommuneIndex:
    load_dataset(dataset_id)
    assert _commune_index is not None
    return _commune_index


def active_dataset() -> Optional[str]:
    return _active_dataset


# ---------------------------------------------------------------------------
# Algorithme de détection (A8, A9)
# ---------------------------------------------------------------------------

def haversine_km(a: list[float], b: list[float]) -> float:
    """Distance Haversine en km entre deux points [lon, lat, ...]."""
    R = 6371.0
    lat1, lon1 = math.radians(a[1]), math.radians(a[0])
    lat2, lon2 = math.radians(b[1]), math.radians(b[0])
    dlat, dlon = lat2 - lat1, lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * R * math.asin(math.sqrt(h))


def _mark_ambiguous(passages: list[dict], min_overlap_km: float = 0.001) -> None:
    """Marque les passages qui se chevauchent sur > 1 m avec une autre commune.

    Détecte les imprécisions OSM sur les frontières : deux polygones qui se
    recouvrent produisent deux intersections qui se chevauchent.
    """
    for i, a in enumerate(passages):
        for j in range(i + 1, len(passages)):
            b = passages[j]
            if a["commune"] == b["commune"]:
                continue
            ov_start = max(a["km_entree"], b["km_entree"])
            ov_end = min(a["km_sortie"], b["km_sortie"])
            if ov_end - ov_start > min_overlap_km:
                a["ambiguous"] = True
                b["ambiguous"] = True


def _iter_lineal_parts(geom) -> Iterable[LineString]:
    """Retourne récursivement les composantes linéaires d'une géométrie."""
    if geom.is_empty:
        return
    if geom.geom_type in ("LineString", "LinearRing"):
        yield geom
        return
    if hasattr(geom, "geoms"):
        for part in geom.geoms:
            yield from _iter_lineal_parts(part)


def _extract_raw_passages(
    points: list[list[float]],
    index: CommuneIndex,
    admin_level: Optional[str],
) -> list[dict]:
    """Extrait les passages avec une référence linéaire propre à chaque arête.

    Une projection sur la LineString complète est ambiguë lorsque la trace passe
    plusieurs fois au même endroit, notamment au départ et à l'arrivée d'une
    boucle. Chaque arête est donc intersectée séparément : sa position dans la
    trace est alors unique.
    """
    coords = [(p[0], p[1]) for p in points]
    offsets_km = [0.0]
    edge_lengths_km: list[float] = []
    edges: list[LineString] = []
    edge_positions: list[int] = []

    for i in range(len(points) - 1):
        edge_km = haversine_km(points[i], points[i + 1])
        offsets_km.append(offsets_km[-1] + edge_km)
        edge_lengths_km.append(edge_km)

        edge = LineString([coords[i], coords[i + 1]])
        if edge.length > 0:
            edge_positions.append(i)
            edges.append(edge)

    total_km = offsets_km[-1]
    if total_km == 0 or not edges:
        return []

    line = LineString(coords)
    edge_tree = STRtree(edges)
    raw: list[dict] = []

    for _idx, name, geom in index.query(line, forced_level=admin_level):
        for edge_idx in edge_tree.query(geom, predicate="intersects"):
            i = edge_positions[edge_idx]
            edge = edges[edge_idx]
            inter = edge.intersection(geom)

            for part in _iter_lineal_parts(inter):
                if part.length == 0:
                    continue

                t0 = edge.project(Point(part.coords[0])) / edge.length
                t1 = edge.project(Point(part.coords[-1])) / edge.length
                t0 = max(0.0, min(1.0, t0))
                t1 = max(0.0, min(1.0, t1))
                t_start, t_end = min(t0, t1), max(t0, t1)

                km_entree = offsets_km[i] + t_start * edge_lengths_km[i]
                km_sortie = offsets_km[i] + t_end * edge_lengths_km[i]

                if not (
                    -_POSITION_EPSILON_KM
                    <= km_entree
                    <= km_sortie
                    <= total_km + _POSITION_EPSILON_KM
                ):
                    logger.error(
                        "[aux] intervalle de commune invalide: "
                        "commune=%s entree=%.6f sortie=%.6f total=%.6f",
                        name, km_entree, km_sortie, total_km,
                    )
                    raise RuntimeError(
                        "intervalle de commune incohérent pendant l'extraction")

                raw.append({
                    "commune": name,
                    "km_entree": km_entree,
                    "km_sortie": km_sortie,
                    "ambiguous": False,
                })

    return raw


def _stitch_touching_passages(passages: list[dict]) -> list[dict]:
    """Recolle les fragments contigus créés par la découpe en arêtes.

    Ce n'est pas la fusion métier `gapMaxM` : seuls les fragments qui se
    touchent à la tolérance numérique près sont regroupés. Sans cette étape,
    une trace GPS dense pourrait voir chaque fragment tomber sous
    `minSegmentKm` alors que la commune est parcourue sur une longue distance.
    """
    stitched: list[dict] = []
    for p in sorted(passages, key=lambda x: (x["km_entree"], x["km_sortie"])):
        if stitched and stitched[-1]["commune"] == p["commune"]:
            same_interval = (
                abs(p["km_entree"] - stitched[-1]["km_entree"])
                <= _POSITION_EPSILON_KM
                and abs(p["km_sortie"] - stitched[-1]["km_sortie"])
                <= _POSITION_EPSILON_KM
            )
            if same_interval:
                stitched[-1]["ambiguous"] = (
                    stitched[-1]["ambiguous"] or p["ambiguous"])
                continue

            gap_km = p["km_entree"] - stitched[-1]["km_sortie"]
            if -_POSITION_EPSILON_KM <= gap_km <= _POSITION_EPSILON_KM:
                stitched[-1]["km_sortie"] = max(
                    stitched[-1]["km_sortie"], p["km_sortie"])
                continue
        stitched.append(dict(p))
    return stitched


def passage_communes(
    points: list[list[float]],
    index: CommuneIndex,
    params: CommuneParams,
) -> list[dict]:
    """Détecte les passages de communes sur une trace.

    Ordre des opérations (A8 + A9) :
      1. Intersections brutes, avec référence linéaire par arête
      2. Recollement technique des fragments contigus
      3. Filtre min_segment_km (drop les passages < N km)
      4. Tri par km_entree
      5. Fusion même nom + gap < gap_max_m
      6. Marquage ambiguous
      7. Renumérotation passage / nb_passages_total
      8. Arrondi à 3 décimales (mètre)
    """
    if len(points) < 2:
        raise ValueError("au moins 2 points sont requis")

    # Ligne 2D (I4) : l'élévation est ignorée pour la géométrie.
    total_km = sum(haversine_km(points[i - 1], points[i])
                   for i in range(1, len(points)))
    if total_km == 0:
        return []

    # 1. Intersections brutes, arête de trace par arête de trace
    raw = _extract_raw_passages(points, index, params.admin_level)

    # 2a. Recollement technique des fragments d'arêtes contiguës
    stitched = _stitch_touching_passages(raw)

    # 2b. Filtre min_segment_km (A8)
    filtered = [
        p for p in stitched
        if (p["km_sortie"] - p["km_entree"]) >= params.min_segment_km
    ]

    # 3. Tri chronologique
    filtered.sort(key=lambda p: p["km_entree"])

    # 4. Fusion même nom + gap < gap_max_m (A9)
    gap_max_km = params.gap_max_m / 1000.0
    merged: list[dict] = []
    for p in filtered:
        gap_km = (
            p["km_entree"] - merged[-1]["km_sortie"]
            if merged else math.inf
        )
        if (merged
                and merged[-1]["commune"] == p["commune"]
                and -_POSITION_EPSILON_KM <= gap_km < gap_max_km):
            merged[-1]["km_sortie"] = max(
                merged[-1]["km_sortie"], p["km_sortie"])
            merged[-1]["ambiguous"] = merged[-1]["ambiguous"] or p["ambiguous"]
        else:
            merged.append(dict(p))

    # 5. Marquage ambiguous (sur les km flottants)
    _mark_ambiguous(merged)

    # 6. Renumérotation
    totals: dict[str, int] = {}
    for p in merged:
        totals[p["commune"]] = totals.get(p["commune"], 0) + 1
    counters: dict[str, int] = {}
    for p in merged:
        counters[p["commune"]] = counters.get(p["commune"], 0) + 1
        p["passage"] = counters[p["commune"]]
        p["nb_passages_total"] = totals[p["commune"]]

    # 7. Arrondi pour la sortie
    for p in merged:
        p["longueur_km"] = round(p["km_sortie"] - p["km_entree"], 3)
        p["km_entree"] = round(p["km_entree"], 3)
        p["km_sortie"] = round(p["km_sortie"], 3)

    return merged

