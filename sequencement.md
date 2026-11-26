# Séquencement Hermes : création d’un dataset et des données auxiliaires

> **Objet** : décrire le fonctionnement réellement implémenté pour développer un orchestrateur fiable.
>
> **Périmètre** : création d’un dataset ORS, suivi du build, génération de `communes.geojson`, `tunnels-logiques.json` et `mm/`, puis détection Communes/Tunnels.
>
> **Référence de code analysée** : `/opt/hermes-api`, état observé le 23 novembre 2026.

## 1. Résumé opérationnel

La création d’un dataset complet comporte **deux opérations asynchrones distinctes** :

1. le **build du dataset ORS** ;
2. la **génération des artefacts auxiliaires**.

Il faut donc deux mécanismes de polling :

| Opération | Lancement | Suivi | État terminal |
|---|---:|---|---|
| Dataset ORS | **1 appel** à `POST /api/v1/datasets` | **N appels** à `GET /api/v1/datasets/{id}` | `status=ready` ou `status=failed` |
| Artefacts auxiliaires | **1 appel** à `POST /api/v1/datasets/{id}/aux/prepare`, sauf s’ils existent déjà | **N appels** à `GET /api/v1/datasets/{id}/aux` | `preparing=false`, `lastError=null`, artefacts attendus présents |

Un seul POST auxiliaire suffit pour produire les **trois** artefacts :

- Communes ;
- Tunnels ;
- MM.

Il n’existe pas d’API distincte `prepare-communes`, `prepare-tunnels` ou `prepare-mm`.

## 2. État ORS, état du dataset et état des artefacts

Ces trois notions doivent rester séparées dans l’orchestrateur :

| Notion | Source de vérité | Signification |
|---|---|---|
| Instance ORS active | `GET /api/v1/instances` | Le service `ors@<dataset>.service` tourne actuellement |
| Dataset prêt | `GET /api/v1/datasets/{id}` → `status` | Le graphe a déjà été construit et validé à un instant donné |
| Health ORS | `GET http://127.0.0.1:8002/ors/v2/health` | Le processus ORS répond réellement avec `status=ready` |
| Artefacts aux prêts | `GET /api/v1/datasets/{id}/aux` | Les fichiers auxiliaires sont générés |

### Règles importantes

- `status=ready` ne garantit pas que l’instance soit **encore active** : elle peut avoir été arrêtée après le build.
- `GET /api/v1/instances` contient une instance signifie que son **processus** est actif, pas nécessairement que son graphe est prêt.
- Pendant un build, l’instance ORS peut être active alors que `/ors/v2/health` ne répond pas encore `ready`.
- La création d’un nouveau dataset stoppe **toutes** les instances ORS avant de commencer.
- Après un build réussi, le contrôleur démarre `ors@<dataset>.service` et le laisse normalement actif.
- L’API `GET /api/v1/instances` est l’interface à utiliser par l’orchestrateur. Il ne doit pas exécuter directement `systemctl` pour connaître l’état applicatif.

### Détection de l’instance active

```http
GET /api/v1/instances
```

Exemple :

```json
[
  {
    "id": "Monaco",
    "status": "active"
  }
]
```

Si la liste ne contient pas le dataset attendu après un build :

```http
POST /api/v1/instances/{dataset_id}/start
```

La réponse `status=starting` signifie uniquement que le démarrage a été demandé. Il faut ensuite attendre la health ORS.

## 3. Cartographie des composants et scripts

| Couche | Fichier ou exécutable | Rôle |
|---|---|---|
| API | `/opt/hermes-api/app/main.py` | Routes REST, validation, création des tâches asynchrones |
| Build dataset | `/opt/hermes-api/app/datasets.py` | Fusion ou clipping OSM, configuration et attente ORS |
| Gestion systemd | `/opt/hermes-api/app/systemd.py` | Appels `systemctl`, logs et état des instances |
| Orchestration aux | `/opt/hermes-api/app/aux.py` | Verrous, lancement du script aux et statut |
| **Script aux principal** | `/opt/hermes-api/scripts/hermes-prepare-aux.sh` | Génération Communes, Tunnels et MM |
| **Script Tunnels** | `/opt/hermes-api/scripts/group_tunnels.py` | Groupement des ways OSM en tunnels logiques |
| **Binaire MM** | `/opt/map-matching-2/map_matching_2.AppImage` | Préparation et exécution du map matching |
| Détection Communes | `/opt/hermes-api/app/communes.py` | Traitement Shapely dans le processus `hermes-api` |
| Détection Tunnels | `/opt/hermes-api/app/tunnels.py` | Recherche dans l’index et appel du binaire MM |
| Veille | `/opt/hermes-api/scripts/hermes-idle-check.sh` | Empêche la suspension pendant build, aux ou téléchargement |
| ORS | `ors@<dataset>.service` → Java + `/srv/hermes/ors.jar` | Construction du graphe et service de routage |

