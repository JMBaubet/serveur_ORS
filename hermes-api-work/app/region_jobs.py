"""Jobs de téléchargement de régions Geofabrik (T58).

Chaque ajout/mise à jour de région est une tâche asynchrone suivie par l'IHM :

    POST /api/v1/regions                → 202 {job_id}
    PUT  /api/v1/regions/{id}           → 202 {job_id}
    GET  /api/v1/regions/downloads/{id} → état + progression

L'état est conservé en mémoire pour la réactivité, et persisté dans
`PBF_DIR/.downloads/<job_id>.json` (écriture atomique) pour survivre à un
rechargement de page. Au redémarrage du service, les jobs en cours passent en
`interrupted` : le fichier partiel et ses métadonnées restent disponibles pour
une reprise manuelle.
"""
from __future__ import annotations

import asyncio
import copy
import json
import logging
import os
import re
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import httpx

from . import config, downloader, regions_admin

logger = logging.getLogger(__name__)
if not logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("[%(name)s] %(message)s"))
    logger.addHandler(_handler)
    logger.setLevel(logging.INFO)

ACTIVE_STATUSES = frozenset({
    "queued", "downloading_pbf", "verifying_pbf",
    "downloading_poly", "committing",
})
TERMINAL_STATUSES = frozenset({"done", "failed", "cancelled"})
RESUMABLE_STATUSES = frozenset({"interrupted", "failed", "cancelled"})

_JOB_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,80}$")
_PERSIST_INTERVAL_S = 2.0
_DOWNLOAD_LOCK = Path("/run/hermes-api/download.lock")
_MAX_JOBS_KEPT = 50

# État mémoire : job_id -> {job, cancel, task, last_persist, speed, sample_*}
_runtime: dict[str, dict] = {}
_tasks: dict[str, asyncio.Task] = {}
_admission_lock = asyncio.Lock()


class JobBusy(RuntimeError):
    """Un autre téléchargement est déjà en cours."""

    def __init__(self, job_id: str, region_id: str | None):
        self.job_id = job_id
        self.region_id = region_id
        super().__init__(
            f"un téléchargement est déjà en cours (job {job_id}"
            + (f", région {region_id}" if region_id else "") + ")"
        )


class JobNotFound(KeyError):
    pass


def jobs_dir() -> Path:
    """Répertoire des états de jobs (dynamique pour les tests)."""
    return config.PBF_DIR / ".downloads"


def _utc_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _validate_job_id(job_id: str) -> str:
    if not isinstance(job_id, str) or not _JOB_ID_RE.match(job_id):
        raise ValueError("identifiant de job invalide")
    return job_id


def _job_path(job_id: str) -> Path:
    return jobs_dir() / f"{_validate_job_id(job_id)}.json"


def _write_job(job: dict) -> None:
    directory = jobs_dir()
    directory.mkdir(parents=True, exist_ok=True)
    path = _job_path(job["job_id"])
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_text(json.dumps(job, indent=2, ensure_ascii=False))
        os.chmod(tmp, 0o640)
        tmp.replace(path)
    except OSError as e:
        logger.warning("écriture job %s: %s", path, e)
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass


def _read_job_file(job_id: str) -> dict:
    path = _job_path(job_id)
    try:
        data = json.loads(path.read_text())
    except FileNotFoundError:
        raise JobNotFound(job_id)
    except (OSError, json.JSONDecodeError) as e:
        raise JobNotFound(job_id) from e
    if not isinstance(data, dict) or data.get("job_id") != job_id:
        raise JobNotFound(job_id)
    return data


def _stalled(job: dict) -> tuple[bool, int | None]:
    if job.get("status") not in {"downloading_pbf", "downloading_poly"}:
        return False, None
    last = job.get("_last_progress_ts")
    if last is None:
        return False, None
    elapsed = max(0, int(time.time() - last))
    threshold = max(config.GEOFABRIK_READ_TIMEOUT_S, 1)
    return elapsed >= threshold, elapsed


def _public(job: dict) -> dict:
    out = {k: v for k, v in job.items() if not k.startswith("_")}
    stalled, elapsed = _stalled(job)
    out["stalled"] = stalled
    out["seconds_since_progress"] = elapsed
    return copy.deepcopy(out)


def _persist(runtime: dict, force: bool = False) -> None:
    now = time.monotonic()
    if not force and now - runtime.get("last_persist", 0.0) < _PERSIST_INTERVAL_S:
        return
    runtime["last_persist"] = now
    _write_job(runtime["job"])


