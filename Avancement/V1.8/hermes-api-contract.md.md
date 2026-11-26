# Contrat d'interface — API hermes et réveil

> Version 1.8 — 7 novembre 2026
> Fichier : ~/notes/hermes-api-contract.md
> Référence : ref_tech.md v1.8, plan_action.md v1.8, hermes.md v1.8
> Public : app M1 (Mac), PC Windows, app admin, scripts de test

Ce document définit l'interface entre l'application cliente (Mac M1 /
PC Windows), l'app admin, et le serveur `hermes`.

**Changements v1.8** (par rapport à v1.7) — implémentation des décisions
T50–T56 (étape D) :

- `GET /geofabrik/regions` : **enveloppe** `{fetched_at, regions: [...]}`
  (E6), **11 champs** par région (E1–E4), **state à 4 valeurs** (E3),
  `?refresh=true` (E5), `size`/`last_update` obtenus par HEAD lazy (E7).
- `GET /api/v1/regions` : ajout de `geofabrik_id` et `updated_at` (E13).
- `POST /api/v1/regions` : validation `id` = `^[a-zA-Z0-9_-]+$` + normalisation
  lowercase (E9/C2), `Lock` asyncio anti-race (C3).
- `PUT /api/v1/regions/{id}` : `affected_datasets` = `[{id, status, stale}]`
  (E15), `bbox` recalculée (E16).
- `POST /api/v1/datasets` : XOR neutre (messages support), 3 limites T53,
  pas de mode `bbox`.
- `GET /datasets` et `GET /datasets/{id}` : `stale` calculé (T55), mode `zones`
  → `stale=false` (Q5.2).
- Auth admin : `X-Admin-Token` (header), UI web utilise `localStorage` (E17).
- **Nouveau §11** : UI admin (E17–E18).
- Correctifs UI implémentation : `id` local dans le bouton « Mettre à jour »
  (C4), `disabled` anti double-clic.
- Amendements v1.8 : E1–E18 + C1–C4.

**Changements v1.7** (par rapport à v1.6) :
- `POST /datasets` : suppression du mode `bbox`, ajout du mode `zones`
  (T50, T52). Payload = `regions` XOR `zones`.
- Nouveaux endpoints CRUD `/polygons` (T54).
- Nouveaux endpoints admin `/regions` (T55) et `/geofabrik/regions`
  (T56).
- Authentification admin par token `X-Admin-Token` (T55).
- Champ `stale` dans `GET /datasets` (T55).
- Section « Validation géométrique des polygones » (§8).
- Section « Limites de construction » (T53, §10).
- Section « Codes d'erreur HTTP » étendue.
- Accents corrigés sur `GET /regions`.

**Changements v1.6** (par rapport à v1.5) :
- Découpage des itinéraires côté M1 (T47).
- Note `maximum_distance = 100 km` conservée comme garde-fou.
- Note « ORS non redémarré après veille ».
- Note « reprise ORS post-restart ~70 s » (T46).
- Codes HTTP exacts, statuts de dataset, cycle de vie complet type.

---

## 1. API Contrôleur (port 9000)

- URL de base (LAN ou ZeroTier) : `http://10.15.58.131:9000/api/v1`
- Format : JSON
- Préfixe : `/api/v1` (obligatoire)
- Pas d'authentification pour les endpoints M1 (réseau ZeroTier privé)
- Authentification admin : header `X-Admin-Token` (voir §9)

### 1.1 Keep-alive et Ping

**`GET /ping`**

- Réponse : `200` + `{"status": "ok"}`
- Rôle : signaler au serveur que l'application est ouverte (toutes les
  30 secondes). Empêche la mise en veille automatique.
- Recommandé tant que l'app M1 est ouverte.

```bash
curl -s http://10.15.58.131:9000/api/v1/ping
# {"status":"ok"}
```

### 1.2 Gestion des Datasets

#### `GET /datasets`

- Réponse : `200` + tableau JSON de manifest(s)
- Champs : `id`, `regions`, `zones`, `created_at`, `status`,
  `size_bytes`, `ors_version`, `last_log_tail` (si `failed`),
  `stale` (booléen, T55, implémenté v1.8)

Exemple :
```json
[
  {
    "id": "provence-alpes-cote-dazur",
    "regions": ["provence-alpes-cote-dazur"],
    "zones": null,
    "created_at": "2026-11-04T16:27:00+00:00",
    "status": "ready",
    "size_bytes": 1748992918,
    "ors_version": "9.9.0",
    "stale": false
  }
]
```

- `stale: true` : au moins une région du dataset a été mise à jour
  (via `PUT /regions/{id}`) après sa création, OU une région du dataset
  n'existe plus dans `regions.json` (supprimée via `DELETE /regions/{id}`).
  La reconstruction est à la charge du client (voir §4, cycle de vie).
- **Mode `zones`** (Q5.2, v1.8) : `stale=false` toujours (pas d'info
  fiable sur les régions sous-jacentes utilisées pour le clipping).
  Reconstruction déclenchée par le client quand il le souhaite.

#### `GET /datasets/{id}`

- Réponse : `200` + manifest, ou `404` si dataset introuvable
- Si `status: "failed"`, `last_log_tail` contient les 50 dernières
  lignes utiles (log contrôleur + journal ORS)
- Inclut `stale` (même calcul que `GET /datasets`)

