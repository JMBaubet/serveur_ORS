"""Logique métier : préparation, listing, suppression des datasets."""
import asyncio
import json
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

from . import config, dataset_state, polygons, systemd


def _manifest_path(dataset_id: str) -> Path:
    return config.DATASETS_DIR / dataset_id / "manifest.json"


def _read_manifest(dataset_id: str) -> dict:
    return json.loads(_manifest_path(dataset_id).read_text())


def _write_manifest(dataset_id: str, data: dict) -> None:
    path = _manifest_path(dataset_id)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False))
    tmp.replace(path)


def _update_status(dataset_id: str, status: str, **extra) -> None:
    data = _read_manifest(dataset_id)
    data["status"] = status
    data.update(extra)
    _write_manifest(dataset_id, data)


def _sync_manifest_state(dataset_id: str, **extra) -> dict:
    """Met le manifest à jour depuis les marqueurs d'artefacts."""
    data = _read_manifest(dataset_id)
    summary = dataset_state.summarize(dataset_id)
    data.update(summary)
    data["status"] = dataset_state.legacy_status(summary["state"])
    data.update(extra)
    _write_manifest(dataset_id, data)
    return data


def finish_build(dataset_id: str) -> None:
    _sync_manifest_state(dataset_id, buildActive=False)


def _dataset_size(dataset_id: str) -> int:
    root = config.DATASETS_DIR / dataset_id
    return sum(f.stat().st_size for f in root.rglob("*") if f.is_file())


def _log_line(dataset_id: str, msg: str) -> None:
    log_file = config.LOGS_DIR / f"{dataset_id}.log"
    with open(log_file, "a") as f:
        f.write(f"{datetime.now(timezone.utc).isoformat()} {msg}\n")


def resolve_regions(regions: list[str]) -> list[str]:
    """Résout les régions (identité pour l'instant, point d'extension futur)."""
    return regions


def resolve_zones(zones: list[str]) -> list[dict]:
    """Résout les zones (IDs -> objets polygone complets), triées par id.

    Lève ValueError si une zone est introuvable.
    """
    out: list[dict] = []
    for zone_id in zones:
        obj = polygons.get_polygon(zone_id)
        if obj is None:
            raise ValueError(f"zone introuvable: {zone_id}")
        out.append(obj)
    return sorted(out, key=lambda o: o["id"])


def bbox_union(zone_objs: list[dict]) -> list[float]:
    """Union des bbox : [min_lon, min_lat, max_lon, max_lat]."""
    lons: list[float] = []
    lats: list[float] = []
    for obj in zone_objs:
        b = obj["bbox"]
        lons.extend([b[0], b[2]])
        lats.extend([b[1], b[3]])
    return [min(lons), min(lats), max(lons), max(lats)]


def regions_intersecting_bbox(bbox: list[float]) -> list[str]:
    """Régions de regions.json dont la bbox intersecte celle fournie.

    bbox = [min_lon, min_lat, max_lon, max_lat].
    Lève FileNotFoundError si regions.json manque, ValueError si aucune région.
    """
    index_file = config.PBF_DIR / "regions.json"
    if not index_file.exists():
        raise FileNotFoundError(
            f"{index_file} absent — impossible de résoudre la bbox"
        )
    index = json.loads(index_file.read_text())
    hits: list[str] = []
    for name, info in index.items():
        b = info["bbox"]
        if not (bbox[2] < b[0] or bbox[0] > b[2]
                or bbox[3] < b[1] or bbox[1] > b[3]):
            hits.append(name)
    if not hits:
        raise ValueError("aucune région intersectée")
    return hits


def any_build_in_progress() -> str | None:
    if not config.DATASETS_DIR.exists():
        return None
    for d in config.DATASETS_DIR.iterdir():
        if not d.is_dir():
            continue
        m = d / "manifest.json"
        if not m.exists():
            continue
        try:
            data = json.loads(m.read_text())
            if data.get("buildActive") is True:
                return d.name
            if "buildActive" not in data and data.get("status") == "preparing":
                return d.name
        except json.JSONDecodeError:
            continue
    return None


