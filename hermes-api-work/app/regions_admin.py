"""Opérations admin sur les régions (T55) : ajout, mise à jour, suppression.

Gère le téléchargement depuis Geofabrik (whitelist, taille max, reprise,
validation osmium fileinfo), l'écriture atomique dans /srv/hermes/pbf/ et la
mise à jour de regions.json.

Ne dépend pas de FastAPI : les ValueErrors sont converties en 400/409/507
par les handlers main.py. Les téléchargements sont exécutés par
`region_jobs` via `download_resumable` (T58).
"""
import asyncio
import json
import logging
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from . import config, dataset_state, downloader, geofabrik, systemd

logger = logging.getLogger(__name__)

MAX_REGION_SIZE_BYTES = 5 * 1024 ** 3       # Q4 : 5 Go
MAX_POLY_SIZE_BYTES = 64 * 1024 ** 2        # .poly : garde-fou 64 Mo

REGIONS_JSON = config.PBF_DIR / "regions.json"

_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")
_RESERVED_IDS = frozenset({"regions", "index"})    # noms réservés

# Sérialise les opérations d'ajout/update (anti-race condition).
# Les jobs sont déjà sérialisés par region_jobs, mais delete_region peut
# arriver en parallèle : on protège la section critique de commit.
_OP_LOCK = asyncio.Lock()

PhaseCallback = Callable[[str], None]
ProgressCallback = Callable[[str, int, int | None], None]
AttemptCallback = Callable[[int, int, str], None]


def validate_region_id(region_id: str) -> str:
    """Valide et normalise un id de région (prévention path traversal).

    Retourne l'id en lowercase (convention hermes : tout est minuscule).
    Lève ValueError si l'id (après normalisation) est invalide ou réservé.
    """
    if not isinstance(region_id, str):
        raise ValueError("id doit être une chaîne")
    region_id = region_id.lower()
    if region_id in _RESERVED_IDS:
        raise ValueError(f"id réservé: {region_id}")
    if not _ID_RE.match(region_id):
        raise ValueError(
            "id invalide (1-64 caractères [a-zA-Z0-9_-])"
        )
    return region_id


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read_regions_json() -> dict:
    if not REGIONS_JSON.exists():
        return {}
    try:
        return json.loads(REGIONS_JSON.read_text())
    except (json.JSONDecodeError, OSError) as e:
        raise ValueError(f"regions.json illisible: {e}")


def _write_regions_json(data: dict) -> None:
    """Écriture atomique de regions.json (force le mode 640)."""
    tmp = REGIONS_JSON.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False))
    os.chmod(tmp, 0o640)
    tmp.replace(REGIONS_JSON)


def _check_whitelist(url: str) -> None:
    """Vérifie que l'URL commence par GEOFABRIK_BASE_URL (Q4.1)."""
    base = config.GEOFABRIK_BASE_URL.rstrip("/")
    if not url.startswith(base + "/"):
        raise ValueError(f"URL non autorisée (whitelist): {url}")


def _discard(path: Path) -> None:
    """Supprime un partiel invalide et ses métadonnées."""
    try:
        path.unlink(missing_ok=True)
    except OSError as e:
        logger.warning("suppression %s: %s", path, e)
    downloader.clear_state(path)


async def _download(
    url: str,
    dest: Path,
    expected_size: int | None,
    *,
    max_bytes: int = MAX_REGION_SIZE_BYTES,
    verify_md5: bool = True,
    progress: Callable[[int, int | None], None] | None = None,
    on_attempt: AttemptCallback | None = None,
    cancel_event: asyncio.Event | None = None,
) -> int:
    """Télécharge url → dest avec reprise et détection de blocage (T58)."""
    return await downloader.download_resumable(
        url,
        dest,
        max_bytes=max_bytes,
        total_expected=expected_size,
        progress=progress,
        on_attempt=on_attempt,
        cancel_event=cancel_event,
        verify_md5=verify_md5,
    )


def _progress_cb(
    on_progress: ProgressCallback | None,
    phase: str,
) -> Callable[[int, int | None], None] | None:
    if on_progress is None:
        return None

    def _cb(written: int, total: int | None) -> None:
        on_progress(phase, written, total)

    return _cb


def _emit_phase(on_phase: PhaseCallback | None, phase: str) -> None:
    if on_phase is not None:
        try:
            on_phase(phase)
        except Exception as e:
            logger.warning("callback phase %s: %s", phase, e)


