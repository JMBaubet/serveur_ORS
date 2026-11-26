# hermes — notes d'accès et de configuration

> Version 1.8 — 7 novembre 2026
> Compte : jmbaubet (admin)
> Fichier : /home/jmbaubet/notes/hermes.md (chmod 600, dossier 700)
>
> Changements v1.8 (par rapport à v1.7) :
>   - Implémentation des décisions T50–T56 (étape D : D.1 à D.6, 7 nov 2026).
>   - §3 : ajout ADMIN_TOKEN, OSMIUM_EXTRACT_TIMEOUT_S,
>     GEOFABRIK_DOWNLOAD_TIMEOUT_S, POLYGONS_DIR. Jinja2 3.1.6 +
>     MarkupSafe 3.0.4 installés dans le venv. Drop-in rwpaths-pbf.conf.
>   - §4.4 : ACL /srv/hermes/pbf + regions.json hermes-api:hermes-datasets 640.
>   - §4.7 Polygones custom : spécifié → réalisé.
>   - §4.8 Mode zones avec clipping : spécifié → réalisé.
>   - §5 : commandes admin (POST/PUT/DELETE /regions, /geofabrik/regions,
>     UI /admin).
>   - §7 : mesures D.6 (builds PACA 525 s, Monaco 15 s, zones 80 s).
>   - §8 : T50–T56 marquées ✅ Réalisées. T57-A résolu. T57-B à T57-J
>     documentés comme candidats.
>   - §9 : nouveaux points d'attention (Lock asyncio, lowercase,
>     state 4 valeurs, HEAD lazy, complexité RBAC UI).
>   - §11 : T57 candidats.
>   - T57-A résolu : hermes.conf en 640 root:hermes-api.
>
> Changements v1.7 (par rapport à v1.6) :
>   - Spécifications serveur complétées (T50–T56) pour l'app M1 et
>     l'app admin : datasets custom par polygones avec clipping osmium,
>     CRUD /polygons, catalogue Geofabrik, endpoints admin, limites
>     paramétrables, URLs Geofabrik paramétrables.
>   - /etc/hermes/hermes.conf : 5 nouvelles variables (MAX_DATASET_REGIONS,
>     MAX_DATASET_AREA_KM2, MAX_DATASET_ZONES, GEOFABRIK_BASE_URL,
>     GEOFABRIK_CATALOG_URL).
>   - Mode bbox supprimé de POST /datasets (T52). regions XOR zones.
>   - §4.7 et §4.8 ajoutés (polygones custom, clipping).
>   - T34, T45, T46 marquées ✅.
>
> Changements v1.6 (par rapport à v1.5) :
>   - Phase 5 réalisée et validée : tests de charge (baseline, ORS chargé,
>     3×30), build multi-régions PACA + Italie Nord-Ouest (26 min, 3,76 Go),
>     routage transfrontalier, cycle client M1 simulé, veille + WoL, tests
>     dégradés T31 (4/4).
>   - Configuration unifiée : /etc/hermes/idle.conf → /etc/hermes/hermes.conf
>     (T35). Trois variables : IDLE_GRACE_MINUTES, BUILD_TIMEOUT_S (2700 s),
>     ORS_JAVA_XMX (-Xmx4g).
>   - ORS porté à -Xmx4g (T39), profils réduits à driving-car + cycling-road
>     (T36, cycling-regular retiré : inutile, coûteux).
>   - ors@.service : EnvironmentFile, SuccessExitStatus=143 (T41),
>     StartLimitBurst=5 / StartLimitIntervalSec=300 (T42), logs/ dans
>     ReadWritePaths (T38).
>   - hermes-idle-check.sh : logger la cause du skip (T33), logger la décision
>     de veille + exit 0 explicite (T43).
>   - hermes-api : _wait_ready robuste (3 confirmations @3 s + abandon si
>     is-failed, T37), validation PBF en amont dans create_dataset (T44).
>   - Décisions T23–T49.
>
> Changements v1.5 (par rapport à v1.4) :
>   - Phase 4 réalisée et validée : veille automatique, réveil WoL, reprise.
>   - Correction des noms d'interfaces réseau : enp1s0f0, wlp2s0b1.
>   - Timer hermes-idle.timer, script hermes-idle-check.sh,
>     /etc/hermes/idle.conf (renommé hermes.conf en v1.6).
>   - Middleware FastAPI /ping et build.lock.
>   - Décisions T23–T28.
>
> Changements v1.4 (par rapport à v1.3) :
>   - Phase 3 réalisée et validée : ZeroTier 1.16.2.
>   - Bascule du bind hermes-api sur 10.15.58.131:9000 (T21).
>   - D6 différée (T22).
>
> Changements v1.3 (par rapport à v1.2) :
>   - Phase 2 déployée et validée (FastAPI, cycle POST /datasets, T14–T20).
>   - Dataset paca renommé provence-alpes-cote-dazur.
>
> Changements v1.2 (par rapport à v1.1) :
>   - Phase 1 réalisée (ORS v9.9.0, Java 17, PACA construit).
>   - Port ORS 8002, contrat M1 ↔ ORS, T1–T8.

---

## 1. Réseau local

- enp1s0f0 (Ethernet, WoL) : 192.168.1.210/24, sans route par défaut
- wlp2s0b1 (Wi-Fi, principal): 192.168.1.211/24, route par défaut (metric 100)
- ZeroTier (zt*)              : 10.15.58.131/24 (voir section 2)
- Passerelle                  : 192.168.1.254
- DNS                         : 192.168.1.254 (primaire), 1.1.1.1 (secours)
- Wi-Fi                       : firmware-b43-installer

---

## 2. ZeroTier

- Statut            : opérationnel (phase 3, validé phase 5)
- Version           : zerotier-one 1.16.2
- Adresse hermes    : c3576faa43
- Network ID        : 08752e18b13fb847
- IP ZeroTier hermes   : 10.15.58.131
- IP ZeroTier Mac M1   : 10.15.58.56
- IP ZeroTier PC Win   : 10.15.58.162
- Nom DNS           : non configuré (D6 différée — fallback IP retenu, T22)
- Fallback          : IP ZeroTier directe
- Test 4G           : validé via hotspot iPhone (« Maximize Compatibility »)
- Appareils autorisés : hermes, Mac M1, PC Windows

Procédure d'invitation :
1. Communiquer le Network ID à l'invité
2. L'invité ajoute le réseau dans son client ZeroTier
3. Autoriser son nœud dans ZeroTier Central
4. Révocation : désautoriser le nœud dans le panneau

URLs d'accès (IP ZeroTier directe) :
- ORS         : http://10.15.58.131:8002/ors/v2/...
- Contrôleur  : http://10.15.58.131:9000/api/v1/...
- UI admin    : http://10.15.58.131:9000/admin/ (T55, v1.8)

---

## 3. Services

### ORS (OpenRouteService)
- Version           : 9.9.0 (release 2026-04-29)
- Binaire           : /srv/hermes/ors.jar (87 Mo, ors:ors, 750)
- Java              : openjdk 17.0.20.1 (/usr/bin/java)
- Heap              : **-Xmx4g** (variable ORS_JAVA_XMX, T39)
- Profils actifs    : **driving-car, cycling-road** (T36)
                      (cycling-regular retiré : inutile, coûteux)
