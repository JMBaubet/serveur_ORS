"""Tests de génération de communes.geojson depuis les PBF complets."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from shapely.geometry import Polygon, box, mapping, shape

from app import communes_extract


def _feature(name, geometry, *, level="8", ref=None, feature_id=None):
    props = {"name": name, "admin_level": level}
    if ref:
        props["ref:INSEE"] = ref
    return {
        "type": "Feature",
        "id": feature_id,
        "properties": props,
        "geometry": mapping(geometry),
    }


def test_clip_conserve_commune_de_bord_et_proprietes():
    source = _feature(
        "Bagnères-de-Bigorre",
        box(0, 0, 15, 10),
        ref="65059",
    )

    clipped = communes_extract.clip_commune_features(
        [source], box(0, 0, 10, 10)
    )

    assert len(clipped) == 1
    assert clipped[0]["properties"] == source["properties"]
    assert shape(clipped[0]["geometry"]).bounds == pytest.approx(
        (0, 0, 10, 10)
    )


def test_clip_ecarte_hors_zone_et_contact_lineaire():
    features = [
        _feature("Hors zone", box(20, 0, 30, 10)),
        _feature("Contact", box(10, 0, 20, 10)),
    ]

    assert communes_extract.clip_commune_features(
        features, box(0, 0, 10, 10)
    ) == []


def test_clip_repare_geometrie_invalide():
    bowtie = Polygon([
        (0, 0), (10, 10), (0, 10), (10, 0), (0, 0),
    ])
    source = _feature("Invalide", bowtie)

    clipped = communes_extract.clip_commune_features(
        [source], box(-1, -1, 11, 11)
    )

    assert len(clipped) == 1
    geometry = shape(clipped[0]["geometry"])
    assert geometry.is_valid
    assert geometry.area > 0


def test_clip_conserve_trous_multipolygon():
    with_hole = Polygon(
        [(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)],
        [[(4, 4), (6, 4), (6, 6), (4, 6), (4, 4)]],
    )
    source = _feature("Enclave", with_hole)

    clipped = communes_extract.clip_commune_features(
        [source], box(-1, -1, 11, 11)
    )

    geometry = shape(clipped[0]["geometry"])
    assert geometry.area == pytest.approx(96.0)
    assert len(geometry.interiors) == 1


def test_dedoublonnage_par_ref_insee_fusionne_les_regions():
    features = communes_extract.filter_source_features([
        _feature("Commune", box(0, 0, 5, 10), ref="12345"),
        _feature("Commune", box(5, 0, 10, 10), ref="12345"),
        _feature("Autre", box(10, 0, 15, 10), ref="67890"),
    ])

    merged = communes_extract.merge_duplicate_features(features)

    by_ref = {
        feature["properties"]["ref:INSEE"]: feature
        for feature in merged
    }
    assert set(by_ref) == {"12345", "67890"}
    assert shape(by_ref["12345"]["geometry"]).area == pytest.approx(100.0)


def test_filtre_admin_levels_source():
    features = [
        _feature("Pays", box(0, 0, 1, 1), level="2"),
        _feature("Région", box(0, 0, 1, 1), level="4"),
        _feature("Département", box(0, 0, 1, 1), level="6"),
        _feature("Commune", box(0, 0, 1, 1), level="8"),
        _feature("Quartier", box(0, 0, 1, 1), level="10"),
    ]

    filtered = communes_extract.filter_source_features(features)

    assert [f["properties"]["admin_level"] for f in filtered] == [
        "4", "6", "8",
    ]


def test_filtre_features_administratives_sans_nom():
    features = [
        _feature("Commune", box(0, 0, 1, 1)),
        _feature(None, box(1, 1, 2, 2), feature_id=123),
        _feature("   ", box(2, 2, 3, 3), feature_id=456),
    ]

    filtered = communes_extract.filter_source_features(features)

    assert [f["properties"]["name"] for f in filtered] == ["Commune"]


def _write_manifest(dataset_dir: Path, **extra):
    dataset_dir.mkdir(parents=True)
    (dataset_dir / "manifest.json").write_text(json.dumps({
        "id": dataset_dir.name,
        "status": "ready",
        **extra,
    }))


def test_resolve_inputs_zone_utilise_pbf_regional(tmp_path):
    datasets = tmp_path / "datasets"
    pbf_dir = tmp_path / "pbf"
    polygons = tmp_path / "polygons"
    dataset = datasets / "ds"
    for path in (pbf_dir, polygons):
        path.mkdir()
    _write_manifest(dataset, zones=["zone-a"])
    (polygons / "zone-a.geojson").write_text(json.dumps({
        "id": "zone-a",
        "geometry": mapping(box(0, 0, 10, 10)),
    }))
    (pbf_dir / "regions.json").write_text(json.dumps({
        "region-a": {"bbox": [-1, -1, 11, 11]},
    }))
    (pbf_dir / "region-a.osm.pbf").write_bytes(b"regional")

    inputs = communes_extract.resolve_inputs(
        dataset, pbf_dir, polygons
    )

    assert inputs.regions == ("region-a",)
    assert inputs.source_pbfs == (pbf_dir / "region-a.osm.pbf",)


def test_resolve_inputs_regions_utilise_contour_regional(tmp_path):
    datasets = tmp_path / "datasets"
    pbf_dir = tmp_path / "pbf"
    polygons = tmp_path / "polygons"
    dataset = datasets / "ds"
    for path in (pbf_dir, polygons):
        path.mkdir()
    _write_manifest(dataset, regions=["region-a"])
    (pbf_dir / "regions.json").write_text(json.dumps({
        "region-a": {
            "bbox": [0, 0, 10, 10],
            "poly": "region-a.poly",
        },
    }))
    (pbf_dir / "region-a.poly").write_text(
        "region-a\n1\n0 0\n10 0\n10 10\n0 10\nEND\nEND\n",
        encoding="utf-8",
    )
    (pbf_dir / "region-a.osm.pbf").write_bytes(b"regional")

    inputs = communes_extract.resolve_inputs(
        dataset, pbf_dir, polygons
    )

    assert inputs.regions == ("region-a",)
    assert inputs.clip_zone.area == pytest.approx(100.0)


def test_echec_conserve_artefact_precedent(tmp_path):
    datasets = tmp_path / "datasets"
    pbf_dir = tmp_path / "pbf"
    polygons = tmp_path / "polygons"
    dataset = datasets / "ds"
    for path in (pbf_dir, polygons):
        path.mkdir()
    _write_manifest(dataset, regions=["region-absente"])
    (pbf_dir / "regions.json").write_text(json.dumps({
        "region-absente": {"bbox": [0, 0, 10, 10]},
    }))
    output = dataset / "communes.geojson"
    output.write_text('{"type":"FeatureCollection","features":[]}')

    with pytest.raises(
        communes_extract.CommuneExtractionError,
        match="PBF régional complet absent",
    ):
        communes_extract.build_communes_geojson(
            "ds",
            output,
            datasets_dir=datasets,
            pbf_dir=pbf_dir,
            polygons_dir=polygons,
        )

    assert output.read_text() == '{"type":"FeatureCollection","features":[]}'


def test_build_ecrit_atomiquement_featurecollection(
    tmp_path, monkeypatch,
):
    datasets = tmp_path / "datasets"
    pbf_dir = tmp_path / "pbf"
    polygons = tmp_path / "polygons"
    dataset = datasets / "ds"
    for path in (pbf_dir, polygons):
        path.mkdir()
    _write_manifest(dataset, zones=["zone-a"])
    (polygons / "zone-a.geojson").write_text(json.dumps({
        "id": "zone-a",
        "geometry": mapping(box(0, 0, 10, 10)),
    }))
    (pbf_dir / "regions.json").write_text(json.dumps({
        "region-a": {"bbox": [0, 0, 10, 10]},
    }))
    (pbf_dir / "region-a.osm.pbf").write_bytes(b"regional")

    def fake_run(command, step):
        if "export" in command:
            output = Path(command[command.index("-o") + 1])
            output.write_text(json.dumps({
                "type": "FeatureCollection",
                "features": [
                    _feature("Commune", box(5, 0, 15, 10)),
                ],
            }))
            return
        if "tags-filter" in command:
            output = Path(command[command.index("-o") + 1])
            output.write_bytes(b"admin")
            return
        raise AssertionError(command)

    monkeypatch.setattr(communes_extract, "_run", fake_run)
    output = dataset / "communes.geojson"
    communes_extract.build_communes_geojson(
        "ds",
        output,
        datasets_dir=datasets,
        pbf_dir=pbf_dir,
        polygons_dir=polygons,
    )

    result = json.loads(output.read_text())
    assert result["type"] == "FeatureCollection"
    assert len(result["features"]) == 1
    assert shape(result["features"][0]["geometry"]).bounds == pytest.approx(
        (5, 0, 10, 10)
    )


def test_build_dedoublonne_les_pbf_regionaux_avant_export(
    tmp_path, monkeypatch,
):
    datasets = tmp_path / "datasets"
    pbf_dir = tmp_path / "pbf"
    polygons = tmp_path / "polygons"
    dataset = datasets / "ds"
    for path in (pbf_dir, polygons):
        path.mkdir()
    _write_manifest(dataset, regions=["region-a", "region-b"])
    (pbf_dir / "regions.json").write_text(json.dumps({
        "region-a": {"bbox": [0, 0, 5, 10]},
        "region-b": {"bbox": [5, 0, 10, 10]},
    }))
    for region in ("region-a", "region-b"):
        (pbf_dir / f"{region}.osm.pbf").write_bytes(b"regional")
    (pbf_dir / "region-a.poly").write_text(
        "region-a\n1\n0 0\n5 0\n5 10\n0 10\nEND\nEND\n",
        encoding="utf-8",
    )
    (pbf_dir / "region-b.poly").write_text(
        "region-b\n1\n5 0\n10 0\n10 10\n5 10\nEND\nEND\n",
        encoding="utf-8",
    )

    commands = []

    def fake_run(command, step):
        commands.append(command)
        output = Path(command[command.index("-o") + 1])
        if "merge" in command:
            output.write_bytes(b"merged")
        elif "time-filter" in command:
            assert Path(command[2]).name == "regions_raw.osm.pbf"
            output.write_bytes(b"deduplicated")
        elif "tags-filter" in command:
            output.write_bytes(b"admin")
        elif "export" in command:
            output.write_text(json.dumps({
                "type": "FeatureCollection",
                "features": [
                    _feature("Commune", box(0, 0, 10, 10)),
                ],
            }))
        else:
            raise AssertionError(command)

    monkeypatch.setattr(communes_extract, "_run", fake_run)

    communes_extract.build_communes_geojson(
        "ds",
        datasets_dir=datasets,
        pbf_dir=pbf_dir,
        polygons_dir=polygons,
    )

    operation_names = [
        next(name for name in ("merge", "time-filter", "tags-filter", "export")
             if name in command)
        for command in commands
    ]
    assert operation_names == ["merge", "time-filter", "tags-filter", "export"]


@pytest.mark.skipif(shutil.which("osmium") is None, reason="osmium absent")
def test_pipeline_osmium_relation_complete_puis_clip(tmp_path):
    datasets = tmp_path / "datasets"
    pbf_dir = tmp_path / "pbf"
    polygons = tmp_path / "polygons"
    dataset = datasets / "ds"
    for path in (pbf_dir, polygons):
        path.mkdir()
    _write_manifest(dataset, zones=["zone-a"])
    (polygons / "zone-a.geojson").write_text(json.dumps({
        "id": "zone-a",
        "geometry": mapping(box(0, 0, 5, 10)),
    }))
    (pbf_dir / "regions.json").write_text(json.dumps({
        "region-a": {"bbox": [0, 0, 10, 10]},
    }))

    source_osm = tmp_path / "region.osm"
    source_osm.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<osm version="0.6">
  <node id="1" lat="0" lon="0"/>
  <node id="2" lat="0" lon="10"/>
  <node id="3" lat="10" lon="10"/>
  <node id="4" lat="10" lon="0"/>
  <way id="100"><nd ref="1"/><nd ref="2"/></way>
  <way id="101"><nd ref="2"/><nd ref="3"/></way>
  <way id="102"><nd ref="3"/><nd ref="4"/></way>
  <way id="103"><nd ref="4"/><nd ref="1"/></way>
  <relation id="200">
    <member type="way" ref="100" role="outer"/>
    <member type="way" ref="101" role="outer"/>
    <member type="way" ref="102" role="outer"/>
    <member type="way" ref="103" role="outer"/>
    <tag k="type" v="boundary"/>
    <tag k="boundary" v="administrative"/>
    <tag k="admin_level" v="8"/>
    <tag k="name" v="Commune test"/>
    <tag k="ref:INSEE" v="12345"/>
  </relation>
</osm>
""",
        encoding="utf-8",
    )
    subprocess.run(
        ["osmium", "cat", str(source_osm), "-o",
         str(pbf_dir / "region-a.osm.pbf"), "--overwrite"],
        check=True,
        capture_output=True,
        text=True,
    )

    output = dataset / "communes.geojson"
    communes_extract.build_communes_geojson(
        "ds",
        output,
        datasets_dir=datasets,
        pbf_dir=pbf_dir,
        polygons_dir=polygons,
    )

    result = json.loads(output.read_text())
    assert len(result["features"]) == 1
    feature = result["features"][0]
    assert feature["properties"]["name"] == "Commune test"
    assert feature["properties"]["ref:INSEE"] == "12345"
    assert shape(feature["geometry"]).area == pytest.approx(50.0)
