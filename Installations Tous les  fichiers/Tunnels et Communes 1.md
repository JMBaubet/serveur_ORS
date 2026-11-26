# Réinstallation complète du serveur hermes — Phase 8

> Document de référence pour reconstruire **à l'identique** l'installation effectuée lors de la conversation sur la Phase 8 (détection des Communes, des Tunnels, orchestration Aux).
>
> Ce document couvre **uniquement la Phase 8**. Il suppose que les Phases 0 à 7 ont été installées conformément à `ref_tech.md` v1.10 (socle Ubuntu, ORS, contrôleur FastAPI, ZeroTier, veille, tests, admin UI, clipping osmium, etc.).
>
> **Version 1.0 — 2026-11-16.**

---

## 1. Vue d'ensemble de la Phase 8

Phase 8 ajoute au serveur `hermes` la capacité de détecter les **communes** et les **tunnels** traversés par une trace GPX, via deux nouveaux services intégrés dans `hermes-api`.

| Composant | Rôle | Technologie |
|---|---|---|
| Service **Communes** | Intersection trace × polygones administratifs OSM | `shapely` + `STRtree` |
| Service **Tunnels** | Map-matching trace → réseau OSM + croisement ways tunnel | `map_matching_2` (AppImage) |
| Orchestration **Aux** | Génération des artefacts auxiliaires par dataset | scripts + endpoints |
| 4 routes HTTP | M1 + admin | FastAPI |
| 3 artefacts par dataset | `communes.geojson`, `tunnels-logiques.json`, `mm/` | disque |

**Principe directeur** : aucun nouveau service systemd, aucun nouveau port. Tout est intégré dans `hermes-api.service`.

---

## 2. Prérequis (avant Phase 8)

Avant d'appliquer ce document, vérifier que les points suivants sont en place :

```bash
# Service actif
sudo systemctl status hermes-api.service --no-pager | head -5
# attendu : active (running)

# Datasets présents
ls -la /srv/hermes/datasets/
# attendu : au moins 1 dataset avec merged.osm.pbf

# PBF régionaux
ls -la /srv/hermes/pbf/*.osm.pbf | head -3
# attendu : au moins 1 PBF régional

# Config unifiée
sudo cat /etc/hermes/hermes.conf | head -5
# attendu : permissions 640 root:hermes-api

# Python + venv
/opt/hermes-api/venv/bin/python --version
# attendu : Python 3.12.x
```

Si l'un de ces points échoue, **revenir à `ref_tech.md` v1.10 pour installer Phase 0-7 avant de continuer**.

---

## 3. Installation système

### 3.1 Dépendances Python

Ajout de `shapely` (géométries communes) et `pytest` (tests unitaires).

```bash
# Rendre /opt/hermes-api group-writable (nécessaire pour pip install et pytest)
sudo chown -R root:hermes-api /opt/hermes-api
sudo chmod -R g+w /opt/hermes-api

# Installer shapely (wheels Python 3.12 / Ubuntu 24.04 disponibles)
sudo -H /opt/hermes-api/venv/bin/pip install "shapely>=2.0"

# Installer pytest
sudo -u hermes-api /opt/hermes-api/venv/bin/pip install pytest

# Vérifier
/opt/hermes-api/venv/bin/python -c "import shapely, numpy; print(shapely.__version__, numpy.__version__)"
# attendu : 2.2.0 2.5.4
```

**Note** : `numpy` est tiré automatiquement par `shapely`. Aucune autre dépendance Python requise.

### 3.2 Dépendance système : `map_matching_2`

AppImage portable, aucune dépendance C++ à installer.

```bash
# Créer le dossier
sudo mkdir -p /opt/map-matching-2

# Télécharger la version 1.2.1 (release GitHub addy90/map-matching-2)
sudo curl -L -o /opt/map-matching-2/map_matching_2.AppImage \
    "https://github.com/addy90/map-matching-2/releases/download/v1.2.1/map_matching_2-1.2.1-x86_64.AppImage"

# Rendre exécutable
sudo chmod +x /opt/map-matching-2/map_matching_2.AppImage

# Vérifier (l'AppImage se lance sans FUSE sur Ubuntu 24.04)
sudo -u hermes-api /opt/map-matching-2/map_matching_2.AppImage --version
# attendu : Version: 1.2.1

# En cas d'échec FUSE (rare) :
# sudo apt install libfuse2
```

**Taille** : 8 Mo. **Aucune compilation** requise.

---

## 4. Fichiers Python à créer

Les fichiers suivants ont été créés dans cette conversation. **Leur contenu complet est disponible dans les messages de la conversation** (référencés ci-dessous). Ils ne sont pas reproduits ici intégralement par souci de longueur, mais les points clés et dépendances sont documentés.

### 4.1 `/opt/hermes-api/app/timeutils.py`

- **But** : factorisation de `utcnow_iso()` (format `YYYY-MM-DDTHH:MM:SSZ`)
- **Longueur** : ~10 lignes
- **Dépendances** : aucune (stdlib `datetime`, `timezone`)
- **Contenu complet** : voir message « Phase C — livraison complète » de la conversation

### 4.2 `/opt/hermes-api/app/communes.py`