Les commandes externes effectivement utilisées par le build dataset sont :

- `/usr/bin/osmium` ;
- `/usr/bin/systemctl` ;
- Java via `ors@<dataset>.service`.

Les commandes externes de la séquence auxiliaire sont :

- `/bin/bash /opt/hermes-api/scripts/hermes-prepare-aux.sh <dataset_id>` ;
- `/usr/bin/osmium` ;
- `python3 /opt/hermes-api/scripts/group_tunnels.py ...` ;
- `/opt/map-matching-2/map_matching_2.AppImage --prepare ...`.

## 4. Vue d’ensemble

```mermaid
flowchart TD
    C["Orchestrateur"]
    A["hermes-api"]
    D["GET /datasets/{id}"]
    AUX["GET /datasets/{id}/aux"]
    P["POST /datasets"]
    PA["POST /datasets/{id}/aux/prepare"]
    OSM["osmium"]
    SYS["systemctl"]
    ORS["ors@dataset Java"]
    SH["hermes-prepare-aux.sh"]
    GT["group_tunnels.py"]
    MM["map_matching_2.AppImage"]

    C -->|"1 POST"| P
    P --> A
    A -->|"tâche de fond"| OSM
    A -->|"démarrage"| SYS
    SYS --> ORS
    C -->|"N GET"| D
    D --> A
    A -->|"ready"| C
    C -->|"précontrôle"| AUX
    C -->|"1 POST si nécessaire"| PA
    PA --> A
    A -->|"sous-processus"| SH
    SH --> OSM
    SH --> GT
    SH --> MM
    C -->|"N GET"| AUX
```

## 5. Séquence 0 — prérequis région et PBF

Cette séquence est nécessaire **uniquement si le PBF de la région n’existe pas déjà**.

`POST /api/v1/datasets` refuse la création avec HTTP 400 si un PBF requis est absent.

```mermaid
sequenceDiagram
    autonumber
    participant O as Orchestrateur
    participant A as hermes-api
    participant J as Job téléchargement
    participant OSM as osmium
    participant G as Geofabrik

    O->>A: POST /api/v1/regions
    A->>J: Task asyncio de téléchargement
    A-->>O: 202 job_id
    loop jusqu'à done / failed / cancelled / interrupted
        O->>A: GET /api/v1/regions/downloads/{job_id}
        A-->>O: statut et progression
    end
    J->>G: Téléchargement PBF et .poly
    J->>OSM: osmium fileinfo <fichier temporaire>
    OSM-->>J: validation du PBF
    J->>A: commit PBF + regions.json
    A-->>O: status=done
```

### Processus strictement nécessaires

| Processus ou composant | Nécessaire ? | Remarque |
|---|---|---|
| `hermes-api.service` | **Oui** | Porte le job asynchrone |
| Accès réseau à Geofabrik | **Oui** | Téléchargement des données |
| `/usr/bin/osmium fileinfo` | **Oui** | Validation finale du PBF |
| Instance ORS | **Non** | Aucun rôle dans le téléchargement |

Le téléchargement et la validation sont implémentés en Python. **Aucun script shell dédié n’est appelé** pour cette séquence, hormis la commande `osmium fileinfo`.

## 6. Séquence 1 — création et build du dataset

### 6.1 Vue de séquence

