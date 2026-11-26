================================================================================
RÉFÉRENCE TECHNIQUE — SERVEUR `hermes`
Serveur OSM local, Mac mini 2012 — Ubuntu 24.04.5, ORS natif, sans Docker
Version 1.9 — 8 novembre 2026
Référence : plan_action.md v1.8, hermes.md v1.9, hermes-api-contract.md v1.9
================================================================================

Changements v1.9 (par rapport à v1.8) — clôture des candidats T57 :
  - §2.4 : défaut `BUILD_TIMEOUT_S` dans config.py aligné sur 2700
    (au lieu de 1800), cohérent avec hermes.conf (T57-B). Ajout d'une
    note sur le garde-fou budget au démarrage (T57-E) qui était déjà
    présent en v1.8 (implémenté en v1.9 via lifespan).
  - §5.4 : `polygons._write_index()` supprime `index.json` quand l'index
    devient vide (T57-C). Comportement de `_read_index()` inchangé.
  - §5.5 : bbox grossier marqué « statu quo assumé » (T57-D).
    Niveau 3 cleanup passe par `lifespan()` au lieu de
    `@app.on_event("startup")` (T57-F).
  - §6.4 : section Lifecycle formalisée (lifespan FastAPI, fusion des
    2 hooks historiques).
  - §6.6 : note T57-E référence `lifespan()` (au lieu du hook
    `_on_startup_budget_check`, disparu).
  - §6.10 : UI admin réécrite pour la refonte v1.9 (T57-I) — vue
    unifiée 3 colonnes, Pico.css, cache IndexedDB, drapeaux flagcdn,
    icônes MDI, traduction FR via Intl.DisplayNames.
  - §13 : T57-A, T57-B, T57-C, T57-D, T57-E, T57-F, T57-G, T57-H, T57-I,
    T57-J toutes marquées ✅ Résolues. v1.9 close.
  - Aucun changement matériel ni installation.
  - Aucune dépendance ajoutée (les CDN flagcdn/MDI/Pico sont côté
    navigateur, pas côté serveur).

Changements v1.8 (par rapport à v1.7) :
  - Implémentation complète des décisions T50 à T56 (étape D : D.1 à D.6).
  - §2.4 : ajout de ADMIN_TOKEN (T55), OSMIUM_EXTRACT_TIMEOUT_S,
    GEOFABRIK_DOWNLOAD_TIMEOUT_S, POLYGONS_DIR (constantes code).
  - §5 : §5.4 (polygones custom, réalisé), §5.5 (regions.json enrichi avec
    geofabrik_id + updated_at), §5.6 (drop-in rwpaths-pbf.conf + ACL pbf).
  - §6.3 : ajout des 9 nouvelles routes (5 /polygons, 3 /regions admin,
    1 /geofabrik/regions), stale dans GET /datasets, geofabrik_id + updated_at
    dans GET /regions.
  - §6.4 : Jinja2 ajouté au venv (UI admin).
  - §6.5–6.10 : détails d'implémentation (XOR neutre, limites T53, clipping
    osmium, normalisation lowercase, Lock asyncio, state à 4 valeurs, HEAD lazy).
  - §13 : T50–T56 passées en ✅ Réalisées. T57-A résolu (hermes.conf en 640).
    T57-B à T57-J documentés comme candidats.
  - §11 : phases 0–5 ✅, Phase 7 ✅ (implémentée), Phase 6 ⏸️.
  - Aucun changement matériel ni installation.
  - Dépendance ajoutée : Jinja2 3.1.6 + MarkupSafe 3.0.4 (UI admin).

Changements v1.7 (par rapport à v1.6) :
  - Spécifications serveur complétées pour l'app M1 et l'app admin
    (T50–T56) : datasets custom par polygones (clipping osmium), CRUD
    /polygons, catalogue Geofabrik, endpoints admin, paramétrage des
    limites et des URLs de téléchargement.
  - §2.4 : ajout de 5 variables (limites + URLs Geofabrik).
  - §5.1 : ajout du champ geofabrik_id dans regions.json.
  - §5.4 (nouveau) : stockage des polygones custom.
  - §6.3 : routes enrichies.
  - §6.5 : POST /datasets accepte regions XOR zones (bbox supprimé).
  - §6.6 : prepare_dataset gère extract (zones) ou merge (regions).
  - §6.9, §6.10 (nouveaux) : validation polygones, endpoints admin.
  - Décisions T50 à T56.

Changements v1.6 (par rapport à v1.5) :
  - Phase 5 réalisée et validée le 5 novembre 2026.
  - Configuration unifiée /etc/hermes/hermes.conf (T35).
  - ORS -Xmx4g (T39), profils driving-car + cycling-road (T36).
  - ors@.service : EnvironmentFile, SuccessExitStatus=143 (T41),
    StartLimitBurst=5 / StartLimitIntervalSec=300 (T42).
  - hermes-idle-check.sh : logger cause + exit 0 (T33, T43).
  - hermes-api : _wait_ready robuste (T37), validation PBF (T44).
  - Décisions T29–T49.

Changements v1.5 (par rapport à v1.4) :
  - Phase 4 réalisée et validée le 5 novembre 2026.
  - Correction des noms d'interfaces réseau : enp1s0f0, wlp2s0b1.
  - Timer systemd, script idle-check, /etc/hermes/idle.conf.
  - Middleware FastAPI et endpoint /ping.
  - Décisions T23–T28.

Changements v1.4 (par rapport à v1.3) :
  - Phase 3 réalisée et validée : ZeroTier, accès distant.
  - Bascule du bind hermes-api sur 10.15.58.131:9000 (T21).
  - D6 différée (T22).

================================================================================
1. CONTEXTE ET OBJECTIFS
================================================================================

`hermes` est un serveur backend dédié au traitement de traces GPX et au
routage vélo/automobile. Il fonctionne en réseau local et est accessible à
distance via un réseau ZeroTier privé, sans exposition publique sur Internet.

