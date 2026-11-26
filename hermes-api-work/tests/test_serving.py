"""Tests du dataset sélectionné et de son état global."""
import asyncio
import json

from app import config, dataset_state, serving


def _dataset(tmp_path, dataset_id="ds", *, markers=True):
    root = tmp_path / dataset_id
    root.mkdir()
    (root / "manifest.json").write_text(json.dumps({"id": dataset_id}))
    if markers:
        (root / "merged.osm.pbf").write_bytes(b"pbf")
        (root / "ors-config.yml").write_text("server: {}\n")
        (root / "communes.geojson").write_text(
            '{"type":"FeatureCollection","features":[]}'
        )
        (root / "tunnels-logiques.json").write_text("[]")
        (root / "mm").mkdir()
        (root / "mm" / "graph.bin").write_bytes(b"graph")
        for artifact in ("pbf", "ors", "communes", "tunnels", "mm"):
            dataset_state.write_artifact(dataset_id, artifact, "ready")
    return root


def _patch_systemd(monkeypatch, *, running=False, ready=False, fail_start=False):
    calls = []

    async def is_running(dataset_id):
        return running and dataset_id == "ds"

    async def stop_all():
        calls.append(("stop_all",))

    async def start(dataset_id):
        calls.append(("start", dataset_id))
        if fail_start:
            raise RuntimeError("systemctl failed")

    async def health():
        return ready

    monkeypatch.setattr(serving.systemd, "is_running", is_running)
    monkeypatch.setattr(serving.systemd, "stop_all_ors", stop_all)
    monkeypatch.setattr(serving.systemd, "start", start)
    monkeypatch.setattr(serving, "_health_ready", health)
    return calls


def test_no_selection(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATASETS_DIR", tmp_path)
    state = asyncio.run(serving.get_state())
    assert state["state"] == "none"
    assert state["stateLabel"] == "Aucun"


def test_serving_path_is_inside_datasets(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATASETS_DIR", tmp_path)
    assert serving.serving_path() == tmp_path / ".serving" / "serving.json"


def test_legacy_serving_file_is_migrated_on_read(tmp_path, monkeypatch):
    datasets = tmp_path / "datasets"
    datasets.mkdir()
    monkeypatch.setattr(config, "DATASETS_DIR", datasets)
    legacy = tmp_path / "serving.json"
    legacy.write_text('{"datasetId":"legacy"}')

    assert serving._read_selection()["datasetId"] == "legacy"
    migrated = datasets / ".serving" / "serving.json"
    assert json.loads(migrated.read_text())["datasetId"] == "legacy"


def test_selected_dataset_is_started(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATASETS_DIR", tmp_path)
    monkeypatch.setattr(serving, "BUILD_LOCK", tmp_path / "build.lock")
    _dataset(tmp_path)
    calls = _patch_systemd(monkeypatch)

    started = asyncio.run(serving.select_dataset("ds"))
    assert started["state"] == "starting"
    assert calls == [("stop_all",), ("start", "ds")]
    saved = json.loads(serving.serving_path().read_text())
    assert saved["datasetId"] == "ds"


def test_active_requires_running_and_health(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATASETS_DIR", tmp_path)
    monkeypatch.setattr(serving, "BUILD_LOCK", tmp_path / "build.lock")
    _dataset(tmp_path)
    serving._write_selection({"datasetId": "ds"})
    _patch_systemd(monkeypatch, running=True, ready=True)
    assert asyncio.run(serving.get_state())["state"] == "active"


def test_build_keeps_selected_waiting(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATASETS_DIR", tmp_path)
    lock = tmp_path / "build.lock"
    monkeypatch.setattr(serving, "BUILD_LOCK", lock)
    _dataset(tmp_path)
    serving._write_selection({"datasetId": "ds"})
    lock.touch()
    state = asyncio.run(serving.get_state())
    assert state["state"] == "waiting"
    assert state["reason"] == "construction en cours"


def test_new_build_does_not_replace_selection(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATASETS_DIR", tmp_path)
    monkeypatch.setattr(serving, "BUILD_LOCK", tmp_path / "build.lock")
    _dataset(tmp_path, "selected")
    _dataset(tmp_path, "new")
    serving._write_selection({"datasetId": "selected"})
    calls = _patch_systemd(monkeypatch)

    result = asyncio.run(serving.resume_after_build("new"))
    assert result["datasetId"] == "selected"
    assert result["state"] == "starting"
    assert calls[-1] == ("start", "selected")


def test_start_failure_keeps_selection(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATASETS_DIR", tmp_path)
    monkeypatch.setattr(serving, "BUILD_LOCK", tmp_path / "build.lock")
    _dataset(tmp_path)
    _patch_systemd(monkeypatch, fail_start=True)

    result = asyncio.run(serving.select_dataset("ds"))
    assert result["state"] == "failed"
    assert json.loads(serving.serving_path().read_text())["datasetId"] == "ds"


def test_rebuild_keeps_selection(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATASETS_DIR", tmp_path)
    monkeypatch.setattr(serving, "BUILD_LOCK", tmp_path / "build.lock")
    serving._write_selection({"datasetId": "ds"})
    serving.mark_rebuild("ds")
    saved = json.loads(serving.serving_path().read_text())
    assert saved["datasetId"] == "ds"
    assert saved["pendingRebuild"] is True


def test_stopped_state(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATASETS_DIR", tmp_path)
    monkeypatch.setattr(serving, "BUILD_LOCK", tmp_path / "build.lock")
    _dataset(tmp_path)
    serving._write_selection({"datasetId": "ds"})
    serving.mark_stopped("ds")
    _patch_systemd(monkeypatch)
    state = asyncio.run(serving.get_state())
    assert state["state"] == "stopped"
    assert state["datasetId"] == "ds"


def test_stopped_selection_can_start_again(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATASETS_DIR", tmp_path)
    monkeypatch.setattr(serving, "BUILD_LOCK", tmp_path / "build.lock")
    _dataset(tmp_path)
    serving._write_selection({"datasetId": "ds"})
    serving.mark_stopped("ds")
    serving.mark_start_requested("ds")
    _patch_systemd(monkeypatch)

    state = asyncio.run(serving.get_state())
    assert state["state"] == "starting"
    assert state["datasetId"] == "ds"