```mermaid
sequenceDiagram
    autonumber
    participant O as Orchestrateur
    participant A as hermes-api
    participant T as Tâche asyncio
    participant SYS as systemctl
    participant OSM as osmium
    participant ORS as ors@dataset

    O->>A: POST /api/v1/datasets
    A->>A: Validation XOR regions/zones, limites et PBF
    A->>A: Création manifest status=preparing
    A->>T: asyncio.create_task(_run_prepare)
    A-->>O: 202 {id, status: preparing}

    T->>T: Créer /run/hermes-api/build.lock
    T->>SYS: list-units puis stop de toutes les instances ORS
    alt mode regions
        T->>OSM: osmium merge
    else mode zones
        loop pour chaque région intersectée
            T->>OSM: osmium extract
        end
        T->>OSM: osmium merge
    end
    T->>T: Écrire ors-config.yml
    T->>T: Créer graphs/, elevation_cache/, logs/
    T->>SYS: systemctl start ors@dataset
    SYS->>ORS: Démarrage Java

    loop jusqu'à 3 confirmations consécutives
        T->>ORS: GET /ors/v2/health
        T->>SYS: is-failed et is-active
    end

    alt succès
        T->>A: manifest status=ready
    else échec
        T->>A: manifest status=failed + last_log_tail
    end
    T->>T: Supprimer build.lock

    loop jusqu'à ready ou failed
        O->>A: GET /api/v1/datasets/{id}
        A-->>O: manifest
    end
```

### 6.2 Processus strictement nécessaires

| Processus ou composant | Nécessaire ? | Remarque |
|---|---|---|
| `hermes-api.service` | **Oui** | Reçoit le POST et porte la tâche asynchrone |
| Tâche `asyncio.create_task(_run_prepare)` | **Oui** | Ce n’est pas un processus OS distinct |
| `/usr/bin/osmium merge` | **Oui en mode regions** | Fusion des PBF |
| `/usr/bin/osmium extract` | **Oui en mode zones** | Un appel par région intersectée |
| `/usr/bin/systemctl` | **Oui** | Arrêt des anciennes instances et démarrage de la nouvelle |
| `ors@<dataset>.service` | **Oui** | Construit le graphe et assure la santé ORS |
| Java et `/srv/hermes/ors.jar` | **Oui** | Processus réel derrière `ors@<dataset>.service` |
| Ancienne instance ORS | **Non** | Elle est arrêtée au début du build |

Cas ORS réellement exécuté par le template systemd :

```text
/usr/bin/java $ORS_JAVA_XMX -jar /srv/hermes/ors.jar \
  /srv/hermes/datasets/<dataset_id>/ors-config.yml
```

### 6.3 Mode `regions`

Commande principale :

```bash
/usr/bin/osmium merge \
  /srv/hermes/pbf/<region-1>.osm.pbf \
  /srv/hermes/pbf/<region-2>.osm.pbf \
  -o /srv/hermes/datasets/<dataset_id>/merged.osm.pbf
```

### 6.4 Mode `zones`

Pour chaque région intersectée :

```bash
/usr/bin/osmium extract \
  --strategy=complete_ways \
  --polygon /srv/hermes/datasets/<dataset_id>/extracts/zones-multipolygon.geojson \
  /srv/hermes/pbf/<region>.osm.pbf \
  -o /srv/hermes/datasets/<dataset_id>/extracts/extract-<region>.osm.pbf
```

Puis :

```bash
/usr/bin/osmium merge \
  /srv/hermes/datasets/<dataset_id>/extracts/extract-<region>.osm.pbf ... \
  -o /srv/hermes/datasets/<dataset_id>/merged.osm.pbf
```

Le dossier `extracts/` est supprimé à la fin, en succès comme en échec.

### 6.5 Contrôle de l’instance ORS

Après le build :

```http
GET /api/v1/instances
```

Interprétation :

| Résultat | Signification | Action orchestrateur |
|---|---|---|
| liste contient l’id et `status=active` | Processus ORS actif | Vérifier éventuellement le health si l’activité doit être confirmée |
| liste vide | Aucun processus ORS actif | `POST /instances/{id}/start` si le routage doit être disponible |
| contient un autre dataset | Une autre instance est active | Ne pas supposer que l’instance demandée tourne |

La création normale laisse normalement le dataset nouvellement construit actif après `ready`.

### 6.6 Machine d’état

