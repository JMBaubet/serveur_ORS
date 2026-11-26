# Plan d'installation, de configuration et de développement — Serveur `hermes`

> **Version** 1.10 — 9 novembre 2026
> **Objet** : plan d'action pour finaliser `hermes`. Phases 0 à 5 réalisées, Phase 7 (spécifications serveur + implémentation) réalisée, Phase 8 (Communes, Tunnels, Aux) réalisée, Phase 6 (post-traitement) à venir. T57 (clôture v1.9) et Phase 8 (v1.10) intégralement réalisées.
> **Référence** : `ref_tech.md` v1.10, `hermes.md` v1.10, `hermes-api-contract.md` v1.10, `communes & tunnels.md` v1.10
> **Périmètre** : installation d'ORS (fait), contrôleur API (fait), accès distant (fait), veille (fait), tests de charge et validation (fait), spécifications serveur (fait), implémentation T50–T56 (fait), clôture T57 (fait), enrichissement géographique Communes+Tunnels+Aux (fait).
>
> **Changements v1.10** : Phase 8 (Enrichissement géographique) intégralement réalisée. 4 nouvelles routes (`POST /communes/detect`, `POST /tunnels/detect`, `POST /datasets/{id}/aux/prepare` admin, `GET /datasets/{id}/aux`). 3 nouveaux modules (`communes.py`, `tunnels.py`, `aux.py`) + `timeutils.py`. 2 nouveaux scripts (`group_tunnels.py`, `hermes-prepare-aux.sh`). 35 tests unitaires verts (13+9+13). Dépendances ajoutées : `shapely` 2.2.0, `map_matching_2` 1.2.1 AppImage. Signal `aux-prepare-lock` ajouté à `hermes-idle-check.sh`. Décisions A1–A15 actées. Limitation Monaco documentée (tunnels urbains). Amendements v1.10 reportés dans les 4 autres documents de référence. Récapitulatif des éléments sensibles enrichi (18 nouveaux livrables). Notes de suivi v1.10 ajoutées (A11–A15, fix Phase E, dette technique).
>
> **Changements v1.9** : clôture intégrale des candidats T57-B à T57-J (session du 8 nov. 2026). 8 décisions traitées : correctifs backend (T57-B, C, E, F, H), refonte IHM (T57-I), statu quo documenté (T57-D), documentation (T57-J). Amendements v1.9 reportés dans les 3 autres documents de référence. Récapitulatif des éléments sensibles enrichi. Notes de suivi v1.9 ajoutées (lifespan, garde-fou budget, format timestamps, UI unifiée).
>
> **Changements v1.8** : Phase 7 passée de "spécifiée" à "réalisée" (implémentation D.1 à D.6, 6-7 nov. 2026). Toutes les décisions T50–T56 sont ✅. T57-A résolu (hermes.conf 640). T57-B à T57-J documentés comme candidats v1.9. Amendements E1–E18, C1–C4 reportés dans les 3 autres documents. Notes de suivi enrichies (Lock asyncio, state 4 valeurs, HEAD lazy, etc.).
>
> **Changements v1.7** : Phase 7 ajoutée (spécifications serveur M1/admin). Décisions T50–T56 (clipping osmium, polygones custom, suppression du mode bbox, limites paramétrables, app admin, URLs Geofabrik). T34/T45/T46 passés à ✅. Notes de suivi enrichies (nouvelles variables, `/polygons`, app admin).
>
> **Changements v1.6** : phase 5 intégralement réalisée (5.0–5.6). Ajout des décisions T29–T46. Configuration unifiée `/etc/hermes/hermes.conf` (T35). ORS porté à `-Xmx4g` (T39), profils réduits à driving-car + cycling-road (T36). `ors@.service` durci (T41, T42). `_wait_ready` robuste (T37). Validation PBF en amont (T44).
>
> **Changements v1.5** : phase 4 réalisée (veille auto, réveil WoL, reprise). Décisions T23–T28.
>
> **Changements v1.4** : phase 3 réalisée et validée (ZeroTier 1.16.2). D6 différée. Décisions T21–T22.

---

## Table des matières

1. Phase 0 — Finalisation du socle système
2. Phase 1 — Installation d'ORS sous le compte de service
3. Phase 2 — Développement du contrôleur API
4. Phase 3 — ZeroTier et accès distant
5. Phase 4 — Veille et réveil
6. Phase 5 — Tests de charge et validation
7. Phase 6 — Post-traitement (si décidé)
8. Phase 7 — Spécifications serveur + implémentation (T50–T56) + clôture T57
9. Phase 8 — Enrichissement géographique (Communes, Tunnels, Aux)
10. Récapitulatif des éléments sensibles
11. Notes de suivi

---

## Phase 0 — Finalisation du socle système
**Statut global** : ✅ Réalisé le 4 novembre 2026.

---

## Phase 1 — Installation d'ORS sous le compte de service
**Statut global** : ✅ Réalisée le 4 novembre 2026.

---