- Service systemd   : template durci ors@.service
- Instance active   : ors@provence-alpes-cote-dazur.service (typiquement)
- Port              : 8002 (surchargé ; défaut ORS v9 = 8082)
- Contexte          : /ors
- URL locale        : http://127.0.0.1:8002/ors/v2/...
- URL ZeroTier      : http://10.15.58.131:8002/ors/v2/...
- Durcissement      : Overall exposure 3.7 (systemd-analyze security)
- Bind variables    : EnvironmentFile=/etc/hermes/hermes.conf
- Redémarrage auto  : Restart=on-failure, RestartSec=10,
                      StartLimitBurst=5 / StartLimitIntervalSec=300 (T42)
- Codes d'erreur    : 2004 (>100 km), 2010 (hors réseau routable),
                      2099 (pas de connexion)

### Contrôleur API
- Techno            : Python 3 + FastAPI + uvicorn (D5 résolue)
- Code + venv       : /opt/hermes-api/ (root:root, 755)
- Service systemd   : hermes-api.service (actif, enabled)
- Port              : 9000
- Préfixe API       : /api/v1
- Préfixe UI admin  : /admin (T55, v1.8)
- Bind              : 10.15.58.131:9000 (override systemd, T21)
- URL locale        : http://127.0.0.1:9000/api/v1/... (dev uniquement)
- URL ZeroTier      : http://10.15.58.131:9000/api/v1/...
- Doc auto          : /docs (OpenAPI généré par FastAPI)
- Groupe système    : hermes-api + hermes-datasets + systemd-journal
- Prérequis         : osmium-tool 1.16.0, acl, python3-venv, psutil 7.2.2,
                      **Jinja2 3.1.6 + MarkupSafe 3.0.4** (v1.8, UI admin)
- Durcissement      : ProtectSystem=strict + ReadWritePaths
- Override bind     : /etc/systemd/system/hermes-api.service.d/override.conf
- Drop-in rwpaths   : /etc/systemd/system/hermes-api.service.d/rwpaths.conf
                      (D.2, /srv/hermes/polygons en ReadWritePaths)
- Drop-in rwpaths-pbf : /etc/systemd/system/hermes-api.service.d/rwpaths-pbf.conf
                        (D.5, /srv/hermes/pbf en ReadWritePaths)

### Configuration unifiée (T35, T53, T55, T56)
- Fichier           : /etc/hermes/hermes.conf
- Permissions       : **root:hermes-api, mode 640** (T57-A, v1.8)
                      → root (owner) et hermes-api (group) peuvent lire
                      → ors ne peut pas lire directement ; systemd lit le
                        fichier en root via EnvironmentFile= avant de
                        démarrer le process ors
                      → jmbaubet ne peut pas lire (protection token admin)
- Variables         :
    IDLE_GRACE_MINUTES    = 15
    BUILD_TIMEOUT_S       = 2700   (45 min)
    ORS_JAVA_XMX          = -Xmx4g
    MAX_DATASET_REGIONS   = 4       (T53)
    MAX_DATASET_AREA_KM2  = 50000   (T53)
    MAX_DATASET_ZONES     = 100     (T53)
    GEOFABRIK_BASE_URL    = https://download.geofabrik.de       (T56)
    GEOFABRIK_CATALOG_URL = https://download.geofabrik.de/index-v1.json (T56)
    ADMIN_TOKEN           = <64 chars hex, openssl rand -hex 32> (T55)
- Consommateurs     :
    - hermes-idle-check.sh (source)
    - /opt/hermes-api/app/config.py (parseur)
    - ors@.service (EnvironmentFile)
- Éditer NE PAS : idle.conf (supprimé, backup
  /etc/hermes/idle.conf.bak-2026-11-05-1517)
- Après édition   : sudo systemctl restart hermes-api.service
                    (les variables T53/T55/T56 concernent hermes-api
                     uniquement)
                    sudo systemctl daemon-reload (si EnvironmentFile
                     change pour ors@)

### Groupes système
- hermes-datasets  : ors + hermes-api ; propriétaire de
                     /srv/hermes/{datasets,logs,pbf,polygons} (setgid 2770/2750)
- systemd-journal  : hermes-api (lecture journalctl sans sudo)

---

## 4. Datasets, régions et polygones

### 4.1 provence-alpes-cote-dazur (régional permanent, mono-région)
- ID technique     : provence-alpes-cote-dazur
- Nom affichage    : Provence-Alpes-Côte d'Azur
- Dossier          : /srv/hermes/datasets/provence-alpes-cote-dazur/
- PBF source       : .../pbf/provence-alpes-cote-dazur.osm.pbf (~374 Mo)
- Graphes          : graphs/ (~900 Mo)
- Cache élévation  : elevation_cache/ (~700 Mo, SRTM)
- Manifest         : manifest.json (size_bytes ~1,75 Go, rebuild D.6)
- Profils          : driving-car, cycling-road (2 profils, T36)
- Build initial    : 698 s le 2026-11-04
- Rebuild récent   : 525 s le 2026-11-07 (D.6, système chaud)
- État stale       : false (après rebuild)

### 4.2 Datasets de test (créés puis supprimés en D.6)
- test-monaco-ds          : mode regions, Monaco (3,4 Mo PBF) → ready
                            en ~15 s, 133 Mo, stale=false, puis supprimé
- test-zones-nice-monaco  : mode zones, Nice+Monaco (clipping osmium)
                            → ready en ~80 s, 143 Mo, stale=false, puis
                            supprimé

### 4.3 Conventions de nommage (T14)
- ID technique (dossier, unité systemd, clé regions.json) :
  ASCII, minuscules, tirets. Ex. provence-alpes-cote-dazur.
- Nom d'affichage (manifest.json, UI M1) : libellé complet.
- Le slug technique évite les échappements systemd et les problèmes
  d'apostrophe dans les chemins shell.
- **Régions admin** (v1.8) : id normalisé lowercase automatique
  ("Monaco" → "monaco", validate_region_id).

### 4.4 Permissions des datasets, polygones et pbf
- /srv/hermes/datasets/ : chgrp hermes-datasets, chmod 2770 (setgid),
                          ACL par défaut g:hermes-datasets:rwX
- /srv/hermes/pbf/      : chgrp hermes-datasets, chmod 2750,
                          **ACL g:hermes-datasets:rwX + défaut**
                          (v1.8, E12) — nécessaire pour POST/PUT /regions
- /srv/hermes/polygons/ : chgrp hermes-datasets, chmod 2770 (setgid),
                          ACL par défaut g:hermes-datasets:rwX
- /srv/hermes/          : ACL g:hermes-datasets:x (traversée seule, T15)
- Nouveaux datasets/polygones : héritent du groupe hermes-datasets (setgid)
- **regions.json** (v1.8, E8) : /srv/hermes/pbf/regions.json
  - owner : **hermes-api** (au lieu de root en v1.7)
  - group : hermes-datasets
  - mode  : **640**
  - Forcé dans `regions_admin._write_regions_json` via `os.chmod(tmp, 0o640)`

