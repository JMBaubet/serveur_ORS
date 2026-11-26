# hermes — Procédure de réinstallation complète (étape D)

> Version 1.0 — 7 novembre 2026
> Objet : reconstruire le serveur `hermes` dans l'état atteint à la fin de l'étape D (D.1 à D.7 + T57-A), à partir d'un état Phase 0-5 validé.
> Référence : `ref_tech.md` v1.8, `plan_action.md` v1.8, `hermes.md` v1.8, `hermes-api-contract.md` v1.8.
> Ce document ne couvre **pas** l'installation de base (Phases 0 à 5) — voir `ref_tech.md` v1.8 et `hermes.md` v1.8 pour ces étapes. Il couvre **uniquement** ce qui a été réalisé pendant l'étape D (T50–T56) et la sécurisation T57-A.

---

## 0. État de départ attendu (fin Phase 5)

Avant de commencer, l'état du serveur doit correspondre à celui décrit dans `ref_tech.md` v1.7 (ou v1.8 §11 « Phases 0–5 ») :

### 0.1 Services actifs

```bash
# hermes-api actif et enabled
systemctl is-enabled hermes-api.service   # → enabled
systemctl is-active hermes-api.service    # → active

# ORS sur PACA actif (typiquement)
systemctl is-active ors@provence-alpes-cote-dazur.service   # → active
curl -s http://127.0.0.1:8002/ors/v2/health                 # → {"status":"ready"}
```

### 0.2 Configuration existante

```bash
sudo cat /etc/hermes/hermes.conf
# Attendu (avant D.1) :
#   IDLE_GRACE_MINUTES=15
#   BUILD_TIMEOUT_S=2700
#   ORS_JAVA_XMX=-Xmx4g
# Permissions 644 root:root
```

### 0.3 Fichiers de référence

```bash
sudo ls -la /opt/hermes-api/app/
# Attendu : config.py, datasets.py, main.py, models.py, poly.py, systemd.py,
#           __init__.py
# Pas de auth.py, geofabrik.py, polygons.py, regions_admin.py
# Pas de templates/, pas de static/
```

### 0.4 Régions et datasets

```bash
sudo cat /srv/hermes/pbf/regions.json
# Attendu (avant D.5a) : 2 régions (paca, italy-nord-ovest) sans geofabrik_id
#                         ni updated_at

sudo ls /srv/hermes/datasets/
# Attendu : provence-alpes-cote-dazur, test-paca-italy-nord-ovest (éventuellement)

sudo ls /srv/hermes/polygons/ 2>&1
# Attendu : No such file or directory (dossier n'existe pas encore)
```

### 0.5 Backups

Avant toute modification, faire un snapshot global des notes et du code :

```bash
TS=$(date +%Y-%m-%d-%H%M)

# Backup notes
cd /home/jmbaubet/notes
tar -czf "notes-v17-snapshot-$TS.tar.gz" \
  ref_tech.md plan_action.md hermes.md hermes-api-contract.md

# Backup code API
sudo tar -czf "/root/hermes-api-backup-$TS.tar.gz" /opt/hermes-api/app/

# Backup configuration
sudo tar -czf "/root/hermes-conf-backup-$TS.tar.gz" /etc/hermes/

# Backup systemd overrides
sudo tar -czf "/root/hermes-systemd-backup-$TS.tar.gz" \
  /etc/systemd/system/hermes-api.service.d/

ls -la "notes-v17-snapshot-$TS.tar.gz"
sudo ls -la /root/hermes-*-backup-$TS.tar.gz
```

**Attendu** : 4 archives créées, permettent un rollback complet en cas de problème.

---

## 1. Étape D.1 — Configuration élargie (T53, T55, T56)

**Objectif** : ajouter 6 variables à `hermes.conf`, étendre `config.py` pour les lire.

### 1.1 Backup des fichiers impactés

```bash
TS=$(date +%Y-%m-%d-%H%M)
sudo cp -a /etc/hermes/hermes.conf /etc/hermes/hermes.conf.bak-D1-$TS
sudo cp -a /opt/hermes-api/app/config.py /opt/hermes-api/app/config.py.bak-D1-$TS
```

### 1.2 Génération du token admin

```bash
openssl rand -hex 32
# → noter la valeur (64 chars hex), la conserver dans un gestionnaire de mots de passe
```

### 1.3 Ajout des 6 variables dans `hermes.conf`

```bash
# Ajout des 5 variables T53+T56
sudo tee -a /etc/hermes/hermes.conf >/dev/null <<'EOF'

# T53 — Limites de construction de datasets (hermes-api)
MAX_DATASET_REGIONS=4
MAX_DATASET_AREA_KM2=50000
MAX_DATASET_ZONES=100

# T56 — URLs Geofabrik (hermes-api)
GEOFABRIK_BASE_URL=https://download.geofabrik.de
GEOFABRIK_CATALOG_URL=https://download.geofabrik.de/index-v1.json
EOF

# Ajout de ADMIN_TOKEN (T55) — remplacer <TOKEN> par la valeur générée en 1.2
sudo tee -a /etc/hermes/hermes.conf >/dev/null <<'EOF'

# T55 — Token admin (endpoints /regions POST/PUT/DELETE + /geofabrik/regions)
ADMIN_TOKEN=<TOKEN>
EOF
```

**Vérification** :

```bash
sudo awk -F= '/^ADMIN_TOKEN=/{v=$2; gsub(/[ \t]/,"",v); printf "len=%d hex_ok=%s\n", length(v), (v ~ /^[0-9a-f]{64}$/ ? "True" : "False")}' /etc/hermes/hermes.conf
# → len=64 hex_ok=True

bash -n /etc/hermes/hermes.conf && echo "bash -n OK"
```

### 1.4 Remplacement de `config.py`

```bash
sudo tee /opt/hermes-api/app/config.py >/dev/null <<'PYEOF'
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
    except FileNotFoundError:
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

BUILD_TIMEOUT_S          = _get_int("BUILD_TIMEOUT_S", 1800)
HEALTH_POLL_INTERVAL_S   = 3
OSMIUM_MERGE_TIMEOUT_S   = 10 * 60
OSMIUM_EXTRACT_TIMEOUT_S = 10 * 60        # D.4
LOG_TAIL_LINES           = 50

# T53 — Limites de construction
MAX_DATASET_REGIONS   = _get_int_new("MAX_DATASET_REGIONS",  4)
MAX_DATASET_AREA_KM2  = _get_int_new("MAX_DATASET_AREA_KM2", 50000)
MAX_DATASET_ZONES     = _get_int_new("MAX_DATASET_ZONES",    100)

# T56 — URLs Geofabrik
GEOFABRIK_BASE_URL    = _get_str_new("GEOFABRIK_BASE_URL",   "https://download.geofabrik.de", strip_slash=True)
GEOFABRIK_CATALOG_URL = _get_str_new("GEOFABRIK_CATALOG_URL","https://download.geofabrik.de/index-v1.json")

# T55 — Token admin (utilisé en D.5 pour l'auth X-Admin-Token)
ADMIN_TOKEN           = _get_str_new("ADMIN_TOKEN", "")

# D.5 — Timeout téléchargement PBF/poly depuis Geofabrik (Q4.5a)
GEOFABRIK_DOWNLOAD_TIMEOUT_S = 10 * 60
PYEOF

sudo chown root:root /opt/hermes-api/app/config.py
sudo chmod 644 /opt/hermes-api/app/config.py
```