## Phase 2 — Développement du contrôleur API
**Statut global** : ✅ Réalisée et validée le 5 novembre 2026.
(Intègre l'ajout du RuntimeDirectory pour la phase 4)

---

## Phase 3 — ZeroTier et accès distant
**Statut** : ✅ Réalisée et validée le 5 novembre 2026.

---

## Phase 4 — Veille et réveil

**Statut** : ✅ **Réalisée et validée le 5 novembre 2026.**

**Objectif** : mettre en place la mise en veille automatique après
inactivité, configurer le réveil WoL, et garantir la reprise des services.

### 4.1 Trancher D1 et le périmètre de la veille
✅ **Réalisé.** Méthode multi-signaux (T23), grâce de 15 min (T24),
build lock (T25), ping (T26), document d'interface (T27), reprise (T28).

### 4.2 Vérifier le réveil depuis la box FAI
✅ **Réalisé.** WoL actif (`Wake-on: g`). Testé via app *Wake Me Up* en 4G.

### 4.3 Implémenter le mécanisme de veille automatique
✅ **Réalisé.** `/etc/hermes/idle.conf`, script `hermes-idle-check.sh`,
unités `hermes-idle.service` et `.timer`, drop-in `hermes-resume.conf`,
middleware FastAPI (`/ping`, `build.lock`).

### 4.4 Vérifier le redémarrage des services après réveil
✅ **Réalisé.** Test réel de veille et réveil. ORS et API `active` en
moins de 50 s. Cycle validé.

### 4.5 Documenter et clore la phase 4
✅ **Réalisé.** `~/notes/hermes-api-contract.md` créé. Mise à jour v1.5.
Correction `eth0` → `enp1s0f0`.

---

## Phase 5 — Tests de charge et validation

**Statut** : ✅ **Réalisée et validée le 5 novembre 2026.**

**Objectif** : valider la mémoire (baseline / ORS chargé / charge),
le build multi-régions, le routage transfrontalier, le cycle client M1
simulé, la veille + WoL, et la robustesse sur tests dégradés.

### 5.0 — Cadrage et préparation
✅ **Réalisé.**
- Diagnostic environnement : disque, outils, code relu
- T33 appliquée (log cause skip idle)
- Dossier de travail : `~/hermes-phase5/`
- Checklist 10/10 validée

### 5.1 — Baseline mémoire (ORS arrêté)
✅ **Réalisé.** RAM 632 Mo used, swap 0, Java absent.

### 5.2 — ORS chargé PACA + charge 3×30
✅ **Réalisé.** RAM 2047 Mo, Java RSS 1601 Mo max, **90/90 HTTP 200**,
**p95 = 50 ms** (seuil 3 s), throughput 90 req/s, swap 4 Ko.
**Découverte** : ORS rejette les routes > 100 km (code 2004) → T40,
fermée par T47 (découpage M1).

### 5.3 — Dataset multi-régions PACA + Italie Nord-Ouest + build.lock
✅ **Réalisé (V2).**
- **V1 (3 profils, Xmx3g)** : échec documenté — OOM Java heap sur
  `cycling-road` (3,2 Go cumulés > 3 Go heap), boucle de crash systemd,
  `ready` prématuré. → Décisions correctives T35–T39.
- **V2 (2 profils, Xmx4g)** : succès. Build 26 min, 3,76 Go, Java RSS
  stable 4,65 Go, 2 profils chargés (driving-car 707 Mo + cycling-road
  874 Mo = 1,54 Go heap).
- **Preuve build.lock** : 4 ticks `cause: build-lock` journalisés.
- **Routage transfrontalier** : Menton→Ventimiglia (2 profils) et
  Sospel→Pigna (90 km, cols FR/IT) OK.

### 5.4 — Cycle client M1 simulé + veille + WoL
✅ **Réalisé (mode manuel).**
- Script `test_cycle_m1.py` sur Mac M1 (pas de SSH vers hermes)
- Ping, POST /datasets, polling (~26 min), start, route (31,2 km / 82 min),
  stop
- **Veille auto** : ~17 min après stop (grâce 15 + tick 5), S3 deep sleep,
  uptime préservé
- **WoL manuel** (app Wake Me Up) : réveil en ~1min52s
- Post-réveil : API OK, instances `[]` (conforme), ORS non redémarré
- Bug script (`last_alive`) → corrigé par T45 (le 5 nov. 2026)

### 5.5 — Tests dégradés (T31)
✅ **Réalisé (4/4).**
- **5.5.1** Région inconnue → `failed` + lock nettoyé. Bug corrigé
  par **T44** (400 en amont au lieu de 202+failed)
- **5.5.2** Double build → 409 « build déjà en cours »
- **5.5.3** PBF tronqué → `failed` + osmium error, lock nettoyé
- **5.5.4** Restart ORS → ready ~70 s, routage OK

### 5.6 — Synthèse et clôture
✅ **Réalisé.** Rapport consolidé `~/hermes-phase5/RAPPORT.md` (~
210 lignes). Seuils T30 tous respectés. Décisions T29–T49 actées.

**Bugs corrigés pendant Phase 5** : T35, T36, T37, T38, T39, T41, T42,
T43, T44.

**Corrigés post-Phase 5** : T34 (via T48), T45 (fix script M1),
T46 (doc hermes.md §9), T47 (découpage M1), T48 (endpoint /regions),
T49 (poly PACA).

---

## Phase 6 — Post-traitement (si décidé)
**Statut** : ⏸️ Non démarrée. D3 et D4 partiellement absorbées par Phase 8
(communes/tunnels réalisés v1.10). Reste D4 (PostGIS) hors scope : non
nécessaire, stockage disque + `shapely` suffit pour les volumes PACA.

---

## Phase 7 — Spécifications serveur M1/admin + implémentation

**Statut** : ✅ **Spécifiée le 6 novembre 2026, réalisée le 7 novembre 2026
via étape D (D.1 à D.6).**

**Objectif** : compléter l'API serveur pour permettre :
1. à l'app M1 de composer des datasets sur mesure (zones custom par
   polygones, clipping osmium) ;
2. à une app admin dédiée de gérer les régions (ajout, mise à jour,
   suppression) via un catalogue Geofabrik.

### 7.1 — Décisions structurantes (T50, T52)
✅ **Réalisé (D.3, D.4).**
- **T50** : clipping osmium (`osmium extract --strategy=complete_ways`)
  pour les datasets `zones`. Mode `regions` inchangé (merge).
- **T52** : suppression du mode `bbox` de `POST /datasets`.
  Payload accepte `regions` XOR `zones` (pas de mixte).