### 4.5 Cycle de préparation (v1.8)
1. Validation payload (regions XOR zones, T52) → 400 si invalide
   (messages neutres + support, Q2.1 ter)
2. Validation MAX_DATASET_ZONES (avant resolve_zones, fail fast)
3. Résolution :
   - regions : resolve_regions() (lit regions.json, vérifie les PBF)
   - zones   : resolve_zones()   (lit polygons/, retourne objets complets)
4. Validation MAX_DATASET_REGIONS (après résolution)
5. Validation MAX_DATASET_AREA_KM2 (mode zones, après calcul surface)
6. Validation présence PBF (T44) → 400 si manquant
7. Vérification build en cours → 409 si conflit
8. Création manifest + tâche de fond → 202 {id, status: preparing}
9. Build :
   a. stop_all_ors()   (Q5 : en premier, commun aux deux modes)
   b. Selon le mode :
      - regions : osmium merge des PBF (inchangé)
      - zones   : _build_pbf_zones (voir §4.8)
   c. ors-config.yml (2 profils, T36)
   d. création graphs/, elevation_cache/, logs/ (T38)
   e. `systemctl start ors@<id>`
   f. _wait_ready : 3 confirmations @3 s + abandon si is-failed (T37)
   g. status=ready (ou failed + last_log_tail)
10. Build lock posé dans /run/hermes-api/build.lock pendant toute
    la durée du build (T25)

- Timeout build           : 45 min (BUILD_TIMEOUT_S=2700, T35)
- Timeout osmium merge    : 10 min
- Timeout osmium extract  : 10 min par région (D.4)
- Health poll             : 3 s (T37)

### 4.6 regions.json (v1.8)
- Chemin : /srv/hermes/pbf/regions.json
- Permissions : hermes-api:hermes-datasets 640 (E8, v1.8)
- Contenu v1.8 : provence-alpes-cote-dazur, italy-nord-ovest, monaco
- Champs :
    * bbox : métadonnée (indexation, affichage, validation rapide)
    * pbf : nom fichier local
    * poly : nom fichier .poly (null si absent)
    * geofabrik_id : id Geofabrik complet (T56, migré v1.8)
    * updated_at : timestamp ISO UTC dernière mise à jour locale
- Rôle :
    * contours GeoJSON (GET /api/v1/regions, T48, E13)
    * base pour l'admin (POST/PUT/DELETE /regions, T55)
    * reconstruction des URLs de mise à jour (T56)
    * calcul stale (GET /datasets, T55)
    * calcul affected_datasets (PUT /regions, T55, E15)
- Note : les POST avec `regions: [...]` ne lisent PAS regions.json ;
         seuls les PBF sur disque sont vérifiés.
- Note : le champ bbox reste une métadonnée ; il n'est plus un mode
         d'entrée de POST /datasets (T52).

### 4.7 Polygones custom (T51, T54) — ✅ Réalisé (D.2, 6 nov 2026)
- Dossier : /srv/hermes/polygons/
- Structure : un fichier .geojson par polygone + index.json
    /srv/hermes/polygons/
    ├── ma-zone-nice.geojson
    ├── ma-zone-marseille.geojson
    └── index.json
- Permissions : root:hermes-datasets, 640 fichiers, 2770 dossier (setgid + ACL)
- Schéma (.geojson) :
    {
      "id": "ma-zone-nice",
      "name": "Zone Nice - Col de Turini",
      "description": "...",              (optionnel, null si absent)
      "color": "#3b82f6",                (optionnel, null si absent)
      "geometry": { "type": "Polygon", "coordinates": [[...]] },
      "bbox": [min_lon, min_lat, max_lon, max_lat],
      "created_at": "2026-11-06T10:30:00Z",
      "updated_at": "2026-11-06T10:30:00Z",
      "revision": 1
    }
- Validation géométrique (T54) :
    * type     : Polygon uniquement (pas de MultiPolygon, pas de trous)
    * fermeture: auto-fermeture si 1er ≠ dernier point
    * sommets  : max 1000 (après auto-fermeture)
    * précision: arrondi serveur à 5 décimales (~1 m)
    * coordonnées : WGS84 (lon/lat), bornes ±180 / ±90
    * name     : non vide, ≤ 200 chars
    * description : ≤ 2000 chars (optionnel)
    * color    : ^#[0-9a-fA-F]{6}$ si fourni (optionnel)
- Génération de l'id : fourni par M1 (slug [a-zA-Z0-9_-], 1-64 chars),
                       unicité via O_CREAT|O_EXCL (409 si collision),
                       "index" est réservé (400).
- Source de vérité : disque (.geojson). index.json = cache best-effort,
                      reconstructible par rebuild_index().
- Pas d'historique  : seule `revision` est incrémentée à chaque PUT.
- Pas de filtres GET /polygons.
- Namespace séparé de regions.json (T51).

### 4.8 Mode zones avec clipping (T50) — ✅ Réalisé (D.4, 7 nov 2026)
- Le mode `zones` de POST /datasets construit un dataset par clipping
  osmium, contrairement au mode `regions` (merge).
- Pipeline (datasets.py:_build_pbf_zones) :
    1. Recalcul régions intersectées (bbox_union + regions_intersecting_bbox)
    2. Nettoyage défensif extracts/ (Niveau 2, anti-crash)
    3. Génération poly-<zone_id>.geojson purs (format Feature GeoJSON)
    4. Pour chaque région :
         osmium extract --strategy=complete_ways \
                        --polygon <poly1> [--polygon <poly2>...] \
                        <PBF_REGION> -o extract-<region>.osm.pbf
    5. osmium merge extract-*.osm.pbf -o merged.osm.pbf
    6. Nettoyage extracts/ en finally (Niveau 1)
- Niveau 3 (anti-crash) : hook @app.on_event("startup") appelle
  datasets.cleanup_orphan_extracts() au démarrage.