### 1.5 Vérifications + daemon-reload + restart

```bash
# Syntaxe
sudo /opt/hermes-api/venv/bin/python -m py_compile /opt/hermes-api/app/config.py
# → aucune sortie = OK

# Import + valeurs
sudo -u hermes-api env PYTHONPATH=/opt/hermes-api /opt/hermes-api/venv/bin/python -c "
from app.config import (BUILD_TIMEOUT_S, MAX_DATASET_REGIONS, MAX_DATASET_AREA_KM2,
                        MAX_DATASET_ZONES, GEOFABRIK_BASE_URL, GEOFABRIK_CATALOG_URL,
                        ADMIN_TOKEN, OSMIUM_EXTRACT_TIMEOUT_S, GEOFABRIK_DOWNLOAD_TIMEOUT_S)
print('BUILD_TIMEOUT_S =', BUILD_TIMEOUT_S)
print('MAX_DATASET_REGIONS =', MAX_DATASET_REGIONS)
print('MAX_DATASET_AREA_KM2 =', MAX_DATASET_AREA_KM2)
print('MAX_DATASET_ZONES =', MAX_DATASET_ZONES)
print('GEOFABRIK_BASE_URL =', GEOFABRIK_BASE_URL)
print('GEOFABRIK_CATALOG_URL =', GEOFABRIK_CATALOG_URL)
print('OSMIUM_EXTRACT_TIMEOUT_S =', OSMIUM_EXTRACT_TIMEOUT_S)
print('GEOFABRIK_DOWNLOAD_TIMEOUT_S =', GEOFABRIK_DOWNLOAD_TIMEOUT_S)
print('ADMIN_TOKEN len =', len(ADMIN_TOKEN))
"

# daemon-reload (EnvironmentFile de ors@.service)
sudo systemctl daemon-reload

# Restart hermes-api
sudo systemctl restart hermes-api.service
sleep 3
sudo systemctl status hermes-api.service --no-pager | head -6
sudo journalctl -u hermes-api.service --since "30 sec ago" --no-pager | grep -iE 'traceback|error|warning.*hermes\.conf' || echo "aucune erreur"

# Non-régression
BASE=http://10.15.58.131:9000/api/v1
for ep in ping datasets instances regions polygons; do
  printf "%-10s : " "$ep"
  curl -s -o /dev/null -w "%{http_code}\n" $BASE/$ep
done
```

**Attendu** : valeurs correctes, `hermes-api` `active`, `200` × 5.

---

## 2. Étape D.2 — Polygones custom (T51, T54)

**Objectif** : créer le module `polygons.py`, les 5 endpoints `/polygons`, le dossier `/srv/hermes/polygons/` et le drop-in systemd `rwpaths.conf`.

### 2.1 Création du dossier polygones + permissions

```bash
# Création du dossier
sudo mkdir -p /srv/hermes/polygons
sudo chgrp hermes-datasets /srv/hermes/polygons
sudo chmod 2770 /srv/hermes/polygons
sudo setfacl -d -m g:hermes-datasets:rwX /srv/hermes/polygons
sudo setfacl -m g:hermes-datasets:rwX /srv/hermes/polygons

# Vérification
sudo ls -la /srv/hermes/polygons
sudo getfacl /srv/hermes/polygons
sudo -u hermes-api test -w /srv/hermes/polygons && echo "writable OK"
```

### 2.2 Drop-in systemd `rwpaths.conf`

```bash
sudo tee /etc/systemd/system/hermes-api.service.d/rwpaths.conf >/dev/null <<'EOF'
# Extension ReadWritePaths pour /srv/hermes/polygons (D.2, T51/T54)
[Service]
ReadWritePaths=/srv/hermes/polygons
EOF

sudo systemctl daemon-reload
sudo systemctl restart hermes-api.service
sleep 3

# Vérification
sudo systemctl show hermes-api.service -p ReadWritePaths
# → doit inclure /srv/hermes/polygons

# Test réel d'écriture
sudo -u hermes-api bash -c '
set -e
T=$(mktemp /srv/hermes/polygons/.rw-probe.XXXXXX)
echo "probe ok"
rm -f "$T"
'
```

### 2.3 Création de `app/polygons.py`

Voir **Annexe A.1** pour le contenu complet (~280 lignes).

```bash
# Backup (aucun fichier existant, création nouvelle)
sudo tee /opt/hermes-api/app/polygons.py >/dev/null <<'PYEOF'
<CONTENU ANNEXE A.1>
PYEOF
sudo chown root:root /opt/hermes-api/app/polygons.py
sudo chmod 644 /opt/hermes-api/app/polygons.py

# Vérification
sudo /opt/hermes-api/venv/bin/python -m py_compile /opt/hermes-api/app/polygons.py
sudo -u hermes-api env PYTHONPATH=/opt/hermes-api /opt/hermes-api/venv/bin/python -c "
from app import polygons
print('import OK')
for n in ('validate_id', 'validate_geometry', 'create_polygon', 'replace_polygon',
          'delete_polygon', 'get_polygon', 'list_polygons', 'rebuild_index',
          'polygon_area_km2'):
    print(f'  has {n}:', hasattr(polygons, n))
"
```

### 2.4 Patch `app/models.py`

Ajouter à la fin du fichier :

```python
class PolygonCreate(BaseModel):
    id: str
    name: str
    description: str | None = None
    color: str | None = None
    geometry: dict


class PolygonReplace(BaseModel):
    name: str
    description: str | None = None
    color: str | None = None
    geometry: dict
```

### 2.5 Patch `app/main.py` — 5 routes `/polygons`

Ajouter à la fin du fichier (avant la fin, mais après les routes existantes) :

```python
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
            description=payload.description, color=payload.color,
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
            description=payload.description, color=payload.color,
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
```

Et modifier l'import :
```python
from . import config, datasets, poly, polygons, systemd
from .models import DatasetCreate, PolygonCreate, PolygonReplace
```

### 2.6 Restart + tests

```bash
sudo /opt/hermes-api/venv/bin/python -m py_compile /opt/hermes-api/app/models.py
sudo /opt/hermes-api/venv/bin/python -m py_compile /opt/hermes-api/app/main.py

sudo systemctl restart hermes-api.service
sleep 3

BASE=http://10.15.58.131:9000/api/v1

# Test create
curl -s -w "\n[%{http_code}]\n" -X POST $BASE/polygons \
  -H 'Content-Type: application/json' \
  -d '{"id":"test-poly","name":"Test","geometry":{"type":"Polygon","coordinates":[[[7.0,43.0],[7.1,43.0],[7.1,43.1],[7.0,43.0]]]}}'
# → 201 avec bbox=[7.0, 43.0, 7.1, 43.1], revision=1

# Test get
curl -s $BASE/polygons/test-poly | python3 -m json.tool

# Test delete
curl -s -o /dev/null -w "[%{http_code}]\n" -X DELETE $BASE/polygons/test-poly
# → 204
```

---

## 3. Étape D.3 — `POST /datasets` avec `zones` (T52)

**Objectif** : retirer `bbox`, ajouter `zones`, XOR strict, 3 limites T53, `resolve_zones`, `bbox_union`, `regions_intersecting_bbox`.

