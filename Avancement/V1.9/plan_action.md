# Plan d'installation, de configuration et de développement — Serveur `hermes`

> **Version** 1.9 — 8 novembre 2026
> **Objet** : plan d'action pour finaliser `hermes`. Phases 0 à 5 réalisées,
> Phase 7 (spécifications serveur + implémentation) réalisée, Phase 6
> (post-traitement) à venir. T57 (clôture v1.9) intégralement réalisée.
> **Référence** : `ref_tech.md` v1.9, `hermes.md` v1.9, `hermes-api-contract.md` v1.9
> **Périmètre** : installation d'ORS (fait), contrôleur API (fait),
> accès distant (fait), veille (fait), tests de charge et validation (fait),
> spécifications serveur (fait), implémentation T50–T56 (fait),
> clôture T57 (fait).
> **Changements v1.9** : clôture intégrale des candidats T57-B à T57-J
> (session du 8 nov. 2026). 8 décisions traitées : correctifs backend
> (T57-B, C, E, F, H), refonte IHM (T57-I), statu quo documenté (T57-D),
> documentation (T57-J). Amendements v1.9 reportés dans les 3 autres
> documents de référence. Récapitulatif des éléments sensibles enrichi.
> Notes de suivi v1.9 ajoutées (lifespan, garde-fou budget, format
> timestamps, UI unifiée).
> **Changements v1.8** : Phase 7 passée de "spécifiée" à "réalisée"
> (implémentation D.1 à D.6, 6-7 nov. 2026). Toutes les décisions
> T50–T56 sont ✅. T57-A résolu (hermes.conf 640). T57-B à T57-J
> documentés comme candidats v1.9. Amendements E1–E18, C1–C4 reportés
> dans les 3 autres documents. Notes de suivi enrichies (Lock asyncio,
> state 4 valeurs, HEAD lazy, etc.).
> **Changements v1.7** : Phase 7 ajoutée (spécifications serveur M1/admin).
> Décisions T50–T56 (clipping osmium, polygones custom, suppression du
> mode bbox, limites paramétrables, app admin, URLs Geofabrik). T34/T45/T46
> passés à ✅. Notes de suivi enrichies (nouvelles variables, `/polygons`,
> app admin).
> **Changements v1.6** : phase 5 intégralement réalisée (5.0–5.6). Ajout
> des décisions T29–T46. Configuration unifiée `/etc/hermes/hermes.conf`
> (T35). ORS porté à `-Xmx4g` (T39), profils réduits à driving-car +
> cycling-road (T36). `ors@.service` durci (T41, T42). `_wait_ready`
> robuste (T37). Validation PBF en amont (T44).
> **Changements v1.5** : phase 4 réalisée (veille auto, réveil WoL,
> reprise). Décisions T23–T28.
> **Changements v1.4** : phase 3 réalisée et validée (ZeroTier 1.16.2).
> D6 différée. Décisions T21–T22.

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
9. Récapitulatif des éléments sensibles
10. Notes de suivi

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
**Statut** : ⏸️ Non démarrée. D3 et D4 à trancher.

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
✅ **Réalisé (spécification + implémentation D.3, D.4).**
- **T50** : clipping osmium (`osmium extract --strategy=complete_ways`)
  pour les datasets `zones`. Mode `regions` inchangé (merge).
- **T52** : suppression du mode `bbox` de `POST /datasets`.
  Payload accepte `regions` XOR `zones` (pas de mixte).

### 7.2 — Polygones custom (T51, T54)
✅ **Réalisé (spécification + implémentation D.2).**
- **T51** : stockage un fichier `.geojson` par polygone +
  `index.json` dans `/srv/hermes/polygons/`.
- **T54** : CRUD complet (`POST`, `GET`, `GET/{id}`, `PUT`,
  `DELETE`). Pas de PATCH, pas d'historique, pas de filtres.
  Validation `Polygon` uniquement, auto-fermeture, 1000 sommets max,
  arrondi 5 décimales, `id` fourni par M1, `bbox` calculée serveur.

