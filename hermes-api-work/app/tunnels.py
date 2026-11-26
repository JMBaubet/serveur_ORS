"""Détection des tunnels traversés par une trace GPX.

Combine :
  - map_matching_2 --match : identifie les edge IDs OSM matchés (topologie)
  - --candidates + projection : positions exactes sur le réseau
  - shapely : projection sur la trace originale → startKm/endKm

Décisions appliquées :
  - A2 : edge IDs sans préfixe w (entiers nus, CSV séparé par virgule)
  - A7 : unload_dataset() exposé pour main.py (handler stop)
"""
from __future__ import annotations

import csv
import json
import logging
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field
from shapely import wkt
from shapely.errors import ShapelyError
from shapely.geometry import LineString, Point

from .communes import haversine_km

logger = logging.getLogger("hermes.tunnels")

# A5-like : dédup des warnings (ici pour map_matching_2)
_warned_mm = False


# ---------------------------------------------------------------------------
# Schémas Pydantic v2
# ---------------------------------------------------------------------------

class TunnelParams(BaseModel):
    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)

    min_length_m: float = Field(
        default=50.0, alias="minLengthM", ge=0.0,
        description="Longueur minimale (m) pour retenir un tunnel.")
    altimetric_check: bool = Field(default=False, alias="altimetricCheck")
    altimetric_tolerance_m: float = Field(
        default=30.0, alias="altimetricToleranceM", ge=0.0)


class Tunnel(BaseModel):
    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)

    id: str
    group_id: Optional[str] = Field(default=None, alias="groupId")
    name: Optional[str] = None
    start_km: float = Field(alias="startKm")
    end_km: float = Field(alias="endKm")
    length_m: float = Field(alias="lengthM")
    way_ids: list[str] = Field(default_factory=list, alias="wayIds")
    altimetric_ok: Optional[bool] = Field(default=None, alias="altimetricOk")


class TunnelsDetectRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    trace_id: str = Field(alias="traceId")
    dataset_id: str = Field(alias="datasetId")
    points: list[list[float]] = Field(..., description="[lon, lat] ou [lon, lat, ele]")
    params: TunnelParams = Field(default_factory=TunnelParams)


class TunnelsDetectResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)

    version: int = 1
    trace_id: str = Field(alias="traceId")
    dataset_id: str = Field(alias="datasetId")
    detected_at: str = Field(alias="detectedAt")
    params: TunnelParams
    tunnels: list[Tunnel]


# ---------------------------------------------------------------------------
# Index en mémoire
# ---------------------------------------------------------------------------

class TunnelIndex:
    """Index way OSM → tunnel logique."""

    def __init__(self, groups: list[dict]):
        # A2 : wayIds sans préfixe w, clés str pour matcher edge_ids CSV
        self.by_way: dict[str, dict] = {}
        for g in groups:
            for wid in g.get("wayIds", []):
                wid_clean = wid.lstrip("w")  # tolère préfixe dans .json
                self.by_way[wid_clean] = g
        self.groups = groups
        self.count = len(groups)

    @classmethod
    def from_json(cls, path: Path) -> "TunnelIndex":
        with path.open() as f:
            return cls(json.load(f))

    @classmethod
    def from_groups(cls, groups: list[dict]) -> "TunnelIndex":
        return cls(groups)


# ---------------------------------------------------------------------------
# État global — cohérent avec communes.py
# ---------------------------------------------------------------------------

_lock = threading.Lock()
_active_dataset: Optional[str] = None
_tunnel_index: Optional[TunnelIndex] = None


def load_dataset(dataset_id: str) -> None:
    global _active_dataset, _tunnel_index
    with _lock:
        if dataset_id == _active_dataset and _tunnel_index is not None:
            return
        path = Path(f"/srv/hermes/datasets/{dataset_id}/tunnels-logiques.json")
        if not path.exists():
            raise FileNotFoundError(
                f"tunnels-logiques.json absent pour dataset '{dataset_id}'")
        _tunnel_index = TunnelIndex.from_json(path)
        _active_dataset = dataset_id
        logger.info("[aux] tunnels index loaded dataset=%s (%d groups)",
                    dataset_id, _tunnel_index.count)


def unload_dataset() -> None:
    global _active_dataset, _tunnel_index
    with _lock:
        if _tunnel_index is None:
            return
        logger.info("[aux] tunnels index unloaded dataset=%s", _active_dataset)
        _tunnel_index = None
        _active_dataset = None


def get_tunnel_index(dataset_id: str) -> TunnelIndex:
    load_dataset(dataset_id)
    assert _tunnel_index is not None
    return _tunnel_index

def active_dataset() -> Optional[str]:
    return _active_dataset

# ---------------------------------------------------------------------------
# Détection via map_matching_2
# ---------------------------------------------------------------------------

# Constantes code (non externalisées pour MVP)
MM_BINARY = "/opt/map-matching-2/map_matching_2.AppImage"
MM_MATCH_TIMEOUT_S = 120