- Stratégie complete_ways : routes à cheval incluses en entier
  (routage ORS fiable jusqu'aux bords).
- Gain taille mesuré (D.6) : Nice+Monaco 986 Mo sources → 12 Mo merged
  (98 % de réduction).
- Temps de build (D.6) : ~80 s (Nice+Monaco) contre ~9 min PACA (regions).
- Bbox grossier (T57-D) : une zone peut intersecter plusieurs régions en
  bbox pure même si elle n'y touche pas géométriquement. Extraction
  conservatrice (coût négligeable, sécurité).
- Pas de mixte regions + zones (T52).
- Dataset zones → stale=false toujours (v1.8, Q5.2), car le manifest ne
  stocke pas les régions sous-jacentes.

### 4.9 Drop-in rwpaths-pbf.conf + ACL /srv/hermes/pbf (E11, E12, v1.8)
- Drop-in : /etc/systemd/system/hermes-api.service.d/rwpaths-pbf.conf
    [Service]
    ReadWritePaths=/srv/hermes/pbf
- ACL : setfacl -m  g:hermes-datasets:rwX /srv/hermes/pbf
        setfacl -d -m g:hermes-datasets:rwX /srv/hermes/pbf
- Nécessaire pour POST/PUT /regions (écriture PBF/poly)

---

## 5. Commandes utiles

### Démarrer / arrêter ORS

```
sudo systemctl start ors@<id>.service
sudo systemctl stop  ors@<id>.service
sudo systemctl restart ors@<id>.service
systemctl status ors@<id>.service --no-pager
# exemple : ors@provence-alpes-cote-dazur.service
```

### Health check

```
curl -s http://127.0.0.1:8002/ors/v2/health      # local
curl -s http://10.15.58.131:8002/ors/v2/health   # ZeroTier
# attendu : {"status":"ready"}
```

### Logs

```
sudo journalctl -u ors@<id>.service -f
sudo journalctl -u ors@<id>.service -n 50 --no-pager
sudo journalctl -u ors@<id>.service -p err
# En tant que hermes-api (sans sudo) :
sudo -u hermes-api journalctl -u ors@<id>.service -n 20 --no-pager
```

### Journal idle (T33, T43)

```
sudo journalctl -t hermes-idle --since "1 hour ago" --no-pager
# Causes de skip : build-lock / ssh / connection
# Décisions de veille : "Inactivité dépassée (Ns). Mise en veille."
```

### Vérifier l'écoute

```
sudo ss -tlnp | grep 8002
sudo ss -tlnp | grep 9000
# attendu : 10.15.58.131:8002 et 10.15.58.131:9000
```

### Routage de test (cycling-road, avec altimétrie)

```
curl -s http://10.15.58.131:8002/ors/v2/directions/cycling-road/geojson \
  -H 'Content-Type: application/json' \
  -d '{"coordinates":[[5.42,43.61],[5.20,43.95]],"elevation":true}' \
  | head -c 800
# ATTENTION : routes > 100 km rejetées (code 2004).
# Limite ORS par défaut (T47 : M1 découpe en ≤ 50 km).
```

### Mémoire

```
free -h
swapon --show
ps -o pid,rss,etime,cmd -p $(pgrep -f ors.jar | head -1)
```

### Configuration unifiée

```
sudo cat /etc/hermes/hermes.conf
# Pour modifier (ex: baisser Xmx) :
sudo nano /etc/hermes/hermes.conf
sudo systemctl daemon-reload   # nécessaire pour systemd (EnvironmentFile)
sudo systemctl restart ors@<id>.service
# Pour hermes-api : restart hermes-api.service (suffit pour T53/T55/T56)
```

### Groupes et permissions

```
id hermes-api            # hermes-datasets, systemd-journal
getfacl /srv/hermes
getfacl /srv/hermes/datasets
getfacl /srv/hermes/pbf  # v1.8 : doit avoir g:hermes-datasets:rwx
getfacl /srv/hermes/polygons
getfacl /srv/hermes/pbf/regions.json   # v1.8 : hermes-api:hermes-datasets 640
```

### Contrôleur — lecture (M1)

```
curl -s http://10.15.58.131:9000/api/v1/ping
curl -s http://10.15.58.131:9000/api/v1/datasets
curl -s http://10.15.58.131:9000/api/v1/datasets/<id>
curl -s http://10.15.58.131:9000/api/v1/instances
curl -s http://10.15.58.131:9000/api/v1/regions   # + geofabrik_id, updated_at (v1.8)
curl -s http://10.15.58.131:9000/api/v1/polygons
curl -s http://10.15.58.131:9000/api/v1/polygons/<id>
```

### Contrôleur — POST /datasets (v1.8, T52)

```
# Mode regions (merge des PBF)
curl -s -X POST http://10.15.58.131:9000/api/v1/datasets \
  -H "Content-Type: application/json" \
  -d '{"name":"mon-ds","regions":["provence-alpes-cote-dazur"]}'

# Mode zones (clipping osmium, T50)
curl -s -X POST http://10.15.58.131:9000/api/v1/datasets \
  -H "Content-Type: application/json" \
  -d '{"name":"mon-ds","zones":["ma-zone-nice","ma-zone-marseille"]}'

# Plus de mode bbox (T52).
```

### Contrôleur — CRUD /polygons (T54)

```
# Créer un polygone (id fourni par le client)
curl -s -X POST http://10.15.58.131:9000/api/v1/polygons \
  -H "Content-Type: application/json" \
  -d '{
    "id": "ma-zone-nice",
    "name": "Zone Nice",
    "geometry": {"type": "Polygon", "coordinates": [[[7.26,43.71],[7.28,43.71],[7.28,43.73],[7.26,43.73],[7.26,43.71]]]}
  }'

# Remplacer un polygone (PUT, remplacement complet)
curl -s -X PUT http://10.15.58.131:9000/api/v1/polygons/ma-zone-nice \
  -H "Content-Type: application/json" \
  -d '{"name":"Zone Nice v2","geometry":{...}}'

# Supprimer
curl -s -X DELETE http://10.15.58.131:9000/api/v1/polygons/ma-zone-nice
```

### Contrôleur — Admin régions (T55, v1.8)

```
# Header requis : X-Admin-Token (valeur dans hermes.conf)
# Le token est protégé : hermes.conf en 640 root:hermes-api (T57-A)

# Charger le token dans l'environnement (nécessite sudo pour lire hermes.conf)
TOKEN=$(sudo awk -F= '/^ADMIN_TOKEN=/{print $2}' /etc/hermes/hermes.conf)

# Lister les régions disponibles sur Geofabrik (catalogue)
curl -s -H "X-Admin-Token: $TOKEN" \
  http://10.15.58.131:9000/api/v1/geofabrik/regions

# Forcer le re-fetch (v1.8, E5)
curl -s -H "X-Admin-Token: $TOKEN" \
  "http://10.15.58.131:9000/api/v1/geofabrik/regions?refresh=true"

# Ajouter une région (téléchargement automatique)
curl -s -X POST -H "X-Admin-Token: $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"id":"monaco","geofabrik_id":"europe/monaco"}' \
  http://10.15.58.131:9000/api/v1/regions

# Mettre à jour une région existante (retourne affected_datasets)
curl -s -X PUT -H "X-Admin-Token: $TOKEN" \
  http://10.15.58.131:9000/api/v1/regions/provence-alpes-cote-dazur

# Supprimer une région
curl -s -X DELETE -H "X-Admin-Token: $TOKEN" \
  http://10.15.58.131:9000/api/v1/regions/monaco

# UI admin (navigateur)
# http://10.15.58.131:9000/admin/            (accueil)
# http://10.15.58.131:9000/admin/regions     (tableau régions)
# http://10.15.58.131:9000/admin/geofabrik   (catalogue arborescent)
```

### Contrôleur — DELETE /datasets

```
curl -s -X DELETE http://10.15.58.131:9000/api/v1/datasets/<id>
```

### Build lock

```
ls -l /run/hermes-api/build.lock 2>&1
# Présent = build en cours, veille bloquée.
```

### Veille manuelle

```
sudo /opt/hermes-api/scripts/hermes-idle-check.sh --dry-run
sudo /opt/hermes-api/scripts/hermes-idle-check.sh --dry-run --ignore-ssh --ignore-conn
# --ignore-ssh et --ignore-conn permettent de tester le signal
# build-lock seul, ou l'inactivité seule.
```

### Redémarrage après modification ors@.service

```
sudo systemctl daemon-reload
sudo systemctl restart ors@<id>.service
# PACA (2 profils) : ~70 s avant ready (T46)
```

### Override systemd (bind contrôleur)

```
sudo cat /etc/systemd/system/hermes-api.service.d/override.conf
# Rollback : rm de l'override, daemon-reload, restart
```

### Logrotate

```
sudo logrotate -d /etc/logrotate.d/hermes-api 2>&1 \
  | grep -Ei 'error|warn' || echo "aucune erreur"
```

### ZeroTier

```
zerotier-cli info
zerotier-cli listnetworks
sudo systemctl status zerotier-one
sudo zerotier-cli join <NETWORK_ID>
sudo zerotier-cli leave <NETWORK_ID>
```

### Wake-on-LAN (depuis M1, Python)

```
python3 -c "
import socket
mac = bytes.fromhex('685b35a85c65')
pkt = b'\xff'*6 + mac*16
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
for _ in range(3):
    s.sendto(pkt, ('87.91.31.205', 9))
s.close()
print('WoL envoyé x3')
"
# Ou via l'app Wake Me Up (Box Bouygues).
```

---

## 6. Contrat M1 ↔ ORS (routage planifié)

Le document détaillé est `~/notes/hermes-api-contract.md` (créé en phase 4,
T27, mis à jour v1.8). Résumé ci-dessous.

### API Contrôleur (port 9000)

Base : http://10.15.58.131:9000/api/v1

- GET    /ping                    → {"status":"ok"}
- GET    /datasets                (+ stale, T55)
- GET    /datasets/{id}           (+ stale, T55)
- POST   /datasets                → 202 {id, status:"preparing"}
                                    (regions XOR zones, T52)
- DELETE /datasets/{id}           → 204
- GET    /regions                 → 200 [{id, bbox, has_poly, geojson,
                                            geofabrik_id, updated_at}] (T48, E13)
- POST   /regions                 → admin (auth X-Admin-Token, T55)
- PUT    /regions/{id}            → admin (auth X-Admin-Token, T55, E15)
- DELETE /regions/{id}            → admin (auth X-Admin-Token, T55)
- GET    /geofabrik/regions       → admin (auth X-Admin-Token, T55, T56,
                                    E1-E7, enveloppe {fetched_at, regions})
- GET    /polygons                → 200 [{id, name, geometry, bbox, ...}] (T54)
- GET    /polygons/{id}           → 200 {objet complet} (T54)
- POST   /polygons                → 201 {objet complet} (T54)
- PUT    /polygons/{id}           → 200 {objet complet} (T54)
- DELETE /polygons/{id}           → 204 (T54)
- GET    /instances
- POST   /instances/{id}/start    → 200 {id, status:"starting"}
- POST   /instances/{id}/stop     → 200 {id, status:"stopped"}

### UI admin (port 9000, T55, E17-E18)

- GET    /admin/                  → page d'accueil admin
- GET    /admin/regions           → liste des régions (tableau)
- GET    /admin/geofabrik         → catalogue Geofabrik (arbre + carte)
- GET    /admin/static/*          → assets statiques
- Auth par token (X-Admin-Token), token stocké côté client dans
  localStorage.hermes_admin_token

### ORS (port 8002)

```
POST http://10.15.58.131:8002/ors/v2/directions/{profile}/geojson
Content-Type: application/json

{
  "coordinates": [[lon1,lat1],[lon2,lat2],...],
  "elevation": true,
  "instructions": true,
  "geometry_simplify": false
}
```

- Profils : driving-car, cycling-road (T36)
- Limite  : routes > 100 km rejetées (code 2004, T47)
- Code 2010 : waypoint hors réseau routable (rayon 400 m)
- Réponse exploitée : features[0].geometry.coordinates (lon,lat,ele),
  properties.ascent / descent / summary.distance / summary.duration

### WoL (réveil)

- UDP port 9 vers 87.91.31.205 (Box Bouygues)
- MAC 68:5b:35:a8:5c:65 (enp1s0f0)

### Cycle de vie typique (v1.8)

1. GET  /api/v1/ping (toutes les 30 s, keep-alive)
2. [optionnel] GET /api/v1/regions + GET /api/v1/polygons
   → affichage carte
3. [optionnel] POST /api/v1/polygons {id, name, geometry}
   → création d'une zone custom
4. POST /api/v1/datasets {name, regions} OU {name, zones}
   → 202 preparing (XOR, plus de bbox)
5. GET  /api/v1/datasets/{id} (polling) → status=ready
6. POST /api/v1/instances/{id}/start     → 200 starting
7. Attente santé ORS ~15-70 s selon dataset
8. [pour chaque segment ≤ 50 km, T47]
   POST /ors/v2/directions/{profile}/geojson
9. POST /api/v1/instances/{id}/stop      → 200 stopped
10. (optionnel) inactivité → veille auto après 15 min
11. (réveil) WoL UDP/9 vers box FAI

### Construction GPX côté M1

ORS produit du `<rte>`/`<rtept>`. M1 construit `<trk>`/`<trkpt>` :
- `<time>` uniquement dans `<metadata>` (T5)
- `<wpt>` nommés injectés par M1
- `<trkpt>` générés depuis geometry.coordinates (lon, lat, ele)

---

## 7. Mesures réelles

### Phase 1 (build initial paca, 4 nov. 2026)

| Mesure                        | Valeur                |
|-------------------------------|-----------------------|
| Build complet PACA            | 698 s (~11 min 38 s)  |
| graphs/                       | 922 Mo                |
| elevation_cache/ (SRTM)       | 704 Mo                |
| Tas Java après GC             | 1,83 Go (Xmx3g)       |
| Profils                       | car 234 Mo, cyc-reg 324 Mo, cyc-road 322 Mo = 880 Mo |

### Phase 2 (build test-paca durci, 5 nov. 2026)

| Mesure                        | Valeur                     |
|-------------------------------|----------------------------|
| Build complet test-paca       | 707,885 s (~11 min 47 s)   |
| Overhead vs phase 1           | +10 s (durcissement)       |
| size_bytes (manifest)         | 2 098 105 931 (~1,95 Go)   |
| Tas Java après GC             | 1,83 Go                    |
| Routage test (cycling-road)   | ascent 2033,0 / descent 1863,0 / 57,2 km |

### Phase 3 (ZeroTier, 5 nov. 2026)

- ZeroTier 1.16.2, Network ID 08752e18b13fb847, 3 nœuds autorisés
- Ping 4G validé, ORS + contrôleur joignables en ZeroTier

### Phase 4 (veille + WoL, 5 nov. 2026)

| Mesure                        | Valeur                |
|-------------------------------|-----------------------|
| Timer idle                    | 5 min                 |
| Grâce                         | 15 min                |
| Reprise post-WoL              | ~50 s                 |
| ORS après réveil              | ready en 10–30 s      |

### Phase 5 (tests de charge et validation, 5 nov. 2026)

#### 5.1 Baseline (ORS arrêté)

| Métrique | Valeur |
|---|---|
| RAM used | 632 Mo |
| RAM available | 7597 Mo |
| Swap | 0 |

#### 5.2 ORS PACA + charge 3×30

| Métrique | Valeur |
|---|---|
| RAM used (PACA chargé) | 2047 Mo |
| Java RSS | 1436–1601 Mo |
| Charge 3×30 | 90/90 HTTP 200 |
| p50 / p95 / p99 | 31 / **50** / 113 ms |
| Throughput | 90 req/s |
| Swap après charge | 4 Ko |
| MemAvailable | 5704 Mo |

#### 5.3 Multi-régions PACA + Italie Nord-Ouest (V2)

| Métrique | Valeur |
|---|---|
| Dataset | test-paca-italy-nord-ovest |
| Build (Xmx4g, 2 profils) | **~26 min** (1560 s) |
| Taille finale | 3,76 Go |
| Java RSS pendant build | 5,3 Go max |
| Java RSS post-build | 4,65 Go stable |
| Swap post-build | 15,3 Mo |
| Profils chargés | driving-car 707 Mo + cycling-road 874 Mo = 1,54 Go heap |
| Preuve build.lock | 4 ticks `cause: build-lock` journalisés |
| Routage transfrontalier | Menton→Ventimiglia (2 profils), Sospel→Pigna (90 km) OK |
| Route > 100 km | 400 code 2004 (limite ORS) |

#### 5.4 Cycle M1 + veille + WoL

| Étape | Résultat |
|---|---|
| POST /datasets test-cycle-m1 | 202, build ~26 min |
| Route cycling-road Nice→Menton | 31,2 km / 82 min |
| Veille auto | ~17 min après stop (S3) |
| WoL manuel | réveil en ~1min52s |
| Post-réveil | API OK, instances [], ORS non redémarré |

#### 5.5 Tests dégradés (T31)

| Test | Résultat |
|---|---|
| 5.5.1 Région inconnue | `failed` propre + lock nettoyé (corrigé T44) |
| 5.5.2 Double build | 409 « build déjà en cours » |
| 5.5.3 PBF tronqué | `failed` + osmium error, lock nettoyé |
| 5.5.4 Restart ORS | ready ~70 s, routage OK |

### Étape D (implémentation T50-T56, 6-7 nov. 2026)

#### D.6 tests bout-en-bout (7 nov. 2026)

| Test | Résultat |
|---|---|
| Build test-monaco-ds (mode regions, Monaco 3,4 Mo PBF) | ~15 s, 133 Mo, ready |
| Routage Monaco Monte-Carlo → Fontvieille (driving-car) | 2,4 km / 310 s / 83 points / ascent 86 |
| Build test-zones-nice-monaco (mode zones, Nice+Monaco) | ~80 s, 143 Mo, ready |
| Régions intersectées (bbox grossier) | 3 : PACA, Monaco, Italie NW (extraction Italie NW vide, ignorée par merge) |
| Clipping multi-régions | extract PACA 11,6 s, Monaco 1,7 s, Italie NW 16 s (vide) |
| Gain taille zones vs sources | 986 Mo → 12 Mo (98 % de réduction) |
| Routage Nice → Monaco (driving-car) | 21,2 km / 1748 s / ascent 1293 |
| Routage Nice → Monaco (cycling-road) | 20,7 km / 3340 s / ascent 1733 |
| DELETE /regions/monaco + propagation stale | test-monaco-ds stale=true (région absente), test-zones reste false (mode zones) |
| Routage Nice → Monaco après DELETE | 21,2 km (dataset reste fonctionnel, contrat §1.6) |
| Rebuild dataset PACA (DELETE + POST) | 525 s (vs ~12 min historique, système chaud) |
| size_bytes PACA rebuild | 1,75 Go (vs 1,71 Go historique — données Geofabrik ont évolué) |
| stale PACA après rebuild | false ✅ |
| Routage Marseille → Aix (driving-car) | 33 km / 36 min |
| Routage Aix → Le Tholonet (cycling-road) | 7,4 km / 35 min / ascent 416 |
| Code ORS 2010 (hors réseau routable) | Erreur gérée, pas de crash (Sainte-Victoire) |

---

## 8. Décisions techniques prises

T1–T22 : identiques v1.4 (voir historique).

- T23 : méthode de détection d'inactivité (multi-signaux) (v1.5)
- T24 : période de grâce paramétrable, 15 min (v1.5)
- T25 : build lock via RuntimeDirectory (v1.5)
- T26 : ping applicatif trivial (v1.5)
- T27 : document d'interface client (v1.5)
- T28 : gestion du réveil et de la reprise (v1.5)
- T29 : test 5.3 = PACA + Italie Nord-Ouest (v1.6)
- T30 : seuils Phase 5 (swap ≤ 200 Mo, MemAvailable ≥ 1 Go,
        p95 ≤ 3 s, WoL ≤ 60 s) (v1.6)
- T31 : tests dégradés minimaux (v1.6)
- T32 : charge ORS 3×30 (amendée) (v1.6)
- T33 : logger la cause du skip idle (v1.6)
- T34 : champ poly optionnel dans regions.json. ✅ Réalisée via T48 (v1.6)
- T35 : /etc/hermes/hermes.conf unifié (v1.6)
- T36 : profils ORS = driving-car + cycling-road (v1.6)
- T37 : _wait_ready : 3 confirmations @3 s + abandon is-failed (v1.6)
- T38 : logs/ dans dataset root + ReadWritePaths (v1.6)
- T39 : ORS_JAVA_XMX = -Xmx4g (v1.6)
- T40 : ❌ Fermée (sans objet) — voir T47. (v1.6)
- T41 : SuccessExitStatus=143 dans ors@.service (v1.6)
- T42 : StartLimitBurst=5 / StartLimitIntervalSec=300 (v1.6)
- T43 : logger + exit 0 explicite dans hermes-idle-check.sh (v1.6)
- T44 : validation PBF en amont dans create_dataset (v1.6)
- T45 : correction script client test_cycle_m1.py. ✅ Réalisée le 5 nov. 2026 (v1.6)
- T46 : documenter reprise ORS ~70 s pour app M1. ✅ Fait (§9) (v1.6)
- T47 : découpage côté M1 en segments ≤ 50 km, ORS maximum_distance
        conservé à 100 km (garde-fou). Ferme T40. (v1.6)
- T48 : endpoint GET /api/v1/regions (GeoJSON Polygon par région). (v1.6)
- T49 : ✅ Fermée le 5 nov. 2026 — .poly PACA trouvé sur Geofabrik
        (URL avec "d-"). Les deux régions ont un contour réel. (v1.6)
- T50 : Clipping osmium pour les datasets custom (zones).
        Mode regions : osmium merge (inchangé).
        Mode zones  : osmium extract --strategy=complete_ways sur
                      chaque région intersectée, puis merge.
        Suppression du mode bbox (voir T52). (v1.7, ✅ Réalisée D.4)
- T51 : Stockage des polygones custom : un fichier .geojson par
        polygone + index.json dans /srv/hermes/polygons/.
        Namespace séparé de regions.json. Auto-réparation de l'index
        par scan du dossier. (v1.7, ✅ Réalisée D.2)
- T52 : Suppression du mode bbox du POST /datasets.
        Payload accepte regions XOR zones (mutuellement exclusifs).
        Le champ bbox reste une métadonnée dans regions.json.
        Pas de mixte regions + zones. (v1.7, ✅ Réalisée D.3)
- T53 : Limites de construction de datasets paramétrables dans
        hermes.conf :
        MAX_DATASET_REGIONS=4, MAX_DATASET_AREA_KM2=50000,
        MAX_DATASET_ZONES=100.
        Configurables pour suivre l'évolution matérielle du serveur.
        (v1.7, ✅ Réalisée D.1, D.3)
- T54 : CRUD des polygones custom : POST, GET, GET/{id}, PUT, DELETE.
        Pas de PATCH, pas d'historique, pas de filtres GET.
        Validation Polygon uniquement, auto-fermeture, 1000 sommets max,
        arrondi 5 décimales. id fourni par M1 (O_CREAT|O_EXCL), 409 si
        collision. bbox calculée serveur, renvoyée dans GET /polygons.
        (v1.7, ✅ Réalisée D.2)
- T55 : Application admin dédiée aux régions :
        UI web servie par hermes-api sur /admin (Jinja2 + SPA JS),
        auth par token (X-Admin-Token), catalogue Geofabrik consultable,
        ajout/mise à jour/suppression de régions. Mise à jour d'une région
        ne reconstruit pas les datasets existants (signalement via
        affected_datasets et stale). Architecture REST, Jinja2.
        (v1.7, ✅ Réalisée D.5)
- T56 : URLs Geofabrik paramétrables dans hermes.conf :
        GEOFABRIK_BASE_URL=https://download.geofabrik.de
        GEOFABRIK_CATALOG_URL=https://download.geofabrik.de/index-v1.json
        Champ geofabrik_id dans regions.json (ex: europe/france/
        provence-alpes-cote-d-azur) pour reconstruire les URLs de
        mise à jour. Fallback OSM France reporté (T57 non validée).
        (v1.7, ✅ Réalisée D.1, D.5)

### Nouvelles décisions v1.8

- T57-A. hermes.conf en 640 root:hermes-api. ✅ Résolu (D.7.0, 7 nov 2026).
        Le token admin n'est plus lisible par l'utilisateur jmbaubet.
        Vérifié : systemd lit le fichier en root via EnvironmentFile=,
        le process ors reçoit bien -Xmx4g via /proc/PID/environ.
- T57-B. Défaut en dur BUILD_TIMEOUT_S = 1800 dans config.py
        (incohérent avec hermes.conf 2700). Candidat v1.9.
- T57-C. index.json reste {} après suppression dernier polygone
        (design). Candidat v1.9 (cosmétique).
- T57-D. regions_intersecting_bbox = bbox pure (pas géométrique).
        Extraction conservatrice (coût négligeable, sécurité).
        Candidat v1.9 (performance).
- T57-E. MAX_DATASET_REGIONS × OSMIUM_EXTRACT_TIMEOUT_S = 2400s.
        Sous BUILD_TIMEOUT_S (2700s) si MAX_DATASET_REGIONS ≤ 4.
        Candidat v1.9 (limites).
- T57-F. @app.on_event("startup") déprécié dans FastAPI récent.
        Migration vers lifespan. Candidat v1.9 (technique).
- T57-G. regions.json geofabrik_id manquant. ✅ Résolu (D.5, migration).
- T57-H. Précision timestamps (created_at µs vs updated_at s). Faible
        risque. Candidat v1.9 (robustesse).
- T57-I. Amélioration IHM admin (ergonomie, typographie). Candidat v1.9
        (UX).
- T57-J. Découpage 5h.5 (formulaires HTML classiques) devenu inutile
        (SPA + fetch). Documentation uniquement.

---

## 9. Points d'attention

- Noms d'interfaces : enp1s0f0 (Ethernet) et wlp2s0b1 (Wi-Fi).
  Mettre à jour partout où eth0/wlan0 étaient utilisés.
- REBUILD_GRAPHS n'existe pas en mode ors.jar. Reconstruction déclenchée
  par un graphs/ vide.
- Port ORS : server.port: 8002 dans ors-config.yml. Si le YAML est
  réécrit, ne pas oublier ce bloc (défaut ORS = 8082).
- Ordre de création des dossiers : graphs/, elevation_cache/,
  **logs/** AVANT systemctl start (sinon root:root via ReadWritePaths).
- Config unifiée (T35, T53, T55, T56) : /etc/hermes/hermes.conf.
  **Permissions 640 root:hermes-api (T57-A, v1.8)** — jmbaubet ne peut
  plus lire directement (protection token). Pour lire :
  `sudo cat /etc/hermes/hermes.conf`.
  Ne PAS éditer idle.conf (supprimé, backup .bak-2026-11-05-1517).
- Après édition de hermes.conf : `systemctl daemon-reload` + restart
  des unités concernées (ors@ si ORS_JAVA_XMX change, hermes-api si
  BUILD_TIMEOUT_S, MAX_DATASET_*, GEOFABRIK_*, ADMIN_TOKEN changent).
- ORS multi-régions : 2 profils max sur 943 Mo PBF avec Xmx4g.
  Swap commence à bouger (~15 Mo) — surveiller si on ajoute une région.
- Limite ORS 100 km : routes > 100 km rejetées par défaut (code 2004).
  Conservée telle quelle (T47). M1 découpe en ≤ 50 km.
- Code ORS 2010 : waypoint hors réseau routable (rayon 400 m).
  Comportement normal, pas un bug. M1 doit vérifier que les waypoints
  sont proches de routes.
- Restart ORS PACA (2 profils) : ~70 s avant ready. Prévoir côté app
  M1 (T46).
- Journal idle : `journalctl -t hermes-idle` pour cause skips et
  décisions de veille.
- Reprise post-WoL : ORS ne redémarre PAS automatiquement (S3 préserve).
  Si instance stoppée avant veille → reste stoppée. Au client de
  refaire POST /instances/{id}/start.
- API endpoints /ping, /datasets, /instances sous /api/v1 (T26).
- ACL g:hermes-datasets:x sur /srv/hermes : retirer avec
  `setfacl -x g:hermes-datasets /srv/hermes` si un futur service
  tiers voit son accès réduit.
- Hotspot iPhone et ZeroTier : activer « Maximize Compatibility ».
- Chemin systemctl : /usr/bin/systemctl partout (règle sudoers).
- Pas de sudo journalctl : lecture via groupe systemd-journal.
- Noms `.poly` ≠ clés de région : PACA utilise
  `provence-alpes-cote-d-azur.poly` (avec "d-") pour la clé
  `provence-alpes-cote-dazur` (sans "d-"). Le champ `poly` de
  regions.json est la source de vérité — ne jamais dériver le nom
  par convention `{region_key}.poly`.
- **v1.8 — mode bbox supprimé** (T52). Utiliser regions ou zones (XOR).
  Le champ bbox reste dans regions.json (métadonnée).
- **v1.8 — clipping osmium** (T50) : mode zones utilise
  --strategy=complete_ways. Routes à cheval incluses en entier.
  Dataset final plus petit qu'un dataset région (gain RAM/disque/temps,
  ~98 % mesuré en D.6).
- **v1.8 — bbox grossier** (T57-D) : regions_intersecting_bbox fait
  une intersection bbox pure. Une zone peut intersecter plusieurs
  régions même sans contact géométrique (extraction conservatrice).
  Ex : zone Nice-Monaco intersecte Italie NW en bbox (16 s d'extraction
  inutile, ignorée par merge).
- **v1.8 — limits T53** : MAX_DATASET_REGIONS, MAX_DATASET_AREA_KM2,
  MAX_DATASET_ZONES paramétrables. Modifier nécessite restart
  hermes-api.
- **v1.8 — UI admin** : SPA JS avec token en localStorage
  (hermes_admin_token). Header X-Admin-Token sur chaque fetch.
  Le token est accessible au JS de la page (risque XSS théorique
  accepté : réseau ZeroTier privé, poste admin personnel).
- **v1.8 — Lock asyncio** (C3) : add_region/update_region protégés
  par _OP_LOCK. Empêche les races sur double-clic UI.
- **v1.8 — normalisation lowercase** (C2) : validate_region_id
  retourne toujours l'id en lowercase. "Monaco" → "monaco".
- **v1.8 — state à 4 valeurs** (E3) : absent (rouge) / current (vert)
  / stale (vert-jaune) / old (orange). Priorité stale > old > current.
  Calculé par GET /geofabrik/regions.
- **v1.8 — HEAD lazy** (E7) : size et last_update obtenus par HEAD
  sur l'URL PBF Geofabrik, uniquement pour les already_added. Cache
  de 7 jours sur le catalogue (index-v1.json).
- **v1.8 — env-config** (T57-A) : hermes.conf en 640 root:hermes-api.
  jmbaubet ne peut plus lire directement, utiliser `sudo cat`.
  systemd lit le fichier en root via EnvironmentFile=.
- **v1.8 — propriétaire regions.json** : hermes-api:hermes-datasets 640
  (E8). Forcé dans _write_regions_json via os.chmod.
- **v1.8 — drop-ins systemd** : rwpaths.conf (/srv/hermes/polygons)
  et rwpaths-pbf.conf (/srv/hermes/pbf). systemd fusionne les
  ReadWritePaths de tous les drop-ins.

---

## 10. Veille et réveil (Phase 4 + Phase 5)

### Mécanisme

- Timer            : hermes-idle.timer (toutes les 5 min)
- Script           : /opt/hermes-api/scripts/hermes-idle-check.sh
- Config           : /etc/hermes/hermes.conf (T35)
- Grâce            : IDLE_GRACE_MINUTES=15

### Signaux d'activité (T23)

- Ping API (GET /api/v1/ping, 30 s côté client)
- Sessions SSH actives (who -s)
- Connexions établies sur 8002 / 9000
- Build lock (/run/hermes-api/build.lock)

### Journalisation (T33, T43)

- `logger -t hermes-idle "Activité détectée (cause: <X>)"`
  X ∈ {build-lock, ssh, connection}
- `logger -t hermes-idle "Inactivité dépassée (Ns). Mise en veille."`
- `exit 0` explicite en fin de script (évite failed cosmétique)
- Consultation : `journalctl -t hermes-idle --since "1 hour ago"`

### Réveil et Reprise

- WoL            : UDP/9 vers 87.91.31.205 (Box Bouygues)
- MAC cible      : 68:5b:35:a8:5c:65 (enp1s0f0)
- Drop-in reçue  : /etc/systemd/system/systemd-suspend.service.d/hermes-resume.conf
                   ExecStartPost=/bin/sh -c 'touch /run/hermes-api/last-activity'
- Temps de reprise : ~50 s (phase 4), ~1min52s mesuré en 5.4
- ORS après réveil : non redémarré (S3 préserve). Au client de relancer.

### Veille manuelle / dry-run

```
sudo /opt/hermes-api/scripts/hermes-idle-check.sh --dry-run
sudo /opt/hermes-api/scripts/hermes-idle-check.sh --dry-run --ignore-ssh --ignore-conn
# --ignore-ssh et --ignore-conn permettent de tester le signal
# build-lock seul, ou l'inactivité seule.
```

### Extinction réelle

```
sudo /usr/bin/systemctl poweroff
# Les wrappers shutdown/poweroff/halt sont redirigés vers suspend
# (phase 0.6).
```

---

## 11. Décisions ouvertes (post-Phase 5)

- D1 : ✅ Résolue (5 nov. 2026, phase 4).
- D2 : Élévation (SRTM vs Copernicus) — SRTM retenu pour l'instant.
- D3 : Pipeline GPX communes + tunnels — phase 6.
- D4 : Statut PostGIS — phase 6.
- D5 : ✅ Résolue (FastAPI).
- D6 : ⚠️ Différée (fallback IP, T22).
- D7 : Rétention .osm.pbf — après quelques mois d'usage.

### Fermées sans objet

- **T40** : ❌ Fermée le 5 nov. 2026 — voir **T47** (découpage M1).

### Réalisées post-Phase 5

- **T34** : champ `poly` dans regions.json — ✅ Réalisée via T48.
- **T45** : correction script client `test_cycle_m1.py` — ✅ Réalisée le
  5 nov. 2026 (bug `last_alive` + 3 pings KO).
- **T46** : documentation reprise ORS ~70 s — ✅ Faite (§9).

### Réalisées (étape D, 6-7 nov. 2026)

- **T50** : clipping osmium pour datasets `zones` — ✅ Réalisée (D.4).
- **T51** : stockage polygones custom — ✅ Réalisée (D.2).
- **T52** : suppression mode bbox — ✅ Réalisée (D.3).
- **T53** : limites paramétrables — ✅ Réalisée (D.1, D.3).
- **T54** : CRUD `/polygons` — ✅ Réalisée (D.2).
- **T55** : app admin UI web + token — ✅ Réalisée (D.5).
- **T56** : URLs Geofabrik paramétrables — ✅ Réalisée (D.1, D.5).

### Candidats T57+ (à arbitrer en v1.9)

- **T57-A** : hermes.conf en 640 root:hermes-api — ✅ **Résolu v1.8** (D.7.0).
- **T57-B** : Défaut en dur BUILD_TIMEOUT_S = 1800 (config.py) vs
  hermes.conf 2700. Cohérence.
- **T57-C** : index.json reste {} après suppression dernier polygone.
  Cosmétique.
- **T57-D** : regions_intersecting_bbox bbox pure (extraction
  conservatrice). Performance.
- **T57-E** : MAX_DATASET_REGIONS × OSMIUM_EXTRACT_TIMEOUT_S = 2400s
  sous BUILD_TIMEOUT_S 2700s. Limites.
- **T57-F** : @app.on_event("startup") déprécié, migrer vers lifespan.
  Technique.
- **T57-G** : regions.json geofabrik_id manquant — ✅ **Résolu** (D.5).
- **T57-H** : précision timestamps (µs vs s). Robustesse.
- **T57-I** : amélioration IHM admin (ergonomie, typographie). UX.
- **T57-J** : découpage 5h.5 devenu inutile (SPA). Documentation.

### Reportées

- **T57** : fallback OSM France — non validée, à évaluer plus tard
  (n'existe pas encore comme numéro formel).

---

*Notes v1.8 — 7 novembre 2026. Référence : ref_tech.md v1.8,
plan_action.md v1.8, hermes-api-contract.md v1.8.*