"""Tests HTTP des états dataset et du dataset servi."""
import json

import pytest

from app import aux, config, dataset_state, main, polygons, serving
from asgi_client import ASGIClient


def _ready_dataset(dataset_id: str):
    root = config.DATASETS_DIR / dataset_id
    root.mkdir()
    (root / "manifest.json").write_text(
        json.dumps({"id": dataset_id, "name": dataset_id, "status": "ready"})
    )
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


@pytest.fixture
def client(tmp_path, monkeypatch):
    datasets = tmp_path / "datasets"
    pbf = tmp_path / "pbf"
    logs = tmp_path / "logs"
    polygons = tmp_path / "polygons"
    run = tmp_path / "run"
    for directory in (datasets, pbf, logs, polygons, run):
        directory.mkdir()

    monkeypatch.setattr(config, "DATASETS_DIR", datasets)
    monkeypatch.setattr(config, "PBF_DIR", pbf)
    monkeypatch.setattr(config, "LOGS_DIR", logs)
    monkeypatch.setattr(config, "POLYGONS_DIR", polygons)
    monkeypatch.setattr(aux, "DATASETS_ROOT", datasets)
    monkeypatch.setattr(aux, "STATE_DIR", run)
    monkeypatch.setattr(aux, "AUX_LOCK", run / "aux-prepare.lock")
    monkeypatch.setattr(aux, "BUILD_LOCK", run / "build.lock")
    monkeypatch.setattr(aux, "AUX_RUN", run / "aux-prepare.json")
    monkeypatch.setattr(main, "STATE_DIR", run)
    monkeypatch.setattr(main, "LAST_ACTIVITY", run / "last-activity")
    monkeypatch.setattr(main, "BUILD_LOCK", run / "build.lock")
    monkeypatch.setattr(serving, "STATE_DIR", run)
    monkeypatch.setattr(serving, "BUILD_LOCK", run / "build.lock")

    yield ASGIClient(main.app)


def test_get_dataset_returns_degraded_state(client, tmp_path):
    root = config.DATASETS_DIR / "ds"
    root.mkdir()
    (root / "manifest.json").write_text(
        json.dumps({"id": "ds", "status": "ready"})
    )
    (root / "merged.osm.pbf").write_bytes(b"pbf")
    (root / "ors-config.yml").write_text("server: {}\n")
    (root / "tunnels-logiques.json").write_text("[]")
    (root / "mm").mkdir()
    (root / "mm" / "graph.bin").write_bytes(b"graph")
    for artifact, state in (
        ("pbf", "ready"),
        ("ors", "ready"),
        ("communes", "failed"),
        ("tunnels", "ready"),
        ("mm", "ready"),
    ):
        dataset_state.write_artifact("ds", artifact, state)

    response = client.get("/api/v1/datasets/ds")
    assert response.status_code == 200
    body = response.json()
    assert body["state"] == "degradedCommunes"
    assert body["status"] == "ready"
    assert body["artifacts"]["mm"]["state"] == "ready"


def test_list_datasets_returns_enriched_manifests(client):
    root = config.DATASETS_DIR / "listed"
    root.mkdir()
    (root / "manifest.json").write_text(
        json.dumps({"id": "listed", "status": "ready"})
    )
    dataset_state.write_artifact("listed", "pbf", "building")
    serving._write_selection({"datasetId": "listed"})

    response = client.get("/api/v1/datasets")
    assert response.status_code == 200
    body = response.json()
    assert len(body) == 1
    assert body[0]["id"] == "listed"
    assert body[0]["state"] == "initializing"
    assert body[0]["name"] is None
    assert body[0]["needsUpdate"] is False


def test_zone_revision_controls_needs_update(client):
    polygon = polygons.create_polygon(
        "zone-a",
        "Zone A",
        {
            "type": "Polygon",
            "coordinates": [[
                [7.0, 43.0],
                [7.1, 43.0],
                [7.1, 43.1],
                [7.0, 43.0],
            ]],
        },
    )
    root = config.DATASETS_DIR / "zones-ds"
    root.mkdir()
    (root / "manifest.json").write_text(json.dumps({
        "id": "zones-ds",
        "name": "Zones dataset",
        "regions": None,
        "zones": ["zone-a"],
        "zonesRevisions": {"zone-a": polygon["revision"]},
        "created_at": "2026-11-24T10:00:00Z",
        "status": "ready",
    }))
    dataset_state.write_artifact("zones-ds", "pbf", "ready")

    initial = client.get("/api/v1/datasets/zones-ds").json()
    assert initial["name"] == "Zones dataset"
    assert initial["needsUpdate"] is False
    assert initial["needsUpdateReason"] is None

    polygons.replace_polygon(
        "zone-a",
        "Zone A v2",
        polygon["geometry"],
    )
    changed = client.get("/api/v1/datasets/zones-ds").json()
    assert changed["needsUpdate"] is True
    assert changed["needsUpdateReason"] == "zones"