def _new_job(action: str, region_id: str, geofabrik_id: str | None) -> dict:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    job_id = f"dl-{stamp}-{uuid.uuid4().hex[:6]}"
    job = {
        "job_id": job_id,
        "action": action,
        "region_id": region_id,
        "geofabrik_id": geofabrik_id,
        "status": "queued",
        "bytes_downloaded": 0,
        "total_bytes": None,
        "percent": None,
        "speed_bps": None,
        "eta_s": None,
        "attempt": 0,
        "max_attempts": config.GEOFABRIK_MAX_ATTEMPTS,
        "started_at": _utc_iso(),
        "finished_at": None,
        "last_progress_at": None,
        "error": None,
        "retry_reason": None,
        "cancel_requested": False,
        "result": None,
        "_last_progress_ts": time.time(),
    }
    runtime = {
        "job": job,
        "cancel": asyncio.Event(),
        "task": None,
        "last_persist": 0.0,
        "speed": None,
        "sample_bytes": 0,
        "sample_ts": time.monotonic(),
    }
    _runtime[job_id] = runtime
    _write_job(job)
    return job


def _active_job() -> dict | None:
    for runtime in _runtime.values():
        if runtime["job"].get("status") in ACTIVE_STATUSES:
            return _public(runtime["job"])
    # Filet de sécurité : job actif persisté mais absent de la mémoire.
    for job in _read_all_jobs():
        if job.get("status") in ACTIVE_STATUSES:
            return _public(job)
    return None


def active_for_region(region_id: str) -> dict | None:
    active = _active_job()
    if active and active.get("region_id") == region_id:
        return active
    return None


def _read_all_jobs() -> list[dict]:
    directory = jobs_dir()
    try:
        if not directory.exists():
            return []
        paths = list(directory.glob("*.json"))
    except OSError as e:
        logger.warning("lecture des jobs impossible (%s)", e)
        return []
    out: list[dict] = []
    for path in paths:
        try:
            data = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(data, dict) and data.get("job_id"):
            out.append(data)
    return out


def list_jobs(active_only: bool = False) -> list[dict]:
    merged: dict[str, dict] = {
        job["job_id"]: job for job in _read_all_jobs()
    }
    for job_id, runtime in _runtime.items():
        merged[job_id] = runtime["job"]
    jobs = [_public(job) for job in merged.values()]
    if active_only:
        jobs = [j for j in jobs if j.get("status") in ACTIVE_STATUSES]
    jobs.sort(key=lambda j: j.get("started_at") or "", reverse=True)
    return jobs


def get_job(job_id: str) -> dict:
    _validate_job_id(job_id)
    runtime = _runtime.get(job_id)
    if runtime is not None:
        return _public(runtime["job"])
    return _public(_read_job_file(job_id))


def _prune_jobs(max_keep: int = _MAX_JOBS_KEPT) -> None:
    directory = jobs_dir()
    try:
        if not directory.exists():
            return
        paths = sorted(
            directory.glob("*.json"),
            key=lambda p: p.stat().st_mtime if p.exists() else 0,
            reverse=True,
        )
    except OSError as e:
        logger.warning("nettoyage des jobs impossible (%s)", e)
        return
    for path in paths[max_keep:]:
        try:
            data = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            data = {}
        if data.get("status") not in ACTIVE_STATUSES:
            try:
                path.unlink()
            except OSError:
                pass


def reconcile_on_startup() -> int:
    """Marque comme `interrupted` les jobs laissés actifs par un arrêt brutal."""
    directory = jobs_dir()
    try:
        directory.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        logger.warning("création %s impossible: %s", directory, e)
        return 0
    count = 0
    for job in _read_all_jobs():
        if job.get("status") in ACTIVE_STATUSES:
            job["status"] = "interrupted"
            job["finished_at"] = _utc_iso()
            job["error"] = (
                "Service redémarré pendant le téléchargement. "
                "Le fichier partiel est conservé : utilisez « Reprendre »."
            )
            job["_last_progress_ts"] = time.time()
            _write_job(job)
            count += 1
    _prune_jobs()
    return count


def _touch_download_lock() -> None:
    try:
        _DOWNLOAD_LOCK.parent.mkdir(parents=True, exist_ok=True)
        _DOWNLOAD_LOCK.touch(exist_ok=True)
    except OSError as e:
        logger.warning("verrou de veille %s: %s", _DOWNLOAD_LOCK, e)


def _release_download_lock() -> None:
    try:
        _DOWNLOAD_LOCK.unlink(missing_ok=True)
    except OSError:
        pass