#### `POST /datasets`

Lance la préparation d'un dataset en arrière-plan.

**Payload** (XOR strict, T52 — le mode `bbox` est supprimé) :

Mode `regions` (merge des PBF entiers) :
```json
{"name": "mon-dataset", "regions": ["provence-alpes-cote-dazur", "italy-nord-ovest"]}
```

Mode `zones` (clipping osmium, T50) :
```json
{"name": "mon-dataset", "zones": ["ma-zone-nice", "ma-zone-marseille"]}
```

- `name` : optionnel, max 64 chars, regex `^[a-zA-Z0-9_-]+$`
  (si absent, généré `ds-<timestamp>-<slug>`)
- `regions` : liste de clés de `regions.json`
- `zones` : liste d'IDs de polygones custom (créés via `POST /polygons`)
- **Pas de mixte `regions` + `zones`** (T52)
- **Pas de `bbox`** (T52)

**Réponses :**

| HTTP | Cas | Corps |
|---|---|---|
| `202` | Accepté, build lancé | `{"id": "...", "status": "preparing"}` |
| `400` | Payload invalide, PBF manquant, zone manquante, limite dépassée (T53), XOR violé | `{"detail": "..."}` |
| `409` | Un build est déjà en cours | `{"detail": "build déjà en cours: <id>"}` |

**Messages d'erreur neutres + support (Q2.1 ter, v1.8)** :

Le handler `create_dataset` vérifie le XOR **avant** d'appeler les résolveurs.
Les messages ont deux parties : fait factuel + invitation support.

| Cas | `detail` |
|---|---|
| `{}` ou `{"name":"x"}` | `"Aucun périmètre fourni (ni région ni zone). Si vous venez de sélectionner un périmètre dans l'application, un problème inattendu est survenu : réessayez, puis signalez-le au support."` |
| `{"regions": []}` seul | `"La liste des régions est vide. Si vous venez de sélectionner une région dans l'application, un problème inattendu est survenu : réessayez, puis signalez-le au support."` |
| `{"zones": []}` seul | `"La liste des zones est vide. Si vous venez de sélectionner une zone dans l'application, un problème inattendu est survenu : réessayez, puis signalez-le au support."` |
| `{"regions": [...], "zones": [...]}` (les deux non vides) | `"Régions et zones ne peuvent pas être fournies ensemble. Si vous n'avez sélectionné qu'un seul type de périmètre dans l'application, un problème inattendu est survenu : réessayez, puis signalez-le au support."` |

Les `[]` seuls sont traités comme « absent » (Q2.1 bis) : `{"regions": ["paca"], "zones": []}` → mode `regions`, `zones` ignoré.

**Limites** (T53, voir §10) : nombre de régions, surface totale,
nombre de zones. Dépassement → `400` avec messages factuels :
- `"trop de zones: N (max M)"`
- `"trop de régions: N (max M)"`
- `"surface totale N km² (max M km²)"`

**Durée** :
- mode `regions` : ~12 min (1 région) à ~26 min (2 régions, 2 profils).
  Mesuré jusqu'à ~9 min sur système chaud (rebuild PACA D.6).
- mode `zones` : quelques secondes à quelques minutes (clipping
  osmium + build ORS sur dataset réduit). Mesuré ~80 s pour Nice+Monaco.

**Le client DOIT interroger `GET /datasets/{id}` pour suivre
l'avancement.** Un POST réussi n'indique que le démarrage, pas la
fin.

#### `DELETE /datasets/{id}`

- Stoppe l'instance ORS si elle tourne, supprime le dataset
- Réponse : `204` ou `404`
- **Précaution** : supprime graphes et caches d'élévation

### 1.3 Régions (M1, lecture seule)

#### `GET /regions`

Liste les régions indexées dans `regions.json`, avec leur contour
GeoJSON (T48).

- Réponse : `200` + tableau JSON

Exemple :
```json
[
  {
    "id": "provence-alpes-cote-dazur",
    "bbox": [4.144746, 42.31539, 7.748528, 45.12887],
    "has_poly": true,
    "geojson": {
      "type": "Polygon",
      "coordinates": [[[7.729716, 43.48231], [7.555371, 43.48099], ...]]
    },
    "geofabrik_id": "europe/france/provence-alpes-cote-d-azur",
    "updated_at": "2026-11-06T21:04:41Z"
  },
  {
    "id": "monaco",
    "bbox": [7.408583, 43.48382, 7.595671, 43.75293],
    "has_poly": true,
    "geojson": {...},
    "geofabrik_id": "europe/monaco",
    "updated_at": "2026-11-07T10:30:33Z"
  }
]
```

- `has_poly` : `true` si un fichier `.poly` a été trouvé et converti,
  `false` si fallback sur `bbox` (rectangle)
- `geojson` : objet `Polygon` standard (lon/lat WGS84)
- `geofabrik_id` : **ajout v1.8** (E13), identifiant Geofabrik complet
  (`null` si migration non faite)
- `updated_at` : **ajout v1.8** (E13), timestamp ISO 8601 UTC de la
  dernière mise à jour locale (POST/PUT `/regions`). `null` si inconnu.
- Utilisation M1 : affichage des régions sur la carte (peut ignorer
  `geofabrik_id` et `updated_at`, non-breaking)

### 1.4 Polygones custom (CRUD, T54)