```mermaid
stateDiagram-v2
    [*] --> Preparing: POST /datasets
    Preparing --> Ready: health ORS confirmé 3 fois
    Preparing --> Failed: erreur ou timeout
    Ready --> Active: instance présente dans GET /instances
    Ready --> Inactive: POST /instances/{id}/stop
    Inactive --> Starting: POST /instances/{id}/start
    Starting --> Active: health ORS ready
    Failed --> Deleted: DELETE /datasets/{id}
    Deleted --> [*]
```

## 7. Séquence 2 — génération des données auxiliaires

### 7.1 Vue de séquence

```mermaid
sequenceDiagram
    autonumber
    participant O as Orchestrateur
    participant A as hermes-api
    participant X as app/aux.py
    participant SH as hermes-prepare-aux.sh
    participant OSM as osmium
    participant GT as group_tunnels.py
    participant MM as map_matching_2

    O->>A: GET /datasets/{id}/aux
    A-->>O: état actuel des artefacts
    alt artefacts complets et preparing=false
        O->>O: fin, aucun POST aux
    else génération requise
        O->>A: POST /datasets/{id}/aux/prepare
        A->>X: aux.prepare()
        X->>X: Créer /run/hermes-api/aux-prepare.lock
        X->>X: asyncio.create_task(_run_prepare_aux)
        A-->>O: 200 status=preparing

        X->>SH: subprocess.bash hermes-prepare-aux.sh id
        SH->>OSM: osmium fileinfo
        opt doublons détectés
            SH->>OSM: osmium time-filter
        end
        SH->>OSM: tags-filter + export Communes
        SH->>OSM: tags-filter OPL Tunnels
        SH->>GT: python3 group_tunnels.py
        SH->>MM: --prepare
        SH-->>X: code retour
        X->>X: Supprimer aux-prepare.lock
    end

    loop jusqu'à fin ou erreur
        O->>A: GET /datasets/{id}/aux
        A-->>O: preparing, lastError et état des artefacts
    end
```

### 7.2 Script strictement appelé

> **SCRIPT PRINCIPAL :** `/opt/hermes-api/scripts/hermes-prepare-aux.sh`

Il est lancé par `app/aux.py` via `asyncio.create_subprocess_exec` :

```text
/opt/hermes-api/scripts/hermes-prepare-aux.sh <dataset_id>
```

Options :

```text
--force   : régénère aussi les artefacts déjà présents
--skip-mm : ne génère pas mm/
```

### 7.3 Processus strictement nécessaires

| Processus ou composant | Full aux | Sans MM | Remarque |
|---|---:|---:|---|
| `hermes-api.service` | **Oui** | **Oui** | Porte la tâche aux |
| `hermes-prepare-aux.sh` | **Oui** | **Oui** | Orchestrateur shell |
| `osmium fileinfo` | **Oui** | **Oui** | Contrôle des multi-versions |
| `osmium time-filter` | **Conditionnel** | **Conditionnel** | Uniquement si doublons |
| `osmium tags-filter` + `osmium export` | **Oui** | **Oui** | Génération des Communes |
| `osmium tags-filter` | **Oui** | **Oui** | Extraction OPL des Tunnels |
| `group_tunnels.py` | **Oui** | **Oui** | Génère `tunnels-logiques.json` |
| `map_matching_2.AppImage --prepare` | **Oui** | **Non** | Génère `mm/` |
| Instance ORS | **Non** | **Non** | Aucun besoin du service de routage |

La séquence auxiliaire ne nécessite donc pas qu’une instance ORS soit active. Elle peut fonctionner avec ORS actif ou arrêté. Un arrêt d’ORS avant la phase aux peut être choisi pour libérer des ressources, mais ce n’est pas une nécessité fonctionnelle et doit alors être explicitement décidé par l’orchestrateur.

### 7.4 Détail du script `hermes-prepare-aux.sh`

#### Étape A — contrôle des doublons

```bash
osmium fileinfo -e /srv/hermes/datasets/<dataset_id>/merged.osm.pbf
```

Si plusieurs versions du même objet sont détectées :

```bash
osmium time-filter --overwrite \
  -o /srv/hermes/datasets/<dataset_id>/merged_flat.osm.pbf \
  /srv/hermes/datasets/<dataset_id>/merged.osm.pbf \
  <timestamp>
```

Le fichier original est conservé temporairement dans `merged.osm.pbf.orig`.

#### Étape B — Communes