### 3.1 Patch `app/models.py` — remplacer `BoundingBox` et `DatasetCreate`

Remplacer la classe `BoundingBox` (supprimée) et refondre `DatasetCreate` + `Manifest` :

```python
class DatasetCreate(BaseModel):
    name: Optional[str] = Field(
        None, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$",
        description="Identifiant optionnel (sinon généré automatiquement)",
    )
    regions: Optional[list[str]] = None
    zones: Optional[list[str]] = None


class Manifest(BaseModel):
    id: str
    regions: Optional[list[str]] = None
    zones: Optional[list[str]] = None
    created_at: datetime
    status: Literal["preparing", "ready", "failed"]
    size_bytes: int = 0
    ors_version: str = "9.9.0"
    last_log_tail: Optional[str] = None
```

Supprimer l'import `model_validator` et la classe `BoundingBox`.

### 3.2 Patch `app/datasets.py`

Modifications :
- Retirer `BoundingBox` de l'import
- Simplifier `resolve_regions(regions)` (sans `bbox`)
- Supprimer `regions_for_bbox`
- Ajouter `resolve_zones`, `bbox_union`, `regions_intersecting_bbox`
- Modifier `prepare_dataset` (XOR implicite, placeholder D.4 au début)

Voir **Annexe A.2** pour le contenu complet.

### 3.3 Patch `app/main.py` — refonte `create_dataset`

Voir **Annexe A.3** (bloc `create_dataset` avec XOR neutre, 3 limites T53, résolutions).

### 3.4 Vérifications

```bash
sudo /opt/hermes-api/venv/bin/python -m py_compile /opt/hermes-api/app/models.py
sudo /opt/hermes-api/venv/bin/python -m py_compile /opt/hermes-api/app/datasets.py
sudo /opt/hermes-api/venv/bin/python -m py_compile /opt/hermes-api/app/main.py

sudo systemctl restart hermes-api.service
sleep 3

# Non-régression
BASE=http://10.15.58.131:9000/api/v1
for ep in ping datasets instances regions polygons; do
  printf "%-10s : " "$ep"
  curl -s -o /dev/null -w "%{http_code}\n" $BASE/$ep
done

# Test XOR neutre
curl -s -w "\n[%{http_code}]\n" -X POST $BASE/datasets \
  -H 'Content-Type: application/json' -d '{}'
# → 400 avec message "Aucun périmètre fourni..."

# Test zone inexistante
curl -s -w "\n[%{http_code}]\n" -X POST $BASE/datasets \
  -H 'Content-Type: application/json' -d '{"zones":["inexistant"]}'
# → 400 avec message "zone introuvable: inexistant"
```

---

## 4. Étape D.4 — Clipping osmium (T50)

**Objectif** : implémenter `_build_pbf_zones` (extract + merge), 3 niveaux de nettoyage `extracts/`, hook startup.

### 4.1 Patch `app/datasets.py`

Ajouter à la fin du fichier (après `prepare_dataset`) :

```python


def cleanup_orphan_extracts() -> int:
    """Supprime les sous-dossiers extracts/ orphelins (Q3bis, Niveau 3)."""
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


async def _build_pbf_zones(dataset_id: str, zone_objs: list[dict],
                           intersecting_regions: list[str]) -> Path:
    """Construit merged.osm.pbf par clipping osmium des zones (T50)."""
    root = config.DATASETS_DIR / dataset_id
    extracts = root / "extracts"
    merged = root / "merged.osm.pbf"

    if extracts.exists():
        _log_line(dataset_id, "cleanup: extracts/ reliquat supprimé (Niveau 2)")
        shutil.rmtree(extracts, ignore_errors=True)

    extracts.mkdir(parents=True, exist_ok=False)
    zone_ids = [z["id"] for z in zone_objs]

    try:
        _log_line(dataset_id,
                  f"_build_pbf_zones: début "
                  f"({len(zone_objs)} zone(s), {len(intersecting_regions)} région(s))")

        # Étape 1 : génération des .geojson purs (Feature)
        poly_paths: list[Path] = []
        for z in zone_objs:
            try:
                p = extracts / f"poly-{z['id']}.geojson"
                p.write_text(json.dumps({
                    "type": "Feature",
                    "properties": {},
                    "geometry": z["geometry"],
                }))
                poly_paths.append(p)
                _log_line(dataset_id, f"génération poly-{z['id']}.geojson")
            except OSError as e:
                raise RuntimeError(
                    f"génération poly-{z['id']}.geojson échouée: {e}"
                ) from e

        # Étape 2 : un extract par région, tous polygones en une passe
        extract_files: list[Path] = []
        for region in intersecting_regions:
            pbf_src = config.PBF_DIR / f"{region}.osm.pbf"
            if not pbf_src.exists():
                raise FileNotFoundError(f"PBF manquant: {pbf_src}")
            extract_out = extracts / f"extract-{region}.osm.pbf"
            args: list[str] = [
                config.OSMIUM, "extract", "--strategy=complete_ways",
            ]
            for p in poly_paths:
                args += ["--polygon", str(p)]
            args += [str(pbf_src), "-o", str(extract_out)]

            _log_line(dataset_id,
                      f"extract {region} "
                      f"({len(poly_paths)} polygone(s): {','.join(zone_ids)}) - début")
            try:
                await systemd.run(*args, timeout=config.OSMIUM_EXTRACT_TIMEOUT_S)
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
            await systemd.run(*merge_args, timeout=config.OSMIUM_MERGE_TIMEOUT_S)
        except (RuntimeError, TimeoutError) as e:
            raise RuntimeError(f"osmium merge échoué: {e}") from e
        _log_line(dataset_id, "osmium merge terminé")

        return merged
    finally:
        shutil.rmtree(extracts, ignore_errors=True)
        _log_line(dataset_id, "_build_pbf_zones: extracts/ nettoyé (Niveau 1)")
```

### 4.2 Refonte `prepare_dataset` (branchement)

Remplacer le bloc `prepare_dataset` par la version du **Annexe A.4**.

Vérifier : `grep "placeholder D.4" /opt/hermes-api/app/datasets.py` → doit être vide.

### 4.3 Patch `app/main.py` — hook `@app.on_event("startup")`

```python
import logging
...

@app.on_event("startup")
async def _on_startup_cleanup():
    """Nettoyage des extracts/ orphelins au démarrage (Q3bis Niveau 3)."""
    try:
        n = datasets.cleanup_orphan_extracts()
        if n:
            logging.getLogger(__name__).info(
                "cleanup_orphan_extracts: %d dossier(s) orphelin(s) supprimé(s)", n
            )
    except Exception as e:
        logging.getLogger(__name__).warning(
            "cleanup_orphan_extracts: échec (%s)", e
        )
```

### 4.4 Vérifications

```bash
sudo /opt/hermes-api/venv/bin/python -m py_compile /opt/hermes-api/app/datasets.py
sudo /opt/hermes-api/venv/bin/python -m py_compile /opt/hermes-api/app/main.py

sudo systemctl restart hermes-api.service
sleep 3

BASE=http://10.15.58.131:9000/api/v1
for ep in ping datasets instances regions polygons; do
  printf "%-10s : " "$ep"
  curl -s -o /dev/null -w "%{http_code}\n" $BASE/$ep
done
```

