# hermes — notes d'accès et de configuration

> Version 1.1 — 4 novembre 2026
> Compte : jmbaubet (admin)
> Fichier : /home/jmbaubet/notes/hermes.md (chmod 600, dossier 700)
>
> Changements v1.1 : D5 tranchée (FastAPI). Ajout des groupes
> `hermes-datasets` et `systemd-journal`, des permissions setgid + ACL sur
> `/srv/hermes/datasets/`, du durcissement systemd de `hermes-api.service`
> et `ors@.service`, du cycle de préparation via `systemctl` + polling
> santé. Décisions T9–T13. Notes de suivi (chemin `systemctl`, ordre de
> création des dossiers, pas de `sudo journalctl`, piste polkit).

---

## 1. Réseau local

- eth0 (WoL)       : 192.168.1.210/24, sans route par défaut
- wlan0 (principal): 192.168.1.211/24, route par défaut (metric 100)
- Passerelle       : 192.168.1.254
- DNS              : 192.168.1.254 (primaire), 1.1.1.1 (secours)
- Wi-Fi            : firmware-b43-installer

---

## 2. ZeroTier

- Network ID       : <à compléter>
- IP ZeroTier      : <à compléter>
- Nom DNS          : hermes (si brique DNS installée — voir D6)
- Fallback         : IP ZeroTier directe si DNS indisponible

Procédure d'invitation :
1. Communiquer le Network ID à l'invité
2. L'invité ajoute le réseau dans son client ZeroTier
3. Autoriser son nœud dans ZeroTier Central
4. Révocation : désautoriser le nœud dans le panneau

---

## 3. Services

### ORS (OpenRouteService)
- Version          : 9.9.0 (release 2026-04-29)
- Binaire          : /srv/hermes/ors.jar (87 Mo, ors:ors, 750)
- Java             : openjdk 17.0.20.1 (/usr/bin/java)
- Service systemd  : ors@paca.service (enabled)
- Port             : 8002 (surchargé ; défaut ORS v9 = 8082)
- Contexte         : /ors
- URL locale       : http://127.0.0.1:8002/ors/v2/...
- URL ZeroTier     : http://hermes:8002/ors/v2/... (à valider en phase 3)

### Contrôleur API
- Techno           : Python 3 + FastAPI + uvicorn (D5 résolue)
- Code + venv      : /opt/hermes-api/ (root:root, 755)
- Service systemd  : hermes-api.service (à créer, phase 2)
- Port             : 9000
- Bind dev         : 127.0.0.1 (bascule IP ZeroTier après phase 3)
- Préfixe          : /api/v1
- URL locale       : http://127.0.0.1:9000/api/v1/...
- URL ZeroTier     : http://hermes:9000/api/v1/... (après phase 3)
- Doc auto         : /docs (OpenAPI généré par FastAPI)
- Groupe système   : hermes-api (principal) + hermes-datasets +
                     systemd-journal
- Prérequis        : osmium-tool (apt install osmium-tool)

### Groupes système
- hermes-datasets  : ors + hermes-api ; propriétaire de
                     /srv/hermes/datasets/ (setgid 2770, ACL par défaut)
- systemd-journal  : hermes-api (lecture journalctl sans sudo)

---

## 4. Datasets

### 4.1 paca (régional permanent)
- Dossier          : /srv/hermes/datasets/paca/
- Config           : ors-config.yml (640 ors:ors)
- PBF source       : /srv/hermes/pbf/paca.osm.pbf (374 Mo)
- Graphes          : /srv/hermes/datasets/paca/graphs/ (922 Mo)
- Cache élévation  : /srv/hermes/datasets/paca/elevation_cache/ (704 Mo, SRTM)
- Profils          : driving-car, cycling-regular, cycling-road
- Build initial    : 698 s (~11 min 38 s) le 2026-11-04
- Redémarrage      : ~30–60 s (rechargement du graphe, pas de reconstruction)

### 4.2 Permissions des datasets (v1.1)
- Dossier racine   : /srv/hermes/datasets/ — chgrp hermes-datasets,
                     chmod 2770 (setgid), ACL par défaut
                     g:hermes-datasets:rwX
- Nouveaux objets  : héritent du groupe hermes-datasets (setgid) et des
                     permissions rwX (ACL par défaut), indépendamment de
                     l'umask du processus créateur
- paca existant    : reste en ors:ors (ORS y accède en tant que
                     propriétaire) ; ne propager le groupe que si
                     l'API doit lire/supprimer paca
- ACL par défaut   : setfacl -d -m g:hermes-datasets:rwX
                     /srv/hermes/datasets
- Vérification     : getfacl /srv/hermes/datasets

### 4.3 Cycle de préparation (contrôleur, v1.1)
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
5. Polling GET http://127.0.0.1:8002/ors/v2/health toutes les 5–10 s
6. Succès → status "ready" ; échec/timeout → status "failed" +
   last_log_tail (lu via journalctl -u ors@<id>, sans sudo)