### 7.3 — Limites paramétrables (T53)
✅ **Réalisé (spécification + implémentation D.1, D.3).**
- `MAX_DATASET_REGIONS=4` (régions PBF concernées)
- `MAX_DATASET_AREA_KM2=50000` (surface totale des zones)
- `MAX_DATASET_ZONES=100` (garde-fou anti-abus)
- Configurables dans `hermes.conf` pour suivre l'évolution matérielle.
- **Ordre de vérification** (v1.8) : MAX_ZONES avant resolve_zones
  (fail fast), MAX_REGIONS après résolution, MAX_AREA_KM2 après calcul
  de surface (mode zones).

### 7.4 — App admin et catalogue Geofabrik (T55, T56)
✅ **Réalisé (spécification + implémentation D.5).**
- **T55** : UI web servie par `hermes-api` sur `/admin` (Jinja2 + SPA JS),
  auth par token (`X-Admin-Token`), catalogue Geofabrik consultable,
  endpoints `POST/PUT/DELETE /regions`. Mise à jour ne reconstruit
  pas les datasets ; signalement via `affected_datasets` et `stale`.
- **T56** : `GEOFABRIK_BASE_URL` et `GEOFABRIK_CATALOG_URL`
  paramétrables. Champ `geofabrik_id` dans `regions.json` pour
  reconstruire les URLs de mise à jour. Fallback OSM France reporté
  (T57 non validée).

### 7.5 — Documentation
✅ **Réalisé.**
- `ref_tech.md` v1.9 : §2.4, §5.1, §5.4, §5.5, §5.6, §6.3, §6.4,
  §6.5, §6.6, §6.9, §6.10, §13 (T50–T56 ✅, T57-A à T57-J ✅).
- `plan_action.md` v1.9 : ce document.
- `hermes.md` v1.9 : §3, §4, §5, §7, §8, §9, §11.
- `hermes-api-contract.md` v1.9 : §1.2, §1.3, §1.6, §1.7 (réécrit),
  §6, §9, §10, §11 (réécrit pour la refonte T57-I).

### 7.6 — Implémentation (étape D, 6–7 nov. 2026)
✅ **Réalisé.**

**D.1** — `hermes.conf` + `config.py` (T53, T56, T55)
  - 6 variables : `MAX_DATASET_REGIONS`, `MAX_DATASET_AREA_KM2`,
    `MAX_DATASET_ZONES`, `GEOFABRIK_BASE_URL`, `GEOFABRIK_CATALOG_URL`,
    `ADMIN_TOKEN`
  - Helpers `_get_int_new` / `_get_str_new` (warning + fallback)
  - Durée : ~30 min

**D.2** — `polygons.py` + endpoints `/polygons` (T51, T54)
  - Module `polygons.py` : validation géométrique, `O_CREAT|O_EXCL`,
    `index.json`, `rebuild_index`, CRUD
  - 5 routes (`GET`, `GET/{id}`, `POST`, `PUT`, `DELETE`)
  - Drop-in `rwpaths.conf` (`/srv/hermes/polygons`)
  - `polygon_area_km2` ajouté (D.3)
  - Durée : ~3 h

**D.3** — `main.py` : `POST /datasets` avec `zones` (T52)
  - `DatasetCreate` refondu (`bbox` retiré, `zones` ajouté)
  - `Manifest` aligné v1.7 (`regions`/`zones` optionnels)
  - `BoundingBox` supprimé
  - XOR neutre (messages support, Q2.1 ter)
  - 3 limites T53 validées (fail fast MAX_ZONES)
  - `resolve_zones`, `bbox_union`, `regions_intersecting_bbox` ajoutés
  - Durée : ~1 h

**D.4** — `datasets.py` : clipping osmium (T50)
  - `_build_pbf_zones` : génération `.geojson` purs (Feature),
    `osmium extract --strategy=complete_ways`, merge
  - 3 niveaux de nettoyage `extracts/` (finally + début prepare + startup hook)
  - `OSMIUM_EXTRACT_TIMEOUT_S = 600` par région
  - `asyncio.Lock _OP_LOCK` ajouté (C3, anti-race)
  - Durée : ~3 h

