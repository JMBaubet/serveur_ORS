"""Application FastAPI — routes /api/v1 (reference §6.3/6.4)."""
import asyncio
import json
import logging
import shutil
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import (
    communes,
    config,
    dataset_state,
    datasets,
    geofabrik,
    poly,
    polygons,
    serving,
    systemd,
    tunnels,
)
from . import region_jobs
from .auth import require_admin
from .communes import (
    CommunesDetectRequest,
    CommunesDetectResponse,
    get_commune_index,
    passage_communes,
)
from .models import DatasetCreate, PolygonCreate, PolygonReplace, RegionCreate
from .timeutils import utcnow_iso
from .tunnels import (
    TunnelsDetectRequest,
    TunnelsDetectResponse,
    get_tunnel_index,
)
from .tunnels import detect as tunnels_detect_algo

from . import aux
from .aux import AuxPrepareRequest, AuxPrepareResponse, AuxStatusResponse

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifecycle startup/shutdown de hermes-api (T57-F).

    Fusionne les 2 hooks @app.on_event("startup") historiques :
      - cleanup_orphan_extracts() : nettoyage des extracts/ orphelins
      - budget_check : vérification MAX_DATASET_REGIONS × OSMIUM_EXTRACT_TIMEOUT_S
    """
    logger = logging.getLogger(__name__)

    # --- startup : cleanup orphan extracts (ex _on_startup_cleanup) ---
    try:
        n = datasets.cleanup_orphan_extracts()
        if n:
            logger.info(
                "cleanup_orphan_extracts: %d dossier(s) orphelin(s) supprimé(s)", n
            )
    except Exception as e:
        logger.warning("cleanup_orphan_extracts: échec (%s)", e)

    # --- startup : builds interrompus ---
    try:
        n = datasets.reconcile_on_startup()
        if n:
            logger.warning("builds interrompus réconciliés: %d", n)
    except Exception as e:
        logger.warning("reconcile builds: échec (%s)", e)

    try:
        n = aux.reconcile_on_startup()
        if n:
            logger.warning("préparation aux interrompue réconciliée")
    except Exception as e:
        logger.warning("reconcile aux: échec (%s)", e)

    # --- startup : jobs de téléchargement interrompus (T58) ---
    try:
        n = region_jobs.reconcile_on_startup()
        if n:
            logger.warning(
                "téléchargements interrompus: %d job(s) marqué(s) 'interrupted'", n
            )
    except Exception as e:
        logger.warning("reconcile téléchargements: échec (%s)", e)

    # --- startup : budget check (ex _on_startup_budget_check) ---
    regions_budget = config.MAX_DATASET_REGIONS * config.OSMIUM_EXTRACT_TIMEOUT_S
    if regions_budget > config.BUILD_TIMEOUT_S:
        max_safe = config.BUILD_TIMEOUT_S // config.OSMIUM_EXTRACT_TIMEOUT_S
        logger.warning(
            "Budget incohérent : MAX_DATASET_REGIONS(%d) × "
            "OSMIUM_EXTRACT_TIMEOUT_S(%ds) = %ds > BUILD_TIMEOUT_S(%ds). "
            "Un build multi-régions saturé peut être coupé prématurément. "
            "Réduire MAX_DATASET_REGIONS à ≤ %d, ou augmenter BUILD_TIMEOUT_S ≥ %ds.",
            config.MAX_DATASET_REGIONS,
            config.OSMIUM_EXTRACT_TIMEOUT_S,
            regions_budget,
            config.BUILD_TIMEOUT_S,
            max_safe,
            regions_budget,
        )
    else:
        logger.info(
            "Budgets cohérents : %d régions × %ds = %ds (BUILD_TIMEOUT_S=%ds, marge %ds)",
            config.MAX_DATASET_REGIONS,
            config.OSMIUM_EXTRACT_TIMEOUT_S,
            regions_budget,
            config.BUILD_TIMEOUT_S,
            config.BUILD_TIMEOUT_S - regions_budget,
        )

    # --- startup : restore du dataset sélectionné ---
    try:
        await serving.resume_on_startup()
    except Exception as e:
        logger.warning("reprise dataset sélectionné: échec (%s)", e)

    yield

    # --- shutdown : rien pour l'instant ---
    logger.info("hermes-api shutdown")


app = FastAPI(title="hermes API", version="0.1.0", lifespan=lifespan)

# UI admin (T55) — templates Jinja2 + assets statiques
APP_DIR = Path(__file__).parent
templates = Jinja2Templates(directory=str(APP_DIR / "templates"))
app.mount("/admin/static", StaticFiles(directory=str(APP_DIR / "static")), name="admin_static")

# Fichiers d'état pour le service de veille automatique (phase 4).
STATE_DIR = Path("/run/hermes-api")
LAST_ACTIVITY = STATE_DIR / "last-activity"
BUILD_LOCK = STATE_DIR / "build.lock"

# Tâches de fond du POST /datasets : références conservées pour éviter le GC.
_bg_tasks: set[asyncio.Task] = set()


@app.middleware("http")
async def update_last_activity(request: Request, call_next):
    """Met à jour /run/hermes-api/last-activity à chaque requête (phase 4)."""
    try:
        LAST_ACTIVITY.touch(exist_ok=True)
    except OSError:
        pass
    return await call_next(request)


@app.get("/api/v1/ping")
async def ping():
    """Endpoint trivial pour le keep-alive côté client (phase 4)."""
    return {"status": "ok"}


# --- UI admin (T55) ----------------------------------------------------------

@app.get("/admin/", response_class=HTMLResponse)
async def admin_home(request: Request):
    """Page d'accueil de l'UI admin."""
    return templates.TemplateResponse(request, "index.html")


async def _run_prepare(dataset_id: str,
                       regions: list[str] | None = None,
                       zones: list[str] | None = None,
                       run_id: str | None = None) -> None:
    """Prépare un dataset en arrière-plan.

    Pose /run/hermes-api/build.lock pendant toute la durée du build pour
    que le script de veille (hermes-idle-check.sh) ne suspende pas le
    serveur pendant une préparation de dataset (phase 4).
    """
    try:
        BUILD_LOCK.write_text(dataset_id)
        await datasets.prepare_dataset(
            dataset_id, regions=regions, zones=zones, run_id=run_id
        )
    except Exception:
        # déjà loggé + manifest mis à jour par prepare_dataset
        pass
    finally:
        try:
            datasets.finish_build(dataset_id)
        except Exception:
            pass
        try:
            await serving.resume_after_build(dataset_id)
        except Exception:
            pass
        finally:
            try:
                BUILD_LOCK.unlink()
            except FileNotFoundError:
                pass


@app.get("/admin/regions", response_class=HTMLResponse)
async def admin_regions_page(request: Request):
    """Page admin : liste des régions."""
    return templates.TemplateResponse(request, "regions.html")


@app.get("/admin/geofabrik", response_class=HTMLResponse)
async def admin_geofabrik_page(request: Request):
    """Page admin : catalogue Geofabrik."""
    return templates.TemplateResponse(request, "geofabrik.html")


# --- Datasets ----------------------------------------------------------------

@app.get("/api/v1/datasets")
async def list_datasets():
    out = []
    if not config.DATASETS_DIR.exists():
        return out
    regions_index = _load_regions_index()
    try:
        entries = sorted(config.DATASETS_DIR.iterdir())
    except PermissionError:
        return out
    for d in entries:
        try:
            if not d.is_dir():
                continue
            m = d / "manifest.json"
            if not m.exists():
                continue
            data = json.loads(m.read_text())
            data = dataset_state.enrich_manifest(d.name, data)
            data = datasets.enrich_manifest_for_read(data, regions_index)
            out.append(data)
        except (PermissionError, json.JSONDecodeError):
            continue
    return out


@app.get("/api/v1/datasets/{dataset_id}")
async def get_dataset(dataset_id: str):
    m = config.DATASETS_DIR / dataset_id / "manifest.json"
    try:
        if not m.exists():
            raise HTTPException(404, "dataset introuvable")
        data = json.loads(m.read_text())
    except PermissionError:
        raise HTTPException(403, "permissions insuffisantes sur ce dataset")
    data = dataset_state.enrich_manifest(dataset_id, data)
    if data.get("state") == "unavailable" and not data.get("last_log_tail"):
        data["last_log_tail"] = systemd.log_tail(dataset_id)
    regions_index = _load_regions_index()
    return datasets.enrich_manifest_for_read(data, regions_index)


@app.get("/api/v1/regions")
async def list_regions():
    """Liste les régions indexées avec leur contour GeoJSON (T48)."""
    index_file = config.PBF_DIR / "regions.json"
    if not index_file.exists():
        return []
    try:
        index = json.loads(index_file.read_text())
    except (json.JSONDecodeError, PermissionError):
        return []
    out = []
    for name, info in index.items():
        geom = poly.region_geojson(info, config.PBF_DIR)
        out.append({
            "id": name,
            "bbox": info.get("bbox"),
            "has_poly": bool(info.get("poly")),
            "geojson": geom,
            "geofabrik_id": info.get("geofabrik_id"),
            "updated_at": info.get("updated_at"),
        })
    return out


# --- Admin : catalogue Geofabrik (T55, T56) ----------------------------------

@app.get("/api/v1/geofabrik/regions")
async def get_geofabrik_regions(
    refresh: bool = False,
    _: None = Depends(require_admin),
):
    """Catalogue Geofabrik enrichi (T55, T56). Auth admin requise."""
    catalog = await geofabrik.get_catalog(refresh=refresh)
    index_file = config.PBF_DIR / "regions.json"
    try:
        regions_index = json.loads(index_file.read_text()) if index_file.exists() else {}
    except (json.JSONDecodeError, PermissionError):
        regions_index = {}
    enriched = await geofabrik.enrich_catalog(catalog, regions_index)
    return geofabrik.public_view(enriched)


@app.post("/api/v1/regions", status_code=202)
async def admin_create_region(
    payload: RegionCreate,
    _: None = Depends(require_admin),
):
    """Ajoute une région depuis Geofabrik (T55/T58). Auth admin requise.

    Le téléchargement est une tâche de fond : la réponse 202 contient le
    `job_id` à interroger via GET /api/v1/regions/downloads/{job_id}.
    """
    try:
        job = await region_jobs.start_add(payload.id, payload.geofabrik_id)
    except region_jobs.JobBusy as e:
        raise HTTPException(
            409, detail={"message": str(e), "job_id": e.job_id}
        )
    except ValueError as e:
        raise HTTPException(400, str(e))
    except FileExistsError as e:
        raise HTTPException(409, str(e))
    except PermissionError as e:
        raise HTTPException(507, str(e))
    except httpx.HTTPError as e:
        raise HTTPException(503, f"catalogue Geofabrik injoignable: {e}")
    return {"job_id": job["job_id"], "id": job["region_id"], "status": job["status"]}


# --- Jobs de téléchargement (T58) -------------------------------------------
# Routes statiques déclarées avant /regions/{region_id}.

@app.get("/api/v1/regions/downloads")
async def list_region_downloads(
    active: bool = False,
    _: None = Depends(require_admin),
):
    """Liste les jobs de téléchargement (actifs ou 50 derniers)."""
    return region_jobs.list_jobs(active_only=active)


@app.get("/api/v1/regions/downloads/{job_id}")
async def get_region_download(
    job_id: str,
    _: None = Depends(require_admin),
):
    """État et progression d'un job de téléchargement."""
    try:
        return region_jobs.get_job(job_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except region_jobs.JobNotFound:
        raise HTTPException(404, "job de téléchargement introuvable")


@app.post("/api/v1/regions/downloads/{job_id}/cancel", status_code=202)
async def cancel_region_download(
    job_id: str,
    _: None = Depends(require_admin),
):
    """Demande l'annulation d'un job (le fichier partiel est conservé)."""
    try:
        return region_jobs.cancel_job(job_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except region_jobs.JobNotFound:
        raise HTTPException(404, "job de téléchargement introuvable")


@app.post("/api/v1/regions/downloads/{job_id}/resume", status_code=202)
async def resume_region_download(
    job_id: str,
    _: None = Depends(require_admin),
):
    """Reprend un job interrompu/échoué à partir du fichier partiel."""
    try:
        return region_jobs.resume_job(job_id)
    except region_jobs.JobBusy as e:
        raise HTTPException(
            409, detail={"message": str(e), "job_id": e.job_id}
        )
    except ValueError as e:
        raise HTTPException(400, str(e))
    except region_jobs.JobNotFound:
        raise HTTPException(404, "job de téléchargement introuvable")


@app.put("/api/v1/regions/{region_id}", status_code=202)
async def admin_update_region(
    region_id: str,
    _: None = Depends(require_admin),
):
    """Met à jour une région (re-téléchargement en tâche de fond, T55/T58)."""
    try:
        job = await region_jobs.start_update(region_id)
    except region_jobs.JobBusy as e:
        raise HTTPException(
            409, detail={"message": str(e), "job_id": e.job_id}
        )
    except ValueError as e:
        raise HTTPException(400, str(e))
    except FileNotFoundError as e:
        raise HTTPException(404, str(e))
    except PermissionError as e:
        raise HTTPException(507, str(e))
    except httpx.HTTPError as e:
        raise HTTPException(503, f"catalogue Geofabrik injoignable: {e}")
    return {"job_id": job["job_id"], "id": job["region_id"], "status": job["status"]}


@app.delete("/api/v1/regions/{region_id}", status_code=204)
async def admin_delete_region(
    region_id: str,
    _: None = Depends(require_admin),
):
    """Supprime une région (fichiers + entrée). Auth admin requise (T55).

    N'échoue pas si des datasets existent (ils deviennent stale=true).
    Refuse la suppression pendant un téléchargement sur la même région.
    """
    from . import regions_admin
    active = region_jobs.active_for_region(region_id.lower())
    if active is not None:
        raise HTTPException(
            409,
            detail={
                "message": "téléchargement en cours sur cette région",
                "job_id": active["job_id"],
            },
        )
    try:
        regions_admin.delete_region(region_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except FileNotFoundError as e:
        raise HTTPException(404, str(e))
    return None


@app.post("/api/v1/datasets", status_code=202)
async def create_dataset(payload: DatasetCreate):
    # --- Q2.1 : XOR regions XOR zones, [] traité comme absent ------------
    has_regions = bool(payload.regions)
    has_zones = bool(payload.zones)

    if not has_regions and not has_zones:
        # Distinguer : l'un fourni mais vide, l'autre absent
        if payload.regions is not None and payload.zones is None:
            raise HTTPException(
                400,
                "La liste des régions est vide. Si vous venez de sélectionner "
                "une région dans l’application, un problème inattendu est "
                "survenu : réessayez, puis signalez-le au support."
            )
        if payload.zones is not None and payload.regions is None:
            raise HTTPException(
                400,
                "La liste des zones est vide. Si vous venez de sélectionner "
                "une zone dans l’application, un problème inattendu est "
                "survenu : réessayez, puis signalez-le au support."
            )
        raise HTTPException(
            400,
            "Aucun périmètre fourni (ni région ni zone). Si vous venez de "
            "sélectionner un périmètre dans l’application, un problème "
            "inattendu est survenu : réessayez, puis signalez-le au support."
        )
    if has_regions and has_zones:
        raise HTTPException(
            400,
            "Régions et zones ne peuvent pas être fournies ensemble. Si vous "
            "n’avez sélectionné qu’un seul type de périmètre dans "
            "l’application, un problème inattendu est survenu : réessayez, "
            "puis signalez-le au support."
        )

    regions = payload.regions if has_regions else None
    zones = payload.zones if has_zones else None

    # --- Conflit de build -----------------------------------------------
    in_progress = datasets.any_build_in_progress()
    if in_progress:
        raise HTTPException(409, f"build déjà en cours: {in_progress}")
    if aux.is_preparing():
        raise HTTPException(409, "préparation auxiliaire déjà en cours")

    # --- Q4.4 : MAX_DATASET_ZONES avant resolve_zones (fail fast) -------
    if zones is not None and len(zones) > config.MAX_DATASET_ZONES:
        raise HTTPException(
            400,
            f"trop de zones: {len(zones)} (max {config.MAX_DATASET_ZONES})"
        )

    # --- Résolution -----------------------------------------------------
    try:
        if regions is not None:
            resolved_regions = datasets.resolve_regions(regions)
            zone_objs = None
        else:
            resolved_regions = None
            zone_objs = datasets.resolve_zones(zones)
    except (ValueError, FileNotFoundError) as e:
        raise HTTPException(400, str(e))

    # --- Q4.4 : MAX_DATASET_REGIONS -------------------------------------
    if resolved_regions is not None and len(resolved_regions) > config.MAX_DATASET_REGIONS:
        raise HTTPException(
            400,
            f"trop de régions: {len(resolved_regions)} "
            f"(max {config.MAX_DATASET_REGIONS})"
        )

    # --- Q4.4 : MAX_DATASET_AREA_KM2 (mode zones) -----------------------
    if zone_objs is not None:
        total_area = sum(polygons.polygon_area_km2(z["geometry"]) for z in zone_objs)
        if total_area > config.MAX_DATASET_AREA_KM2:
            raise HTTPException(
                400,
                f"surface totale {int(total_area)} km² "
                f"(max {config.MAX_DATASET_AREA_KM2} km²)"
            )

    # --- T44 : validation PBF en amont ----------------------------------
    if resolved_regions is not None:
        missing = [r for r in resolved_regions
                   if not (config.PBF_DIR / f"{r}.osm.pbf").exists()]
    else:
        bbox = datasets.bbox_union(zone_objs)
        try:
            intersecting = datasets.regions_intersecting_bbox(bbox)
        except (ValueError, FileNotFoundError) as e:
            raise HTTPException(400, str(e))
        missing = [r for r in intersecting
                   if not (config.PBF_DIR / f"{r}.osm.pbf").exists()]
    if missing:
        raise HTTPException(
            400, f"PBF manquant pour: {', '.join(missing)}"
        )

    # --- Création du manifest + tâche de fond ---------------------------
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    slug_source = regions if regions is not None else zones
    slug = "-".join(slug_source)[:40]
    dataset_id = payload.name or f"ds-{ts}-{slug}"
    dataset_dir = config.DATASETS_DIR / dataset_id

    if dataset_dir.exists():
        raise HTTPException(409, f"dataset existe déjà: {dataset_id}")

    dataset_dir.mkdir(parents=True)
    run_id = uuid.uuid4().hex
    dataset_state.reset_for_build(dataset_id, run_id)
    summary = dataset_state.summarize(dataset_id)
    manifest = {
        "id": dataset_id,
        "name": payload.name,
        "regions": resolved_regions,
        "zones": zones,
        "zonesRevisions": (
            datasets.zones_revisions(zone_objs)
            if zone_objs is not None
            else None
        ),
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "status": dataset_state.legacy_status(summary["state"]),
        "state": summary["state"],
        "stateLabel": summary["stateLabel"],
        "phase": summary["phase"],
        "artifacts": summary["artifacts"],
        "runId": run_id,
        "buildActive": True,
        "size_bytes": 0,
        "ors_version": "9.9.0",
    }
    datasets._write_manifest(dataset_id, manifest)
    BUILD_LOCK.write_text(dataset_id)

    task = asyncio.create_task(
        _run_prepare(
            dataset_id,
            regions=regions,
            zones=zones,
            run_id=run_id,
        )
    )
    _bg_tasks.add(task)
    task.add_done_callback(_bg_tasks.discard)

    return {
        "id": dataset_id,
        "status": "preparing",
        "state": summary["state"],
        "stateLabel": summary["stateLabel"],
        "phase": summary["phase"],
        "runId": run_id,
    }


@app.delete("/api/v1/datasets/{dataset_id}", status_code=204)
async def delete_dataset(dataset_id: str):
    d = config.DATASETS_DIR / dataset_id
    if not d.exists():
        raise HTTPException(404, "dataset introuvable")
    manifest = d / "manifest.json"
    if manifest.exists():
        try:
            data = json.loads(manifest.read_text())
        except (OSError, json.JSONDecodeError):
            data = {}
        if data.get("buildActive") is True:
            raise HTTPException(409, "build dataset en cours")
    if aux.preparing_for(dataset_id):
        raise HTTPException(409, "préparation auxiliaire en cours")
    serving.mark_rebuild(dataset_id)
    if await systemd.is_running(dataset_id):
        await systemd.stop(dataset_id)
    shutil.rmtree(d)
    return None


# --- Instances ---------------------------------------------------------------

@app.get("/api/v1/instances")
async def list_instances():
    running = await systemd.list_running_ors()
    return [{"id": r, "status": "active"} for r in running]


@app.post("/api/v1/instances/{dataset_id}/start")
async def start_instance(dataset_id: str):
    d = config.DATASETS_DIR / dataset_id
    if not d.exists():
        raise HTTPException(404, "dataset introuvable")
    if not (d / "ors-config.yml").exists():
        raise HTTPException(409, "ors-config.yml manquant")
    try:
        await systemd.stop_all_ors()
        await systemd.start(dataset_id)
    except Exception as exc:
        raise HTTPException(500, f"démarrage ORS impossible: {exc}")
    serving.mark_start_requested(dataset_id)
    return {"id": dataset_id, "status": "starting"}


@app.post("/api/v1/instances/{dataset_id}/stop")
async def stop_instance(dataset_id: str):
    d = config.DATASETS_DIR / dataset_id
    if not d.exists():
        raise HTTPException(404, "dataset introuvable")
    await systemd.stop(dataset_id)
    serving.mark_stopped(dataset_id)
    # A7 (Phase C/D) : libère les index communes et tunnels du dataset
    # actif. Comportement documenté côté M1 : le prochain appel
    # /communes/detect ou /tunnels/detect rechargera l'index (~30-50 ms).
    communes.unload_dataset()
    tunnels.unload_dataset()
    return {"id": dataset_id, "status": "stopped"}


# --- Dataset servi -----------------------------------------------------------

@app.get("/api/v1/serving")
async def get_serving():
    return await serving.get_state()


@app.put("/api/v1/serving/{dataset_id}")
async def select_serving(dataset_id: str):
    try:
        return await serving.select_dataset(dataset_id)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc))


@app.delete("/api/v1/serving", status_code=204)
async def clear_serving():
    await systemd.stop_all_ors()
    serving.clear_selection()
    return None


# --- Communes (Phase C) ------------------------------------------------------

@app.post(
    "/api/v1/communes/detect",
    response_model=CommunesDetectResponse,
    response_model_by_alias=True,
)
async def communes_detect(req: CommunesDetectRequest):
    """Détecte les communes traversées par une trace GPX.

    Charge (ou réutilise) l'index du dataset demandé. Un seul dataset
    peut être en mémoire à la fois — un appel sur un dataset différent
    décharge le précédent.

    Codes :
      200 — succès (même si `passages: []`)
      404 — dataset inconnu, ou `communes.geojson` absent
      422 — moins de 2 points, coordonnées invalides
      500 — erreur interne (index corrompu, GeoJSON invalide)
    """
    try:
        idx = get_commune_index(req.dataset_id)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc))
    try:
        passages = passage_communes(req.points, idx, req.params)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    return CommunesDetectResponse(
        traceId=req.trace_id,
        datasetId=req.dataset_id,
        detectedAt=utcnow_iso(),
        passages=passages,
    )