- **But** : service Communes (chargement `communes.geojson`, `STRtree`, `passage_communes`, gestion mémoire un seul dataset)
- **Longueur** : ~400 lignes
- **Dépendances** : `shapely`, `numpy`, `pydantic`, `timeutils`
- **Contenu complet** : voir message « Phase C — livraison complète » (version corrigée après fixes A4, A5, skip admin_level, handler logger)
- **Points critiques intégrés** :
  - `COUNTRY_ADMIN_LEVELS = {..., "MC": "8"}` (A4 : Monaco = 8, pas 4)
  - `_warned_countries: set[str] = set()` (A5 : dédup warning pays manquant)
  - `_load_relations()` skip `if not props.get("admin_level")`
  - `handler StreamHandler()` explicite sur `logger`
  - `active_dataset()` exposé

### 4.3 `/opt/hermes-api/app/tunnels.py`

- **But** : service Tunnels (`TunnelIndex`, `_run_map_matching`, `detect`, gestion mémoire)
- **Longueur** : ~300 lignes
- **Dépendances** : `pydantic`, `shapely`, `communes.haversine_km`, `timeutils`
- **Contenu complet** : voir message « Phase D — livraison » de la conversation
- **Points critiques intégrés** :
  - `TunnelIndex.by_way` avec clés str (edge IDs sans préfixe `w`, A2)
  - `MM_BINARY = "/opt/map-matching-2/map_matching_2.AppImage"`
  - `MM_MATCH_TIMEOUT_S = 120`
  - `--candidates` + `is_result=true` pour positions précises (A13)
  - `active_dataset()` exposée (fix bug Phase E)
  - `handler StreamHandler()` explicite sur `logger`

### 4.4 `/opt/hermes-api/app/aux.py`

- **But** : orchestration Aux (`get_status`, `prepare`, `_run_prepare_aux`, locks)
- **Longueur** : ~250 lignes
- **Dépendances** : `pydantic`, `communes`, `tunnels`, `timeutils`
- **Contenu complet** : voir message « Phase E — livraison » de la conversation
- **Points critiques intégrés** :
  - `DATASETS_ROOT = Path("/srv/hermes/datasets")` exposé pour tests
  - `AUX_LOCK = STATE_DIR / "aux-prepare.lock"` (distinct de `build.lock`)
  - `AUX_STARTED_AT`, `AUX_LAST_ERROR`
  - `AUX_PREPARE_TIMEOUT_S = 1800`
  - `handler StreamHandler()` explicite sur `logger`

### 4.5 Vérification après création

```bash
# Vérifier que les 4 modules s'importent correctement
cd /opt/hermes-api
sudo -u hermes-api /opt/hermes-api/venv/bin/python -c "
from app import communes, tunnels, aux, timeutils
print('communes OK:', hasattr(communes, 'passage_communes'))
print('tunnels OK:', hasattr(tunnels, 'detect'))
print('aux OK:', hasattr(aux, 'prepare'))
print('timeutils OK:', hasattr(timeutils, 'utcnow_iso'))
"
# attendu : 4 lignes "OK: True"

# Vérifier DATASETS_ROOT
sudo -u hermes-api /opt/hermes-api/venv/bin/python -c "from app import aux; print(aux.DATASETS_ROOT)"
# attendu : /srv/hermes/datasets

# Vérifier MC level
sudo -u hermes-api /opt/hermes-api/venv/bin/python -c "from app import communes; print(communes.COUNTRY_ADMIN_LEVELS['MC'])"
# attendu : 8
```

---

## 5. Fichiers de scripts à créer

### 5.1 `/opt/hermes-api/scripts/group_tunnels.py`

- **But** : groupement des ways connectés en tunnels logiques (union-find sur OPL)
- **Longueur** : ~70 lignes
- **Contenu complet** : voir message « Phase D — livraison »
- **Input** : `.opl` (généré par `osmium tags-filter -f opl`)
- **Output** : JSON `[{groupId, name, wayIds}]` (wayIds sans préfixe `w`, A2)

### 5.2 `/opt/hermes-api/scripts/hermes-prepare-aux.sh`