def _write_ors_config(dataset_id: str, source_pbf: Path) -> None:
    root = config.DATASETS_DIR / dataset_id
    config_yml = f"""server:
  port: {config.ORS_PORT}
ors:
  engine:
    profile_default:
      build:
        source_file: {source_pbf}
        preparation:
          methods:
            lm:
              enabled: false
    elevation:
      cache_path: {root}/elevation_cache
    profiles:
      driving-car:
        enabled: true
      cycling-road:
        enabled: true
"""
    cfg = root / "ors-config.yml"
    cfg.write_text(config_yml)
    cfg.chmod(0o640)


async def _validate_merged_pbf(dataset_id: str, merged: Path) -> None:
    try:
        out = await systemd.run(
            config.OSMIUM, "fileinfo", str(merged), timeout=30
        )
    except (RuntimeError, TimeoutError) as exc:
        raise RuntimeError(f"PBF de dataset invalide: {exc}") from exc
    if "Format: PBF" not in out:
        raise RuntimeError("PBF de dataset invalide (format non reconnu)")
    dataset_state.write_artifact(
        dataset_id,
        "pbf",
        "ready",
        sizeBytes=merged.stat().st_size,
    )


async def _wait_ready(dataset_id: str, timeout_s: int) -> bool:
    """Attend 3 confirmations consécutives ready + is-active.

    Abandonne immédiatement si l'unité systemd passe en failed (boucle de crash).
    """
    REQUIRED = 3
    deadline = time.time() + timeout_s
    consecutive = 0
    async with httpx.AsyncClient() as client:
        while time.time() < deadline:
            if await systemd.is_failed(dataset_id):
                _log_line(dataset_id, "abandon: ors@ en état failed")
                return False
            ok = False
            try:
                r = await client.get(config.ORS_HEALTH_URL, timeout=2.0)
                if r.status_code == 200 and r.json().get("status") == "ready":
                    ok = await systemd.is_running(dataset_id)
            except Exception:
                pass
            if ok:
                consecutive += 1
                if consecutive >= REQUIRED:
                    _log_line(dataset_id, f"ready confirmé {REQUIRED} fois consécutives")
                    return True
            else:
                consecutive = 0
            await asyncio.sleep(config.HEALTH_POLL_INTERVAL_S)
    return False


