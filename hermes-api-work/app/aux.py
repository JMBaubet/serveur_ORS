"""Orchestration des artefacts auxiliaires : Communes, Tunnels et MM."""
from __future__ import annotations

import asyncio
import datetime
import json
import logging
import os
import uuid
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from . import communes as communes_mod
from . import dataset_state
from . import tunnels as tunnels_mod
from .timeutils import utcnow_iso

logger = logging.getLogger("hermes.aux")

if not logger.handlers:
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("[%(name)s] %(message)s"))
    logger.addHandler(_h)
    logger.setLevel(logging.INFO)

STATE_DIR = Path("/run/hermes-api")
AUX_LOCK = STATE_DIR / "aux-prepare.lock"
BUILD_LOCK = STATE_DIR / "build.lock"
AUX_RUN = STATE_DIR / "aux-prepare.json"
AUX_LAST_ERROR = STATE_DIR / "aux-last-error"

DATASETS_ROOT = Path("/srv/hermes/datasets")
SCRIPT = "/opt/hermes-api/scripts/hermes-prepare-aux.sh"
AUX_PREPARE_TIMEOUT_S = 1800

_bg_tasks: set[asyncio.Task] = set()


class AuxPrepareRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")
    force: bool = False


class AuxPrepareResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)
    dataset_id: str = Field(alias="datasetId")
    status: str
    started_at: str = Field(alias="startedAt")
    run_id: str = Field(alias="runId")
    message: Optional[str] = None


class AuxFileStatus(BaseModel):
    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)
    name: str
    state: str = "pending"
    exists: bool
    size_bytes: Optional[int] = Field(default=None, alias="sizeBytes")
    modified_at: Optional[str] = Field(default=None, alias="modifiedAt")
    completed_at: Optional[str] = Field(default=None, alias="completedAt")
    error: Optional[str] = None
    run_id: Optional[str] = Field(default=None, alias="runId")


class AuxStatusResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)
    dataset_id: str = Field(alias="datasetId")
    communes: AuxFileStatus
    tunnels: AuxFileStatus
    mm: AuxFileStatus
    preparing: bool
    started_at: Optional[str] = Field(default=None, alias="startedAt")
    last_error: Optional[str] = Field(default=None, alias="lastError")
    loaded_in_memory: bool = Field(alias="loadedInMemory")
    active_dataset: Optional[str] = Field(default=None, alias="activeDataset")
    run_id: Optional[str] = Field(default=None, alias="runId")


def _atomic_json_write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False))
    try:
        os.chmod(tmp, 0o640)
    except OSError:
        pass
    os.replace(tmp, path)


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def last_run_path(dataset_id: str) -> Path:
    return DATASETS_ROOT / dataset_id / ".state" / "aux-run.json"


def is_preparing() -> bool:
    return AUX_LOCK.exists()


def preparing_for(dataset_id: str) -> bool:
    run = _read_json(AUX_RUN)
    return AUX_LOCK.exists() and run.get("datasetId") == dataset_id


def _utc_iso_from_mtime(ts: float) -> str:
    return datetime.datetime.fromtimestamp(
        ts, tz=datetime.timezone.utc
    ).strftime("%Y-%m-%dT%H:%M:%SZ")


def _file_status(
    path: Path,
    name: str,
    marker: Optional[dict] = None,
) -> AuxFileStatus:
    marker = marker or {"state": "pending"}
    exists = path.exists()
    size = None
    modified = None
    if exists:
        try:
            st = path.stat()
            size = (
                sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
                if path.is_dir()
                else st.st_size
            )
            modified = _utc_iso_from_mtime(st.st_mtime)
        except OSError:
            pass
    return AuxFileStatus(
        name=name,
        state=marker.get("state", "pending"),
        exists=exists,
        sizeBytes=size,
        modifiedAt=modified,
        completedAt=marker.get("completedAt"),
        error=marker.get("error"),
        runId=marker.get("runId"),
    )