Les polygones custom sont stockés côté serveur dans
`/srv/hermes/polygons/` (T51). Ils servent au mode `zones` de
`POST /datasets`.

#### `GET /polygons`

- Réponse : `200` + tableau JSON de polygones complets
- Chaque polygone contient tous ses champs (pas de version allégée) :
  `id`, `name`, `description`, `color`, `geometry`, `bbox`,
  `created_at`, `updated_at`, `revision`

Exemple :
```json
[
  {
    "id": "ma-zone-nice",
    "name": "Zone Nice - Col de Turini",
    "description": "Zone tampon autour de la trace",
    "color": "#3b82f6",
    "geometry": {"type": "Polygon", "coordinates": [[...]]},
    "bbox": [7.20, 43.65, 7.40, 43.80],
    "created_at": "2026-11-06T10:30:00Z",
    "updated_at": "2026-11-06T10:30:00Z",
    "revision": 1
  }
]
```

- Pas de filtre (T54) : M1 filtre côté client
- Pas de pagination (T54)

#### `GET /polygons/{id}`

- Réponse : `200` + objet complet, ou `404`
- `400` si id invalide (regex)
- `403` si permissions insuffisantes (cas rare)

#### `POST /polygons`

Crée un polygone. L'`id` est fourni par le client (T54).

**Payload :**
```json
{
  "id": "ma-zone-nice",
  "name": "Zone Nice",
  "description": "optionnel",
  "color": "#3b82f6",
  "geometry": {"type": "Polygon", "coordinates": [[[7.26,43.71],[7.28,43.71],[7.28,43.73],[7.26,43.73],[7.26,43.71]]]}
}
```

**Validation** (voir §8) :
- `id` : regex `^[a-zA-Z0-9_-]+$`, 1-64 chars, `index` réservé
- `geometry` : `Polygon` uniquement, 1000 sommets max, auto-fermeture,
  arrondi serveur à 5 décimales

**Réponses :**

| HTTP | Cas | Corps |
|---|---|---|
| `201` | Créé | objet complet |
| `400` | `id` invalide, `geometry` invalide | `{"detail": "..."}` |
| `409` | `id` déjà utilisé | `{"detail": "polygone existe déjà: <id>"}` |

#### `PUT /polygons/{id}`

Remplacement complet (pas de `PATCH`, T54). Le client envoie
`name`, `description?`, `color?`, `geometry`. Le serveur recalcule
`bbox`, incrémente `revision`, met à jour `updated_at`.

**Payload :**
```json
{
  "name": "Zone Nice v2",
  "geometry": {"type": "Polygon", "coordinates": [[...]]}
}
```

- Champs modifiables : `name`, `description`, `color`, `geometry`
- Champs ignorés : `id`, `created_at`, `bbox`, `revision` (calculés
  serveur). Un `id` fourni dans le corps est **ignoré silencieusement**
  (Q4.2 v1.7, confirmé D.2).
- Remplacement complet : `description` et `color` absents → remis à
  `null` (Q8 du contrat v1.7).

**Réponses :**

| HTTP | Cas | Corps |
|---|---|---|
| `200` | Modifié | objet complet mis à jour |
| `400` | Payload invalide | `{"detail": "..."}` |
| `404` | Polygone introuvable | `{"detail": "polygone introuvable"}` |

#### `DELETE /polygons/{id}`

- Réponse : `204` ou `404`
- `400` si id invalide
- **Précaution** : si un dataset a été créé avec ce polygone, il
  reste fonctionnel (son `merged.osm.pbf` est déjà clippé). Seul le
  polygone lui-même est supprimé.

### 1.5 Instances ORS

#### `GET /instances`

- Réponse : `200` + tableau d'instances actives

```json
[{"id": "provence-alpes-cote-dazur", "status": "active"}]
```

#### `POST /instances/{id}/start`

- Démarre ORS pour le dataset spécifié
- Réponse : `200` + `{"id": "...", "status": "starting"}`, `404` si
  dataset introuvable, `409` si `ors-config.yml` manquant
- `status: "starting"` ≠ `ready`. Polling `GET /ors/v2/health` requis.
- Délai : ~15 s (1 profil) à ~70 s (2 profils, T46)

#### `POST /instances/{id}/stop`

- Arrête ORS
- Réponse : `200` + `{"id": "...", "status": "stopped"}`, ou `404`
- Après stop, nouveau `start` recharge le graphe (15–70 s)

### 1.6 Admin — Régions (T55)

**Tous les endpoints de cette section nécessitent le header
`X-Admin-Token`** (voir §9).

#### `POST /regions`

Ajoute une région depuis le catalogue Geofabrik. Télécharge le PBF +
le `.poly`, valide, place dans `/srv/hermes/pbf/`, met à jour
`regions.json`.

**Payload :**
```json
{"id": "monaco", "geofabrik_id": "europe/monaco"}
```

- `id` : validation `^[a-zA-Z0-9_-]+$`, 1-64 chars, `regions` et `index`
  réservés, **normalisation lowercase automatique** (E9, C2) : `"Monaco"`
  → `"monaco"`
- `geofabrik_id` : identifiant Geofabrik complet (path), ex.
  `europe/france/provence-alpes-cote-d-azur`

