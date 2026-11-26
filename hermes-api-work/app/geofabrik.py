"""Catalogue Geofabrik : téléchargement, cache, enrichissement (T55, T56).

Structure de sortie `GET /geofabrik/regions` :
    {
      "fetched_at": "…Z",
      "regions": [
        {
          "id", "name", "parent", "path", "level",
          "size", "last_update", "already_added",
          "state", "age_days", "geometry"
        }, …
      ]
    }

Le champ `state` a 4 valeurs (Q3.7, priorité stale > old > current) :
    - "absent"  : pas dans regions.json
    - "stale"   : déjà ajouté + Geofabrik a publié une version plus récente
    - "old"     : déjà ajouté + updated_at local > 60 jours
    - "current" : déjà ajouté + à jour
"""
import json
import logging
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import httpx

from . import config

logger = logging.getLogger(__name__)

_CATALOG_PATH = config.PBF_DIR / "geofabrik_catalog.json"
_CATALOG_SCHEMA_VERSION = 2       # v2 : conserve les URL .poly officielles
_CATALOG_TTL_S = 7 * 86400        # Q3.10 : 7 jours
_STALE_AGE_DAYS = 60              # Q3.9 : 2 mois
_HEAD_TIMEOUT_S = 15.0   # était 5.0 — Geofabrik CDN peut être lent (>5s)
_FETCH_TIMEOUT_S = 30.0


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


# --- Cache ---
def _is_cache_fresh() -> bool:
    if not _CATALOG_PATH.exists():
        return False
    try:
        data = json.loads(_CATALOG_PATH.read_text())
        if data.get("schema_version") != _CATALOG_SCHEMA_VERSION:
            return False
        fetched_at = _parse_iso(data.get("fetched_at"))
        if fetched_at is None:
            return False
        age_s = (datetime.now(timezone.utc) - fetched_at).total_seconds()
        return age_s < _CATALOG_TTL_S
    except (json.JSONDecodeError, OSError):
        return False


def _read_cache() -> dict | None:
    try:
        return json.loads(_CATALOG_PATH.read_text())
    except (json.JSONDecodeError, OSError):
        return None


def _write_cache(data: dict) -> None:
    tmp = _CATALOG_PATH.with_suffix(_CATALOG_PATH.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False))
    tmp.replace(_CATALOG_PATH)


# --- Transform ---
def _build_index(features: list[dict]) -> dict[str, dict]:
    index: dict[str, dict] = {}
    for f in features:
        pid = f.get("properties", {}).get("id")
        if pid:
            index[pid] = f
    return index


def _resolve_path(local_id: str, index: dict[str, dict]) -> list[str]:
    """Remonte la chaîne des parents. Retourne [continent, …pays, …région]."""
    path = [local_id]
    seen = {local_id}
    cur = index.get(local_id)
    while cur:
        parent = cur.get("properties", {}).get("parent")
        if not parent or parent in seen:
            break
        path.append(parent)
        seen.add(parent)
        cur = index.get(parent)
    path.reverse()
    return path


def _transform(features: list[dict]) -> list[dict]:
    """Filtre (pbf + geometry présents) et reconstruit id/parent/path/level."""
    index = _build_index(features)
    out: list[dict] = []
    for f in features:
        p = f.get("properties", {})
        local_id = p.get("id")
        if not local_id:
            continue
        urls = p.get("urls", {})
        pbf_url = urls.get("pbf")
        poly_url = urls.get("poly")
        geometry = f.get("geometry")
        if not pbf_url or not geometry:
            continue
        path = _resolve_path(local_id, index)
        out.append({
            "id": "/".join(path),
            "name": p.get("name", local_id),
            "parent": "/".join(path[:-1]) if len(path) > 1 else None,
            "path": path,
            "level": len(path),
            "geometry": geometry,
            "_pbf_url": pbf_url,  # interne, retiré par public_view
            "_poly_url": poly_url,  # URL officielle, parfois None
        })
    return out


# --- Fetch ---
async def _fetch_from_geofabrik() -> dict:
    async with httpx.AsyncClient(timeout=_FETCH_TIMEOUT_S, follow_redirects=True) as c:
        r = await c.get(config.GEOFABRIK_CATALOG_URL)
        r.raise_for_status()
        data = r.json()
    regions = _transform(data.get("features", []))
    return {
        "schema_version": _CATALOG_SCHEMA_VERSION,
        "fetched_at": _utcnow_iso(),
        "source_url": config.GEOFABRIK_CATALOG_URL,
        "regions": regions,
    }


async def get_catalog(refresh: bool = False) -> dict:
    """Retourne le catalogue (cache si frais, sinon fetch + écriture)."""
    if not refresh and _is_cache_fresh():
        cache = _read_cache()
        if cache:
            return cache
    try:
        fresh = await _fetch_from_geofabrik()
        _write_cache(fresh)
        return fresh
    except Exception as e:
        stale = _read_cache()
        if stale:
            logger.warning("Geofabrik inaccessible (%s), cache périmé servi", e)
            return stale
        raise


# --- HEAD + enrich ---
async def _head_pbf(client: httpx.AsyncClient,
                    url: str) -> tuple[int | None, str | None]:
    try:
        r = await client.head(url, timeout=_HEAD_TIMEOUT_S, follow_redirects=True)
        if r.status_code != 200:
            return None, None
        size = int(r.headers["content-length"]) if "content-length" in r.headers else None
        lm = r.headers.get("last-modified")
        last_update = None
        if lm:
            try:
                last_update = parsedate_to_datetime(lm).astimezone(
                    timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            except Exception:
                pass
        return size, last_update
    except Exception:
        return None, None


async def enrich_catalog(catalog: dict, regions_index: dict) -> dict:
    """Ajoute already_added, state, age_days (+ HEAD pour size/last_update).

    Modifie `catalog` en place et le retourne.
    """
    by_gid: dict[str, dict] = {}
    for key, info in regions_index.items():
        gid = info.get("geofabrik_id")
        if gid:
            by_gid[gid] = {"key": key, "updated_at": info.get("updated_at")}

    now = datetime.now(timezone.utc)
    async with httpx.AsyncClient() as client:
        for r in catalog["regions"]:
            local = by_gid.get(r["id"])
            if not local:
                r["already_added"] = False
                r["state"] = "absent"
                r["age_days"] = None
                r["size"] = None
                r["last_update"] = None
                continue

            r["already_added"] = True
            size, last_update = await _head_pbf(client, r["_pbf_url"])
            r["size"] = size
            r["last_update"] = last_update

            updated_at = _parse_iso(local.get("updated_at"))
            r["age_days"] = (now - updated_at).days if updated_at else None

            lu = _parse_iso(last_update)
            if lu and updated_at and lu > updated_at:
                r["state"] = "stale"
            elif r["age_days"] is not None and r["age_days"] >= _STALE_AGE_DAYS:
                r["state"] = "old"
            else:
                r["state"] = "current"
    return catalog


def public_view(catalog: dict) -> dict:
    """Retourne la vue exposable à l'API (sans URL internes)."""
    return {
        "fetched_at": catalog["fetched_at"],
        "regions": [
            {k: v for k, v in r.items() if not k.startswith("_")}
            for r in catalog["regions"]
        ],
    }
