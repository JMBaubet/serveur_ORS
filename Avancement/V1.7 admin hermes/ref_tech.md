================================================================================
RÉFÉRENCE TECHNIQUE — SERVEUR `hermes`
Serveur OSM local, Mac mini 2012 — Ubuntu 24.04.5, ORS natif, sans Docker
Version 1.7 — 6 novembre 2026
================================================================================

Changements v1.7 (par rapport à v1.6) :
  - Spécifications serveur complétées pour l'app M1 et l'app admin :
    datasets custom par polygones (clipping osmium), CRUD /polygons,
    catalogue Geofabrik, endpoints admin, paramétrage des limites et
    des URLs de téléchargement.
  - Décisions T50 à T56.
  - §2.4 : ajout de 5 variables (limites + URLs Geofabrik).
  - §5.1 : ajout du champ `geofabrik_id` dans regions.json.
  - §5.4 (nouveau) : stockage des polygones custom.
  - §6.3 : routes enrichies (datasets, polygons, regions admin,
    catalogue Geofabrik).
  - §6.5 : POST /datasets accepte regions XOR zones (bbox supprimé).
  - §6.6 : prepare_dataset gère extract (zones) ou merge (regions).
  - §6.9 (nouveau) : validation et stockage des polygones.
  - §6.10 (nouveau) : endpoints admin.
  - Aucun changement matériel ni d'installation ; pas de nouvelle
    dépendance Python ni système.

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
  - Gestion des polygones custom (CRUD, T51/T54)
  - Gestion des instances ORS
  - Mise en veille automatique et réveil WoL (Phase 4)
  - Validation charge / robustesse (Phase 5)
  - Administration des régions et catalogue Geofabrik (T55/T56)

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
  Autres           : osmium-tool, acl, logrotate, zerotier-one 1.16.2,
                     psutil 7.2.2 (dans le venv hermes-api), jq

2.3 Comptes et groupes
  Compte admin     : jmbaubet
  Compte service   : ors, hermes-api
  Groupes          : hermes-datasets, systemd-journal