def get_status(dataset_id: str) -> AuxStatusResponse:
    dataset_dir = DATASETS_ROOT / dataset_id
    markers = dataset_state.read_artifacts(dataset_id)
    communes_file = _file_status(
        dataset_dir / "communes.geojson",
        "communes.geojson",
        markers["communes"],
    )
    tunnels_file = _file_status(
        dataset_dir / "tunnels-logiques.json",
        "tunnels-logiques.json",
        markers["tunnels"],
    )
    mm_dir = _file_status(dataset_dir / "mm", "mm/", markers["mm"])

    active_run = _read_json(AUX_RUN)
    preparing = AUX_LOCK.exists() and active_run.get("datasetId") == dataset_id
    last_run = _read_json(last_run_path(dataset_id))
    started_at = (
        active_run.get("startedAt")
        if preparing
        else last_run.get("startedAt")
    )
    last_error = last_run.get("error") if not preparing else None
    for marker in markers.values():
        if marker.get("state") == "failed" and marker.get("error"):
            last_error = marker["error"]
            break

    communes_active = communes_mod.active_dataset()
    tunnels_active = tunnels_mod.active_dataset()
    active = communes_active or tunnels_active
    loaded = (communes_active == dataset_id) or (tunnels_active == dataset_id)
    run_id = (
        active_run.get("runId")
        if preparing
        else last_run.get("runId")
    )

    return AuxStatusResponse(
        datasetId=dataset_id,
        communes=communes_file,
        tunnels=tunnels_file,
        mm=mm_dir,
        preparing=preparing,
        startedAt=started_at,
        lastError=last_error,
        loadedInMemory=loaded,
        activeDataset=active,
        runId=run_id,
    )


def _prepare_initial_markers(dataset_id: str, force: bool, run_id: str) -> None:
    first = None
    for artifact in dataset_state.AUX_ARTIFACTS:
        current = dataset_state.read_artifact(dataset_id, artifact)
        if force and current["state"] != "pending":
            dataset_state.write_artifact(
                dataset_id, artifact, "pending", run_id=run_id
            )
            current = {"state": "pending"}
        if current["state"] != "ready" and first is None:
            first = artifact
    if first:
        dataset_state.write_artifact(
            dataset_id, first, "building", run_id=run_id
        )


async def prepare(dataset_id: str, req: AuxPrepareRequest) -> AuxPrepareResponse:
    dataset_dir = DATASETS_ROOT / dataset_id
    if not dataset_dir.exists():
        raise FileNotFoundError(f"dataset '{dataset_id}' inexistant")
    if BUILD_LOCK.exists():
        raise RuntimeError(
            "build ORS en cours, refus de lancer aux prepare "
            "(attendre la fin du build)"
        )
    if dataset_state.read_artifact(dataset_id, "pbf")["state"] != "ready":
        raise RuntimeError("PBF du dataset absent ou non validé")

    try:
        AUX_LOCK.touch(exist_ok=False)
    except FileExistsError as exc:
        raise RuntimeError("préparation aux déjà en cours") from exc

    run_id = uuid.uuid4().hex
    started_at = utcnow_iso()
    run = {
        "datasetId": dataset_id,
        "runId": run_id,
        "startedAt": started_at,
        "force": req.force,
        "status": "preparing",
    }
    _atomic_json_write(AUX_RUN, run)
    _atomic_json_write(last_run_path(dataset_id), run)
    _prepare_initial_markers(dataset_id, req.force, run_id)
    try:
        AUX_LAST_ERROR.unlink()
    except OSError:
        pass

    task = asyncio.create_task(_run_prepare_aux(dataset_id, req, run_id))
    _bg_tasks.add(task)
    task.add_done_callback(_bg_tasks.discard)

    return AuxPrepareResponse(
        datasetId=dataset_id,
        status="preparing",
        startedAt=started_at,
        runId=run_id,
        message="Préparation en tâche de fond. Consulter GET /datasets/{id}/aux",
    )


