================================================================================
RÉFÉRENCE TECHNIQUE — SERVEUR `hermes`
Serveur OSM local, Mac mini 2012 — Ubuntu 24.04.5, ORS natif, sans Docker
Version 1.10 — 9 novembre 2026
Référence : plan_action.md v1.10, hermes.md v1.10, hermes-api-contract.md v1.10,
communes & tunnels.md v1.10
================================================================================

Changements v1.10 (par rapport à v1.9) — Phase 8 :
Enrichissement géographique (Communes, Tunnels, Aux)
  - §1.1 : ajout "Détection communes/tunnels traversés" aux objectifs
  - §2.2 : ajout shapely 2.2.0, numpy 2.5.4 (venv hermes-api),
    map_matching_2 1.2.1 AppImage (/opt/map-matching-2/)
  - §2.4 : ajout AUX_MM_PREPARE_TIMEOUT_S = 1800 dans hermes.conf
    + note group-writable /opt/hermes-api/
  - §5.4 : nom canonique PBF = `merged.osm.pbf` (A1) — pas `routing.osm.pbf`
  - §5.7 (nouveau) : artefacts auxiliaires par dataset
    (communes.geojson, tunnels-logiques.json, mm/)
    + règle chmod 750 mm/ (bit x obligatoire)
  - §6.3 : 4 nouvelles routes (POST /communes/detect, POST /tunnels/detect,
    POST /datasets/{id}/aux/prepare admin, GET /datasets/{id}/aux)
  - §6.4 : dépendances venv + AppImage
  - §6.10 : section Aux formalisée (get_status, prepare, locks)
  - §6.11 (nouveau) : section Communes détaillée
    (algorithme, chargement lazy, sémantique fusion A8/A9)
  - §6.12 (nouveau) : section Tunnels détaillée
    (map_matching_2, --candidates, altimétrie, limitation A15)
  - §9.2 : note unload_dataset() sur stop (A7)
  - §10 : signal aux-prepare-lock ajouté (A14)
  - §11 : Phase 8 ✅ (8.1 à 8.9)
  - §13 : T58-A à T58-N (décisions A1–A15) ✅ Résolues
  - Aucun changement matériel ni installation système
  - AppImage map_matching_2 portable, aucune dépendance C++ à installer
  - shapely wheels Python 3.12 / Ubuntu 24.04 (déjà couverts par
    wheel universel manylinux)

Changements v1.9 (par rapport à v1.8) — clôture des candidats T57 :
  - §2.4 : défaut BUILD_TIMEOUT_S dans config.py aligné sur 2700
    (au lieu de 1800), cohérent avec hermes.conf (T57-B)
  - §5.4 : polygons._write_index() supprime index.json quand l'index
    devient vide (T57-C)
  - §5.5 : bbox grossier marqué « statu quo assumé » (T57-D).
    Niveau 3 cleanup passe par lifespan() au lieu de
    @app.on_event("startup") (T57-F)
  - §6.4 : section Lifecycle formalisée (lifespan FastAPI)
  - §6.6 : note T57-E référence lifespan()
  - §6.10 : UI admin réécrite pour la refonte v1.9 (T57-I)
  - §13 : T57-A à T57-J toutes marquées ✅ Résolues. v1.9 close
  - Aucun changement matériel ni installation

Changements v1.8 (par rapport à v1.7) :
  - Implémentation complète des décisions T50 à T56 (étape D : D.1 à D.6)
  - §2.4 : ajout de ADMIN_TOKEN, OSMIUM_EXTRACT_TIMEOUT_S,
    GEOFABRIK_DOWNLOAD_TIMEOUT_S, POLYGONS_DIR
  - §5 : §5.4 (polygones custom, réalisé), §5.5 (regions.json enrichi),
    §5.6 (drop-in rwpaths-pbf.conf + ACL pbf)
  - §6.3 : 9 nouvelles routes
  - §6.4 : Jinja2 ajouté au venv (UI admin)
  - §6.5–6.10 : détails d'implémentation
  - §13 : T50–T56 ✅, T57-A résolu, T57-B à T57-J candidats
  - Dépendance ajoutée : Jinja2 3.1.6 + MarkupSafe 3.0.4 (UI admin)

Changements v1.7 (par rapport à v1.6) :
  - Spécifications serveur complétées (T50–T56) : datasets custom par
    polygones, CRUD /polygons, catalogue Geofabrik, endpoints admin
  - §2.4 : 5 variables (limites + URLs Geofabrik)
  - §5.1 : champ geofabrik_id dans regions.json
  - §5.4 (nouveau) : stockage des polygones custom
  - §6.3 : routes enrichies
  - §6.5 : POST /datasets accepte regions XOR zones (bbox supprimé)
  - §6.9, §6.10 (nouveaux) : validation polygones, endpoints admin
  - Décisions T50 à T56

Changements v1.6 (par rapport à v1.5) :
  - Phase 5 réalisée et validée le 5 novembre 2026
  - Configuration unifiée /etc/hermes/hermes.conf (T35)
  - ORS -Xmx4g (T39), profils driving-car + cycling-road (T36)
  - ors@.service : EnvironmentFile, SuccessExitStatus=143 (T41),
    StartLimitBurst=5 / StartLimitIntervalSec=300 (T42)
  - hermes-idle-check.sh : logger cause + exit 0 (T33, T43)
  - hermes-api : _wait_ready robuste (T37), validation PBF (T44)
  - Décisions T29–T49

Changements v1.5 (par rapport à v1.4) :
  - Phase 4 réalisée et validée le 5 novembre 2026
  - Correction des noms d'interfaces réseau : enp1s0f0, wlp2s0b1
  - Timer systemd, script idle-check, /etc/hermes/idle.conf
  - Middleware FastAPI et endpoint /ping
  - Décisions T23–T28

Changements v1.4 (par rapport à v1.3) :
  - Phase 3 réalisée et validée : ZeroTier, accès distant
  - Bascule du bind hermes-api sur 10.15.58.131:9000 (T21)
  - D6 différée (T22)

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
  - Détection communes traversées par une trace GPX (Phase 8, v1.10)
  - Détection tunnels traversés par une trace GPX (Phase 8, v1.10)

