# Services d'enrichissement géographique — Serveur `hermes`

> Document de référence. Spécifie l'ajout des deux services **Communes** et **Tunnels** au contrôleur `hermes-api` existant, en cohérence avec l'architecture `hermes` (ref_tech.md v1.9, hermes.md v1.9, hermes-api-contract.md v1.9). Décrit les pipelines de génération des artefacts auxiliaires par dataset, les interfaces REST, les algorithmes et l'intégration dans le service systemd `hermes-api.service`.

**Légende :**
- 🟢 **À conserver** : indispensable, ou regénérable seulement au prix d'un retéléchargement / recalcul coûteux.
- 🟠 **Temporaire** : regénérable en quelques minutes depuis les sources et les polygones.

---

## 1. Vue d'ensemble

```mermaid
flowchart LR
    subgraph Sources["Sources Geofabrik 🟢"]
        P1["provence-alpes-cote-dazur-latest.osm.pbf"]
        P2["italy-nord-ovest-latest.osm.pbf"]
        P3["monaco-latest.osm.pbf"]
    end

    subgraph HermesExistant["hermes-api existant (v1.9)"]
        R["/srv/hermes/pbf/<br/>regions.json"]
        PO["/srv/hermes/polygons/<br/>*.geojson + index.json"]
        DS["POST /api/v1/datasets<br/>(regions XOR zones)"]
        ORS["ors@&lt;id&gt;.service<br/>:8002"]
    end

    subgraph Nouveaux["Nouveaux pipelines aux (ce document)"]
        AUX1["Communes<br/>osmium tags-filter + GeoJSON"]
        AUX2["Tunnels<br/>osmium tags-filter + groupement"]
        AUX3["map-matching-2<br/>--prepare"]
    end

    subgraph API["hermes-api (FastAPI, :9000)"]
        C["POST /api/v1/communes/detect"]
        T["POST /api/v1/tunnels/detect"]
        A["POST /api/v1/datasets/{id}/aux/prepare<br/>(M1 + admin)"]
        S["GET /api/v1/datasets/{id}/aux<br/>(statut)"]
    end

    subgraph Client["App M1 (Mac)"]
        M1["Traces GPX + itinéraires"]
    end

    Sources --> DS
    DS --> ORS
    DS --> AUX1
    DS --> AUX2
    DS --> AUX3

    AUX1 --> C
    AUX2 --> T
    AUX3 --> T

    A --> AUX1
    A --> AUX2
    A --> AUX3
    S --> AUX1
    S --> AUX2
    S --> AUX3

    M1 -->|"trace GPX"| C
    M1 -->|"trace GPX"| T
    M1 -->|"itinéraire"| ORS
    M1 -->|"déclenche préparation aux"| A
```

**Trois services, un seul contrôleur.** Les deux nouveaux services sont **intégrés dans `hermes-api`** (même venv, même service systemd `hermes-api.service`, même port 9000, même préfixe `/api/v1`). Aucun nouveau service systemd, aucun nouveau port, aucune nouvelle dépendance système. Seuls des modules Python (`app/communes.py`, `app/tunnels.py`) et des routes sont ajoutés.

**Artefacts stockés par dataset**, dans `/srv/hermes/datasets/<id>/` aux côtés de `graphs/`, `elevation_cache/`, `logs/` et `manifest.json` — cohérent avec l'arborescence hermes existante.

**Un seul dataset en mémoire à la fois.** Comme pour ORS (une seule instance active), les index communes et tunnels d'un seul dataset sont chargés en mémoire. Le client précise `datasetId` dans chaque requête ; le serveur décharge les index du dataset précédent si nécessaire. Pas de cache multi-datasets, pas de LRU.

---

## 2. Rappel de l'architecture `hermes` (v1.9)

| Élément | Valeur |
|---|---|
| Contrôleur | `hermes-api.service` (FastAPI + uvicorn), port **9000**, bind `10.15.58.131:9000` |
| Préfixe API | `/api/v1` |
| UI admin | `/admin` (Jinja2 + SPA JS) |
| ORS | `ors@<id>.service`, port **8002**, `-Xmx4g`, profils `driving-car` + `cycling-road` |
| Datasets | `/srv/hermes/datasets/<id>/` (graphs/, elevation_cache/, logs/, manifest.json, ors-config.yml) |
| PBF régionaux | `/srv/hermes/pbf/` (regions.json + fichiers .osm.pbf + .poly) |
| Polygones custom | `/srv/hermes/polygons/` (.geojson + index.json, supprimé si vide — T57-C) |
| Config unifiée | `/etc/hermes/hermes.conf` (640 root:hermes-api) |
| Comptes | `jmbaubet` (admin), `ors`, `hermes-api` ; groupes `hermes-datasets`, `systemd-journal` |
| Accès distant | ZeroTier `10.15.58.131` |
| Veille | Timer 5 min, grâce 15 min, signaux `build-lock`/`ssh`/`connection` |
| WoL | UDP/9 vers `87.91.31.205` (box FAI), MAC `68:5b:35:a8:5c:65` |