### 7.2 — Polygones custom (T51, T54)
✅ **Réalisé (D.2).**
- **T51** : stockage un fichier `.geojson` par polygone +
  `index.json` dans `/srv/hermes/polygons/`.
- **T54** : CRUD complet (`POST`, `GET`, `GET/{id}`, `PUT`,
  `DELETE`). Pas de PATCH, pas d'historique, pas de filtres.
  Validation `Polygon` uniquement, auto-fermeture, 1000 sommets max,
  arrondi 5 décimales, `id` fourni par M1, `bbox` calculée serveur.

### 7.3 — Limites paramétrables (T53)
✅ **Réalisé (D.1, D.3).**
- `MAX_DATASET_REGIONS=4` (régions PBF concernées)
- `MAX_DATASET_AREA_KM2=50000` (surface totale des zones)
- `MAX_DATASET_ZONES=100` (garde-fou anti-abus)
- Configurables dans `hermes.conf` pour suivre l'évolution matérielle.
- **Ordre de vérification** : MAX_ZONES avant resolve_zones
  (fail fast), MAX_REGIONS après résolution, MAX_AREA_KM2 après calcul
  de surface (mode zones).

### 7.4 — App admin et catalogue Geofabrik (T55, T56)
✅ **Réalisé (D.5).**
- **T55** : UI web servie par `hermes-api` sur `/admin` (Jinja2 + SPA JS),
  auth par token (`X-Admin-Token`), catalogue Geofabrik consultable,
  endpoints `POST/PUT/DELETE /regions`. Mise à jour ne reconstruit
  pas les datasets ; signalement via `affected_datasets` et `stale`.
- **T56** : `GEOFABRIK_BASE_URL` et `GEOFABRIK_CATALOG_URL`
  paramétrables. Champ `geofabrik_id` dans `regions.json` pour
  reconstruire les URLs de mise à jour. Fallback OSM France reporté.

### 7.5 — Documentation
✅ **Réalisé.**
- `ref_tech.md` v1.10 : §2.4, §5.1, §5.4, §5.5, §5.6, §6.3, §6.4,
  §6.5, §6.6, §6.9, §6.10, §13 (T50–T56 ✅, T57-A à T57-J ✅).
- `plan_action.md` v1.10 : ce document.
- `hermes.md` v1.10 : §3, §4, §5, §7, §8, §9, §11.
- `hermes-api-contract.md` v1.10 : §1.2, §1.3, §1.6, §1.7 (réécrit),
  §6, §9, §10, §11 (réécrit pour la refonte T57-I).

### 7.6 — Implémentation (étape D, 6–7 nov. 2026)
✅ **Réalisé.**

**D.1** — `hermes.conf` + `config.py` (T53, T56, T55) — ~30 min
**D.2** — `polygons.py` + endpoints `/polygons` (T51, T54) — ~3 h
**D.3** — `main.py` : `POST /datasets` avec `zones` (T52) — ~1 h
**D.4** — `datasets.py` : clipping osmium (T50) — ~3 h
**D.5** — Endpoints admin + catalogue Geofabrik (T55, T56) — ~6 h
**D.6** — Tests bout-en-bout (7 nov. 2026) — ~25 min

**Bilan étape D** : 6 sous-étapes, ~40 sous-lots, ~200 points de
contrôle, ~14 h de travail cumulées. Toutes les décisions T50–T56
implémentées et validées.

### 7.7 — Amendements v1.8

Reportés dans les 4 documents de référence :
- **E1–E7** : `GET /geofabrik/regions`
- **E8** : `regions.json` = `hermes-api:hermes-datasets 640`
- **E9** : validation `id` région + lowercase auto
- **E10** : `ADMIN_TOKEN` dans `hermes.conf`
- **E11** : drop-in `rwpaths-pbf.conf`
- **E12** : ACL `/srv/hermes/pbf`
- **E13** : `GET /api/v1/regions` enrichi
- **E14** : path traversal bloqué
- **E15** : `affected_datasets` = `[{id, status, stale}]`
- **E16** : `bbox` recalculée
- **E17–E18** : UI admin (Jinja2 + SPA JS)
- **C1–C4** : correctifs issus des tests

### 7.8 — Candidats T57+ — ✅ tous clos en v1.9 (8 nov. 2026)

Tableau récapitulatif :

| # | Décision | Sujet | Statut |
|---|---|---|---|
| T57-A | `hermes.conf` 640 root:hermes-api | ✅ Clos v1.8 |
| T57-B | Défaut `BUILD_TIMEOUT_S` aligné 2700 | ✅ Clos v1.9 |
| T57-C | `index.json` supprimé si vide | ✅ Clos v1.9 |
| T57-D | bbox pure conservée (statu quo) | ✅ Clos v1.9 |
| T57-E | Garde-fou budget au démarrage | ✅ Clos v1.9 |
| T57-F | `on_event` → `lifespan` FastAPI | ✅ Clos v1.9 |
| T57-G | `geofabrik_id` manquant | ✅ Clos v1.8 (D.5) |
| T57-H | Timestamps uniformisés (secondes + Z) | ✅ Clos v1.9 |
| T57-I | Refonte IHM admin | ✅ Clos v1.9 |
| T57-J | Découpage 5h.5 obsolète (doc) | ✅ Clos v1.9 |

### 7.9 — Session v1.9 : clôture T57 (8 nov. 2026)

Session consacrée à la clôture des candidats T57 identifiés en v1.8.
Huit décisions traitées, validées à chaque étape par test bout-en-bout.
Détails dans `ref_tech.md` v1.9 §13.

**Incidents résolus** :
- `IndentationError` sur `main.py` ligne 53 (T57-E, rollback + correction).
- Page blanche sur `/admin/` après T57-I (restauration depuis backup).