**Pipeline serveur :**
1. Valide `id` (lowercase)
2. Vérifie que `id` n'existe pas déjà (`409`)
3. Cherche `geofabrik_id` dans le catalogue Geofabrik (404 interne si absent → `400`)
4. Télécharge le PBF (streaming, whitelist `GEOFABRIK_BASE_URL`,
   taille max 5 Go, timeout 600 s)
5. Valide `osmium fileinfo`
6. Tente le `.poly` (construction manuelle de l'URL, best-effort,
   fallback `has_poly=false` si 404)
7. Écriture atomique des fichiers + `regions.json`
8. **Lock asyncio** : sérialise les POST/PUT (C3, anti double-clic)

**Réponses :**

| HTTP | Cas | Corps |
|---|---|---|
| `201` | Ajoutée | `{"id": "...", "size_bytes": ..., "updated_at": "..."}` |
| `400` | Payload invalide, URL non whitelistée, PBF invalide, id réservé, région Geofabrik inconnue | `{"detail": "..."}` |
| `401` | Token absent ou invalide | `{"detail": "X-Admin-Token absent ou invalide"}` |
| `409` | Build en cours, ou région déjà existante | `{"detail": "..."}` |
| `500` | `ADMIN_TOKEN` non configuré côté serveur | `{"detail": "ADMIN_TOKEN non configuré côté serveur"}` |
| `507` | Disque plein | `{"detail": "..."}` |

- Whitelist : URLs commençant par `GEOFABRIK_BASE_URL` (T56)
- Taille max : 5 Go
- Timeout : 10 min

**Path traversal** (E14) : un id contenant `/` est bloqué **au niveau du
router HTTP** (404, résolution URL) **et** par `validate_region_id` (400).
Défense en profondeur.

#### `PUT /regions/{id}`

Met à jour une région existante (re-téléchargement du PBF + poly).

- Réponse : `200` + `{"id": "...", "updated_at": "...", "affected_datasets": [...]}`
- `affected_datasets` : liste des datasets qui utilisent cette région
  (parcours des `manifest.json`). Format (E15, Q5.1b) :
  ```json
  [
    {"id": "provence-alpes-cote-dazur", "status": "ready", "stale": true}
  ]
  ```
  Permet à l'admin de signaler aux utilisateurs que leur dataset est
  `stale`.
- **Ne reconstruit PAS les datasets existants** (responsabilité
  utilisateur)
- `404` si région introuvable, `400` si id invalide ou `geofabrik_id`
  manquant, `409` si build en cours
- **Lock asyncio** (C3) : sérialise avec `POST /regions`
- `bbox` recalculée depuis la `geometry` Geofabrik (E16)

#### `DELETE /regions/{id}`

- Supprime les fichiers `.pbf` et `.poly` et l'entrée dans `regions.json`
- Réponse : `204` ou `404`
- `400` si id invalide
- **N'échoue pas** si des datasets existants utilisent encore cette
  région (leur `merged.osm.pbf` reste intact). Les datasets
  deviennent `stale: true` (région absente de `regions.json`) mais
  restent fonctionnels.

### 1.7 Admin — Catalogue Geofabrik (T55, T56)

**Tous les endpoints de cette section nécessitent `X-Admin-Token`.**

#### `GET /geofabrik/regions`

Renvoie le catalogue Geofabrik enrichi. Cache local 7 jours.

**Paramètres :**
- `refresh` (query, bool, défaut `false`) : force le re-téléchargement
  du catalogue (E5)

**Réponse : enveloppe** (E6, **rupture vs v1.7 qui retournait un tableau**) :

```json
{
  "fetched_at": "2026-11-06T20:16:08Z",
  "regions": [
    {
      "id": "europe/monaco",
      "name": "Monaco",
      "parent": "europe",
      "path": ["europe", "monaco"],
      "level": 2,
      "size": 707098,
      "last_update": "2026-11-05T16:43:47Z",
      "already_added": true,
      "state": "stale",
      "age_days": 1,
      "geometry": {"type": "MultiPolygon", "coordinates": [[...]]}
    },
    {
      "id": "europe/france/provence-alpes-cote-d-azur",
      "name": "Provence Alpes-Cote-d'Azur",
      "parent": "europe/france",
      "path": ["europe", "france", "provence-alpes-cote-d-azur"],
      "level": 3,
      "size": 391496840,
      "last_update": "2026-11-05T18:08:41Z",
      "already_added": true,
      "state": "stale",
      "age_days": 2,
      "geometry": {"type": "MultiPolygon", "coordinates": [[...]]}
    },
    {
      "id": "europe/italy/nord-ovest",
      "name": "Nord-Ovest",
      "parent": "europe/italy",
      "path": ["europe", "italy", "nord-ovest"],
      "level": 3,
      "size": 594760218,
      "last_update": "2026-11-05T20:11:36Z",
      "already_added": true,
      "state": "stale",
      "age_days": 1,
      "geometry": {...}
    },
    {
      "id": "europe/andorra",
      "name": "Andorra",
      "parent": "europe",
      "path": ["europe", "andorra"],
      "level": 2,
      "size": 3508150,
      "last_update": "2026-11-05T15:30:12Z",
      "already_added": false,
      "state": "absent",
      "age_days": null,
      "geometry": {...}
    }
  ]
}
```

**Champs par région (11, E1–E4) :**