**Test bout-en-bout** (à faire après D.6 idéalement) :

```bash
# Créer une zone
curl -s -X POST $BASE/polygons \
  -H 'Content-Type: application/json' \
  -d '{"id":"test-zone","name":"Test","geometry":{"type":"Polygon","coordinates":[[[7.20,43.60],[7.55,43.60],[7.55,43.78],[7.20,43.78],[7.20,43.60]]]}}'

# Lancer le dataset zones
curl -s -X POST $BASE/datasets \
  -H 'Content-Type: application/json' \
  -d '{"name":"test-zones-ds","zones":["test-zone"]}'
# → 202

# Polling
for i in $(seq 1 60); do
  ST=$(curl -s $BASE/datasets/test-zones-ds | python3 -c "import json,sys; print(json.load(sys.stdin).get('status','?'))")
  echo "$i : $ST"
  [ "$ST" = "ready" ] || [ "$ST" = "failed" ] && break
  sleep 5
done

# Cleanup
curl -s -X DELETE $BASE/datasets/test-zones-ds
curl -s -X DELETE $BASE/polygons/test-zone
```

---

## 5. Étape D.5 — Admin régions + Geofabrik + UI web (T55, T56)

C'est l'étape la plus lourde. Découpage en 6 sous-étapes.

### 5.0 Préparation infrastructure

#### 5.0.1 Drop-in `rwpaths-pbf.conf`

```bash
sudo tee /etc/systemd/system/hermes-api.service.d/rwpaths-pbf.conf >/dev/null <<'EOF'
# Extension ReadWritePaths pour /srv/hermes/pbf (D.5, T55 : POST /regions)
[Service]
ReadWritePaths=/srv/hermes/pbf
EOF

sudo systemctl daemon-reload
sudo systemctl restart hermes-api.service
```

#### 5.0.2 ACL `/srv/hermes/pbf`

```bash
sudo setfacl -m g:hermes-datasets:rwX /srv/hermes/pbf
sudo setfacl -d -m g:hermes-datasets:rwX /srv/hermes/pbf

# Vérification
sudo getfacl /srv/hermes/pbf
sudo -u hermes-api test -w /srv/hermes/pbf && echo "writable OK"

# Test probe
sudo -u hermes-api bash -c '
set -e
T=$(mktemp /srv/hermes/pbf/.rw-probe.XXXXXX)
echo "probe ok"
rm -f "$T"
'
```

#### 5.0.3 Installation Jinja2

```bash
sudo /opt/hermes-api/venv/bin/pip install 'jinja2>=3.1,<4'

# Vérification
sudo -u hermes-api env PYTHONPATH=/opt/hermes-api /opt/hermes-api/venv/bin/python -c "
import jinja2
print('jinja2', jinja2.__version__)
"

# Création des dossiers templates et static
sudo mkdir -p /opt/hermes-api/app/templates /opt/hermes-api/app/static
sudo chown -R root:root /opt/hermes-api/app/templates /opt/hermes-api/app/static
sudo chmod 755 /opt/hermes-api/app/templates /opt/hermes-api/app/static
```

### 5.1 Migration `regions.json`

Ajouter `geofabrik_id` et `updated_at` aux entrées existantes.

```bash
TS=$(date +%Y-%m-%d-%H%M)
sudo cp -a /srv/hermes/pbf/regions.json /srv/hermes/pbf/regions.json.bak-D5a-$TS

# Récupérer les mtimes actuels
sudo stat -c '%n %y' /srv/hermes/pbf/provence-alpes-cote-dazur.osm.pbf /srv/hermes/pbf/italy-nord-ovest.osm.pbf

# Écrire le nouveau regions.json (adapter les updated_at aux mtimes réels)
sudo tee /srv/hermes/pbf/regions.json >/dev/null <<'EOF'
{
  "provence-alpes-cote-dazur": {
    "bbox": [4.22, 42.98, 7.72, 45.13],
    "pbf": "provence-alpes-cote-dazur.osm.pbf",
    "poly": "provence-alpes-cote-d-azur.poly",
    "geofabrik_id": "europe/france/provence-alpes-cote-d-azur",
    "updated_at": "<MTIME_PACA_ISO8601>"
  },
  "italy-nord-ovest": {
    "bbox": [5.5347, 43.4393, 11.4334, 47.0601],
    "pbf": "italy-nord-ovest.osm.pbf",
    "poly": "italy-nord-ovest.poly",
    "geofabrik_id": "europe/italy/nord-ovest",
    "updated_at": "<MTIME_ITALY_ISO8601>"
  }
}
EOF

sudo chown root:hermes-datasets /srv/hermes/pbf/regions.json
sudo chmod 640 /srv/hermes/pbf/regions.json

# Vérification
sudo -u hermes-api env PYTHONPATH=/opt/hermes-api /opt/hermes-api/venv/bin/python -c "
import json
data = json.load(open('/srv/hermes/pbf/regions.json'))
for k, v in data.items():
    print(f'{k}: geofabrik_id={v.get(\"geofabrik_id\")} updated_at={v.get(\"updated_at\")}')
"
```

**Note** : `geofabrik_id` pour PACA est `europe/france/provence-alpes-cote-d-azur` (**avec `d-`**, différent de la clé locale sans `d-`).

### 5.2 Module `auth.py`

```bash
sudo tee /opt/hermes-api/app/auth.py >/dev/null <<'PYEOF'
"""Dépendance d'authentification admin (T55)."""
import hmac

from fastapi import Header, HTTPException

from . import config


def require_admin(x_admin_token: str | None = Header(None, alias="X-Admin-Token")) -> None:
    if not config.ADMIN_TOKEN:
        raise HTTPException(500, "ADMIN_TOKEN non configuré côté serveur")
    if not x_admin_token or not hmac.compare_digest(x_admin_token, config.ADMIN_TOKEN):
        raise HTTPException(401, "X-Admin-Token absent ou invalide")
PYEOF

sudo chown root:root /opt/hermes-api/app/auth.py
sudo chmod 644 /opt/hermes-api/app/auth.py
sudo /opt/hermes-api/venv/bin/python -m py_compile /opt/hermes-api/app/auth.py
```

### 5.3 Module `geofabrik.py`

Voir **Annexe A.5** pour le contenu complet (~200 lignes).

```bash
sudo tee /opt/hermes-api/app/geofabrik.py >/dev/null <<'PYEOF'
<CONTENU ANNEXE A.5>
PYEOF
sudo chown root:root /opt/hermes-api/app/geofabrik.py
sudo chmod 644 /opt/hermes-api/app/geofabrik.py
sudo /opt/hermes-api/venv/bin/python -m py_compile /opt/hermes-api/app/geofabrik.py
```

### 5.4 Module `regions_admin.py`

Voir **Annexe A.6** pour le contenu complet (~300 lignes).

```bash
sudo tee /opt/hermes-api/app/regions_admin.py >/dev/null <<'PYEOF'
<CONTENU ANNEXE A.6>
PYEOF
sudo chown root:root /opt/hermes-api/app/regions_admin.py
sudo chmod 644 /opt/hermes-api/app/regions_admin.py
sudo /opt/hermes-api/venv/bin/python -m py_compile /opt/hermes-api/app/regions_admin.py
```

### 5.5 Patch `app/models.py` — `RegionCreate`

