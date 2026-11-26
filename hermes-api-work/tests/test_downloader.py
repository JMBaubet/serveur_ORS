"""Tests de la primitive de téléchargement reprenable (T58).

Aucun réseau réel : `httpx.MockTransport` simule Geofabrik (contenu complet,
coupure en cours de route, Range ignoré, MD5).
"""
import asyncio
import hashlib
import json

import httpx
import pytest

from app import config, downloader

URL = "https://download.geofabrik.de/europe/monaco-latest.osm.pbf"
CONTENT = bytes(range(256)) * 16          # 4096 octets


class _FailingStream(httpx.AsyncByteStream):
    """Corps qui délivre quelques octets puis lève une erreur réseau."""

    def __init__(self, chunks, error):
        self._chunks = chunks
        self._error = error

    async def __aiter__(self):
        for chunk in self._chunks:
            yield chunk
        if self._error is not None:
            raise self._error


@pytest.fixture(autouse=True)
def fast_retries(monkeypatch):
    monkeypatch.setattr(config, "GEOFABRIK_MAX_ATTEMPTS", 3)
    monkeypatch.setattr(config, "GEOFABRIK_RETRY_BASE_S", 0)
    monkeypatch.setattr(config, "GEOFABRIK_RETRY_MAX_S", 0)
    monkeypatch.setattr(config, "GEOFABRIK_READ_TIMEOUT_S", 1)
    monkeypatch.setattr(config, "GEOFABRIK_ATTEMPT_TIMEOUT_S", 5)
    # Chunks petits : garantit que les octets reçus avant la coupure sont
    # bien écrits sur disque (sinon httpx bufferise jusqu'au chunk_size).
    monkeypatch.setattr(downloader, "_CHUNK_SIZE", 100)


def _headers(total):
    return {
        "content-length": str(total),
        "etag": '"v1"',
        "last-modified": "Mon, 17 Nov 2026 10:00:00 GMT",
    }


def _partial_response(content, start):
    body = content[start:]
    headers = {
        "content-length": str(len(body)),
        "content-range": f"bytes {start}-{len(content) - 1}/{len(content)}",
        "etag": '"v1"',
    }
    return httpx.Response(206, content=body, headers=headers)


def _write_partial(dest, content, offset):
    dest.write_bytes(content[:offset])
    downloader._save_meta(dest, {
        "url": URL,
        "etag": '"v1"',
        "last_modified": "Mon, 17 Nov 2026 10:00:00 GMT",
        "total_bytes": len(content),
        "bytes_downloaded": offset,
    })


def test_full_download(tmp_path):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, content=CONTENT, headers=_headers(len(CONTENT)))

    dest = tmp_path / ".tmp-monaco.osm.pbf"
    seen = []
    size = asyncio.run(downloader.download_resumable(
        URL, dest,
        max_bytes=10 ** 6,
        verify_md5=False,
        progress=lambda written, total: seen.append((written, total)),
        transport=httpx.MockTransport(handler),
    ))

    assert size == len(CONTENT)
    assert dest.read_bytes() == CONTENT
    assert seen[-1] == (len(CONTENT), len(CONTENT))
    assert "range" not in calls[0].headers


def test_resume_after_network_cut(tmp_path):
    calls = []

    def handler(request):
        calls.append(request)
        range_header = request.headers.get("range")
        if not range_header:
            return httpx.Response(
                200,
                headers=_headers(len(CONTENT)),
                stream=_FailingStream([CONTENT[:1000]], httpx.ReadError("coupure")),
            )
        start = int(range_header.split("=")[1].split("-")[0])
        return _partial_response(CONTENT, start)

    dest = tmp_path / ".tmp-monaco.osm.pbf"
    size = asyncio.run(downloader.download_resumable(
        URL, dest, max_bytes=10 ** 6, verify_md5=False,
        transport=httpx.MockTransport(handler),
    ))

    assert size == len(CONTENT)
    assert dest.read_bytes() == CONTENT
    assert calls[1].headers["range"] == "bytes=1000-"


def test_stall_detected_and_resumed(tmp_path):
    calls = []

    def handler(request):
        calls.append(request)
        range_header = request.headers.get("range")
        if not range_header:
            return httpx.Response(
                200,
                headers=_headers(len(CONTENT)),
                stream=_FailingStream(
                    [CONTENT[:600]], httpx.ReadTimeout("aucune donnée")
                ),
            )
        start = int(range_header.split("=")[1].split("-")[0])
        return _partial_response(CONTENT, start)

    dest = tmp_path / ".tmp-monaco.osm.pbf"
    size = asyncio.run(downloader.download_resumable(
        URL, dest, max_bytes=10 ** 6, verify_md5=False,
        transport=httpx.MockTransport(handler),
    ))

    assert size == len(CONTENT)
    assert dest.read_bytes() == CONTENT
    assert calls[1].headers["range"] == "bytes=600-"


def test_incomplete_body_is_retried(tmp_path):
    calls = []

    def handler(request):
        calls.append(request)
        range_header = request.headers.get("range")
        if not range_header:
            # Annonce 4096 octets mais n'en envoie que 700 (fin normale).
            return httpx.Response(
                200,
                headers=_headers(len(CONTENT)),
                stream=_FailingStream([CONTENT[:700]], None),
            )
        start = int(range_header.split("=")[1].split("-")[0])
        return _partial_response(CONTENT, start)

    dest = tmp_path / ".tmp-monaco.osm.pbf"
    size = asyncio.run(downloader.download_resumable(
        URL, dest, max_bytes=10 ** 6, verify_md5=False,
        transport=httpx.MockTransport(handler),
    ))

    assert size == len(CONTENT)
    assert dest.read_bytes() == CONTENT
    assert calls[1].headers["range"] == "bytes=700-"