**Durée** : ~3 h cumulées. **État final** : v1.9 close, tous les candidats
T57 résolus ou explicitement statu quo.

---

## Phase 8 — Enrichissement géographique (Communes, Tunnels, Aux)

**Statut** : 🟡 **Réalisée le 9 novembre 2026.**

**Objectif** : permettre à l'app M1 de connaître les **communes** et les
**tunnels** traversés par une trace GPX, en s'appuyant sur les données OSM
des datasets déjà construits.

**Périmètre** :
1. Service **Communes** : intersection géométrique trace × polygones
   administratifs OSM (`boundary=administrative`, `admin_level` par pays).
2. Service **Tunnels** : map-matching de la trace sur le réseau OSM +
   croisement avec les ways `tunnel=yes,highway`.
3. **Orchestration Aux** : génération et gestion des artefacts auxiliaires
   par dataset (`communes.geojson`, `tunnels-logiques.json`, `mm/`).

**Principe directeur** : intégration dans `hermes-api` existant (aucun
nouveau service systemd, aucun nouveau port). Un seul dataset en mémoire
à la fois, comme pour ORS.

### 8.1 — Décisions structurantes (A1–A15)

✅ **Réalisé.** 15 décisions actées, toutes validées en runtime ou en
tests unitaires.

| # | Décision | Validation |
|---|---|---|
| **A1** | Nom canonique PBF = `merged.osm.pbf` | Bloquant identifié, résolu |
| **A2** | Edge IDs entiers nus, `wayIds` sans préfixe `w` | Testé Monaco |
| **A3** | CLI `map_matching_2` v1.2.1 (`--prepare`, `--match`, `--candidates`) | Testé Monaco |
| **A4** | Monaco `admin_level=8` (pas 4) | Testé via `osmium tags-filter` |
| **A5** | Fallback `admin_level=8` + dédup warning (`_warned_countries`) | Testé runtime |
| **A6** | `shapely` seul (pas `geopandas`/`fiona`/`pyproj`) | Testé runtime |
| **A7** | `unload_dataset()` sur `stop` (communes + tunnels) | Testé runtime |
| **A8** | Filtre `minSegmentKm` avant fusion | Testé unitaire |
| **A9** | Fusion passages contigus gap < 50 m | Testé unitaire |
| **A10** | `adminLevel` optionnel côté client (override possible) | Testé unitaire |
| **A11** | `--geometry-types=polygon,multipolygon` sur `osmium export` | 45 Mo → 27 Mo PACA |
| **A12** | `--simplify osm-aware` sur `mm --prepare` | Testé Monaco |
| **A13** | `--candidates` + projection pour `startKm/endKm` | Testé Monaco |
| **A14** | Lock `aux-prepare-lock` + signal idle + `--ignore-aux` | Testé runtime |
| **A15** | Limitation Monaco (tunnels urbains non détectés) | Documenté |

**Détails** : voir `ref_tech.md` v1.10 §13 (T58-A à T58-N) ou
`communes & tunnels.md` v1.10 §14.

### 8.2 — Modules et scripts (Phase C, D, E)

✅ **Réalisé.** 4 modules + 2 scripts.

**Modules** (`/opt/hermes-api/app/`) :
- `timeutils.py` — `utcnow_iso()` (factorisation `polygons._utcnow_iso`)
- `communes.py` — `CommuneIndex`, `passage_communes()`, `load_dataset()`,
  `unload_dataset()`, `active_dataset()`. Parseur GeoJSON maison.
- `tunnels.py` — `TunnelIndex`, `detect()`, `_run_map_matching()` (subprocess),
  `load_dataset()`, `unload_dataset()`, `active_dataset()`.
- `aux.py` — `get_status()`, `prepare()`, `_run_prepare_aux()` (subprocess).
  Schémas Pydantic v2 `AuxPrepareRequest`, `AuxStatusResponse`, etc.

**Scripts** (`/opt/hermes-api/scripts/`) :
- `group_tunnels.py` — Union-find sur ways connectés, format OPL → JSON.
- `hermes-prepare-aux.sh` — Pipeline communes + tunnels + mm/.
  `--force`, `--skip-mm`, idempotent.

### 8.3 — Routes API (4 nouvelles)

✅ **Réalisé.**

| Méthode | Route | Auth | Rôle |
|---|---|---|---|
| `POST` | `/api/v1/communes/detect` | — | Détection communes (M1) |
| `POST` | `/api/v1/tunnels/detect` | — | Détection tunnels (M1) |
| `POST` | `/api/v1/datasets/{id}/aux/prepare` | `X-Admin-Token` | Génération aux (admin) |
| `GET`  | `/api/v1/datasets/{id}/aux` | — | Statut artefacts (M1 + admin) |

**Intégration `main.py`** : 4 handlers + 4 routes, imports groupés,
`stop_instance()` libère les index (A7).

**Intégration `hermes-idle-check.sh`** : signal `aux-prepare-lock`
(4e signal après `build-lock`, avant `ssh`/`connection`), flag
`--ignore-aux`.

### 8.4 — Dépendances ajoutées

✅ **Réalisé.**

| Dépendance | Version | Rôle | Installation |
|---|---|---|---|
| `shapely` | 2.2.0 | Géométries + STRtree | `pip install shapely` (wheel Python 3.12) |
| `numpy` | 2.5.4 | Dépendance shapely | auto via pip |
| `map_matching_2` | 1.2.1 | Map-matching HMM | AppImage 8 Mo (aucune dépendance système) |

**Aucune dépendance système** (pas de libosmium, pas de Boost, pas de
compilation). `map_matching_2` AppImage embarque ses libs.

### 8.5 — Tests

✅ **Réalisé.** 35 tests unitaires verts.

