# hermes — notes d'accès et de configuration

> Version 1.6 — 5 novembre 2026
> Compte : jmbaubet (admin)
> Fichier : /home/jmbaubet/notes/hermes.md (chmod 600, dossier 700)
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
>     (T36, cycling-regular retiré).
>   - ors@.service : EnvironmentFile, SuccessExitStatus=143 (T41),
>     StartLimitBurst=5 / StartLimitIntervalSec=300 (T42), logs/ dans
>     ReadWritePaths (T38).
>   - hermes-idle-check.sh : logger la cause du skip (T33), logger la décision
>     de veille + exit 0 explicite (T43).
>   - hermes-api : _wait_ready robuste (3 confirmations @3 s + abandon si
>     is-failed, T37), validation PBF en amont dans create_dataset (T44).
>   - Décisions T23–T46 (24 nouvelles décisions).
>   - Sections 4 (datasets), 5 (commandes), 7 (mesures) et 10 (veille)
>     largement enrichies.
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

### Contrôleur API
- Techno            : Python 3 + FastAPI + uvicorn (D5 résolue)
- Code + venv       : /opt/hermes-api/ (root:root, 755)
- Service systemd   : hermes-api.service (actif, enabled)
- Port              : 9000
- Préfixe           : /api/v1
- Bind              : 10.15.58.131:9000 (override systemd, T21)
- URL locale        : http://127.0.0.1:9000/api/v1/... (dev uniquement)
- URL ZeroTier      : http://10.15.58.131:9000/api/v1/...
- Doc auto          : /docs (OpenAPI généré par FastAPI)
- Groupe système    : hermes-api + hermes-datasets + systemd-journal
- Prérequis         : osmium-tool, acl, python3-venv, psutil 7.2.2
- Durcissement      : ProtectSystem=strict + ReadWritePaths
- Override bind     : /etc/systemd/system/hermes-api.service.d/override.conf

### Configuration unifiée (T35)
- Fichier           : /etc/hermes/hermes.conf (root:root, 644)
- Variables         :
    IDLE_GRACE_MINUTES=15
    BUILD_TIMEOUT_S=2700
    ORS_JAVA_XMX=-Xmx4g
- Consommateurs     :
    - hermes-idle-check.sh (source)
    - /opt/hermes-api/app/config.py (parseur)
    - ors@.service (EnvironmentFile)
- Éditer NE PAS : idle.conf (supprimé, backup
  /etc/hermes/idle.conf.bak-2026-11-05-1517)

### Groupes système
- hermes-datasets  : ors + hermes-api ; propriétaire de
                     /srv/hermes/{datasets,logs,pbf} (setgid 2770/2750)
- systemd-journal  : hermes-api (lecture journalctl sans sudo)

---

## 4. Datasets

### 4.1 provence-alpes-cote-dazur (régional permanent, mono-région)
- ID technique     : provence-alpes-cote-dazur
- Nom affichage    : Provence-Alpes-Côte d'Azur
- Dossier          : /srv/hermes/datasets/provence-alpes-cote-dazur/
- PBF source       : .../pbf/provence-alpes-cote-dazur.osm.pbf (374 Mo)
- Graphes          : graphs/ (922 Mo)
- Cache élévation  : elevation_cache/ (704 Mo, SRTM)
- Manifest         : manifest.json (size_bytes ~1,63 Go)
- Profils          : driving-car, cycling-regular, cycling-road
                     (héritage phase 1 — ne sera pas régénéré ;
                      un rebuild T36 ne conserverait que 2 profils)
- Build initial    : 698 s le 2026-11-04
- Rechargement     : ~15 s (rename 5 nov.)

### 4.2 test-paca-italy-nord-ovest (multi-régions, phase 5)
- ID technique     : test-paca-italy-nord-ovest
- Régions          : provence-alpes-cote-dazur, italy-nord-ovest
- Dossier          : /srv/hermes/datasets/test-paca-italy-nord-ovest/
- PBF merge        : merged.osm.pbf (988 Mo)
- Graphes          : graphs/ (~?), elevation_cache/ (~?)
- Manifest         : manifest.json (size_bytes=3 764 408 969, ~3,76 Go)
- Profils          : driving-car, cycling-road (T36)
- Build             : ~26 min (1560 s) le 2026-11-05, sous Xmx4g
- Note              : ce dataset peut être supprimé (test), aucun
                      consommateur en prod

### 4.3 Conventions de nommage (T14)
- ID technique (dossier, unité systemd, clé regions.json) :
  ASCII, minuscules, tirets. Ex. provence-alpes-cote-dazur.
- Nom d'affichage (manifest.json, UI M1) : libellé complet.
- Le slug technique évite les échappements systemd et les problèmes
  d'apostrophe dans les chemins shell.

### 4.4 Permissions des datasets
- /srv/hermes/datasets/ : chgrp hermes-datasets, chmod 2770 (setgid),
                          ACL par défaut g:hermes-datasets:rwX
- /srv/hermes/pbf/      : chgrp hermes-datasets, chmod 2750
- /srv/hermes/          : ACL g:hermes-datasets:x (traversée seule, T15)
- Nouveaux datasets : héritent du groupe hermes-datasets (setgid)

### 4.5 Cycle de préparation (v1.6)
1. Validation payload (regions XOR bbox) → 400 si invalide
2. Résolution régions (regions direct ou bbox→regions.json)
3. **Validation présence PBF (T44)** → 400 si manquant (au lieu de
   202 + échec en arrière-plan)
