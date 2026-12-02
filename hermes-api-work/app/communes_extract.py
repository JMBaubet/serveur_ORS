"""Génération de communes.geojson depuis les PBF régionaux complets.

La découpe du PBF servi à ORS tronque les ways aux limites du dataset. Une
relation administrative peut alors devenir incomplète et disparaître de
l'export. Ce module dessine les communes depuis les PBF Geofabrik complets,
puis rogne les polygones obtenus à la géométrie du dataset.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import subprocess
import tempfile
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable

from shapely.geometry import GeometryCollection, MultiPolygon, Polygon, shape
from shapely.geometry import mapping
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union
from shapely.validation import make_valid

from . import config
from .poly import region_geojson

logger = logging.getLogger("hermes.communes_extract")

ADMIN_LEVELS = frozenset({"4", "6", "8"})


class CommuneExtractionError(RuntimeError):
    """Erreur fatale de génération de communes.geojson."""


@dataclass(frozen=True)
class ExtractionInputs:
    regions: tuple[str, ...]
    source_pbfs: tuple[Path, ...]
    clip_zone: Polygon | MultiPolygon


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CommuneExtractionError(f"JSON illisible: {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise CommuneExtractionError(f"objet JSON attendu: {path}")
    return data


def _polygonal_parts(geometry) -> Iterable[Polygon]:
    if geometry.is_empty:
        return
    if geometry.geom_type == "Polygon":
        yield geometry
        return
    if geometry.geom_type == "MultiPolygon" or hasattr(geometry, "geoms"):
        for part in geometry.geoms:
            yield from _polygonal_parts(part)


def polygonal_union(geometry):
    """Valide une géométrie et ne conserve que ses composantes surfaciques."""
    if geometry.is_empty:
        return GeometryCollection()
    if not geometry.is_valid:
        try:
            geometry = make_valid(geometry)
        except Exception as exc:
            raise CommuneExtractionError(
                f"géométrie invalide impossible à réparer: {exc}"
            ) from exc
    parts = list(_polygonal_parts(geometry))
    if not parts:
        return GeometryCollection()
    return unary_union(parts)


def _feature_key(feature: dict) -> tuple:
    props = feature.get("properties") or {}
    ref = props.get("ref:INSEE") or props.get("ref:insee")
    if ref is not None and str(ref).strip():
        return ("ref", str(ref).strip())

    name = str(props.get("name") or "").strip()
    level = str(props.get("admin_level") or "").strip()
    if name:
        return ("name_level", name, level)

    osm_ref = (
        feature.get("id")
        or props.get("@id")
        or props.get("osm_id")
        or props.get("id")
    )
    return ("osm", str(osm_ref or ""), level)


def _feature_label(feature: dict) -> str:
    props = feature.get("properties") or {}
    return str(
        props.get("name")
        or props.get("ref:INSEE")
        or props.get("@id")
        or "<sans nom>"
    )


def filter_source_features(features: list[dict]) -> list[dict]:
    """Filtre les niveaux administratifs nommés et répare les géométries."""
    out: list[dict] = []
    for feature in features:
        props = feature.get("properties") or {}
        level = str(props.get("admin_level") or "").strip()
        if level not in ADMIN_LEVELS:
            continue
        if not str(props.get("name") or "").strip():
            logger.debug(
                "[aux] feature sans nom ignorée (id=%s)",
                feature.get("id"),
            )
            continue
        geometry_json = feature.get("geometry")
        if not geometry_json:
            continue
        try:
            geometry = polygonal_union(shape(geometry_json))
        except Exception as exc:
            logger.warning(
                "[aux] géométrie de commune ignorée (%s): %s",
                _feature_label(feature), exc,
            )
            continue
        if geometry.is_empty or geometry.area <= 0:
            continue
        out.append({
            "type": "Feature",
            "id": feature.get("id"),
            "properties": dict(props),
            "geometry": mapping(geometry),
        })
    return out


def merge_duplicate_features(features: list[dict]) -> list[dict]:
    """Fusionne les communes présentes dans plusieurs régions Geofabrik."""
    merged: dict[tuple, dict] = {}
    for feature in features:
        key = _feature_key(feature)
        current = merged.get(key)
        if current is None:
            merged[key] = {
                **feature,
                "properties": dict(feature.get("properties") or {}),
            }
            continue

        geometry = unary_union([
            shape(current["geometry"]),
            shape(feature["geometry"]),
        ])
        current["geometry"] = mapping(geometry)
    return list(merged.values())


def clip_commune_features(
    source_features: list[dict],
    clip_zone,
) -> list[dict]:
    """Rogne les communes à la zone et vérifie qu'aucune surface n'est perdue."""
    zone = polygonal_union(clip_zone)
    if zone.is_empty or zone.area <= 0:
        raise CommuneExtractionError("géométrie de découpe vide ou surfacique nulle")

    expected: dict[tuple, str] = {}
    intersections: list[tuple[dict, BaseGeometry]] = []
    for feature in source_features:
        geometry = polygonal_union(shape(feature["geometry"]))
        if geometry.is_empty or geometry.area <= 0:
            continue
        if not geometry.intersects(zone):
            continue

        try:
            clipped = polygonal_union(geometry.intersection(zone))
        except Exception as exc:
            raise CommuneExtractionError(
                f"découpe impossible pour {_feature_label(feature)}: {exc}"
            ) from exc
        if clipped.is_empty or clipped.area <= 0:
            continue

        expected[_feature_key(feature)] = _feature_label(feature)
        intersections.append((feature, clipped))

    clipped_features: list[dict] = []
    for feature, clipped in intersections:
        clipped_features.append({
            "type": "Feature",
            "id": feature.get("id"),
            "properties": dict(feature.get("properties") or {}),
            "geometry": mapping(clipped),
        })

    actual = {_feature_key(feature) for feature in clipped_features}
    missing = set(expected) - actual
    if missing:
        labels = sorted(expected[key] for key in missing)
        raise CommuneExtractionError(
            f"communes perdues à la découpe: {labels}"
        )
    return clipped_features


def _zone_geometry(zones: list[str], polygons_dir: Path):
    geometries = []
    for zone_id in zones:
        path = polygons_dir / f"{zone_id}.geojson"
        obj = _read_json(path)
        geometry_json = obj.get("geometry")
        if not geometry_json:
            raise CommuneExtractionError(
                f"géométrie absente pour la zone {zone_id}: {path}"
            )
        geometries.append(shape(geometry_json))
    return polygonal_union(unary_union(geometries))


def _regions_intersecting_bbox(
    bbox: tuple[float, float, float, float],
    regions_index: dict,
) -> list[str]:
    min_lon, min_lat, max_lon, max_lat = bbox
    hits = []
    for region_id, info in regions_index.items():
        rb = info.get("bbox")
        if not rb or len(rb) != 4:
            continue
        if not (
            max_lon < rb[0]
            or min_lon > rb[2]
            or max_lat < rb[1]
            or min_lat > rb[3]
        ):
            hits.append(region_id)
    return sorted(hits)


def _region_zone(
    regions: list[str],
    pbf_dir: Path,
    regions_index: dict,
):
    geometries = []
    for region_id in regions:
        info = regions_index.get(region_id)
        if not info:
            raise CommuneExtractionError(
                f"région absente de regions.json: {region_id}"
            )
        geometry_json = region_geojson(info, pbf_dir)
        if not geometry_json:
            raise CommuneExtractionError(
                f"contour et bbox absents pour la région {region_id}"
            )
        geometries.append(shape(geometry_json))
    return polygonal_union(unary_union(geometries))


def resolve_inputs(
    dataset_dir: Path,
    pbf_dir: Path = config.PBF_DIR,
    polygons_dir: Path = config.POLYGONS_DIR,
) -> ExtractionInputs:
    """Résout les PBF régionaux et la géométrie de découpe du dataset."""
    manifest = _read_json(dataset_dir / "manifest.json")
    regions_index = _read_json(pbf_dir / "regions.json")

    zones = manifest.get("zones") or []
    regions = manifest.get("regions") or []
    if bool(zones) == bool(regions):
        raise CommuneExtractionError(
            "manifest.json doit définir soit regions, soit zones"
        )

    if zones:
        clip_zone = _zone_geometry(list(zones), polygons_dir)
        min_lon, min_lat, max_lon, max_lat = clip_zone.bounds
        selected_regions = _regions_intersecting_bbox(
            (min_lon, min_lat, max_lon, max_lat),
            regions_index,
        )
        if not selected_regions:
            raise CommuneExtractionError(
                "aucune région Geofabrik n'intersecte les zones du dataset"
            )
    else:
        selected_regions = [str(region) for region in regions]
        clip_zone = _region_zone(selected_regions, pbf_dir, regions_index)

    source_pbfs = []
    for region_id in selected_regions:
        path = pbf_dir / f"{region_id}.osm.pbf"
        if not path.is_file():
            raise CommuneExtractionError(
                f"PBF régional complet absent: {path}"
            )
        source_pbfs.append(path)

    return ExtractionInputs(
        regions=tuple(selected_regions),
        source_pbfs=tuple(source_pbfs),
        clip_zone=clip_zone,
    )


def _run(command: list[str], step: str) -> None:
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        raise CommuneExtractionError(f"{step}: exécution impossible: {exc}") from exc
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()[-2000:]
        raise CommuneExtractionError(
            f"{step} échoué (rc={result.returncode}): {detail}"
        )


def _atomic_geojson_write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    try:
        with tmp.open("w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, separators=(",", ":"))
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, 0o640)
        os.replace(tmp, path)
    except Exception:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def build_communes_geojson(
    dataset_id: str,
    output: Path | None = None,
    *,
    datasets_dir: Path = config.DATASETS_DIR,
    pbf_dir: Path = config.PBF_DIR,
    polygons_dir: Path = config.POLYGONS_DIR,
    osmium: str = config.OSMIUM,
) -> dict:
    """Génère l'artefact communes.geojson pour un dataset."""
    dataset_dir = datasets_dir / dataset_id
    if not dataset_dir.is_dir():
        raise CommuneExtractionError(f"dataset inexistant: {dataset_id}")
    output = output or dataset_dir / "communes.geojson"
    inputs = resolve_inputs(dataset_dir, pbf_dir, polygons_dir)

    logger.info(
        "[aux] communes source: PBF régionaux complets %s",
        ", ".join(inputs.regions),
    )
    with tempfile.TemporaryDirectory(
        prefix=".communes-extract-", dir=dataset_dir,
    ) as tmpdir:
        tmp = Path(tmpdir)
        combined_pbf = inputs.source_pbfs[0]
        if len(inputs.source_pbfs) > 1:
            raw_merged = tmp / "regions_raw.osm.pbf"
            _run(
                [
                    osmium, "merge",
                    *[str(path) for path in inputs.source_pbfs],
                    "-o", str(raw_merged), "--overwrite",
                ],
                "fusion des PBF régionaux",
            )

            # `osmium merge` conserve toutes les versions d'un objet. Si les
            # PBF régionaux ont été téléchargés à des dates différentes, le
            # fichier fusionné contient plusieurs versions du même objet, ce
            # que `osmium export` refuse ("Node ID twice in input").
            # `time-filter` ne garde que la version la plus récente à la date
            # donnée, ce qui déduplique mécaniquement.
            snapshot_ts = (
                datetime.now(timezone.utc) + timedelta(days=1)
            ).strftime("%Y-%m-%dT%H:%M:%SZ")
            combined_pbf = tmp / "regions.osm.pbf"
            _run(
                [
                    osmium, "time-filter", str(raw_merged),
                    snapshot_ts,
                    "-o", str(combined_pbf), "--overwrite",
                ],
                "déduplication temporelle des PBF régionaux",
            )

        admin_pbf = tmp / "admin.osm.pbf"
        full_geojson = tmp / "communes_full.geojson"
        _run(
            [
                osmium, "tags-filter", str(combined_pbf),
                "r/boundary=administrative",
                "-o", str(admin_pbf), "--overwrite",
            ],
            "extraction des relations administratives",
        )
        _run(
            [
                osmium, "export", str(admin_pbf),
                "-f", "geojson",
                "--geometry-types=polygon,multipolygon",
                "-o", str(full_geojson), "--overwrite",
            ],
            "export des polygones administratifs",
        )

        source = _read_json(full_geojson)
        features = source.get("features") or []
        if not isinstance(features, list):
            raise CommuneExtractionError("FeatureCollection source invalide")

        filtered = filter_source_features(features)
        merged = merge_duplicate_features(filtered)
        clipped = clip_commune_features(merged, inputs.clip_zone)
        if not clipped:
            raise CommuneExtractionError(
                "aucune commune surfacique après découpe"
            )

        result = {"type": "FeatureCollection", "features": clipped}
        _atomic_geojson_write(output, result)

    logger.info(
        "[aux] communes.geojson: %d source(s) -> %d découpée(s), %d octets",
        len(merged), len(clipped), output.stat().st_size,
    )
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Génère communes.geojson depuis les PBF régionaux complets",
    )
    parser.add_argument("dataset_id")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO,
        format="[%(name)s] %(message)s",
    )
    try:
        build_communes_geojson(args.dataset_id, args.output)
    except CommuneExtractionError as exc:
        parser.exit(1, f"ERREUR: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