7. Réponse HTTP : 202 Accepted + {id, status: "preparing"}
- Timeout par défaut : 30 min (marge ×2–×3 sur 698 s mesurés)

---

## 5. Commandes utiles

### Démarrer / arrêter ORS
    sudo systemctl start ors@paca.service
    sudo systemctl stop ors@paca.service
    sudo systemctl restart ors@paca.service
    systemctl status ors@paca.service --no-pager

### Health check
    curl -s http://127.0.0.1:8002/ors/v2/health
    # attendu : {"status":"ready"}

### Logs
    sudo journalctl -u ors@paca.service -f          # suivi (Ctrl+C pour quitter)
    sudo journalctl -u ors@paca.service -n 50 --no-pager
    sudo journalctl -u ors@paca.service -p err      # erreurs seulement
    # En tant que hermes-api (membre systemd-journal, sans sudo) :
    sudo -u hermes-api journalctl -u ors@paca.service -n 20 --no-pager

### Vérifier l'écoute
    sudo ss -tlnp | grep 8002
    sudo ss -tlnp | grep 9000        # contrôleur (une fois démarré)

### Routage de test (cycling-road, avec altimétrie)
    curl -s http://127.0.0.1:8002/ors/v2/directions/cycling-road/geojson \
      -H 'Content-Type: application/json' \
      -d '{"coordinates":[[5.42,43.61],[5.20,43.95]],"elevation":true}' \
      | head -c 800

### Mémoire
    free -h
    sudo du -sh /srv/hermes/datasets/paca/graphs/ /srv/hermes/datasets/paca/elevation_cache/

### Groupes et permissions (v1.1)
    id hermes-api                    # doit lister hermes-datasets, systemd-journal
    getfacl /srv/hermes/datasets     # setgid + ACL par défaut
    ls -ld /srv/hermes/datasets      # doit afficher drwxrws--- hermes-api hermes-datasets

### Vérification sudoers (v1.1)
    sudo visudo -c
    sudo -u hermes-api sudo /usr/bin/systemctl status ors@paca.service
    sudo -u hermes-api sudo /usr/bin/journalctl -u ors@paca.service -n 5
    # ↑ doit ÉCHOUER : les logs passent par le groupe systemd-journal,
    #   pas par sudo.

### Prérequis osmium (v1.1)
    osmium --version

### Durcissement systemd (v1.1)
    systemd-analyze security hermes-api.service
    systemd-analyze security ors@paca.service

### Contrôleur (v1.1)
    # Dev local (dans /opt/hermes-api, venv activé) :
    /opt/hermes-api/venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 9000
    curl -s http://127.0.0.1:9000/api/v1/datasets
    curl -s http://127.0.0.1:9000/api/v1/instances

---

## 6. Contrat M1 ↔ ORS (routage planifié)

### Appel M1 → ORS

    POST http://hermes:8002/ors/v2/directions/{profile}/geojson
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
        <time>2026-11-04T16:54:53Z</time>   <!-- date de génération -->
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

## 7. Mesures réelles (phase 1)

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
| free -h en service            | ~4 Go used, ~3,7 Go available   |
| Timeout build côté contrôleur | 30 min (par défaut, paramétrable) |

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
        + ACL par défaut g:hermes-datasets:rwX ; ors et hermes-api
        membres
- T13 : durcissement systemd (ProtectSystem=strict + ReadWritePaths
        ciblés) sur hermes-api.service et ors@.service ;
        NoNewPrivileges et RestrictSUIDSGID omis sur hermes-api
        (incompatibles avec sudo)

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
- (v1.1) Chemin systemctl : utiliser /usr/bin/systemctl partout (règle
  sudoers + appels FastAPI). /bin est un symlink sur Ubuntu 24.04 ;
  l'écart de chemin ferait échouer sudo.
- (v1.1) Ordre de création des dossiers datasets : créer graphs/ et
  elevation_cache/ AVANT le systemctl start, sinon systemd les crée en
  root:root (via ReadWritePaths) et ORS ne peut pas y écrire.
- (v1.1) Pas de sudo journalctl : la lecture des logs passe
  exclusivement par le groupe systemd-journal (journalctl ouvre un
  pager ; évasion shell possible via !sh). Périmètre du groupe : tous
  les journaux systemd — acceptable sur serveur mono-usage.
- (v1.1) hermes-api n'est PAS membre du groupe ors. Le périmètre
  partagé est limité à /srv/hermes/datasets/ via hermes-datasets.
- (v1.1) Amélioration future (polkit) : remplacer sudo systemctl par
  une règle polkit ciblée permettrait d'activer NoNewPrivileges=yes
  et CapabilityBoundingSet= vide sur hermes-api. À évaluer en phase 5.
- (v1.1) Après application du durcissement ors@.service : refaire un
  build neuf (graphs/ vide) ET un redémarrage simple (rechargement).
  En cas de régression, retirer la directive concernée et documenter.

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
- D6 : DNS ZeroTier sur Linux — phase 3
- D7 : critère de rétention des .osm.pbf — après quelques mois d'usage