async def _validate_pbf(path: Path) -> None:
    """Validation osmium fileinfo (Q4.4). Lève ValueError si invalide."""
    try:
        out = await systemd.run(config.OSMIUM, "fileinfo", str(path), timeout=30)
    except (RuntimeError, TimeoutError) as e:
        raise ValueError(f"PBF invalide (osmium fileinfo): {str(e)[:500]}")
    if "Format: PBF" not in out:
        raise ValueError(f"PBF invalide (format non reconnu): {str(out)[:200]}")


def _construct_poly_url(geofabrik_id: str) -> str:
    """Construit l'URL .poly de secours lorsque le catalogue n'en fournit pas.

    Geofabrik publie chaque fichier dans un répertoire portant le nom de la
    région : europe/spain/castilla-y-leon/castilla-y-leon.poly. L'ancienne
    forme abrégée (castilla-y-leon.poly) redirige incorrectement pour les
    sous-régions.
    """
    geofabrik_id = geofabrik_id.strip("/")
    leaf = geofabrik_id.rsplit("/", 1)[-1]
    return (
        f"{config.GEOFABRIK_BASE_URL.rstrip('/')}/"
        f"{geofabrik_id}/{leaf}.poly"
    )


def _build_bbox_from_geometry(geometry: dict) -> list[float]:
    """Calcule [min_lon, min_lat, max_lon, max_lat] depuis un Polygon/MultiPolygon."""
    if geometry["type"] == "Polygon":
        coords = [geometry["coordinates"][0]]
    elif geometry["type"] == "MultiPolygon":
        coords = [ring for poly in geometry["coordinates"] for ring in poly]
    else:
        raise ValueError(f"geometry.type non géré: {geometry['type']}")
    lons = [p[0] for ring in coords for p in ring]
    lats = [p[1] for ring in coords for p in ring]
    return [min(lons), min(lats), max(lons), max(lats)]


async def _find_catalog_region(geofabrik_id: str) -> dict:
    """Résout une région du catalogue Geofabrik (lève ValueError sinon)."""
    catalog = await geofabrik.get_catalog()
    region = next((r for r in catalog["regions"] if r["id"] == geofabrik_id), None)
    if region is None:
        raise ValueError(f"région Geofabrik introuvable: {geofabrik_id}")
    return region


async def resolve_add(region_id: str, geofabrik_id: str) -> dict:
    """Valide l'ajout et prépare le contexte du job (T58).

    Lève ValueError (400), FileExistsError (409) avant toute tâche de fond.
    """
    region_id = validate_region_id(region_id)
    regions = _read_regions_json()
    if region_id in regions:
        raise FileExistsError(f"région existe déjà: {region_id}")

    region = await _find_catalog_region(geofabrik_id)
    pbf_url = region["_pbf_url"]
    _check_whitelist(pbf_url)
    poly_url = region.get("_poly_url") or _construct_poly_url(geofabrik_id)
    _check_whitelist(poly_url)

    return {
        "region_id": region_id,
        "geofabrik_id": geofabrik_id,
        "region": region,
        "pbf_url": pbf_url,
        "poly_url": poly_url,
        "bbox": _build_bbox_from_geometry(region["geometry"]),
    }


async def resolve_update(region_id: str) -> dict:
    """Valide la mise à jour et prépare le contexte du job (T58)."""
    region_id = validate_region_id(region_id)
    regions = _read_regions_json()
    entry = regions.get(region_id)
    if entry is None:
        raise FileNotFoundError(f"région introuvable: {region_id}")
    geofabrik_id = entry.get("geofabrik_id")
    if not geofabrik_id:
        raise ValueError(
            f"geofabrik_id manquant pour {region_id} (migration requise)"
        )

    region = await _find_catalog_region(geofabrik_id)
    pbf_url = region["_pbf_url"]
    _check_whitelist(pbf_url)
    poly_url = region.get("_poly_url") or _construct_poly_url(geofabrik_id)
    _check_whitelist(poly_url)

    return {
        "region_id": region_id,
        "geofabrik_id": geofabrik_id,
        "region": region,
        "pbf_url": pbf_url,
        "poly_url": poly_url,
        "bbox": _build_bbox_from_geometry(region["geometry"]),
    }