```bash
sudo -u hermes-api tee /opt/hermes-api/scripts/hermes-prepare-aux.sh > /dev/null <<'SHEOF'
#!/usr/bin/env bash
# /opt/hermes-api/scripts/hermes-prepare-aux.sh
# Usage : hermes-prepare-aux.sh <dataset_id> [--force] [--skip-mm]
set -euo pipefail

DATASET_ID="${1:-}"
if [[ -z "$DATASET_ID" ]]; then
    echo "Usage: $0 <dataset_id> [--force] [--skip-mm]" >&2
    exit 2
fi
shift || true

FORCE=0
SKIP_MM=0
while [[ $# -gt 0 ]]; do
    case "$1" in
        --force)   FORCE=1; shift ;;
        --skip-mm) SKIP_MM=1; shift ;;
        *) echo "Option inconnue: $1" >&2; exit 2 ;;
    esac
done

DATASET="/srv/hermes/datasets/$DATASET_ID"
[[ -d "$DATASET" ]] || { echo "[aux] dataset '$DATASET_ID' inexistant" >&2; exit 1; }

PBF="$DATASET/merged.osm.pbf"
[[ -f "$PBF" ]] || { echo "[aux] PBF source manquant: $PBF" >&2; exit 1; }

MM_BINARY="/opt/map-matching-2/map_matching_2.AppImage"
GROUP_SCRIPT="/opt/hermes-api/scripts/group_tunnels.py"

log() { echo "[aux] $*"; }

COMMUNES="$DATASET/communes.geojson"
if [[ $FORCE -eq 1 ]] || [[ ! -f "$COMMUNES" ]]; then
    log "extraction communes (tags-filter)..."
    osmium tags-filter "$PBF" r/boundary=administrative \
        -o "$DATASET/_admin.osm.pbf" --overwrite
    log "export communes (geojson, geometry-types=polygon)..."
    osmium export "$DATASET/_admin.osm.pbf" -f geojson \
        --geometry-types=polygon,multipolygon \
        -o "$COMMUNES.tmp" --overwrite
    mv "$COMMUNES.tmp" "$COMMUNES"
    chmod 640 "$COMMUNES"
    rm -f "$DATASET/_admin.osm.pbf"
    log "communes.geojson ($(stat -c%s "$COMMUNES") octets)"
else
    log "communes.geojson déjà présent (skip)"
fi

TUNNELS="$DATASET/tunnels-logiques.json"
if [[ $FORCE -eq 1 ]] || [[ ! -f "$TUNNELS" ]]; then
    log "extraction tunnels (tags-filter, opl)..."
    osmium tags-filter "$PBF" w/tunnel=yes,highway -f opl \
        -o "$DATASET/_tunnels.opl" --overwrite
    log "groupement ways connectés..."
    python3 "$GROUP_SCRIPT" "$DATASET/_tunnels.opl" "$TUNNELS.tmp"
    mv "$TUNNELS.tmp" "$TUNNELS"
    chmod 640 "$TUNNELS"
    rm -f "$DATASET/_tunnels.opl"
    log "tunnels-logiques.json ($(stat -c%s "$TUNNELS") octets)"
else
    log "tunnels-logiques.json déjà présent (skip)"
fi

if [[ $SKIP_MM -eq 0 ]]; then
    MM_DIR="$DATASET/mm"
    if [[ $FORCE -eq 1 ]] || [[ ! -d "$MM_DIR" ]] || [[ -z "$(ls -A "$MM_DIR" 2>/dev/null)" ]]; then
        [[ -x "$MM_BINARY" ]] || { echo "[aux] map_matching_2 absent: $MM_BINARY" >&2; exit 1; }
        log "préparation réseau map-matching (peut prendre 5-15 min)..."
        mkdir -p "$MM_DIR"
        "$MM_BINARY" --prepare \
            --file "$PBF" --output "$MM_DIR" \
            --simplify osm-aware --verbose
        chmod 750 "$MM_DIR"
        find "$MM_DIR" -type f -exec chmod 640 {} \;
        log "mm/ prêt ($(du -sh "$MM_DIR" | cut -f1))"
    else
        log "mm/ déjà présent (skip)"
    fi
else
    log "mm/ ignoré (--skip-mm)"
fi

log "préparation aux terminée pour dataset=$DATASET_ID"
SHEOF

# Rendre exécutable
sudo chmod 755 /opt/hermes-api/scripts/hermes-prepare-aux.sh
sudo chown root:hermes-api /opt/hermes-api/scripts/hermes-prepare-aux.sh
```

---

## 6. Tests unitaires à créer

### 6.1 `/opt/hermes-api/tests/test_communes.py`

- **But** : 13 tests (haversine, filtre, fusion, non-fusion, mapping pays, adminLevel forcé, ambiguous, dégénérés)
- **Contenu complet** : voir message « Phase C — tests corrigés » de la conversation
- **Points critiques** :
  - `_rel("Monaco", "8", "MC", ...)` (pas "4")
  - `test_haversine_known` avec assertion `13.0 < d < 13.6`
  - `test_fusion_gap_10m` avec `minSegmentKm=0.02`
  - `test_pas_de_fusion_si_intermediaire_garde` inclus

### 6.2 `/opt/hermes-api/tests/test_tunnels.py`

- **But** : 9 tests (`TunnelIndex` lookup, tolérance préfixe `w`, detect mocké, filtre `minLengthM`, altimétrie)
- **Contenu complet** : voir message « Phase D — tests » de la conversation
- **Points critiques** :
  - `idx.by_way.get("w100") is None` (pas `idx.by_way["w100"]`)

### 6.3 `/opt/hermes-api/tests/test_aux.py`

- **But** : 13 tests (`_file_status`, `_utc_iso_from_mtime`, Pydantic, `get_status`, `prepare` refus, prepare ok)
- **Contenu complet** : voir message « Phase E — tests » de la conversation
- **Points critiques** :
  - Utilise `monkeypatch.setattr(aux, "DATASETS_ROOT", tmp_path / "datasets")`
  - Nécessite `DATASETS_ROOT` exposé dans `aux.py`

### 6.4 Configurer pytest

```bash
# Nécessaire pour Pytest 9.x (ajoute /opt/hermes-api à sys.path)
sudo -u hermes-api tee /opt/hermes-api/pytest.ini > /dev/null <<'EOF'
[pytest]
pythonpath = .
testpaths = tests
EOF
```

### 6.5 Lancer les tests

```bash
cd /opt/hermes-api
sudo -u hermes-api /opt/hermes-api/venv/bin/pytest -v
# attendu : 35 passed
```

---

## 7. Configuration (`hermes.conf` + `config.py`)

### 7.1 `/etc/hermes/hermes.conf`

Ajouter la variable `AUX_MM_PREPARE_TIMEOUT_S` :