1.2 Ce que `hermes` ne fait pas
  - Aucune interface web pour M1 (app M1 est le client)
  - Une seule UI web pour l'admin (T55), servie par hermes-api
  - Aucun post-traitement des communes/tunnels au-delà de la détection
    (pas de calcul d'itinéraires alternatifs, pas de GPX enrichi)
  - Aucune exposition publique (ZeroTier)
  - Aucun conteneur Docker
  - Aucune détection de tunnels urbains denses (A15, limitation connue)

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
                     psutil 7.2.2, jq, Jinja2 3.1.6, MarkupSafe 3.0.4,
                     shapely 2.2.0, numpy 2.5.4
                     (dans le venv hermes-api)
  Map-matching     : map_matching_2 1.2.1 (AppImage portable, 8 Mo)
                     /opt/map-matching-2/map_matching_2.AppImage
                     Aucune dépendance C++ (libosmium, Boost) à installer

2.3 Comptes et groupes
  Compte admin     : jmbaubet
  Compte service   : ors, hermes-api
  Groupes          : hermes-datasets, systemd-journal

2.4 Configuration unifiée (T35, T53, T55, T56, v1.10)
  Fichier          : /etc/hermes/hermes.conf
  Permissions      : root:hermes-api, mode 640 (T57-A, v1.8)
                     → root (owner) et hermes-api (group) peuvent lire
                     → ors ne peut pas lire directement ; systemd lit le
                       fichier en root via EnvironmentFile= avant de
                       démarrer le process ors.
  Format           : KEY=VALUE (shell-compatible)
  Variables        :
    IDLE_GRACE_MINUTES      = 15
    BUILD_TIMEOUT_S         = 2700   (45 min)
    ORS_JAVA_XMX            = -Xmx4g
    MAX_DATASET_REGIONS     = 4       (T53)
    MAX_DATASET_AREA_KM2    = 50000   (T53)
    MAX_DATASET_ZONES       = 100     (T53)
    GEOFABRIK_BASE_URL      = https://download.geofabrik.de       (T56)
    GEOFABRIK_CATALOG_URL   = https://download.geofabrik.de/index-v1.json
    ADMIN_TOKEN             = <64 chars hex, openssl rand -hex 32> (T55)
    AUX_MM_PREPARE_TIMEOUT_S = 1800   (v1.10, Phase E — 30 min)
  Consommateurs    :
    - hermes-idle-check.sh (source)
    - hermes-api/app/config.py (parseur)
    - ors@.service (EnvironmentFile)

  Constantes code (config.py, non externalisées)
  ----------------------------------------------
  Chemin          : /srv/hermes/polygons/ (POLYGONS_DIR, T51)
                    /srv/hermes/datasets/ (DATASETS_ROOT, v1.10)
  Timeouts        : OSMIUM_MERGE_TIMEOUT_S = 10*60 (hérité v1.7)
                    OSMIUM_EXTRACT_TIMEOUT_S = 10*60 (D.4)
                    GEOFABRIK_DOWNLOAD_TIMEOUT_S = 10*60 (D.5)
                    AUX_MM_PREPARE_TIMEOUT_S = 1800 (v1.10, fallback si
                                                    hermes.conf illisible)
  Health poll     : HEALTH_POLL_INTERVAL_S = 3
  Log tail        : LOG_TAIL_LINES = 50
  map_matching_2  : MM_BINARY = /opt/map-matching-2/map_matching_2.AppImage
                    MM_MATCH_TIMEOUT_S = 120 (subprocess par requête)
  Group tunnels   : SCRIPT = /opt/hermes-api/scripts/hermes-prepare-aux.sh
                    GROUP_SCRIPT = /opt/hermes-api/scripts/group_tunnels.py

  Défauts config.py (fallback si hermes.conf illisible)
  -----------------------------------------------------
  BUILD_TIMEOUT_S          : 2700 (T57-B, v1.9 — était 1800 en v1.8)
  MAX_DATASET_REGIONS      : 4
  MAX_DATASET_AREA_KM2     : 50000
  MAX_DATASET_ZONES        : 100
  AUX_MM_PREPARE_TIMEOUT_S : 1800 (v1.10)

  Note (T57-E) : le budget MAX_DATASET_REGIONS × OSMIUM_EXTRACT_TIMEOUT_S
                 est vérifié au startup via lifespan(). WARNING si
                 > BUILD_TIMEOUT_S. Marge actuelle : 4 × 600 = 2400 s
                 sous 2700 s (300 s de marge).

  Note (v1.10) : /opt/hermes-api/ est en `root:hermes-api, g+w` pour
                 permettre pip install, pytest.ini, .pytest_cache sans
                 sudo. Sans risque runtime : `ProtectSystem=strict` dans
                 hermes-api.service prime sur les permissions POSIX (le
                 service ne peut pas modifier son code au runtime).

2.5 Endpoints réseau
  - 10.15.58.131:9000  : hermes-api (ZeroTier)
  - 10.15.58.131:8002  : ORS (ZeroTier)
  - 127.0.0.1:9000     : hermes-api (local dev)
  - 127.0.0.1:8002     : ORS (local)
  - 87.91.31.205:9/UDP : WoL Box Bouygues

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
  Note (T57-H)     : format `updated_at` = `YYYY-MM-DDTHH:MM:SSZ`
                     (secondes + Z), produit par `_utcnow_iso()`.

5.2 Contours de région (T34 + T48)
  Champ            : "poly": "<fichier .poly>" (optionnel)
  Source           : Geofabrik publie un .poly à côté de chaque .osm.pbf
  Usage            : affichage des régions sur carte dans l'app M1
  Endpoint         : GET /api/v1/regions (T48) → GeoJSON Polygon
  État actuel      : italy-nord-ovest.poly, provence-alpes-cote-dazur.poly,
                     monaco.poly (contours réels)

5.3 Datasets de production
  provence-alpes-cote-dazur  : 1,75 Go, ready, stale=false (rebuild D.6)
  test-monaco-ds             : mode regions, ready (v1.10 : réutilisé pour
                               valider Phase D/E — communes/tunnels/aux)
  test-zones-nice-monaco     : supprimé D.6 (test)

5.4 Polygones custom et PBF canonique
  Dossier polygones : /srv/hermes/polygons/
  Structure        : un fichier .geojson par polygone + index.json
  Permissions      : root:hermes-datasets, 640 fichiers, 2770 dossier
  Namespace        : indépendant de regions.json
  Auto-réparation  : index.json régénérable par rebuild_index()
  Source de vérité : les .geojson sur disque
  Note (T57-C)     : `_write_index()` supprime `index.json` quand vide

  Nom canonique PBF (A1, v1.10) : `merged.osm.pbf`
    - Nom du fichier de sortie de la fusion (mode regions) ou du
      clipping + merge (mode zones), dans `/srv/hermes/datasets/<id>/`.
    - Utilisé par `hermes-prepare-aux.sh` et `_run_map_matching`.
    - Ne pas confondre avec `routing.osm.pbf` (mentionné dans certaines
      docs antérieures mais non utilisé).

5.5 Mode zones avec clipping (T50) — ✅ Réalisé D.4
  Pipeline (_build_pbf_zones, datasets.py) :
    1. Recalcul régions intersectées (bbox_union + regions_intersecting_bbox)
    2. Nettoyage défensif extracts/ (Niveau 2)
    3. Génération poly-<zone_id>.geojson purs
    4. osmium extract --strategy=complete_ways par région
    5. osmium merge extract-*.osm.pbf -o merged.osm.pbf
    6. Nettoyage extracts/ en finally (Niveau 1)

  Niveau 3 cleanup : `lifespan()` (v1.9, T57-F) → cleanup_orphan_extracts()
  Bbox grossier (T57-D, v1.9) — statu quo assumé

5.6 Drop-in systemd + ACL pour /srv/hermes/pbf (E11, E12)
  Drop-in          : /etc/systemd/system/hermes-api.service.d/rwpaths-pbf.conf
  ACL              : setfacl -m g:hermes-datasets:rwX /srv/hermes/pbf
                     setfacl -d -m g:hermes-datasets:rwX /srv/hermes/pbf
  Nécessaire pour  : POST /regions (écriture PBF/poly, T55)

5.7 Artefacts auxiliaires (v1.10, Phase 8)
  Trois artefacts générés à la demande (pas dans le build ORS) :

  ```
  /srv/hermes/datasets/<id>/
  ├── 🟢 merged.osm.pbf (nom canonique A1)
  ├── 🟢 manifest.json
  ├── 🟢 ors-config.yml
  ├── 🟢 graphs/, elevation_cache/, logs/
  │
  ├── 🟢 communes.geojson              ← NOUVEAU v1.10
  ├── 🟢 tunnels-logiques.json         ← NOUVEAU v1.10
  └── 🟢 mm/                           ← NOUVEAU v1.10
      ├── graph.bin
      ├── index.bin
      └── tags.bin
  ```

  Tailles mesurées (v1.10) :

  | Dataset | communes.geojson | tunnels-logiques.json | mm/ |
  |---------|------------------|-----------------------|-----|
  | Monaco  | 67 Ko (1 commune) | 12 Ko (86 groupes) | 2.4 Mo |
  | PACA    | 27 Mo (960 communes) | ~500 Ko | ~5-10 min à générer |

  Pipeline (voir `communes & tunnels.md` v1.10 §5) :
    - Communes : `osmium tags-filter r/boundary=administrative`
      + `osmium export --geometry-types=polygon,multipolygon` (A11)
    - Tunnels : `osmium tags-filter w/tunnel=yes,highway -f opl`
      + `group_tunnels.py` (union-find)
    - mm/ : `map_matching_2 --prepare --simplify osm-aware` (A12)

  Permissions validées :
    - `communes.geojson`, `tunnels-logiques.json` : `640`
      (hermes-api:hermes-datasets)
    - `mm/` : **dossier `750`** (bit x obligatoire), fichiers `640`
    - Piège : `chmod -R 640 mm/` rend le dossier non-traversable
      → `mm.modifiedAt=null` dans `GET /aux`.
      Fix : `chmod 750 "$MM_DIR"` + `find "$MM_DIR" -type f -exec
      chmod 640 {} \;`

  Chargement en mémoire (un seul dataset à la fois) :
    - `communes.py` : STRtree Shapely sur toutes les relations
      avec admin_level (PACA : 1276 relations).
    - `tunnels.py` : dict by_way OSM → group logique.
    - `POST /instances/{id}/stop` → unload_dataset() (A7).

================================================================================
6. CONTRÔLEUR API
================================================================================

6.1 Rôle et mode de déclenchement
  FastAPI, orchestrateur des datasets. Utilise systemctl pour ORS.
  Sert aussi l'UI admin (T55) sur /admin/*.
  Sert aussi les services Communes/Tunnels/Aux (v1.10, Phase 8).

6.2 Port, préfixe et bind
  Port contrôleur  : 9000
  Bind             : 10.15.58.131:9000 (override systemd, T21)
  Préfixe API      : /api/v1
  Préfixe UI admin : /admin (T55)
  Port ORS         : 8002

6.3 Routes — ✅ Réalisé D.1 à D.6 (v1.8) + Phase 8 (v1.10)
  Datasets (M1) :
    - GET  /api/v1/datasets                     (+ stale, T55)
    - GET  /api/v1/datasets/{id}                (+ stale, T55)
    - POST /api/v1/datasets                     (regions XOR zones, T52)
    - DELETE /api/v1/datasets/{id}
  Instances (M1) :
    - GET  /api/v1/instances
    - POST /api/v1/instances/{id}/start
    - POST /api/v1/instances/{id}/stop          (+ unload_dataset, A7)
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
  Communes (v1.10, Phase C) — NOUVEAU :
    - POST /api/v1/communes/detect               (M1, sans auth)
  Tunnels (v1.10, Phase D) — NOUVEAU :
    - POST /api/v1/tunnels/detect                (M1, sans auth)
  Aux (v1.10, Phase E) — NOUVEAU :
    - POST /api/v1/datasets/{id}/aux/prepare     (auth admin)
    - GET  /api/v1/datasets/{id}/aux             (M1, sans auth)

6.4 Technologie
  Python 3.12 + FastAPI + uvicorn (venv /opt/hermes-api/venv)
  Templates UI admin : Jinja2 3.1.6 (installé D.5)
  Client HTTP       : httpx 0.28.1 (déjà présent, utilisé par geofabrik.py)
  Carte             : Leaflet 1.9.4 (CDN unpkg, côté client uniquement)
  Géométries        : shapely 2.2.0 (v1.10, Phase C)
                      + numpy 2.5.4 (dépendance shapely)
  Map-matching      : map_matching_2 1.2.1 AppImage (v1.10, Phase D)

  Lifecycle (T57-F, v1.9)
  -----------------------
  Le contrôleur utilise `lifespan` FastAPI (`asynccontextmanager`).
  Anciens hooks `@app.on_event("startup")` fusionnés :
    - cleanup_orphan_extracts()       : nettoyage extracts/ orphelins
    - budget_check (T57-E)            : WARNING si MAX_DATASET_REGIONS ×
                                        OSMIUM_EXTRACT_TIMEOUT_S >
                                        BUILD_TIMEOUT_S
  Shutdown : rien pour l'instant (`yield` vide, log INFO).

  UI admin (refonte T57-I v1.9)
  -----------------------------
  Front-end pur côté client. Dépendances CDN (aucun ajout au venv) :
    - Pico.css 2.0.6 (CDN jsdelivr) + surcharge densification
    - @mdi/font 7.4.47 (CDN jsdelivr)
    - flagcdn.com (drapeaux ISO 3166-1)
    - Leaflet 1.9.4 (CDN unpkg) + tuiles OSM publiques
  Traduction continents/pays : Intl.DisplayNames(['fr'])
  Cache catalogue : IndexedDB hermes_admin/catalog (TTL 24 h)

  Logging explicite (v1.10)
  -------------------------
  Uvicorn configure le root logger à WARNING (INFO filtrés). Chaque
  module `hermes.<module>` ajoute un StreamHandler explicite :
    if not logger.handlers:
        _h = logging.StreamHandler()
        _h.setFormatter(logging.Formatter("[%(name)s] %(message)s"))
        logger.addHandler(_h)
        logger.setLevel(logging.INFO)
  Modules concernés : communes.py, tunnels.py, aux.py.

6.5 Comportement POST /datasets (v1.8, T52)
  Payload accepté (XOR strict) :
    {"name": "...", "regions": ["paca", "italy-nord-ovest"]}
    {"name": "...", "zones":   ["ma-zone-nice", "ma-zone-marseille"]}
  Le mode bbox est supprimé (T52).

  Séquence (main.py:create_dataset) :
  1. Validation payload (regions XOR zones) → 400 si invalide
  2. Résolution regions (resolve_regions) ou zones (resolve_zones)
  3. Validation MAX_DATASET_ZONES (avant resolve, fail fast)
  4. Validation MAX_DATASET_REGIONS (après résolution)
  5. Validation MAX_DATASET_AREA_KM2 (mode zones)
  6. Validation présence PBF (T44)
  7. Vérification build en cours (409)
  8. Création manifest (avec zones: null ou [...]) + tâche de fond
  9. Retour 202 {id, status: preparing}

6.6 Comportement build (prepare_dataset) (v1.8, T50)
  Séquence :
  1. stop_all_ors()   (Q5 : en premier)
  2. Selon mode : merge (regions) ou _build_pbf_zones (zones)
  3. Écriture ors-config.yml (port 8002, 2 profils, T36)
  4. Création graphs/, elevation_cache/, logs/ (T38, chmod 2770)
  5. systemctl start ors@{id}
  6. _wait_ready (T37) : 3 confirmations @3 s + abandon si is-failed
  7. status=ready (ou failed + last_log_tail)

  Timeouts :
    OSMIUM_MERGE_TIMEOUT_S   : 10 min
    OSMIUM_EXTRACT_TIMEOUT_S : 10 min par région
    BUILD_TIMEOUT_S          : 45 min (T35 + T57-B)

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
    - type accepté : Polygon uniquement
    - fermeture    : auto-fermeture silencieuse
    - sommets      : max 1000
    - précision    : arrondi serveur à 5 décimales
    - coordonnées  : WGS84 (lon/lat), bornes ±180 / ±90
    - couleur      : ^#[0-9a-fA-F]{6}$ si fournie
    - description  : ≤ 2000 caractères
    - name         : non vide, ≤ 200 caractères

  Champs modifiables (PUT) : name, description, color, geometry
  Champs calculés serveur   : bbox, created_at, updated_at, revision
  Champs immuables          : id, created_at
  Génération id : fourni par M1, unicité via O_CREAT|O_EXCL (409 collision)
  PUT (pas PATCH) : remplacement complet
  Aire (bonus, D.3) : polygon_area_km2(geometry) — Shoelace + cos(lat)
  Note (T57-C) : index.json supprimé si vide

6.10 Endpoints admin (T55, T56) + Aux (v1.10)
  Auth : header X-Admin-Token (ADMIN_TOKEN dans hermes.conf, 64 hex)
         Comparaison en temps constant (hmac.compare_digest)
         401 "X-Admin-Token absent ou invalide"
         Si ADMIN_TOKEN vide → 500 "ADMIN_TOKEN non configuré côté serveur"

  Module auth.py : dépendance FastAPI require_admin, à injecter via
  Depends(require_admin) sur chaque route admin.

  POST /api/v1/regions
    Payload : {"id": "monaco", "geofabrik_id": "europe/monaco"}
    Validation id (validate_region_id) :
      - lowercase auto (E9, C2)
      - regex ^[a-zA-Z0-9_-]{1,64}$
      - "regions" et "index" réservés
    Télécharge PBF (whitelist, streaming, 5 Go max, 600s timeout)
    + .poly (best-effort) + met à jour regions.json
    Race condition (C3) : asyncio.Lock _OP_LOCK
    Refus si build en cours (409)
    Retour : {"id", "size_bytes", "updated_at"}

  PUT /api/v1/regions/{id}
    Re-télécharge, remplace atomiquement
    Retourne {id, updated_at, affected_datasets}
    Ne reconstruit PAS les datasets existants
    Race protégée par Lock
    Refus si build en cours (409)

  DELETE /api/v1/regions/{id}
    Supprime fichiers + entrée. Datasets existants → stale=true.
    Retour 204.

  GET /api/v1/geofabrik/regions
    Paramètre ?refresh=true (sinon TTL 7j)
    Enveloppe {fetched_at, regions: [...]} (E6)
    11 champs par région (E1-E4)
    Filtre : entrées avec urls.pbf + geometry présente
    Cache fichier : /srv/hermes/pbf/geofabrik_catalog.json
    TTL cache : 7 jours

  GET /api/v1/datasets/{id}/aux — v1.10 (M1, sans auth)
    Réponse 200 :
    {
      "datasetId": "...",
      "communes": { "name", "exists", "sizeBytes", "modifiedAt" },
      "tunnels":  { ... },
      "mm":       { ... },
      "preparing": bool,
      "startedAt": str|null,
      "lastError": str|null,
      "loadedInMemory": bool,
      "activeDataset": str|null
    }
    Codes : 200, 404
    `loadedInMemory` + `activeDataset` : diagnostic (dataset actif en cache)
    `mm.modifiedAt=null` si mm/ non-traversable (bug chmod -R 640)

  POST /api/v1/datasets/{id}/aux/prepare — v1.10 (admin)
    Payload : {"force": bool, "skipMm": bool}
    Vérifie dataset (404), build ORS en cours (409), aux déjà en cours (409)
    Pose /run/hermes-api/aux-prepare.lock
    Écrit /run/hermes-api/aux-started-at
    Lance hermes-prepare-aux.sh en tâche de fond
    À la fin : invalide l'index en mémoire si dataset actif
    Retour 202 :
    {
      "datasetId": "...",
      "status": "preparing",
      "startedAt": "...",
      "message": "Préparation en tâche de fond. Consulter GET /datasets/{id}/aux"
    }
    Timeout : AUX_MM_PREPARE_TIMEOUT_S = 1800 s (30 min)

  UI admin — refonte v1.9 (T57-I)
  -------------------------------
  Vue unifiée 3 colonnes (Catalogue | Carte | Régions) sur /admin/.
  Anciennes URLs /admin/regions et /admin/geofabrik conservées (stubs
  avec redirection JS vers /admin/?focus=…).

  Auth (T57-I v1.9) :
    - Token dans localStorage.hermes_admin_token
    - Header X-Admin-Token sur chaque fetch
    - Toolbar permanente + modal `<dialog>` natif
    - Overlay « Token requis » si absent
    - Bouton « Déconnexion » vide le localStorage

  Stockage client (localStorage + IndexedDB) :
    - hermes_admin_token           : token admin
    - hermes_admin_theme           : auto|light|dark
    - hermes_admin_countries       : filtre pays CSV
                                     (défaut : France, Italie, Suisse, Espagne)
    - hermes_admin_max_download_mb : limite téléchargement (défaut 500)
    - IndexedDB hermes_admin/catalog : cache catalogue (TTL 24 h)

  Fonctionnalités (T57-I v1.9) :
    - Pico.css + surcharge densification
    - Thème clair/sombre/auto (toggle + prefers-color-scheme)
    - Arbre catalogue avec filtre pays bilingue
    - Carte Leaflet partagée (hover catalogue + liste)
    - Régions configurées colorées par state sur la carte
    - Drapeaux flagcdn.com, icônes @mdi/font
    - Traduction FR des continents/pays (Intl.DisplayNames natif)
    - Cache catalogue IndexedDB (~3 Mo, TTL 24 h)
    - Garde-fou téléchargement (500 Mo, configurable)

  Aucun cookie, aucune session serveur.

6.11 Communes (v1.10, Phase C)
  ----------------------------------------------------------------
  Rôle : détection des communes traversées par une trace GPX.

  Endpoint : POST /api/v1/communes/detect (M1, sans auth)
  Contrat Pydantic : voir communes & tunnels.md v1.10 §6.1

  Algorithme (passage_communes) :
    1. LineString 2D (élévation ignorée pour la projection)
    2. STRtree.query(line, predicate=intersects) sur toutes les
       relations `admin_level` du dataset
    3. Filtre admin_level (mapping pays ou override params.adminLevel)
    4. Intersection exacte LineString × polygones
    5. line.project() → fraction 0..1 → km via Haversine cumulé
    6. Filtre minSegmentKm (A8) — avant fusion
    7. Tri chronologique
    8. Fusion passages contigus (même nom + gap < gapMaxM) (A9)
    9. Marquage ambiguous (chevauchement > 1 m avec autre commune)
   10. Renumérotation passage / nbPassagesTotal

  Mapping admin_level par pays (A4) :
    | Pays     | admin_level | Note                                    |
    |----------|-------------|-----------------------------------------|
    | France   | 8           | commune                                 |
    | Espagne  | 8           | municipio                               |
    | Italie   | 8           | comune                                  |
    | Suisse   | 8           | commune / Gemeinde                      |
    | Monaco   | 8           | commune (A4 confirmé 9 nov. — pas 4)    |
    | Autres   | 8 (fallback)| WARNING dédupliqué (A5, _warned_countries) |

  Monaco (A4) : 1 relation admin_level=2 (pays) + 1 relation admin_level=8
  (commune) + 8 relations admin_level=10 (quartiers). Le défaut 8 retourne
  la commune entière (1 polygone).

  Filtre à la requête (A10) : params.adminLevel optionnel (override).
  Ex : "2" → pays, "6" → départements, "10" → quartiers.

  Chargement lazy :
    - CommuneIndex.from_geojson(path) : parse JSON + shape() +
      make_valid() + filtre "if not admin_level" (skip) + STRtree
    - ~25-30 Mo RSS pour 1276 relations PACA
    - Premier appel : 2.2 s (parse 27 Mo + STRtree)
    - Appels suivants : 17 ms
    - Bascule dataset : recharge ~2 s
    - POST /instances/{id}/stop → unload_dataset()

  Fusion passages contigus (A9) :
    | Cas | Comportement |
    |-----|--------------|
    | Nice(0-100), Nice(102-300) gap 2m | Fusionné |
    | Nice(0-100), Monaco(100-102,2m), Nice(102-300) avec minSeg=5m | Monaco filtré → fusionné |
    | Nice(0-100), Monaco(100-200), Nice(200-300) | Non fusionné |
    | Nice(0-100), Monaco(100-120,20m), Nice(120-300) avec minSeg=5m | Monaco conservé → non fusionné |

  Sécurité : parseur maison (A6), pas de geopandas/fiona/pyproj.
  `make_valid()` sur géométries invalides ; features sans admin_level
  skippées au chargement (économie ~15 % mémoire, log INFO).

  Logging : handler StreamHandler explicite sur hermes.communes.
  Messages :
    [aux] N feature(s) sans admin_level ou invalides ignorées dans <path>
    [aux] communes index loaded dataset=<id> (N relations)
    [aux] pays '<X>' non mappé, fallback admin_level=8
          (warning affiché une seule fois par pays)

  Tests : 13/13 (tests/test_communes.py). Couvre haversine, filtre,
  fusion, non-fusion, mapping pays, adminLevel forcé, ambiguous,
  dégénérés (moins de 2 points, hors zone, points identiques).

  Codes HTTP :
    200 succès (même si passages: [])
    404 communes.geojson absent
    422 moins de 2 points, coords invalides
    500 erreur interne

6.12 Tunnels (v1.10, Phase D)
  ----------------------------------------------------------------
  Rôle : détection des tunnels traversés par une trace GPX.

  Endpoint : POST /api/v1/tunnels/detect (M1, sans auth)
  Contrat Pydantic : voir communes & tunnels.md v1.10 §6.2

  Pipeline (_run_map_matching + detect) :
    1. tracks.csv (id, lon, lat) dans tmpdir
    2. subprocess map_matching_2 --match
         --input mm/ --tracks tracks.csv --output tmpdir
         --filename matches.csv --x lon --y lat
         --columns id,aborted
         --candidates candidates.csv
         --candidates-columns id,edge_id,projection,is_result
    3. Vérifie aborted=no dans matches.csv
    4. Lit candidates.csv, filtre is_result=true
    5. Lookup edge_id ∈ TunnelIndex.by_way
    6. Projection candidate.projection (WKT POINT) sur LineString originale
       → km
    7. Runs groupés par groupId → startKm (min), endKm (max), lengthM
    8. Filtre minLengthM (défaut 50 m)
    9. Contrôle altimétrique optionnel (a posteriori, ne force pas le choix)

  A2 — Edge IDs : entiers nus (pas de préfixe w). Format CSV quoté :
    "164338236,851792661,982081599,..."
    TunnelIndex.by_way utilise des clés str sans préfixe
    (tolérance w123 → lstrip("w") pour compatibilité)

  A12 — --simplify osm-aware : préserve les OSM IDs, indispensable
    pour la cohérence edge_ids ↔ wayIds.

  A13 — --candidates : --edge_ids seul ne donne pas la position sur
    la trace. --candidates fournit projection (WKT POINT), qu'on
    projette sur la trace originale.

  A15 — Limitation importante (Monaco, tunnels urbains) :
    - map_matching_2 n'utilise PAS l'altitude en entrée du HMM
      (lon/lat uniquement)
    - GPX édités (Strava, RunWithGPS, Garmin Connect, OpenRunner) ont
      des altitudes lissées par DEM, pas barométriques
    - Monaco a 3-4 niveaux de routes superposés dans 20 m
    - Conséquence : tunnels urbains non détectés
    - Tunnels isolés (Tende, Fréjus, Cluse) restent détectables
    - altimetricCheck valide un tunnel matché, ne peut PAS le forcer

  Performance : ~100-500 ms par appel (subprocess + lecture + projection).
  MM_MATCH_TIMEOUT_S = 120 s.

  Test Monaco (validation Phase D) :
    - map_matching_2 --prepare : 0.18 s, 2.4 Mo
    - tunnels-logiques.json : 12 Ko, 86 groupes
    - Match 3 points : 0.017 s, 6 edges
    - Intersection avec tunnels Monaco : ∅ (vrai négatif confirmé)

  Groupement des ways connectés (group_tunnels.py) :
    - Parseur OPL (pas pyosmium)
    - Union-find sur node IDs partagés
    - Sortie : [{groupId, name, wayIds}] (wayIds sans préfixe)
    - Faux positifs OSM : un group peut mélanger un tunnel avec la
      route de surface à son entrée (nœud partagé). Filtre minLengthM
      côté client (ex 200 m) élimine les fragments courts.

  Logging : handler StreamHandler explicite sur hermes.tunnels.
  Messages :
    [aux] tunnels index loaded dataset=<id> (N groups)

  Tests : 9/9 (tests/test_tunnels.py). Couvre TunnelIndex lookup,
  tolérance préfixe w, detect (mock map_matching_2), filtre
  minLengthM, edges inconnus, altimétrie (3 cas), validation.

  Codes HTTP :
    200 succès (même si tunnels: [])
    404 tunnels-logiques.json ou mm/ absent
    422 moins de 2 points, coords invalides
    500 map_matching_2 absent, timeout, ou erreur interne

================================================================================
7. SÉCURITÉ SYSTÈME
================================================================================
(Inchangé v1.9, sauf ajout du token admin en v1.8)

7.1 SSH : clés uniquement
7.2 Pare-feu : aucun
7.3 Mises à jour : manuelles
7.4 Comptes : root verrouillé
7.5 Clavier : Bluetooth
7.6 Permissions : groupe hermes-datasets + setgid
7.7 Durcissement systemd (inchangé)
7.8 Token admin : stocké dans hermes.conf, permissions 640 root:hermes-api
    (T57-A). Non loggé côté client ni côté serveur (sauf debug).
7.9 v1.10 : /opt/hermes-api/ en root:hermes-api, g+w. Sans risque
    runtime (ProtectSystem=strict prime). Permet pip install et
    pytest.ini sans sudo.
7.10 v1.10 : Routes M1 communes/tunnels/aux (sans auth) protégées
    uniquement par ZeroTier. Ne pas exposer sur Internet.
7.11 v1.10 : Routes admin aux/prepare protégées par X-Admin-Token
    (comme regions).

================================================================================
8. VEILLE, RÉVEIL, DISPONIBILITÉ
================================================================================
(Inchangé v1.9, sauf signal aux-prepare-lock en v1.10)

8.1 Mécanisme
  Timer            : hermes-idle.timer (toutes les 5 min)
  Script           : /opt/hermes-api/scripts/hermes-idle-check.sh
  Config           : /etc/hermes/hermes.conf (T35)
  Grâce            : IDLE_GRACE_MINUTES=15

8.2 Signaux d'activité (T23 + v1.10)
  Signal 1a : Build ORS en cours (/run/hermes-api/build.lock)
  Signal 1b (v1.10) : Préparation aux en cours
             (/run/hermes-api/aux-prepare.lock)
  Signal 2  : Sessions SSH actives (who -s)
  Signal 3  : Connexions établies sur 8002 / 9000
  Signal 4  : Ping API (last-activity touché par le middleware)

8.3 Journalisation (T33, T43 + v1.10)
  logger -t hermes-idle "Activité détectée (cause: <X>)"
    X ∈ {build-lock, aux-prepare-lock, ssh, connection}
  logger -t hermes-idle "Inactivité dépassée (Ns). Mise en veille."
  exit 0 explicite en fin de script
  Consultation : journalctl -t hermes-idle --since "1 hour ago"

8.4 Veille manuelle / dry-run
  sudo /opt/hermes-api/scripts/hermes-idle-check.sh --dry-run
  sudo /opt/hermes-api/scripts/hermes-idle-check.sh --dry-run --ignore-ssh --ignore-conn
  sudo /opt/hermes-api/scripts/hermes-idle-check.sh --dry-run --ignore-aux   (v1.10)

8.5 Extinction réelle
  sudo /usr/bin/systemctl poweroff
  (wrappers shutdown/poweroff/halt redirigés vers suspend, phase 0.6)

================================================================================
9. CONVENTIONS AVEC L'APP M1
================================================================================
  Document d'interface : ~/notes/hermes-api-contract.md
  URLs : http://10.15.58.131:8002/... et :9000/api/v1/...
  WoL  : UDP port 9 vers 87.91.31.205 (MAC 68:5b:35:a8:5c:65)

9.1 Découpage côté M1 (T47) — inchangé
    Segments ≤ 50 km pour contourner la limite ORS 100 km.

9.2 Cycle de vie typique (v1.10)
  1. GET  /api/v1/ping (toutes les 30s, keep-alive)
  2. [optionnel] GET /api/v1/regions + GET /api/v1/polygons
  3. [optionnel] POST /api/v1/polygons {id, name, geometry}
  4. POST /api/v1/datasets {name, regions} OU {name, zones}
     → 202 preparing
  5. GET  /api/v1/datasets/{id} (polling) → status=ready
  6. [optionnel] GET /api/v1/datasets/{id}/aux (v1.10)
     → vérifier artefacts communes/tunnels/mm disponibles
  7. POST /api/v1/instances/{id}/start     → 200 starting
  8. Attente santé ORS ~15-70 s selon dataset
  9. [pour chaque segment ≤ 50 km, T47]
     POST /ors/v2/directions/{profile}/geojson
 10. POST /api/v1/communes/detect (v1.10) → 200 {passages[]}
 11. POST /api/v1/tunnels/detect (v1.10) → 200 {tunnels[]}
 12. POST /api/v1/instances/{id}/stop      → 200 stopped
     (v1.10 : unload communes + tunnels)
 13. (optionnel) inactivité → veille auto après 15 min
 14. (réveil) WoL UDP/9 vers box FAI

  Note (A7) : si M1 rappelle communes/tunnels après stop, le premier
  appel recharge l'index (~2 s PACA, ~1 s Monaco). Les suivants : 17 ms.

  Note (A15) : tunnels urbains (Monaco) non détectés. M1 avertit
  l'utilisateur, ne bloque pas.

================================================================================
10. DÉCISIONS DIFFÉRÉES
================================================================================
(Inchangé v1.7, sauf D3 partiellement absorbée par Phase 8)

D1 : ✅ Résolue (5 nov. 2026, phase 4).
D2 : Élévation (SRTM vs Copernicus) — SRTM retenu.
D3 : Pipeline GPX communes + tunnels — ✅ Réalisé v1.10 (Phase 8).
D4 : Statut PostGIS — non nécessaire v1.10 (stockage disque + shapely).
D5 : ✅ Résolue (FastAPI).
D6 : ⚠️ Différée (fallback IP, T22).
D7 : Rétention .osm.pbf — après quelques mois d'usage.
D8 (v1.10) : Tunnels urbains denses — limitation documentée (A15).
             Prérequis : altitude barométrique brute + pré-filtre HMM.
             Hors scope v1.10.
D9 (v1.10) : Fallback OSM France — non applicable v1.10.

================================================================================
11. PLAN D'INSTALLATION
================================================================================
Phase 0 ✅ (4 nov. 2026)
Phase 1 ✅ (4 nov. 2026)
Phase 2 ✅ (5 nov. 2026)
Phase 3 ✅ (5 nov. 2026)
Phase 4 ✅ (5 nov. 2026)
Phase 5 ✅ (5 nov. 2026)
Phase 6 ⏸️ (post-traitement, si décidé — D3 absorbée, D4 non nécessaire)
Phase 7 ✅ (spécifiée 6 nov. 2026, implémentée 7 nov. 2026 via étape D)
Phase 8 ✅ (Phase C/D/E réalisées 8-9 nov. 2026)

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

Phase 8 (Enrichissement géographique, 8-9 nov. 2026) :
  8.1 ✅ Décisions structurantes (A1–A15)
  8.2 ✅ Modules Python (communes.py, tunnels.py, aux.py, timeutils.py)
       + scripts (group_tunnels.py, hermes-prepare-aux.sh)
  8.3 ✅ 4 routes (communes/detect, tunnels/detect, aux/prepare, aux)
  8.4 ✅ Dépendances (shapely 2.2.0, map_matching_2 1.2.1 AppImage)
  8.5 ✅ Tests unitaires (35/35 : 13+9+13)
  8.6 ✅ Validation runtime (3 pipelines PACA/Monaco)
  8.7 ✅ Corrections post-déploiement (3 bugs)
  8.8 ✅ Documentation v1.10 (5 documents)
  8.9 ✅ Bilan Phase 8

================================================================================
12. ANNEXES
================================================================================

A. Commandes utiles (inchangé v1.9, + v1.10)
  - Préparer aux (CLI) :
    sudo -u hermes-api /opt/hermes-api/scripts/hermes-prepare-aux.sh <id>
    --force (régénérer), --skip-mm (rapide)
  - Statut aux : curl /api/v1/datasets/<id>/aux | jq
  - Préparer aux (admin) : POST /api/v1/datasets/<id>/aux/prepare
  - Détecter communes : POST /api/v1/communes/detect
  - Détecter tunnels : POST /api/v1/tunnels/detect
  - Tests : pytest tests/ -v (35 tests)
  - map_matching_2 : /opt/map-matching-2/map_matching_2.AppImage --version

B. Structures de fichiers
  - communes.geojson : FeatureCollection, tags OSM (name, admin_level,
    ISO3166-1:alpha2, ref:INSEE, etc.)
  - tunnels-logiques.json : [{groupId, name, wayIds}] (wayIds sans préfixe w)
  - mm/ : graph.bin, index.bin, tags.bin (binaires map_matching_2)

C. Journalisation (v1.10)
  - [aux] messages (communes, tunnels, aux) :
    - N feature(s) sans admin_level ou invalides ignorées dans <path>
    - communes index loaded dataset=<id> (N relations)
    - tunnels index loaded dataset=<id> (N groups)
    - pays '<X>' non mappé, fallback admin_level=8
      (warning affiché une seule fois par pays) — WARNING
    - starting prepare dataset=<id> args=[...]
    - <stdout subprocess ligne par ligne>
    - prepare done dataset=<id>
    - <communes|tunnels> index unloaded dataset=<id>
  - Erreurs :
    - prepare failed dataset=<id>: <error>
    - prepare timeout dataset=<id>
    - prepare exception dataset=<id>: <error>
  - Consultation : journalctl -u hermes-api.service | grep "\[aux\]"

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
T51. Stockage des polygones custom. ✅ Réalisée (D.2).
T52. Suppression du mode bbox du POST /datasets. ✅ Réalisée (D.3).
T53. Limites de construction de datasets paramétrables. ✅ (D.1, D.3).
T54. CRUD des polygones custom. ✅ Réalisée (D.2).
T55. Application admin dédiée aux régions. ✅ Réalisée (D.5).
T56. URLs Geofabrik paramétrables. ✅ Réalisée (D.1, D.5).

### Décisions v1.8

- T57-A : hermes.conf en 640 root:hermes-api. ✅ Résolu (7 nov 2026).
- T57-G : regions.json geofabrik_id manquant. ✅ Résolu (D.5, migration).

### Décisions v1.9 (clôture T57)

- **T57-B** : ✅ Résolu (8 nov 2026). Défaut BUILD_TIMEOUT_S aligné 2700.
- **T57-C** : ✅ Résolu (8 nov 2026). index.json supprimé si vide.
- **T57-D** : ✅ Résolu (8 nov 2026) — statu quo assumé (bbox pure).
- **T57-E** : ✅ Résolu (8 nov 2026). Garde-fou budget au démarrage
        via lifespan() : WARNING si MAX_DATASET_REGIONS ×
        OSMIUM_EXTRACT_TIMEOUT_S > BUILD_TIMEOUT_S. Marge : 4 × 600 = 2400 s
        sous 2700 s (300 s).
- **T57-F** : ✅ Résolu (8 nov 2026). Migration @app.on_event("startup")
        → lifespan FastAPI (asynccontextmanager). Les 2 hooks historiques
        (`_on_startup_cleanup`, `_on_startup_budget_check`) sont fusionnés
        dans `lifespan()`. Plus de DeprecationWarning. Preuve : test négatif
        MAX=5 → 1 seule occurrence du WARNING (vs 2 avant).
- **T57-H** : ✅ Résolu (8 nov 2026). created_at des manifest.json
        uniformisé `YYYY-MM-DDTHH:MM:SSZ`. Anciens manifests (isoformat avec
        µs + offset) restent lisibles via datasets._parse_iso().
- **T57-I** : ✅ Résolu (8 nov 2026). Refonte complète de l'IHM admin :
        - Front-end pur (4 templates Jinja2)
        - Pico.css (CDN) densifié via surcharge de variables CSS
        - Vue unifiée /admin/ en 3 colonnes : Catalogue | Carte | Régions
        - Thème clair/sombre/auto (localStorage)
        - Toolbar + modal token + overlay
        - Cache IndexedDB du catalogue (TTL 24 h, ~3 Mo)
        - Drapeaux flagcdn.com, icônes @mdi/font
        - Traduction FR (Intl.DisplayNames natif)
        - Filtre pays persistant (bilingue slug + FR)
        - Garde-fou téléchargement (500 Mo configurable)
        - URLs /admin/regions et /admin/geofabrik redirigent vers
          /admin/?focus=…
        - Comportement fonctionnel inchangé
- **T57-J** : ✅ Résolu (8 nov 2026) — documentation uniquement.
        Découpage 5h.5 (formulaires HTML classiques) resté au stade de
        projet, jamais implémenté (D.5 a retenu SPA + fetch).

### Décisions v1.10 (Phase 8 — Communes, Tunnels, Aux)

- **A1** : Nom canonique du PBF source d'un dataset = `merged.osm.pbf`.
        Décision bloquante identifiée au démarrage Phase D. Utilisé par
        `hermes-prepare-aux.sh` et `_run_map_matching`. Pas de
        `routing.osm.pbf` (évite l'ambiguïté). ✅ Appliqué.
        → T58-A.

- **A2** : Edge IDs de map_matching_2 --match = **entiers nus** (pas de
        préfixe w). Format CSV quoté : "164338236,851792661,...".
        `tunnels-logiques.json` stocke `wayIds: ["164338236", ...]`.
        Code tolère w123 à la lecture (wid.lstrip("w")) pour compatibilité.
        ✅ Testé Monaco. → T58-B.

- **A3** : CLI map_matching_2 v1.2.1 confirmée :
        - --prepare --file <pbf> --output <dir> --simplify osm-aware
          --verbose
        - --match --input <mm> --tracks <csv> --output <dir>
          --filename <csv> --x lon --y lat --columns id,edge_ids
          --candidates <csv> --candidates-columns
          id,edge_id,projection,is_result
        - --server : **NOT YET IMPLEMENTED** dans v1.2.1
        ✅ Testé Monaco. → T58-C.

- **A4** : Monaco = `admin_level=8` (**pas 4**). Testé via osmium
        tags-filter sur monaco.osm.pbf : 1 relation admin_level=2
        (pays), 1 relation admin_level=8 (commune, name=Monaco), 8
        relations admin_level=10 (quartiers). Mapping
        COUNTRY_ADMIN_LEVELS["MC"] = "8". ✅ Testé runtime.
        → T58-D.

- **A5** : Pays non mappés → fallback "8" + WARNING **dédupliqué**
        via `_warned_countries` (1 seul warning par pays par session
        de service). Sans la dédup, 900 warnings à chaque chargement
        PACA. ✅ Testé runtime. → T58-E.

- **A6** : shapely seul (pas geopandas, fiona, pyproj). Parseur
        GeoJSON maison (json.load + shapely.geometry.shape +
        make_valid()). Réduit les dépendances venv et les risques
        d'installation sur Ubuntu 24.04. ✅ Testé runtime. → T58-F.

- **A7** : POST /instances/{id}/stop déclenche unload_dataset() pour
        communes ET tunnels. Couplage assumé (ensemble cohérent).
        Conséquence documentée : premier appel après stop recharge
        l'index (~2 s PACA, 17 ms Monaco). ✅ Testé runtime. → T58-G.

- **A8** : Filtre minSegmentKm appliqué **AVANT** fusion (et non
        après). Sinon un micro-passage parasite entre deux passages
        réels bloque la fusion. Ordre : intersections → filtre → tri
        → fusion → ambiguous → renumérotation. ✅ Testé unitaire.
        → T58-H.

- **A9** : Fusion passages contigus de même nom avec gap < gapMaxM
        (défaut **50 m**, pas 1 mm). Un aller-retour (Nice→Monaco→Nice)
        n'est pas fusionné (gap 150 m > 50 m). Un micro-passage de 8 m
        est fusionné si filtré par minSegmentKm (ex 20 m). ✅ Testé
        unitaire. → T58-I.

- **A10** : params.adminLevel optionnel côté client (défaut mapping
        pays, override possible "2"/"4"/"6"/"8"/...). Permet de
        retourner départements (niveau 6) ou quartiers (niveau 10)
        sans redéploiement. ✅ Testé unitaire. → T58-J.

- **A11** : `--geometry-types=polygon,multipolygon` sur osmium export
        (Phase C). Sans cette option, osmium export exporte aussi les
        member ways des relations (routes, rivières...) → 45 Mo au lieu
        de 27 Mo (PACA), 48 351 features au lieu de 1 506 (dont 42 220
        sans admin_level). ✅ Testé runtime PACA. → T58-K.

- **A12** : `--simplify osm-aware` sur mm --prepare (Phase D). Préserve
        les IDs OSM des ways, indispensable pour que les edge_ids du
        match correspondent aux wayIds du tunnels-logiques.json.
        Documenté dans --help map_matching_2. ✅ Testé Monaco. → T58-L.

- **A13** : `--candidates` (avec --candidates-columns
        id,edge_id,projection,is_result) en plus de --columns
        id,aborted. --edge_ids seul ne donne pas la position sur la
        trace ; projection (WKT POINT sur le réseau) permet de projeter
        sur la trace originale via Shapely → startKm/endKm fiables.
        ✅ Testé Monaco. → T58-M.

- **A14** : Lock aux-prepare.lock distinct de build.lock. Refus mutuel
        409. Signal aux-prepare-lock ajouté à hermes-idle-check.sh
        (4e signal après build-lock, avant ssh/connection). Flag
        --ignore-aux pour dry-run/tests. Empêche la veille pendant
        map_matching_2 --prepare (5-15 min PACA). ✅ Testé runtime.
        → T58-N.

- **A15** : Limitation Monaco = cas d'usage documenté, **pas un bug**.
        - map_matching_2 n'utilise pas l'altitude en entrée du HMM.
        - GPX édités (Strava, RunWithGPS, Garmin Connect, OpenRunner)
          ont des altitudes lissées par DEM, pas barométriques.
        - Monaco a 3-4 niveaux de routes superposés dans 20 m.
        - Conséquence : **tunnels urbains non détectés**. Tunnels isolés
          (Tende, Fréjus, Cluse) restent détectables (aucune route
          alternative de surface).
        ✅ Documenté. Dette technique notée (D8).
        → T58-D (limitation Monaco).

- **Fix v1.10 (bug découvert Phase E)** : `chmod -R 640 mm/` rend le
        dossier non-traversable (pas de bit x). Symptôme :
        mm.modifiedAt=null dans GET /aux (mais mm.exists=true).
        Solution : chmod 750 "$MM_DIR" + find "$MM_DIR" -type f -exec
        chmod 640 {} \. ✅ Corrigé dans hermes-prepare-aux.sh.

- **Fix v1.10 (bug découvert Phase E)** : tunnels.active_dataset()
        manquante. aux.get_status() l'appelle pour loadedInMemory /
        activeDataset. Sans elle, GET /aux → 500 AttributeError.
        ✅ Ajoutée dans tunnels.py (même pattern que communes.py).

- **Fix v1.10 (amélioration Phase E)** : logging.StreamHandler()
        explicite sur hermes.communes, hermes.tunnels, hermes.aux.
        logger.setLevel(INFO) seul ne suffit pas (root logger uvicorn
        à WARNING). Sans handler, les messages INFO sont perdus
        silencieusement. ✅ Testé runtime.

- **Fix v1.10 (qualité Phase C)** : _load_relations() skip les features
        sans admin_level au chargement (if not props.get("admin_level"):
        skipped += 1; continue). Économie ~15 % mémoire (230/1506
        features Monaco, mais surtout PACA 42 220 features parasites
        sur 48 351 si --geometry-types oublié). Log INFO [aux] N
        feature(s) sans admin_level ou invalides ignorées dans <path>.
        ✅ Testé runtime.

- **Fix v1.10 (qualité Phase C)** : DATASETS_ROOT =
        Path("/srv/hermes/datasets") exposé comme constante module dans
        aux.py. Permet les tests via monkeypatch.setattr(aux,
        "DATASETS_ROOT", tmp_path / "datasets") (13/13 tests verts sans
        filesystem réel). ✅ Testé unitaire.

================================================================================
FIN DU DOCUMENT
Version 1.10 — 9 novembre 2026
================================================================================