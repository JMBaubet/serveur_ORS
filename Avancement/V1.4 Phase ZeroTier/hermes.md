# hermes — notes d'accès et de configuration

> Version 1.4 — 5 novembre 2026
> Compte : jmbaubet (admin)
> Fichier : /home/jmbaubet/notes/hermes.md (chmod 600, dossier 700)
>
> Changements v1.4 (par rapport à v1.3) :
>   - Phase 3 réalisée et validée : ZeroTier 1.16.2 installé sur `hermes`
>     (adresse `c3576faa43`), réseau `08752e18b13fb847`, trois nœuds
>     autorisés (hermes, Mac M1, PC Windows), accès distant validé en
>     fallback IP directe.
>   - Bascule du bind de `hermes-api` sur `10.15.58.131:9000` via un
>     override systemd (T21).
>   - D6 différée : aucune brique DNS installée, fallback IP retenu (T22).
>   - Test 4G validé via hotspot iPhone après activation de « Maximize
>     Compatibility ».
>   - Décisions T21–T22.
>
> Changements v1.3 (par rapport à v1.2) :
>   - Phase 2 déployée et validée : `hermes-api.service` actif, cycle
>     complet `POST /datasets` testé (build `test-paca` en 707 s,
>     routage + altimétrie identiques à la phase 1).
>   - Dataset `paca` renommé `provence-alpes-cote-dazur` et basculé sur
>     le template `ors@.service` durci.
>   - Corrections et ajouts découverts à l'implémentation : ACL `x` sur
>     `/srv/hermes`, permissions `pbf/` (groupe `hermes-datasets`),
>     patch défensif `list_datasets`/`get_dataset` (PermissionError),
>     directive `su` dans logrotate.
>   - Décisions T14–T20.
>
> Changements v1.2 (par rapport à v1.1) :
>   - Phase 1 réalisée (ORS v9.9.0, Java 17, graphe PACA construit),
>     port ORS = 8002, mesures réelles, contrat M1 ↔ ORS, T1–T8.

---

## 1. Réseau local

- eth0 (WoL)       : 192.168.1.210/24, sans route par défaut
- wlan0 (principal): 192.168.1.211/24, route par défaut (metric 100)
- ZeroTier (zt*)   : 10.15.58.131/24 (interface ZeroTier, voir 2)
- Passerelle       : 192.168.1.254
- DNS              : 192.168.1.254 (primaire), 1.1.1.1 (secours)
- Wi-Fi            : firmware-b43-installer

---

## 2. ZeroTier