| Module | Tests | Statut |
|---|---|---|
| `test_communes.py` | 13 | ✅ |
| `test_tunnels.py` | 9 | ✅ |
| `test_aux.py` | 13 | ✅ |
| **Total** | **35** | ✅ |

**Couverture** :
- Communes : haversine, filtre `minSegmentKm`, fusion `gapMaxM`,
  non-fusion, mapping pays, `adminLevel` forcé, ambiguous, dégénérés.
- Tunnels : `TunnelIndex` lookup, tolérance préfixe `w`, `detect` (mock
  map_matching_2), filtre `minLengthM`, edges inconnus, altimétrie
  (3 cas), validation.
- Aux : `_file_status` (fichier/dossier/absent), `_utc_iso_from_mtime`,
  Pydantic alias, `get_status`, `prepare` (3 refus + 1 succès).

### 8.6 — Validation runtime

✅ **Réalisé.** 3 pipelines validés bout-en-bout.

**Phase C — Communes (PACA)** :
- `communes.geojson` PACA : 27 Mo / 1 506 features (dont 960 communes).
- `POST /communes/detect` premier appel : **2.2 s** (parse 27 Mo + STRtree).
- Appels suivants : **17 ms**.
- Trace Nice → Cap-d'Ail : 5 communes avec continuité `km_sortie↔km_entree`.
- Trace Èze aller-retour : 2 passages (gap 150 m > 50 m).

**Phase D — Tunnels (Monaco)** :
- `map_matching_2 --prepare` Monaco : **0.18 s**, 2.4 Mo, 3 fichiers `.bin`.
- `tunnels-logiques.json` Monaco : 12 Ko, 86 groupes (union-find).
- Match 3 points Monaco : 0.017 s, 6 edges matchés.
- Intersection avec tunnels Monaco : **∅** (vrai négatif confirmé).
- Test avec altitude synthétique : `tunnels: []` (map_matching_2 n'utilise
  pas altitude en entrée).
- **Limitation Monaco documentée** (A15).

**Phase E — Aux (Monaco)** :
- `GET /aux` runtime : 200 JSON conforme (3 artefacts présents).
- `POST /aux/prepare` `force=false` : ~1 s (skip tout).
- `POST /aux/prepare` `force=true` : ~1 s (pipeline complet).
- Logs `[aux]` journald : pipeline visible ligne par ligne.
- Lock `aux-prepare.lock` : posé/retiré vérifié.
- Signal `aux-prepare-lock` : dry-run OK.

### 8.7 — Corrections post-déploiement

✅ **Réalisé.** 3 bugs découverts et corrigés.

| Bug | Symptôme | Fix |
|---|---|---|
| `tunnels.active_dataset()` manquante | GET `/aux` → 500 AttributeError | Ajout fonction (même pattern que `communes.py`) |
| `chmod -R 640 mm/` | `mm.modifiedAt=null` dans GET `/aux` (dossier non-traversable) | `chmod 750 "$MM_DIR"` + `find -type f -exec chmod 640 {} \;` |
| Handler logger manquant | Logs `[aux]` absents de journald | `logging.StreamHandler()` explicite sur `hermes.aux` |

### 8.8 — Documentation v1.10

✅ **Réalisé.** 5 documents v1.10.