```python
class RegionCreate(BaseModel):
    id: str
    geofabrik_id: str
```

### 5.6 Patch `app/main.py` — routes admin + Jinja2 + UI

**Modifications** :

1. Imports :
```python
import logging
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import config, datasets, geofabrik, poly, polygons, systemd
from .auth import require_admin
from .models import DatasetCreate, PolygonCreate, PolygonReplace, RegionCreate
```

2. Montage Jinja2/StaticFiles (après `app = FastAPI(...)`) :
```python
APP_DIR = Path(__file__).parent
templates = Jinja2Templates(directory=str(APP_DIR / "templates"))
app.mount("/admin/static", StaticFiles(directory=str(APP_DIR / "static")), name="admin_static")
```

3. Routes UI (après `/ping` ou à la fin) :
```python
@app.get("/admin/", response_class=HTMLResponse)
async def admin_home(request: Request):
    return templates.TemplateResponse(request, "index.html")


@app.get("/admin/regions", response_class=HTMLResponse)
async def admin_regions_page(request: Request):
    return templates.TemplateResponse(request, "regions.html")


@app.get("/admin/geofabrik", response_class=HTMLResponse)
async def admin_geofabrik_page(request: Request):
    return templates.TemplateResponse(request, "geofabrik.html")
```

4. Routes API admin :
```python
@app.get("/api/v1/geofabrik/regions")
async def get_geofabrik_regions(
    refresh: bool = False,
    _: None = Depends(require_admin),
):
    catalog = await geofabrik.get_catalog(refresh=refresh)
    index_file = config.PBF_DIR / "regions.json"
    try:
        regions_index = json.loads(index_file.read_text()) if index_file.exists() else {}
    except (json.JSONDecodeError, PermissionError):
        regions_index = {}
    enriched = await geofabrik.enrich_catalog(catalog, regions_index)
    return geofabrik.public_view(enriched)


@app.post("/api/v1/regions", status_code=201)
async def admin_create_region(
    payload: RegionCreate,
    _: None = Depends(require_admin),
):
    from . import regions_admin
    try:
        return await regions_admin.add_region(payload.id, payload.geofabrik_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except FileExistsError as e:
        raise HTTPException(409, str(e))
    except PermissionError as e:
        raise HTTPException(507, str(e))


@app.put("/api/v1/regions/{region_id}")
async def admin_update_region(
    region_id: str,
    _: None = Depends(require_admin),
):
    from . import regions_admin
    try:
        return await regions_admin.update_region(region_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except FileNotFoundError as e:
        raise HTTPException(404, str(e))
    except PermissionError as e:
        raise HTTPException(507, str(e))


@app.delete("/api/v1/regions/{region_id}", status_code=204)
async def admin_delete_region(
    region_id: str,
    _: None = Depends(require_admin),
):
    from . import regions_admin
    try:
        regions_admin.delete_region(region_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except FileNotFoundError as e:
        raise HTTPException(404, str(e))
    return None
```

5. Modifications `list_regions` et `get_dataset` / `list_datasets` (ajout `stale` et `geofabrik_id`/`updated_at`).

Voir **Annexe A.7** pour les blocs complets.

### 5.7 Templates HTML

Voir **Annexe B** pour les 4 templates complets (`base.html`, `index.html`, `regions.html`, `geofabrik.html`).

```bash
# Créer chaque template
sudo tee /opt/hermes-api/app/templates/base.html >/dev/null <<'HTMLEOF'
<CONTENU ANNEXE B.1>
HTMLEOF

sudo tee /opt/hermes-api/app/templates/index.html >/dev/null <<'HTMLEOF'
<CONTENU ANNEXE B.2>
HTMLEOF

sudo tee /opt/hermes-api/app/templates/regions.html >/dev/null <<'HTMLEOF'
<CONTENU ANNEXE B.3>
HTMLEOF

sudo tee /opt/hermes-api/app/templates/geofabrik.html >/dev/null <<'HTMLEOF'
<CONTENU ANNEXE B.4>
HTMLEOF

sudo chown root:root /opt/hermes-api/app/templates/*.html
sudo chmod 644 /opt/hermes-api/app/templates/*.html
```

### 5.8 Vérifications finales D.5

```bash
sudo /opt/hermes-api/venv/bin/python -m py_compile /opt/hermes-api/app/models.py
sudo /opt/hermes-api/venv/bin/python -m py_compile /opt/hermes-api/app/main.py

sudo systemctl restart hermes-api.service
sleep 3

# Routes
sudo -u hermes-api env PYTHONPATH=/opt/hermes-api /opt/hermes-api/venv/bin/python -c "
from app.main import app
paths = sorted({r.path for r in app.routes if getattr(r, 'path', '').startswith(('/api/v1', '/admin'))})
for p in paths: print(p)
"

# Non-régression
BASE=http://10.15.58.131:9000/api/v1
for ep in ping datasets instances regions polygons; do
  printf "%-10s : " "$ep"
  curl -s -o /dev/null -w "%{http_code}\n" $BASE/$ep
done

# Test auth admin (sans token → 401)
curl -s -w "\n[%{http_code}]\n" $BASE/geofabrik/regions
# → 401

# Test auth admin (bon token → 200)
TOKEN=$(sudo awk -F= '/^ADMIN_TOKEN=/{print $2}' /etc/hermes/hermes.conf)
curl -s -o /tmp/gf.json -w "HTTP: %{http_code}\n" -H "X-Admin-Token: $TOKEN" "$BASE/geofabrik/regions"
python3 -c "import json; d=json.load(open('/tmp/gf.json')); print('fetched_at:', d['fetched_at']); print('régions:', len(d['regions']))"
rm -f /tmp/gf.json

# Test UI
curl -s -o /dev/null -w "/admin/ : %{http_code}\n" http://10.15.58.131:9000/admin/
curl -s -o /dev/null -w "/admin/regions : %{http_code}\n" http://10.15.58.131:9000/admin/regions
curl -s -o /dev/null -w "/admin/geofabrik : %{http_code}\n" http://10.15.58.131:9000/admin/geofabrik
```

---

## 6. Étape D.6 — Tests bout-en-bout

Cette étape valide le comportement fonctionnel. Voir les détails dans le rapport D.6. Résumé des tests à refaire :

