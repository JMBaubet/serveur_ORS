"""État persistant et dérivé des séquences d'un dataset.

Les états d'artefacts sont écrits dans des fichiers atomiques sous
``<dataset>/.state/``. Le manifest n'est pas la source de vérité d'avancement :
il est enrichi à la lecture avec l'état calculé depuis ces marqueurs.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from . import config

ARTIFACTS = ("pbf", "ors", "communes", "tunnels", "mm")
AUX_ARTIFACTS = ("communes", "tunnels", "mm")
ARTIFACT_STATES = frozenset({"pending", "building", "ready", "failed"})

DATASET_STATE_LABELS = {
    "initializing": "Initialisation",
    "building": "Construction",
    "ready": "Prêt",
    "unavailable": "Indisponible",
    "degradedCommunes": "Dégradé — Communes",
    "degradedTunnels": "Dégradé — Tunnels",
    "degradedAux": "Dégradé — Auxiliaires",
}


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def state_dir(dataset_id: str) -> Path:
    return config.DATASETS_DIR / dataset_id / ".state"


def marker_path(dataset_id: str, artifact: str) -> Path:
    if artifact not in ARTIFACTS:
        raise ValueError(f"artefact inconnu: {artifact}")
    return state_dir(dataset_id) / f"{artifact}.json"


def _atomic_json_write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(
        json.dumps(data, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    os.replace(tmp, path)


def read_artifact(dataset_id: str, artifact: str) -> dict[str, Any]:
    path = marker_path(dataset_id, artifact)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, json.JSONDecodeError):
        return {"state": "pending"}
    if not isinstance(data, dict):
        return {"state": "failed", "error": "marqueur d'état invalide"}
    state = data.get("state")
    if state not in ARTIFACT_STATES:
        return {"state": "failed", "error": f"état d'artefact invalide: {state!r}"}
    return data


def write_artifact(
    dataset_id: str,
    artifact: str,
    state: str,
    *,
    run_id: Optional[str] = None,
    error: Optional[str] = None,
    **extra: Any,
) -> dict[str, Any]:
    """Écrit atomiquement l'état d'un artefact.

    ``startedAt`` et ``completedAt`` sont conservés lorsqu'ils existent déjà.
    """
    if state not in ARTIFACT_STATES:
        raise ValueError(f"état d'artefact invalide: {state}")

    previous = read_artifact(dataset_id, artifact)
    now = utcnow_iso()
    payload: dict[str, Any] = {
        "state": state,
        "updatedAt": now,
    }
    if previous.get("startedAt"):
        payload["startedAt"] = previous["startedAt"]
    if run_id is not None:
        payload["runId"] = run_id
    elif previous.get("runId"):
        payload["runId"] = previous["runId"]

    if state == "building":
        payload.setdefault("startedAt", now)
    elif state == "ready":
        payload.setdefault("startedAt", now)
        payload["completedAt"] = now
    elif state == "failed":
        payload.setdefault("startedAt", now)
        payload["failedAt"] = now
        payload["error"] = error or previous.get("error") or "échec sans détail"
    elif state == "pending":
        for key in ("startedAt", "completedAt", "failedAt", "error"):
            payload.pop(key, None)

    for key, value in extra.items():
        if value is not None:
            payload[key] = value

    _atomic_json_write(marker_path(dataset_id, artifact), payload)
    return payload


def clear_artifact(dataset_id: str, artifact: str) -> None:
    try:
        marker_path(dataset_id, artifact).unlink()
    except FileNotFoundError:
        pass


def reset_for_build(dataset_id: str, run_id: str) -> None:
    """Efface les états précédents et démarre un nouveau build PBF."""
    for artifact in ARTIFACTS:
        clear_artifact(dataset_id, artifact)
    write_artifact(dataset_id, "pbf", "building", run_id=run_id)
    for artifact in ("ors",) + AUX_ARTIFACTS:
        write_artifact(dataset_id, artifact, "pending")


def read_artifacts(dataset_id: str) -> dict[str, dict[str, Any]]:
    artifacts = {
        artifact: read_artifact(dataset_id, artifact)
        for artifact in ARTIFACTS
    }
    root = config.DATASETS_DIR / dataset_id

    try:
        mm_present = (root / "mm").is_dir() and any((root / "mm").iterdir())
    except OSError:
        mm_present = False
    present = {
        "pbf": (root / "merged.osm.pbf").is_file(),
        "ors": (root / "ors-config.yml").is_file(),
        "communes": (root / "communes.geojson").is_file(),
        "tunnels": (root / "tunnels-logiques.json").is_file(),
        "mm": mm_present,
    }
    for artifact, info in artifacts.items():
        if info["state"] == "ready" and not present[artifact]:
            artifacts[artifact] = {
                **info,
                "state": "failed",
                "error": f"artefact {artifact} absent du disque",
            }
    return artifacts


def derive_state(artifacts: dict[str, dict[str, Any]]) -> tuple[str, Optional[str]]:
    """Dérive l'état global du dataset et la phase courante."""
    pbf = artifacts["pbf"]["state"]
    ors = artifacts["ors"]["state"]
    communes = artifacts["communes"]["state"]
    tunnels = artifacts["tunnels"]["state"]
    mm = artifacts["mm"]["state"]

    if pbf == "failed" or ors == "failed":
        phase = "pbf" if pbf == "failed" else "ors"
        return "unavailable", phase
    if pbf != "ready":
        return "initializing", "pbf"
    if ors != "ready":
        return "building", "ors"

    communes_failed = communes == "failed"
    tunnels_failed = tunnels == "failed" or mm == "failed"

    if communes_failed and tunnels_failed:
        return "degradedAux", "communes"
    if communes_failed:
        return "degradedCommunes", "communes"
    if tunnels_failed:
        phase = "tunnels" if tunnels == "failed" else "mm"
        return "degradedTunnels", phase

    if communes == "ready" and tunnels == "ready" and mm == "ready":
        return "ready", None

    for artifact, artifact_state in (
        ("communes", communes),
        ("tunnels", tunnels),
        ("mm", mm),
    ):
        if artifact_state != "ready":
            return "building", artifact
    return "building", None