def test_server_ignoring_range_restarts_from_zero(tmp_path):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, content=CONTENT, headers=_headers(len(CONTENT)))

    dest = tmp_path / ".tmp-monaco.osm.pbf"
    _write_partial(dest, CONTENT, 1500)

    size = asyncio.run(downloader.download_resumable(
        URL, dest, max_bytes=10 ** 6, verify_md5=False,
        transport=httpx.MockTransport(handler),
    ))

    assert size == len(CONTENT)
    assert dest.read_bytes() == CONTENT
    assert calls[0].headers["range"] == "bytes=1500-"


def test_md5_verified_when_available(tmp_path):
    calls = []

    def handler(request):
        calls.append(request)
        if request.url.path.endswith(".md5"):
            return httpx.Response(
                200,
                text=f"{hashlib.md5(CONTENT).hexdigest()}  monaco-latest.osm.pbf",
            )
        return httpx.Response(200, content=CONTENT, headers=_headers(len(CONTENT)))

    dest = tmp_path / ".tmp-monaco.osm.pbf"
    size = asyncio.run(downloader.download_resumable(
        URL, dest, max_bytes=10 ** 6, verify_md5=True,
        transport=httpx.MockTransport(handler),
    ))

    assert size == len(CONTENT)
    assert dest.read_bytes() == CONTENT
    assert any(r.url.path.endswith(".md5") for r in calls)


def test_md5_mismatch_discards_and_retries(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "GEOFABRIK_MAX_ATTEMPTS", 2)
    calls = []

    def handler(request):
        calls.append(request)
        if request.url.path.endswith(".md5"):
            return httpx.Response(200, text="0" * 32 + "  monaco-latest.osm.pbf")
        return httpx.Response(200, content=CONTENT, headers=_headers(len(CONTENT)))

    dest = tmp_path / ".tmp-monaco.osm.pbf"
    with pytest.raises(downloader.DownloadError) as exc:
        asyncio.run(downloader.download_resumable(
            URL, dest, max_bytes=10 ** 6, verify_md5=True,
            transport=httpx.MockTransport(handler),
        ))

    assert "MD5" in str(exc.value)
    # Le second essai doit repartir de zéro (partiel supprimé).
    pbf_calls = [r for r in calls if not r.url.path.endswith(".md5")]
    assert len(pbf_calls) == 2
    assert all("range" not in r.headers for r in pbf_calls)
    assert not dest.exists()


def test_http_503_retried_then_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "GEOFABRIK_MAX_ATTEMPTS", 2)
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(503)

    dest = tmp_path / ".tmp-monaco.osm.pbf"
    with pytest.raises(downloader.DownloadError) as exc:
        asyncio.run(downloader.download_resumable(
            URL, dest, max_bytes=10 ** 6, verify_md5=False,
            transport=httpx.MockTransport(handler),
        ))

    assert "503" in str(exc.value)
    assert len(calls) == 2


def test_http_404_fails_immediately(tmp_path):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(404)

    dest = tmp_path / ".tmp-monaco.osm.pbf"
    with pytest.raises(downloader.DownloadError) as exc:
        asyncio.run(downloader.download_resumable(
            URL, dest, max_bytes=10 ** 6, verify_md5=False,
            transport=httpx.MockTransport(handler),
        ))

    assert "404" in str(exc.value)
    assert len(calls) == 1


def test_cancel_keeps_partial(tmp_path):
    cancel = asyncio.Event()

    def handler(request):
        return httpx.Response(200, content=CONTENT, headers=_headers(len(CONTENT)))

    dest = tmp_path / ".tmp-monaco.osm.pbf"

    def progress(written, total):
        if written >= 500:
            cancel.set()

    with pytest.raises(downloader.DownloadCancelled):
        asyncio.run(downloader.download_resumable(
            URL, dest, max_bytes=10 ** 6, verify_md5=False,
            progress=progress, cancel_event=cancel,
            transport=httpx.MockTransport(handler),
        ))

    assert dest.exists()
    assert 0 < dest.stat().st_size < len(CONTENT)
    assert downloader.partial_meta_path(dest).exists()


def test_partial_without_metadata_restarts_from_zero(tmp_path):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, content=CONTENT, headers=_headers(len(CONTENT)))

    dest = tmp_path / ".tmp-monaco.osm.pbf"
    dest.write_bytes(b"x" * 1234)          # partiel orphelin, sans sidecar

    size = asyncio.run(downloader.download_resumable(
        URL, dest, max_bytes=10 ** 6, verify_md5=False,
        transport=httpx.MockTransport(handler),
    ))

    assert size == len(CONTENT)
    assert dest.read_bytes() == CONTENT
    assert "range" not in calls[0].headers


def test_poly_content_validation(tmp_path):
    good = tmp_path / "good.poly"
    good.write_text("monaco\n1\n  7.40 43.72\n  7.44 43.72\n  7.44 43.76\nEND\nEND\n")
    downloader.validate_poly_content(good)

    html = tmp_path / "html.poly"
    html.write_text("<!DOCTYPE html><html>erreur</html>")
    with pytest.raises(ValueError):
        downloader.validate_poly_content(html)