def _update_progress(runtime: dict, written: int, total: int | None) -> None:
    job = runtime["job"]
    now = time.monotonic()
    dt = now - runtime["sample_ts"]
    if dt >= 0.5:
        instant = max(0.0, (written - runtime["sample_bytes"]) / dt)
        previous = runtime.get("speed")
        runtime["speed"] = instant if previous is None else 0.3 * instant + 0.7 * previous
        runtime["sample_bytes"] = written
        runtime["sample_ts"] = now
    speed = runtime.get("speed")
    job["bytes_downloaded"] = written
    job["total_bytes"] = total
    job["percent"] = round(written * 100 / total, 1) if total else None
    job["speed_bps"] = int(speed) if speed is not None else None
    if speed and speed > 0 and total and total > written:
        job["eta_s"] = int((total - written) / speed)
    else:
        job["eta_s"] = 0 if total and written >= total else None
    job["last_progress_at"] = _utc_iso()
    job["_last_progress_ts"] = time.time()
    _persist(runtime)


def _reset_speed(runtime: dict) -> None:
    runtime["speed"] = None
    runtime["sample_bytes"] = runtime["job"].get("bytes_downloaded") or 0
    runtime["sample_ts"] = time.monotonic()


async def _run(job_id: str, ctx: dict | None) -> None:
    runtime = _runtime.get(job_id)
    if runtime is None:
        return
    job = runtime["job"]
    cancel = runtime["cancel"]

    def on_phase(phase: str) -> None:
        job["status"] = phase
        job["retry_reason"] = None
        job["_last_progress_ts"] = time.time()
        if phase.startswith("downloading"):
            job["bytes_downloaded"] = 0
            job["total_bytes"] = None
            job["percent"] = None
            job["speed_bps"] = None
            job["eta_s"] = None
            _reset_speed(runtime)
        _persist(runtime, force=True)

    def on_progress(phase: str, written: int, total: int | None) -> None:
        _update_progress(runtime, written, total)

    def on_attempt(attempt: int, max_attempts: int, reason: str) -> None:
        job["attempt"] = attempt
        job["max_attempts"] = max_attempts
        if reason:
            job["retry_reason"] = reason
        _persist(runtime, force=True)

    _touch_download_lock()
    try:
        if cancel.is_set():
            raise downloader.DownloadCancelled("téléchargement annulé")
        if ctx is None:
            if job["action"] == "add":
                ctx = await regions_admin.resolve_add(
                    job["region_id"], job["geofabrik_id"]
                )
            else:
                ctx = await regions_admin.resolve_update(job["region_id"])
            job["geofabrik_id"] = ctx.get("geofabrik_id", job.get("geofabrik_id"))

        if job["action"] == "add":
            result = await regions_admin.add_region(
                ctx,
                on_phase=on_phase,
                on_progress=on_progress,
                cancel_event=cancel,
                on_attempt=on_attempt,
            )
        else:
            result = await regions_admin.update_region(
                ctx,
                on_phase=on_phase,
                on_progress=on_progress,
                cancel_event=cancel,
                on_attempt=on_attempt,
            )

        job["status"] = "done"
        job["percent"] = 100
        job["result"] = result
        job["error"] = None
        job["retry_reason"] = None
        if result.get("size_bytes"):
            job["bytes_downloaded"] = result["size_bytes"]
            job["total_bytes"] = result["size_bytes"]
        logger.info("job %s terminé (%s %s)", job_id, job["action"], job["region_id"])
    except downloader.DownloadCancelled as e:
        job["status"] = "cancelled"
        job["error"] = str(e) or "téléchargement annulé"
        job["retry_reason"] = None
        logger.info("job %s annulé (%s)", job_id, job["region_id"])
    except asyncio.CancelledError:
        job["status"] = "cancelled"
        job["error"] = "service arrêté pendant le téléchargement"
    except Exception as e:
        job["status"] = "failed"
        job["error"] = _format_error(e)
        job["retry_reason"] = None
        logger.exception("job %s échoué (%s %s): %s",
                         job_id, job["action"], job["region_id"], e)
    finally:
        job["finished_at"] = _utc_iso()
        job["cancel_requested"] = bool(cancel.is_set())
        _persist(runtime, force=True)
        runtime["task"] = None
        _tasks.pop(job_id, None)
        _release_download_lock()
        _prune_jobs()


def _format_error(exc: Exception) -> str:
    if isinstance(exc, downloader.DownloadError):
        return str(exc)
    if isinstance(exc, httpx.HTTPError):
        return f"Geofabrik injoignable: {exc}"
    if isinstance(exc, PermissionError):
        return str(exc)
    if isinstance(exc, ValueError):
        return str(exc)
    if isinstance(exc, FileExistsError):
        return str(exc)
    return f"{type(exc).__name__}: {exc}"