```bash
BASE=http://10.15.58.131:9000/api/v1

# 1. Rebuild PACA (après avoir supprimé le dataset existant)
curl -s -o /dev/null -w "DELETE dataset: [%{http_code}]\n" -X DELETE $BASE/datasets/provence-alpes-cote-dazur
curl -s -w "POST: [%{http_code}]\n" -X POST $BASE/datasets \
  -H 'Content-Type: application/json' \
  -d '{"name":"provence-alpes-cote-dazur","regions":["provence-alpes-cote-dazur"]}'

# Polling (attendre ~9-12 min)
for i in $(seq 1 150); do
  ST=$(curl -s $BASE/datasets/provence-alpes-cote-dazur | python3 -c "import json,sys; print(json.load(sys.stdin).get('status','?'))")
  [ "$ST" = "ready" ] || [ "$ST" = "failed" ] && { echo "$i : $ST"; break; }
  sleep 5
done

# 2. Test dataset zones
curl -s -X POST $BASE/polygons -H 'Content-Type: application/json' \
  -d '{"id":"nice-monaco-zone","name":"Nice-Monaco","geometry":{"type":"Polygon","coordinates":[[[7.20,43.60],[7.55,43.60],[7.55,43.78],[7.20,43.78],[7.20,43.60]]]}}'

curl -s -X POST $BASE/datasets -H 'Content-Type: application/json' \
  -d '{"name":"test-zones-nice-monaco","zones":["nice-monaco-zone"]}'

for i in $(seq 1 60); do
  ST=$(curl -s $BASE/datasets/test-zones-nice-monaco | python3 -c "import json,sys; print(json.load(sys.stdin).get('status','?'))")
  [ "$ST" = "ready" ] || [ "$ST" = "failed" ] && { echo "$i : $ST"; break; }
  sleep 5
done

# 3. Test routage
curl -s -X POST http://127.0.0.1:8002/ors/v2/directions/driving-car/geojson \
  -H 'Content-Type: application/json' \
  -d '{"coordinates":[[7.2645,43.6949],[7.4283,43.7409]],"elevation":true}' \
  -o /tmp/route.json -w "HTTP: %{http_code}\n"
python3 -c "
import json
d = json.load(open('/tmp/route.json'))
if 'features' in d:
    p = d['features'][0]['properties']['summary']
    print(f\"OK {p['distance']/1000:.1f} km / {p['duration']/60:.0f} min\")
"
rm -f /tmp/route.json

# 4. Cleanup
curl -s -X DELETE $BASE/datasets/test-zones-nice-monaco
curl -s -X DELETE $BASE/polygons/nice-monaco-zone
```

---

## 7. Étape D.7 — Mise à jour documentaire v1.8

Mettre à jour les 4 documents dans `/home/jmbaubet/notes/`. Voir le contenu complet dans les documents v1.8 (eux-mêmes sont les versions de référence).

```bash
TS=$(date +%Y-%m-%d-%H%M)
cd /home/jmbaubet/notes

# Backups
tar -czf "notes-v17-snapshot-$TS.tar.gz" \
  ref_tech.md plan_action.md hermes.md hermes-api-contract.md

# Remplacer chaque fichier par sa version v1.8
# (voir les contenus complets dans la session D.7)
```

**Vérification finale** :

```bash
cd /home/jmbaubet/notes
grep -l "Version 1.8" *.md
wc -l ref_tech.md hermes-api-contract.md hermes.md plan_action.md

# Snapshot final
tar -czf "notes-v18-snapshot-FINAL-$TS.tar.gz" \
  ref_tech.md plan_action.md hermes.md hermes-api-contract.md
```

---

## 8. T57-A — Sécurisation `hermes.conf`

**Objectif** : protéger le token admin en passant `hermes.conf` à `640 root:hermes-api`.

```bash
# Vérification accès avant
sudo -u hermes-api test -r /etc/hermes/hermes.conf && echo "OK"

# Bascule
sudo chown root:hermes-api /etc/hermes/hermes.conf
sudo chmod 640 /etc/hermes/hermes.conf

# Vérification
sudo ls -la /etc/hermes/hermes.conf
# → -rw-r----- root hermes-api

# Test accès
sudo -u hermes-api test -r /etc/hermes/hermes.conf && echo "hermes-api OK"
sudo -u ors test -r /etc/hermes/hermes.conf && echo "ors peut lire (BLOQUANT)" || echo "ors ne peut pas lire (attendu)"
```

**Vérifier que systemd lit bien le fichier en root via EnvironmentFile** :

```bash
sudo systemctl restart ors@provence-alpes-cote-dazur.service
sleep 5

# Variables du process ORS
PID=$(pgrep -f 'ors.jar' | head -1)
sudo cat /proc/$PID/environ | tr '\0' '\n' | grep -E 'IDLE_GRACE|BUILD_TIMEOUT|ORS_JAVA_XMX'

# Attendu :
#   IDLE_GRACE_MINUTES=15
#   BUILD_TIMEOUT_S=2700
#   ORS_JAVA_XMX=-Xmx4g

# Test cmdline
sudo cat /proc/$PID/cmdline | tr '\0' ' ' | grep -oE '\-Xmx[0-9]+[gGmM]'
# → -Xmx4g
```

---

## 9. État final validé

### 9.1 Services

```bash
systemctl is-active hermes-api.service                       # → active
systemctl is-active ors@provence-alpes-cote-dazur.service    # → active
curl -s http://127.0.0.1:8002/ors/v2/health                  # → {"status":"ready"}
curl -s http://10.15.58.131:9000/api/v1/ping                 # → {"status":"ok"}
```

### 9.2 État des fichiers

```bash
# Configuration
sudo ls -la /etc/hermes/hermes.conf
# → -rw-r----- root hermes-api

# Code
sudo ls /opt/hermes-api/app/
# → auth.py, config.py, datasets.py, geofabrik.py, main.py,
#   models.py, poly.py, polygons.py, regions_admin.py, systemd.py, __init__.py,
#   templates/, static/

sudo ls /opt/hermes-api/app/templates/
# → base.html, geofabrik.html, index.html, regions.html

# Drop-ins systemd
sudo ls /etc/systemd/system/hermes-api.service.d/
# → override.conf, rwpaths.conf, rwpaths-pbf.conf

# Régions et datasets
sudo -u hermes-api env PYTHONPATH=/opt/hermes-api /opt/hermes-api/venv/bin/python -c "
import json
print('régions:', list(json.load(open('/srv/hermes/pbf/regions.json')).keys()))
"

sudo ls /srv/hermes/datasets/
sudo ls /srv/hermes/polygons/
sudo bash -c 'ls /srv/hermes/pbf/ | grep -vE "\.bak|geofabrik_catalog"'
```

### 9.3 Non-régression API

```bash
BASE=http://10.15.58.131:9000/api/v1
for ep in ping datasets instances regions polygons; do
  printf "%-10s : " "$ep"
  curl -s -o /dev/null -w "%{http_code}\n" $BASE/$ep
done
# → 200 × 5

# Auth admin
curl -s -o /dev/null -w "sans token: %{http_code}\n" $BASE/geofabrik/regions
# → 401
TOKEN=$(sudo awk -F= '/^ADMIN_TOKEN=/{print $2}' /etc/hermes/hermes.conf)
curl -s -o /dev/null -w "avec token: %{http_code}\n" -H "X-Admin-Token: $TOKEN" $BASE/geofabrik/regions
# → 200
```

---

## 10. Pièges connus et points d'attention

### 10.1 `geofabrik_id` PACA = avec `d-`

`provence-alpes-cote-d-azur` (avec `d-`) côté Geofabrik vs `provence-alpes-cote-dazur` (sans) côté local. Ne jamais dériver le nom par convention.

### 10.2 `hermes.conf` en `640 root:hermes-api` (T57-A)

`jmbaubet` ne peut plus lire directement. Utiliser `sudo cat /etc/hermes/hermes.conf` ou `sudo awk` pour extraire des valeurs.

### 10.3 `regions.json` en `hermes-api:hermes-datasets 640`

Forcé dans `_write_regions_json` par `os.chmod(tmp, 0o640)`. Ne pas revenir à `root:root`.

### 10.4 Lock asyncio `_OP_LOCK`

Protège `add_region` et `update_region` contre les races (double-clic). Ne jamais le retirer.