- `communes & tunnels.md` v1.10 (document complet réécrit)
- `hermes-api-contract.md` v1.10 (contrat M1, 4 nouvelles routes)
- `hermes.md` v1.10 (notes d'accès et de configuration, §4.10 Aux)
- `plan_action.md` v1.10 (ce document)
- `ref_tech.md` v1.10 (architecture, §6.3, §6.4, §6.10, §11, §13)

### 8.9 — Bilan Phase 8

**Durée totale** : ~3 sessions (8-9 nov. 2026).

**Livrables** :
- 4 modules Python (`communes.py`, `tunnels.py`, `aux.py`, `timeutils.py`)
- 2 scripts (`group_tunnels.py`, `hermes-prepare-aux.sh`)
- 4 routes intégrées dans `main.py`
- Signal `aux-prepare-lock` dans `hermes-idle-check.sh`
- 35 tests unitaires verts
- 5 documents v1.10

**Décisions actées** : A1 à A15 (T58-A à T58-N).

**Dette technique** : Tunnels urbains non détectés (A15). Documenté,
hors scope v1.10. Prérequis pour résoudre : altitude barométrique brute
+ pré-filtre HMM. À réévaluer si un cas réel émerge en Phase F.

**État final** : Phase 8 close. Le backend est fonctionnellement complet
pour permettre à M1 de détecter communes et tunnels, dans les limites
documentées (tunnels isolés OK, tunnels urbains non).

---

## Récapitulatif des éléments sensibles

| Élément | Phase | Statut |
|---|---|---|
| Socle système (comptes, swap, WoL) | 0 | ✅ Fait |
| ORS installé + dataset PACA | 1 | ✅ Fait |
| Contrôleur FastAPI (`/api/v1/*`) | 2 | ✅ Fait |
| ZeroTier (10.15.58.131) | 3 | ✅ Fait |
| Timer de veille (`hermes-idle`) | 4.3 | ✅ Fait |
| Réveil WoL (Box FAI) | 4.2 | ✅ Fait |
| Script `hermes-idle-check.sh` | 4.3 | ✅ Fait |
| Endpoint `/ping` | 4.3 | ✅ Fait |
| Build lock (`/run/hermes-api/build.lock`) | 4.3 | ✅ Fait |
| Drop-in reprise (`hermes-resume.conf`) | 4.3 | ✅ Fait |
| Test cycle réel veille/réveil | 4.4 | ✅ Fait |
| Contrat d'interface client | 4.5 | ✅ Fait |
| Détection d'inactivité (D1) | 4.1 | ✅ Résolue |
| Baseline mémoire (ORS arrêté) | 5.1 | ✅ Fait |
| Charge 3×30 (ORS PACA) | 5.2 | ✅ Fait |
| Dataset multi-régions PACA + IT | 5.3 | ✅ Fait |
| Routage transfrontalier | 5.3 | ✅ Fait |
| Cycle client M1 simulé | 5.4 | ✅ Fait (manuel) |
| Tests dégradés T31 | 5.5 | ✅ Fait (4/4) |
| `/etc/hermes/hermes.conf` unifié | T35 | ✅ Fait |
| ORS 2 profils (car + road) | T36 | ✅ Fait |
| `_wait_ready` robuste | T37 | ✅ Fait |
| `logs/` dataset + ReadWritePaths | T38 | ✅ Fait |
| `-Xmx4g` | T39 | ✅ Fait |
| `SuccessExitStatus=143` | T41 | ✅ Fait |
| `StartLimitBurst=5` | T42 | ✅ Fait |
| `logger` + `exit 0` idle | T43 | ✅ Fait |
| Validation PBF en amont | T44 | ✅ Fait |
| Champ `poly` (contours) | T34 | ✅ Réalisée (T48) |
| `maximum_distance` (100 km) | T40 | ✅ Fermée (T47) |
| Fix script M1 (`last_alive`) | T45 | ✅ Réalisée |
| Doc reprise ORS ~70 s | T46 | ✅ Fait (§9 hermes.md) |
| Découpage M1 ≤ 50 km | T47 | ✅ Réalisée |
| Endpoint `GET /regions` | T48 | ✅ Réalisée |
| Poly PACA (contour réel) | T49 | ✅ Réalisée |
| Clipping osmium (mode zones) | T50 | ✅ Réalisée (D.4) |
| Stockage polygones custom | T51 | ✅ Réalisée (D.2) |
| Suppression mode bbox | T52 | ✅ Réalisée (D.3) |
| Limites paramétrables (`hermes.conf`) | T53 | ✅ Réalisée (D.1, D.3) |
| CRUD `/polygons` | T54 | ✅ Réalisée (D.2) |
| App admin (UI web + token) | T55 | ✅ Réalisée (D.5) |
| URLs Geofabrik paramétrables | T56 | ✅ Réalisée (D.1, D.5) |
| `hermes.conf` en 640 root:hermes-api | T57-A | ✅ Résolu (v1.8) |
| Défaut `BUILD_TIMEOUT_S` 2700 | T57-B | ✅ Résolu (v1.9) |
| `index.json` supprimé si vide | T57-C | ✅ Résolu (v1.9) |
| bbox pure conservée (statu quo) | T57-D | ✅ Résolu (v1.9) |
| Garde-fou budget au démarrage | T57-E | ✅ Résolu (v1.9) |
| `on_event` → `lifespan` | T57-F | ✅ Résolu (v1.9) |
| `geofabrik_id` manquant | T57-G | ✅ Résolu (v1.8, D.5) |
| Timestamps uniformisés (Z) | T57-H | ✅ Résolu (v1.9) |
| Refonte IHM admin | T57-I | ✅ Résolu (v1.9) |
| Découpage 5h.5 obsolète (doc) | T57-J | ✅ Résolu (v1.9) |
| **Nom canonique `merged.osm.pbf`** | **A1** | ✅ **v1.10** |
| **Edge IDs entiers nus** | **A2** | ✅ **v1.10** |
| **CLI `map_matching_2` v1.2.1** | **A3** | ✅ **v1.10** |
| **Monaco `admin_level=8`** | **A4** | ✅ **v1.10** |
| **Fallback pays + dédup warning** | **A5** | ✅ **v1.10** |
| **`shapely` seul** | **A6** | ✅ **v1.10** |
| **Unload sur stop** | **A7** | ✅ **v1.10** |
| **Filtre `minSegmentKm` avant fusion** | **A8** | ✅ **v1.10** |
| **Fusion gap < 50 m** | **A9** | ✅ **v1.10** |
| **`adminLevel` optionnel client** | **A10** | ✅ **v1.10** |
| **`--geometry-types` sur `osmium export`** | **A11** | ✅ **v1.10** |
| **`--simplify osm-aware`** | **A12** | ✅ **v1.10** |
| **`--candidates` + projection** | **A13** | ✅ **v1.10** |
| **Lock `aux-prepare-lock` + signal idle** | **A14** | ✅ **v1.10** |
| **Limitation Monaco (tunnels urbains)** | **A15** | ✅ **v1.10** |

**Total** : **18 livrables v1.10** ajoutés à 76 livrables v1.9 = **94 éléments sensibles tracés**.

---

## Notes de suivi (v1.10)

### Configuration & déploiement

- **Chemin systemctl** : utiliser `/usr/bin/systemctl` partout.
- **Ordre de création des dossiers datasets** : `graphs/`,
  `elevation_cache/`, **`logs/`** avant le `systemctl start` (T38).
- **Pas de `sudo journalctl`** : lecture des logs via le groupe
  `systemd-journal`.
- **Noms d'interfaces** : `enp1s0f0` (Ethernet) et `wlp2s0b1` (Wi-Fi).
- **Configuration unifiée** : `/etc/hermes/hermes.conf` lu par bash
  (source), Python (parseur), systemd (EnvironmentFile). Ne PAS éditer
  `idle.conf` (supprimé, backup `.bak-2026-11-05-1517`).
  **Permissions 640 root:hermes-api** (T57-A) — jmbaubet ne peut plus
  lire directement, utiliser `sudo cat`.
- **Variables `hermes.conf`** :
  `IDLE_GRACE_MINUTES`, `BUILD_TIMEOUT_S`, `ORS_JAVA_XMX` (v1.6),
  `MAX_DATASET_REGIONS`, `MAX_DATASET_AREA_KM2`, `MAX_DATASET_ZONES`,
  `GEOFABRIK_BASE_URL`, `GEOFABRIK_CATALOG_URL` (v1.7),
  `ADMIN_TOKEN` (v1.8),
  **`AUX_MM_PREPARE_TIMEOUT_S`** (v1.10, Phase E).
- **`/opt/hermes-api/` group-writable** (v1.10) : `sudo chown -R
  root:hermes-api /opt/hermes-api && sudo chmod -R g+w /opt/hermes-api`.
  Permet `pip install` et `pytest.ini` sans sudo. **Sans risque runtime** :
  `ProtectSystem=strict` dans `hermes-api.service` prime sur les
  permissions POSIX (le service ne peut pas modifier son code).

### Veille & réveil

- **Veille automatique** : si le serveur ne doit pas s'endormir (build
  très long), un fichier `build.lock` est posé par l'API.