def test_legacy_zone_without_revisions_uses_created_at_fallback(client):
    polygons.create_polygon(
        "zone-legacy",
        "Zone legacy",
        {
            "type": "Polygon",
            "coordinates": [[
                [7.0, 43.0],
                [7.1, 43.0],
                [7.1, 43.1],
                [7.0, 43.0],
            ]],
        },
    )
    root = config.DATASETS_DIR / "legacy-zones"
    root.mkdir()
    (root / "manifest.json").write_text(json.dumps({
        "id": "legacy-zones",
        "regions": None,
        "zones": ["zone-legacy"],
        "zonesRevisions": None,
        "created_at": "2020-01-01T00:00:00Z",
        "status": "ready",
    }))
    dataset_state.write_artifact("legacy-zones", "pbf", "ready")

    body = client.get("/api/v1/datasets/legacy-zones").json()
    assert body["needsUpdate"] is True


def test_create_dataset_returns_initializing_state(client, monkeypatch):
    (config.PBF_DIR / "monaco.osm.pbf").write_bytes(b"pbf")

    async def fake_prepare(*args, **kwargs):
        return None

    monkeypatch.setattr(main, "_run_prepare", fake_prepare)
    response = client.post(
        "/api/v1/datasets",
        json={"name": "Monaco", "regions": ["monaco"]},
    )
    assert response.status_code == 202
    body = response.json()
    assert body["state"] == "initializing"
    assert body["phase"] == "pbf"
    assert body["runId"]
    manifest = json.loads(
        (config.DATASETS_DIR / "Monaco" / "manifest.json").read_text()
    )
    assert manifest["name"] == "Monaco"
    assert manifest["zonesRevisions"] is None


def test_aux_rejects_skip_mm(client):
    (config.DATASETS_DIR / "ds").mkdir()
    response = client.post(
        "/api/v1/datasets/ds/aux/prepare",
        json={"force": False, "skipMm": True},
    )
    assert response.status_code == 422


def test_serving_none(client):
    response = client.get("/api/v1/serving")
    assert response.status_code == 200
    assert response.json()["state"] == "none"


def test_select_serving_route(client, monkeypatch):
    async def fake_select(dataset_id):
        return {
            "datasetId": dataset_id,
            "state": "starting",
            "stateLabel": "En cours",
            "datasetState": "ready",
            "since": "2026-01-01T00:00:00Z",
            "reason": None,
        }

    monkeypatch.setattr(serving, "select_dataset", fake_select)
    response = client.put("/api/v1/serving/ds")
    assert response.status_code == 200
    assert response.json()["state"] == "starting"


def test_stop_and_start_preserve_serving_selection(client, monkeypatch):
    _ready_dataset("ds")
    serving._write_selection({"datasetId": "ds"})

    async def fake_stop(dataset_id):
        return None

    async def fake_stop_all():
        return None

    async def fake_start(dataset_id):
        return None

    async def not_running(dataset_id):
        return False

    async def health_not_ready():
        return False

    monkeypatch.setattr(main.systemd, "stop", fake_stop)
    monkeypatch.setattr(main.systemd, "stop_all_ors", fake_stop_all)
    monkeypatch.setattr(main.systemd, "start", fake_start)
    monkeypatch.setattr(main.systemd, "is_running", not_running)
    monkeypatch.setattr(serving, "_health_ready", health_not_ready)

    stopped = client.post("/api/v1/instances/ds/stop")
    assert stopped.status_code == 200
    serving_stopped = client.get("/api/v1/serving").json()
    assert serving_stopped["datasetId"] == "ds"
    assert serving_stopped["state"] == "stopped"

    started = client.post("/api/v1/instances/ds/start")
    assert started.status_code == 200
    serving_started = client.get("/api/v1/serving").json()
    assert serving_started["datasetId"] == "ds"
    assert serving_started["state"] == "starting"