```bash
# Vérifier que la variable n'existe pas déjà
sudo grep AUX_MM_PREPARE_TIMEOUT_S /etc/hermes/hermes.conf || echo "(absent, à ajouter)"

# Ajouter la variable
sudo -u root bash -c 'echo "AUX_MM_PREPARE_TIMEOUT_S = 1800" >> /etc/hermes/hermes.conf'

# Vérifier
sudo grep AUX_MM_PREPARE_TIMEOUT_S /etc/hermes/hermes.conf
# attendu : AUX_MM_PREPARE_TIMEOUT_S = 1800
```

### 7.2 `/opt/hermes-api/app/config.py`

Ajouter le fallback (ligne à insérer dans la section config existante) :

```python
AUX_MM_PREPARE_TIMEOUT_S = _get_int_new("AUX_MM_PREPARE_TIMEOUT_S", 1800)
```

**Note** : `_get_int_new` existe déjà (créé en D.1). Aucune autre modification de `config.py`.

### 7.3 Vérifier

```bash
cd /opt/hermes-api
sudo -u hermes-api /opt/hermes-api/venv/bin/python -c "from app import config; print(config.AUX_MM_PREPARE_TIMEOUT_S)"
# attendu : 1800
```

---

## 8. Intégration dans `main.py`

### 8.1 Imports

Ajouter en haut du fichier (regrouper avec les autres `from .` déjà présents) :

```python
from . import aux, communes, tunnels
from .aux import AuxPrepareRequest, AuxPrepareResponse, AuxStatusResponse
from .communes import (
    CommunesDetectRequest,
    CommunesDetectResponse,
    get_commune_index,
    passage_communes,
)
from .timeutils import utcnow_iso
from .tunnels import (
    TunnelsDetectRequest,
    TunnelsDetectResponse,
    get_tunnel_index,
)
from .tunnels import detect as tunnels_detect_algo
```

### 8.2 Route `POST /communes/detect`

À placer après `stop_instance` :

```python
@app.post(
    "/api/v1/communes/detect",
    response_model=CommunesDetectResponse,
    response_model_by_alias=True,
)
async def communes_detect(req: CommunesDetectRequest):
    """Détecte les communes traversées par une trace GPX."""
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
```

### 8.3 Route `POST /tunnels/detect`

```python
@app.post(
    "/api/v1/tunnels/detect",
    response_model=TunnelsDetectResponse,
    response_model_by_alias=True,
)
async def tunnels_detect(req: TunnelsDetectRequest):
    """Détecte les tunnels traversés via map_matching_2 + OSM."""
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
```

### 8.4 Routes Aux

```python
@app.get(
    "/api/v1/datasets/{dataset_id}/aux",
    response_model=AuxStatusResponse,
    response_model_by_alias=True,
)
async def aux_status(dataset_id: str):
    """Statut des artefacts auxiliaires (communes, tunnels, mm/)."""
    if not (config.DATASETS_DIR / dataset_id).exists():
        raise HTTPException(404, f"dataset '{dataset_id}' inexistant")
    return aux.get_status(dataset_id)


@app.post(
    "/api/v1/datasets/{dataset_id}/aux/prepare",
    response_model=AuxPrepareResponse,
    response_model_by_alias=True,
    dependencies=[Depends(require_admin)],
)
async def aux_prepare(dataset_id: str, req: AuxPrepareRequest):
    """Lance la génération des artefacts auxiliaires (admin)."""
    try:
        return await aux.prepare(dataset_id, req)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc))
    except RuntimeError as exc:
        raise HTTPException(409, str(exc))
```

### 8.5 Modifier `stop_instance()`

Localiser le handler `POST /api/v1/instances/{dataset_id}/stop` et ajouter deux lignes après `await systemd.stop(dataset_id)` :

```python
@app.post("/api/v1/instances/{dataset_id}/stop")
async def stop_instance(dataset_id: str):
    d = config.DATASETS_DIR / dataset_id
    if not d.exists():
        raise HTTPException(404, "dataset introuvable")
    await systemd.stop(dataset_id)
    communes.unload_dataset()   # AJOUT
    tunnels.unload_dataset()    # AJOUT
    return {"id": dataset_id, "status": "stopped"}
```

### 8.6 Vérifier l'import

**Crucial avant restart** (évite le crash-loop systemd) :

```bash
cd /opt/hermes-api
sudo -u hermes-api /opt/hermes-api/venv/bin/python -c "from app import main; print('main.py OK')"
# attendu : main.py OK
```

Si une erreur apparaît, **ne pas redémarrer**. Corriger d'abord.

---

## 9. Intégration dans `hermes-idle-check.sh`

Le script `/opt/hermes-api/scripts/hermes-idle-check.sh` doit surveiller **4 signaux** (au lieu de 3), avec `aux-prepare-lock` en plus de `build-lock`.

### 9.1 Diff à appliquer

```diff
 # Variables (après la ligne BUILD_LOCK="$STATE_DIR/build.lock")
+AUX_LOCK="$STATE_DIR/aux-prepare.lock"
 DRY_RUN=0
 IGNORE_SSH=0
 IGNORE_CONN=0
+IGNORE_AUX=0

 # Dans la boucle d'arguments
     case $arg in
         --dry-run) DRY_RUN=1 ;;
         --ignore-ssh) IGNORE_SSH=1 ;;
         --ignore-conn) IGNORE_CONN=1 ;;
+        --ignore-aux) IGNORE_AUX=1 ;;
     esac

 # Signal 1a (build-lock) — inchangé
 if [ -f "$BUILD_LOCK" ]; then
     ACTIVITY=1
     CAUSE="build-lock"
 fi

+# Signal 1b (aux-prepare-lock) — AJOUT
+if [ "$IGNORE_AUX" -eq 0 ] && [ -f "$AUX_LOCK" ]; then
+    ACTIVITY=1
+    [ -z "$CAUSE" ] && CAUSE="aux-prepare-lock"
+fi

 # Signal 2 (ssh) — inchangé
 ...
```