- **v1.10** : si une préparation aux est en cours (`mm/` 5-15 min), un
  fichier `aux-prepare.lock` est posé. Signal `aux-prepare-lock` ajouté
  à `hermes-idle-check.sh`. Flag `--ignore-aux` pour dry-run.
- **Réveil WoL** : nécessite la box Bouygues et l'app *Wake Me Up*
  (ou future intégration dans l'app M1).
- **Journal idle** : `journalctl -t hermes-idle` pour la cause des
  skips (`build-lock`, **`aux-prepare-lock`**, `ssh`, `connection`)
  et des décisions de veille.

### ORS

- **ORS multi-régions** : 2 profils max sur 943 Mo PBF avec `-Xmx4g`.
  Swap commence à bouger (~15 Mo) — surveiller si on ajoute une région.
- **Limite ORS 100 km** : conservée comme garde-fou. L'app M1
  découpe en segments ≤ 50 km et concatène (T47).
- **Restart ORS** : ~70 s avant `ready` sur PACA (2 profils). Prévoir
  côté app M1 (T46).

### Datasets & polygones

- **Polygones custom** : stockés dans `/srv/hermes/polygons/`,
  un fichier `.geojson` par polygone + `index.json`. Namespace
  séparé des régions (T51). CRUD via `/api/v1/polygons` (T54).
- **`index.json` auto-nettoyé** (T57-C) : disparaît automatiquement
  quand il n'y a plus de polygones.
- **Mode `bbox` de `POST /datasets`** : supprimé (T52). Utiliser
  `regions` ou `zones` (XOR).
- **Clipping osmium** : mode zones utilise `--strategy=complete_ways`.
  Routes à cheval incluses en entier. Dataset final plus petit qu'un
  dataset région (gain mesuré 98 % D.6).
- **Bbox pure** (T57-D) : statu quo assumé. Extraction parfois
  conservatrice (16 s mesurés sur Nice-Monaco).
- **Limites de dataset** : `MAX_DATASET_REGIONS`, `MAX_DATASET_AREA_KM2`,
  `MAX_DATASET_ZONES` paramétrables (T53). Modifier nécessite un
  restart `hermes-api`.
- **Mode zones et stale** : `stale=false` toujours (Q5.2), car le
  manifest ne stocke pas les régions sous-jacentes.

### Backend (v1.9)

- **Lifespan FastAPI** (T57-F) : plus de `@app.on_event("startup")`.
  Cleanup orphan extracts + budget check exécutés via `lifespan()`.
  Ajouter du code startup/shutdown → le mettre dans `lifespan()`,
  pas dans un nouveau `on_event`.
- **Budget cohérent** (T57-E) : `MAX_DATASET_REGIONS` (4) ×
  `OSMIUM_EXTRACT_TIMEOUT_S` (600 s) = 2400 s < `BUILD_TIMEOUT_S`
  (2700 s). Si un futur ajustement inverse la marge, un WARNING
  apparaît au démarrage. Ne pas ignorer ce WARNING.
- **Timestamps uniformes** (T57-H) : tous les timestamps écrits par
  hermes-api sont au format `YYYY-MM-DDTHH:MM:SSZ` (secondes + Z).
  Les anciens manifests avec µs + offset restent lisibles via
  `_parse_iso()`.
- **Défaut `BUILD_TIMEOUT_S`** (T57-B) : 2700 dans `config.py`,
  cohérent avec `hermes.conf`. Si `hermes.conf` devient illisible,
  fallback 2700 (pas 1800).

### Admin UI (v1.9)

- **UI admin** : vue unifiée 3 colonnes sur `/admin/`. Les URLs
  `/admin/regions` et `/admin/geofabrik` redirigent JS vers
  `/admin/?focus=…` (deep-links, bookmarks préservés).
- **Token UI** : `localStorage.hermes_admin_token` + header
  `X-Admin-Token` sur chaque `fetch`. Toolbar permanente + modal
  `<dialog>` natif.
- **Thème UI** : `hermes_admin_theme` (auto/light/dark).
- **Cache catalogue UI** : IndexedDB `hermes_admin`/`catalog`,
  TTL 24 h. **Bouton Rafraîchir** vide le cache + force fetch.
- **Filtre pays UI** : `hermes_admin_countries` (CSV), matching
  bilingue (slug + nom FR via `Intl.DisplayNames`). Défaut 1er
  lancement : `France, Italie, Suisse, Espagne`.
- **Limite download UI** : `hermes_admin_max_download_mb` (défaut 500),
  bloque les Ajouter si `size > limite` ou si agrégat sans taille.
- **Couleurs state UI** : vert (`current`), vert-jaune (`stale`),
  orange (`old`), rouge (`absent` — badges seulement, pas de
  polygone carte).
- **Régions configurées** : colorées par state sur la carte en
  permanence. Hover déclenche surbrillance bleue.
- **Dépendances CDN (UI)** : Pico.css, `@mdi/font`, `flagcdn.com`,
  Leaflet 1.9.4. Aucune dépendance ajoutée au venv.

### Sécurité & robustesse

- **Lock asyncio** : `regions_admin._OP_LOCK` protège `add_region` et
  `update_region` contre les races (double-clic UI, C3).
- **Normalisation lowercase** : `validate_region_id` retourne toujours
  l'id en minuscules. `"Monaco"` → `"monaco"` (C2, E9).
- **HEAD lazy** (E7) : `size` et `last_update` obtenus par HEAD
  Geofabrik, uniquement pour les `already_added`.
- **Bbox recalculée** (E16) : à chaque `POST`/`PUT /regions`, `bbox`
  est recalculée depuis la `geometry` Geofabrik.

### Geofabrik

- **Ajout région** : l'app admin télécharge depuis Geofabrik (whitelist
  `GEOFABRIK_BASE_URL`). Si une région manque, M1 affiche un message
  « région non disponible, contactez l'admin ».
