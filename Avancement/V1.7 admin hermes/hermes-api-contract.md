# Contrat d'interface — API hermes et réveil

> Version 1.7 — 6 novembre 2026
> Fichier : ~/notes/hermes-api-contract.md
> Référence : ref_tech.md v1.7, plan_action.md v1.7, hermes.md v1.7
> Public : app M1 (Mac), PC Windows, app admin, scripts de test

Ce document définit l'interface entre l'application cliente (Mac M1 /
PC Windows), l'app admin, et le serveur `hermes`.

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
  `stale` (booléen, T55)

Exemple :
```json
[
  {
    "id": "provence-alpes-cote-dazur",
    "regions": ["provence-alpes-cote-dazur"],
    "zones": null,
    "created_at": "2026-11-04T16:27:00+00:00",
    "status": "ready",
    "size_bytes": 1706727151,
    "ors_version": "9.9.0",
    "stale": false
  }
]
```

- `stale: true` : au moins une région du dataset a été mise à jour
  (via `PUT /regions/{id}`) après sa création. La reconstruction est
  à la charge du client (voir §4, cycle de vie).

#### `GET /datasets/{id}`

- Réponse : `200` + manifest, ou `404` si dataset introuvable
- Si `status: "failed"`, `last_log_tail` contient les 50 dernières
  lignes utiles (log contrôleur + journal ORS)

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
- **Pas de mixte `regions` + `zones`** (T52) : si les deux sont
  fournis, `400` « regions et zones sont mutuellement exclusifs »
- **Pas de `bbox`** (T52) : le mode bbox est supprimé

**Réponses :**

| HTTP | Cas | Corps |
|---|---|---|
| `202` | Accepté, build lancé | `{"id": "...", "status": "preparing"}` |
| `400` | Payload invalide, PBF manquant, zone manquante, limite dépassée (T53), XOR violé | `{"detail": "..."}` |
| `409` | Un build est déjà en cours | `{"detail": "build déjà en cours: <id>"}` |

**Limites** (T53, voir §10) : nombre de régions, surface totale,
nombre de zones. Dépassement → `400`.

