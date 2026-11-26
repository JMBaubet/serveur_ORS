"""Tests du gestionnaire de jobs de téléchargement (T58).

Les appels réseau et le commit réel sont remplacés par des doublures ;
on vérifie le cycle de vie, la persistance disque et la reprise.
"""
import asyncio
import json

import pytest

from app import config, downloader, region_jobs

CTX_TEMPLATE = {
    "region_id": "monaco",
    "geofabrik_id": "europe/monaco",
    "pbf_url": "https://download.geofabrik.de/europe/monaco-latest.osm.pbf",
    "poly_url": "https://download.geofabrik.de/europe/monaco/monaco.poly",
    "bbox": [7.40, 43.72, 7.44, 43.76],
    "region": {},
}


@pytest.fixture(autouse=True)
def isolated_jobs(tmp_path, monkeypatch):
    pbf_dir = tmp_path / "pbf"
    pbf_dir.mkdir()
    monkeypatch.setattr(config, "PBF_DIR", pbf_dir)
    monkeypatch.setattr(config, "GEOFABRIK_MAX_ATTEMPTS", 3)
    monkeypatch.setattr(region_jobs, "_DOWNLOAD_LOCK", tmp_path / "download.lock")
    region_jobs._runtime.clear()
    region_jobs._tasks.clear()
    region_jobs._admission_lock = asyncio.Lock()
    yield {"pbf": pbf_dir, "tmp": tmp_path}
    region_jobs._runtime.clear()
    region_jobs._tasks.clear()


def install_fakes(monkeypatch, *, fail=None, block=None, add=True):
    async def resolve_add(region_id, geofabrik_id):
        return dict(CTX_TEMPLATE, region_id=region_id, geofabrik_id=geofabrik_id)

    async def resolve_update(region_id):
        return dict(CTX_TEMPLATE, region_id=region_id)

    async def add_region(ctx, *, on_phase=None, on_progress=None,
                         on_attempt=None, cancel_event=None):
        if fail is not None:
            raise fail
        if block is not None:
            await block.wait()
        if on_attempt is not None:
            on_attempt(1, 3, "")
        if on_phase is not None:
            on_phase("downloading_pbf")
        if on_progress is not None:
            on_progress("pbf", 50, 100)
        if on_phase is not None:
            on_phase("committing")
        return {
            "id": ctx["region_id"],
            "size_bytes": 100,
            "updated_at": "2026-01-01T00:00:00Z",
        }

    async def update_region(ctx, *, on_phase=None, on_progress=None,
                            on_attempt=None, cancel_event=None):
        if fail is not None:
            raise fail
        if block is not None:
            await block.wait()
        if on_phase is not None:
            on_phase("downloading_pbf")
        if on_progress is not None:
            on_progress("pbf", 75, 100)
        return {
            "id": ctx["region_id"],
            "updated_at": "2026-01-01T00:00:00Z",
            "affected_datasets": [],
        }

    monkeypatch.setattr(region_jobs.regions_admin, "resolve_add", resolve_add)
    monkeypatch.setattr(region_jobs.regions_admin, "resolve_update", resolve_update)
    monkeypatch.setattr(region_jobs.regions_admin, "add_region", add_region)
    monkeypatch.setattr(region_jobs.regions_admin, "update_region", update_region)


def test_add_job_reaches_done(monkeypatch):
    install_fakes(monkeypatch)

    async def scenario():
        job = await region_jobs.start_add("Monaco", "europe/monaco")
        assert job["status"] == "queued"
        assert job["region_id"] == "monaco"
        task = region_jobs._tasks[job["job_id"]]
        await task
        return region_jobs.get_job(job["job_id"])

    final = asyncio.run(scenario())
    assert final["status"] == "done"
    assert final["percent"] == 100
    assert final["result"]["id"] == "monaco"
    assert final["attempt"] == 1


def test_failed_job_exposes_error(monkeypatch):
    install_fakes(monkeypatch, fail=downloader.DownloadError("connexion bloquée"))

    async def scenario():
        job = await region_jobs.start_add("monaco", "europe/monaco")
        await region_jobs._tasks[job["job_id"]]
        return region_jobs.get_job(job["job_id"])

    final = asyncio.run(scenario())
    assert final["status"] == "failed"
    assert "connexion bloquée" in final["error"]