```bash
osmium tags-filter \
  /srv/hermes/datasets/<dataset_id>/merged.osm.pbf \
  r/boundary=administrative \
  -o /srv/hermes/datasets/<dataset_id>/_admin.osm.pbf \
  --overwrite

osmium export \
  /srv/hermes/datasets/<dataset_id>/_admin.osm.pbf \
  -f geojson \
  --geometry-types=polygon,multipolygon \
  -o /srv/hermes/datasets/<dataset_id>/communes.geojson.tmp \
  --overwrite
```

Sortie finale :

```text
/srv/hermes/datasets/<dataset_id>/communes.geojson
```

#### Étape C — Tunnels

```bash
osmium tags-filter \
  /srv/hermes/datasets/<dataset_id>/merged.osm.pbf \
  w/tunnel=yes,highway \
  -f opl \
  -o /srv/hermes/datasets/<dataset_id>/_tunnels.opl \
  --overwrite
```

> **SCRIPT PYTHON :** `/opt/hermes-api/scripts/group_tunnels.py`

```bash
python3 /opt/hermes-api/scripts/group_tunnels.py \
  /srv/hermes/datasets/<dataset_id>/_tunnels.opl \
  /srv/hermes/datasets/<dataset_id>/tunnels-logiques.json.tmp
```

Sortie finale :

```text
/srv/hermes/datasets/<dataset_id>/tunnels-logiques.json
```

#### Étape D — MM

> **BINAIRE :** `/opt/map-matching-2/map_matching_2.AppImage`

```bash
/opt/map-matching-2/map_matching_2.AppImage \
  --prepare \
  --file /srv/hermes/datasets/<dataset_id>/merged.osm.pbf \
  --output /srv/hermes/datasets/<dataset_id>/mm \
  --simplify osm-aware \
  --verbose
```

Sortie finale :

```text
/srv/hermes/datasets/<dataset_id>/mm/
```

### 7.5 Condition exacte de fin

Avec `skipMm=false` :

```text
preparing == false
AND lastError == null
AND communes.exists == true
AND tunnels.exists == true
AND mm.exists == true
```

Avec `skipMm=true` :

```text
preparing == false
AND lastError == null
AND communes.exists == true
AND tunnels.exists == true
```

> **Piège important** : `mm.exists=true` ne signifie pas que `map_matching_2 --prepare` est terminé. Le script crée `mm/` avant de lancer le binaire. Il faut attendre `preparing=false` et vérifier `lastError=null`.

### 7.6 Machine d’état des artefacts auxiliaires

```mermaid
stateDiagram-v2
    [*] --> Missing
    Missing --> Preparing: POST /aux/prepare
    Preparing --> Ready: script exit 0
    Ready --> Preparing: --force
    Preparing --> Failed: script exit != 0 ou timeout
    Failed --> Preparing: relancer avec force=true
    Ready --> Missing: suppression des fichiers
```

## 8. Séquence 3 — détection Communes

Cette séquence intervient après la création et n’est pas nécessaire pour produire le dataset.

```mermaid
sequenceDiagram
    autonumber
    participant App as Application M1
    participant A as hermes-api
    participant C as app/communes.py

    App->>A: POST /api/v1/communes/detect
    A->>C: get_commune_index(dataset_id)
    C->>C: Chargement de communes.geojson si nécessaire
    C->>C: Intersection Shapely avec les points
    C-->>A: passages
    A-->>App: réponse
```

### Processus strictement nécessaires

| Processus ou composant | Nécessaire ? | Remarque |
|---|---|---|
| `hermes-api.service` | **Oui** | Exécute aussi l’algorithme Shapely dans son propre processus |
| `communes.geojson` | **Oui** | Index spatial |
| Instance ORS | **Non** | La détection Communes ne l’appelle pas |
| `map_matching_2` | **Non** | Non utilisé par Communes |

**Aucun script shell ou binaire externe n’est appelé** pour la détection Communes. Le traitement est réalisé en Python dans `app/communes.py`.

## 9. Séquence 4 — détection Tunnels

Cette séquence intervient après la génération auxiliaire complète.