async def add_region(
    ctx: dict,
    *,
    on_phase: PhaseCallback | None = None,
    on_progress: ProgressCallback | None = None,
    on_attempt: AttemptCallback | None = None,
    cancel_event: asyncio.Event | None = None,
) -> dict:
    """Ajoute une région à partir du contexte renvoyé par `resolve_add`.

    1. Télécharge le PBF (reprise, taille max, validation osmium)
    2. Tente de télécharger le .poly (best-effort, fallback bbox)
    3. Écriture atomique des fichiers + regions.json

    Lève ValueError (400), FileExistsError (409), PermissionError (507),
    downloader.DownloadError/DownloadCancelled.
    """
    region_id = ctx["region_id"]
    geofabrik_id = ctx["geofabrik_id"]

    async with _OP_LOCK:
        regions = _read_regions_json()
        if region_id in regions:
            raise FileExistsError(f"région existe déjà: {region_id}")

        pbf_tmp = config.PBF_DIR / f".tmp-{region_id}.osm.pbf"
        poly_tmp = config.PBF_DIR / f".tmp-{region_id}.poly"

        # 1. Téléchargement PBF (repris si un partiel valide existe)
        _emit_phase(on_phase, "downloading_pbf")
        size_written = await _download(
            ctx["pbf_url"], pbf_tmp, None,
            progress=_progress_cb(on_progress, "pbf"),
            on_attempt=on_attempt,
            cancel_event=cancel_event,
        )

        _emit_phase(on_phase, "verifying_pbf")
        try:
            await _validate_pbf(pbf_tmp)
        except ValueError:
            _discard(pbf_tmp)
            raise

        # 2. Téléchargement .poly (optionnel)
        _emit_phase(on_phase, "downloading_poly")
        poly_ok = False
        try:
            await _download(
                ctx["poly_url"], poly_tmp, None,
                max_bytes=MAX_POLY_SIZE_BYTES,
                verify_md5=False,
                progress=_progress_cb(on_progress, "poly"),
                on_attempt=on_attempt,
                cancel_event=cancel_event,
            )
            downloader.validate_poly_content(poly_tmp)
            poly_ok = True
        except downloader.DownloadCancelled:
            raise
        except Exception as e:
            logger.warning("poly absent pour %s (%s), fallback bbox", region_id, e)
            _discard(poly_tmp)

        # 3. Commit atomique
        _emit_phase(on_phase, "committing")
        pbf_final = config.PBF_DIR / f"{region_id}.osm.pbf"
        poly_final = config.PBF_DIR / f"{region_id}.poly"
        pbf_tmp.replace(pbf_final)
        downloader.clear_state(pbf_tmp)
        if poly_ok:
            poly_tmp.replace(poly_final)
            downloader.clear_state(poly_tmp)

        entry = {
            "bbox": ctx["bbox"],
            "pbf": pbf_final.name,
            "poly": poly_final.name if poly_ok else None,
            "geofabrik_id": geofabrik_id,
            "updated_at": _utcnow_iso(),
        }
        regions[region_id] = entry
        _write_regions_json(regions)

        logger.info(
            "région ajoutée: %s (geofabrik_id=%s, size=%d)",
            region_id, geofabrik_id, size_written,
        )
        return {
            "id": region_id,
            "size_bytes": size_written,
            "updated_at": entry["updated_at"],
        }


def _scan_affected_datasets(region_id: str, regions_index: dict) -> list[dict]:
    """Liste les datasets qui utilisent `region_id`, avec {id, status, stale}.

    Purement informatif : une erreur de permissions sur DATASETS_DIR ne doit
    pas faire échouer un commit de région déjà effectué.
    """
    out: list[dict] = []
    try:
        if not config.DATASETS_DIR.exists():
            return out
        entries = list(config.DATASETS_DIR.iterdir())
    except OSError as e:
        logger.warning("scan des datasets impossible (%s), liste vide", e)
        return out
    for d in entries:
        try:
            if not d.is_dir():
                continue
            m = d / "manifest.json"
            if not m.exists():
                continue
            manifest = json.loads(m.read_text())
        except (json.JSONDecodeError, OSError):
            continue
        regions = manifest.get("regions") or []
        if region_id not in regions:
            continue
        summary = dataset_state.summarize(d.name)
        out.append({
            "id": manifest.get("id", d.name),
            "status": dataset_state.legacy_status(summary["state"]),
            "state": summary["state"],
            "stateLabel": summary["stateLabel"],
            "stale": _is_dataset_stale(manifest, regions_index),
        })
    return out


def _is_dataset_stale(manifest: dict, regions_index: dict) -> bool:
    """Copie locale de datasets.is_stale pour éviter l'import circulaire."""
    from .datasets import is_stale
    return is_stale(manifest, regions_index)