async def prepare_dataset(dataset_id: str,
                          regions: list[str] | None = None,
                          zones: list[str] | None = None,
                          run_id: str | None = None) -> None:
    root = config.DATASETS_DIR / dataset_id
    pbf_ready = False
    try:
        # Log initial (format conservé : un seul des deux champs selon le mode)
        if zones:
            _log_line(dataset_id, f"prepare_dataset: zones={zones}")
        else:
            _log_line(dataset_id, f"prepare_dataset: regions={regions}")

        # Q5 : stop_all_ors() en premier (commun aux deux modes)
        running = await systemd.list_running_ors()
        if running:
            _log_line(dataset_id, f"arrêt instances: {running}")
        await systemd.stop_all_ors()

        # Construction du PBF source (dépend du mode)
        if zones:
            # Q2 : recalcul autonome des régions intersectées
            zone_objs = resolve_zones(zones)
            bbox = bbox_union(zone_objs)
            intersecting = regions_intersecting_bbox(bbox)
            _log_line(dataset_id, f"régions intersectées: {intersecting}")
            # Q1-Q7 : extraction + merge (lève RuntimeError en cas d'échec)
            merged = await _build_pbf_zones(dataset_id, zone_objs, intersecting)
        else:
            pbfs = [str(config.PBF_DIR / f"{r}.osm.pbf") for r in regions]
            for p in pbfs:
                if not Path(p).exists():
                    raise FileNotFoundError(f"PBF manquant: {p}")
            merged = root / "merged.osm.pbf"
            _log_line(dataset_id, f"osmium merge → {merged}")
            await systemd.run(
                config.OSMIUM, "merge", *pbfs, "-o", str(merged),
                timeout=config.OSMIUM_MERGE_TIMEOUT_S,
            )
            _log_line(dataset_id, "osmium merge terminé")

        await _validate_merged_pbf(dataset_id, merged)
        pbf_ready = True
        _sync_manifest_state(dataset_id)

        # --- Suite commune (strictement inchangée pour le mode regions) ---
        dataset_state.write_artifact(
            dataset_id, "ors", "building", run_id=run_id
        )
        _write_ors_config(dataset_id, merged)
        _log_line(dataset_id, "ors-config.yml écrit")

        for sub in ("graphs", "elevation_cache", "logs"):
            d = root / sub
            d.mkdir(exist_ok=True)
            try:
                d.chmod(0o2770)
            except PermissionError:
                pass
        _log_line(dataset_id, "graphs/, elevation_cache/, logs/ créés")

        await systemd.start(dataset_id)
        _log_line(dataset_id, f"systemctl start ors@{dataset_id}")

        if await _wait_ready(dataset_id, config.BUILD_TIMEOUT_S):
            dataset_state.write_artifact(
                dataset_id, "ors", "ready", run_id=run_id
            )
            _sync_manifest_state(
                dataset_id,
                size_bytes=_dataset_size(dataset_id),
            )
            _log_line(dataset_id, "statut=ready")
        else:
            dataset_state.write_artifact(
                dataset_id,
                "ors",
                "failed",
                run_id=run_id,
                error="ORS n'a pas confirmé son état ready",
            )
            _sync_manifest_state(
                dataset_id,
                last_log_tail=systemd.log_tail(dataset_id),
            )
            _log_line(dataset_id, "statut=failed (timeout)")
    except Exception as e:
        failed_artifact = "ors" if pbf_ready else "pbf"
        dataset_state.write_artifact(
            dataset_id,
            failed_artifact,
            "failed",
            run_id=run_id,
            error=f"{type(e).__name__}: {e}",
        )
        _sync_manifest_state(
            dataset_id,
            last_log_tail=f"{type(e).__name__}: {e}\n\n"
                          f"{systemd.log_tail(dataset_id)}",
        )
        _log_line(dataset_id, f"statut=failed ({type(e).__name__}): {e}")


def cleanup_orphan_extracts() -> int:
    """Supprime les sous-dossiers extracts/ orphelins (Q3bis, Niveau 3).

    Appelé au démarrage de hermes-api. Couvre les crashs brutaux (kill -9,
    OOM, coupure) qui laissent des reliquats d'extraction.
    Retourne le nombre de dossiers supprimés.
    """
    if not config.DATASETS_DIR.exists():
        return 0
    count = 0
    for d in config.DATASETS_DIR.iterdir():
        if not d.is_dir():
            continue
        extracts = d / "extracts"
        if extracts.exists():
            shutil.rmtree(extracts, ignore_errors=True)
            count += 1
    return count


def reconcile_on_startup() -> int:
    """Clôt les builds laissés actifs par un arrêt brutal de hermes-api."""
    count = 0
    if config.DATASETS_DIR.exists():
        for directory in config.DATASETS_DIR.iterdir():
            manifest = directory / "manifest.json"
            if not directory.is_dir() or not manifest.exists():
                continue
            try:
                dataset_state.migrate_legacy(directory.name)
            except Exception:
                pass
            try:
                data = json.loads(manifest.read_text())
            except (OSError, json.JSONDecodeError):
                continue
            if data.get("buildActive") is not True:
                continue
            summary = dataset_state.summarize(directory.name)
            pbf = summary["artifacts"]["pbf"]["state"]
            ors = summary["artifacts"]["ors"]["state"]
            if pbf not in {"ready", "failed"}:
                dataset_state.write_artifact(
                    directory.name,
                    "pbf",
                    "failed",
                    error="build interrompu par le redémarrage de hermes-api",
                )
            elif ors not in {"ready", "failed"}:
                dataset_state.write_artifact(
                    directory.name,
                    "ors",
                    "failed",
                    error="build ORS interrompu par le redémarrage de hermes-api",
                )
            finish_build(directory.name)
            count += 1
    try:
        Path("/run/hermes-api/build.lock").unlink()
    except FileNotFoundError:
        pass
    return count