### 10.5 Normalisation lowercase `validate_region_id`

`"Monaco"` → `"monaco"`. Comportement attendu, pas un bug.

### 10.6 `state` à 4 valeurs

`absent` (rouge) / `current` (vert) / `stale` (vert-jaune) / `old` (orange). Priorité `stale > old > current`.

### 10.7 HEAD lazy `size`/`last_update`

Le catalogue Geofabrik `index-v1.json` ne contient pas ces champs. Le serveur les obtient par HEAD sur l'URL PBF, uniquement pour les `already_added`.

### 10.8 Bbox grossier `regions_intersecting_bbox`

Une zone peut intersecter plusieurs régions en bbox pure même sans contact géométrique. Extraction conservatrice.

### 10.9 UI admin : token en `localStorage`

Risque XSS théorique accepté (réseau ZeroTier privé, poste personnel).

### 10.10 URL admin : `http://` obligatoire

Chrome/Brave/Edge forcent HTTPS par défaut depuis 2023. Utiliser Safari ou effacer la politique HSTS (`chrome://net-internals/#hsts`).

---

## Annexe A — Fichiers Python complets

### A.1 `app/polygons.py`

Voir le contenu complet dans le **message de la session D.2** (sous-lot 2a). ~280 lignes. Contient :
- Constantes de validation (`_ID_RE`, `_RESERVED_IDS`, `_COLOR_RE`, `MAX_VERTICES`, `NAME_MAX_LEN`, `DESC_MAX_LEN`, `PRECISION`, `INDEX_FILE`)
- Utilitaires (`_utcnow_iso`, `_round_coord`, `_polygon_path`, `_index_path`)
- Validation (`validate_id`, `validate_metadata`, `validate_geometry`, `compute_bbox`)
- I/O (`_atomic_write`, `_create_exclusive`, `_read_index`, `_write_index`, `_index_entry`, `rebuild_index`)
- CRUD (`list_polygons`, `get_polygon`, `create_polygon`, `replace_polygon`, `delete_polygon`)
- Aire (`polygon_area_km2`)

### A.2 `app/datasets.py` (modifications D.3)

Voir le contenu complet dans le **message de la session D.3** (sous-lot 3-Groupé.4). Contient :
- `resolve_regions(regions)` simplifié
- `resolve_zones(zones)` nouveau
- `bbox_union(zone_objs)` nouveau
- `regions_intersecting_bbox(bbox)` nouveau
- `prepare_dataset(dataset_id, regions, zones)` refondu

### A.3 `app/main.py` — `create_dataset` (D.3)

Bloc complet dans la **session D.3, sous-lot 3-Groupé.5**. Contient le XOR neutre (5 messages), les 3 limites T53 (fail fast MAX_ZONES), `resolve_*`, manifest avec `zones`, slug `zones`.

### A.4 `app/datasets.py` — `prepare_dataset` refondu (D.4)

Bloc complet dans la **session D.4, sous-lot 4c.1**. Contient `stop_all_ors()` en premier, `_build_pbf_zones` appelé en mode zones, suite commune (ors-config, graphs, elevation_cache, logs, systemctl start, _wait_ready).

### A.5 `app/geofabrik.py`

Contenu complet dans la **session D.5, sous-lot 5c.2**. ~200 lignes. Contient :
- Constantes (`_CATALOG_PATH`, `_CATALOG_TTL_S`, `_STALE_AGE_DAYS`, `_HEAD_TIMEOUT_S`, `_FETCH_TIMEOUT_S`)
- Cache (`_is_cache_fresh`, `_read_cache`, `_write_cache`)
- Transform (`_build_index`, `_resolve_path`, `_transform`)
- Fetch (`_fetch_from_geofabrik`, `get_catalog`)
- HEAD (`_head_pbf`, `_extract_meta`, `_extract_meta_range`, `_parse_last_modified`)
- Enrich (`enrich_catalog`, `public_view`)

### A.6 `app/regions_admin.py`

Contenu complet dans la **session D.5, sous-lot 5e.1**. ~300 lignes. Contient :
- Constantes (`MAX_REGION_SIZE_BYTES`, `REGIONS_JSON`, `_ID_RE`, `_RESERVED_IDS`, `_OP_LOCK`)
- Utilitaires (`_utcnow_iso`, `_read_regions_json`, `_write_regions_json` avec `os.chmod(tmp, 0o640)`)
- Whitelist (`_check_whitelist`)
- Disk check (`_check_disk_space`)
- Download (`_download`, `_validate_pbf`)
- URL construction (`_construct_poly_url`)
- Bbox (`_build_bbox_from_geometry`)
- Validation (`validate_region_id` avec lowercase)
- CRUD (`add_region`, `_scan_affected_datasets`, `_is_dataset_stale`, `update_region`, `delete_region`)

### A.7 `app/main.py` — blocs admin (D.5)

Routes admin (`/geofabrik/regions`, POST/PUT/DELETE `/regions`), Jinja2/StaticFiles, hook `cleanup_orphan_extracts`, `list_regions` enrichi, `get_dataset`/`list_datasets` avec `stale`.

Voir **session D.5, sous-lot 5f/5g**.

---

## Annexe B — Templates HTML complets

### B.1 `templates/base.html`

Contenu complet dans la **session D.5, sous-lot 5h.2.1**. Layout commun avec :
- CSS inline (reset + composants : header, nav, section, input, button, table, details, etc.)
- Sections `#token-section` et `#main-section` (bascule via JS)
- Script d'auth `localStorage.hermes_admin_token`
- API globale `window.hermesAdmin` (getToken, authHeaders, showMain, etc.)
- Blocs Jinja2 : `{% block title %}`, `{% block head %}`, `{% block content %}`, `{% block scripts %}`

### B.2 `templates/index.html`

Contenu complet dans la **session D.5, sous-lot 5h.2.2**. ~15 lignes. Page d'accueil avec liens vers `/admin/regions` et `/admin/geofabrik`.

### B.3 `templates/regions.html`

Contenu complet dans la **session D.5, sous-lot 5h.3.2**. ~120 lignes. Tableau des régions avec :
- Colonnes : ID local, Geofabrik ID, Mis à jour, Contour (✅/❌), Bbox, Actions
- Boutons « Mettre à jour » et « Supprimer » (avec confirm natif)
- Fetch `/api/v1/regions` pour lister
- Fetch `PUT /api/v1/regions/{id}` et `DELETE /api/v1/regions/{id}` pour agir

### B.4 `templates/geofabrik.html`

Contenu complet dans la **session D.5, sous-lot 5h.4.2**. ~330 lignes. Comprend :
- Leaflet 1.9.4 (CDN unpkg)
- Arbre `<details>` imbriqués (continent → pays → région)
- Filtre par nom ou ID
- Compteur, Tout ouvrir/fermer, Rafraîchir
- Carte au survol (`L.geoJSON`)
- Couleurs selon `state` (CSS classes)
- Formulaire inline « Ajouter » avec `btn.disabled` (anti double-clic)
- Mapping `geofabrik_id → id_local` (via `GET /api/v1/regions`)

**Note** : la version complète corrigée (C1–C4) est dans **session D.5, sous-lot 5h.6-C4.1**.

---

## Annexe C — Drop-ins systemd

### C.1 `rwpaths.conf` (D.2)

