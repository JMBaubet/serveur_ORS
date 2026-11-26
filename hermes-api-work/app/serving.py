"""Sélection et état du dataset actuellement servi par Hermes.

La sélection est persistante et indépendante du dataset en cours de build.
Le nouveau dataset d'un build ne devient jamais automatiquement le dataset
servi.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import httpx

from . import config, dataset_state, systemd

STATE_DIR = Path("/run/hermes-api")
BUILD_LOCK = STATE_DIR / "build.lock"
START_TIMEOUT_S = 180

SERVED_STATE_LABELS = {
    "none": "Aucun",
    "waiting": "En attente",
    "starting": "En cours",
    "active": "Actif",
    "stopped": "Arrêté",
    "failed": "Échec",
}


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def serving_path() -> Path:
    """État persistant global, dans un chemin déjà inscriptible au service."""
    return config.DATASETS_DIR / ".serving" / "serving.json"


def legacy_serving_path() -> Path:
    """Ancien chemin, lisible uniquement si les ACL externes l'ont permis."""
    return config.DATASETS_DIR.parent / "serving.json"


def _read_selection() -> dict[str, Any]:
    for path in (serving_path(), legacy_serving_path()):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (FileNotFoundError, OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict):
            continue
        if path == legacy_serving_path() and data:
            try:
                _write_selection(data)
            except OSError:
                pass
        return data
    return {}