async def _build_pbf_zones(dataset_id: str, zone_objs: list[dict],
                           intersecting_regions: list[str]) -> Path:
    """Construit merged.osm.pbf par clipping osmium des zones (T50, Q1-Q7).

    Pipeline :
      1. nettoyage défensif extracts/ (Q3bis Niveau 2)
      2. génération d'un unique fichier MultiPolygon regroupant toutes les zones (Q4)
      3. pour chaque région : osmium extract --strategy=complete_ways
                             --polygon <zones-multipolygon.geojson>
                             <PBF_REGION> -o extract-<region>.osm.pbf
      4. osmium merge extract-*.osm.pbf -o merged.osm.pbf

    Note : osmium extract n'accepte qu'un seul --polygon par appel, d'où le
    regroupement des zones dans un MultiPolygon unique.

    Nettoyage extracts/ en finally (Q3bis Niveau 1).

    Lève RuntimeError / TimeoutError / FileNotFoundError en cas d'échec
    (Q1 : abandon immédiat, pas de zone partielle).
    """
    root = config.DATASETS_DIR / dataset_id
    extracts = root / "extracts"
    merged = root / "merged.osm.pbf"

    # Q3bis Niveau 2 : nettoyage défensif des reliquats d'un crash précédent
    if extracts.exists():
        _log_line(dataset_id, "cleanup: extracts/ reliquat supprimé (Niveau 2)")
        shutil.rmtree(extracts, ignore_errors=True)

    extracts.mkdir(parents=True, exist_ok=False)
    zone_ids = [z["id"] for z in zone_objs]

    try:
        _log_line(dataset_id,
                  f"_build_pbf_zones: début "
                  f"({len(zone_objs)} zone(s), {len(intersecting_regions)} région(s))")

        # Étape 1 : génération d'un unique fichier MultiPolygon (Q4)
        # On regroupe toutes les géométries des zones dans une seule Feature
        # de type MultiPolygon afin de n'utiliser qu'un seul --polygon.
        multipolygon_coords: list = []
        for z in zone_objs:
            geom = z["geometry"]
            gtype = geom.get("type")
            if gtype == "Polygon":
                multipolygon_coords.append(geom["coordinates"])
            elif gtype == "MultiPolygon":
                multipolygon_coords.extend(geom["coordinates"])
            else:
                raise RuntimeError(
                    f"géométrie non supportée pour la zone {z['id']}: {gtype}"
                )

        multi_poly_path = extracts / "zones-multipolygon.geojson"
        try:
            multi_poly_path.write_text(json.dumps({
                "type": "Feature",
                "properties": {},
                "geometry": {
                    "type": "MultiPolygon",
                    "coordinates": multipolygon_coords,
                },
            }))
            _log_line(dataset_id,
                      f"génération zones-multipolygon.geojson "
                      f"({len(zone_objs)} zone(s): {','.join(zone_ids)})")
        except OSError as e:
            raise RuntimeError(
                f"génération zones-multipolygon.geojson échouée: {e}"
            ) from e

        # Étape 2 : un extract par région, un seul --polygon (le MultiPolygon)
        extract_files: list[Path] = []
        for region in intersecting_regions:
            pbf_src = config.PBF_DIR / f"{region}.osm.pbf"
            if not pbf_src.exists():
                raise FileNotFoundError(
                    f"PBF manquant: {pbf_src}"
                )
            extract_out = extracts / f"extract-{region}.osm.pbf"
            args: list[str] = [
                config.OSMIUM, "extract",
                "--strategy=complete_ways",
                "--polygon", str(multi_poly_path),
                str(pbf_src), "-o", str(extract_out),
            ]

            _log_line(dataset_id,
                      f"extract {region} "
                      f"({len(zone_objs)} zone(s): {','.join(zone_ids)}) - début")
            try:
                await systemd.run(
                    *args, timeout=config.OSMIUM_EXTRACT_TIMEOUT_S,
                )
            except (RuntimeError, TimeoutError) as e:
                raise RuntimeError(
                    f"osmium extract échoué "
                    f"(region={region}, zones=[{','.join(zone_ids)}]): {e}"
                ) from e
            _log_line(dataset_id, f"extract {region} - fin")
            extract_files.append(extract_out)

        # Étape 3 : merge
        merge_args: list[str] = [
            config.OSMIUM, "merge",
            *[str(p) for p in extract_files],
            "-o", str(merged),
        ]
        _log_line(dataset_id, f"osmium merge → {merged}")
        try:
            await systemd.run(
                *merge_args, timeout=config.OSMIUM_MERGE_TIMEOUT_S,
            )
        except (RuntimeError, TimeoutError) as e:
            raise RuntimeError(f"osmium merge échoué: {e}") from e
        _log_line(dataset_id, "osmium merge terminé")

        return merged
    finally:
        # Q3bis Niveau 1 : nettoyage systématique (succès ou échec)
        shutil.rmtree(extracts, ignore_errors=True)
        _log_line(dataset_id, "_build_pbf_zones: extracts/ nettoyé (Niveau 1)")