```ini
# /etc/systemd/system/hermes-api.service.d/rwpaths.conf
[Service]
ReadWritePaths=/srv/hermes/polygons
```

### C.2 `rwpaths-pbf.conf` (D.5)

```ini
# /etc/systemd/system/hermes-api.service.d/rwpaths-pbf.conf
[Service]
ReadWritePaths=/srv/hermes/pbf
```

### C.3 `override.conf` (T21, existant)

```ini
[Service]
ExecStart=
ExecStart=/opt/hermes-api/venv/bin/uvicorn app.main:app --host 10.15.58.131 --port 9000
RuntimeDirectory=hermes-api
```

Après toute modification : `sudo systemctl daemon-reload && sudo systemctl restart hermes-api.service`.

---

## Annexe D — Configuration finale (v1.8)

### D.1 `hermes.conf` (mode 640 root:hermes-api)

```ini
# Configuration unifiée hermes (T35)
# Lue par : hermes-idle-check.sh (source), config.py (parseur), ors@.service (EnvironmentFile)

# Veille automatique (script idle)
IDLE_GRACE_MINUTES=15

# Build de dataset (contrôleur)
BUILD_TIMEOUT_S=2700

# Mémoire Java d'ORS (toute la ligne Xmx, passée à java)
ORS_JAVA_XMX=-Xmx4g

# T53 — Limites de construction de datasets (hermes-api)
MAX_DATASET_REGIONS=4
MAX_DATASET_AREA_KM2=50000
MAX_DATASET_ZONES=100

# T56 — URLs Geofabrik (hermes-api)
GEOFABRIK_BASE_URL=https://download.geofabrik.de
GEOFABRIK_CATALOG_URL=https://download.geofabrik.de/index-v1.json

# T55 — Token admin (endpoints /regions POST/PUT/DELETE + /geofabrik/regions)
ADMIN_TOKEN=<64 chars hex>
```

### D.2 `regions.json` (mode 640 hermes-api:hermes-datasets)

```json
{
  "provence-alpes-cote-dazur": {
    "bbox": [4.22, 42.98, 7.72, 45.13],
    "pbf": "provence-alpes-cote-dazur.osm.pbf",
    "poly": "provence-alpes-cote-d-azur.poly",
    "geofabrik_id": "europe/france/provence-alpes-cote-d-azur",
    "updated_at": "<ISO 8601 UTC>"
  },
  "italy-nord-ovest": {
    "bbox": [5.5347, 43.4393, 11.4334, 47.0601],
    "pbf": "italy-nord-ovest.osm.pbf",
    "poly": "italy-nord-ovest.poly",
    "geofabrik_id": "europe/italy/nord-ovest",
    "updated_at": "<ISO 8601 UTC>"
  },
  "monaco": {
    "bbox": [7.408583, 43.48382, 7.595671, 43.75293],
    "pbf": "monaco.osm.pbf",
    "poly": "monaco.poly",
    "geofabrik_id": "europe/monaco",
    "updated_at": "<ISO 8601 UTC>"
  }
}
```

### D.3 `/srv/hermes/polygons/`

```
/srv/hermes/polygons/
├── ma-zone-nice.geojson    (un fichier .geojson par polygone)
└── index.json              (cache, {} si vide)
```

### D.4 Dépendances venv

```
fastapi           0.162.0
httpx             0.28.1
jinja2            3.1.6     (ajouté D.5)
MarkupSafe        3.0.4     (dépendance jinja2)
pydantic          2.14.2
uvicorn           0.54.0
```

Vérification : `sudo /opt/hermes-api/venv/bin/pip list | grep -iE 'fastapi|httpx|jinja|markupsafe|pydantic|uvicorn'`

---

## Annexe E — Commandes de rollback

### E.1 Rollback complet (retour Phase 0-5)

```bash
# Notes
cd /home/jmbaubet/notes
tar -xzf notes-v17-snapshot-2026-11-07-1042.tar.gz

# Code API
sudo tar -xzf /root/hermes-api-backup-2026-11-07-XXXX.tar.gz -C /

# Config
sudo tar -xzf /root/hermes-conf-backup-2026-11-07-XXXX.tar.gz -C /

# Drop-ins
sudo rm /etc/systemd/system/hermes-api.service.d/rwpaths.conf
sudo rm /etc/systemd/system/hermes-api.service.d/rwpaths-pbf.conf
sudo systemctl daemon-reload

# Restart
sudo systemctl restart hermes-api.service
sudo systemctl restart ors@provence-alpes-cote-dazur.service
```

### E.2 Rollback ciblé d'un fichier

```bash
# Ex : revenir à config.py v1.7 (3 variables)
sudo cp /opt/hermes-api/app/config.py.bak-D1-YYYY-MM-DD-HHMM /opt/hermes-api/app/config.py
sudo /opt/hermes-api/venv/bin/python -m py_compile /opt/hermes-api/app/config.py
sudo systemctl restart hermes-api.service
```

### E.3 Rollback `hermes.conf` (T57-A)

```bash
sudo chown root:root /etc/hermes/hermes.conf
sudo chmod 644 /etc/hermes/hermes.conf
sudo systemctl restart hermes-api.service
```

---

## Annexe F — Checklist de validation finale

- [ ] `hermes-api.service` : `active`, `enabled`
- [ ] `ors@provence-alpes-cote-dazur.service` : `active`
- [ ] `curl /api/v1/ping` → `{"status":"ok"}`
- [ ] `curl /ors/v2/health` → `{"status":"ready"}`
- [ ] `curl /api/v1/datasets` → 200 avec manifest complet (`stale` présent)
- [ ] `curl /api/v1/regions` → 200 avec `geofabrik_id` + `updated_at`
- [ ] `curl /api/v1/polygons` → 200 (liste vide ou remplie)
- [ ] `curl /api/v1/geofabrik/regions` (sans token) → 401
- [ ] `curl /api/v1/geofabrik/regions` (avec token) → 200 avec enveloppe `{fetched_at, regions}`
- [ ] `curl /admin/` → 200 HTML
- [ ] `curl /admin/regions` → 200 HTML
- [ ] `curl /admin/geofabrik` → 200 HTML
- [ ] Navigateur `http://10.15.58.131:9000/admin/` → formulaire token
- [ ] Navigateur : coller token, page « Bienvenue » + menu
- [ ] `/admin/regions` : tableau 3 lignes (monaco, italy-nord-ovest, paca)
- [ ] `/admin/geofabrik` : arbre dépliable, carte Leaflet au survol
- [ ] `POST /datasets` mode regions → 202, poll ready
- [ ] `POST /datasets` mode zones → 202, poll ready
- [ ] Routage ORS fonctionne sur les 2 datasets
- [ ] `DELETE /regions/{id}` → 204, propagation stale
- [ ] `hermes.conf` : `-rw-r----- root hermes-api`
- [ ] `regions.json` : `-rw-r----- hermes-api hermes-datasets`
- [ ] Aucun résidu `/srv/hermes/pbf/.tmp-*`
- [ ] Aucun `build.lock` orphelin
- [ ] Backups v1.7 conservés
- [ ] Snapshot v1.8 créé

---

*Document généré le 7 novembre 2026 — Réinstallation from scratch validée à partir de la session de mise en œuvre (D.1 à D.7 + T57-A).*