# --- Tunnels (Phase D) -------------------------------------------------------

@app.post(
    "/api/v1/tunnels/detect",
    response_model=TunnelsDetectResponse,
    response_model_by_alias=True,
)
async def tunnels_detect(req: TunnelsDetectRequest):
    """Détecte les tunnels traversés via map_matching_2 + OSM.

    Codes :
      200 — succès (même si `tunnels: []`)
      404 — dataset inconnu, `tunnels-logiques.json` ou `mm/` absent
      422 — moins de 2 points, coordonnées invalides
      500 — map_matching_2 erreur, timeout, ou absent
    """
    try:
        idx = get_tunnel_index(req.dataset_id)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc))
    try:
        found = tunnels_detect_algo(
            req.points, req.dataset_id, idx, req.params)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc))
    except RuntimeError as exc:
        raise HTTPException(500, str(exc))
    return TunnelsDetectResponse(
        traceId=req.trace_id,
        datasetId=req.dataset_id,
        detectedAt=utcnow_iso(),
        params=req.params,
        tunnels=found,
    )

# --- Aux (Phase E) -----------------------------------------------------------

@app.get(
    "/api/v1/datasets/{dataset_id}/aux",
    response_model=AuxStatusResponse,
    response_model_by_alias=True,
)
async def aux_status(dataset_id: str):
    """Statut des artefacts auxiliaires (communes, tunnels, mm/).

    Codes :
      200 — succès
      404 — dataset inconnu
    """
    if not (config.DATASETS_DIR / dataset_id).exists():
        raise HTTPException(404, f"dataset '{dataset_id}' inexistant")
    return aux.get_status(dataset_id)


