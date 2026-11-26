"""Tests des URL .poly exposées par le catalogue Geofabrik."""

import asyncio
import json
from datetime import datetime, timezone

from app import geofabrik, regions_admin


FEATURES = [
    {
        "type": "Feature",
        "properties": {
            "id": "europe",
            "name": "Europe",
            "parent": None,
            "urls": {},
        },
        "geometry": None,
    },
    {
        "type": "Feature",
        "properties": {
            "id": "spain",
            "name": "Spain",
            "parent": "europe",
            "urls": {},
        },
        "geometry": None,
    },
    {
        "type": "Feature",
        "properties": {
            "id": "castilla-y-leon",
            "name": "Castilla y León",
            "parent": "spain",
            "urls": {
                "pbf": (
                    "https://download.geofabrik.de/europe/spain/"
                    "castilla-y-leon/castilla-y-leon-latest.osm.pbf"
                ),
                "poly": (
                    "https://download.geofabrik.de/europe/spain/"
                    "castilla-y-leon/castilla-y-leon.poly"
                ),
            },
        },
        "geometry": {
            "type": "Polygon",
            "coordinates": [[[-6.0, 40.0], [-1.0, 40.0],
                             [-1.0, 43.0], [-6.0, 43.0],
                             [-6.0, 40.0]]],
        },
    },
]


def _catalog():
    return {
        "fetched_at": "2026-11-21T00:00:00Z",
        "regions": geofabrik._transform(FEATURES),
    }


def test_transform_preserves_official_poly_url_and_public_view_hides_it():
    catalog = _catalog()
    region = next(
        r for r in catalog["regions"]
        if r["id"] == "europe/spain/castilla-y-leon"
    )

    assert region["_poly_url"].endswith(
        "/europe/spain/castilla-y-leon/castilla-y-leon.poly"
    )
    public = geofabrik.public_view(catalog)
    public_region = next(
        r for r in public["regions"]
        if r["id"] == "europe/spain/castilla-y-leon"
    )
    assert "_poly_url" not in public_region
    assert "_pbf_url" not in public_region


def test_constructed_poly_url_contains_region_directory():
    assert regions_admin._construct_poly_url(
        "europe/spain/castilla-y-leon"
    ) == (
        "https://download.geofabrik.de/europe/spain/"
        "castilla-y-leon/castilla-y-leon.poly"
    )


def test_resolve_add_prefers_catalog_poly_url(tmp_path, monkeypatch):
    monkeypatch.setattr(
        regions_admin, "REGIONS_JSON", tmp_path / "regions.json"
    )

    async def fake_catalog():
        return _catalog()

    monkeypatch.setattr(geofabrik, "get_catalog", fake_catalog)

    ctx = asyncio.run(regions_admin.resolve_add(
        "castilla-y-leon", "europe/spain/castilla-y-leon"
    ))

    assert ctx["poly_url"] == (
        "https://download.geofabrik.de/europe/spain/"
        "castilla-y-leon/castilla-y-leon.poly"
    )


def test_cache_without_schema_version_is_not_fresh(tmp_path, monkeypatch):
    cache_path = tmp_path / "geofabrik_catalog.json"
    monkeypatch.setattr(geofabrik, "_CATALOG_PATH", cache_path)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    cache_path.write_text(json.dumps({
        "fetched_at": now,
        "regions": [],
    }))
    assert geofabrik._is_cache_fresh() is False

    cache_path.write_text(json.dumps({
        "schema_version": geofabrik._CATALOG_SCHEMA_VERSION,
        "fetched_at": now,
        "regions": [],
    }))
    assert geofabrik._is_cache_fresh() is True