def test_second_start_is_busy(monkeypatch):
    async def scenario():
        block = asyncio.Event()
        install_fakes(monkeypatch, block=block)
        first = await region_jobs.start_add("monaco", "europe/monaco")
        with pytest.raises(region_jobs.JobBusy) as exc:
            await region_jobs.start_add("andorra", "europe/andorra")
        assert exc.value.job_id == first["job_id"]
        block.set()
        await region_jobs._tasks[first["job_id"]]

    asyncio.run(scenario())


def test_validation_error_propagates(monkeypatch):
    async def resolve_add(region_id, geofabrik_id):
        raise FileExistsError("région existe déjà: monaco")

    monkeypatch.setattr(region_jobs.regions_admin, "resolve_add", resolve_add)

    async def scenario():
        with pytest.raises(FileExistsError):
            await region_jobs.start_add("monaco", "europe/monaco")

    asyncio.run(scenario())


def test_reconcile_marks_interrupted(isolated_jobs):
    directory = region_jobs.jobs_dir()
    directory.mkdir(parents=True)
    job_id = "dl-20260101T000000-abcdef"
    job = {
        "job_id": job_id,
        "action": "add",
        "region_id": "monaco",
        "geofabrik_id": "europe/monaco",
        "status": "downloading_pbf",
        "started_at": "2026-01-01T00:00:00Z",
    }
    (directory / f"{job_id}.json").write_text(json.dumps(job))

    count = region_jobs.reconcile_on_startup()

    assert count == 1
    got = region_jobs.get_job(job_id)
    assert got["status"] == "interrupted"
    assert "Reprendre" in got["error"]


def test_resume_reuses_partial_size(monkeypatch, isolated_jobs):
    directory = region_jobs.jobs_dir()
    directory.mkdir(parents=True)
    job_id = "dl-20260101T000000-ghijkl"
    partial = config.PBF_DIR / ".tmp-monaco.osm.pbf"
    partial.write_bytes(b"x" * 123)
    (directory / f"{job_id}.json").write_text(json.dumps({
        "job_id": job_id,
        "action": "update",
        "region_id": "monaco",
        "geofabrik_id": "europe/monaco",
        "status": "interrupted",
        "bytes_downloaded": 0,
        "started_at": "2026-01-01T00:00:00Z",
    }))
    install_fakes(monkeypatch)

    async def scenario():
        job = region_jobs.resume_job(job_id)
        assert job["status"] == "queued"
        assert job["bytes_downloaded"] == 123
        await region_jobs._tasks[job_id]
        return region_jobs.get_job(job_id)

    final = asyncio.run(scenario())
    assert final["status"] == "done"


def test_resume_add_already_committed_is_done(monkeypatch, isolated_jobs):
    regions_json = config.PBF_DIR / "regions.json"
    monkeypatch.setattr(region_jobs.regions_admin, "REGIONS_JSON", regions_json)
    regions_json.write_text(json.dumps({
        "monaco": {
            "bbox": [7.40, 43.72, 7.44, 43.76],
            "pbf": "monaco.osm.pbf",
            "poly": None,
            "geofabrik_id": "europe/monaco",
            "updated_at": "2026-01-01T00:00:00Z",
        }
    }))
    directory = region_jobs.jobs_dir()
    directory.mkdir(parents=True)
    job_id = "dl-20260101T000000-mnopqr"
    (directory / f"{job_id}.json").write_text(json.dumps({
        "job_id": job_id,
        "action": "add",
        "region_id": "monaco",
        "geofabrik_id": "europe/monaco",
        "status": "interrupted",
        "started_at": "2026-01-01T00:00:00Z",
    }))

    job = region_jobs.resume_job(job_id)

    assert job["status"] == "done"
    assert job["result"]["already_committed"] is True
    assert job_id not in region_jobs._tasks


def test_cancel_terminal_job_rejected(monkeypatch):
    install_fakes(monkeypatch)

    async def scenario():
        job = await region_jobs.start_add("monaco", "europe/monaco")
        await region_jobs._tasks[job["job_id"]]
        with pytest.raises(ValueError):
            region_jobs.cancel_job(job["job_id"])

    asyncio.run(scenario())