@app.post(
    "/api/v1/datasets/{dataset_id}/aux/prepare",
    response_model=AuxPrepareResponse,
    response_model_by_alias=True,
)
async def aux_prepare(dataset_id: str, req: AuxPrepareRequest):
    """Lance la génération des artefacts auxiliaires (admin).

    Pose /run/hermes-api/aux-prepare.lock pendant la génération.
    Le script sous-jacent peut prendre 5-15 min (mm/).

    Codes :
      200 — préparation lancée (réponse status=preparing)
      401 — token admin absent/invalide
      404 — dataset inconnu
      409 — build ORS en cours, ou aux prepare déjà en cours
    """
    try:
        return await aux.prepare(dataset_id, req)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc))
    except RuntimeError as exc:
        raise HTTPException(409, str(exc))


def _load_regions_index() -> dict:
    index_file = config.PBF_DIR / "regions.json"
    if not index_file.exists():
        return {}
    try:
        return json.loads(index_file.read_text())
    except (json.JSONDecodeError, PermissionError):
        return {}


# --- Polygons (T51, T54) -----------------------------------------------------

@app.get("/api/v1/polygons")
async def list_polygons():
    return polygons.list_polygons()


@app.get("/api/v1/polygons/{polygon_id}")
async def get_polygon(polygon_id: str):
    try:
        polygons.validate_id(polygon_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    obj = polygons.get_polygon(polygon_id)
    if obj is None:
        raise HTTPException(404, "polygone introuvable")
    return obj


@app.post("/api/v1/polygons", status_code=201)
async def create_polygon(payload: PolygonCreate):
    try:
        return polygons.create_polygon(
            payload.id, payload.name, payload.geometry,
            description=payload.description,
        )
    except ValueError as e:
        raise HTTPException(400, str(e))
    except FileExistsError:
        raise HTTPException(409, f"polygone existe déjà: {payload.id}")


@app.put("/api/v1/polygons/{polygon_id}")
async def replace_polygon(polygon_id: str, payload: PolygonReplace):
    try:
        return polygons.replace_polygon(
            polygon_id, payload.name, payload.geometry,
            description=payload.description,
        )
    except ValueError as e:
        raise HTTPException(400, str(e))
    except FileNotFoundError:
        raise HTTPException(404, "polygone introuvable")


@app.delete("/api/v1/polygons/{polygon_id}", status_code=204)
async def delete_polygon(polygon_id: str):
    try:
        polygons.delete_polygon(polygon_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except FileNotFoundError:
        raise HTTPException(404, "polygone introuvable")
    return None

