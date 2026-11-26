"""Téléchargement HTTP reprenable avec détection de blocage (T58).

Primitive utilisée pour les `.osm.pbf` et `.poly` Geofabrik :

- conserve le fichier partiel et ses métadonnées (ETag / Last-Modified / taille)
  entre deux tentatives, un redémarrage du service ou un rechargement de page ;
- reprend via `Range` + `If-Range` (retour arrière automatique si le serveur
  ignore le Range ou si le fichier a changé) ;
- détecte un blocage réseau au bout de `GEOFABRIK_READ_TIMEOUT_S` sans octet ;
- réessaie avec backoff exponentiel, puis vérifie la taille et le MD5 publié
  par Geofabrik (`<url>.md5`).

Aucune dépendance FastAPI : les erreurs sont des exceptions Python.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import random
import re
import time
from pathlib import Path
from typing import Callable

import httpx

from . import config

logger = logging.getLogger(__name__)
if not logger.handlers:                      # root logger reste en WARNING (uvicorn)
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("[%(name)s] %(message)s"))
    logger.addHandler(_handler)
    logger.setLevel(logging.INFO)

_CHUNK_SIZE = 1024 * 1024                    # 1 MiB
_META_SUFFIX = ".meta.json"
_META_PERSIST_INTERVAL_S = 2.0
_MD5_TIMEOUT_S = 15.0
_MD5_RE = re.compile(r"^[0-9a-f]{32}$")

ProgressCallback = Callable[[int, int | None], None]
AttemptCallback = Callable[[int, int, str], None]


class DownloadError(RuntimeError):
    """Échec définitif du téléchargement (message destiné à l'admin)."""


class DownloadCancelled(Exception):
    """Téléchargement annulé par l'admin (le partiel est conservé)."""


class _RetryableError(Exception):
    """Erreur transitoire justifiant une reprise à l'offset courant."""


def partial_meta_path(dest: Path) -> Path:
    """Chemin du sidecar de métadonnées associé à un fichier partiel."""
    return dest.with_name(dest.name + _META_SUFFIX)


def clear_state(dest: Path) -> None:
    """Supprime le sidecar après un commit réussi (le partiel n'existe plus)."""
    try:
        partial_meta_path(dest).unlink(missing_ok=True)
    except OSError as e:
        logger.warning("nettoyage métadonnées %s: %s", dest, e)


def _discard_partial(dest: Path) -> None:
    """Supprime le partiel et ses métadonnées (données non fiables)."""
    for path in (dest, partial_meta_path(dest)):
        try:
            path.unlink(missing_ok=True)
        except OSError as e:
            logger.warning("suppression %s: %s", path, e)


def _load_meta(dest: Path) -> dict | None:
    path = partial_meta_path(dest)
    try:
        data = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _save_meta(dest: Path, meta: dict) -> None:
    path = partial_meta_path(dest)
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_text(json.dumps(meta, ensure_ascii=False))
        os.chmod(tmp, 0o640)
        tmp.replace(path)
    except OSError as e:
        logger.warning("écriture métadonnées %s: %s", path, e)
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass


def _utc_iso() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _int_or_none(value: str | None) -> int | None:
    if not value:
        return None
    try:
        parsed = int(value)
    except ValueError:
        return None
    return parsed if parsed >= 0 else None


def _parse_content_range(value: str | None) -> tuple[int | None, int | None]:
    """Analyse `bytes 100-199/1000` → (100, 1000) ; `bytes */1000` → (None, 1000)."""
    if not value:
        return None, None
    match = re.match(r"bytes\s+(?:(\d+)-(\d+)|\*)/(\d+|\*)", value.strip())
    if not match:
        return None, None
    start = int(match.group(1)) if match.group(1) is not None else None
    total = int(match.group(3)) if match.group(3) not in (None, "*") else None
    return start, total


def check_disk_space(directory: Path, needed_bytes: int) -> None:
    """Vérifie l'espace libre (marge 10 %). Lève PermissionError → HTTP 507."""
    import shutil
    needed_with_margin = int(needed_bytes * 1.1)
    usage = shutil.disk_usage(directory)
    if usage.free < needed_with_margin:
        raise PermissionError(
            f"disque plein (besoin {needed_with_margin // 1024 ** 2} Mo, "
            f"libre {usage.free // 1024 ** 2} Mo)"
        )


def _cancel_requested(cancel_event: asyncio.Event | None) -> bool:
    return cancel_event is not None and cancel_event.is_set()


async def _sleep_or_cancel(delay: float,
                           cancel_event: asyncio.Event | None) -> None:
    if cancel_event is None:
        await asyncio.sleep(delay)
        return
    try:
        await asyncio.wait_for(cancel_event.wait(), timeout=delay)
    except asyncio.TimeoutError:
        return
    raise DownloadCancelled("téléchargement annulé")


def _backoff_delay(attempt: int) -> float:
    base = min(
        config.GEOFABRIK_RETRY_BASE_S * (2 ** max(0, attempt - 1)),
        config.GEOFABRIK_RETRY_MAX_S,
    )
    return base + random.uniform(0, base * 0.25)


def _md5_file(path: Path) -> str:
    digest = hashlib.md5()
    with open(path, "rb") as f:
        while True:
            block = f.read(4 * 1024 * 1024)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


async def fetch_expected_md5(
    url: str,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    timeout: float = _MD5_TIMEOUT_S,
) -> str | None:
    """Récupère le MD5 publié par Geofabrik (`<url>.md5`), best-effort."""
    if not url:
        return None
    try:
        async with httpx.AsyncClient(
            timeout=timeout,
            follow_redirects=True,
            transport=transport,
        ) as client:
            r = await client.get(url + ".md5")
            if r.status_code != 200:
                logger.info("MD5 indisponible pour %s (HTTP %s)", url, r.status_code)
                return None
            token = (r.text or "").strip().split()
            if not token:
                return None
            candidate = token[0].lower()
            if not _MD5_RE.match(candidate):
                logger.warning("MD5 Geofabrik illisible pour %s: %r", url, r.text[:80])
                return None
            return candidate
    except Exception as e:  # réseau, timeout, contenu inattendu : non bloquant
        logger.info("MD5 indisponible pour %s (%s)", url, e)
        return None


def validate_poly_content(path: Path) -> None:
    """Contrôle minimal pour ne pas enregistrer une page d'erreur HTML en .poly."""
    try:
        with open(path, "rb") as f:
            head = f.read(64 * 1024)
    except OSError as e:
        raise ValueError(f".poly illisible: {e}")
    if not head.strip():
        raise ValueError(".poly vide")
    if head.lstrip().startswith(b"<"):
        raise ValueError("réponse HTML reçue au lieu d'un .poly")
    if b"END" not in head.upper():
        raise ValueError("format .poly invalide (marqueur END absent)")


async def _verify_integrity(
    dest: Path,
    url: str,
    md5_url: str | None,
    transport: httpx.AsyncBaseTransport | None,
    cancel_event: asyncio.Event | None,
) -> tuple[bool, str | None]:
    """Vérifie le MD5 distant si disponible. Retourne (ok, message_erreur)."""
    if _cancel_requested(cancel_event):
        raise DownloadCancelled("téléchargement annulé")
    expected = await fetch_expected_md5(md5_url or url, transport=transport)
    if expected is None:
        logger.warning(
            "%s: MD5 indisponible, contrôle de taille uniquement", dest.name
        )
        return True, None
    actual = await asyncio.to_thread(_md5_file, dest)
    if actual != expected:
        logger.error(
            "%s: MD5 incorrect (attendu %s, obtenu %s)",
            dest.name, expected, actual,
        )
        return False, "MD5 incorrect (fichier corrompu)"
    logger.info("%s: MD5 vérifié (%s)", dest.name, expected)
    return True, None


async def download_resumable(
    url: str,
    dest: Path,
    *,
    max_bytes: int,
    total_expected: int | None = None,
    progress: ProgressCallback | None = None,
    on_attempt: AttemptCallback | None = None,
    cancel_event: asyncio.Event | None = None,
    verify_md5: bool = True,
    md5_url: str | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> int:
    """Télécharge `url` vers `dest` en reprenant les tentatives précédentes.

    Retourne le nombre d'octets du fichier final. Lève `DownloadError` en cas
    d'échec définitif, `DownloadCancelled` si `cancel_event` est positionné,
    `PermissionError` si le disque est plein et `ValueError` si la taille
    maximale est dépassée.

    `transport` n'est là que pour les tests (`httpx.MockTransport`).
    """
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)

    meta = _load_meta(dest)
    if dest.exists():
        offset = dest.stat().st_size
        # Un partiel sans métadonnées valides ne peut pas être repris de façon sûre.
        if meta is None or meta.get("url") != url:
            logger.info("partiel %s non repris (métadonnées absentes/obsolètes)", dest)
            _discard_partial(dest)
            meta = None
        elif total_expected is not None and meta.get("total_bytes") not in (None, total_expected):
            logger.info("partiel %s obsolète (taille distante modifiée)", dest)
            _discard_partial(dest)
            meta = None
        elif offset > max_bytes:
            _discard_partial(dest)
            raise ValueError(
                f"fichier > {max_bytes // 1024 ** 3} Go (limite T55)"
            )

    last_error = "échec inconnu"

    for attempt in range(1, config.GEOFABRIK_MAX_ATTEMPTS + 1):
        if _cancel_requested(cancel_event):
            raise DownloadCancelled("téléchargement annulé")
        if on_attempt is not None:
            try:
                on_attempt(
                    attempt,
                    config.GEOFABRIK_MAX_ATTEMPTS,
                    last_error if attempt > 1 else "",
                )
            except Exception as e:
                logger.warning("callback tentative: %s", e)

        # Offset recalculé à chaque tentative : le partiel a pu être tronqué
        # (redémarrage depuis zéro) ou complété entre-temps.
        offset = 0
        meta = _load_meta(dest)
        if dest.exists() and meta is not None and meta.get("url") == url:
            offset = dest.stat().st_size

        # Partiel déjà complet (ex. coupure entre la fin du corps et le commit) :
        # inutile de renvoyer une requête Range au-delà du dernier octet.
        total_known = (meta or {}).get("total_bytes")
        if offset > 0 and total_known and offset >= total_known:
            if offset > total_known:
                logger.info("%s: partiel incohérent (%d > %d), reprise à zéro",
                            dest.name, offset, total_known)
                _discard_partial(dest)
                meta = None
                offset = 0
            else:
                logger.info("%s: partiel déjà complet (%d octets), vérification",
                            dest.name, offset)
                if not verify_md5:
                    return offset
                ok, integrity_error = await _verify_integrity(
                    dest, url, md5_url, transport, cancel_event
                )
                if ok:
                    return offset
                _discard_partial(dest)
                meta = None
                offset = 0
                last_error = integrity_error or "intégrité invalide"

        headers = {"Accept-Encoding": "identity"}
        if offset > 0:
            headers["Range"] = f"bytes={offset}-"
            validator = meta.get("etag") or meta.get("last_modified")
            if validator:
                headers["If-Range"] = validator

        logger.info(
            "téléchargement %s (tentative %d/%d, offset=%d)",
            dest.name, attempt, config.GEOFABRIK_MAX_ATTEMPTS, offset,
        )

        try:
            async with asyncio.timeout(config.GEOFABRIK_ATTEMPT_TIMEOUT_S):
                async with httpx.AsyncClient(
                    timeout=httpx.Timeout(
                        connect=config.GEOFABRIK_CONNECT_TIMEOUT_S,
                        read=config.GEOFABRIK_READ_TIMEOUT_S,
                        write=30.0,
                        pool=30.0,
                    ),
                    follow_redirects=True,
                    transport=transport,
                ) as client:
                    async with client.stream("GET", url, headers=headers) as response:
                        status = response.status_code

                        if status == 416:
                            _, total = _parse_content_range(
                                response.headers.get("content-range")
                            )
                            if total is not None and offset == total:
                                return offset
                            _discard_partial(dest)
                            raise _RetryableError(
                                "requête Range refusée (416), reprise depuis zéro"
                            )

                        if offset > 0 and status == 200:
                            # Serveur ignorant le Range ou fichier modifié :
                            # le corps est complet, on repart de zéro.
                            logger.info(
                                "%s: Range ignoré ou fichier modifié, "
                                "redémarrage depuis zéro", dest.name,
                            )
                            offset = 0
                            _discard_partial(dest)
                            meta = None
                            total_expected = None
                        elif offset > 0 and status == 206:
                            start, total = _parse_content_range(
                                response.headers.get("content-range")
                            )
                            if start is not None and start != offset:
                                raise _RetryableError(
                                    f"Content-Range incohérent: début {start}, "
                                    f"offset local {offset}"
                                )
                            if total is not None:
                                total_expected = total
                        elif status == 200:
                            pass
                        elif status in (408, 429) or status >= 500:
                            raise _RetryableError(f"HTTP {status}")
                        else:
                            response.raise_for_status()
                            raise _RetryableError(f"HTTP {status}")

                        total = total_expected
                        if total is None:
                            content_range = response.headers.get("content-range")
                            if content_range:
                                _, total = _parse_content_range(content_range)
                            else:
                                total = _int_or_none(
                                    response.headers.get("content-length")
                                )
                                if total is not None:
                                    total += offset

                        if total is not None and total > max_bytes:
                            raise ValueError(
                                f"fichier > {max_bytes // 1024 ** 3} Go (limite T55)"
                            )
                        if total is not None:
                            check_disk_space(dest.parent, max(0, total - offset))

                        etag = response.headers.get("etag")
                        last_modified = response.headers.get("last-modified")
                        meta = {
                            "url": url,
                            "etag": etag,
                            "last_modified": last_modified,
                            "total_bytes": total,
                            "bytes_downloaded": offset,
                            "updated_at": _utc_iso(),
                        }
                        _save_meta(dest, meta)

                        last_persist = time.monotonic()
                        mode = "ab" if offset else "wb"
                        with open(dest, mode) as f:
                            async for chunk in response.aiter_bytes(_CHUNK_SIZE):
                                if _cancel_requested(cancel_event):
                                    raise DownloadCancelled("téléchargement annulé")
                                if not chunk:
                                    continue
                                offset += len(chunk)
                                if offset > max_bytes:
                                    raise ValueError(
                                        f"fichier > {max_bytes // 1024 ** 3} Go "
                                        f"(limite T55)"
                                    )
                                f.write(chunk)
                                if progress is not None:
                                    try:
                                        progress(offset, total)
                                    except Exception as e:
                                        logger.warning("callback progression: %s", e)
                                now = time.monotonic()
                                if now - last_persist >= _META_PERSIST_INTERVAL_S:
                                    _save_meta(dest, {
                                        **meta,
                                        "bytes_downloaded": offset,
                                        "total_bytes": total,
                                        "updated_at": _utc_iso(),
                                    })
                                    last_persist = now

                        if total is not None and offset != total:
                            raise _RetryableError(
                                f"transfert incomplet: {offset}/{total} octets"
                            )

            # Transfert complet : vérification d'intégrité.
            if verify_md5:
                ok, integrity_error = await _verify_integrity(
                    dest, url, md5_url, transport, cancel_event
                )
                if not ok:
                    _discard_partial(dest)
                    last_error = integrity_error or "intégrité invalide"
                    if attempt < config.GEOFABRIK_MAX_ATTEMPTS:
                        await _sleep_or_cancel(
                            _backoff_delay(attempt), cancel_event
                        )
                        continue
                    raise DownloadError(last_error)

            _save_meta(dest, {
                "url": url,
                "etag": (meta or {}).get("etag"),
                "last_modified": (meta or {}).get("last_modified"),
                "total_bytes": total,
                "bytes_downloaded": offset,
                "updated_at": _utc_iso(),
            })
            return offset

        except DownloadCancelled:
            _save_meta(dest, {
                "url": url,
                **(meta or {}),
                "bytes_downloaded": dest.stat().st_size if dest.exists() else 0,
                "updated_at": _utc_iso(),
            })
            raise
        except ValueError:
            # Limite de taille : définitif, on ne reprend pas.
            _discard_partial(dest)
            raise
        except PermissionError:
            # Disque plein : le partiel reste réutilisable après libération.
            _save_meta(dest, {
                "url": url,
                **(meta or {}),
                "bytes_downloaded": dest.stat().st_size if dest.exists() else 0,
                "updated_at": _utc_iso(),
            })
            raise
        except (httpx.ReadTimeout, httpx.ConnectTimeout, httpx.PoolTimeout) as e:
            last_error = (
                f"aucune donnée reçue pendant "
                f"{config.GEOFABRIK_READ_TIMEOUT_S} s (connexion bloquée)"
                if isinstance(e, httpx.ReadTimeout)
                else f"délai de connexion dépassé ({type(e).__name__})"
            )
        except (httpx.ConnectError, httpx.ReadError, httpx.WriteError,
                httpx.RemoteProtocolError) as e:
            last_error = f"connexion interrompue ({type(e).__name__}: {e})"
        except TimeoutError:
            last_error = (
                f"durée maximale de tentative atteinte "
                f"({config.GEOFABRIK_ATTEMPT_TIMEOUT_S} s)"
            )
        except _RetryableError as e:
            last_error = str(e)
        except httpx.HTTPStatusError as e:
            _discard_partial(dest)
            raise DownloadError(
                f"HTTP {e.response.status_code} pour {url} "
                f"({e.response.reason_phrase})"
            )
        except DownloadError:
            raise
        except Exception as e:
            last_error = f"{type(e).__name__}: {e}"

        # Erreur transitoire : on conserve le partiel et on reprend plus tard.
        _save_meta(dest, {
            "url": url,
            **(meta or {}),
            "bytes_downloaded": dest.stat().st_size if dest.exists() else 0,
            "updated_at": _utc_iso(),
        })
        logger.warning(
            "%s: tentative %d/%d échouée (%s), reprise prévue",
            dest.name, attempt, config.GEOFABRIK_MAX_ATTEMPTS, last_error,
        )
        if attempt >= config.GEOFABRIK_MAX_ATTEMPTS:
            break
        await _sleep_or_cancel(_backoff_delay(attempt), cancel_event)

    raise DownloadError(
        f"téléchargement abandonné après {config.GEOFABRIK_MAX_ATTEMPTS} "
        f"tentatives : {last_error}"
    )