1.1 Ce que fait `hermes`
  - Routage vélo de route et automobile via ORS
  - Map-matching de traces GPS
  - Altimétrie native ORS
  - Génération de datasets ad hoc :
    * par région(s) entière(s) (merge des PBF)
    * par zone(s) custom (clipping osmium, T50)
  - Gestion des polygones custom (CRUD, T51/T54) — réalisé D.2
  - Gestion des instances ORS
  - Mise en veille automatique et réveil WoL (Phase 4)
  - Validation charge / robustesse (Phase 5)
  - Administration des régions et catalogue Geofabrik (T55/T56) — réalisé D.5
  - UI web admin unifiée (Jinja2 + SPA JS) sur /admin — réalisée D.5,
    refondue v1.9 (T57-I)

1.2 Ce que `hermes` ne fait pas
  - Aucune interface web pour M1 (app M1 est le client)
  - Une seule UI web pour l'admin (T55), servie par hermes-api
  - Aucun post-traitement des communes/tunnels (D3)
  - Aucune exposition publique (ZeroTier)
  - Aucun conteneur Docker

================================================================================
2. MATÉRIEL ET SYSTÈME
================================================================================

2.1 Matériel
  Modèle           : Mac mini 2012, Intel Core i5 2,5 GHz
  RAM              : 8 Go
  Réseau           : Ethernet (enp1s0f0) + Wi-Fi (wlp2s0b1)

2.2 Système d'exploitation
  OS               : Ubuntu 24.04.5 Server
  Java             : openjdk 17.0.20.1
  Python           : python3 + python3-venv (3.12.3)
  Autres           : osmium-tool 1.16.0, acl, logrotate, zerotier-one 1.16.2,
                     psutil 7.2.2, jq, Jinja2 3.1.6, MarkupSafe 3.0.4
                     (dans le venv hermes-api)

2.3 Comptes et groupes
  Compte admin     : jmbaubet
  Compte service   : ors, hermes-api
  Groupes          : hermes-datasets, systemd-journal

2.4 Configuration unifiée (T35, T53, T55, T56)
  Fichier          : /etc/hermes/hermes.conf
  Permissions      : root:hermes-api, mode 640 (T57-A, v1.8)
                     → root (owner) et hermes-api (group) peuvent lire
                     → ors ne peut pas lire directement ; systemd lit le
                       fichier en root via EnvironmentFile= avant de
                       démarrer le process ors.
  Format           : KEY=VALUE (shell-compatible)
  Variables        :
    IDLE_GRACE_MINUTES    = 15
    BUILD_TIMEOUT_S       = 2700   (45 min)
    ORS_JAVA_XMX          = -Xmx4g
    MAX_DATASET_REGIONS   = 4       (T53)
    MAX_DATASET_AREA_KM2  = 50000   (T53)
    MAX_DATASET_ZONES     = 100     (T53)
    GEOFABRIK_BASE_URL    = https://download.geofabrik.de       (T56)
    GEOFABRIK_CATALOG_URL = https://download.geofabrik.de/index-v1.json (T56)
    ADMIN_TOKEN           = <64 chars hex, openssl rand -hex 32> (T55)
  Consommateurs    :
    - hermes-idle-check.sh (source)
    - hermes-api/app/config.py (parseur)
    - ors@.service (EnvironmentFile)

  Constantes code (config.py, non externalisées)
  ----------------------------------------------
  Chemin          : /srv/hermes/polygons/ (POLYGONS_DIR, T51)
  Timeouts        : OSMIUM_MERGE_TIMEOUT_S = 10*60 (hérité v1.7)
                    OSMIUM_EXTRACT_TIMEOUT_S = 10*60 (D.4, par région)
                    GEOFABRIK_DOWNLOAD_TIMEOUT_S = 10*60 (D.5, par téléch.)
  Health poll     : HEALTH_POLL_INTERVAL_S = 3
  Log tail        : LOG_TAIL_LINES = 50

  Défauts config.py (fallback si hermes.conf illisible)
  -----------------------------------------------------
  BUILD_TIMEOUT_S       : 2700 (T57-B, v1.9 — était 1800 en v1.8)
  MAX_DATASET_REGIONS   : 4
  MAX_DATASET_AREA_KM2  : 50000
  MAX_DATASET_ZONES     : 100

  Note (T57-E) : le budget MAX_DATASET_REGIONS × OSMIUM_EXTRACT_TIMEOUT_S
                 est vérifié au startup via lifespan(). WARNING si
                 > BUILD_TIMEOUT_S. Marge actuelle : 4 × 600 = 2400 s
                 sous 2700 s (300 s de marge).

================================================================================
3. RÉSEAU ET ACCÈS
================================================================================

3.1 Interfaces réseau
  enp1s0f0         : 192.168.1.210/24 (WoL, MAC 68:5b:35:a8:5c:65)
  wlp2s0b1         : 192.168.1.211/24 (Route par défaut)
  ZeroTier         : 10.15.58.131/24

3.2 Wake-on-LAN
  Interface        : enp1s0f0
  MAC              : 68:5b:35:a8:5c:65
  État             : Fonctionnel (S3), testé en Phase 5 (5.4)
  Mécanisme        : Box FAI Bouygues (IP publique 87.91.31.205)
                     Service WoL natif activé. Relais vers le LAN.
                     App M1 peut utiliser ce mécanisme (port UDP 9).

3.3 Accès distant (ZeroTier)
  Network ID       : 08752e18b13fb847
  IP hermes        : 10.15.58.131
  IP Mac M1        : 10.15.58.56
  IP PC Win        : 10.15.58.162

3.4 Pare-feu
  Aucun pare-feu local. Services sur ZeroTier ou 127.0.0.1.

