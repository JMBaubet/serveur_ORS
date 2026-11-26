"""Tests de dérivation des états individuels d'un dataset."""
import json

import pytest

from app import config, dataset_state


def artifacts(pbf="ready", ors="ready", communes="ready", tunnels="ready", mm="ready"):
    return {
        name: {"state": state}
        for name, state in {
            "pbf": pbf,
            "ors": ors,
            "communes": communes,
            "tunnels": tunnels,
            "mm": mm,
        }.items()
    }


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        (artifacts(pbf="building"), "initializing"),
        (artifacts(ors="building"), "building"),
        (artifacts(), "ready"),
        (artifacts(pbf="failed"), "unavailable"),
        (artifacts(ors="failed"), "unavailable"),
        (artifacts(communes="failed"), "degradedCommunes"),
        (artifacts(tunnels="failed"), "degradedTunnels"),
        (artifacts(mm="failed"), "degradedTunnels"),
        (artifacts(communes="failed", mm="failed"), "degradedAux"),
        (artifacts(tunnels="pending"), "building"),
    ],
)
def test_derive_state(values, expected):
    assert dataset_state.derive_state(values)[0] == expected


def test_legacy_status_mapping():
    assert dataset_state.legacy_status("initializing") == "preparing"
    assert dataset_state.legacy_status("building") == "preparing"
    assert dataset_state.legacy_status("ready") == "ready"
    assert dataset_state.legacy_status("degradedTunnels") == "ready"
    assert dataset_state.legacy_status("unavailable") == "failed"


def test_mm_directory_alone_is_not_ready(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATASETS_DIR", tmp_path)
    root = tmp_path / "ds"
    root.mkdir()
    (root / "merged.osm.pbf").write_bytes(b"pbf")
    (root / "ors-config.yml").write_text("server: {}\n")
    (root / "communes.geojson").write_text('{"type":"FeatureCollection"}')
    (root / "tunnels-logiques.json").write_text("[]")
    (root / "mm").mkdir()
    (root / "mm" / "partial.bin").write_bytes(b"partial")
    dataset_state.write_artifact("ds", "pbf", "ready")
    dataset_state.write_artifact("ds", "ors", "ready")
    dataset_state.write_artifact("ds", "communes", "ready")
    dataset_state.write_artifact("ds", "tunnels", "ready")

    summary = dataset_state.summarize("ds")
    assert summary["state"] == "building"
    assert summary["phase"] == "mm"
    assert summary["artifacts"]["mm"]["state"] == "pending"


def test_mm_ready_marker_completes_dataset(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATASETS_DIR", tmp_path)
    root = tmp_path / "ds"
    root.mkdir()
    (root / "merged.osm.pbf").write_bytes(b"pbf")
    (root / "ors-config.yml").write_text("server: {}\n")
    (root / "communes.geojson").write_text('{"type":"FeatureCollection"}')
    (root / "tunnels-logiques.json").write_text("[]")
    (root / "mm").mkdir()
    (root / "mm" / "graph.bin").write_bytes(b"graph")
    for artifact in ("pbf", "ors", "communes", "tunnels", "mm"):
        dataset_state.write_artifact("ds", artifact, "ready")
    summary = dataset_state.summarize("ds")
    assert summary["state"] == "ready"
    assert summary["stateLabel"] == "Prêt"
    assert summary["phase"] is None


def test_migrate_legacy_does_not_adopt_mm(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATASETS_DIR", tmp_path)
    root = tmp_path / "ds"
    root.mkdir()
    (root / "manifest.json").write_text(
        json.dumps({"id": "ds", "status": "ready"})
    )
    (root / "merged.osm.pbf").write_bytes(b"pbf")
    (root / "ors-config.yml").write_text("server: {}\n")
    (root / "graphs").mkdir()
    (root / "graphs" / "graph.bin").write_bytes(b"graph")
    (root / "communes.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": []})
    )
    (root / "tunnels-logiques.json").write_text("[]")
    (root / "mm").mkdir()
    (root / "mm" / "partial.bin").write_bytes(b"partial")

    dataset_state.migrate_legacy("ds")
    summary = dataset_state.summarize("ds")
    assert summary["artifacts"]["pbf"]["state"] == "ready"
    assert summary["artifacts"]["ors"]["state"] == "ready"
    assert summary["artifacts"]["communes"]["state"] == "ready"
    assert summary["artifacts"]["tunnels"]["state"] == "ready"
    assert summary["artifacts"]["mm"]["state"] == "pending"
    assert summary["state"] == "building"


def test_enrich_manifest_preserves_identity_and_updates_status(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATASETS_DIR", tmp_path)
    root = tmp_path / "ds"
    root.mkdir()
    (root / "merged.osm.pbf").write_bytes(b"pbf")
    dataset_state.write_artifact("ds", "pbf", "ready")
    data = dataset_state.enrich_manifest("ds", {"id": "ds", "status": "failed"})
    assert data["id"] == "ds"
    assert data["state"] == "building"
    assert data["status"] == "preparing"


def test_ready_marker_without_file_is_failed(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATASETS_DIR", tmp_path)
    (tmp_path / "ds").mkdir()
    dataset_state.write_artifact("ds", "pbf", "ready")
    assert dataset_state.read_artifact("ds", "pbf")["state"] == "ready"
    assert dataset_state.read_artifacts("ds")["pbf"]["state"] == "failed"
    assert dataset_state.summarize("ds")["state"] == "unavailable"