**D.5** — Endpoints admin + catalogue Geofabrik (T55, T56)
  - `auth.py` : `require_admin` (X-Admin-Token, hmac.compare_digest)
  - `geofabrik.py` : fetch catalogue, cache 7j, transform (path
    reconstruction), enrich_catalog (state 4 valeurs, HEAD lazy)
  - `regions_admin.py` : `add_region`, `update_region`, `delete_region`,
    `validate_region_id` (lowercase auto), download streaming + osmium fileinfo
  - 4 routes admin (`POST/PUT/DELETE /regions`, `GET /geofabrik/regions`)
  - `stale` dans `GET /datasets`, `geofabrik_id`/`updated_at` dans `GET /regions`
  - 3 pages UI admin (`/admin/`, `/admin/regions`, `/admin/geofabrik`)
  - Jinja2 3.1.6 + MarkupSafe 3.0.4 installés
  - Migration `regions.json` (`geofabrik_id` + `updated_at`)
  - Drop-in `rwpaths-pbf.conf` (`/srv/hermes/pbf`)
  - Correctifs testés : C1 (migration Monaco), C2 (lowercase),
    C3 (Lock), C4 (id local dans UI)
  - Durée : ~6 h

**D.6** — Tests bout-en-bout (7 nov. 2026)
  - Rebuild PACA (525 s, stale=false, 1,75 Go)
  - Dataset `test-monaco-ds` mode regions (15 s, 133 Mo)
  - Dataset `test-zones-nice-monaco` mode zones (80 s, 143 Mo,
    gain 98 % vs sources)
  - Routage transfrontalier Nice↔Monaco (driving-car 21,2 km,
    cycling-road 20,7 km)
  - Test propagation `stale` après `DELETE /regions/monaco`
  - Test rebuild PACA (DELETE + POST)
  - Test code ORS 2010 (Sainte-Victoire, hors réseau routable)
  - Cleanup (suppression datasets test + polygone + re-add monaco)
  - Durée : ~25 min

**Bilan étape D** : 6 sous-étapes, ~40 sous-lots, ~200 points de
contrôle, ~14 h de travail cumulées. Toutes les décisions T50–T56
implémentées et validées.

### 7.7 — Amendements v1.8

Reportés dans les 4 documents de référence :
- **E1–E7** : `GET /geofabrik/regions` (enveloppe, 11 champs,
  `state` 4 valeurs, `?refresh`, HEAD lazy)
- **E8** : `regions.json` = `hermes-api:hermes-datasets 640`
- **E9** : validation `id` région + lowercase auto
- **E10** : `ADMIN_TOKEN` dans `hermes.conf`
- **E11** : drop-in `rwpaths-pbf.conf`
- **E12** : ACL `/srv/hermes/pbf`
- **E13** : `GET /api/v1/regions` enrichi (`geofabrik_id`, `updated_at`)
- **E14** : path traversal bloqué au router + `validate_region_id`
- **E15** : `affected_datasets` = `[{id, status, stale}]`
- **E16** : `bbox` recalculée à `POST`/`PUT /regions`
- **E17–E18** : UI admin (Jinja2 + SPA JS, 3 pages)
- **C1–C4** : correctifs issus des tests (Monaco, lowercase, Lock, UI)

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

Détails :

- **T57-A** ✅ Résolu v1.8 (D.7.0). `hermes.conf` en 640 root:hermes-api.
  Le token admin n'est plus lisible par jmbaubet.

- **T57-B** ✅ Résolu v1.9. Défaut `BUILD_TIMEOUT_S` dans `config.py`
  aligné sur 2700 (au lieu de 1800). Cohérence avec la config unifiée T35.
  Aucun impact runtime (le fichier `hermes.conf` est lu), mais évite un
  fallback silencieux à 1800 si `hermes.conf` devient illisible.
  **Fichier modifié** : `config.py` (1 ligne).

- **T57-C** ✅ Résolu v1.9. `polygons._write_index()` supprime
  `index.json` quand l'index devient vide (au lieu de laisser `{}`).
  Couvre automatiquement `delete_polygon` (dernier polygone) et
  `rebuild_index()` (dossier vide). Comportement de `_read_index()`
  inchangé. **Fichier modifié** : `polygons.py` (1 fonction).

