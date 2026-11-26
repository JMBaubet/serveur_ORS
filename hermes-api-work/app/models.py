"""Modèles Pydantic pour les payloads et manifest.json."""
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field


class DatasetCreate(BaseModel):
    name: Optional[str] = Field(
        None, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$",
        description="Identifiant optionnel (sinon généré automatiquement)",
    )
    regions: Optional[list[str]] = None
    zones: Optional[list[str]] = None


class Manifest(BaseModel):
    id: str
    name: Optional[str] = None
    regions: Optional[list[str]] = None
    zones: Optional[list[str]] = None
    zones_revisions: Optional[dict[str, int]] = Field(
        default=None, alias="zonesRevisions"
    )
    created_at: datetime
    status: Literal["preparing", "ready", "failed"]
    state: Literal[
        "initializing",
        "building",
        "ready",
        "unavailable",
        "degradedCommunes",
        "degradedTunnels",
        "degradedAux",
    ] = "initializing"
    state_label: Optional[str] = Field(default=None, alias="stateLabel")
    phase: Optional[str] = None
    artifacts: dict = Field(default_factory=dict)
    run_id: Optional[str] = Field(default=None, alias="runId")
    build_active: bool = Field(default=False, alias="buildActive")
    needs_update: bool = Field(default=False, alias="needsUpdate")
    needs_update_reason: Optional[str] = Field(
        default=None, alias="needsUpdateReason"
    )
    size_bytes: int = 0
    ors_version: str = "9.9.0"
    last_log_tail: Optional[str] = None


class PolygonCreate(BaseModel):
    id: str
    name: str
    description: str | None = None
    geometry: dict


class PolygonReplace(BaseModel):
    name: str
    description: str | None = None
    geometry: dict



class RegionCreate(BaseModel):
    id: str
    geofabrik_id: str