- **Catalogue Geofabrik** : `GET /api/v1/geofabrik/regions`
  (cache 7 jours, E1–E7). URLs paramétrables (T56). Enveloppe
  `{fetched_at, regions}` (E6). `state` à 4 valeurs
  (`absent`/`current`/`stale`/`old`) avec priorité `stale > old > current`.

### Enrichissement géographique (v1.10)

#### Communes

- **`communes.geojson` PACA** : 27 Mo, 1 506 features (960 communes
  `admin_level=8`, 316 autres niveaux, 230 sans `admin_level` skippées).
- **`--geometry-types=polygon,multipolygon`** (A11) : sans, 45 Mo et
  48 351 features (42 220 parasites). Vérifier que l'option est
  présente dans tout futur script d'extraction.
- **Monaco = `admin_level=8`** (A4), pas 4. `admin_level=2` = pays,
  `10` = quartiers.
- **`_warned_countries`** (A5) : dédup warning pays manquant. 1 par
  pays par session. Sans : 900 warnings à chaque chargement PACA.
- **Chargement PACA** : 2.2 s (parse 27 Mo + STRtree). Appels suivants :
  17 ms. Bascule dataset : recharge ~2 s.
- **`DATASETS_ROOT`** (Phase E) : exposé comme constante module dans
  `aux.py`, permet 13 tests sans filesystem réel via `monkeypatch`.

#### Tunnels

- **Edge IDs entiers nus** (A2), pas de préfixe `w`. `wayIds: ["503230507"]`.
- **`--simplify osm-aware`** (A12) : préserve les OSM IDs. Sans :
  cohérence `edge_ids` ↔ `wayIds` non garantie.
- **`--candidates` + projection** (A13) : `--edge_ids` seul ne donne
  pas la position. `--candidates` fournit `projection` (WKT POINT) →
  projection sur trace → `startKm`/`endKm`.
- **`map_matching_2 --prepare` Monaco** : 0.18 s, 2.4 Mo.
  PACA : ~5-10 min (non mesuré précisément).
- **`chmod 750 mm/`** : dossier traversable obligatoire. `chmod -R 640`
  casse `GET /aux` (`mm.modifiedAt=null`).
- **Monaco = cas limite** (A15) : tunnels urbains non détectés.
  Détails dans `communes & tunnels.md` v1.10 §11.
- **Tunnels isolés (Tende, Fréjus, Cluse)** : restent détectables
  (aucune route alternative de surface). Validation Phase F attendue.

#### Aux

- **Lock `aux-prepare-lock`** (A14) : distinct de `build.lock`. Refus
  mutuel 409. Signal `aux-prepare-lock` ajouté à `hermes-idle-check.sh`.
- **`AUX_MM_PREPARE_TIMEOUT_S`** (v1.10) : 1800 s (30 min), couvre
  `mm/` PACA. Externalisé dans `hermes.conf`.
- **Handler logger explicite** : `logging.StreamHandler()` sur
  `hermes.communes`, `hermes.tunnels`, `hermes.aux`. Sans : INFO
  filtrés par root logger uvicorn (WARNING).
- **Fix Phase E** : `tunnels.active_dataset()` manquante (bug 500
  AttributeError). Ajoutée (même pattern que `communes.py`).
- **`GET /aux`** : `loadedInMemory` + `activeDataset` exposent le
  dataset actuellement en cache (diagnostic).
- **Un seul dataset en mémoire** : ~25-30 Mo RSS PACA (1276 relations).
  Bascule dataset décharge le précédent.

#### Tests v1.10

- **35 tests unitaires verts** : `test_communes.py` (13), `test_tunnels.py`
  (9), `test_aux.py` (13).
- **`pytest.ini`** : `pythonpath = .`, `testpaths = tests`. Sans, Pytest
  9.x échoue avec `ModuleNotFoundError: No module named 'app'`.
- **`/opt/hermes-api/` group-writable** : permet `pytest.ini` et
  `.pytest_cache/` sans sudo. Alternative : `pytest -p no:cacheprovider`.

#### Dette technique (v1.10)

- **Tunnels urbains denses** (D8, A15) : non résolus. Cas limite
  documenté. Prérequis : altitude barométrique brute + pré-filtre HMM.
  Hors scope v1.10. À réévaluer si un cas réel émerge.
- **Fallback OSM France** (T57 reportée v1.9) : non applicable v1.10.

---

*Plan v1.10 généré le 9 novembre 2026 — Phase 8 (Communes, Tunnels, Aux)
réalisée, décisions A1–A15 actées, 35 tests unitaires verts, amendements
reportés dans les 4 autres documents de référence.*