- **T57-D** ✅ Résolu v1.9 — statu quo assumé. `regions_intersecting_bbox`
  reste une intersection bbox pure. Choix de sécurité documenté : un
  faux positif (~16 s d'extraction inutile) est préférable à un faux
  négatif (région oubliée = dataset incomplet = routes cassées
  silencieusement). Gain potentiel (~80 % du gaspillage) non jugé
  critique face au risque asymétrique. Reconsidérer si un build zones
  dure > 3 min avec un résultat < 100 Mo. **Aucun fichier modifié**
  (décision documentaire).

- **T57-E** ✅ Résolu v1.9. Garde-fou au démarrage via `lifespan()` :
  WARNING si `MAX_DATASET_REGIONS × OSMIUM_EXTRACT_TIMEOUT_S >
  BUILD_TIMEOUT_S`. Marge actuelle : 4 × 600 = 2400 s sous 2700 s
  (300 s). Validé par test négatif (MAX=5 → WARNING).
  **Fichier modifié** : `main.py` (fonction `lifespan`, fusionné T57-F).

- **T57-F** ✅ Résolu v1.9. Migration `@app.on_event("startup")` →
  `lifespan` FastAPI (`asynccontextmanager`). Les 2 hooks historiques
  (`_on_startup_cleanup`, `_on_startup_budget_check`) sont fusionnés
  dans `lifespan()` passée à `FastAPI(lifespan=...)`. Plus de
  `DeprecationWarning` au démarrage. Comportement runtime identique
  (cleanup + budget check exécutés une fois au startup, rien au
  shutdown). Preuve : test négatif MAX=5 → 1 seule occurrence du
  WARNING (vs 2 avant). **Fichier modifié** : `main.py`
  (import + fonction `lifespan` + suppression des 2 hooks).

- **T57-G** ✅ Résolu v1.8 (D.5, migration). Champ `geofabrik_id` ajouté
  dans `regions.json` pour les 3 régions existantes.

- **T57-H** ✅ Résolu v1.9. `created_at` des `manifest.json` uniformisé
  sur le format `YYYY-MM-DDTHH:MM:SSZ` (secondes + Z), via
  `datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")`, comme
  `updated_at` de `regions.json` et les timestamps de `polygons.py`.
  Anciens manifests (`isoformat()` avec µs + offset) restent lisibles
  grâce à `datasets._parse_iso()` (robuste aux 2 formats).
  **Fichier modifié** : `main.py` (1 ligne).

- **T57-I** ✅ Résolu v1.9. Refonte complète de l'IHM admin :
  - Front-end pur (HTML/CSS/JS dans les 4 templates Jinja2)
  - Pico.css (CDN) densifié via surcharge de variables CSS
  - Vue unifiée `/admin/` en 3 colonnes : Catalogue | Carte | Régions
  - Thème clair/sombre/auto avec persistance localStorage
  - Auth : toolbar permanente + modal token + overlay
  - Cache IndexedDB du catalogue Geofabrik (TTL 24 h, ~3 Mo)
  - Drapeaux via `flagcdn.com` (CDN), icônes via `@mdi/font` (CDN)
  - Traduction FR des continents/pays (`Intl.DisplayNames` natif)
  - Filtre par pays persistant (localStorage), bilingue (slug + FR)
  - Garde-fou téléchargement (limite 500 Mo, configurable)
  - URLs `/admin/regions` et `/admin/geofabrik` conservées
    (redirection JS vers `/admin/?focus=…`)
  - Comportement fonctionnel inchangé (mêmes 3 actions CRUD, auth, API)
  **Fichiers modifiés** : `base.html`, `index.html`, `regions.html`,
  `geofabrik.html` (4 templates).

- **T57-J** ✅ Résolu v1.9 — documentation uniquement. Découpage 5h.5
  (formulaires HTML classiques) resté au stade de projet, jamais
  implémenté (D.5 a retenu SPA + fetch). Vérifié : aucune référence
  résiduelle dans les sections actives des 4 documents de référence.
  **Aucun fichier code modifié**.

### 7.9 — Session v1.9 : clôture T57 (8 nov. 2026)

Session consacrée à la clôture des candidats T57 identifiés en v1.8.
Huit décisions traitées, validées à chaque étape par test bout-en-bout.

**Ordre d'exécution** :

1. **T57-B** : `sed` sur `config.py` (1 ligne). Test : runtime
   `BUILD_TIMEOUT_S = 2700` confirmé après restart.
2. **T57-E** : ajout fonction `_on_startup_budget_check` dans `main.py`
   (avant T57-F). Test négatif (`MAX_DATASET_REGIONS=5`) → WARNING
   affiché dans les logs. Validation du message et du calcul.
3. **T57-F** : migration `@app.on_event` → `lifespan`, en 3 sous-étapes
   (préparation → branchement → suppression des hooks). Test négatif
   après : 1 seule occurrence du WARNING (vs 2 avant migration), preuve
   de la fusion réussie.
4. **T57-H** : `sed` sur `main.py` (1 ligne `isoformat` → `strftime`).
   Test : création d'un dataset jetable `test-t57h`, vérification
   `created_at = '2026-11-08T16:19:29Z'` (format conforme).
5. **T57-C** : patch `_write_index` dans `polygons.py` (1 fonction).
   Test : création + suppression d'un polygone jetable, vérification
   `index.json` disparaît quand le dernier polygone est supprimé.
6. **T57-D** : décision statu quo, aucun code modifié. Justification
   documentée (risque asymétrique faux positif vs faux négatif).
7. **T57-I** : refonte IHM, ~10 itérations successives avec captures
   d'écran pour ajuster. Détails dans `hermes-api-contract.md` §11.
8. **T57-J** : vérification documentaire, aucune référence résiduelle
   dans les sections actives.

**Incidents résolus** :
- `IndentationError` sur `main.py` ligne 53 lors de la première
  tentative T57-E (rollback, correction manuelle, reprise).
- Page blanche sur `/admin/` après T57-I : `index.html` avait été
  écrasé par le contenu de `base.html` (rollback depuis backup,
  restauration, vérification Jinja2).

**Tests finaux** : 4 URLs à `200` après chaque décision, comportement
runtime validé par tests négatifs (MAX=5 → WARNING 1×, index.json
disparu, created_at Z).

**Durée** : ~3 h cumulées sur la session (hors pauses).

**État final** : v1.9 close, tous les candidats T57 résolus ou
explicitement statu quo. Aucune dette technique restante sur les
décisions ouvertes.

---

## Récapitulatif des éléments sensibles

| Élément                                   | Phase | Statut          |     |
| ----------------------------------------- | ----- | --------------- | --- |
| Socle système (comptes, swap, WoL)        | 0     | ✅ Fait          |     |
| ORS installé + dataset PACA               | 1     | ✅ Fait          |     |
| Contrôleur FastAPI (`/api/v1/*`)          | 2     | ✅ Fait          |     |
| ZeroTier (10.15.58.131)                   | 3     | ✅ Fait          |     |
| Timer de veille (`hermes-idle`)           | 4.3   | ✅ Fait          |     |
| Réveil WoL (Box FAI)                      | 4.2   | ✅ Fait          |     |
| Script `hermes-idle-check.sh`             | 4.3   | ✅ Fait          |     |
| Endpoint `/ping`                          | 4.3   | ✅ Fait          |     |
| Build lock (`/run/hermes-api/build.lock`) | 4.3   | ✅ Fait          |     |
| Drop-in reprise (`hermes-resume.conf`)    | 4.3   | ✅ Fait          |     |
| Test cycle réel veille/réveil             | 4.4   | ✅ Fait          |     |
| Contrat d'interface client                | 4.5   | ✅ Fait          |     |
| Détection d'inactivité (D1)               | 4.1   | ✅ Résolue       |     |
| Baseline mémoire (ORS arrêté)             | 5.1   | ✅ Fait          |     |
| Charge 3×30 (ORS PACA)                    | 5.2   | ✅ Fait          |     |
| Dataset multi-régions PACA + IT           | 5.3   | ✅ Fait          |     |
| Routage transfrontalier                   | 5.3   | ✅ Fait          |     |
| Cycle client M1 simulé                    | 5.4   | ✅ Fait (manuel) |     |
| Tests dégradés T31                        | 5.5   | ✅ Fait (4/4)    |     |
| `/etc/hermes/hermes.conf` unifié          | T35   | ✅ Fait          |     |
| ORS 2 profils (car + road)                | T36   | ✅ Fait          |     |
| `_wait_ready` robuste                     | T37   | ✅ Fait          |     |
| `logs/` dataset + ReadWritePaths          | T38   | ✅ Fait          |     |
| `-Xmx4g`                                  | T39   | ✅ Fait          |     |
| `SuccessExitStatus=143`                   | T41   | ✅ Fait          |     |
| `StartLimitBurst=5`                       | T42   | ✅ Fait          |     |
| `logger` + `exit 0` idle                  | T43   | ✅ Fait          |     |
| Validation PBF en amont                   | T44   | ✅ Fait          |     |
| Champ `poly` (contours)                   | T34   | ✅ Réalisée (T48) |     |
| `maximum_distance` (100 km)               | T40   | ✅ Fermée (T47)  |     |
| Fix script M1 (`last_alive`)              | T45   | ✅ Réalisée      |     |
| Doc reprise ORS ~70 s                     | T46   | ✅ Fait (§9 hermes.md) |  |
| Découpage M1 ≤ 50 km                      | T47   | ✅ Réalisée      |     |
| Endpoint `GET /regions`                   | T48   | ✅ Réalisée      |     |
| Poly PACA (contour réel)                  | T49   | ✅ Réalisée      |     |
| Clipping osmium (mode zones)              | T50   | ✅ Réalisée (D.4) |     |
| Stockage polygones custom                 | T51   | ✅ Réalisée (D.2) |     |
| Suppression mode bbox                     | T52   | ✅ Réalisée (D.3) |     |
| Limites paramétrables (`hermes.conf`)     | T53   | ✅ Réalisée (D.1, D.3) |     |
| CRUD `/polygons`                          | T54   | ✅ Réalisée (D.2) |     |
| App admin (UI web + token)                | T55   | ✅ Réalisée (D.5) |     |
| URLs Geofabrik paramétrables              | T56   | ✅ Réalisée (D.1, D.5) |     |
| `hermes.conf` en 640 root:hermes-api      | T57-A | ✅ Résolu (v1.8)  |     |
| Défaut `BUILD_TIMEOUT_S` 2700             | T57-B | ✅ Résolu (v1.9)  |     |
| `index.json` supprimé si vide             | T57-C | ✅ Résolu (v1.9)  |     |
| bbox pure conservée (statu quo)           | T57-D | ✅ Résolu (v1.9)  |     |
| Garde-fou budget au démarrage             | T57-E | ✅ Résolu (v1.9)  |     |
| `on_event` → `lifespan`                   | T57-F | ✅ Résolu (v1.9)  |     |
| `geofabrik_id` manquant                   | T57-G | ✅ Résolu (v1.8, D.5) |     |
| Timestamps uniformisés (Z)                | T57-H | ✅ Résolu (v1.9)  |     |
| Refonte IHM admin                         | T57-I | ✅ Résolu (v1.9)  |     |
| Découpage 5h.5 obsolète (doc)             | T57-J | ✅ Résolu (v1.9)  |     |

---

## Notes de suivi (v1.9)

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
  `ADMIN_TOKEN` (v1.8).
  Configurables sans redémarrage d'ORS (sauf `ORS_JAVA_XMX`).
  Restart `hermes-api.service` nécessaire pour les autres.

### Veille & réveil

- **Veille automatique** : si le serveur ne doit pas s'endormir (build
  très long), un fichier `build.lock` est posé par l'API.