def _write_selection(data: dict[str, Any]) -> None:
    path = serving_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(
        json.dumps(data, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    try:
        os.chmod(tmp, 0o640)
    except OSError:
        pass
    os.replace(tmp, path)


def _age_seconds(value: Optional[str]) -> Optional[float]:
    if not value:
        return None
    try:
        started = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return (datetime.now(timezone.utc) - started).total_seconds()


def _runnable(dataset_id: str) -> tuple[bool, dict[str, Any]]:
    summary = dataset_state.summarize(dataset_id)
    artifacts = summary["artifacts"]
    runnable = (
        artifacts["pbf"]["state"] == "ready"
        and artifacts["ors"]["state"] == "ready"
        and (config.DATASETS_DIR / dataset_id / "ors-config.yml").exists()
    )
    return runnable, summary


async def _health_ready() -> bool:
    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(config.ORS_HEALTH_URL, timeout=2.0)
        return (
            response.status_code == 200
            and response.json().get("status") == "ready"
        )
    except Exception:
        return False


def _response(
    selection: dict[str, Any],
    state: str,
    *,
    reason: Optional[str] = None,
    summary: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    dataset_id = selection.get("datasetId")
    return {
        "datasetId": dataset_id,
        "state": state,
        "stateLabel": SERVED_STATE_LABELS[state],
        "datasetState": summary.get("state") if summary else None,
        "since": (
            selection.get("startRequestedAt")
            if state == "starting"
            else selection.get("stateSince")
        ),
        "reason": reason,
    }


async def get_state() -> dict[str, Any]:
    selection = _read_selection()
    dataset_id = selection.get("datasetId")
    if not dataset_id:
        return _response({}, "none")

    dataset_dir = config.DATASETS_DIR / dataset_id
    if not dataset_dir.exists():
        if selection.get("pendingRebuild"):
            return _response(
                selection,
                "waiting",
                reason="dataset en cours de remplacement",
            )
        return _response(selection, "failed", reason="dataset introuvable")

    summary = dataset_state.summarize(dataset_id)
    if BUILD_LOCK.exists():
        return _response(
            selection,
            "waiting",
            reason="construction en cours",
            summary=summary,
        )

    if summary["state"] == "unavailable":
        return _response(
            selection,
            "failed",
            reason="PBF ou graphe ORS indisponible",
            summary=summary,
        )

    running = await systemd.is_running(dataset_id)
    if running:
        if await _health_ready():
            return _response(selection, "active", summary=summary)
        return _response(selection, "starting", summary=summary)

    last_error = selection.get("lastError")
    if last_error:
        return _response(selection, "failed", reason=last_error, summary=summary)

    requested_at = selection.get("startRequestedAt")
    age = _age_seconds(requested_at)
    if requested_at and not selection.get("stoppedAt"):
        if age is None or age <= START_TIMEOUT_S:
            return _response(selection, "starting", summary=summary)
        return _response(
            selection,
            "failed",
            reason=f"ORS inactif après {START_TIMEOUT_S}s",
            summary=summary,
        )

    if selection.get("stoppedAt"):
        return _response(selection, "stopped", summary=summary)

    runnable, summary = _runnable(dataset_id)
    if runnable:
        return _response(selection, "stopped", summary=summary)
    if summary["state"] == "building":
        return _response(
            selection,
            "waiting",
            reason=f"phase {summary.get('phase') or 'construction'}",
            summary=summary,
        )
    return _response(
        selection,
        "waiting",
        reason="dataset non disponible",
        summary=summary,
    )


async def _start_selected(selection: dict[str, Any]) -> dict[str, Any]:
    dataset_id = selection["datasetId"]
    runnable, summary = _runnable(dataset_id)
    if not runnable:
        if summary["state"] == "unavailable":
            selection["lastError"] = "PBF ou graphe ORS indisponible"
        else:
            selection["lastError"] = None
            _write_selection(selection)
            return _response(
                selection,
                "waiting",
                reason=f"phase {summary.get('phase') or 'construction'}",
                summary=summary,
            )
        _write_selection(selection)
        return _response(
            selection,
            "failed",
            reason=selection["lastError"],
            summary=summary,
        )

    try:
        await systemd.stop_all_ors()
        await systemd.start(dataset_id)
    except Exception as exc:
        selection["lastError"] = f"démarrage ORS impossible: {exc}"
        selection["startRequestedAt"] = None
        _write_selection(selection)
        return _response(
            selection,
            "failed",
            reason=selection["lastError"],
            summary=summary,
        )

    selection["lastError"] = None
    selection["stoppedAt"] = None
    selection["startRequestedAt"] = _utcnow_iso()
    selection["stateSince"] = selection["startRequestedAt"]
    _write_selection(selection)
    return _response(selection, "starting", summary=summary)


async def select_dataset(dataset_id: str) -> dict[str, Any]:
    dataset_dir = config.DATASETS_DIR / dataset_id
    if not dataset_dir.exists():
        raise FileNotFoundError(f"dataset '{dataset_id}' inexistant")

    now = _utcnow_iso()
    selection = {
        "datasetId": dataset_id,
        "selectedAt": now,
        "stateSince": now,
        "startRequestedAt": None,
        "stoppedAt": None,
        "pendingRebuild": False,
        "lastError": None,
    }
    _write_selection(selection)
    if BUILD_LOCK.exists():
        return _response(
            selection,
            "waiting",
            reason="construction en cours",
            summary=dataset_state.summarize(dataset_id),
        )
    return await _start_selected(selection)


async def resume_after_build(build_dataset_id: str) -> dict[str, Any]:
    """Relance le dataset sélectionné après tout build terminal.

    Le dataset construit ne remplace jamais la sélection existante.
    """
    selection = _read_selection()
    dataset_id = selection.get("datasetId")
    if not dataset_id:
        return _response({}, "none")

    if dataset_id == build_dataset_id:
        selection["pendingRebuild"] = False
        selection["stoppedAt"] = None
        _write_selection(selection)

    if not (config.DATASETS_DIR / dataset_id).exists():
        _write_selection(selection)
        return _response(
            selection,
            "waiting" if selection.get("pendingRebuild") else "failed",
            reason=(
                "dataset en cours de remplacement"
                if selection.get("pendingRebuild")
                else "dataset sélectionné introuvable"
            ),
        )
    return await _start_selected(selection)


async def resume_on_startup() -> dict[str, Any]:
    selection = _read_selection()
    if not selection.get("datasetId"):
        return _response({}, "none")
    if BUILD_LOCK.exists():
        return await get_state()
    return await _start_selected(selection)


def mark_stopped(dataset_id: str) -> None:
    selection = _read_selection()
    if selection.get("datasetId") != dataset_id:
        return
    selection["stoppedAt"] = _utcnow_iso()
    selection["startRequestedAt"] = None
    selection["lastError"] = None
    _write_selection(selection)


def mark_start_requested(dataset_id: str) -> None:
    selection = _read_selection()
    if selection.get("datasetId") != dataset_id:
        return
    selection["stoppedAt"] = None
    selection["lastError"] = None
    selection["startRequestedAt"] = _utcnow_iso()
    _write_selection(selection)


def mark_rebuild(dataset_id: str) -> None:
    """Conserve la sélection pendant un delete/recreate du même id."""
    selection = _read_selection()
    if selection.get("datasetId") != dataset_id:
        return
    selection["pendingRebuild"] = True
    selection["stoppedAt"] = None
    selection["startRequestedAt"] = None
    selection["lastError"] = None
    _write_selection(selection)


def clear_selection() -> None:
    for path in (serving_path(), legacy_serving_path()):
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        except OSError:
            pass
