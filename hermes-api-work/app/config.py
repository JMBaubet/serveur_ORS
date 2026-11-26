"""Constantes et chemins partagés par le contrôleur hermes."""
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

DATASETS_DIR = Path("/srv/hermes/datasets")
PBF_DIR      = Path("/srv/hermes/pbf")
LOGS_DIR     = Path("/srv/hermes/logs")
POLYGONS_DIR = Path("/srv/hermes/polygons")
ORS_JAR      = Path("/srv/hermes/ors.jar")

ORS_PORT        = 8002
ORS_HEALTH_URL  = f"http://127.0.0.1:{ORS_PORT}/ors/v2/health"

# Chemins résolus (Ubuntu 24.04 : /bin → /usr/bin)
SYSTEMCTL  = "/usr/bin/systemctl"
JOURNALCTL = "/usr/bin/journalctl"
OSMIUM     = "/usr/bin/osmium"

# Configuration externalisée (T35)
HERMES_CONF = Path("/etc/hermes/hermes.conf")

def _read_conf(path: Path) -> dict[str, str]:
    """Parse un fichier KEY=VALUE (format shell, sans export ni quotes)."""
    out: dict[str, str] = {}
    try:
        for line in path.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, _, v = line.partition("=")
            out[k.strip()] = v.strip()
    except OSError:
        # Fichier absent ou illisible (permissions) : on garde les défauts.
        pass
    return out

_CONF = _read_conf(HERMES_CONF)

def _get_int(key: str, default: int) -> int:
    try:
        return int(_CONF[key])
    except (KeyError, ValueError):
        return default

def _get_int_new(key: str, default: int) -> int:
    """Helper pour les variables T53 : warning + fallback (Q2)."""
    raw = _CONF.get(key)
    if raw is None:
        logger.warning("hermes.conf: %s absent, fallback=%d", key, default)
        return default
    try:
        val = int(raw)
    except ValueError:
        logger.warning("hermes.conf: %s='%s' non entier, fallback=%d", key, raw, default)
        return default
    if val <= 0:
        logger.warning("hermes.conf: %s=%d <= 0, fallback=%d", key, val, default)
        return default
    return val

def _get_str_new(key: str, default: str, strip_slash: bool = False) -> str:
    """Helper pour les variables T56/T55 : warning + fallback (Q2)."""
    raw = _CONF.get(key)
    if raw is None or not raw.strip():
        logger.warning("hermes.conf: %s absent/vide, fallback=%r", key, default)
        return default
    val = raw.strip()
    if strip_slash:
        val = val.rstrip("/")
    return val

BUILD_TIMEOUT_S          = _get_int("BUILD_TIMEOUT_S", 2700)
HEALTH_POLL_INTERVAL_S   = 3
OSMIUM_MERGE_TIMEOUT_S   = 10 * 60
OSMIUM_EXTRACT_TIMEOUT_S = 10 * 60
LOG_TAIL_LINES           = 50

# T53 — Limites de construction
MAX_DATASET_REGIONS   = _get_int_new("MAX_DATASET_REGIONS",  4)
MAX_DATASET_AREA_KM2  = _get_int_new("MAX_DATASET_AREA_KM2", 50000)
MAX_DATASET_ZONES     = _get_int_new("MAX_DATASET_ZONES",    100)

# T56 — URLs Geofabrik
GEOFABRIK_BASE_URL    = _get_str_new("GEOFABRIK_BASE_URL",   "https://download.geofabrik.de", strip_slash=True)
GEOFABRIK_CATALOG_URL = _get_str_new("GEOFABRIK_CATALOG_URL","https://download.geofabrik.de/index-v1.json")
# D.5 — Timeout téléchargement PBF/poly depuis Geofabrik (Q4.5a).
# Conservé pour compatibilité : n'est plus utilisé comme timeout global.
GEOFABRIK_DOWNLOAD_TIMEOUT_S = 10 * 60

# T58 — Téléchargements reprenables : détection de blocage et reprise.
# read : aucun octet reçu pendant N s => connexion considérée bloquée.
GEOFABRIK_CONNECT_TIMEOUT_S = _get_int_new("GEOFABRIK_CONNECT_TIMEOUT_S", 15)
GEOFABRIK_READ_TIMEOUT_S    = _get_int_new("GEOFABRIK_READ_TIMEOUT_S", 60)
# Durée maximale d'une tentative ; au-delà on coupe et on reprend à l'offset.
GEOFABRIK_ATTEMPT_TIMEOUT_S = _get_int_new("GEOFABRIK_ATTEMPT_TIMEOUT_S", 1800)
GEOFABRIK_MAX_ATTEMPTS      = _get_int_new("GEOFABRIK_MAX_ATTEMPTS", 6)
GEOFABRIK_RETRY_BASE_S      = _get_int_new("GEOFABRIK_RETRY_BASE_S", 5)
GEOFABRIK_RETRY_MAX_S       = _get_int_new("GEOFABRIK_RETRY_MAX_S", 60)

# T55 — Token admin (utilisé en D.5 pour l'auth X-Admin-Token)
ADMIN_TOKEN           = _get_str_new("ADMIN_TOKEN", "")