def _launch(job: dict, ctx: dict | None) -> dict:
    runtime = _runtime[job["job_id"]]
    task = asyncio.create_task(_run(job["job_id"], ctx))
    runtime["task"] = task
    _tasks[job["job_id"]] = task
    task.add_done_callback(lambda _t: _tasks.pop(job["job_id"], None))
    return job


async def start_add(region_id: str, geofabrik_id: str) -> dict:
    """Valide puis lance un job d'ajout. Lève ValueError/FileExistsError/JobBusy."""
    region_id = regions_admin.validate_region_id(region_id)
    async with _admission_lock:
        active = _active_job()
        if active is not None:
            raise JobBusy(active["job_id"], active.get("region_id"))
        ctx = await regions_admin.resolve_add(region_id, geofabrik_id)
        job = _new_job("add", ctx["region_id"], ctx["geofabrik_id"])
        _launch(job, ctx)
        logger.info("job %s créé (add %s)", job["job_id"], region_id)
        return _public(job)


async def start_update(region_id: str) -> dict:
    """Valide puis lance un job de mise à jour."""
    region_id = regions_admin.validate_region_id(region_id)
    async with _admission_lock:
        active = _active_job()
        if active is not None:
            raise JobBusy(active["job_id"], active.get("region_id"))
        ctx = await regions_admin.resolve_update(region_id)
        job = _new_job("update", ctx["region_id"], ctx["geofabrik_id"])
        _launch(job, ctx)
        logger.info("job %s créé (update %s)", job["job_id"], region_id)
        return _public(job)


def cancel_job(job_id: str) -> dict:
    _validate_job_id(job_id)
    runtime = _runtime.get(job_id)
    if runtime is not None:
        job = runtime["job"]
        if job.get("status") in TERMINAL_STATUSES:
            raise ValueError("job déjà terminé")
        job["cancel_requested"] = True
        runtime["cancel"].set()
        _persist(runtime, force=True)
        return _public(job)
    job = _read_job_file(job_id)
    if job.get("status") in TERMINAL_STATUSES:
        raise ValueError("job déjà terminé")
    job["status"] = "cancelled"
    job["finished_at"] = _utc_iso()
    job["error"] = job.get("error") or "téléchargement annulé"
    _write_job(job)
    return _public(job)


def _partial_size(region_id: str) -> int:
    partial = config.PBF_DIR / f".tmp-{region_id}.osm.pbf"
    try:
        return partial.stat().st_size
    except OSError:
        return 0


def _region_entry(region_id: str) -> dict | None:
    try:
        return regions_admin._read_regions_json().get(region_id)
    except ValueError:
        return None


def resume_job(job_id: str) -> dict:
    """Relance un job interrompu/échoué/annulé en réutilisant le partiel."""
    _validate_job_id(job_id)
    runtime = _runtime.get(job_id)
    if runtime is not None and runtime["job"].get("status") in ACTIVE_STATUSES:
        raise JobBusy(job_id, runtime["job"].get("region_id"))

    job = runtime["job"] if runtime is not None else _read_job_file(job_id)
    if job.get("status") not in RESUMABLE_STATUSES:
        raise ValueError(f"job non reprenable (statut {job.get('status')})")

    if job["action"] == "add":
        entry = _region_entry(job["region_id"])
        if entry is not None:
            if entry.get("geofabrik_id") == job.get("geofabrik_id"):
                job["status"] = "done"
                job["percent"] = 100
                job["finished_at"] = _utc_iso()
                job["error"] = None
                job["result"] = {
                    "id": job["region_id"],
                    "updated_at": entry.get("updated_at"),
                    "already_committed": True,
                }
                _write_job(job)
                return _public(job)
            raise ValueError(
                f"région {job['region_id']} déjà existante avec une autre source"
            )

    if runtime is None:
        runtime = {
            "job": job,
            "cancel": asyncio.Event(),
            "task": None,
            "last_persist": 0.0,
            "speed": None,
            "sample_bytes": 0,
            "sample_ts": time.monotonic(),
        }
        _runtime[job_id] = runtime

    runtime["cancel"] = asyncio.Event()
    job["status"] = "queued"
    job["error"] = None
    job["retry_reason"] = None
    job["finished_at"] = None
    job["cancel_requested"] = False
    job["attempt"] = 0
    job["max_attempts"] = config.GEOFABRIK_MAX_ATTEMPTS
    job["bytes_downloaded"] = _partial_size(job["region_id"])
    job["percent"] = None
    job["speed_bps"] = None
    job["eta_s"] = None
    job["_last_progress_ts"] = time.time()
    _reset_speed(runtime)
    _persist(runtime, force=True)
    _launch(job, None)
    logger.info("job %s repris (%s %s)", job_id, job["action"], job["region_id"])
    return _public(job)