2.4 Configuration unifiée (T35, T53, T56)
  Fichier          : /etc/hermes/hermes.conf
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
  Consommateurs    :
    - hermes-idle-check.sh (source)
    - hermes-api/app/config.py (parseur)
    - ors@.service (EnvironmentFile)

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
(Inchangé v1.6)

  Java heap        : -Xmx4g (T39)
  Profils actifs   : driving-car, cycling-road (T36)
                     (cycling-regular retiré : inutile pour le cas d'usage)
  maximum_distance : limite ORS par défaut 100 km (code 2004 au-delà)
                     Conservée telle quelle (T40 fermée, sans objet).
                     M1 découpe en segments ≤ 50 km (T47).

================================================================================
5. DATASETS, RÉGIONS ET POLYGONES
================================================================================

5.1 regions.json
  Chemin           : /srv/hermes/pbf/regions.json
  Format           : { "<clé>": { "bbox": [minLon, minLat, maxLon, maxLat],
                                  "pbf": "<fichier local>",
                                  "poly": "<fichier .poly> (optionnel, T34)",
                                  "geofabrik_id": "<id Geofabrik> (T56)" } }
  Régions indexées : provence-alpes-cote-dazur (avec poly, avec geofabrik_id),
                     italy-nord-ovest (avec poly, avec geofabrik_id)
  Rôle             : contours GeoJSON (GET /api/v1/regions, T48),
                     base pour l'admin (POST/PUT/DELETE /regions, T55),
                     reconstruction des URLs de mise à jour (T56)
  Note             : les builds avec `regions: [...]` ne lisent PAS
                     regions.json ; seuls les PBF sur disque sont vérifiés.
  Note             : le champ bbox reste une métadonnée (indexation,
                     affichage, validation rapide) ; il n'est plus un
                     mode d'entrée de POST /datasets (T52).

5.2 Contours de région (T34 + T48, réalisés le 5 nov. 2026)
  Champ            : "poly": "<fichier .poly>" (optionnel)
  Source           : Geofabrik publie un .poly à côté de chaque .osm.pbf
                     (sauf PACA : pas publié → fallback bbox, T49)
  Usage            : affichage des régions sur carte dans l'app M1
  Endpoint         : GET /api/v1/regions (T48) → GeoJSON Polygon
  État actuel      : italy-nord-ovest.poly (16 Ko, contour réel)
                     provence-alpes-cote-d-azur.poly (15 Ko, contour réel)

5.3 Datasets de production
  provence-alpes-cote-dazur  : 1,7 Go, ready
  test-paca-italy-nord-ovest : 3,76 Go, ready (multi-régions, Phase 5)

5.4 Polygones custom (T51)
  Dossier          : /srv/hermes/polygons/
  Structure        : un fichier .geojson par polygone
                     + un index.json (liste des ids + métadonnées légères)
                     Ex:
                       /srv/hermes/polygons/
                       ├── ma-zone-nice.geojson
                       ├── ma-zone-marseille.geojson
                       └── index.json
  Permissions      : root:hermes-datasets, 640 pour les fichiers,
                     2750 pour le dossier
  Namespace        : indépendant de regions.json. Un polygone nommé
                     "provence-alpes-cote-dazur" peut coexister avec la
                     région du même nom (entités distinctes).
  Auto-réparation  : index.json peut être régénéré par scan du dossier
                     en cas de désynchronisation.
  Champs           : id, name, geometry, description?, color?,
                     bbox, created_at, updated_at, revision
                     (cf. §6.9)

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

6.3 Routes
  Datasets (M1) :
    - GET  /api/v1/datasets
    - GET  /api/v1/datasets/{id}
    - POST /api/v1/datasets                     (regions XOR zones)
    - DELETE /api/v1/datasets/{id}
  Instances (M1) :
    - GET  /api/v1/instances
    - POST /api/v1/instances/{id}/start
    - POST /api/v1/instances/{id}/stop
  Régions (M1, lecture) :
    - GET  /api/v1/regions                       (T48)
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

6.4 Technologie
  Python 3.12 + FastAPI + uvicorn (venv /opt/hermes-api/venv)
  Templates UI admin : Jinja2 (à ajouter au venv, T55)

6.5 Comportement POST /datasets (v1.7, T52)
  Payload accepté (XOR strict) :
    {"name": "...", "regions": ["paca", "italy-nord-ovest"]}
    {"name": "...", "zones":   ["ma-zone-nice", "ma-zone-marseille"]}
  Le mode bbox est supprimé (T52).

  Séquence :
  1. Validation payload (regions XOR zones)       → 400 si invalide
  2. Résolution :
     - regions : resolve_regions() (lit regions.json, vérifie les PBF)
     - zones   : resolve_zones()   (lit polygons/index.json, vérifie les
                                     fichiers .geojson)
  3. Validation des limites (T53) :
     - nombre de régions concernées ≤ MAX_DATASET_REGIONS
     - surface totale des zones ≤ MAX_DATASET_AREA_KM2
     - nombre de zones ≤ MAX_DATASET_ZONES
     → 400 si dépassement
  4. Validation présence PBF (T44)                → 400 si manquant
  5. Vérification build en cours (409)
  6. Création manifest + tâche de fond
  7. Retour 202 {id, status: preparing}

  Note : pas de mixte regions + zones (T52). Si les deux sont fournis,
  400 "regions et zones sont mutuellement exclusifs".

6.6 Comportement build (prepare_dataset) (v1.7, T50)
  1. stop_all_ors()
  2. Selon le mode :
     a. Mode regions : osmium merge des PBF (comportement inchangé)
     b. Mode zones   : pour chaque zone, osmium extract
                       --strategy=complete_ways --polygon <fichier>
                       sur chaque région intersectée (via bbox),
                       puis osmium merge des extractions
  3. Écriture ors-config.yml (port 8002, 2 profils, T36)
  4. Création graphs/, elevation_cache/, logs/ (T38, chmod 2770)
  5. systemctl start ors@{id}
  6. _wait_ready (T37) : 3 confirmations @3 s + abandon si is-failed
  7. status=ready (ou failed + last_log_tail)

  Timeouts :
    OSMIUM_MERGE_TIMEOUT_S   : 10 min
    OSMIUM_EXTRACT_TIMEOUT_S : 10 min (par zone)
    BUILD_TIMEOUT_S          : 45 min (T35)

6.7 Build lock (T25)
  Fichier          : /run/hermes-api/build.lock
  Posé par         : _run_prepare (main.py), try/finally
  Rôle             : empêche la mise en veille pendant un build
  Preuve Phase 5   : 4 ticks `cause: build-lock` journalisés

6.8 Middleware /ping
  Touche /run/hermes-api/last-activity à chaque requête HTTP.
  Permet le keep-alive client (30 s côté app M1).

6.9 Gestion des polygones custom (T51, T54)
  Schéma (fichier .geojson) :
    {
      "id": "ma-zone-nice",
      "name": "Zone Nice - Col de Turini",
      "description": "...",              (optionnel)
      "color": "#3b82f6",                (optionnel)
      "geometry": { "type": "Polygon", "coordinates": [[...]] },
      "bbox": [min_lon, min_lat, max_lon, max_lat],   (calculé serveur)
      "created_at": "2026-11-06T10:30:00Z",
      "updated_at": "2026-11-06T10:30:00Z",
      "revision": 1
    }

  Validation géométrique (T54) :
    - type accepté : Polygon uniquement
                     (pas de MultiPolygon, pas de trous)
    - fermeture    : auto-fermeture silencieuse si 1er ≠ dernier point
    - sens         : horaire ou anti-horaire (libre)
    - sommets      : max 1000
    - précision    : arrondi serveur à 5 décimales (~1 m)

  Champs modifiables (PUT) : name, description, color, geometry
  Champs calculés serveur   : bbox, created_at, updated_at, revision
  Champs immuables          : id (fourni par M1), created_at

  Génération de l'id : M1 fournit (slug ASCII [a-zA-Z0-9_-], 1-64 chars),
                       unicité vérifiée par O_CREAT|O_EXCL (atomique).
                       Collision → 409. "index" est réservé (400).

  Pas d'historique des versions : seule `revision` est incrémentée à
  chaque PUT. Un retour arrière se fait en re-dessinant le polygone.

  Pas de filtres GET /polygons (pas de near, pas d'intersect, pas de
  pagination). M1 filtre côté client.

  PUT (pas PATCH) : remplacement complet de l'objet.
  M1 envoie {name, description?, color?, geometry} ; le serveur recalcule
  bbox, incrémente revision, met à jour updated_at.

6.10 Endpoints admin (T55, T56)
  Auth : header X-Admin-Token (valeur dans /etc/hermes/hermes.conf,
         variable ADMIN_TOKEN, à ajouter en T55).

  POST /api/v1/regions
    Payload : {"id": "monaco", "geofabrik_id": "europe/monaco"}
    Télécharge PBF + poly depuis GEOFABRIK_BASE_URL, valide osmium
    fileinfo, place dans /srv/hermes/pbf/, ajoute dans regions.json.
    Refus si build en cours (409). Whitelist : URLs commençant par
    GEOFABRIK_BASE_URL. Taille max 5 Go. Timeout 10 min.

  PUT /api/v1/regions/{id}
    Re-télécharge PBF + poly depuis geofabrik_id, remplace atomiquement
    les fichiers, met à jour updated_at.
    Ne reconstruit PAS les datasets existants (responsabilité utilisateur).
    Retourne la liste affected_datasets (parcours des manifest.json).
    Refus si build en cours (409).

  DELETE /api/v1/regions/{id}
    Supprime les fichiers .pbf et .poly et l'entrée dans regions.json.
    N'échoue pas si des datasets existants utilisent encore cette région
    (leur merged.osm.pbf reste intact).

  GET /api/v1/geofabrik/regions
    Télécharge GEOFABRIK_CATALOG_URL (cache local, rafraîchi toutes les
    24 h), renvoie la liste des régions disponibles avec :
    id, name, parent, size, last_update, already_added (bool).

  Champ `stale` dans GET /api/v1/datasets :
    true si au moins une région du dataset a été mise à jour (updated_at
    de la région > created_at du dataset). Permet à M1 d'afficher un
    badge "à reconstruire".

================================================================================
7. SÉCURITÉ SYSTÈME
================================================================================
(Inchangé v1.6 — sauf ajout d'un token admin en T55, à documenter dans
hermes.conf lors de l'implémentation)

7.1 SSH : clés uniquement
7.2 Pare-feu : aucun
7.3 Mises à jour : manuelles
7.4 Comptes : root verrouillé
7.5 Clavier : Bluetooth
7.6 Permissions : groupe hermes-datasets + setgid
7.7 Durcissement systemd (inchangé)

================================================================================
8. VEILLE, RÉVEIL, DISPONIBILITÉ
================================================================================
(Inchangé v1.6)

================================================================================
9. CONVENTIONS AVEC L'APP M1
================================================================================
  Document d'interface : ~/notes/hermes-api-contract.md
  URLs : http://10.15.58.131:8002/... et :9000/api/v1/...
  WoL  : UDP port 9 vers 87.91.31.205 (MAC 68:5b:35:a8:5c:65)

9.1 Découpage côté M1 (T47) — inchangé
9.2 Cycle de vie typique (v1.7) :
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
(Inchangé v1.6)

================================================================================
11. PLAN D'INSTALLATION
================================================================================
Phase 0 ✅
Phase 1 ✅
Phase 2 ✅
Phase 3 ✅
Phase 4 ✅ (5 nov. 2026)
Phase 5 ✅ (5 nov. 2026)
Phase 6 ⏸️ (post-traitement, si décidé)
Hors phases : spécifications serveur (T50–T56) — 6 nov. 2026
              implémentation à venir (étape D)

================================================================================
12. ANNEXES
================================================================================
A. Commandes utiles (inchangé v1.6)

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
T50. Clipping osmium pour les datasets custom (zones).
     Mode regions : osmium merge (inchangé).
     Mode zones  : osmium extract --strategy=complete_ways sur
                   chaque région intersectée, puis merge.
     Suppression du mode bbox (voir T52).
T51. Stockage des polygones custom : un fichier .geojson par
     polygone + index.json dans /srv/hermes/polygons/.
     Namespace séparé de regions.json. Auto-réparation de l'index
     par scan du dossier.
T52. Suppression du mode bbox du POST /datasets.
     Payload accepte regions XOR zones (mutuellement exclusifs).
     Le champ bbox reste une métadonnée dans regions.json (indexation,
     affichage, validation rapide), mais n'est plus un mode d'entrée.
     Pas de mixte regions + zones.
T53. Limites de construction de datasets paramétrables dans
     hermes.conf :
     MAX_DATASET_REGIONS=4       (régions PBF concernées)
     MAX_DATASET_AREA_KM2=50000  (surface totale des zones)
     MAX_DATASET_ZONES=100       (nombre de zones, garde-fou anti-abus)
     Configurables pour suivre l'évolution matérielle du serveur.
T54. CRUD des polygones custom : POST, GET, GET/{id}, PUT, DELETE.
     Pas de PATCH (PUT remplacement complet). Pas d'historique
     (revision seule). Pas de filtres GET. Namespace séparé des
     régions. Validation Polygon uniquement, auto-fermeture,
     sens libre, 1000 sommets max, arrondi 5 décimales. id fourni
     par M1 (O_CREAT|O_EXCL), 409 si collision. bbox calculée
     serveur, renvoyée dans GET /polygons (liste complète).
T55. Application admin dédiée aux régions :
     - UI web servie par hermes-api sur /admin (pas de GUI requise)
     - Auth par token (X-Admin-Token dans hermes.conf)
     - Catalogue Geofabrik consultable (GET /geofabrik/regions)
     - Ajout (POST /regions), mise à jour (PUT /regions/{id}),
       suppression (DELETE /regions/{id})
     - Mise à jour d'une région ne reconstruit pas les datasets
       existants ; signalement via affected_datasets (réponse PUT)
       et stale (GET /datasets)
     - Architecture REST, Jinja2 pour les templates
T56. URLs Geofabrik paramétrables dans hermes.conf :
     GEOFABRIK_BASE_URL=https://download.geofabrik.de
     GEOFABRIK_CATALOG_URL=https://download.geofabrik.de/index-v1.json
     Champ geofabrik_id dans regions.json (ex: europe/france/
     provence-alpes-cote-d-azur) pour reconstruire les URLs de
     mise à jour. Fallback OSM France reporté (T57 non validée).

================================================================================
FIN DU DOCUMENT
Version 1.7 — 6 novembre 2026
================================================================================