### 9.2 Vérifier

```bash
# Syntaxe shell
bash -n /opt/hermes-api/scripts/hermes-idle-check.sh
# (aucune sortie = OK)

# Dry-run normal
sudo /opt/hermes-api/scripts/hermes-idle-check.sh --dry-run
# attendu : "[DRY-RUN] Activité détectée (cause: ssh)" ou "Inactif depuis ..."

# Dry-run avec faux lock aux
sudo touch /run/hermes-api/aux-prepare.lock
sudo /opt/hermes-api/scripts/hermes-idle-check.sh --dry-run
# attendu : "[DRY-RUN] Activité détectée (cause: aux-prepare-lock)"

# Dry-run avec --ignore-aux (doit ignorer le lock)
sudo /opt/hermes-api/scripts/hermes-idle-check.sh --dry-run --ignore-aux
# attendu : "Inactif depuis ..." (aux ignoré)

# Nettoyer
sudo rm -f /run/hermes-api/aux-prepare.lock
```

---

## 10. Déploiement

### 10.1 Restart du service

```bash
sudo systemctl restart hermes-api.service
sleep 2

# Vérifier que le service remonte
sudo systemctl status hermes-api.service --no-pager -n 15
# attendu : active (running), pas de traceback
```

### 10.2 Smoke tests

```bash
# 1. Ping
curl -s http://10.15.58.131:9000/api/v1/ping
# attendu : {"status":"ok"}

# 2. Route communes existe (404 dataset inconnu, pas 404 route)
curl -s -w "\n%{http_code}\n" -X POST http://10.15.58.131:9000/api/v1/communes/detect \
  -H "Content-Type: application/json" \
  -d '{"traceId":"t","datasetId":"nonexistent","points":[[7,43],[7.1,43.1]]}'
# attendu : 404 + "communes.geojson absent pour dataset 'nonexistent'"

# 3. Route tunnels existe
curl -s -w "\n%{http_code}\n" -X POST http://10.15.58.131:9000/api/v1/tunnels/detect \
  -H "Content-Type: application/json" \
  -d '{"traceId":"t","datasetId":"nonexistent","points":[[7,43],[7.1,43.1]]}'
# attendu : 404 + "tunnels-logiques.json absent pour dataset 'nonexistent'"

# 4. Route aux status existe
curl -s -w "\n%{http_code}\n" http://10.15.58.131:9000/api/v1/datasets/nonexistent/aux
# attendu : 404 + "dataset 'nonexistent' inexistant"
```

Si les 4 tests passent, le contrôleur est correctement déployé.

---

## 11. Génération des artefacts auxiliaires pour les datasets existants

Pour chaque dataset déjà présent (ex. `provence-alpes-cote-dazur`), générer les artefacts.

### 11.1 Option CLI (recommandée pour un premier setup)

```bash
# Communes + tunnels + mm (peut prendre 5-15 min pour un gros dataset)
sudo -u hermes-api /opt/hermes-api/scripts/hermes-prepare-aux.sh provence-alpes-cote-dazur

# Ou skip mm (rapide, juste communes + tunnels groupés)
sudo -u hermes-api /opt/hermes-api/scripts/hermes-prepare-aux.sh provence-alpes-cote-dazur --skip-mm

# Ou forcer (régénérer tout)
sudo -u hermes-api /opt/hermes-api/scripts/hermes-prepare-aux.sh provence-alpes-cote-dazur --force
```

### 11.2 Option API admin

```bash
TOKEN=$(sudo awk -F= '/^ADMIN_TOKEN=/{print $2}' /etc/hermes/hermes.conf)

curl -s -X POST -H "X-Admin-Token: $TOKEN" \
    -H "Content-Type: application/json" \
    -d '{"force":false,"skipMm":false}' \
    http://10.15.58.131:9000/api/v1/datasets/provence-alpes-cote-dazur/aux/prepare | jq
# attendu : {"datasetId": "...", "status": "preparing", "startedAt": "..."}

# Polling
for i in {1..60}; do
    resp=$(curl -s http://10.15.58.131:9000/api/v1/datasets/provence-alpes-cote-dazur/aux)
    state=$(echo "$resp" | jq -r .preparing)
    echo "[$i] preparing=$state"
    [[ "$state" == "false" ]] && break
    sleep 10
done
```

### 11.3 Vérification

```bash
curl -s http://10.15.58.131:9000/api/v1/datasets/provence-alpes-cote-dazur/aux | jq
```

Attendu :
```json
{
  "datasetId": "provence-alpes-cote-dazur",
  "communes": {"name": "communes.geojson", "exists": true, "sizeBytes": ~27000000, "modifiedAt": "..."},
  "tunnels": {"name": "tunnels-logiques.json", "exists": true, "sizeBytes": ~500000, "modifiedAt": "..."},
  "mm": {"name": "mm/", "exists": true, "sizeBytes": ~50000000, "modifiedAt": "..."},
  "preparing": false,
  "startedAt": "...",
  "lastError": null,
  "loadedInMemory": false,
  "activeDataset": null
}
```