================================================================================
4. MOTEUR DE ROUTAGE ORS
================================================================================
(Inchangé v1.7, sauf détails d'implémentation)

  Java heap        : -Xmx4g (T39)
  Profils actifs   : driving-car, cycling-road (T36)
  maximum_distance : limite ORS par défaut 100 km (code 2004 au-delà)
                     Conservée (T47). M1 découpe en segments ≤ 50 km.
  Codes ORS connus : 2004 (>100 km), 2010 (point non routable),
                     2099 (pas de connexion)

================================================================================
5. DATASETS, RÉGIONS ET POLYGONES
================================================================================

5.1 regions.json
  Chemin           : /srv/hermes/pbf/regions.json
  Permissions      : hermes-api:hermes-datasets 640 (E8, v1.8)
                     → hermes-api écrit (T55), hermes-datasets lit
                     → mode forcé à 640 dans _write_regions_json
  Format           : { "<clé>": { "bbox": [minLon, minLat, maxLon, maxLat],
                                  "pbf": "<fichier local>",
                                  "poly": "<fichier .poly> (null si absent)",
                                  "geofabrik_id": "<id Geofabrik> (T56)",
                                  "updated_at": "<ISO 8601 UTC>" } }
  Régions indexées : provence-alpes-cote-dazur (avec poly, avec geofabrik_id),
                     italy-nord-ovest (avec poly, avec geofabrik_id),
                     monaco (ajouté en D.6, avec poly, avec geofabrik_id)
  Rôle             : contours GeoJSON (GET /api/v1/regions, T48),
                     base pour l'admin (POST/PUT/DELETE /regions, T55),
                     reconstruction des URLs de mise à jour (T56),
                     calcul de stale (GET /datasets), calcul affected_datasets
  Note             : les builds avec `regions: [...]` ne lisent PAS
                     regions.json ; seuls les PBF sur disque sont vérifiés.
  Note             : le champ bbox reste une métadonnée (indexation,
                     affichage, validation rapide) ; il n'est plus un
                     mode d'entrée de POST /datasets (T52).
  Note             : updated_at est comparé à manifest.created_at pour
                     calculer stale (T55).
  Note (T57-H)     : format `updated_at` = `YYYY-MM-DDTHH:MM:SSZ`
                     (secondes + Z), produit par `_utcnow_iso()`.

5.2 Contours de région (T34 + T48, réalisés le 5 nov. 2026)
  Champ            : "poly": "<fichier .poly>" (optionnel)
  Source           : Geofabrik publie un .poly à côté de chaque .osm.pbf
                     (sauf PACA : pas publié → fallback bbox, T49)
  Usage            : affichage des régions sur carte dans l'app M1
  Endpoint         : GET /api/v1/regions (T48) → GeoJSON Polygon
  État actuel      : italy-nord-ovest.poly, provence-alpes-cote-dazur.poly,
                     monaco.poly (contours réels)

5.3 Datasets de production
  provence-alpes-cote-dazur  : 1,75 Go, ready, stale=false (rebuild D.6)
  test-monaco-ds             : supprimé D.6 (test)
  test-zones-nice-monaco     : supprimé D.6 (test)

5.4 Polygones custom (T51, T54) — ✅ Réalisé D.2
  Dossier          : /srv/hermes/polygons/
  Structure        : un fichier .geojson par polygone
                     + un index.json (cache best-effort, régénérable)
                     Ex:
                       /srv/hermes/polygons/
                       ├── ma-zone-nice.geojson
                       └── index.json
  Permissions      : root:hermes-datasets, 640 pour les fichiers,
                     2770 pour le dossier (setgid + ACL par défaut)
  Namespace        : indépendant de regions.json
  Auto-réparation  : index.json régénérable par rebuild_index() (scan disque)
  Source de vérité : les .geojson sur disque. index.json n'est jamais
                     utilisé pour décider de l'existence d'un polygone.
  Champs           : id, name, geometry, description?, color?,
                     bbox, created_at, updated_at, revision
  Note (T57-C, v1.9) : `_write_index()` supprime `index.json` quand
                     l'index devient vide (après suppression du dernier
                     polygone, ou `rebuild_index()` sur dossier vide).
                     Comportement de `_read_index()` inchangé : retourne
                     `{}` que le fichier existe ou soit absent.
  Note (T57-H, v1.9) : timestamps `created_at`/`updated_at` au format
                     `YYYY-MM-DDTHH:MM:SSZ`, via `_utcnow_iso()`.