4. Vérification build en cours → 409 si conflit
5. Création manifest + tâche de fond → 202 {id, status: preparing}
6. Build :
   a. stop_all_ors()
   b. osmium merge (timeout 10 min)
   c. ors-config.yml (2 profils, T36)
   d. création graphs/, elevation_cache/, **logs/** (T38)
   e. `systemctl start ors@<id>`
   f. _wait_ready : **3 confirmations @3 s + abandon si is-failed (T37)**
   g. status=ready (ou failed + last_log_tail)
7. Build lock posé dans /run/hermes-api/build.lock pendant toute
   la durée du build (T25)

- Timeout build  : 45 min (BUILD_TIMEOUT_S=2700, T35)
- Health poll    : 3 s (T37)
- Build PACA 1 profil mesuré   : ~12 min
- Build multi-régions 2 profils : ~26 min
- Timeout osmium merge : 10 min

### 4.6 regions.json
- Chemin : /srv/hermes/pbf/regions.json (root:hermes-datasets, 640)
- Contenu v1.6 : provence-alpes-cote-dazur, italy-nord-ovest
- Rôle : résolution bbox→régions (mode bbox de POST /datasets)
- Note : les POST avec `regions: [...]` ne lisent PAS regions.json ;
         seuls les PBF sur disque sont vérifiés.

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
# Pour hermes-api : restart hermes-api.service
```

### Groupes et permissions

```
id hermes-api            # hermes-datasets, systemd-journal
getfacl /srv/hermes
getfacl /srv/hermes/datasets
getfacl /srv/hermes/pbf
```

### Contrôleur

```
curl -s http://10.15.58.131:9000/api/v1/ping
curl -s http://10.15.58.131:9000/api/v1/datasets
curl -s http://10.15.58.131:9000/api/v1/datasets/<id>
curl -s http://10.15.58.131:9000/api/v1/instances
curl -s http://10.15.58.131:9000/api/v1/regions   # T48 : contours GeoJSON par region

# POST /datasets :
curl -s -X POST http://10.15.58.131:9000/api/v1/datasets \
  -H "Content-Type: application/json" \
  -d '{"name":"mon-ds","regions":["provence-alpes-cote-dazur"]}'

# DELETE /datasets/<id> :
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
# Aperçu (ne suspend pas)
sudo /opt/hermes-api/scripts/hermes-idle-check.sh --dry-run --ignore-ssh --ignore-conn
# Aperçu sans tenir compte des sessions SSH / connexions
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
T27). Résumé ci-dessous.

### API Contrôleur (port 9000)

Base : http://10.15.58.131:9000/api/v1

- GET  /ping                    → {"status":"ok"}
- GET  /datasets
- GET  /datasets/{id}
- POST /datasets                → 202 {id, status:"preparing"}
- DELETE /datasets/{id}         → 204
- GET  /regions                 → 200 [{id, bbox, has_poly, geojson}, ...] (T48)
- GET  /instances
- POST /instances/{id}/start    → 200 {id, status:"starting"}
- POST /instances/{id}/stop     → 200 {id, status:"stopped"}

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
- Réponse exploitée : features[0].geometry.coordinates (lon,lat,ele),
  properties.ascent / descent / summary.distance / summary.duration

### WoL (réveil)

- UDP port 9 vers 87.91.31.205 (Box Bouygues)
- MAC 68:5b:35:a8:5c:65 (enp1s0f0)

### Cycle de vie typique

1. GET  /api/v1/ping (toutes les 30 s, keep-alive)
2. POST /api/v1/datasets {name, regions}    → 202
3. GET  /api/v1/datasets/{id} (polling)     → status=ready
4. POST /api/v1/instances/{id}/start        → 200 starting
5. Attente santé ORS ~15-70 s selon dataset
6. POST /ors/v2/directions/{profile}
7. POST /api/v1/instances/{id}/stop         → 200 stopped
8. (optionnel) inactivité → veille auto après 15 min
9. (réveil) WoL UDP/9 vers box FAI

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
- T34 : champ poly optionnel dans regions.json (post-Phase 5) (v1.6)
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
- T45 : correction script client test_cycle_m1.py (post-Phase 5) (v1.6)
- T46 : documenter reprise ORS ~70 s pour app M1 (v1.6)
- T47 : découpage côté M1 en segments ≤ 50 km, ORS maximum_distance conservé à 100 km (garde-fou). Ferme T40. (v1.6)
- T48 : endpoint GET /api/v1/regions renvoyant les contours GeoJSON (poly.py, T34). Fallback bbox si pas de .poly. (v1.6)
- T49 : ✅ Fermée le 5 nov. 2026 — .poly PACA trouvé sur Geofabrik (URL avec "d-"). Les deux régions ont un contour réel. (v1.6)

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
- Config unifiée (T35) : /etc/hermes/hermes.conf. Ne PAS éditer
  idle.conf (supprimé, backup .bak-2026-11-05-1517).
- Après édition de hermes.conf : `systemctl daemon-reload` + restart
  des unités concernées (ors@, hermes-api).
- ORS multi-régions : 2 profils max sur 943 Mo PBF avec Xmx4g.
  Swap commence à bouger (~15 Mo) — surveiller si on ajoute une région.
- Limite ORS 100 km : routes > 100 km rejetées par défaut (code 2004).
  Conservée telle quelle (T47). M1 découpe en ≤ 50 km.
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

### Décisions post-Phase 5 à traiter

- **T34** : champ `poly` dans regions.json (contours réels Geofabrik) — ✅ Réalisée via T48.
- **T45** : correction script client `test_cycle_m1.py` (bug last_alive) — ✅ Réalisée le 5 nov. 2026.
- **T46** : documentation reprise ORS ~70 s (déjà notée §9).