| Champ | Type | Sens |
|---|---|---|
| `id` | str | path complet (`europe/france/provence-...`), reconstruit via parent |
| `name` | str | nom lisible |
| `parent` | str | path complet du parent (`europe/france`), `null` si racine |
| `path` | list[str] | segments (`["europe","france","provence-..."]`), pour construire un arbre UI |
| `level` | int | `1`=continent, `2`=pays, `3`=région (`len(path)`) |
| `size` | int \| null | taille PBF en octets (HEAD lazy, `null` si échec) |
| `last_update` | str \| null | ISO 8601 UTC de dernière MAJ Geofabrik (HEAD lazy, `null` si échec) |
| `already_added` | bool | `true` si `id` présent dans `regions.json` (via `geofabrik_id`) |
| `state` | str | `absent` / `current` / `stale` / `old` (voir table ci-dessous) |
| `age_days` | int \| null | jours depuis `updated_at` local (`null` si `absent`) |
| `geometry` | object | GeoJSON `MultiPolygon` (catalogue source, pour carte) |

**Logique `state` (E3, priorité `stale` > `old` > `current`) :**

| `state` | Condition | Couleur UI |
|---|---|---|
| `absent` | pas dans `regions.json` | rouge |
| `stale` | présent + Geofabrik a publié une version plus récente (`last_update > updated_at`), **indépendant de l'âge** | vert-jaune |
| `old` | présent + pas de MAJ Geofabrik + `age_days >= 60` (2 mois) | orange |
| `current` | présent + pas de MAJ Geofabrik + `age_days < 60` | vert |

**`size` et `last_update` (E7)** : le catalogue Geofabrik `index-v1.json`
ne contient **pas** ces champs. Le serveur les obtient par **HEAD** sur
l'URL PBF (ou GET `Range: bytes=0-0` en fallback), **uniquement pour
les régions déjà ajoutées** (`already_added=true`) — typiquement 2 à 5
requêtes, coût négligeable. En cas d'échec réseau, `size` et
`last_update` restent `null` (état limité à `current` ou `old`).

**Cache** :
- Fichier : `/srv/hermes/pbf/geofabrik_catalog.json`
- TTL : **7 jours** (`GEOFABRIK_CATALOG_URL` refetch automatique)
- `?refresh=true` force le re-fetch
- Si Geofabrik inaccessible + cache existant (même périmé) : cache
  servi + warning log
- Si Geofabrik inaccessible + pas de cache : `503`
- `fetched_at` : timestamp du dernier fetch réussi

**Filtrage** : uniquement les entrées avec `urls.pbf` **et** `geometry`
présentes (exclut les continents sans PBF téléchargeable).

**Usage UI admin** : arbre dépliable par `path` (continent → pays →
région), survol/clic affiche `geometry` sur carte Leaflet, couleurs
selon `state`, boutons « Ajouter » (state=absent) ou « Mettre à jour »
(state=current/stale/old).

---

## 2. API ORS (port 8002)

- URL de base (LAN ou ZeroTier) : `http://10.15.58.131:8002/ors/v2`
- Format : JSON
- Profils actifs : **`driving-car`**, **`cycling-road`** (T36)

### 2.1 Health check

**`GET /ors/v2/health`**

- Réponse : `200` + `{"status": "ready"}`, ou `503` + `{"status": "not ready"}`
- À utiliser après chaque `POST /instances/{id}/start` ou après un
  redémarrage serveur

### 2.2 Calcul d'itinéraire

**`POST /ors/v2/directions/{profile}/geojson`**

- Profils : `driving-car`, `cycling-road`
- **Limite** : distance à vol d'oiseau entre les waypoints **≤ 100 km**
  (code 2004 au-delà). Voir T47 ci-dessous.

**Payload :**

```json
{
  "coordinates": [[lon1, lat1], [lon2, lat2]],
  "elevation": true,
  "instructions": true,
  "geometry_simplify": false
}
```

- `coordinates` : 2 à 50 waypoints `[lon, lat]` (WGS84)
- `elevation` : `true` → coordonnées 3D
- `instructions` : `true` → segments + steps
- `geometry_simplify` : `false` → tous les points

**Réponse :**

- `200` + GeoJSON `FeatureCollection`
- `400` + `{"error": {"code": 2004, ...}}` si route > 100 km
- `404` + `{"error": {"code": 2010, ...}}` si waypoint hors du réseau routable (rayon 400 m)
- `503` si ORS pas `ready`

**Champs exploités par M1 :**

| Champ | Signification |
|---|---|
| `features[0].geometry.coordinates` | `[[lon, lat, ele], ...]` |
| `features[0].properties.ascent` | Dénivelé positif (m) |
| `features[0].properties.descent` | Dénivelé négatif (m) |
| `features[0].properties.summary.distance` | Distance (m) |
| `features[0].properties.summary.duration` | Durée (s) |
| `features[0].properties.segments[].steps[]` | Guidage (optionnel) |

### 2.3 Découpage des itinéraires (T47)

**L'app M1 découpe systématiquement tout itinéraire en segments
de ≤ 50 km entre waypoints consécutifs.**

Règles :
- Distance mesurée à vol d'oiseau (Haversine)
- Si > 50 km : insérer un waypoint intermédiaire (interpolation
  géodésique) jusqu'à ce que tous les segments soient ≤ 50 km
- Les waypoints intermédiaires ne sont pas affichés dans l'UI
- Concaténation finale : distance, durée, ascent/descent, coordonnées
  (supprimer le doublon aux jonctions)