**Aucun changement à cette architecture.** Les nouveaux services s'y greffent.

---

## 3. Décisions d'architecture pour les nouveaux services

### 3.1 Intégration dans `hermes-api` (pas de service séparé)

- **Même venv** (`/opt/hermes-api/venv`), **même service systemd**, **même port 9000**.
- **Aucune nouvelle dépendance système.** `shapely` 2.x sera ajouté au venv (pure Python + wheels) ; `map-matching-2` est un binaire C++ installé à côté.
- **Nouvelles routes** sous le préfixe existant `/api/v1`.
- **Nouveaux modules** : `app/communes.py`, `app/tunnels.py`, `app/aux.py` (orchestration de la préparation).

### 3.2 Pas de PostGIS, un seul dataset en mémoire

Stockage GeoJSON + chargement en mémoire avec `STRtree` de Shapely 2.x.

- Un dataset typique couvre 60 à 100 communes ; empreinte mémoire **< 10 Mo (communes) + < 5 Mo (tunnels)** pour le dataset chargé.
- **Un seul dataset chargé à la fois** en mémoire, comme pour ORS (une seule instance active).
- Chargement **lazy** au premier appel pour un `datasetId`, puis **conservation en mémoire** tant que les appels portent sur ce même dataset.
- Si un appel ultérieur demande un **autre** `datasetId`, les index courants sont **déchargés** et les nouveaux **chargés** — pas de cache multi-datasets, pas de LRU.
- Optionnellement, `POST /api/v1/instances/{id}/stop` peut purger explicitement les index pour libérer la mémoire immédiatement.
- Aucune dépendance à un serveur PostgreSQL.

### 3.3 Pas de symlink "actif"

Contrairement à une version antérieure de ce document, **`hermes` n'utilise pas de symlink `datasets/active`**. Chaque dataset est un dossier autonome dans `/srv/hermes/datasets/<id>/`, et une seule instance ORS tourne à la fois (`systemctl start ors@<id>`, `Conflicts=ors@*.service` implicite par le fait qu'il n'y a qu'un seul service actif à la fois).

Conséquence : le client M1 précise `datasetId` dans chaque requête communes/tunnels. C'est cohérent avec `POST /instances/{id}/start`, qui demande déjà au client de nommer le dataset.

### 3.4 Artefacts auxiliaires générés à la demande (pas à chaque build)

Le build ORS (`prepare_dataset`) reste **inchangé** : il produit `graphs/`, `elevation_cache/`, `logs/`, `manifest.json`, `ors-config.yml`. Il ne génère **pas** les artefacts communes/tunnels — pour ne pas allonger un build déjà long (525 s PACA, ~26 min PACA+Italie NW).

Les artefacts auxiliaires sont générés **séparément**, via :
- **Endpoint** `POST /api/v1/datasets/{id}/aux/prepare` (déclenchement par M1 ou admin).
- **Script CLI** `hermes-prepare-aux <dataset_id>` (pour usage manuel ou scripté).