def _parse_iso(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        return None


def is_stale(manifest: dict, regions_index: dict) -> bool:
    """True si au moins une région du dataset a été mise à jour après sa création.

    Q5.4 :
    - région absente de regions_index → stale=true
    - updated_at manquant → stale=false (pas d'info fiable)
    - updated_at > created_at → stale=true
    - updated_at <= created_at → stale=false
    - mode zones (regions=null) → stale=false
    """
    manifest_regions = manifest.get("regions")
    if not manifest_regions:
        return False
    created = _parse_iso(manifest.get("created_at"))
    if created is None:
        return False
    for r in manifest_regions:
        info = regions_index.get(r)
        if info is None:
            return True
        updated = _parse_iso(info.get("updated_at"))
        if updated is None:
            continue
        if updated > created:
            return True
    return False


def zones_revisions(zone_objs: list[dict]) -> dict[str, int]:
    """Capture les révisions des polygones réellement utilisées au build."""
    return {
        zone["id"]: int(zone.get("revision", 1))
        for zone in zone_objs
    }


def zones_need_update(manifest: dict) -> tuple[bool, str | None]:
    """Indique si les zones ont changé depuis le dernier build.

    ``zonesRevisions`` est la référence pour les nouveaux manifests. Pour les
    anciens manifests sans ce champ, on utilise ``polygon.updated_at`` par
    rapport à ``dataset.created_at``, comme le repli historique de l'IHM.
    """
    zone_ids = manifest.get("zones")
    if not zone_ids:
        return False, None

    snapshots = manifest.get("zonesRevisions")
    created = _parse_iso(manifest.get("created_at"))
    for zone_id in zone_ids:
        current = polygons.get_polygon(zone_id)
        if current is None:
            return True, "zones"

        current_revision = int(current.get("revision", 1))
        if isinstance(snapshots, dict):
            if zone_id not in snapshots:
                return True, "zones"
            try:
                if current_revision != int(snapshots[zone_id]):
                    return True, "zones"
            except (TypeError, ValueError):
                return True, "zones"
            continue

        updated = _parse_iso(current.get("updated_at"))
        if created is not None and updated is not None and updated > created:
            return True, "zones"
    return False, None


def enrich_manifest_for_read(manifest: dict, regions_index: dict) -> dict:
    """Ajoute les champs calculés communs à GET /datasets et /datasets/{id}."""
    data = dict(manifest)
    data.setdefault("name", None)
    data.setdefault("zonesRevisions", None)
    data["stale"] = is_stale(data, regions_index)
    needs_update, reason = zones_need_update(data)
    data["needsUpdate"] = needs_update
    data["needsUpdateReason"] = reason
    return data