**Garde-fou ORS** (`maximum_distance = 100 km`, inchangé) : un
segment > 100 km (bug de découpage) renvoie `code 2004`.

---

## 3. Réveil à distance (Wake-on-LAN)

Le serveur se met en veille après **15 minutes** d'inactivité.

- **Mécanisme** : paquet UDP (port 9) vers l'IP publique de la box FAI
- **IP cible** : `87.91.31.205` (Box FAI Bouygues)
- **MAC cible** : `68:5b:35:a8:5c:65` (interface `enp1s0f0`)
- **Format** : 6 octets `0xFF` + 16 répétitions de la MAC

**Exemple Python :**

```python
import socket
mac = bytes.fromhex("685b35a85c65")
pkt = b"\xff" * 6 + mac * 16
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
for _ in range(3):
    s.sendto(pkt, ("87.91.31.205", 9))
s.close()
```

**Recommandation** : 3 trames (espacées de 1 s). Attendre ~50 s
(phase 4) à ~2 min (phase 5, mesuré 1min52s). Le client doit
réessayer `GET /ping` en boucle (timeout global 3 min).

---

## 4. Cycle de vie complet type

```
┌─ App M1 ouverte ──────────────────────────────────────────────┐
│                                                                │
│ 1. GET /api/v1/ping (toutes les 30 s)                         │
│                                                                │
│ 2. [Affichage carte, optionnel]                                │
│    GET /api/v1/regions                                        │
│    GET /api/v1/polygons                                       │
│                                                                │
│ 3. [Création zone custom, optionnel]                          │
│    POST /api/v1/polygons {id, name, geometry}                 │
│    → 201 objet complet                                        │
│                                                                │
│ 4. POST /api/v1/datasets {name, regions} OU {name, zones}    │
│    → 202 {"id":"...","status":"preparing"}                    │
│                                                                │
│ 5. GET  /api/v1/datasets/{id} (polling 30 s)                 │
│    → preparing → ready (ou failed + last_log_tail)           │
│                                                                │
│ 6. POST /api/v1/instances/{id}/start                          │
│    → 200 starting                                             │
│                                                                │
│ 7. GET  /ors/v2/health (polling 3 s)                         │
│    → 503 → 200 ready (~15-70 s)                               │
│                                                                │
│ 8. [Pour chaque segment ≤ 50 km, T47]                         │
│    POST /ors/v2/directions/{profile}/geojson                  │
│                                                                │
│ 9. [Concaténation côté M1]                                     │
│                                                                │
│ 10. POST /api/v1/instances/{id}/stop                          │
│     → 200 stopped                                              │
│                                                                │
└────────────────────────────────────────────────────────────────┘

┌─ App admin ───────────────────────────────────────────────────┐
│                                                                │
│ 1. [Ouvrir UI] http://10.15.58.131:9000/admin/               │
│    - Saisir token si localStorage vide                        │
│    - Menu : Régions / Catalogue Geofabrik                     │
│                                                                │
│ 2. [Catalogue] /admin/geofabrik                               │
│    → arbre + carte, couleurs state, boutons Ajouter/MAJ      │
│                                                                │
│ 3. [Ajouter une région]                                       │
│    POST /api/v1/regions {id, geofabrik_id}                    │
│    → 201, téléchargement + ajout automatique                  │
│                                                                │
│ 4. [Mettre à jour]                                            │
│    PUT /api/v1/regions/{id}                                   │
│    → 200, affected_datasets retournés                         │
│                                                                │
│ 5. [Supprimer]                                                │
│    DELETE /api/v1/regions/{id}                                │
│    → 204, datasets stale=true                                 │
│                                                                │
└────────────────────────────────────────────────────────────────┘

┌─ Si l'utilisateur ferme l'app M1 ──────────────────────────────┐
│ Après 15 min sans ping → veille auto (S3)                     │
│ Réveil : WoL UDP/9, puis GET /ping en boucle                  │
│ Si ORS était stoppé avant veille → reste stoppé (refaire      │
│ POST /instances/{id}/start)                                    │
└────────────────────────────────────────────────────────────────┘
```

**Notes importantes :**

- **ORS non redémarré après veille** : S3 préserve l'état. Si instance
  `active` avant veille → toujours `active` (health ready en 10-30 s
  après réveil). Si `stopped` → reste `stopped`.
- **API toujours active après veille** : systemd relance, ~5-10 s.
- **Redémarrage ORS** : 15-70 s selon dataset. Utiliser
  `GET /ors/v2/health`, pas un timer fixe.
- **Dataset `stale`** : si `stale: true` dans `GET /datasets`, une
  région a été mise à jour ou supprimée après la création. Reconstruire
  avec `POST /datasets` si on veut bénéficier des nouvelles données.
- **Dataset `zones` et stale** (v1.8) : `stale=false` toujours pour les
  datasets mode `zones`, car le manifest ne stocke pas les régions
  sous-jacentes utilisées pour le clipping. Le client peut reconstruire
  à la demande (build rapide, ~1-3 min).

---

## 5. Statuts de dataset (référence)

| Statut | Signification | Actions client |
|---|---|---|
| `preparing` | Build en cours | Polling `GET /datasets/{id}` toutes les 30 s |
| `ready` | Graphe chargé, ORS prêt | `POST /instances/{id}/start` si pas déjà fait |
| `failed` | Build échoué | Lire `last_log_tail`, corriger, relancer ou supprimer |