**Durée** :
- mode `regions` : ~12 min (1 région) à ~26 min (2 régions, 2 profils)
- mode `zones` : quelques secondes à quelques minutes (clipping
  osmium + build ORS sur dataset réduit)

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
    "bbox": [4.22, 42.98, 7.72, 45.13],
    "has_poly": true,
    "geojson": {
      "type": "Polygon",
      "coordinates": [[[7.729716, 43.48231], [7.555371, 43.48099], ...]]
    }
  },
  {
    "id": "italy-nord-ovest",
    "bbox": [5.5347, 43.4393, 11.4334, 47.0601],
    "has_poly": true,
    "geojson": {
      "type": "Polygon",
      "coordinates": [[[7.729716, 43.48231], ...]]
    }
  }
]
```

- `has_poly` : `true` si un fichier `.poly` a été trouvé et converti,
  `false` si fallback sur `bbox` (rectangle)
- `geojson` : objet `Polygon` standard (lon/lat WGS84)
- Utilisation M1 : affichage des régions sur la carte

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
  serveur)

**Réponses :**

| HTTP | Cas | Corps |
|---|---|---|
| `200` | Modifié | objet complet mis à jour |
| `400` | Payload invalide | `{"detail": "..."}` |
| `404` | Polygone introuvable | `{"detail": "polygone introuvable"}` |

#### `DELETE /polygons/{id}`

- Réponse : `204` ou `404`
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

**Réponses :**

| HTTP | Cas | Corps |
|---|---|---|
| `201` | Ajoutée | `{"id": "monaco", "size_bytes": ..., "updated_at": "..."}` |
| `400` | Payload invalide, URL non whitelistée, PBF invalide | `{"detail": "..."}` |
| `401` | Token absent ou invalide | `{"detail": "..."}` |
| `409` | Build en cours, ou région déjà existante | `{"detail": "..."}` |
| `507` | Disque plein | `{"detail": "..."}` |

- Whitelist : URLs commençant par `GEOFABRIK_BASE_URL` (T56)
- Taille max : 5 Go
- Timeout : 10 min

#### `PUT /regions/{id}`

Met à jour une région existante (re-téléchargement du PBF + poly).

- Réponse : `200` + `{"id": "...", "updated_at": "...", "affected_datasets": [...]}`
- `affected_datasets` : liste des datasets qui utilisent cette région
  (parcours des `manifest.json`). Permet à l'admin de signaler aux
  utilisateurs que leur dataset est `stale`.
- **Ne reconstruit PAS les datasets existants** (responsabilité
  utilisateur)
- `409` si build en cours

#### `DELETE /regions/{id}`

- Supprime les fichiers `.pbf` et `.poly` et l'entrée dans `regions.json`
- Réponse : `204` ou `404`
- **N'échoue pas** si des datasets existants utilisent encore cette
  région (leur `merged.osm.pbf` reste intact). Les datasets
  deviennent `stale: true` mais restent fonctionnels.

### 1.7 Admin — Catalogue Geofabrik (T55, T56)

**Tous les endpoints de cette section nécessitent `X-Admin-Token`.**

#### `GET /geofabrik/regions`

Renvoie la liste des régions disponibles sur Geofabrik (cache local
24 h).

- Réponse : `200` + tableau JSON

Exemple :
```json
[
  {
    "id": "europe/france/provence-alpes-cote-d-azur",
    "name": "Provence-Alpes-Côte d'Azur",
    "parent": "europe/france",
    "size": 373856789,
    "last_update": "2026-11-03T21:24:23Z",
    "already_added": true
  },
  {
    "id": "europe/monaco",
    "name": "Monaco",
    "parent": "europe",
    "size": 1052345,
    "last_update": "2026-11-03T21:24:23Z",
    "already_added": false
  }
]
```

- `already_added` : `true` si la région est déjà dans `regions.json`
- Utilisation UI admin : sélection d'une région à ajouter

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
│ 7. GET  /ors/v2/health (polling 3 s)                          │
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
│ 1. GET /api/v1/geofabrik/regions (X-Admin-Token)             │
│    → liste des régions Geofabrik disponibles                  │
│                                                                │
│ 2. POST /api/v1/regions {id, geofabrik_id}                    │
│    → 201, téléchargement + ajout automatique                  │
│                                                                │
│ 3. [Mise à jour périodique]                                    │
│    PUT /api/v1/regions/{id}                                   │
│    → 200, re-téléchargement, affected_datasets retourné       │
│                                                                │
│ 4. [Suppression]                                               │
│    DELETE /api/v1/regions/{id}                                │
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
  région a été mise à jour après la création. Reconstruire avec
  `POST /datasets` si on veut bénéficier des nouvelles données.

---

## 5. Statuts de dataset (référence)

| Statut | Signification | Actions client |
|---|---|---|
| `preparing` | Build en cours | Polling `GET /datasets/{id}` toutes les 30 s |
| `ready` | Graphe chargé, ORS prêt | `POST /instances/{id}/start` si pas déjà fait |
| `failed` | Build échoué | Lire `last_log_tail`, corriger, relancer ou supprimer |

**Champ `stale`** (indépendant du statut) : `true` si une région a
été mise à jour depuis la création du dataset. Reconstruire si on
veut bénéficier des nouvelles données.

---

## 6. Codes d'erreur HTTP et ORS

### Codes HTTP (API contrôleur)

| Code | Signification | Causes fréquentes |
|---|---|---|
| `200` | OK | — |
| `201` | Créé | POST /polygons, POST /regions |
| `202` | Accepté | POST /datasets (build lancé) |
| `204` | Supprimé | DELETE /datasets, /polygons, /regions |
| `400` | Requête invalide | Payload mal formé, XOR violé, géométrie invalide, limite dépassée |
| `401` | Non autorisé | X-Admin-Token absent ou invalide (endpoints admin) |
| `404` | Introuvable | Dataset, polygone, région inexistants |
| `409` | Conflit | Build en cours, id déjà utilisé, `ors-config.yml` manquant |
| `507` | Stockage insuffisant | Disque plein (POST /regions) |

### Codes d'erreur ORS

| Code | Message | Cause | Action |
|---|---|---|---|
| `2004` | `Request parameters exceed the server configuration limits` | Route > 100 km à vol d'oiseau | Découper en segments ≤ 50 km (T47) |
| `2010` | `Could not find a point on the graph` | Waypoint hors dataset | Vérifier que le point est dans une région chargée |
| `2099` | `Unable to compute route` | Pas de connexion | Vérifier les coordonnées |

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

---

## 8. Validation géométrique des polygones

Règles appliquées par `hermes-api` à `POST /polygons` et
`PUT /polygons/{id}` (T54) :

| Règle | Valeur |
|---|---|
| Type | `Polygon` uniquement (pas de `MultiPolygon`, pas de trous) |
| Fermeture | Auto-fermeture silencieuse si 1er ≠ dernier point |
| Sens | Horaire ou anti-horaire (libre) |
| Sommets | Max 1000 |
| Précision | Arrondi serveur à 5 décimales (~1 m) |
| Coordonnées | WGS84 (lon/lat), ordre lon-lat |
| `id` | Regex `^[a-zA-Z0-9_-]+$`, 1-64 chars, `index` réservé |

**Raison du choix `Polygon` uniquement** : cohérent avec la
décision T52 (pas de mixte). Pour plusieurs zones disjointes,
créer plusieurs polygones et les référencer dans `zones: [...]`.

---

## 9. Authentification admin

Les endpoints admin (`/regions` POST/PUT/DELETE, `/geofabrik/regions`)
exigent un header `X-Admin-Token` (T55).

- **Token stocké** : `/etc/hermes/hermes.conf` (`ADMIN_TOKEN=...`)
- **Génération** : `openssl rand -hex 32` à l'installation
- **Transmission** : header HTTP `X-Admin-Token: <valeur>`
- **Erreur si absent ou invalide** : `401 Unauthorized`

**Note** : le token n'est PAS nécessaire pour les endpoints M1
(`/ping`, `/datasets`, `/regions` GET, `/polygons`, `/instances`).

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

**Modification** : éditer `hermes.conf` puis
`sudo systemctl restart hermes-api.service`.

**Raison** : éviter les abus et garder `hermes` prévisible. Valeurs
configurables pour suivre l'évolution matérielle (passage à plus de
RAM, CPU plus rapide).

---

*Contrat v1.7 — 6 novembre 2026. Référence : ref_tech.md v1.7,
plan_action.md v1.7, hermes.md v1.7.*