```mermaid
sequenceDiagram
    autonumber
    participant App as Application M1
    participant A as hermes-api
    participant T as app/tunnels.py
    participant MM as map_matching_2

    App->>A: POST /api/v1/tunnels/detect
    A->>T: get_tunnel_index(dataset_id)
    T->>T: Charger tunnels-logiques.json
    T->>MM: --match --input mm/ --tracks tracks.csv
    MM-->>T: matches.csv + candidates.csv
    T->>T: Filtrer les edge IDs et calculer startKm/endKm
    T-->>A: tunnels
    A-->>App: réponse
```

### Processus strictement nécessaires

| Processus ou composant | Nécessaire ? | Remarque |
|---|---|---|
| `hermes-api.service` | **Oui** | Expose et orchestre la détection |
| `tunnels-logiques.json` | **Oui** | Index des tunnels logiques |
| `mm/` | **Oui** | Réseau préparé pour le map matching |
| `/opt/map-matching-2/map_matching_2.AppImage --match` | **Oui** | Calcul synchrone, timeout 120 s |
| Instance ORS | **Non** | La détection Tunnels ne l’appelle pas |

## 10. Matrice consolidée API et cardinalité

| Séquence | Appel API | Cardinalité nominale |
|---|---|---:|
| Vérifier les régions | `GET /api/v1/regions` | 0 ou 1 |
| Ajouter une région absente | `POST /api/v1/regions` | 0 ou 1 |
| Suivre le téléchargement | `GET /api/v1/regions/downloads/{job_id}` | N |
| Vérifier ORS avant création | `GET /api/v1/instances` | 0 ou 1 |
| Créer le dataset | `POST /api/v1/datasets` | **1** |
| Suivre le dataset | `GET /api/v1/datasets/{id}` | **N** |
| Précontrôler les aux | `GET /api/v1/datasets/{id}/aux` | **1** |
| Lancer les aux | `POST /api/v1/datasets/{id}/aux/prepare` | **0 ou 1** |
| Suivre les aux | `GET /api/v1/datasets/{id}/aux` | **N** |
| Vérifier ORS après build | `GET /api/v1/instances` | **1** |
| Démarrer ORS si nécessaire | `POST /api/v1/instances/{id}/start` | 0 ou 1 |

`N` n’est pas une constante métier : il dépend de la durée du traitement et de l’intervalle de polling.

## 11. Algorithme recommandé pour l’orchestrateur

Le pseudo-code suivant résume la stratégie robuste :

```text
ensure_region_and_pbf()

active_before = GET /api/v1/instances
log(active_before)

response = POST /api/v1/datasets
if 409:
    GET /api/v1/datasets/{id}
    continuer si preparing=true
else:
    accepter uniquement 202/200

poll GET /api/v1/datasets/{id}:
    timeout si failed
    attendre ready

active_after_build = GET /api/v1/instances
if dataset attendu pour le routage:
    si absent:
        POST /api/v1/instances/{id}/start
        attendre health ready

aux = GET /api/v1/datasets/{id}/aux
if aux.preparing:
    poller aux jusqu'à preparing=false
    relire aux

if all_expected_aux_exist and lastError is null:
    terminer

response = POST /api/v1/datasets/{id}/aux/prepare
if 409 build ORS:
    retourner au polling dataset
if 409 aux déjà en cours:
    commencer directement le polling aux

poll GET /api/v1/datasets/{id}/aux:
    terminer si preparing=false
    échouer si lastError != null

vérifier les artefacts attendus
```

### Points de reprise

- Sur timeout réseau d’un **POST**, faire d’abord un `GET` d’état avant de retenter le POST.
- Ne jamais envoyer plusieurs `POST /aux/prepare` en parallèle.
- Après un échec auxiliaire, utiliser `force=true` pour éviter qu’un `mm/` partiellement créé soit considéré comme valide.
- Les builds de datasets et les préparations auxiliaires doivent être sérialisés par l’orchestrateur.

## 12. Polling, délais et timeouts

| Élément | Valeur ou politique |
|---|---|
| Poll health interne ORS | toutes les 3 s |
| Confirmations `ready` consécutives | 3 |
| Poll dataset proposé côté client | 5 à 30 s |
| Poll aux proposé côté client | 10 à 30 s |
| Timeout attente health ORS | `BUILD_TIMEOUT_S`, 2700 s par défaut |
| Timeout process des aux | `AUX_PREPARE_TIMEOUT_S`, 1800 s |
| Timeout map matching d’une trace | 120 s |
| Script d’installation Monaco | 180 essais × 10 s pour dataset et aux |

