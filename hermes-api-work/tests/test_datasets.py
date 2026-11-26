"""Tests de la génération de la configuration ORS des datasets."""

import yaml

from app import config, datasets


def test_ors_config_disables_landmarks(tmp_path, monkeypatch):
    dataset_id = "test-dataset"
    dataset_dir = tmp_path / dataset_id
    dataset_dir.mkdir()
    source_pbf = dataset_dir / "merged.osm.pbf"

    monkeypatch.setattr(config, "DATASETS_DIR", tmp_path)
    monkeypatch.setattr(config, "ORS_PORT", 8002)

    datasets._write_ors_config(dataset_id, source_pbf)

    generated = yaml.safe_load(
        (dataset_dir / "ors-config.yml").read_text()
    )
    profile_default = generated["ors"]["engine"]["profile_default"]
    assert (
        profile_default["build"]["preparation"]["methods"]["lm"]["enabled"]
        is False
    )


def test_zones_revisions_capture_current_revisions():
    assert datasets.zones_revisions([
        {"id": "zone-a", "revision": 3},
        {"id": "zone-b"},
    ]) == {"zone-a": 3, "zone-b": 1}