def legacy_status(state: str) -> str:
    """Mapping temporaire pour les clients qui lisent encore ``status``."""
    if state in {"initializing", "building"}:
        return "preparing"
    if state == "unavailable":
        return "failed"
    return "ready"


def summarize(dataset_id: str) -> dict[str, Any]:
    artifacts = read_artifacts(dataset_id)
    state, phase = derive_state(artifacts)
    timestamps = [
        info.get("updatedAt")
        for info in artifacts.values()
        if info.get("updatedAt")
    ]
    return {
        "state": state,
        "stateLabel": DATASET_STATE_LABELS[state],
        "phase": phase,
        "artifacts": artifacts,
        "stateUpdatedAt": max(timestamps) if timestamps else None,
    }


def enrich_manifest(dataset_id: str, manifest: dict[str, Any]) -> dict[str, Any]:
    """Ajoute l'état calculé au manifest sans écraser ses métadonnées."""
    enriched = dict(manifest)
    summary = summarize(dataset_id)
    enriched.update(summary)
    enriched["status"] = legacy_status(summary["state"])
    return enriched


def migrate_legacy(dataset_id: str) -> None:
    """Adopte prudemment les artefacts créés avant les marqueurs d'état.

    MM n'est jamais adopté automatiquement : un dossier non vide ne prouve pas
    que ``map_matching_2 --prepare`` s'est terminé correctement.
    """
    root = config.DATASETS_DIR / dataset_id
    try:
        manifest = json.loads((root / "manifest.json").read_text())
    except (OSError, json.JSONDecodeError):
        manifest = {}

    pbf = root / "merged.osm.pbf"
    if read_artifact(dataset_id, "pbf")["state"] == "pending" and pbf.is_file():
        if pbf.stat().st_size > 0:
            write_artifact(
                dataset_id,
                "pbf",
                "ready",
                sizeBytes=pbf.stat().st_size,
                legacy=True,
            )

    graphs = root / "graphs"
    old_ready = manifest.get("status") == "ready"
    if (
        read_artifact(dataset_id, "ors")["state"] == "pending"
        and old_ready
        and (root / "ors-config.yml").is_file()
        and graphs.is_dir()
        and any(graphs.iterdir())
    ):
        write_artifact(dataset_id, "ors", "ready", legacy=True)

    communes = root / "communes.geojson"
    if (
        read_artifact(dataset_id, "communes")["state"] == "pending"
        and communes.is_file()
    ):
        try:
            data = json.loads(communes.read_text())
            if data.get("type") == "FeatureCollection":
                write_artifact(dataset_id, "communes", "ready", legacy=True)
        except (OSError, json.JSONDecodeError, AttributeError):
            pass

    tunnels = root / "tunnels-logiques.json"
    if (
        read_artifact(dataset_id, "tunnels")["state"] == "pending"
        and tunnels.is_file()
    ):
        try:
            data = json.loads(tunnels.read_text())
            if isinstance(data, list):
                write_artifact(dataset_id, "tunnels", "ready", legacy=True)
        except (OSError, json.JSONDecodeError):
            pass
