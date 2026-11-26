"""Tests de l'orchestration auxiliaire et de ses états persistés."""
import asyncio

import pytest
from pydantic import ValidationError

from app import aux, config, dataset_state


@pytest.fixture
def isolated_aux(tmp_path, monkeypatch):
    state = tmp_path / "run"
    state.mkdir()
    datasets = tmp_path / "datasets"
    datasets.mkdir()

    monkeypatch.setattr(config, "DATASETS_DIR", datasets)
    monkeypatch.setattr(aux, "DATASETS_ROOT", datasets)
    monkeypatch.setattr(aux, "STATE_DIR", state)
    monkeypatch.setattr(aux, "AUX_LOCK", state / "aux-prepare.lock")
    monkeypatch.setattr(aux, "BUILD_LOCK", state / "build.lock")
    monkeypatch.setattr(aux, "AUX_RUN", state / "aux-prepare.json")
    monkeypatch.setattr(aux, "AUX_LAST_ERROR", state / "aux-last-error")
    return {"tmp": tmp_path, "state": state, "datasets": datasets}


def _dataset(isolated_aux, dataset_id="ds", *, pbf_ready=False):
    root = isolated_aux["datasets"] / dataset_id
    root.mkdir()
    if pbf_ready:
        (root / "merged.osm.pbf").write_bytes(b"pbf")
        dataset_state.write_artifact(dataset_id, "pbf", "ready")
    return root


def test_file_status_helpers(tmp_path):
    missing = aux._file_status(tmp_path / "absent", "absent")
    assert missing.exists is False
    assert missing.state == "pending"

    path = tmp_path / "a.json"
    path.write_bytes(b"x" * 1234)
    status = aux._file_status(path, "a.json", {"state": "ready"})
    assert status.exists is True
    assert status.size_bytes == 1234
    assert status.state == "ready"
    assert status.modified_at.endswith("Z")

    directory = tmp_path / "mm"
    directory.mkdir()
    (directory / "a.bin").write_bytes(b"x" * 100)
    (directory / "b.bin").write_bytes(b"x" * 200)
    status = aux._file_status(directory, "mm/", {"state": "building"})
    assert status.size_bytes == 300
    assert status.state == "building"


def test_aux_prepare_rejects_skip_mm():
    with pytest.raises(ValidationError):
        aux.AuxPrepareRequest(**{"skipMm": True, "force": False})


def test_aux_status_response_alias():
    fs = aux.AuxFileStatus(name="c", exists=False)
    response = aux.AuxStatusResponse(
        datasetId="ds",
        communes=fs,
        tunnels=fs,
        mm=fs,
        preparing=False,
        loadedInMemory=False,
    )
    data = response.model_dump(by_alias=True)
    assert data["datasetId"] == "ds"
    assert data["communes"]["state"] == "pending"


def test_get_status_does_not_trust_mm_directory(isolated_aux):
    ds_id = "test-ds"
    root = _dataset(isolated_aux, ds_id, pbf_ready=True)
    (root / "mm").mkdir()
    (root / "mm" / "partial.bin").write_bytes(b"x")

    status = aux.get_status(ds_id)
    assert status.mm.exists is True
    assert status.mm.state == "pending"
    assert status.preparing is False


def test_get_status_per_dataset_preparing(isolated_aux):
    _dataset(isolated_aux, "ds-a", pbf_ready=True)
    _dataset(isolated_aux, "ds-b", pbf_ready=True)
    isolated_aux["state"].joinpath("aux-prepare.lock").touch()
    isolated_aux["state"].joinpath("aux-prepare.json").write_text(
        '{"datasetId":"ds-a","runId":"run-a","startedAt":"2026-01-01T00:00:00Z"}'
    )

    assert aux.get_status("ds-a").preparing is True
    assert aux.get_status("ds-b").preparing is False


def test_prepare_refuse_build_lock(isolated_aux):
    _dataset(isolated_aux, "ds", pbf_ready=True)
    isolated_aux["state"].joinpath("build.lock").touch()
    with pytest.raises(RuntimeError, match="build ORS en cours"):
        asyncio.run(aux.prepare("ds", aux.AuxPrepareRequest()))


def test_prepare_refuse_aux_lock(isolated_aux):
    _dataset(isolated_aux, "ds", pbf_ready=True)
    isolated_aux["state"].joinpath("aux-prepare.lock").touch()
    with pytest.raises(RuntimeError, match="déjà en cours"):
        asyncio.run(aux.prepare("ds", aux.AuxPrepareRequest()))


def test_prepare_requires_validated_pbf(isolated_aux):
    _dataset(isolated_aux, "ds")
    with pytest.raises(RuntimeError, match="PBF"):
        asyncio.run(aux.prepare("ds", aux.AuxPrepareRequest()))


def test_prepare_dataset_inexistant(isolated_aux):
    with pytest.raises(FileNotFoundError, match="inexistant"):
        asyncio.run(aux.prepare("absent", aux.AuxPrepareRequest()))


def test_prepare_ok_initializes_run(isolated_aux, monkeypatch):
    _dataset(isolated_aux, "ds", pbf_ready=True)
    launched = []

    async def fake_run(dataset_id, req, run_id):
        launched.append((dataset_id, req.force, run_id))

    monkeypatch.setattr(aux, "_run_prepare_aux", fake_run)
    response = asyncio.run(
        aux.prepare("ds", aux.AuxPrepareRequest(force=True))
    )
    assert response.status == "preparing"
    assert response.dataset_id == "ds"
    assert response.run_id
    assert isolated_aux["state"].joinpath("aux-prepare.lock").exists()
    assert isolated_aux["state"].joinpath("aux-prepare.json").exists()
    assert dataset_state.read_artifact("ds", "communes")["state"] == "building"


def test_failure_is_attached_to_current_artifact(isolated_aux):
    _dataset(isolated_aux, "ds", pbf_ready=True)
    dataset_state.write_artifact("ds", "communes", "ready")
    dataset_state.write_artifact("ds", "tunnels", "building")
    aux._fail_current_stage("ds", "run", "group_tunnels failed")
    marker = dataset_state.read_artifact("ds", "tunnels")
    assert marker["state"] == "failed"
    assert marker["error"] == "group_tunnels failed"


def test_reconcile_interrupted_aux(isolated_aux):
    _dataset(isolated_aux, "ds", pbf_ready=True)
    dataset_state.write_artifact("ds", "mm", "building")
    isolated_aux["state"].joinpath("aux-prepare.lock").touch()
    isolated_aux["state"].joinpath("aux-prepare.json").write_text(
        '{"datasetId":"ds","runId":"run","startedAt":"2026-01-01T00:00:00Z"}'
    )

    assert aux.reconcile_on_startup() == 1
    assert dataset_state.read_artifact("ds", "mm")["state"] == "failed"
    assert not isolated_aux["state"].joinpath("aux-prepare.lock").exists()