Le polling de l’orchestrateur ne remplace pas le health polling interne : le contrôleur l’utilise pour mettre le manifest à `ready`, tandis que l’orchestrateur observe le résultat via l’API.

## 13. Gestion des codes HTTP et des verrous

| Situation | Réponse | Action |
|---|---:|---|
| Dataset lancé | `202` | Poller `GET /datasets/{id}` |
| Build dataset déjà en cours | `409` | Identifier le manifest `preparing`, attendre |
| Dataset déjà existant | `409` | Vérifier son statut avant de décider |
| PBF manquant | `400` | Corriger le prérequis région |
| Limite régions/zones/zone | `400` | Corriger la requête |
| Dataset inconnu | `404` | Créer le dataset |
| Build dataset échoué | `200 + status=failed` | Lire `last_log_tail` |
| Aux lancées | `200` avec `status=preparing` | Poller `GET /aux` |
| Build ORS en cours lors du POST aux | `409` | Retourner au polling dataset |
| Aux déjà en cours | `409` | Poller `GET /aux` |
| Dataset aux inconnu | `404` | Créer le dataset avant |
| Aux échouées | `lastError != null` | Lire l’erreur et réessayer avec `force=true` |

Verrous à connaître :

| Verrou | Écrit par | Empêche |
|---|---|---|
| `/run/hermes-api/build.lock` | Tâche dataset | Suspension et lancement aux |
| `/run/hermes-api/aux-prepare.lock` | Tâche aux | Deux préparations aux simultanées |
| `/run/hermes-api/download.lock` | Job Geofabrik | Suspension pendant téléchargement |

## 14. Points d’attention pour le développement

1. **`POST /api/v1/datasets` est réellement asynchrone** : ne pas attendre `ready` dans la réponse du POST.
2. **`POST /aux/prepare` est également asynchrone**.
3. **Le endpoint aux actuel retourne généralement HTTP 200**, pas 202, même si la documentation mentionne 202.
4. **`preparing` aux est porté par un verrou global**, pas par un statut propre au dataset.
5. **Le POST aux ne doit pas être lancé immédiatement après le POST dataset** : attendre explicitement que le dataset soit `ready`.
6. **ORS actif ne signifie pas ORS prêt** : vérifier le health si le routage doit être utilisé.
7. **`GET /instances` doit être utilisé pour vérifier l’instance active**, et non des appels `systemctl` depuis l’orchestrateur.
8. **MM n’est pas nécessaire à Communes** et **ORS n’est nécessaire ni à Communes ni à Tunnels**.
9. **L’aux peut tourner avec une instance ORS active** ; son arrêt est une optimisation de ressources, pas une dépendance.
10. **Sans `mm/`, la détection Tunnels échouera avec 404**.

## 15. Checklist finale de l’orchestrateur

- [ ] Vérifier que `GET /api/v1/ping` répond.
- [ ] Vérifier que le PBF de chaque région existe.
- [ ] Lire `GET /api/v1/instances` avant la création si l’activité ORS doit être préservée.
- [ ] Envoyer un seul `POST /api/v1/datasets`.
- [ ] Poller `GET /api/v1/datasets/{id}` jusqu’à `ready` ou `failed`.
- [ ] Vérifier `GET /api/v1/instances` après le build.
- [ ] Ne pas dépendre du POST aux tant que le build ORS n’est pas terminé.
- [ ] Faire le précontrôle `GET /api/v1/datasets/{id}/aux`.
- [ ] Envoyer au plus un `POST /api/v1/datasets/{id}/aux/prepare`.
- [ ] Poller `GET /api/v1/datasets/{id}/aux` jusqu’à `preparing=false`.
- [ ] Exiger `lastError=null`.
- [ ] Vérifier `communes`, `tunnels` et, si demandé, `mm`.
- [ ] Considérer `mm.exists=true` insuffisant sans `preparing=false`.
- [ ] Sérialiser tous les builds et toutes les préparations auxiliaires.
- [ ] Utiliser `GET /api/v1/instances` pour décider si ORS doit être redémarré.