**Champ `stale`** (indépendant du statut) : `true` si une région a
été mise à jour ou supprimée depuis la création du dataset.
Reconstruire si on veut bénéficier des nouvelles données.

- **Mode `regions`** : `stale` calculé selon `regions.json`
- **Mode `zones`** (v1.8) : `stale=false` par design

---

## 6. Codes d'erreur HTTP et ORS

### Codes HTTP (API contrôleur)

| Code | Signification | Causes fréquentes |
|---|---|---|
| `200` | OK | — |
| `201` | Créé | POST /polygons, POST /regions |
| `202` | Accepté | POST /datasets (build lancé) |
| `204` | Supprimé | DELETE /datasets, /polygons, /regions |
| `400` | Requête invalide | Payload mal formé, XOR violé, géométrie invalide, limite dépassée, id invalide, PBF invalide |
| `401` | Non autorisé | X-Admin-Token absent ou invalide (endpoints admin) |
| `404` | Introuvable | Dataset, polygone, région inexistants |
| `409` | Conflit | Build en cours, id déjà utilisé, `ors-config.yml` manquant |
| `500` | Erreur serveur | `ADMIN_TOKEN` non configuré |
| `503` | Service indisponible | Catalogue Geofabrik inaccessible + cache absent |
| `507` | Stockage insuffisant | Disque plein (POST/PUT /regions) |

### Codes d'erreur ORS

| Code | Message | Cause | Action |
|---|---|---|---|
| `2004` | `Request parameters exceed the server configuration limits` | Route > 100 km à vol d'oiseau | Découper en segments ≤ 50 km (T47) |
| `2010` | `Could not find routable point within a radius of 400m` | Waypoint hors réseau routable | Choisir un point plus proche d'une route ; vérifier que le point est dans le dataset chargé |
| `2099` | `Unable to compute route` | Pas de connexion | Vérifier les coordonnées |

### Messages d'erreur admin (v1.8)

- `401` : `{"detail":"X-Admin-Token absent ou invalide"}` (fixe)
- `500` : `{"detail":"ADMIN_TOKEN non configuré côté serveur"}` (fixe)
- `409` : `{"detail":"build déjà en cours: <id>"}` ou `{"detail":"région existe déjà: <id>"}`

---

## 7. Contraintes de robustesse côté client

- **Toujours** `GET /ping` toutes les 30 s tant que l'app est ouverte
- **Toujours** poller `GET /datasets/{id}` jusqu'à `ready` ou `failed`
- **Toujours** poller `GET /ors/v2/health` après un `start`
- **Toujours** vérifier `features[0].geometry.coordinates` avant
  affichage (parfois vide si route invalide)
- **Toujours** découper les itinéraires en segments ≤ 50 km (T47)
- **Toujours** gérer les codes d'erreur ORS explicitement (2004, 2010, 2099)
- **Toujours** gérer `stale: true` dans `GET /datasets` (avertir
  l'utilisateur)
- **Toujours** vérifier `already_added` avant `POST /regions` (app admin)
- **UI admin** (v1.8) : le token est dans `localStorage`, ne doit
  jamais être loggé côté client

---

## 8. Validation géométrique des polygones

Règles appliquées par `hermes-api` à `POST /polygons` et
`PUT /polygons/{id}` (T54) :

| Règle | Valeur |
|---|---|
| Type | `Polygon` uniquement (pas de `MultiPolygon`, pas de trous) |
| Fermeture | Auto-fermeture silencieuse si 1er ≠ dernier point |
| Sens | Horaire ou anti-horaire (libre) |
| Sommets | Max 1000 (après auto-fermeture) |
| Précision | Arrondi serveur à 5 décimales (~1 m) |
| Coordonnées | WGS84 (lon/lat), ordre lon-lat, bornes ±180 / ±90 |
| `id` | Regex `^[a-zA-Z0-9_-]+$`, 1-64 chars, `index` réservé |
| `name` | Non vide après strip, ≤ 200 caractères |
| `description` | ≤ 2000 caractères (optionnel) |
| `color` | `^#[0-9a-fA-F]{6}$` si fourni (optionnel) |

**Aire du polygone** (v1.8) : `polygons.polygon_area_km2(geometry)`
calcule une aire approximative par Shoelace + correction `cos(lat)`
moyenne. Précision < 0.1 % pour zones < 100 km de côté. Utilisée pour
valider `MAX_DATASET_AREA_KM2` (T53). **Pas exposée dans l'API** —
c'est un garde-fou interne.

**Raison du choix `Polygon` uniquement** : cohérent avec la
décision T52 (pas de mixte). Pour plusieurs zones disjointes,
créer plusieurs polygones et les référencer dans `zones: [...]`.

---

## 9. Authentification admin

Les endpoints admin (`/regions` POST/PUT/DELETE, `/geofabrik/regions`)
exigent un header `X-Admin-Token` (T55).

- **Token stocké** : `/etc/hermes/hermes.conf` (`ADMIN_TOKEN=...`)
- **Permissions** (T57-A, v1.8) : fichier `root:hermes-api 640`
  - root (owner) et hermes-api (group) peuvent lire
  - ors ne peut pas lire directement (systemd lit le fichier en root
    via `EnvironmentFile=`)
- **Génération** : `openssl rand -hex 32` à l'installation
- **Transmission** : header HTTP `X-Admin-Token: <valeur>`
- **Erreur si absent ou invalide** : `401 Unauthorized`
  `{"detail":"X-Admin-Token absent ou invalide"}`
- **Comparaison** : `hmac.compare_digest` (temps constant)

**Note** : le token n'est PAS nécessaire pour les endpoints M1
(`/ping`, `/datasets`, `/regions` GET, `/polygons`, `/instances`).

**UI admin (v1.8, E17)** : l'UI web (`/admin/*`) utilise le même
mécanisme :
- Token saisi une fois par l'admin dans un champ
- Stocké dans `localStorage.hermes_admin_token` (côté navigateur)
- Envoyé en header `X-Admin-Token` sur chaque `fetch()`
- Bouton « Déconnexion » qui vide `localStorage`
- Aucun cookie, aucune session serveur
- Le token est accessible au JS de la page (comme tout `localStorage`),
  risque XSS théorique accepté (réseau ZeroTier privé, poste admin
  personnel)

**Recommandation** : le token ne doit jamais être loggé côté client.
Utiliser HTTPS si possible (le réseau ZeroTier est privé, mais un
attaquant avec accès au réseau pourrait intercepter le token).

---

## 10. Limites de construction (T53)

Configurables dans `/etc/hermes/hermes.conf` :

| Variable | Valeur par défaut | Effet |
|---|---|---|
| `MAX_DATASET_REGIONS` | 4 | Nombre max de régions (PBF) concernées par un dataset |
| `MAX_DATASET_AREA_KM2` | 50000 | Surface totale max des zones (clipping) |
| `MAX_DATASET_ZONES` | 100 | Nombre max de zones dans un dataset |

**Dépassement → `400`** avec message clair :
- `"trop de régions: N (max M)"`
- `"surface totale N km² (max M)"`
- `"trop de zones: N (max M)"`

**Ordre de vérification** (v1.8) :
1. `MAX_DATASET_ZONES` avant `resolve_zones` (fail fast)
2. `MAX_DATASET_REGIONS` après résolution
3. `MAX_DATASET_AREA_KM2` après calcul de surface (mode zones)

**Modification** : éditer `hermes.conf` puis
`sudo systemctl restart hermes-api.service`.

**Raison** : éviter les abus et garder `hermes` prévisible. Valeurs
configurables pour suivre l'évolution matérielle (passage à plus de
RAM, CPU plus rapide).