5.5 Mode zones avec clipping (T50) — ✅ Réalisé D.4
  Le mode `zones` de POST /datasets construit un dataset par clipping
  osmium, contrairement au mode `regions` (merge).

  Pipeline (_build_pbf_zones, datasets.py) :
    1. Recalcul des régions intersectées via bbox_union + regions_intersecting_bbox
    2. Nettoyage défensif extracts/ (Niveau 2, anti-crash)
    3. Génération de poly-<zone_id>.geojson purs (format Feature GeoJSON)
    4. Pour chaque région : osmium extract --strategy=complete_ways
                             --polygon <poly1> [--polygon <poly2>...]
                             <PBF_REGION> -o extract-<region>.osm.pbf
    5. osmium merge extract-*.osm.pbf -o merged.osm.pbf
    6. Nettoyage extracts/ en finally (Niveau 1)

  Niveau 3 de nettoyage : `lifespan()` (v1.9, T57-F) appelle
  datasets.cleanup_orphan_extracts() au démarrage (couvre les crashs
  brutaux). Anciennement `@app.on_event("startup")` (v1.8).

  Stratégie complete_ways : les routes à cheval sur le polygone sont
  incluses en entier (routage ORS fiable jusqu'aux bords).

  Bbox grossier (T57-D, v1.9) — statu quo assumé :
    Une zone peut intersecter plusieurs régions en bbox pure même si
    elle n'y touche pas géométriquement. Extraction conservatrice
    (coût négligeable, sécurité). Choix de sécurité asymétrique :
    un faux positif (~16 s d'extraction inutile) est préférable à
    un faux négatif (région oubliée = dataset incomplet = routes
    cassées silencieusement). Reconsidérer si un build zones dure
    > 3 min avec un résultat < 100 Mo.

5.6 Drop-in systemd + ACL pour /srv/hermes/pbf (E11, E12) — v1.8
  Drop-in          : /etc/systemd/system/hermes-api.service.d/rwpaths-pbf.conf
                     [Service]
                     ReadWritePaths=/srv/hermes/pbf
  ACL              : setfacl -m  g:hermes-datasets:rwX /srv/hermes/pbf
                     setfacl -d -m g:hermes-datasets:rwX /srv/hermes/pbf
  Nécessaire pour  : POST /regions (écriture PBF/poly, T55)

  Note : un drop-in similaire existe pour /srv/hermes/polygons
  (/etc/systemd/system/hermes-api.service.d/rwpaths.conf, D.2).

================================================================================
6. CONTRÔLEUR API
================================================================================

6.1 Rôle et mode de déclenchement
  FastAPI, orchestrateur des datasets. Utilise systemctl pour ORS.
  Sert aussi l'UI admin (T55) sur /admin/*.

6.2 Port, préfixe et bind
  Port contrôleur  : 9000
  Bind             : 10.15.58.131:9000 (override systemd, T21)
  Préfixe API      : /api/v1
  Préfixe UI admin : /admin (T55)
  Port ORS         : 8002

6.3 Routes — ✅ Réalisé D.1 à D.6
  Datasets (M1) :
    - GET  /api/v1/datasets                     (+ stale, T55)
    - GET  /api/v1/datasets/{id}                (+ stale, T55)
    - POST /api/v1/datasets                     (regions XOR zones, T52)
    - DELETE /api/v1/datasets/{id}
  Instances (M1) :
    - GET  /api/v1/instances
    - POST /api/v1/instances/{id}/start
    - POST /api/v1/instances/{id}/stop
  Régions (M1, lecture) :
    - GET  /api/v1/regions                       (+ geofabrik_id, updated_at)
  Polygones custom (M1, CRUD) (T54) :
    - GET    /api/v1/polygons
    - GET    /api/v1/polygons/{id}
    - POST   /api/v1/polygons
    - PUT    /api/v1/polygons/{id}
    - DELETE /api/v1/polygons/{id}
  Régions (admin, T55) :
    - POST   /api/v1/regions                     (auth admin)
    - PUT    /api/v1/regions/{id}                (auth admin)
    - DELETE /api/v1/regions/{id}                (auth admin)
  Catalogue Geofabrik (admin, T55/T56) :
    - GET    /api/v1/geofabrik/regions           (auth admin)
  Système :
    - GET  /api/v1/ping                          (T26)
  UI admin (T55, refonte T57-I v1.9) :
    - GET /admin/           (vue unifiée 3 colonnes)
    - GET /admin/regions    (stub → /admin/?focus=regions)
    - GET /admin/geofabrik  (stub → /admin/?focus=geofabrik)
    - GET /admin/static/*   (assets, Jinja2 / StaticFiles)

6.4 Technologie
  Python 3.12 + FastAPI + uvicorn (venv /opt/hermes-api/venv)
  Templates UI admin : Jinja2 3.1.6 (installé D.5)
  Client HTTP       : httpx 0.28.1 (déjà présent, utilisé par geofabrik.py)
  Carte             : Leaflet 1.9.4 (CDN unpkg, côté client uniquement)

  Lifecycle (T57-F, v1.9)
  -----------------------
  Le contrôleur utilise `lifespan` FastAPI (`asynccontextmanager`).
  Les anciens hooks `@app.on_event("startup")` (v1.8) sont fusionnés :

    - cleanup_orphan_extracts()       : nettoyage extracts/ orphelins
    - budget_check (T57-E)            : WARNING si MAX_DATASET_REGIONS ×
                                        OSMIUM_EXTRACT_TIMEOUT_S >
                                        BUILD_TIMEOUT_S

  Shutdown : rien pour l'instant (`yield` vide, log INFO "hermes-api
  shutdown"). Plus de DeprecationWarning au démarrage.

  UI admin (refonte T57-I v1.9)
  -----------------------------
  Front-end pur côté client. Dépendances CDN (aucun ajout au venv) :
    - Pico.css 2.0.6 (CDN jsdelivr) + surcharge densification
    - @mdi/font 7.4.47 (CDN jsdelivr)
    - flagcdn.com (drapeaux ISO 3166-1)
    - Leaflet 1.9.4 (CDN unpkg) + tuiles OSM publiques
  Traduction continents/pays : `Intl.DisplayNames(['fr'])` (natif navigateur)
  Cache catalogue : IndexedDB `hermes_admin`/`catalog` (TTL 24 h)

6.5 Comportement POST /datasets (v1.8, T52)
  Payload accepté (XOR strict) :
    {"name": "...", "regions": ["paca", "italy-nord-ovest"]}
    {"name": "...", "zones":   ["ma-zone-nice", "ma-zone-marseille"]}
  Le mode bbox est supprimé (T52).

  Séquence (main.py:create_dataset) :
  1. Validation payload (regions XOR zones)       → 400 si invalide
     Messages neutres + support (Q2.1 ter) :
       - "Aucun périmètre fourni (ni région ni zone)..."
       - "La liste des régions est vide..."
       - "La liste des zones est vide..."
       - "Régions et zones ne peuvent pas être fournies ensemble..."
  2. Résolution :
     - regions : resolve_regions(regions)     (identité)
     - zones   : resolve_zones(zones)         (lecture polygons/index.json)
  3. Validation des limites (T53) :
     - MAX_DATASET_ZONES vérifié AVANT resolve_zones (fail fast)
     - MAX_DATASET_REGIONS après résolution
     - MAX_DATASET_AREA_KM2 après calcul de surface (mode zones)
     → 400 avec messages factuels :
       - "trop de zones: N (max M)"
       - "trop de régions: N (max M)"
       - "surface totale N km² (max M km²)"
  4. Validation présence PBF (T44)                → 400 si manquant
     (en mode zones : régions intersectées par union des bbox)
  5. Vérification build en cours (409)
  6. Création manifest (avec zones: null ou [...]) + tâche de fond
     Note (T57-H, v1.9) : created_at au format `YYYY-MM-DDTHH:MM:SSZ`
     (strftime), plus `isoformat()` µs + offset.
  7. Retour 202 {id, status: preparing}

  Note : pas de mixte regions + zones (T52). Si les deux sont fournis,
  400 "Régions et zones ne peuvent pas être fournies ensemble...".

6.6 Comportement build (prepare_dataset) (v1.8, T50)
  Séquence :
  1. stop_all_ors()   (Q5 : en premier, commun aux deux modes)
  2. Selon le mode :
     a. Mode regions : osmium merge des PBF (comportement inchangé)
     b. Mode zones   : _build_pbf_zones (voir §5.5) →
                       RuntimeError en cas d'échec (abandon immédiat)
  3. Écriture ors-config.yml (port 8002, 2 profils, T36)
  4. Création graphs/, elevation_cache/, logs/ (T38, chmod 2770)
  5. systemctl start ors@{id}
  6. _wait_ready (T37) : 3 confirmations @3 s + abandon si is-failed
  7. status=ready (ou failed + last_log_tail)

  Timeouts :
    OSMIUM_MERGE_TIMEOUT_S   : 10 min
    OSMIUM_EXTRACT_TIMEOUT_S : 10 min par région (Q6.2)
    BUILD_TIMEOUT_S          : 45 min (T35 + T57-B)

  Note (T57-E, v1.9) : le budget théorique MAX_DATASET_REGIONS ×
                 OSMIUM_EXTRACT_TIMEOUT_S est vérifié au démarrage via
                 `lifespan()` (T57-F), plus par un hook `_on_startup_budget_check`
                 (disparu en v1.9). Un WARNING est loggé si le budget
                 dépasse BUILD_TIMEOUT_S. Marge actuelle : 4 × 600 = 2400 s
                 sous 2700 s (300 s).

6.7 Build lock (T25)
  Fichier          : /run/hermes-api/build.lock
  Posé par         : _run_prepare (main.py), try/finally
  Rôle             : empêche la mise en veille pendant un build
  Preuve Phase 5   : 4 ticks `cause: build-lock` journalisés

6.8 Middleware /ping
  Touche /run/hermes-api/last-activity à chaque requête HTTP.
  Permet le keep-alive client (30 s côté app M1).

6.9 Gestion des polygones custom (T51, T54) — ✅ Réalisé D.2
  Schéma (.geojson sur disque) :
    {
      "id": "ma-zone-nice",
      "name": "Zone Nice - Col de Turini",
      "description": "...",              (optionnel, null si absent)
      "color": "#3b82f6",                (optionnel, null si absent)
      "geometry": { "type": "Polygon", "coordinates": [[...]] },
      "bbox": [min_lon, min_lat, max_lon, max_lat],   (calculé serveur)
      "created_at": "2026-11-06T10:30:00Z",
      "updated_at": "2026-11-06T10:30:00Z",
      "revision": 1
    }

  Validation géométrique (polygons.py:validate_geometry) :
    - type accepté : Polygon uniquement (pas de MultiPolygon, pas de trous)
    - fermeture    : auto-fermeture silencieuse si 1er ≠ dernier point
    - sens         : horaire ou anti-horaire (libre)
    - sommets      : max 1000 (après auto-fermeture)
    - précision    : arrondi serveur à 5 décimales (~1 m)
    - coordonnées  : WGS84 (lon/lat), bornes ±180 / ±90
    - couleur      : ^#[0-9a-fA-F]{6}$ si fournie
    - description  : ≤ 2000 caractères
    - name         : non vide après strip, ≤ 200 caractères

  Champs modifiables (PUT) : name, description, color, geometry
  Champs calculés serveur   : bbox, created_at, updated_at, revision
  Champs immuables          : id (fourni par M1), created_at

  Génération de l'id : M1 fournit (slug ASCII [a-zA-Z0-9_-], 1-64 chars),
                       unicité vérifiée par O_CREAT|O_EXCL (atomique).
                       Collision → 409. "index" est réservé (400).

  PUT (pas PATCH) : remplacement complet. M1 envoie {name, description?,
  color?, geometry} ; le serveur recalcule bbox, incrémente revision,
  met à jour updated_at.

  Aire (bonus, D.3) : polygons.polygon_area_km2(geometry) — Shoelace +
  correction cos(lat) moyenne. Précision <0.1 % pour zones <100 km.
  Utilisé pour valider MAX_DATASET_AREA_KM2 (mode zones).

  Note (T57-C, v1.9) : `index.json` est supprimé automatiquement quand
  l'index devient vide. Couvre `delete_polygon` (dernier polygone) et
  `rebuild_index()` (dossier vide). Comportement de `_read_index()`
  inchangé (retourne `{}`).

6.10 Endpoints admin (T55, T56) — ✅ Réalisé D.5
  Auth : header X-Admin-Token (valeur dans /etc/hermes/hermes.conf,
         variable ADMIN_TOKEN, 64 hex). Comparaison en temps constant
         (hmac.compare_digest). 401 "X-Admin-Token absent ou invalide".
         Si ADMIN_TOKEN vide → 500 "ADMIN_TOKEN non configuré côté serveur".

  Module auth.py : dépendance FastAPI require_admin, à injecter via
  Depends(require_admin) sur chaque route admin.

  POST /api/v1/regions
    Payload : {"id": "monaco", "geofabrik_id": "europe/monaco"}
    Validation id (validate_region_id) :
      - lowercase automatique (E9, C2) : "Monaco" → "monaco"
      - regex ^[a-zA-Z0-9_-]{1,64}$ (prévention path traversal)
      - "regions" et "index" réservés
    Recherche dans le catalogue Geofabrik (cache 7j).
    Télécharge PBF (whitelist GEOFABRIK_BASE_URL, streaming, taille max
    5 Go, timeout GEOFABRIK_DOWNLOAD_TIMEOUT_S=600s), valide osmium fileinfo,
    télécharge .poly (best-effort, construction manuelle URL), place dans
    /srv/hermes/pbf/, ajoute dans regions.json (bbox calculée depuis
    geometry Geofabrik, geofabrik_id, updated_at).
    Race condition (C3) : toutes les opérations sont sérialisées via
    asyncio.Lock _OP_LOCK (protège contre le double-clic).
    Refus si build en cours (409).
    Retour : {"id": ..., "size_bytes": ..., "updated_at": ...}

  PUT /api/v1/regions/{id}
    Re-télécharge PBF + poly depuis geofabrik_id, remplace atomiquement
    les fichiers, met à jour bbox et updated_at.
    Ne reconstruit PAS les datasets existants.
    Retourne {id, updated_at, affected_datasets} où affected_datasets est
    une liste de {id, status, stale} (Q5.1b) pour les datasets qui
    utilisent cette région.
    Race condition protégée par le même Lock.
    Refus si build en cours (409).

  DELETE /api/v1/regions/{id}
    Supprime les fichiers .pbf et .poly et l'entrée dans regions.json.
    N'échoue pas si des datasets existent (leur merged.osm.pbf reste
    intact ; ils deviennent stale=true car is_stale retourne true
    quand la région est absente).
    Retour : 204.

  GET /api/v1/geofabrik/regions
    Paramètre ?refresh=true : force le re-fetch (sinon TTL 7 jours).
    Enveloppe {fetched_at, regions: [...]} (E6).
    Chaque région (11 champs, E1-E4) :
      id          : path complet ("europe/france/provence-alpes-cote-d-azur")
                    reconstruit par remontée de la chaîne parent
      name        : nom lisible
      parent      : path complet du parent ("europe/france")
      path        : liste de segments ["europe","france","provence-..."]
      level       : 1=continent, 2=pays, 3=région (path.count("/") + 1)
      size        : bytes (HEAD lazy via URL pbf, null si échec)
      last_update : ISO 8601 UTC (HEAD lazy, null si échec)
      already_added : bool (vrai si geofabrik_id dans regions.json)
      state       : absent / current / stale / old (priorité stale > old)
      age_days    : jours depuis updated_at local (null si absent)
      geometry    : GeoJSON MultiPolygon (catalogue source)
    Filtre : uniquement les entrées avec urls.pbf + geometry présente.
    Cache fichier : /srv/hermes/pbf/geofabrik_catalog.json
    TTL cache : 7 jours.

  Champ stale dans GET /api/v1/datasets et GET /api/v1/datasets/{id} :
    true si au moins une région du dataset a été mise à jour (updated_at
    de la région > created_at du dataset), OU si une région du dataset
    n'existe plus dans regions.json.
    Mode zones (regions=null) : stale=false (pas d'info fiable, T57+
    candidat pour regions_used dans manifest).

  Logique state (Q3.7, E3) :
    - absent  : pas dans regions.json
    - stale   : déjà ajouté + Geofabrik a publié une version plus récente
                (last_update > updated_at local), indépendant de l'âge
    - old     : déjà ajouté + pas de MAJ Geofabrik + age_days >= 60
    - current : déjà ajouté + pas de MAJ Geofabrik + age_days < 60

  UI admin — refonte v1.9 (T57-I)
  -------------------------------
  Vue unifiée 3 colonnes (Catalogue | Carte | Régions) sur /admin/.
  Anciennes URLs /admin/regions et /admin/geofabrik conservées (stubs
  avec redirection JS vers /admin/?focus=…).

  Auth (T57-I v1.9) :
    - Token dans localStorage.hermes_admin_token
    - Header X-Admin-Token sur chaque fetch
    - Toolbar permanente + modal `<dialog>` natif
    - Overlay « Token requis » si absent (fond flouté)
    - Bouton « Déconnexion » vide le localStorage

  Stockage client (localStorage + IndexedDB) :
    - hermes_admin_token           : token admin
    - hermes_admin_theme           : auto|light|dark
    - hermes_admin_countries       : filtre pays CSV
                                     (défaut : France, Italie, Suisse, Espagne)
    - hermes_admin_max_download_mb : limite téléchargement (défaut 500)
    - IndexedDB hermes_admin/catalog : cache catalogue (TTL 24 h)

  Fonctionnalités (T57-I v1.9) :
    - Pico.css + surcharge densification (interface compacte)
    - Thème clair/sombre/auto (toggle + prefers-color-scheme)
    - Arbre catalogue avec filtre pays bilingue (slug + nom FR)
    - Carte Leaflet partagée (hover catalogue + liste)
    - Régions configurées colorées par state sur la carte en permanence
    - Drapeaux flagcdn.com, icônes @mdi/font
    - Traduction FR des continents/pays (Intl.DisplayNames natif)
    - Cache catalogue IndexedDB (~3 Mo, TTL 24 h)
    - Garde-fou téléchargement (500 Mo, configurable)

  Aucun cookie, aucune session serveur.

================================================================================
7. SÉCURITÉ SYSTÈME
================================================================================
(Inchangé v1.7, sauf ajout du token admin)

7.1 SSH : clés uniquement
7.2 Pare-feu : aucun
7.3 Mises à jour : manuelles
7.4 Comptes : root verrouillé
7.5 Clavier : Bluetooth
7.6 Permissions : groupe hermes-datasets + setgid
7.7 Durcissement systemd (inchangé)
7.8 Token admin : stocké dans hermes.conf, permissions 640 root:hermes-api
    (T57-A v1.8). Non loggé côté client ni côté serveur (sauf si explicitement
    ajouté pour debug).

================================================================================
8. VEILLE, RÉVEIL, DISPONIBILITÉ
================================================================================
(Inchangé v1.7)

================================================================================
9. CONVENTIONS AVEC L'APP M1
================================================================================
  Document d'interface : ~/notes/hermes-api-contract.md
  URLs : http://10.15.58.131:8002/... et :9000/api/v1/...
  WoL  : UDP port 9 vers 87.91.31.205 (MAC 68:5b:35:a8:5c:65)

9.1 Découpage côté M1 (T47) — inchangé
9.2 Cycle de vie typique (v1.9) :
  1. GET  /api/v1/ping (toutes les 30s, keep-alive)
  2. [optionnel] GET /api/v1/regions + GET /api/v1/polygons
     → affichage carte
  3. [optionnel] POST /api/v1/polygons {id, name, geometry}
     → création d'une zone custom
  4. POST /api/v1/datasets {name, regions} OU {name, zones}
     → 202 preparing
  5. GET  /api/v1/datasets/{id} (polling) → status=ready
  6. POST /api/v1/instances/{id}/start     → 200 starting
  7. Attente santé ORS ~15-70 s selon dataset
  8. [pour chaque segment ≤ 50 km, T47]
     POST /ors/v2/directions/{profile}/geojson
  9. POST /api/v1/instances/{id}/stop      → 200 stopped
  10. (optionnel) inactivité → veille auto après 15 min
  11. (réveil) WoL UDP/9 vers box FAI

================================================================================
10. DÉCISIONS DIFFÉRÉES
================================================================================
(Inchangé v1.7)

================================================================================
11. PLAN D'INSTALLATION
================================================================================
Phase 0 ✅ (4 nov. 2026)
Phase 1 ✅ (4 nov. 2026)
Phase 2 ✅ (5 nov. 2026)
Phase 3 ✅ (5 nov. 2026)
Phase 4 ✅ (5 nov. 2026)
Phase 5 ✅ (5 nov. 2026)
Phase 6 ⏸️ (post-traitement, si décidé)
Phase 7 ✅ (spécifiée 6 nov. 2026, implémentée 7 nov. 2026 via étape D)

Étape D (implémentation T50–T56) :
  D.1 ✅ hermes.conf + config.py
  D.2 ✅ polygons.py + CRUD /polygons
  D.3 ✅ POST /datasets avec zones
  D.4 ✅ clipping osmium (mode zones)
  D.5 ✅ endpoints admin + catalogue Geofabrik + UI web
  D.6 ✅ tests bout-en-bout

Session v1.9 (clôture T57, 8 nov. 2026) :
  ✅ T57-B : défaut BUILD_TIMEOUT_S aligné 2700
  ✅ T57-C : index.json supprimé si vide
  ✅ T57-D : bbox pure conservée (statu quo assumé)
  ✅ T57-E : garde-fou budget au démarrage via lifespan
  ✅ T57-F : migration @app.on_event → lifespan
  ✅ T57-H : timestamps uniformisés (secondes + Z)
  ✅ T57-I : refonte IHM admin (vue unifiée 3 colonnes)
  ✅ T57-J : découpage 5h.5 obsolète (doc)

================================================================================
12. ANNEXES
================================================================================
A. Commandes utiles (inchangé v1.7)

================================================================================
13. DÉCISIONS TECHNIQUES PRISES
================================================================================
(T1 à T28 identiques v1.5)

T29. Test 5.3 : PACA + Italie Nord-Ouest, route transfrontalière.
T30. Seuils Phase 5.
T31. Tests dégradés.
T32. Charge ORS 3×30 (amendée).
T33. Logger la cause du skip idle.
T34. Champ `poly` optionnel dans regions.json. ✅ Réalisée (T48).
T35. Configuration unifiée /etc/hermes/hermes.conf.
T36. Profils ORS = driving-car + cycling-road.
T37. _wait_ready : 3 confirmations @3 s + abandon is-failed.
T38. logs/ dans dataset root + ReadWritePaths.
T39. ORS_JAVA_XMX = -Xmx4g.
T40. ❌ Fermée (sans objet) — voir T47.
T41. SuccessExitStatus=143.
T42. StartLimitBurst=5 / StartLimitIntervalSec=300.
T43. logger + exit 0 dans hermes-idle-check.sh.
T44. Validation PBF dans create_dataset → 400 en amont.
T45. Correction test_cycle_m1.py (last_alive + 3 pings KO).
T46. Doc reprise ORS ~70 s.
T47. Découpage côté M1 : segments ≤ 50 km.
T48. Endpoint GET /api/v1/regions (GeoJSON Polygon par région).
T49. ✅ Fermée — .poly PACA trouvé sur Geofabrik.
T50. Clipping osmium pour les datasets custom (zones). ✅ Réalisée (D.4).
     Mode regions : osmium merge (inchangé).
     Mode zones  : osmium extract --strategy=complete_ways sur
                   chaque région intersectée, puis merge.
T51. Stockage des polygones custom : un fichier .geojson par
     polygone + index.json dans /srv/hermes/polygons/. ✅ Réalisée (D.2).
     Namespace séparé de regions.json. Auto-réparation de l'index.
T52. Suppression du mode bbox du POST /datasets. ✅ Réalisée (D.3).
     Payload accepte regions XOR zones (mutuellement exclusifs).
     Le champ bbox reste une métadonnée dans regions.json.
     Pas de mixte regions + zones.
T53. Limites de construction de datasets paramétrables dans
     hermes.conf. ✅ Réalisée (D.1, D.3) :
     MAX_DATASET_REGIONS=4, MAX_DATASET_AREA_KM2=50000,
     MAX_DATASET_ZONES=100.
T54. CRUD des polygones custom. ✅ Réalisée (D.2) :
     POST, GET, GET/{id}, PUT, DELETE. Pas de PATCH, pas d'historique.
     Validation Polygon uniquement, auto-fermeture, 1000 sommets max,
     arrondi 5 décimales. id fourni par M1 (O_CREAT|O_EXCL), 409 si
     collision. bbox calculée serveur.
T55. Application admin dédiée aux régions. ✅ Réalisée (D.5) :
     - UI web servie par hermes-api sur /admin (Jinja2 + SPA JS)
     - Auth par token (X-Admin-Token dans hermes.conf)
     - Catalogue Geofabrik consultable (GET /geofabrik/regions)
     - Ajout / mise à jour / suppression de régions
     - Mise à jour ne reconstruit pas les datasets existants
     - Signalement via affected_datasets (PUT) et stale (GET /datasets)
T56. URLs Geofabrik paramétrables dans hermes.conf. ✅ Réalisée (D.1, D.5) :
     GEOFABRIK_BASE_URL, GEOFABRIK_CATALOG_URL.
     Champ geofabrik_id dans regions.json (migré D.5).
     Fallback OSM France reporté (T57 non validée).

T57-A. hermes.conf en 640 root:hermes-api. ✅ Résolu (v1.8).
       Le token admin n'est plus lisible par l'utilisateur jmbaubet.

T57-B. ✅ Résolu (v1.9, 8 nov. 2026). Défaut `BUILD_TIMEOUT_S` dans
       config.py aligné sur 2700 (au lieu de 1800). Cohérence avec
       la config unifiée T35. Aucun impact runtime (hermes.conf est
       lu), mais évite un fallback silencieux à 1800 si hermes.conf
       devient illisible.

T57-C. ✅ Résolu (v1.9, 8 nov. 2026). `polygons._write_index()`
       supprime `index.json` quand l'index devient vide (au lieu de
       laisser `{}`). Couvre automatiquement `delete_polygon`
       (dernier polygone) et `rebuild_index()` (dossier vide).
       Comportement de `_read_index()` inchangé.

T57-D. ✅ Résolu (v1.9, 8 nov. 2026) — statu quo assumé.
       `regions_intersecting_bbox` reste une intersection bbox pure.
       Choix de sécurité documenté : un faux positif (~16 s
       d'extraction inutile) est préférable à un faux négatif (région
       oubliée = dataset incomplet = routes cassées silencieusement).
       Gain potentiel (~80 % du gaspillage) non jugé critique.
       Reconsidérer si un build zones dure > 3 min avec un résultat
       < 100 Mo.

T57-E. ✅ Résolu (v1.9, 8 nov. 2026). Garde-fou au démarrage via
       `lifespan()` : WARNING si MAX_DATASET_REGIONS ×
       OSMIUM_EXTRACT_TIMEOUT_S > BUILD_TIMEOUT_S. Marge actuelle :
       4 × 600 = 2400 s sous 2700 s (300 s). Aide à détecter les
       futurs ajustements incohérents sans bloquer le démarrage.
       Validé par test négatif (MAX=5 → WARNING).

T57-F. ✅ Résolu (v1.9, 8 nov. 2026). Migration
       `@app.on_event("startup")` → `lifespan` FastAPI
       (asynccontextmanager). Les 2 hooks historiques
       (`_on_startup_cleanup`, `_on_startup_budget_check`) sont
       fusionnés dans `lifespan()` passée à `FastAPI(lifespan=...)`.
       Plus de `DeprecationWarning` au démarrage. Comportement
       runtime identique (cleanup + budget check exécutés une fois
       au startup, rien au shutdown). Preuve : test négatif MAX=5
       → 1 seule occurrence du WARNING (vs 2 avant).

T57-G. ✅ Résolu (v1.8, D.5, migration).

T57-H. ✅ Résolu (v1.9, 8 nov. 2026). `created_at` des manifest.json
       uniformisé sur le format `YYYY-MM-DDTHH:MM:SSZ` (secondes + Z),
       via `datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")`,
       comme `updated_at` de regions.json et les timestamps de
       polygons.py. Anciens manifests (`isoformat()` avec µs + offset)
       restent lisibles grâce à `datasets._parse_iso()` (robuste aux
       2 formats).

T57-I. ✅ Résolu (v1.9, 8 nov. 2026). Refonte complète de l'IHM admin :
       - Front-end pur (HTML/CSS/JS dans les 4 templates Jinja2).
       - Pico.css (CDN) densifié via surcharge de variables CSS.
       - Vue unifiée `/admin/` en 3 colonnes : Catalogue | Carte | Régions.
       - Thème clair/sombre/auto avec persistance localStorage.
       - Auth : toolbar permanente + modal token + overlay.
       - Cache IndexedDB du catalogue Geofabrik (TTL 24 h, ~3 Mo).
       - Drapeaux via flagcdn.com (CDN), icônes via @mdi/font (CDN).
       - Traduction FR des continents/pays (Intl.DisplayNames natif).
       - Filtre par pays persistant (localStorage), bilingue (slug + nom FR).
       - Garde-fou téléchargement : limite 500 Mo (configurable localStorage).
       - URLs `/admin/regions` et `/admin/geofabrik` redirigent vers
         `/admin/?focus=…`.
       - Comportement fonctionnel inchangé (mêmes 3 actions CRUD, auth, API).

T57-J. ✅ Résolu (v1.9, 8 nov. 2026) — documentation uniquement.
       Découpage 5h.5 (formulaires HTML classiques) resté au stade
       de projet, jamais implémenté (D.5 a retenu SPA + fetch).
       Vérifié : aucune référence résiduelle dans les sections
       actives des 4 documents de référence.

================================================================================
FIN DU DOCUMENT
Version 1.9 — 8 novembre 2026
================================================================================
