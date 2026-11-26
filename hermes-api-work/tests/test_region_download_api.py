"""Tests HTTP des routes de jobs de téléchargement (T58)."""
import pytest

from app import config, main, region_jobs
from asgi_client import ASGIClient

TOKEN = "test-token"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(config, "ADMIN_TOKEN", TOKEN)
    yield ASGIClient(main.app)


def _auth():
    return {"X-Admin-Token": TOKEN}


def test_admin_page_contains_download_panel(client):
    r = client.get("/admin/")
    assert r.status_code == 200
    assert 'id="download-panel"' in r.text
    assert 'id="download-resume"' in r.text


def test_downloads_require_token(client):
    r = client.get("/api/v1/regions/downloads")
    assert r.status_code == 401


def test_list_downloads(client):
    r = client.get("/api/v1/regions/downloads?active=true", headers=_auth())
    assert r.status_code == 200
    assert isinstance(r.json(), list)


def test_post_region_returns_202_and_job_id(client, monkeypatch):
    async def fake_start_add(region_id, geofabrik_id):
        return {
            "job_id": "dl-20260101T000000-abcdef",
            "region_id": region_id,
            "status": "queued",
        }

    monkeypatch.setattr(region_jobs, "start_add", fake_start_add)

    r = client.post(
        "/api/v1/regions",
        json={"id": "monaco", "geofabrik_id": "europe/monaco"},
        headers=_auth(),
    )
    assert r.status_code == 202
    body = r.json()
    assert body["job_id"] == "dl-20260101T000000-abcdef"
    assert body["id"] == "monaco"
    assert body["status"] == "queued"


def test_post_region_busy_returns_409_with_job_id(client, monkeypatch):
    async def fake_start_add(region_id, geofabrik_id):
        raise region_jobs.JobBusy("dl-busy-12345678", "monaco")

    monkeypatch.setattr(region_jobs, "start_add", fake_start_add)

    r = client.post(
        "/api/v1/regions",
        json={"id": "andorra", "geofabrik_id": "europe/andorra"},
        headers=_auth(),
    )
    assert r.status_code == 409
    assert r.json()["detail"]["job_id"] == "dl-busy-12345678"


def test_put_region_returns_202(client, monkeypatch):
    async def fake_start_update(region_id):
        return {
            "job_id": "dl-20260101T000000-ghijkl",
            "region_id": region_id,
            "status": "queued",
        }

    monkeypatch.setattr(region_jobs, "start_update", fake_start_update)

    r = client.put("/api/v1/regions/monaco", headers=_auth())
    assert r.status_code == 202
    assert r.json()["job_id"] == "dl-20260101T000000-ghijkl"


def test_get_unknown_job_returns_404(client, monkeypatch):
    def fake_get_job(job_id):
        raise region_jobs.JobNotFound(job_id)

    monkeypatch.setattr(region_jobs, "get_job", fake_get_job)

    r = client.get(
        "/api/v1/regions/downloads/dl-unknown-12345678", headers=_auth()
    )
    assert r.status_code == 404