async def update_region(
    ctx: dict,
    *,
    on_phase: PhaseCallback | None = None,
    on_progress: ProgressCallback | None = None,
    on_attempt: AttemptCallback | None = None,
    cancel_event: asyncio.Event | None = None,
) -> dict:
    """Met à jour une région à partir du contexte renvoyé par `resolve_update`.

    1. Re-télécharge le PBF (reprise, streaming, taille max, osmium)
    2. Re-télécharge le .poly (best-effort, ancien conservé si échec)
    3. Remplace les fichiers atomiquement + met à jour regions.json
    4. Retourne {id, updated_at, affected_datasets}

    Lève ValueError (400), FileNotFoundError (404), PermissionError (507),
    downloader.DownloadError/DownloadCancelled.
    """
    region_id = ctx["region_id"]

    async with _OP_LOCK:
        regions = _read_regions_json()
        entry = regions.get(region_id)
        if entry is None:
            raise FileNotFoundError(f"région introuvable: {region_id}")

        pbf_tmp = config.PBF_DIR / f".tmp-{region_id}.osm.pbf"
        poly_tmp = config.PBF_DIR / f".tmp-{region_id}.poly"

        # 1. Téléchargement PBF
        _emit_phase(on_phase, "downloading_pbf")
        size_written = await _download(
            ctx["pbf_url"], pbf_tmp, None,
            progress=_progress_cb(on_progress, "pbf"),
            on_attempt=on_attempt,
            cancel_event=cancel_event,
        )

        _emit_phase(on_phase, "verifying_pbf")
        try:
            await _validate_pbf(pbf_tmp)
        except ValueError:
            _discard(pbf_tmp)
            raise

        # 2. Téléchargement .poly (best-effort, on garde l'ancien si échec)
        _emit_phase(on_phase, "downloading_poly")
        poly_ok = False
        try:
            await _download(
                ctx["poly_url"], poly_tmp, None,
                max_bytes=MAX_POLY_SIZE_BYTES,
                verify_md5=False,
                progress=_progress_cb(on_progress, "poly"),
                on_attempt=on_attempt,
                cancel_event=cancel_event,
            )
            downloader.validate_poly_content(poly_tmp)
            poly_ok = True
        except downloader.DownloadCancelled:
            raise
        except Exception as e:
            logger.warning(
                "poly absent pour %s (%s), conservation de l'ancien",
                region_id, e,
            )
            _discard(poly_tmp)

        # 3. Commit atomique
        _emit_phase(on_phase, "committing")
        pbf_final = config.PBF_DIR / f"{region_id}.osm.pbf"
        pbf_tmp.replace(pbf_final)
        downloader.clear_state(pbf_tmp)
        if poly_ok:
            poly_final = config.PBF_DIR / f"{region_id}.poly"
            poly_tmp.replace(poly_final)
            downloader.clear_state(poly_tmp)
        # si poly absent, on garde l'ancien (entry["poly"] inchangé)

        entry["bbox"] = ctx["bbox"]
        entry["pbf"] = pbf_final.name
        if poly_ok:
            entry["poly"] = f"{region_id}.poly"
        entry["updated_at"] = _utcnow_iso()
        regions[region_id] = entry
        _write_regions_json(regions)

        affected = _scan_affected_datasets(region_id, regions)
        logger.info(
            "région mise à jour: %s (size=%d, affected=%d)",
            region_id, size_written, len(affected),
        )
        return {
            "id": region_id,
            "updated_at": entry["updated_at"],
            "affected_datasets": affected,
        }


def delete_region(region_id: str) -> None:
    """Supprime une région (fichiers + entrée dans regions.json).

    T55 : n'échoue pas si des datasets existent (leur merged.osm.pbf reste
    intact, ils deviennent stale=true). Lève FileNotFoundError (404) si
    la région n'existe pas, ValueError (400) si l'id est invalide.
    """
    region_id = validate_region_id(region_id)
    regions = _read_regions_json()
    entry = regions.get(region_id)
    if entry is None:
        raise FileNotFoundError(f"région introuvable: {region_id}")

    # Suppression des fichiers (best-effort)
    for fname in (entry.get("pbf"), entry.get("poly")):
        if not fname:
            continue
        f = config.PBF_DIR / fname
        try:
            f.unlink(missing_ok=True)
        except OSError as e:
            logger.warning("suppression %s: %s", f, e)

    # Mise à jour regions.json
    regions.pop(region_id, None)
    _write_regions_json(regions)
    logger.info("région supprimée: %s", region_id)