def _run_map_matching(points: list[list[float]], network_dir: Path,
                      tmpdir: Path) -> list[dict]:
    """Lance map_matching_2 --match et retourne les candidats retenus.

    Retourne une liste de dicts {edge_id, lon, lat} pour is_result=true.
    """
    global _warned_mm
    if not Path(MM_BINARY).exists():
        raise FileNotFoundError(f"map_matching_2 absent: {MM_BINARY}")

    tracks_csv = tmpdir / "tracks.csv"
    matches_csv = tmpdir / "matches.csv"
    candidates_csv = tmpdir / "candidates.csv"

    # 1. tracks.csv (id, lon, lat)
    with tracks_csv.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "lon", "lat"])
        for p in points:
            w.writerow(["t", p[0], p[1]])

    # 2. Subprocess map_matching_2
    cmd = [
        MM_BINARY, "--match",
        "--input", str(network_dir),
        "--tracks", str(tracks_csv),
        "--output", str(tmpdir),
        "--filename", matches_csv.name,
        "--x", "lon", "--y", "lat",
        "--columns", "id,aborted",
        "--candidates", candidates_csv.name,
        "--candidates-columns",
        "id,part_index,set_index,candidate_index,edge_id,projection,is_result",
        "--trajectory-simplification", "off",
    ]
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True,
            timeout=MM_MATCH_TIMEOUT_S,
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError(
            f"map_matching_2 timeout après {MM_MATCH_TIMEOUT_S}s")
    if proc.returncode != 0:
        err = proc.stderr.strip()[-500:] or "unknown error"
        raise RuntimeError(f"map_matching_2 error: {err}")

    # 3. Vérifier aborted=no (matches.csv)
    aborted = False
    with matches_csv.open() as f:
        for row in csv.DictReader(f):
            if row.get("aborted") == "yes":
                aborted = True
                break
    if aborted and not _warned_mm:
        _warned_mm = True
        logger.warning("[aux] map_matching_2 a abandonné (aborted=yes)")

    # 4. Lire candidates.csv : is_result peut être "true" ou "1"
    candidates = []
    with candidates_csv.open() as f:
        for row in csv.DictReader(f):
            is_result = (row.get("is_result") or "").strip().lower()
            if is_result not in {"true", "1"}:
                continue
            eid = (row.get("edge_id") or "").strip()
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
    return candidates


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
    """Regroupe les candidats en passages de tunnels consécutifs.

    Un même tunnel logique peut être traversé plusieurs fois. Il ne faut donc
    pas regrouper toutes ses positions : un candidat hors tunnel ferme le
    passage courant, et un changement de groupe en ouvre un nouveau.
    """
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


def detect(
    points: list[list[float]],
    dataset_id: str,
    index: TunnelIndex,
    params: TunnelParams,
) -> list[dict]:
    """Détecte les tunnels traversés et retourne startKm/endKm/lengthM.

    Étapes :
      1. map_matching_2 → candidats retenus (edge_id, lon, lat)
      2. Filtrer edge_id ∈ index.by_way → tunnels traversés
      3. Position de chaque candidat via set_index dans la trace → km
      4. Découper chaque passage consécutif par groupId : startKm=min,
         endKm=max
      5. Filtre min_length_m
      6. Contrôle altimétrique optionnel
    """
    if len(points) < 2:
        raise ValueError("au moins 2 points sont requis")

    network_dir = Path(f"/srv/hermes/datasets/{dataset_id}/mm/")
    if not network_dir.exists():
        raise FileNotFoundError(
            f"mm/ absent pour dataset '{dataset_id}' (map-matching_2 --prepare non lancé)")

    # Ligne originale (2D)
    coords = [(p[0], p[1]) for p in points]
    line = LineString(coords)
    if line.length == 0:
        return []
    offsets_km = _cumulative_km(points)
    total_km = offsets_km[-1]
    if total_km == 0:
        return []

    # 1. Map-matching
    with tempfile.TemporaryDirectory(prefix="hermes-mm-") as tmp:
        candidates = _run_map_matching(points, network_dir, Path(tmp))

    # 2-3. Filtrer, projeter et conserver chaque passage séparément.
    occurrences = _tunnel_occurrences(candidates, index, line, offsets_km)

    # 4. Construire les tunnels détectés
    out = []
    for occurrence in occurrences:
        group = occurrence["group"]
        gid = group["groupId"]
        kms = occurrence["kms"]
        start_km = round(min(kms), 3)
        end_km = round(max(kms), 3)
        length_m = round((end_km - start_km) * 1000, 1)
        if length_m < params.min_length_m:
            continue

        altimetric_ok = None
        if params.altimetric_check:
            altimetric_ok = _check_altimetric(
                points, start_km, end_km, params.altimetric_tolerance_m)

        out.append({
            "id": f"t-{len(out)+1:03d}",
            "groupId": gid,
            "name": group.get("name"),
            "startKm": start_km,
            "endKm": end_km,
            "lengthM": length_m,
            "wayIds": group.get("wayIds", []),
            "altimetricOk": altimetric_ok,
        })
    return out


def _check_altimetric(points, start_km, end_km, tolerance_m):
    """Vérifie que la variation d'altitude est monotone sur le tunnel."""
    if not points or points[0].__len__() < 3:
        return None  # pas d'élévation
    # Cumul km + altitude
    cumul_km = [0.0]
    for i in range(1, len(points)):
        cumul_km.append(cumul_km[-1] + haversine_km(points[i - 1], points[i]))
    window = [(k, p[2]) for k, p in zip(cumul_km, points)
              if start_km <= k <= end_km and len(p) >= 3]
    if len(window) < 2:
        return None
    alt_in, alt_out = window[0][1], window[-1][1]
    d_total = window[-1][0] - window[0][0]
    if d_total <= 0:
        return None
    for k, alt in window:
        t = (k - window[0][0]) / d_total
        expected = alt_in + (alt_out - alt_in) * t
        if abs(alt - expected) > tolerance_m:
            return False
    return True