def _fail_current_stage(
    dataset_id: str,
    run_id: str,
    error: str,
) -> None:
    markers = dataset_state.read_artifacts(dataset_id)
    if any(
        markers[artifact]["state"] == "failed"
        for artifact in ("pbf", "ors")
    ):
        return
    stage = next(
        (
            artifact
            for artifact in dataset_state.AUX_ARTIFACTS
            if markers[artifact]["state"] == "building"
        ),
        None,
    )
    if stage is None:
        stage = next(
            (
                artifact
                for artifact in dataset_state.AUX_ARTIFACTS
                if markers[artifact]["state"] != "ready"
            ),
            "communes",
        )
    dataset_state.write_artifact(
        dataset_id,
        stage,
        "failed",
        run_id=run_id,
        error=error,
    )


async def _run_prepare_aux(
    dataset_id: str,
    req: AuxPrepareRequest,
    run_id: str,
) -> None:
    cmd = [SCRIPT, dataset_id, "--run-id", run_id]
    if req.force:
        cmd.append("--force")

    last_run = _read_json(last_run_path(dataset_id))
    last_run.update(
        {
            "datasetId": dataset_id,
            "runId": run_id,
            "startedAt": last_run.get("startedAt") or utcnow_iso(),
            "status": "preparing",
        }
    )
    logger.info("[aux] starting prepare dataset=%s args=%s",
                dataset_id, cmd[1:])
    error = None
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        try:
            stdout, _ = await asyncio.wait_for(
                proc.communicate(), timeout=AUX_PREPARE_TIMEOUT_S
            )
            output = stdout.decode(errors="replace")
            for line in output.splitlines():
                logger.info("%s", line)
            if proc.returncode != 0:
                tail = output.strip()[-1000:]
                error = f"script exit {proc.returncode}: {tail}"
            else:
                markers = dataset_state.read_artifacts(dataset_id)
                missing = [
                    artifact
                    for artifact in dataset_state.AUX_ARTIFACTS
                    if markers[artifact]["state"] != "ready"
                ]
                if missing:
                    error = (
                        "script terminé sans valider: "
                        + ", ".join(missing)
                    )
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            error = f"timeout après {AUX_PREPARE_TIMEOUT_S}s"
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"

    if error:
        _fail_current_stage(dataset_id, run_id, error)
        _atomic_json_write(last_run_path(dataset_id), {
            **last_run,
            "status": "failed",
            "finishedAt": utcnow_iso(),
            "error": error,
        })
        try:
            AUX_LAST_ERROR.write_text(error)
        except OSError:
            pass
        logger.error("[aux] prepare failed dataset=%s: %s", dataset_id, error)
    else:
        _atomic_json_write(last_run_path(dataset_id), {
            **last_run,
            "status": "done",
            "finishedAt": utcnow_iso(),
            "error": None,
        })
        logger.info("[aux] prepare done dataset=%s", dataset_id)

    try:
        AUX_LOCK.unlink()
    except OSError:
        pass
    try:
        AUX_RUN.unlink()
    except OSError:
        pass
    if communes_mod.active_dataset() == dataset_id:
        communes_mod.unload_dataset()
    if tunnels_mod.active_dataset() == dataset_id:
        tunnels_mod.unload_dataset()


def reconcile_on_startup() -> int:
    """Clôt une préparation aux interrompue avec le service."""
    if not AUX_LOCK.exists():
        return 0
    run = _read_json(AUX_RUN)
    dataset_id = run.get("datasetId")
    run_id = run.get("runId") or "interrupted"
    if dataset_id and (DATASETS_ROOT / dataset_id).exists():
        _fail_current_stage(
            dataset_id,
            run_id,
            "préparation interrompue par le redémarrage de hermes-api",
        )
        _atomic_json_write(last_run_path(dataset_id), {
            **run,
            "status": "failed",
            "finishedAt": utcnow_iso(),
            "error": "préparation interrompue par le redémarrage de hermes-api",
        })
    for path in (AUX_LOCK, AUX_RUN):
        try:
            path.unlink()
        except FileNotFoundError:
            pass
    return 1