- Statut            : opérationnel (phase 3, 5 nov. 2026)
- Version           : zerotier-one 1.16.2
- Adresse hermes    : c3576faa43
- Network ID        : 08752e18b13fb847
- IP ZeroTier hermes   : 10.15.58.131
- IP ZeroTier Mac M1   : 10.15.58.56
- IP ZeroTier PC Win   : 10.15.58.162
- Nom DNS           : non configuré (D6 différée — fallback IP retenu)
- Fallback          : IP ZeroTier directe
- Test 4G           : validé via hotspot iPhone après activation de
                      « Maximize Compatibility » (Réglages > Point
                      d'accès personnel). Sans cette option, ZeroTier
                      peut être bloqué par le hotspot iOS.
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
- Version          : 9.9.0 (release 2026-04-29)
- Binaire          : /srv/hermes/ors.jar (87 Mo, ors:ors, 750)
- Java             : openjdk 17.0.20.1 (/usr/bin/java)
- Service systemd  : template durci ors@.service (cf. T13)
- Instance active  : ors@provence-alpes-cote-dazur.service
- Port             : 8002 (surchargé ; défaut ORS v9 = 8082)
- Contexte         : /ors
- URL locale       : http://127.0.0.1:8002/ors/v2/...
- URL ZeroTier     : http://10.15.58.131:8002/ors/v2/...
- Durcissement     : Overall exposure 3.7 (systemd-analyze security),
                     validé empiriquement sur test-paca et sur le
                     rename provence-alpes-cote-dazur

### Contrôleur API
- Techno           : Python 3 + FastAPI + uvicorn (D5 résolue)
- Code + venv      : /opt/hermes-api/ (root:root, 755)
- Service systemd  : hermes-api.service (actif, enabled)
- Port             : 9000
- Préfixe          : /api/v1
- Bind              : 10.15.58.131:9000 (IP ZeroTier, via override systemd)
- URL locale        : http://127.0.0.1:9000/api/v1/... (dev uniquement)
- URL ZeroTier      : http://10.15.58.131:9000/api/v1/...
- Doc auto         : /docs (OpenAPI généré par FastAPI)
- Groupe système   : hermes-api (principal) + hermes-datasets +
                     systemd-journal
- Prérequis        : osmium-tool (installé), acl (installé),
                     python3-venv (installé)
- Durcissement     : ProtectSystem=strict + ReadWritePaths (cf. 7.7.1)
- Override bind    : /etc/systemd/system/hermes-api.service.d/override.conf
                     [Service]
                     ExecStart=
                     ExecStart=/opt/hermes-api/venv/bin/uvicorn app.main:app \
                               --host 10.15.58.131 --port 9000
                     (T21 — rollback : rm de l'override, daemon-reload,
                     restart)

### Groupes système
- hermes-datasets  : ors + hermes-api ; propriétaire de
                     /srv/hermes/datasets/, /srv/hermes/logs/,
                     /srv/hermes/pbf/ (setgid 2770 / 2750)
- systemd-journal  : hermes-api (lecture journalctl sans sudo)

---

## 4. Datasets

### 4.1 provence-alpes-cote-dazur (régional permanent)
- ID technique     : provence-alpes-cote-dazur (ASCII, sans accent)
- Nom affichage    : Provence-Alpes-Côte d'Azur (manifest.json)
- Dossier          : /srv/hermes/datasets/provence-alpes-cote-dazur/
- Config           : ors-config.yml (640 ors:ors)
- PBF source       : /srv/hermes/pbf/provence-alpes-cote-dazur.osm.pbf
                     (374 Mo, ors:hermes-datasets, 640)
- Graphes          : .../graphs/ (922 Mo)
- Cache élévation  : .../elevation_cache/ (704 Mo, SRTM)
- Manifest         : manifest.json (size_bytes=1706727151)
- Profils          : driving-car, cycling-regular, cycling-road
- Build initial    : 698 s le 2026-11-04 (sous le nom paca)
- Rechargement     : ~30–60 s (cf. rename du 5 nov. 2026, ~15 s)

### 4.2 Conventions de nommage (T14)
- ID technique (dossier, unité systemd, clé regions.json) :
  ASCII, minuscules, tirets. Ex. `provence-alpes-cote-dazur`.
- Nom d'affichage (manifest.json, UI M1) : libellé complet avec
  accents et apostrophes. Ex. `Provence-Alpes-Côte d'Azur`.
- Le slug technique évite les `\xNN` de systemd-escape et les
  problèmes d'apostrophe dans les chemins shell.

### 4.3 Permissions des datasets
- Dossier racine   : /srv/hermes/datasets/ — chgrp hermes-datasets,
                     chmod 2770 (setgid), ACL par défaut
                     g:hermes-datasets:rwX
- Nouveaux objets  : héritent du groupe hermes-datasets (setgid) et
                     des permissions rwX (ACL par défaut)
- Dossiers parents : /srv/hermes/ porte une ACL `g:hermes-datasets:x`
                     (traversée seule, pas de listage) — indispensable
                     pour que hermes-api atteigne datasets/, logs/,
                     pbf/ (T15).
- pbf/             : chgrp hermes-datasets, chmod 2750 ; fichiers
                     .osm.pbf et regions.json en 640 hermes-datasets

### 4.4 Cycle de préparation
1. Arrêt de l'instance ORS courante
   (sudo /usr/bin/systemctl stop ors@<courant>)
2. Fusion osmium merge des .osm.pbf intersectés par la bounding box
3. Création de /srv/hermes/datasets/<id>/ avec :
     - ors-config.yml (server.port: 8002, 3 profils, chemins absolus)
     - graphs/ VIDE (déclenche la reconstruction)
     - elevation_cache/ VIDE
     - manifest.json (status: "preparing")
   ATTENTION : créer graphs/ et elevation_cache/ AVANT le
   systemctl start, sinon systemd les crée en root:root (via
   ReadWritePaths) et ORS ne peut pas y écrire.
4. sudo /usr/bin/systemctl start ors@<id>
5. Polling GET http://127.0.0.1:8002/ors/v2/health toutes les 5 s
6. Succès → status "ready" ; échec/timeout → status "failed" +
   last_log_tail (lu via journalctl -u ors@<id>, sans sudo)
7. Réponse HTTP : 202 Accepted + {id, status: "preparing"}
- Timeout par défaut : 30 min (marge ×2–×3 sur 698 s mesurés)
- Mesure réelle test-paca (5 nov. 2026) : 707,885 s (11 min 47 s),
  overhead ~10 s vs phase 1 sous le template durci — négligeable.

---

## 5. Commandes utiles

### Démarrer / arrêter ORS
    sudo systemctl start ors@<id>.service
    sudo systemctl stop  ors@<id>.service
    sudo systemctl restart ors@<id>.service
    systemctl status ors@<id>.service --no-pager
    # exemple : ors@provence-alpes-cote-dazur.service

### Health check
    # Local :
    curl -s http://127.0.0.1:8002/ors/v2/health
    # ZeroTier (depuis Mac M1 / PC Windows) :
    curl -s http://10.15.58.131:8002/ors/v2/health
    # attendu : {"status":"ready"}

### Logs
    sudo journalctl -u ors@<id>.service -f          # suivi
    sudo journalctl -u ors@<id>.service -n 50 --no-pager
    sudo journalctl -u ors@<id>.service -p err      # erreurs seulement
    # En tant que hermes-api (membre systemd-journal, sans sudo) :
    sudo -u hermes-api journalctl -u ors@<id>.service -n 20 --no-pager

### Vérifier l'écoute
    sudo ss -tlnp | grep 8002
    sudo ss -tlnp | grep 9000
    # attendu : 10.15.58.131:8002 et 10.15.58.131:9000

### Routage de test (cycling-road, avec altimétrie)
    curl -s http://10.15.58.131:8002/ors/v2/directions/cycling-road/geojson \
      -H 'Content-Type: application/json' \
      -d '{"coordinates":[[5.42,43.61],[5.20,43.95]],"elevation":true}' \
      | head -c 800

### Mémoire
    free -h
    sudo du -sh /srv/hermes/datasets/provence-alpes-cote-dazur/graphs/ \
                /srv/hermes/datasets/provence-alpes-cote-dazur/elevation_cache/

### Groupes et permissions
    id hermes-api                    # hermes-datasets, systemd-journal
    getfacl /srv/hermes              # ACL x pour hermes-datasets
    getfacl /srv/hermes/datasets     # setgid + ACL par défaut
    getfacl /srv/hermes/pbf          # setgid + ACL par défaut

### Vérification sudoers
    sudo visudo -c
    sudo -u hermes-api sudo /usr/bin/systemctl status ors@provence-alpes-cote-dazur.service
    sudo -u hermes-api sudo /usr/bin/journalctl -u ors@provence-alpes-cote-dazur.service -n 5
    # ↑ doit ÉCHOUER : les logs passent par le groupe systemd-journal.

### Prérequis osmium
    osmium --version

### Durcissement systemd
    systemd-analyze security hermes-api.service
    systemd-analyze security ors@provence-alpes-cote-dazur.service

### Contrôleur
    # Dev local (dans /opt/hermes-api, venv activé) :
    /opt/hermes-api/venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 9000
    # Endpoints (local) :
    curl -s http://127.0.0.1:9000/api/v1/datasets
    curl -s http://127.0.0.1:9000/api/v1/instances
    curl -s http://127.0.0.1:9000/api/v1/datasets/<id>
    # Endpoints (ZeroTier, depuis Mac M1 / PC Windows) :
    curl -s http://10.15.58.131:9000/api/v1/datasets
    curl -s http://10.15.58.131:9000/api/v1/instances
    curl -s http://10.15.58.131:9000/api/v1/datasets/<id>

### Override systemd (bind contrôleur)
    sudo cat /etc/systemd/system/hermes-api.service.d/override.conf
    sudo SYSTEMD_EDITOR=vi systemctl edit hermes-api.service
    # Rollback : rm de l'override, daemon-reload, restart

### Logrotate
    sudo logrotate -d /etc/logrotate.d/hermes-api 2>&1 | grep -Ei 'error|warn' || echo "aucune erreur"

### ZeroTier
    zerotier-cli info
    zerotier-cli listnetworks
    zerotier-cli peers
    sudo systemctl status zerotier-one
    sudo journalctl -u zerotier-one -n 50 --no-pager
    # Rejoindre un réseau :
    sudo zerotier-cli join <NETWORK_ID>
    # Quitter un réseau :
    sudo zerotier-cli leave <NETWORK_ID>

---

## 6. Contrat M1 ↔ ORS (routage planifié)

### Appel M1 → ORS

    POST http://10.15.58.131:8002/ors/v2/directions/{profile}/geojson
    Content-Type: application/json

    {
      "coordinates": [[lon1,lat1],[lon2,lat2],...],
      "elevation": true,
      "instructions": true,
      "geometry_simplify": false
    }

- `coordinates`   : 2 à 50 waypoints, routés dans l'ordre
- `elevation`     : true → coordonnées 3D (lon, lat, ele)
- `instructions`  : true → conserve segments et steps (guidage)
- `geometry_simplify` : false → tous les points (pas de Douglas-Peucker)
- Profils          : driving-car, cycling-regular, cycling-road

### Réponse exploitée par M1

- features[0].geometry.coordinates   → [[lon, lat, ele], ...]
- features[0].properties.ascent      → dénivelé positif (m)
- features[0].properties.descent     → dénivelé négatif (m)
- features[0].properties.summary.distance → distance (m)
- features[0].properties.summary.duration → durée (s)
- features[0].properties.segments[].steps[] → guidage (optionnel, ignoré pour GPX)

### Construction GPX côté M1

ORS produit du <rte>/<rtept> (route), pas du <trk>/<trkpt> (trace).
ORS n'émet aucun <wpt> nommé. M1 construit donc le GPX final :

    <?xml version="1.0" encoding="UTF-8"?>
    <gpx version="1.1" creator="M1" xmlns="http://www.topografix.com/GPX/1/1">
      <metadata>
        <name>Ma trace</name>
        <time>2026-11-04T16:54:53Z</time>
      </metadata>
      <wpt lat="43.61" lon="5.42"><name>Départ</name></wpt>
      <wpt lat="43.80" lon="5.30"><name>Col intermédiaire</name></wpt>
      <wpt lat="43.95" lon="5.20"><name>Arrivée</name></wpt>
      <trk>
        <name>Ma trace</name>
        <trkseg>
          <trkpt lat="43.610216" lon="5.41935"><ele>415.0</ele></trkpt>
          <trkpt lat="43.610565" lon="5.419425"><ele>415.0</ele></trkpt>
          ...
        </trkseg>
      </trk>
    </gpx>

Règles :
- <time> uniquement dans <metadata> (date de génération ISO 8601 UTC)
- Aucun <time> dans les <trkpt>
- <wpt> nommés injectés par M1 (M1 connaît les noms des waypoints)
- <trkpt> générés depuis geometry.coordinates (lon, lat, ele)

---

## 7. Mesures réelles

### Phase 1 (build initial paca, 4 nov. 2026)

| Mesure                        | Valeur                          |
|-------------------------------|---------------------------------|
| Build complet PACA            | 698 s (~11 min 38 s)            |
| graphs/ final                 | 922 Mo                          |
| elevation_cache/ final (SRTM) | 704 Mo                          |
| Tas Java après GC             | 1,83 Go (sur -Xmx3g)            |
| Profil car                    | 234 Mo                          |
| Profil cycling-regular        | 324 Mo                          |
| Profil cycling-road           | 322 Mo                          |
| Total profils                 | 880 Mo                          |
| Redémarrage (graphe existant) | ~30–60 s                        |

### Phase 2 (build test-paca sous template durci, 5 nov. 2026)

| Mesure                        | Valeur                          |
|-------------------------------|---------------------------------|
| Build complet test-paca       | 707,885 s (~11 min 47 s)        |
| Overhead vs phase 1           | +10 s (durcissement systemd)    |
| graphs/ final                 | 922 Mo                          |
| elevation_cache/ final        | 704 Mo                          |
| merged.osm.pbf                | 374 Mo                          |
| size_bytes (manifest)         | 2 098 105 931 (~1,95 Go)        |
| Profils (identiques phase 1)  | 234 / 324 / 322 Mo, total 880 Mo|
| Tas Java après GC             | 1,83 Go                         |
| Routage test (cycling-road)   | ascent 2033.0, descent 1863.0   |
|                               | distance 57 212,8 m             |
|                               | first_coord [5.41935, 43.610216, 415.0] |
| Timeout build contrôleur      | 30 min (par défaut)             |

### Rename paca → provence-alpes-cote-dazur (5 nov. 2026)

- Rechargement du graphe existant : ~15 s (health ready après
  moins de 15 s)
- Routage : identique bit à bit aux valeurs de la phase 1
  (ascent 2033.0, descent 1863.0, distance 57 212,8 m)
- size_bytes du manifest régénéré : 1 706 727 151 (~1,63 Go —
  pas de merged.osm.pbf, source lue directement dans pbf/)
- Durcissement template validé : Overall exposure 3.7

### Phase 3 (ZeroTier et accès distant, 5 nov. 2026)

| Mesure                        | Valeur                          |
|-------------------------------|---------------------------------|
| Version ZeroTier              | 1.16.2                          |
| Adresse hermes                | c3576faa43                      |
| Network ID                    | 08752e18b13fb847                |
| IP ZeroTier hermes            | 10.15.58.131                    |
| IP ZeroTier Mac M1            | 10.15.58.56                     |
| IP ZeroTier PC Windows        | 10.15.58.162                    |
| Nœuds autorisés               | 3 (hermes, Mac M1, PC Win)      |
| Ping inter-appareils          | OK (LAN et 4G)                  |
| Accès ORS via ZeroTier        | OK (http://10.15.58.131:8002)   |
| Accès contrôleur via ZeroTier | OK (http://10.15.58.131:9000)   |
| Bind hermes-api               | 10.15.58.131:9000 (override)    |
| Test 4G hotspot iPhone        | OK (Maximize Compatibility)     |
| Brique DNS (D6)               | non installée (fallback IP)     |

---

## 8. Décisions techniques prises

- T1 : port ORS = 8002 (surcharge du défaut 8082 via server.port)
- T2 : REBUILD_GRAPHS sans objet en mode ors.jar (déclencheur = graphs/ vide)
- T3 : contrat M1 ↔ ORS basé sur GeoJSON, pas GPX
- T4 : construction GPX côté M1 (<trk>/<trkseg>/<trkpt>)
- T5 : <time> dans <metadata> uniquement
- T6 : waypoints intermédiaires supportés (2 à 50)
- T7 : instructions=true + geometry_simplify=false
- T8 : ~/notes/hermes.md sous jmbaubet (600, dossier 700)
- T9 : contrôleur API = Python 3 + FastAPI + uvicorn (D5 résolue),
       code + venv sous /opt/hermes-api/
- T10 : préparation dataset via `systemctl start ors@<id>` + polling
        /ors/v2/health (pas de lancement direct de java)
- T11 : accès logs via groupe systemd-journal (pas de sudo journalctl)
- T12 : permissions datasets = groupe hermes-datasets + setgid (2770)
        + ACL par défaut g:hermes-datasets:rwX
- T13 : durcissement systemd (ProtectSystem=strict + ReadWritePaths
        ciblés) sur hermes-api.service et ors@.service ;
        NoNewPrivileges et RestrictSUIDSGID omis sur hermes-api
        (incompatibles avec sudo)
- T14 : convention de nommage (v1.3)
        ID technique ASCII (slug, minuscules, tirets) ;
        nom d'affichage dans manifest.json (accents, apostrophes)
- T15 : ACL `g:hermes-datasets:x` sur /srv/hermes (v1.3)
        Traversée seule (pas de listage), indispensable pour que
        hermes-api atteigne datasets/, logs/, pbf/ sans être membre
        du groupe ors.
- T16 : permissions pbf/ (v1.3)
        chgrp hermes-datasets, chmod 2750 sur le dossier ;
        fichiers .osm.pbf et regions.json en 640
        hermes-datasets. ORS et hermes-api y accèdent en lecture.
- T17 : patch défensif contrôleur (v1.3)
        `list_datasets` et `get_dataset` attrapent PermissionError
        (retour [] ou HTTP 403) au lieu de laisser remonter une 500.
        Justifié par le cas réel paca/manifest.json inaccessible.
- T18 : logrotate avec `su hermes-api hermes-datasets` (v1.3)
        Obligatoire car /srv/hermes/logs est en 2770 (non-root).
        Bloc `postrotate` supprimé (le code Python ouvre/ferme le
        log à chaque écriture — reload inutile).
- T19 : bascule paca sur le template durci (v1.3)
        Option B retenue : suppression de l'override
        /etc/systemd/system/ors@paca.service et bascule sur
        ors@.service (template durci). Validé empiriquement sur
        test-paca avant la bascule. Backup dans
        /root/hermes-paca-backup/ (ors@paca.service, regions.json,
        ors-config.yml d'origine).
- T20 : chemin systemctl (v1.3)
        /usr/bin/systemctl (et non /bin/systemctl) partout, car
        /bin est un symlink sur Ubuntu 24.04 et un écart de chemin
        ferait échouer la règle sudoers.
- T21 : bind du contrôleur via override systemd (v1.4)
        Le fichier principal hermes-api.service conserve
        `--host 127.0.0.1` (valeur de développement). L'écoute sur
        l'IP ZeroTier (10.15.58.131) est obtenue par un override dans
        /etc/systemd/system/hermes-api.service.d/override.conf.
        Avantages : préserve la commande d'origine, rollback trivial
        (rm de l'override + daemon-reload + restart). Validé en
        phase 3 (ss -tlnp → LISTEN 10.15.58.131:9000).
- T22 : fallback IP retenu pour D6 (v1.4)
        Aucune brique DNS installée en phase 3. L'app M1 et les tests
        manuels utilisent l'IP ZeroTier directe de `hermes`
        (10.15.58.131). D6 reste ouverte ; réévaluation possible en
        phase 4 ou 5 si l'usage du nom devient contraignant.

---

## 9. Points d'attention

- REBUILD_GRAPHS n'existe pas en mode ors.jar. La reconstruction est
  déclenchée par un graphs/ vide. Ne pas chercher cette clé dans le YAML.
- Le port par défaut d'ORS v9 est 8082. C'est server.port: 8002 dans
  ors-config.yml qui force 8002. Si le YAML est réécrit, ne pas oublier
  ce bloc.
- Avec instructions=true, ORS découpe la réponse en segments (un par
  paire de waypoints). Pas d'impact sur le GPX, mais à gérer si M1
  exploite un jour les steps.
- Chemin systemctl : utiliser /usr/bin/systemctl partout (règle
  sudoers + appels FastAPI). /bin est un symlink sur Ubuntu 24.04.
- Ordre de création des dossiers datasets : créer graphs/ et
  elevation_cache/ AVANT le systemctl start, sinon systemd les crée en
  root:root (via ReadWritePaths) et ORS ne peut pas y écrire.
- Pas de sudo journalctl : la lecture des logs passe exclusivement par
  le groupe systemd-journal.
- hermes-api n'est PAS membre du groupe ors. Le périmètre partagé est
  limité à /srv/hermes/{datasets,logs,pbf} via hermes-datasets, plus
  l'ACL de traversée sur /srv/hermes.
- ACL `g:hermes-datasets:x` sur /srv/hermes : si un futur service tiers
  voit son accès réduit à cause de cette ACL, la retirer avec
  `setfacl -x g:hermes-datasets /srv/hermes`.
- Après application du durcissement ors@.service (T13) : refaire un
  build neuf (graphs/ vide) ET un redémarrage simple (rechargement).
  Validé empiriquement le 5 nov. 2026 sur test-paca, puis sur le
  rename provence-alpes-cote-dazur.
- Amélioration future (polkit) : remplacer sudo systemctl par une
  règle polkit ciblée permettrait d'activer NoNewPrivileges=yes et
  CapabilityBoundingSet= vide sur hermes-api. À évaluer en phase 5.
- Bind du contrôleur (T21) : l'override systemd est préféré à la
  modification du fichier principal, pour préserver la commande
  d'origine et faciliter les retours arrière.
- DNS ZeroTier (D6 / T22) : le DNS managé ZeroTier n'est pas natif sur
  Linux. Fallback IP retenu. Pour utiliser un nom (http://hermes:...),
  il faudrait installer une brique (zeronsd, zerotier-systemd-manager,
  ou zerotier-resolved). À réévaluer si l'usage de l'IP devient
  contraignant.
- Hotspot iPhone et ZeroTier : activer « Maximize Compatibility »
  (Réglages > Point d'accès personnel) sur l'iPhone pour permettre au
  PC Windows de joindre le réseau ZeroTier via le partage de connexion
  4G. Comportement documenté et validé en phase 3.
- IP ZeroTier : 10.15.58.131 est stable tant que le nœud reste membre
  du réseau. Une réattribution manuelle est possible mais non
  nécessaire en usage normal.

---

## 10. Réveil et extinction

- WoL              : fonctionnel sur eth0, mode S3 uniquement (pas S5)
- Réveil           : depuis la box FAI (opérationnel)
- Extinction réelle: sudo /bin/systemctl poweroff
                     (chemin absolu, non intercepté par le wrapper)
- Veille manuelle  : systemctl suspend
- Wrappers         : shutdown, poweroff, halt redirigés vers suspend
                     (installés en phase 0.6)

---

## 11. Décisions ouvertes

- D1 : détection d'inactivité (délai + méthode) — phase 4
- D2 : source d'élévation (SRTM vs Copernicus) — SRTM retenu pour l'instant
- D3 : pipeline GPX communes + tunnels — phase 6
- D4 : statut PostGIS — phase 6
- D5 : ✅ résolue le 4 nov. 2026 — Python 3 + FastAPI + uvicorn
- D6 : ⚠️ différée (fallback IP retenu, T22) — réévaluation phase 4/5
- D7 : critère de rétention des .osm.pbf — après quelques mois d'usage