- **Réveil WoL** : nécessite la box Bouygues et l'app *Wake Me Up*
  (ou future intégration dans l'app M1).
- **Journal idle** : `journalctl -t hermes-idle` pour la cause des
  skips (`build-lock`, `ssh`, `connection`) et des décisions de veille.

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
  Validation stricte (`Polygon` uniquement, 1000 sommets max,
  arrondi 5 décimales).
- **`index.json` auto-nettoyé** (T57-C) : disparaît automatiquement
  quand il n'y a plus de polygones. Ne pas s'inquiéter s'il est
  absent quand le dossier est vide — `_read_index()` retourne `{}`
  que le fichier existe ou non.
- **Mode `bbox` de `POST /datasets`** : supprimé (T52). Utiliser
  `regions` ou `zones` (XOR).
- **Clipping osmium** : mode zones utilise `--strategy=complete_ways`.
  Routes à cheval incluses en entier (routage ORS fiable). Dataset
  final plus petit qu'un dataset région (gain mesuré 98 % D.6).
- **Bbox pure** (T57-D) : statu quo assumé. Extraction parfois
  conservatrice (16 s mesurés sur Nice-Monaco), risque asymétrique
  documenté.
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

---

*Plan v1.9 généré le 8 novembre 2026 — Phase 7 et clôture T57
réalisées (étape D D.1 à D.6 + session T57 v1.9), amendements
reportés dans les 4 documents de référence.*