---

## 11. UI admin (T55, E17–E18) — nouveau v1.8

Interface web d'administration, servie par `hermes-api` sur `/admin/*`.

### 11.1 Pages

| URL | Contenu |
|---|---|
| `/admin/` | Accueil (menu, texte d'aide) |
| `/admin/regions` | Tableau des régions : id, geofabrik_id, updated_at, has_poly, bbox, boutons Mettre à jour / Supprimer |
| `/admin/geofabrik` | Catalogue Geofabrik arborescent (continent→pays→région), filtre, carte Leaflet au survol, boutons Ajouter / Mettre à jour |
| `/admin/static/*` | Assets (vide pour l'instant) |

### 11.2 Authentification

- Champ de saisie du token sur chaque page si `localStorage.hermes_admin_token` vide
- Token stocké dans `localStorage.hermes_admin_token` après saisie
- Header `X-Admin-Token` envoyé sur chaque `fetch()` de l'UI
- Bouton « Déconnexion » vide `localStorage`
- Aucune session serveur

### 11.3 Comportement des actions

**`/admin/regions`** :
- **Mettre à jour** : confirm natif → `PUT /api/v1/regions/{id}` → message
  avec `affected_datasets`
- **Supprimer** : confirm natif → `DELETE /api/v1/regions/{id}` → tableau
  rechargé

**`/admin/geofabrik`** :
- Arbre `<details>` ouvert par défaut sur `europe`
- **Filtre** (input) : filtre par `name` ou `id` (insensible casse), compteur
  « X sur 554 »
- **Tout ouvrir / Tout fermer**
- **Rafraîchir** : `GET /geofabrik/regions?refresh=true`
- **Survol / clic** d'une région : affiche `geometry` sur carte Leaflet
  (centrée sur bbox)
- **Ajouter** (state=absent) : formulaire inline (input + Confirmer/Annuler)
  → `POST /api/v1/regions {id, geofabrik_id}`
- **Mettre à jour** (state=current/stale/old) : confirm → `PUT /api/v1/regions/{local_id}`
  (utilise `id` local du mapping `geofabrik_id → id_local` chargé via
  `GET /api/v1/regions`, C4)

### 11.4 Couleurs d'état (indicatives)

| `state` | Couleur |
|---|---|
| `absent` | rouge |
| `current` | vert |
| `stale` | vert-jaune |
| `old` | orange |

### 11.5 Notes techniques

- SPA légère : Jinja2 pour le HTML statique, JS `fetch()` pour la logique
- Carte Leaflet 1.9.4 (CDN unpkg) : tuiles OSM publiques
- Anti double-clic : `btn.disabled = true` avant chaque `fetch` (C4)
- `Lock` asyncio côté serveur (C3) sérialise POST/PUT même si l'UI
  rate le disable

---

*Contrat v1.8 — 7 novembre 2026. Référence : ref_tech.md v1.8,
plan_action.md v1.8, hermes.md v1.8.*