### 11.4 Vérifier les logs `[aux]`

```bash
sudo journalctl -u hermes-api.service --since "5 min ago" --no-pager | grep "\[aux\]" | tail -20
```

Attendu : pipeline visible (extraction communes, groupement tunnels, préparation mm, etc.).

---

## 12. Validation bout-en-bout

### 12.1 Test communes sur PACA

```bash
curl -s -X POST http://10.15.58.131:9000/api/v1/communes/detect \
  -H "Content-Type: application/json" \
  -d '{
    "traceId":"t-nice-monaco",
    "datasetId":"provence-alpes-cote-dazur",
    "points":[[7.24,43.70],[7.30,43.72],[7.40,43.73]]
  }' | jq
```

Attendu :
- `200` avec `passages` non vide (Nice → Villefranche → Èze → La Turbie → Cap-d'Ail)
- Premier appel : ~2 s (chargement 27 Mo + STRtree)
- Appels suivants : ~17 ms

### 12.2 Test tunnels sur Monaco (si dataset Monaco préparé)

```bash
curl -s -X POST http://10.15.58.131:9000/api/v1/tunnels/detect \
  -H "Content-Type: application/json" \
  -d '{
    "traceId":"t-monaco",
    "datasetId":"test-monaco-ds",
    "points":[[7.4201,43.7382],[7.4215,43.7390],[7.4230,43.7399]]
  }' | jq
```

Attendu :
- `200` avec `tunnels: []` (vrai négatif Monaco — voir limitation A15)
- Si test sur tunnel isolé (Tende, Fréjus) : `tunnels: [{groupId, name, startKm, endKm, lengthM, ...}]`

### 12.3 Vérifier `unload_dataset()` sur stop

```bash
# Démarrer une instance pour charger les index
curl -s -X POST http://10.15.58.131:9000/api/v1/instances/provence-alpes-cote-dazur/start
sleep 2

# Vérifier que l'index est chargé
curl -s http://10.15.58.131:9000/api/v1/datasets/provence-alpes-cote-dazur/aux | jq '.loadedInMemory'
# attendu : false (pas encore d'appel communes)

# Appel communes (charge l'index)
curl -s -X POST http://10.15.58.131:9000/api/v1/communes/detect \
  -H "Content-Type: application/json" \
  -d '{"traceId":"t","datasetId":"provence-alpes-cote-dazur","points":[[7.24,43.70],[7.30,43.72]]}' > /dev/null

curl -s http://10.15.58.131:9000/api/v1/datasets/provence-alpes-cote-dazur/aux | jq '.loadedInMemory'
# attendu : true

# Stop (déclenche unload)
curl -s -X POST http://10.15.58.131:9000/api/v1/instances/provence-alpes-cote-dazur/stop

curl -s http://10.15.58.131:9000/api/v1/datasets/provence-alpes-cote-dazur/aux | jq '.loadedInMemory'
# attendu : false
```

---

## 13. Bugs corrigés pendant l'implémentation (à vérifier après install)

Les corrections suivantes ont été appliquées après des bugs découverts en runtime. **Vérifier qu'elles sont bien présentes** dans vos fichiers.

| Bug | Symptôme | Vérification | Fix |
|---|---|---|---|
| **A4** Monaco `admin_level` | `communes/detect` Monaco → 404 ou `passages: []` | `python -c "from app import communes; print(communes.COUNTRY_ADMIN_LEVELS['MC'])"` → doit être `8` | `"MC": "8"` dans `COUNTRY_ADMIN_LEVELS` |
| **A11** `--geometry-types` | `communes.geojson` PACA = 45 Mo / 48 351 features | `grep geometry-types /opt/hermes-api/scripts/hermes-prepare-aux.sh` → doit matcher | option présente dans `osmium export` |
| **A5** dédup warning | `journalctl` spam 900 warnings à chaque chargement | `grep _warned_countries /opt/hermes-api/app/communes.py` → doit matcher | `_warned_countries: set[str] = set()` |
| Skip features sans `admin_level` | 42k features parasites | `grep 'if not props.get' /opt/hermes-api/app/communes.py` → doit matcher | condition ajoutée dans `_load_relations` |
| Handler logger | `[aux]` absent des logs malgré `setLevel(INFO)` | `grep StreamHandler /opt/hermes-api/app/communes.py` → doit matcher | `StreamHandler` explicite |
| `tunnels.active_dataset()` | `GET /aux` → 500 AttributeError | `grep 'def active_dataset' /opt/hermes-api/app/tunnels.py` → doit matcher | fonction ajoutée |
| `chmod -R 640 mm/` | `mm.modifiedAt=null` dans `GET /aux` | `grep 'chmod 750' /opt/hermes-api/scripts/hermes-prepare-aux.sh` → doit matcher | `chmod 750` (dossier) + `find -type f -exec chmod 640` |
| `DATASETS_ROOT` exposé | Tests `test_aux.py` échouent (tmp_path) | `grep 'DATASETS_ROOT = ' /opt/hermes-api/app/aux.py` → doit matcher | constante module ajoutée |
| A2 edge IDs sans `w` | `tunnels/detect` retourne toujours `[]` | `grep 'lstrip("w")' /opt/hermes-api/app/tunnels.py` → doit matcher | tolérance `w` à la lecture |
| A12 `--simplify osm-aware` | Edge IDs ne correspondent plus aux ways OSM | `grep 'simplify osm-aware' /opt/hermes-api/scripts/hermes-prepare-aux.sh` → doit matcher | option présente dans `--prepare` |
| Pytest 9.x `sys.path` | `pytest` échoue `ModuleNotFoundError: No module named 'app'` | `cat /opt/hermes-api/pytest.ini` → doit contenir `pythonpath = .` | fichier `pytest.ini` créé |
| `chmod -R 640 mm/` dossier | `mm.sizeBytes=null` dans `GET /aux` | `ls -la /srv/hermes/datasets/<id>/mm/` → doit être `drwxr-x---` (750), pas `drw-r-----` (640) | script corrigé |
| Permissions `/opt/hermes-api/` | `pip install` échoue `Permission denied` | `ls -ld /opt/hermes-api/` → doit être `drwxrwxr-x ... root hermes-api` | `chown root:hermes-api` + `chmod g+w` |

---

## 14. Diagnostic / dépannage

### 14.1 Commandes de diagnostic rapide

```bash
# État du service
sudo systemctl status hermes-api.service --no-pager | head -10

# Logs récents
sudo journalctl -u hermes-api.service -n 50 --no-pager

# Logs [aux] uniquement
sudo journalctl -u hermes-api.service --since "1 hour ago" --no-pager | grep "\[aux\]"

# Fichiers d'état
ls -la /run/hermes-api/

# Artefacts aux par dataset
ls -la /srv/hermes/datasets/*/communes.geojson 2>/dev/null
ls -la /srv/hermes/datasets/*/tunnels-logiques.json 2>/dev/null
ls -la /srv/hermes/datasets/*/mm/ 2>/dev/null

# Statut aux via API
curl -s http://10.15.58.131:9000/api/v1/datasets/provence-alpes-cote-dazur/aux | jq

# Test map_matching_2
sudo -u hermes-api /opt/map-matching-2/map_matching_2.AppImage --version

# Test imports Python
cd /opt/hermes-api
sudo -u hermes-api /opt/hermes-api/venv/bin/python -c "from app import communes, tunnels, aux; print('OK')"
```

### 14.2 Erreurs fréquentes

#### `ModuleNotFoundError: No module named 'app'` (pytest)

**Cause** : Pytest 9.x n'ajoute plus `rootdir` à `sys.path`.

**Fix** : Créer `/opt/hermes-api/pytest.ini` avec `pythonpath = .` (voir §6.4).

#### `Permission denied: '/opt/hermes-api/venv/lib/python3.12/site-packages/...'`

**Cause** : `/opt/hermes-api/` est `root:root 755`, `hermes-api` ne peut pas écrire.

**Fix** :
```bash
sudo chown -R root:hermes-api /opt/hermes-api
sudo chmod -R g+w /opt/hermes-api
```

#### `FileExistsError` sur `osmium` output

**Cause** : Un fichier temporaire existe déjà (crashed run).

**Fix** : Ajouter `--overwrite` à `osmium` (déjà fait dans le script) ou nettoyer `/tmp`.

#### `mm.modifiedAt=null` dans `GET /aux`

**Cause** : `mm/` est en `chmod 640` (dossier non-traversable).

**Fix** :
```bash
sudo chmod 750 /srv/hermes/datasets/<id>/mm
sudo find /srv/hermes/datasets/<id>/mm -type f -exec chmod 640 {} \;
```

#### `GET /aux` → 500 `AttributeError: module 'app.tunnels' has no attribute 'active_dataset'`

**Cause** : `tunnels.active_dataset()` manquante (bug Phase E).

**Fix** : Ajouter la fonction dans `/opt/hermes-api/app/tunnels.py` :
```python
def active_dataset() -> Optional[str]:
    return _active_dataset
```

#### Logs `[aux]` absents malgré `setLevel(INFO)`

**Cause** : Root logger d'uvicorn à `WARNING` filtre les INFO. `logger.setLevel(INFO)` seul ne suffit pas.

**Fix** : Ajouter un `StreamHandler` explicite sur chaque logger `hermes.<module>` (déjà présent dans `communes.py`, `tunnels.py`, `aux.py`).

#### `communes.geojson` PACA = 45 Mo / 48 351 features

**Cause** : `osmium export` sans `--geometry-types` exporte aussi les member ways (routes, rivières).

**Fix** : Le script `hermes-prepare-aux.sh` inclut déjà `--geometry-types=polygon,multipolygon`. Vérifier.

---

## 15. Checklist de réinstallation complète

Pour une installation **from scratch** complète :

### A. Base hermes (Phases 0-7, `ref_tech.md` v1.10)

- [ ] Ubuntu 24.04.5 installé
- [ ] Compte `jmbaubet`, `ors`, `hermes-api` créés
- [ ] Groupes `hermes-datasets`, `systemd-journal` créés
- [ ] Java 17, Python 3.12, osmium-tool 1.16 installés
- [ ] ORS 9.9.0 installé (`/srv/hermes/ors.jar`)
- [ ] `/etc/hermes/hermes.conf` créé (640 root:hermes-api)
- [ ] `ors@.service` configuré (EnvironmentFile, SuccessExitStatus=143, etc.)
- [ ] `hermes-api.service` configuré (ProtectSystem=strict, ReadWritePaths, etc.)
- [ ] ZeroTier installé, Network ID configuré, IP 10.15.58.131
- [ ] Timer `hermes-idle.timer` configuré, script `hermes-idle-check.sh` créé
- [ ] Drop-in WoL `hermes-resume.conf` en place
- [ ] `/srv/hermes/{datasets,logs,pbf,polygons}` créés (permissions setgid + ACL)
- [ ] PBF régionaux téléchargés (`/srv/hermes/pbf/*.osm.pbf`)
- [ ] `regions.json` créé
- [ ] Admin UI accessible sur `/admin/`
- [ ] Au moins un dataset construit (`POST /datasets` → `merged.osm.pbf`)

### B. Phase 8 (ce document)

- [ ] `/opt/hermes-api/` chown + chmod (root:hermes-api + g+w)
- [ ] `shapely` installé dans venv
- [ ] `pytest` installé dans venv
- [ ] `map_matching_2` AppImage téléchargé + chmod +x
- [ ] `app/timeutils.py` créé
- [ ] `app/communes.py` créé (avec `MC: "8"`, `_warned_countries`, skip admin_level, handler)
- [ ] `app/tunnels.py` créé (avec `active_dataset`, handler)
- [ ] `app/aux.py` créé (avec `DATASETS_ROOT`, handler)
- [ ] `scripts/group_tunnels.py` créé
- [ ] `scripts/hermes-prepare-aux.sh` créé + chmod 755 + chown root:hermes-api
- [ ] `tests/test_communes.py` créé (13 tests)
- [ ] `tests/test_tunnels.py` créé (9 tests)
- [ ] `tests/test_aux.py` créé (13 tests)
- [ ] `pytest.ini` créé (`pythonpath = .`)
- [ ] `AUX_MM_PREPARE_TIMEOUT_S = 1800` dans `hermes.conf`
- [ ] `AUX_MM_PREPARE_TIMEOUT_S` fallback dans `config.py`
- [ ] `main.py` : imports ajoutés
- [ ] `main.py` : route `POST /communes/detect`
- [ ] `main.py` : route `POST /tunnels/detect`
- [ ] `main.py` : routes `GET /aux` et `POST /aux/prepare`
- [ ] `main.py` : `stop_instance()` avec `unload_dataset()` ×2
- [ ] `hermes-idle-check.sh` : signal `aux-prepare-lock` + flag `--ignore-aux`
- [ ] `pytest -v` : 35 passed
- [ ] `systemctl restart hermes-api.service` : active (running)
- [ ] Smoke tests (ping, 404 attendus sur routes)

### C. Données à régénérer

- [ ] Artefacts aux générés pour chaque dataset :
  ```bash
  sudo -u hermes-api /opt/hermes-api/scripts/hermes-prepare-aux.sh <dataset_id>
  ```
- [ ] `GET /datasets/<id>/aux` → 200, `communes.exists=true`, `tunnels.exists=true`, `mm.exists=true`
- [ ] `POST /communes/detect` → 200 (premier appel ~2 s, suivants ~17 ms)
- [ ] `POST /tunnels/detect` → 200 (peut être `tunnels: []` sur Monaco, cf. A15)
- [ ] `journalctl -u hermes-api.service | grep "\[aux\]"` → pipeline visible

### D. Validation finale

- [ ] `curl /api/v1/ping` → `{"status":"ok"}`
- [ ] `curl /api/v1/datasets` → liste non vide
- [ ] `curl /api/v1/datasets/<id>/aux` → 200 JSON conforme
- [ ] Test communes sur trace PACA → 200 avec passages
- [ ] Test tunnels sur tunnel isolé (quand disponible) → 200 avec tunnels
- [ ] Test WoL (serveur en veille → réveil → ping OK)
- [ ] Test veille pendant `aux/prepare` (dry-run `hermes-idle-check.sh` avec `aux-prepare.lock` présent)
- [ ] Tests unitaires : 35/35
- [ ] `journalctl -t hermes-idle` : causes de skip (`build-lock`, `aux-prepare-lock`, `ssh`, `connection`)

---

## 16. Ressources de référence

| Document | Usage |
|---|---|
| `ref_tech.md` v1.10 | Architecture serveur, Phases 0-7, décisions techniques |
| `hermes.md` v1.10 | Guide d'exploitation, commandes, points d'attention |
| `hermes-api-contract.md` v1.10 | Contrat client M1 (routes, payloads, cycle de vie) |
| `plan_action.md` v1.10 | Plan d'action phases, récapitulatif livrables |
| `communes & tunnels.md` v1.10 | Spécification détaillée des services Communes/Tunnels/Aux |

---

## 17. Effort estimé de réinstallation

| Section | Effort |
|---|---|
| Base hermes (Phases 0-7) | ~4-6 h |
| Phase 8 — Installation système (§3) | ~10 min |
| Phase 8 — Fichiers Python (§4-5) | ~30 min (copie + vérification) |
| Phase 8 — Tests (§6) | ~5 min |
| Phase 8 — Config (§7) | ~5 min |
| Phase 8 — `main.py` + `hermes-idle-check.sh` (§8-9) | ~20 min |
| Phase 8 — Déploiement + validation (§10-12) | ~15 min |
| Génération artefacts par dataset | ~10 min (Monaco) / ~15 min (PACA) |
| **Total Phase 8** | **~1 h 30** |
| **Total from scratch (Phase 0-8)** | **~6-8 h** |

---

*Fin du document. Version 1.0 — 2026-11-16.*
*Couvre uniquement la Phase 8. Pour la base hermes, voir `ref_tech.md` v1.10.*