Cette séparation permet :
- de préparer les communes/tunnels pour un dataset **existant**, sans rebuild.
- de préparer plusieurs datasets en séquence (chaque appel est indépendant).
- de ne pas bloquer la veille inutilement (le build lock n'est posé que pendant la génération aux, pas pendant toute la vie du dataset).

### 3.5 Auth : pas de token pour les routes M1

Cohérent avec les routes M1 existantes (`GET /api/v1/datasets`, `POST /api/v1/datasets`, `POST /api/v1/instances/{id}/start`), les routes communes/tunnels **et la préparation aux** sont **accessibles sans authentification** — protégées uniquement par le réseau ZeroTier privé.

M1 peut donc déclencher `POST /api/v1/datasets/{id}/aux/prepare` directement après la création d'un dataset, s'il a besoin des communes et des tunnels immédiatement.

---

## 4. Artefacts auxiliaires par dataset

Pour chaque dataset `<id>` dans `/srv/hermes/datasets/<id>/`, trois artefacts auxiliaires sont générés :

```
/srv/hermes/datasets/<id>/
├── 🟢 routing.osm.pbf (ou merged.osm.pbf)     # dataset fusionné existant
├── 🟢 manifest.json                            # manifest existant
├── 🟢 ors-config.yml                           # config ORS existante
├── 🟢 graphs/                                  # graphe ORS existant
├── 🟢 elevation_cache/                         # SRTM existant
├── 🟢 logs/                                    # logs existants
│
├── 🟢 communes.geojson                         # ← NOUVEAU
├── 🟢 tunnels-logiques.json                    # ← NOUVEAU
└── 🟢 mm/                                      # ← NOUVEAU (réseau map-matching-2)
    ├── network.dat
    └── ...
```

| Artefact | Taille indicative | Rôle |
|---|---|---|
| `communes.geojson` | 2 à 10 Mo | Polygones `boundary=administrative` (niveaux 4, 6, 8), filtrés par pays au chargement |
| `tunnels-logiques.json` | < 500 Ko | Tunnels groupés par ways connectés OSM (union-find) |
| `mm/` | 50 à 200 Mo | Réseau `map-matching-2` préparé (edge IDs OSM) |

**Tous 🟢 à conserver** : régénérables en quelques minutes, mais coûteux si systématiquement refaits.

**Note** : `communes.geojson` et `tunnels-logiques.json` sont **régénérables** par le même endpoint sans rebuild ORS. Un `manifest.json` étendu pourrait tracer la date de génération.

---

## 5. Pipelines de génération des artefacts auxiliaires

### 5.1 Pipeline Communes

```mermaid
flowchart TD
    A["/srv/hermes/datasets/&lt;id&gt;/<br/>routing.osm.pbf 🟢"] --> B["osmium tags-filter<br/>r/boundary=administrative"]
    B --> C["admin.osm.pbf 🟠<br/>(temporaire)"]
    C --> D["osmium export<br/>→ GeoJSON"]
    D --> E["communes.geojson 🟢"]
    E --> F["Chargement lazy<br/>+ STRtree Shapely"]
    F --> G["Index en mémoire<br/>(cache hermes-api)"]
```

**Commandes (exécutées par `hermes-prepare-aux`) :**

```bash
DATASET=/srv/hermes/datasets/<id>

# 1. Extraction des relations administratives
osmium tags-filter "$DATASET/routing.osm.pbf" \
    r/boundary=administrative \
    -o "$DATASET/admin.osm.pbf"

# 2. Export en GeoJSON
osmium export "$DATASET/admin.osm.pbf" \
    -f geojson -o "$DATASET/communes.geojson"

# 3. Nettoyage du temporaire
rm -f "$DATASET/admin.osm.pbf"
```

**Mapping `admin_level` par pays** (appliqué au **chargement**, pas à l'extraction) :

| Pays / territoire | `admin_level` commune | Remarque |
|---|---|---|
| France | `8` | commune |
| Espagne | `8` | municipio |
| Italie | `8` | comune |
| Suisse | `8` | commune / Gemeinde |
| **Monaco** | `4` (à vérifier) | une seule commune |

Le filtre d'extraction garde les niveaux `4, 6, 8` ; le filtre de chargement (`is_commune`) sélectionne le niveau correct selon `ISO3166-1:alpha2`.

### 5.2 Pipeline Tunnels

```mermaid
flowchart TD
    A["/srv/hermes/datasets/&lt;id&gt;/<br/>routing.osm.pbf 🟢"] --> B["osmium tags-filter<br/>w/tunnel"]
    B --> C["tunnels.osm.pbf 🟠<br/>(temporaire)"]
    C --> D["Groupement ways connectés<br/>→ tunnels logiques"]
    D --> E["tunnels-logiques.json 🟢"]
    A --> F["map_matching_2 --prepare"]
    F --> G["mm/ 🟢<br/>(réseau)"]
    G --> H["Chargement lazy<br/>+ cache TunnelIndex"]
    E --> H
```

**Commandes (exécutées par `hermes-prepare-aux`) :**

```bash
DATASET=/srv/hermes/datasets/<id>

# 1. Extraction des ways tunnels routiers
osmium tags-filter "$DATASET/routing.osm.pbf" \
    w/tunnel \
    -o "$DATASET/tunnels.osm.pbf"

# 2. Groupement des ways connectés → tunnels logiques
python3 /opt/hermes-api/scripts/group_tunnels.py \
    "$DATASET/tunnels.osm.pbf" \
    "$DATASET/tunnels-logiques.json"

# 3. Préparation du réseau map-matching-2 (une fois par dataset)
mkdir -p "$DATASET/mm"
map_matching_2 --prepare \
    --file "$DATASET/routing.osm.pbf" \
    --output "$DATASET/mm/"

# 4. Nettoyage du temporaire
rm -f "$DATASET/tunnels.osm.pbf"
```

**Temps mesuré (PACA, ~350 Mo PBF)** :
- Extraction : ~10 s
- Groupement : ~5 s
- `map_matching_2 --prepare` : **5 à 15 min** selon la densité du réseau

C'est `--prepare` qui est coûteux. C'est aussi pour cette raison que les artefacts sont générés **une fois par dataset**, pas à chaque build ORS.

**Groupement des ways connectés (Python + pyosmium) :**

```python
# /opt/hermes-api/scripts/group_tunnels.py
import sys, json, pyosmium

def group_tunnels(pbf_in: str, json_out: str):
    ways = {}
    node_to_ways = {}

    for obj in pyosmium.FileProcessor(pbf_in):
        if obj.type != "w":
            continue
        ways[obj.id] = {
            "nodes": [n.ref for n in obj.nodes],
            "tags": dict(obj.tags),
            "geom": [(n.location.lon, n.location.lat) for n in obj.nodes],
        }
        for n in obj.nodes:
            node_to_ways.setdefault(n.ref, []).append(obj.id)

    parent = {wid: wid for wid in ways}
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for refs in node_to_ways.values():
        for i in range(1, len(refs)):
            parent[find(refs[i])] = find(refs[0])

    groups: dict = {}
    for wid in ways:
        groups.setdefault(find(wid), []).append(wid)

    out = []
    for gid, wids in groups.items():
        nom = next((ways[w]["tags"].get("name") for w in wids
                    if ways[w]["tags"].get("name")), None)
        out.append({
            "groupId": f"g-{gid}",
            "name": nom,
            "wayIds": [f"w{w}" for w in wids],
            "segments": [ways[w]["geom"] for w in wids],
        })

    with open(json_out, "w") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)

if __name__ == "__main__":
    group_tunnels(sys.argv[1], sys.argv[2])
```

**Format `tunnels-logiques.json`** :

```json
[
  {
    "groupId": "g-35987123",
    "name": "Tunnel Rainier III",
    "wayIds": ["35987123", "35987124"],
    "segments": [
      [[7.4201, 43.7382], [7.4215, 43.7390], [7.4230, 43.7399]],
      [[7.4230, 43.7399], [7.4245, 43.7408]]
    ]
  }
]
```

### 5.3 Orchestration : `hermes-prepare-aux`

```bash
#!/usr/bin/env bash
# /opt/hermes-api/scripts/hermes-prepare-aux.sh
# Usage : hermes-prepare-aux.sh <dataset_id>

set -euo pipefail

DATASET_ID="$1"
DATASET="/srv/hermes/datasets/$DATASET_ID"

[[ -d "$DATASET" ]] || { echo "dataset '$DATASET_ID' inexistant"; exit 1; }
[[ -f "$DATASET/routing.osm.pbf" ]] || [[ -f "$DATASET/merged.osm.pbf" ]] || {
    echo "PBF source manquant dans $DATASET"; exit 1;
}
PBF="$DATASET/routing.osm.pbf"
[[ -f "$PBF" ]] || PBF="$DATASET/merged.osm.pbf"

echo "=== Préparation aux pour dataset '$DATASET_ID' ==="

# --- Communes ---
echo "[1/3] Extraction des communes..."
osmium tags-filter "$PBF" r/boundary=administrative -o "$DATASET/admin.osm.pbf"
osmium export "$DATASET/admin.osm.pbf" -f geojson -o "$DATASET/communes.geojson"
rm -f "$DATASET/admin.osm.pbf"
echo "  → communes.geojson ($(stat -c%s "$DATASET/communes.geojson") octets)"

# --- Tunnels ---
echo "[2/3] Extraction des tunnels..."
osmium tags-filter "$PBF" w/tunnel -o "$DATASET/tunnels.osm.pbf"
python3 /opt/hermes-api/scripts/group_tunnels.py \
    "$DATASET/tunnels.osm.pbf" \
    "$DATASET/tunnels-logiques.json"
rm -f "$DATASET/tunnels.osm.pbf"
echo "  → tunnels-logiques.json ($(stat -c%s "$DATASET/tunnels-logiques.json") octets)"

# --- Réseau map-matching-2 ---
echo "[3/3] Préparation du réseau map-matching-2..."
mkdir -p "$DATASET/mm"
map_matching_2 --prepare --file "$PBF" --output "$DATASET/mm/"
echo "  → mm/ ($(du -sh "$DATASET/mm" | cut -f1))"

echo "=== Terminé. Redémarrage de hermes-api pour charger les nouveaux artefacts. ==="
echo "  sudo systemctl restart hermes-api.service"
```

**Exécution manuelle :**

```bash
sudo -u hermes-api /opt/hermes-api/scripts/hermes-prepare-aux.sh provence-alpes-cote-dazur
```

---

## 6. Interfaces REST

Toutes les nouvelles routes sont sous `/api/v1`, comme les routes existantes. Le format de réponse suit les conventions hermes (`snake_case` côté Pydantic, `camelCase` côté JSON via `alias`).

### 6.1 `POST /api/v1/communes/detect`

Détecte les communes traversées par une trace GPX.

**Contrat Pydantic v2 :**

```python
from pydantic import BaseModel, Field

class CommuneParams(BaseModel):
    admin_level: str = Field(default="8", alias="adminLevel")
    min_segment_km: float = Field(default=0.005, alias="minSegmentKm")

class CommunePassage(BaseModel):
    commune: str
    passage: int
    nb_passages_total: int
    km_entree: float
    km_sortie: float
    longueur_km: float
    ambiguous: bool = False

class CommunesDetectRequest(BaseModel):
    trace_id: str = Field(..., alias="traceId")
    dataset_id: str = Field(..., alias="datasetId",
                            description="ID du dataset existant")
    points: list[list[float]] = Field(..., description="[lon, lat] ou [lon, lat, ele]")
    params: CommuneParams = Field(default_factory=CommuneParams)

class CommunesDetectResponse(BaseModel):
    trace_id: str = Field(..., alias="traceId")
    dataset_id: str = Field(..., alias="datasetId")
    detected_at: str = Field(..., alias="detectedAt")   # YYYY-MM-DDTHH:MM:SSZ
    passages: list[CommunePassage]
```

**Exemple de réponse :**

```json
{
  "traceId": "t-20261108-01",
  "datasetId": "provence-alpes-cote-dazur",
  "detectedAt": "2026-11-08T22:30:00Z",
  "passages": [
    {
      "commune": "Saint-Martin-Vésubie",
      "passage": 1,
      "nb_passages_total": 1,
      "km_entree": 0.0,
      "km_sortie": 8.452,
      "longueur_km": 8.452,
      "ambiguous": false
    }
  ]
}
```

**Codes HTTP :**

| Code | Cas |
|---|---|
| `200` | Succès, même si `passages: []` |
| `404` | `datasetId` inconnu, ou `communes.geojson` absent (dataset non préparé) |
| `422` | Moins de 2 points, coordonnées invalides |
| `500` | Erreur interne (index corrompu, GeoJSON invalide) |

### 6.2 `POST /api/v1/tunnels/detect`

Détecte les tunnels traversés par une trace GPX.

**Contrat Pydantic v2 :**

```python
class TunnelParams(BaseModel):
    min_length_m: float = Field(default=50.0, alias="minLengthM")
    altimetric_check: bool = Field(default=False, alias="altimetricCheck")
    altimetric_tolerance_m: float = Field(default=30.0, alias="altimetricToleranceM")

class Tunnel(BaseModel):
    id: str
    group_id: str | None = Field(default=None, alias="groupId")
    name: str | None = None
    start_km: float = Field(..., alias="startKm")
    end_km: float = Field(..., alias="endKm")
    length_m: float = Field(..., alias="lengthM")
    way_ids: list[str] = Field(default_factory=list, alias="wayIds")
    altimetric_ok: bool | None = Field(default=None, alias="altimetricOk")

class TunnelsDetectRequest(BaseModel):
    trace_id: str = Field(..., alias="traceId")
    dataset_id: str = Field(..., alias="datasetId")
    points: list[list[float]] = Field(...)
    params: TunnelParams = Field(default_factory=TunnelParams)

class TunnelsDetectResponse(BaseModel):
    version: int = 1
    trace_id: str = Field(..., alias="traceId")
    dataset_id: str = Field(..., alias="datasetId")
    detected_at: str = Field(..., alias="detectedAt")
    params: TunnelParams
    tunnels: list[Tunnel]
```

**Codes HTTP :**

| Code | Cas |
|---|---|
| `200` | Succès, même si `tunnels: []` |
| `404` | `datasetId` inconnu, ou `tunnels-logiques.json` / `mm/` absent |
| `422` | Moins de 2 points, coordonnées invalides |
| `500` | Erreur interne, `map-matching-2` absent |

### 6.3 `POST /api/v1/datasets/{id}/aux/prepare` — **M1 + admin**

Déclenche la génération des artefacts auxiliaires pour un dataset. **Route accessible sans token**, comme les autres routes M1.

**Contrat Pydantic v2 :**

```python
class AuxPrepareRequest(BaseModel):
    force: bool = Field(default=False,
                        description="Régénère même si les artefacts existent")
    skip_mm: bool = Field(default=False, alias="skipMm",
                          description="Ne pas régénérer mm/ (plus rapide)")

class AuxPrepareResponse(BaseModel):
    dataset_id: str = Field(..., alias="datasetId")
    status: str                    # "preparing" | "already_prepared" | "failed"
    started_at: str = Field(..., alias="startedAt")
    message: str | None = None
```

**Comportement :**

- Vérifie que le dataset existe.
- Vérifie qu'aucun **build ORS** n'est en cours (`build.lock`). Si oui → **409**.
- Pose un **lock spécifique** `/run/hermes-api/aux-prepare.lock` pour empêcher deux préparations simultanées (indépendant de `build.lock`).
- Lance `hermes-prepare-aux.sh` en tâche de fond.
- À la fin, invalide l'index en mémoire si le dataset préparé est celui actuellement chargé (`unload` conditionnel).
- Retourne `202` avec `status: "preparing"`.

**Exemple de réponse :**

```json
{
  "datasetId": "provence-alpes-cote-dazur",
  "status": "preparing",
  "startedAt": "2026-11-08T22:30:00Z",
  "message": "Préparation en tâche de fond. Consulter GET /api/v1/datasets/{id}/aux"
}
```

**Codes HTTP :**

| Code | Cas |
|---|---|
| `202` | Préparation lancée |
| `404` | Dataset inconnu |
| `409` | Build ORS en cours, ou préparation aux déjà en cours |
| `500` | Erreur interne |

### 6.4 `GET /api/v1/datasets/{id}/aux` — statut (M1 + admin)

Retourne l'état des artefacts auxiliaires **sur disque** pour un dataset, et précise si les index sont actuellement **chargés en mémoire** par le contrôleur.

**Contrat Pydantic v2 :**

```python
class AuxFileStatus(BaseModel):
    name: str
    exists: bool
    size_bytes: int | None = Field(default=None, alias="sizeBytes")
    modified_at: str | None = Field(default=None, alias="modifiedAt")

class AuxStatusResponse(BaseModel):
    dataset_id: str = Field(..., alias="datasetId")
    communes: AuxFileStatus
    tunnels: AuxFileStatus
    mm: AuxFileStatus
    preparing: bool
    started_at: str | None = Field(default=None, alias="startedAt")
    last_error: str | None = Field(default=None, alias="lastError")
    loaded_in_memory: bool = Field(..., alias="loadedInMemory")
    active_dataset: str | None = Field(default=None, alias="activeDataset")
```

**Exemple de réponse :**

```json
{
  "datasetId": "provence-alpes-cote-dazur",
  "communes": { "name": "communes.geojson", "exists": true, "sizeBytes": 4213842, "modifiedAt": "2026-11-08T22:28:00Z" },
  "tunnels": { "name": "tunnels-logiques.json", "exists": true, "sizeBytes": 187432, "modifiedAt": "2026-11-08T22:29:00Z" },
  "mm": { "name": "mm/", "exists": true, "sizeBytes": 145678901, "modifiedAt": "2026-11-08T22:35:00Z" },
  "preparing": false,
  "startedAt": null,
  "lastError": null,
  "loadedInMemory": true,
  "activeDataset": "provence-alpes-cote-dazur"
}
```

### 6.5 Résumé des nouvelles routes

| Méthode | Route | Auth | Rôle |
|---|---|---|---|
| `POST` | `/api/v1/communes/detect` | — | Détection communes (M1) |
| `POST` | `/api/v1/tunnels/detect` | — | Détection tunnels (M1) |
| `POST` | `/api/v1/datasets/{id}/aux/prepare` | — | Génération aux (M1 + admin) |
| `GET`  | `/api/v1/datasets/{id}/aux` | — | Statut artefacts (M1 + admin) |

**Toutes les routes existantes `hermes` restent inchangées.**

---

## 7. Algorithmes détaillés

### 7.1 Communes — pipeline exact

```mermaid
flowchart TD
    A["points GPX"] --> B["LineString Shapely"]
    B --> C["STRtree.query<br/>candidats bbox"]
    C --> D["intersects exact<br/>par polygone"]
    D --> E["intersection<br/>→ LineString / MultiLineString"]
    E --> F["project()<br/>→ fraction 0..1"]
    F --> G["× longueur Haversine cumulée<br/>→ km_entree / km_sortie"]
    G --> H["tri chronologique<br/>fusion passages contigus"]
    H --> I["filtre min_segment_km = 5 m"]
    I --> J["réponse JSON"]
```

**Principes actés :**

- **Aucune simplification** de la trace (pas de Douglas-Peucker).
- **Aucun échantillonnage**. On intersecte la ligne complète.
- **`minSegmentKm = 5 m`** uniquement pour éliminer les micro-passages numériques.
- **Fusion des passages contigus** de même nom.
- **Pas d'arbitrage par centroïde**. En cas de chevauchement de polygones, marquage `ambiguous: true`.

### 7.2 Tunnels — pipeline `map-matching-2`

```mermaid
flowchart TD
    A["points GPX"] --> B["CSV temporaire<br/>lon, lat"]
    B --> C["map_matching_2 --match<br/>modèle HMM"]
    C --> D["edge IDs ordonnés<br/>(w1234567)"]
    D --> E["lookup dans TunnelIndex<br/>(by_way)"]
    E --> F["runs consécutifs<br/>sur même groupId"]
    F --> G["filtre longueur<br/>≥ min_length_m"]
    G --> H["contrôle altimétrique<br/>(si activé)"]
    H --> I["réponse JSON"]
```

**Principes actés :**

- **Map-matching par modèle de Markov caché** via `map_matching_2 --match`.
- **Croisement binaire** sur les edge IDs OSM.
- **Regroupement par tunnel logique** via `tunnels-logiques.json`.
- **`min_length_m = 50 m`** pour éliminer les ponts ferroviaires et porches.
- **Contrôle altimétrique optionnel** : vérifie que la variation suit le profil interpolé.

---

## 8. Intégration dans `hermes-api`

### 8.1 Nouveaux modules Python

```
/opt/hermes-api/app/
├── main.py                        # existant (ajout des routes)
├── config.py                      # existant
├── datasets.py                    # existant
├── regions.py                     # existant
├── polygons.py                    # existant
├── geofabrik.py                   # existant
├── auth.py                        # existant (require_admin)
├── communes.py                    # ← NOUVEAU
├── tunnels.py                     # ← NOUVEAU
└── aux.py                         # ← NOUVEAU (orchestration génération)
```

### 8.2 Nouveaux scripts

```
/opt/hermes-api/scripts/
├── hermes-idle-check.sh           # existant
├── group_tunnels.py               # ← NOUVEAU
└── hermes-prepare-aux.sh          # ← NOUVEAU
```

### 8.3 Chargement lazy — un seul dataset en mémoire

```python
# app/communes.py
import threading
from pathlib import Path
import geopandas as gpd
from shapely.strtree import STRtree

COUNTRY_ADMIN_LEVELS = {
    "FR": "8", "ES": "8", "IT": "8", "CH": "8", "MC": "4",
}

def _is_commune(row) -> bool:
    admin = str(row.get("admin_level", ""))
    country = row.get("ISO3166-1:alpha2", "")
    return admin == COUNTRY_ADMIN_LEVELS.get(country, "8")

class CommuneIndex:
    def __init__(self, geojson_path: Path):
        gdf = gpd.read_file(geojson_path)
        gdf = gdf[gdf.apply(_is_commune, axis=1)].reset_index(drop=True)
        self.gdf = gdf
        self.tree = STRtree(list(gdf.geometry))

# État global : un seul dataset en mémoire à la fois
_lock = threading.Lock()
_active_dataset: str | None = None
_commune_index: CommuneIndex | None = None
_tunnel_index: "TunnelIndex | None" = None

def load_dataset(dataset_id: str) -> None:
    global _active_dataset, _commune_index, _tunnel_index
    with _lock:
        if dataset_id == _active_dataset and _commune_index is not None:
            return
        base = Path(f"/srv/hermes/datasets/{dataset_id}")
        communes_path = base / "communes.geojson"
        tunnels_path  = base / "tunnels-logiques.json"
        if not communes_path.exists():
            raise FileNotFoundError(f"communes.geojson absent pour dataset '{dataset_id}'")
        if not tunnels_path.exists():
            raise FileNotFoundError(f"tunnels-logiques.json absent pour dataset '{dataset_id}'")
        
        # Décharge explicite avant rechargement
        _commune_index = None
        _tunnel_index = None
        
        _commune_index = CommuneIndex(communes_path)
        _tunnel_index = TunnelIndex(tunnels_path)
        _active_dataset = dataset_id

def unload_dataset() -> None:
    global _active_dataset, _commune_index, _tunnel_index
    with _lock:
        _commune_index = None
        _tunnel_index = None
        _active_dataset = None

def get_commune_index(dataset_id: str) -> CommuneIndex:
    load_dataset(dataset_id)
    return _commune_index

def get_tunnel_index(dataset_id: str) -> TunnelIndex:
    load_dataset(dataset_id)
    return _tunnel_index
```

**Coût mémoire** : ~15 Mo pour le dataset actuellement en mémoire. Basculer sur un autre dataset décharge le précédent.

### 8.4 Nouvelles routes dans `main.py`

```python
# app/main.py (extraits)
from fastapi import FastAPI, HTTPException, Depends
from . import communes, tunnels, aux

app = FastAPI(lifespan=lifespan)

@app.post("/api/v1/communes/detect")
def communes_detect(req: CommunesDetectRequest):
    try:
        idx = communes.get_commune_index(req.dataset_id)
    except FileNotFoundError as e:
        raise HTTPException(404, str(e))
    passages = communes.passage_communes(req.points, idx)
    return CommunesDetectResponse(...)

@app.post("/api/v1/tunnels/detect")
def tunnels_detect(req: TunnelsDetectRequest):
    try:
        idx = tunnels.get_tunnel_index(req.dataset_id)
    except FileNotFoundError as e:
        raise HTTPException(404, str(e))
    tunnels_found = tunnels.detect(req.points, req.dataset_id, idx, req.params)
    return TunnelsDetectResponse(...)

@app.get("/api/v1/datasets/{dataset_id}/aux")
def aux_status(dataset_id: str):
    return aux.get_status(dataset_id)

# Modifiée : plus de Depends(require_admin)
@app.post("/api/v1/datasets/{dataset_id}/aux/prepare")
def aux_prepare(dataset_id: str, req: AuxPrepareRequest):
    return aux.prepare(dataset_id, req)
```

**Libération optionnelle de la mémoire sur stop d'instance** :

```python
@app.post("/api/v1/instances/{dataset_id}/stop")
def instances_stop(dataset_id: str):
    # ... logique existante hermes ...
    communes.unload_dataset()
    return {"id": dataset_id, "status": "stopped"}
```

---

## 9. Déploiement

### 9.1 Ordre de déploiement

1. Installer `map-matching-2` (`/opt/map-matching-2/map_matching_2`).
2. Ajouter `shapely`, `geopandas`, `pyproj` au venv `hermes-api`.
3. Copier les modules `app/communes.py`, `app/tunnels.py`, `app/aux.py`.
4. Copier les scripts `scripts/group_tunnels.py`, `scripts/hermes-prepare-aux.sh`.
5. Ajouter les routes dans `app/main.py`.
6. `sudo systemctl restart hermes-api.service`.
7. Préparer les artefacts aux pour les datasets existants (via l'endpoint ou le CLI).

### 9.2 Service systemd — inchangé

Aucun changement : `hermes-api.service` continue de servir `/api/v1` sur le port 9000.

### 9.3 Options de configuration

Ajout proposé à `/etc/hermes/hermes.conf` :

```
AUX_MM_PREPARE_TIMEOUT_S = 1800
```

### 9.4 Cycle de vie M1 étendu

```mermaid
sequenceDiagram
    autonumber
    participant App as App M1
    participant Api as hermes-api (:9000)
    participant Ors as ORS (:8002)
    participant Aux as hermes-prepare-aux

    App->>Api: POST /api/v1/datasets {name, regions|zones}
    Api-->>App: 202 preparing
    App->>Api: GET /api/v1/datasets/{id} (polling)
    Api-->>App: status=ready

    App->>Api: POST /api/v1/datasets/{id}/aux/prepare
    Note over Api: Pas de token requis (M1)
    Api->>Aux: hermes-prepare-aux.sh {id}
    Aux-->>Api: communes.geojson + tunnels-logiques.json + mm/
    Api-->>App: 202 preparing

    App->>Api: GET /api/v1/datasets/{id}/aux (polling)
    Api-->>App: 200 {communes: exists, tunnels: exists, mm: exists}

    App->>Api: POST /api/v1/instances/{id}/start
    Api->>Ors: systemctl start ors@{id}
    Api-->>App: 200 starting

    App->>Ors: POST /ors/v2/directions/cycling-road/geojson
    App->>Api: POST /api/v1/communes/detect {datasetId: "id", points: ...}
    App->>Api: POST /api/v1/tunnels/detect {datasetId: "id", points: ...}
```

---

## 10. Arborescence finale avec statut des données

```
/srv/hermes/datasets/<id>/
├── 🟢 routing.osm.pbf
├── 🟢 manifest.json
├── 🟢 ors-config.yml
├── 🟢 graphs/
├── 🟢 elevation_cache/
├── 🟢 logs/
├── 🟢 communes.geojson                # ← NOUVEAU
├── 🟢 tunnels-logiques.json           # ← NOUVEAU
└── 🟢 mm/                             # ← NOUVEAU
```

---

## 11. Points de vigilance

- **`map-matching-2 --prepare` est coûteux** (5 à 15 min). À lancer une fois par dataset.
- **`shapely` + `geopandas`** : ajout de dépendances au venv.
- **Un seul dataset en mémoire** : basculer sur un autre dataset décharge le précédent.
- **Build lock** : `POST /datasets/{id}/aux/prepare` refuse si `build.lock` est posé.
- **Lock aux spécifique** : `/run/hermes-api/aux-prepare.lock`.
- **Veille** : ajouter un signal `aux-prepare-lock` dans `hermes-idle-check.sh` pour éviter la veille pendant `map-matching-2 --prepare`.
- **Auth** : les routes aux (détection, préparation, statut) sont **accessibles sans token**, protégées par ZeroTier.
- **Monaco** : valider `admin_level` (4 au lieu de 8).
- **Timestamps** : format `YYYY-MM-DDTHH:MM:SSZ`.

---

## 12. Écarts assumés par rapport aux documents antérieurs

| Aspect | Version antérieure | `hermes` (ce document) | Raison |
|---|---|---|---|
| Auth aux/prepare | Token admin | **Sans token** (M1) | M1 doit pouvoir déclencher la préparation |
| Port contrôleur | 8080 | 9000 | Cohérence hermes |
| Stockage artefacts | `/data/` | `/srv/hermes/datasets/<id>/` | Cohérence hermes |
| Cache index | LRU multi-datasets | Un seul dataset en mémoire | Cohérence ORS |

---

*Fin du document. Référence : ref_tech.md v1.9, hermes.md v1.9, hermes-api-contract.md v1.9.*
