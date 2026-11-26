================================================================================
RÉFÉRENCE TECHNIQUE — SERVEUR `hermes`
Serveur OSM local, Mac mini 2012 — Ubuntu 24.04.5, ORS natif, sans Docker
Version 1.4 — 5 novembre 2026
================================================================================

Ce document est la référence unique pour l'installation et la configuration
du serveur `hermes`. Il consolide les décisions prises après comparaison de la
recommandation initiale (Doc 1) et du point d'avancement (Doc 2). Il remplace
les deux documents précédents sur les points qu'il couvre.

Changements v1.4 (par rapport à v1.3) :
  - Phase 3 réalisée et validée le 5 novembre 2026 : ZeroTier 1.16.2
    installé sur `hermes` (adresse `c3576faa43`), réseau `08752e18b13fb847`,
    trois nœuds autorisés (hermes, Mac M1, PC Windows), accès distant
    validé en fallback IP directe (`http://10.15.58.131:...`).
  - Décision D6 différée : aucune brique DNS installée, fallback IP
    retenu pour l'instant (T22).
  - Bascule du bind de `hermes-api` sur `10.15.58.131:9000` via un
    override systemd (`/etc/systemd/system/hermes-api.service.d/override.conf`),
    étape 2.14 close (T21).
  - Test 4G validé via hotspot iPhone après activation de « Maximize
    Compatibility » (Réglages > Point d'accès personnel).
  - `~/notes/hermes.md` porté en v1.3 (Network ID, IP, URLs, procédure
    d'invitation).
  - Nouvelles décisions T21–T22.
  - Phase 3 du plan d'installation passée à ✅.
  - Plan d'action porté en v1.4.

Changements v1.3 (par rapport à v1.2) :
  - Phase 2 réalisée et validée : contrôleur FastAPI déployé, cycle complet
    POST /datasets testé (build test-paca en 707,885 s, routage identique
    à la phase 1), DELETE validé, durcissement systemd empiriquement validé
    (score 3.7).
  - Dataset `paca` renommé `provence-alpes-cote-dazur` et basculé sur le
    template `ors@.service` durci (T19, T14).
  - Sous-étapes ajoutées à l'implémentation et documentées ici :
    ACL `x` sur /srv/hermes (T15), permissions pbf/ (T16), patch défensif
    PermissionError (T17), directive `su` dans logrotate (T18).
  - Nouvelles décisions T14–T20.
  - Manifest.json : ajout du champ `name` (nom d'affichage) en plus de `id`
    (slug technique).
  - Mesures réelles test-paca : 707,885 s, size_bytes 2 098 105 931.
  - ReadWritePaths de hermes-api.service complété par /run/sudo et
    /var/lib/sudo (sudo en service durci).

Changements v1.2 : D5 tranchée (FastAPI), points 2/3/5 cadrés, groupe dédié
hermes-datasets, groupe systemd-journal, durcissement systemd.

Changements v1.1 : phase 1 réalisée (ORS v9.9.0, Java 17, graphe PACA
construit), port ORS = 8002, mesures réelles, contrat M1 ↔ ORS, décisions
T1–T8.

Les décisions non tranchées à ce jour figurent en section 10 « Décisions
différées », avec pour chacune les options et leurs compromis.

================================================================================
1. CONTEXTE ET OBJECTIFS
================================================================================

`hermes` est un serveur backend dédié au traitement de traces GPX et au
routage vélo/automobile. Il fonctionne en réseau local et est accessible à
distance via un réseau ZeroTier privé, sans exposition publique sur Internet.

1.1 Ce que fait `hermes`

  - Routage vélo de route et automobile via ORS (OpenRouteService)
  - Map-matching de traces GPS via l'endpoint /match d'ORS
  - Altimétrie native ORS (profil altimétrique sur routes calculées et GPX)
  - Génération de datasets ad hoc par fusion Osmium de régions voisines
  - Gestion des instances ORS (démarrage, arrêt, statut)

1.2 Ce que `hermes` ne fait pas

  - Aucune interface web : l'application cliente existe déjà sur Mac M1 et
    porte toute la logique métier (carte, GPX, profil, import/export)
  - Aucun post-traitement des communes et tunnels pour l'instant : le
    protocole avec l'app M1 reste à définir (voir section 10)
  - Aucune exposition publique : accès uniquement via ZeroTier
  - Aucun conteneur Docker : tout en paquets natifs Ubuntu + ors.jar
  - Aucune sauvegarde automatique : le serveur est reconstruit si nécessaire

1.3 Principe directeur

  L'app M1 est le client intelligent. `hermes` est un backend d'exécution :
  ORS pour le routage, un petit contrôleur API pour l'orchestration des
  datasets et des instances. Tout ce qui relève de la présentation, du
  stockage des traces utilisateur et de l'analyse sémantique reste côté M1.

================================================================================
2. MATÉRIEL ET SYSTÈME
================================================================================

2.1 Matériel

  Modèle           : Mac mini 2012, Intel Core i5 2,5 GHz
  RAM              : 8 Go (2 slots SODIMM, extensible à 16 Go officieusement)
  Stockage         : SSD 512 Go
  Réseau           : Ethernet gigabit (eth0) + Wi-Fi Broadcom (wlan0)
  Consommation     : ~20 W en service, ~1,6 W en veille S3

2.2 Système d'exploitation et paquets

  OS               : Ubuntu 24.04.5 Server
  Interface        : aucune (pas d'environnement graphique)
  Partitionnement  : sans LVM
  Swap             : 8 Go, persisté via /etc/fstab
  Nom d'hôte       : hermes
  Java             : openjdk 17.0.20.1 (installé le 4 nov. 2026)
                     /usr/bin/java → /usr/lib/jvm/java-17-openjdk-amd64/bin/java
  Python           : python3 + python3-venv (paquet requis pour ensurepip)
  Autres           : osmium-tool, acl (setfacl), logrotate, zerotier-one
                     (1.16.2, installé le 5 nov. 2026)

2.3 Comptes et groupes

  Compte admin     : jmbaubet, membre de sudo, accès SSH par clé
  Compte de service: ors (phase 0), hermes-api (phase 2)
  root             : verrouillé, connexion SSH bloquée

  Groupes :
    ors                : groupe principal du compte ors
    hermes-api         : groupe principal du compte hermes-api
    hermes-datasets    : groupe partagé, membres ors + hermes-api,
                         propriétaire de /srv/hermes/datasets/ (setgid),
                         /srv/hermes/logs/ (setgid), /srv/hermes/pbf/
                         (setgid) ; porte une ACL de traversée sur
                         /srv/hermes (voir 7.6)
    systemd-journal    : hermes-api y est ajouté pour lire journalctl
                         sans sudo (voir 6.7 et 7.7.1)

================================================================================
3. RÉSEAU ET ACCÈS
================================================================================

3.1 Interfaces réseau

  eth0             : 192.168.1.210/24, sans route par défaut
                     (interface dédiée au Wake-on-LAN)
  wlan0            : 192.168.1.211/24, interface principale
                     Route par défaut via wlan0, metric 100
  ZeroTier (zt*)   : 10.15.58.131/24 (interface ZeroTier, voir 3.3)

  Passerelle       : 192.168.1.254
  DNS              : 192.168.1.254 (primaire), 1.1.1.1 (secours)

  Pilote Wi-Fi     : firmware-b43-installer

3.2 Wake-on-LAN

  État             : fonctionnel sur eth0 (mode S3 uniquement, pas S5)
  Persistance      : service systemd wol.service, active ethtool -s eth0 wol g
  Réveil           : depuis la box FAI (déjà opérationnel)
  Limite           : le Bluetooth ne fonctionne pas en veille S3 et ne peut
                     pas réveiller hermes

3.3 Accès distant — ZeroTier (opérationnel depuis le 5 nov. 2026)

  Solution retenue : ZeroTier seul
  Mode             : réseau privé, invitation manuelle des membres
  Authentification : aucune au niveau applicatif
                     (être membre du réseau ZeroTier suffit)
  Exposition       : aucune sur Internet
  Pas de Tailscale Funnel, pas de reverse proxy, pas d'ouverture de port

  État déployé (phase 3, 5 nov. 2026) :
    Version         : zerotier-one 1.16.2
    Adresse hermes  : c3576faa43
    Network ID      : 08752e18b13fb847
    IP ZeroTier     : 10.15.58.131
    Nœuds autorisés : hermes, Mac M1, PC Windows
    Ping inter-appareils validé dans les deux sens.

  Procédure d'invitation :
    1. Vous communiquez le Network ID ZeroTier à l'invité
    2. L'invité ajoute le réseau dans son client ZeroTier
    3. Vous autorisez son nœud dans le panneau ZeroTier Central
    4. Révocation : désautorisation du nœud dans le panneau

  Adressage :
    - Accès principal : IP ZeroTier directe
                        (ex. http://10.15.58.131:9000/api/v1/...)
    - Nom DNS         : non configuré à ce jour (voir D6, section 10)

  Point de vigilance : le DNS managé ZeroTier n'est pas natif sur Linux.
  Une brique supplémentaire serait nécessaire pour utiliser un nom
  (http://hermes:9000/...). Décision D6 différée : fallback IP retenu
  pour l'instant (T22).

  Point de vigilance 4G : pour un partage de connexion iPhone, activer
  « Maximize Compatibility » (Réglages > Point d'accès personnel). Sans
  cela, ZeroTier peut être bloqué par le comportement du hotspot iOS.
  Testé et validé le 5 nov. 2026 depuis un PC Windows en 4G.

3.4 Pare-feu et exposition

  Aucun pare-feu local (ni ufw, ni nftables). Le LAN et le réseau
  ZeroTier font barrière. Tous les services doivent écouter sur
  l'interface ZeroTier (ou en 127.0.0.1 pour les appels internes).

================================================================================
4. MOTEUR DE ROUTAGE ORS
================================================================================

4.1 Choix du moteur

  Moteur retenu    : ORS (OpenRouteService)
  Version installée: 9.9.0 (release du 29 avril 2026)
  Déploiement      : ors.jar + Java 17, natif, sans conteneur
  Alternative      : Valhalla — abandonné. Le choix d'ORS s'appuie sur son
                     altimétrie native (prioritaire), ses profils vélo
                     adaptés, et son endpoint /match pour le map-matching.

  Note versions    : Java 17 est le minimum requis par ORS 9.x. ORS v10
                     (Amalthea) requiert Java 25 — non retenue pour l'instant.

4.2 Profils activés

  driving-car      : automobile
  cycling-regular  : vélo générique (ville, promenade)
  cycling-road     : vélo de route (pneus fins, routes goudronnées)

  Note : cycling-regular et cycling-road partagent le même graphe vélo,
  donc le coût RAM supplémentaire est marginal par rapport à driving-car
  seul. Chacun ajoute en revanche du temps au premier build.

4.3 Configuration mémoire

  -Xmx             : 3 Go par instance (plafond)
  Justification    : datasets régionaux contenus, 3 Go suffisent largement.
                     Laisse ~5 Go pour Ubuntu, le contrôleur et le cache.

  Mesures réelles (PACA puis test-paca, 4–5 nov. 2026) :
    - Tas Java après build          : 1,83 Go (sur -Xmx3g)
    - Répartition par profil        : car 234 Mo / cycling-regular 324 Mo
                                      / cycling-road 322 Mo (total 880 Mo)
    - Redémarrage (graphe existant) : ~30–60 s (jusqu'à ~15 s après rename)
    - free -h en service            : ~4 Go used, ~3,7 Go available

  Une seule instance ORS active à la fois. Toute préparation de dataset
  (régional ou ad hoc) impose l'arrêt de l'instance en cours pour libérer
  la RAM.

4.4 Altimétrie

  Source par défaut : SRTM (téléchargement automatique par ORS au premier
                      build, stockage dans elevation_cache/)
                      Mesuré : 704 Mo pour PACA
  Alternative       : Copernicus GLO-30 (~6 Go, précision homogène 30 m,
                      meilleur en montagne, téléchargement manuel)
  Décision          : SRTM retenu pour l'instant (voir section 10, D2).
                      Comparaison SRTM vs Copernicus à faire après
                      validation complète de la chaîne.

4.5 Map-matching

  Endpoint ORS     : /v2/match/{profile}
  Algorithme       : Hidden Markov Model (HMM)
  Disponibilité    : uniquement sur instance locale (non exposé en API
                     publique)
  Décision          : à confirmer plus tard (voir section 10, décision D3).

4.6 Tunnels

  ORS n'expose pas d'attribut edge.tunnel par tronçon comme Valhalla.
  La détection passe par un post-traitement :
    1. Extraction des ways tunnel=yes avec osmium tags-filter
    2. Croisement avec les osmid retournés par ORS (extra_info: ["osmid"])
  Méthode de croisement : à décider plus tard (section 10, décision D3).

================================================================================
5. DATASETS ET RÉGIONS
================================================================================

5.1 Régions

  Nombre de régions : non figé à ce jour
  Régions de départ : Provence-Alpes-Côte d'Azur (fait), Nord-Ouest Italie,
                      Suisse (pour valider la chaîne sur des volumes contenus)
  Ajouts ultérieurs : possibles région par région, sans refonte
  Hors périmètre    : France entière, Espagne méditerranéenne, découpes
                      personnalisées — pourront être ajoutés plus tard

5.2 Conventions de nommage (T14)

  ID technique (slug) :
    - ASCII, minuscules, chiffres, tirets
    - Pas d'accent, pas d'apostrophe, pas d'espace
    - Utilisé pour : nom du dossier dans /srv/hermes/datasets/,
      nom du service systemd (ors@<slug>.service),
      clé dans /srv/hermes/pbf/regions.json,
      champ `id` du manifest.json.
    - Exemple : provence-alpes-cote-dazur

  Nom d'affichage :
    - Libellé complet, accents et apostrophes autorisés
    - Utilisé pour : champ `name` du manifest.json (UI M1)
    - Exemple : "Provence-Alpes-Côte d'Azur"

  Justification : systemd-escape produit des \xNN fragiles pour les
  caractères non ASCII, et une apostrophe dans un nom de dossier ou de
  service ouvre la porte à des bugs shell. Le slug ASCII évite ces
  problèmes.

5.3 Arborescence

  /srv/hermes/
  ├── ors.jar                                  # 87 Mo, ors:ors, 750
  ├── pbf/                                     # .osm.pbf sources
  │   │                                        # 2750 ors:hermes-datasets,
  │   │                                        # ACL défaut g:rwX
  │   ├── provence-alpes-cote-dazur.osm.pbf    # 374 Mo, 640 hermes-datasets
  │   └── regions.json                         # index bbox→régions, 640
  ├── datasets/                                # un dossier par dataset
  │   │                                        # 2770 ors:hermes-datasets,
  │   │                                        # ACL défaut g:rwX
  │   └── provence-alpes-cote-dazur/           # dataset régional permanent
  │       ├── ors-config.yml                   # 640 hermes-datasets
  │       ├── manifest.json                    # 640 hermes-datasets
  │       ├── graphs/                          # 922 Mo (hérité g:hermes-datasets)
  │       └── elevation_cache/                 # 704 Mo (SRTM)
  └── logs/                                    # logs des préparations
                                               # 2770 ors:hermes-datasets

  Note : /srv/hermes lui-même reste 750 ors:ors, mais porte une ACL
  `g:hermes-datasets:x` (traversée seule) — voir 7.6.

5.4 Datasets régionaux

  Un dataset régional = un dossier dans /srv/hermes/datasets/ contenant
  un ors-config.yml, un manifest.json, un graphe préparé et un cache
  d'élévation.
  Préparation : premier lancement avec graphs/ vide, puis redémarrages
  normaux (rechargement).

5.5 Datasets ad hoc

  Objectif         : traiter une trace traversant plusieurs régions en
                     fusionnant les .osm.pbf concernés en un dataset unique.
  Déclencheur      : auto depuis l'app M1 (à confirmer).
  Sélection        : bounding box ou liste de régions via l'app M1.
  Cycle de vie     : persistant (conservé après traitement).
  Pendant la préparation : l'instance régionale en cours est arrêtée pour
                     libérer la RAM, puis redémarrée après (ou laissée
                     arrêtée — l'app M1 gère le redémarrage).

5.6 Rétention des .osm.pbf sources

  Politique hybride :
    - Conservés pour les régions « actives » (dataset préparé ou utilisée
      dans les 90 derniers jours — critère à ajuster, décision D7)
    - Supprimés pour les autres (re-téléchargeables depuis Geofabrik)
  Un endpoint POST /pbf/cleanup (optionnel) pourra lister les candidats.

5.7 État persistant

  Pas de base d'état. Le contrôleur scanne /srv/hermes/datasets/ à chaque
  requête et lit un manifest.json par dataset pour les métadonnées.

5.8 Format manifest.json

  Champs :
    {
      "id": "provence-alpes-cote-dazur",          (slug technique)
      "name": "Provence-Alpes-Côte d'Azur",       (nom d'affichage, UTF-8)
      "regions": ["provence-alpes-cote-dazur"],   (régions fusionnées)
      "created_at": "2026-11-04T16:27:00+00:00",
      "status": "ready",                          (preparing|ready|failed)
      "size_bytes": 1706727151,
      "ors_version": "9.9.0",
      "last_log_tail": null                       (si status=failed)
    }

  Le champ `name` est optionnel : s'il est absent, l'UI M1 retombe sur `id`.
  `last_log_tail` est rempli par le contrôleur en cas d'échec (voir 6.7).

================================================================================
6. CONTRÔLEUR API
================================================================================

6.1 Rôle et mode de déclenchement

  Petit service HTTP qui orchestre les datasets et les instances ORS.
  Il ne remplace pas ORS : il l'appelle en interne
  (http://127.0.0.1:8002) et exécute les commandes système (Osmium,
  systemctl) que ORS ne sait pas faire.

  Choix v1.2 (point 2 de la phase 2) : le contrôleur ne lance pas java
  directement. Il utilise le service systemd (`ors@<id>`) pour bénéficier
  de la supervision (Restart=on-failure, journald, isolation) et rester
  dans le périmètre de la règle sudoers (2.7 du plan).

  Le cycle de préparation est détaillé en 6.9.

6.2 Port, préfixe et bind

  Port contrôleur  : 9000
  Préfixe          : /api/v1
  Bind (v1.4)      : 10.15.58.131:9000 (IP ZeroTier de `hermes`)
                     Bascule effectuée en phase 3 (étape 3.6) via un
                     override systemd :
                     /etc/systemd/system/hermes-api.service.d/override.conf
                     Contenu :
                       [Service]
                       ExecStart=
                       ExecStart=/opt/hermes-api/venv/bin/uvicorn app.main:app \
                                 --host 10.15.58.131 --port 9000
                     Le fichier principal hermes-api.service conserve
                     --host 127.0.0.1 (valeur de développement). Pour
                     revenir en arrière, supprimer l'override et recharger
                     systemd (T21).

  Port ORS         : 8002 (surchargé via server.port: 8002 dans
                     ors-config.yml ; défaut ORS v9 = 8082)
  Contexte ORS     : /ors
  URL ORS          : http://10.15.58.131:8002/ors/v2/...
  URL contrôleur   : http://10.15.58.131:9000/api/v1/...

6.3 Routes — gestion des datasets

  POST   /api/v1/datasets
         Reçoit une bounding box (ou une liste de régions), lance la fusion
         Osmium, prépare le graphe ORS, renvoie un identifiant de dataset.
         Réponse : 202 Accepted + {id, status: "preparing"}

  GET    /api/v1/datasets
         Liste les datasets préparés (scan disque + manifest).
         Réponse : [{id, name, regions, created_at, size_bytes, status, ...}]

  GET    /api/v1/datasets/{id}
         Statut d'une préparation, avec la fin du log en cas d'échec.
         Réponse : manifest + last_log_tail si status=failed.

  DELETE /api/v1/datasets/{id}
         Stoppe l'instance associée si active, puis supprime le dossier
         du dataset (fichiers + manifest).
         Réponse : 204 No Content.

6.4 Routes — gestion des instances ORS

  POST   /api/v1/instances/{id}/start
         Démarre l'instance ORS correspondant à un dataset.

  POST   /api/v1/instances/{id}/stop
         Arrête l'instance ORS (libère la RAM).

  GET    /api/v1/instances
         Liste les instances actives (systemctl list-units ors@*).

6.5 Routes non prévues à ce jour

  POST /api/v1/analyze (post-traitement communes + tunnels) : non implémenté.
  Les communes et tunnels restent à la charge de l'app M1, ou seront
  déportés plus tard selon le protocole à définir (section 10, décision D3).

6.6 Technologie

  ✅ RÉSOLUE le 4 novembre 2026 — D5.

  Choix : Python 3 + FastAPI + uvicorn.

  Justification :
    - validation automatique (Pydantic) des payloads (bounding box, IDs) ;
    - documentation OpenAPI auto (/docs), pratique pour tester depuis M1 ;
    - async natif pour l'appel à ORS et le polling de santé ;
    - cohérence avec l'écosystème Python de M1 (gpxpy, Shapely) pour
      la phase 6.

  Alternatives écartées : Flask (moins de fonctionnalités), Node/Express
  (écosystème différent de M1).

  Déploiement :
    - code + venv sous /opt/hermes-api/ (root:root, 755)
    - service systemd hermes-api.service (voir 7.7.1)
    - bind : 10.15.58.131:9000 (IP ZeroTier) depuis la phase 3, via
      override systemd (voir 6.2 et T21)
    - dépendances : fastapi, uvicorn[standard], httpx, pydantic

6.7 Logs

  Système          : journalctl (systemd)

  Accès aux logs d'ORS par hermes-api (v1.2, point 3) :
    - hermes-api est ajouté au groupe systemd-journal (voir 2.3 et 7.7.1).
    - Il peut ainsi lire journalctl -u ors@<id> sans sudo.
    - Il NE DOIT PAS utiliser sudo journalctl : journalctl ouvre un pager
      (less) depuis lequel une évasion shell (!sh) donnerait un shell root.
    - Le groupe systemd-journal donne accès en lecture à tous les journaux
      systemd. Sur un serveur mono-usage comme hermes, ce compromis est
      acceptable.

  Préparations     : un fichier de log par préparation dans /srv/hermes/logs/,
                     avec rotation via logrotate (voir 7.7.3).
                     hermes-api écrit ces fichiers (RW via ReadWritePaths).
  Consultation     : GET /api/v1/datasets/{id} renvoie la fin du log en cas
                     d'échec ; le champ last_log_tail est exposé sur
                     GET /api/v1/datasets.

6.8 Contrat M1 ↔ ORS

  Le routage est fait directement par l'app M1 sur ORS. Le contrôleur
  n'intervient pas dans le routage.

  Appel M1 → ORS :

    POST http://10.15.58.131:8002/ors/v2/directions/{profile}/geojson
    Content-Type: application/json

    {
      "coordinates": [[lon1,lat1],[lon2,lat2],...],   // 2 à 50 waypoints
      "elevation": true,
      "instructions": true,
      "geometry_simplify": false
    }

  Paramètres :
    - coordinates      : 2 à 50 waypoints, routés dans l'ordre
    - elevation        : true → coordonnées 3D (lon, lat, ele)
    - instructions     : true → conserve segments et steps (guidage)
    - geometry_simplify: false → tous les points (pas de Douglas-Peucker)
    - Profils          : driving-car, cycling-regular, cycling-road

  Réponse exploitée par M1 :
    - features[0].geometry.coordinates          → [[lon, lat, ele], ...]
    - features[0].properties.ascent             → dénivelé positif (m)
    - features[0].properties.descent            → dénivelé négatif (m)
    - features[0].properties.summary.distance   → distance (m)
    - features[0].properties.summary.duration   → durée (s)
    - features[0].properties.segments[].steps[] → guidage (optionnel)

  Construction GPX côté M1 :
    ORS produit <rte>/<rtept> (route), pas <trk>/<trkpt> (trace).
    ORS n'émet aucun <wpt> nommé. M1 construit donc le GPX final :
      - <trk>/<trkseg>/<trkpt> générés depuis geometry.coordinates
      - <wpt> nommés injectés par M1 (M1 connaît les noms)
      - <time> dans <metadata> uniquement (date de génération ISO 8601 UTC)
      - Aucun <time> dans les <trkpt>

  Détail complet : ~/notes/hermes.md section 6.

6.9 Cycle de préparation d'un dataset (v1.2, point 2)

  Le contrôleur utilise le service systemd (ors@<id>), pas de lancement
  direct de java. Cycle :

    1. Si une instance ORS est active, hermes-api l'arrête :
       sudo /usr/bin/systemctl stop ors@<dataset-courant>

    2. hermes-api fusionne les .osm.pbf concernés via osmium merge
       et pointe ors-config.yml vers le PBF fusionné.

    3. hermes-api crée /srv/hermes/datasets/<id>/ avec :
         - ors-config.yml (server.port: 8002, 3 profils, chemins absolus)
         - graphs/ (vide → déclenche la reconstruction)
         - elevation_cache/ (vide)
         - manifest.json (status: "preparing", id, name, regions)
       Les dossiers héritent du groupe hermes-datasets (setgid + ACL,
       voir 7.6) et ORS doit pouvoir y écrire (voir 7.7.2).

    4. hermes-api démarre le service :
       sudo /usr/bin/systemctl start ors@<id>

    5. ORS construit le graphe ; hermes-api sonde
       GET http://127.0.0.1:8002/ors/v2/health toutes les 5 s
       jusqu'à {"status":"ready"}.

    6. Succès : status "ready" dans manifest.json.
       Échec (timeout, service sorti, log d'erreur) :
       status "failed" + last_log_tail dans manifest.json.

    7. L'instance reste active jusqu'à un stop explicite ou un autre
       POST /datasets (qui arrête l'instance courante).

  Timeout de build côté FastAPI : paramétrable, valeur par défaut 30 min
  (marge ×2–×3 sur les 698–708 s mesurés).

  Détection d'échec : hermes-api lit journalctl -u ors@<id> via le groupe
  systemd-journal (voir 6.7), sans sudo.

  Prérequis : osmium-tool installé.

================================================================================
7. SÉCURITÉ SYSTÈME
================================================================================

7.1 SSH

  Authentification : clés uniquement (pas de mot de passe)
  Port             : 22 (par défaut)
  root             : verrouillé, connexion SSH bloquée
  fail2ban         : non installé (SSH non exposé grâce à ZeroTier)
  Accès direct LAN : autorisé depuis le LAN
  Accès distant    : uniquement via ZeroTier

7.2 Pare-feu

  Aucun pare-feu local (ni ufw, ni nftables).
  Le LAN et le réseau ZeroTier font barrière.
  Recommandation : vérifier qu'aucun service n'écoute sur 0.0.0.0 par
  inadvertance ; les services doivent écouter sur l'interface ZeroTier
  (10.15.58.131) ou en 127.0.0.1 pour les appels internes.

7.3 Mises à jour

  Automatiques     : désactivées (unattended-upgrades non configuré)
  Justification    : serveur allumé uniquement à la demande
  Routine manuelle recommandée :
    - apt upgrade zerotier-one quelques fois par an (seule surface
      réellement exposée)
    - revue manuelle des paquets une fois par mois ou à chaque session de
      travail prolongée (OpenSSH, Java 17, PostgreSQL si installé)

7.4 Comptes

  root             : verrouillé
  Compte admin     : jmbaubet, sudo, SSH par clé
  Compte de service: ors (sans sudo, sans SSH),
                     hermes-api (sans sudo interactif — uniquement la
                     règle sudoers ciblée de 2.7, sans SSH)
  Groupes          : voir 2.3 (hermes-datasets, systemd-journal).

7.5 Clavier

  Clavier sans fil Mac appairé via bluetoothctl
  (agent KeyboardDisplay, Paired/Bonded/Trusted = yes)
  Ne fonctionne pas en veille S3.

7.6 Permissions sur /srv/hermes/ et sous-dossiers (v1.3)

  Problème : le contrôleur (hermes-api) doit créer les dossiers de datasets
  et y écrire ; le service ORS (ors) doit lire ces mêmes fichiers et écrire
  dans graphs/ et elevation_cache/ à l'intérieur de son propre dataset.
  Les deux services ne partagent pas de groupe principal.

  Solution : groupe dédié hermes-datasets, setgid sur les dossiers de
  travail, ACL par défaut pour les nouveaux objets, ACL de traversée sur
  le dossier parent, et isolation systemd (voir 7.7).

  Mise en place :

    # 1. Groupe partagé
    sudo groupadd --system hermes-datasets
    sudo usermod -aG hermes-datasets ors
    sudo usermod -aG hermes-datasets hermes-api

    # 2. Dossiers de travail : setgid + ACL par défaut
    for d in /srv/hermes/datasets /srv/hermes/logs; do
        sudo chgrp hermes-datasets "$d"
        sudo chmod 2770 "$d"
        sudo setfacl -m  g:hermes-datasets:rwX "$d"
        sudo setfacl -d -m g:hermes-datasets:rwX "$d"
    done

    # 3. PBF : lecture seule pour les deux services (setgid hérité)
    sudo chgrp hermes-datasets /srv/hermes/pbf
    sudo chmod 2750 /srv/hermes/pbf
    sudo sh -c 'chgrp hermes-datasets /srv/hermes/pbf/*.osm.pbf /srv/hermes/pbf/regions.json'
    sudo sh -c 'chmod 640 /srv/hermes/pbf/*.osm.pbf /srv/hermes/pbf/regions.json'

    # 4. Traversée du dossier parent (/srv/hermes reste 750 ors:ors,
    #    mais on ajoute une ACL x pour hermes-datasets)
    sudo setfacl -m g:hermes-datasets:x /srv/hermes

  Justification :
    - Groupe dédié : limite le périmètre aux sous-dossiers de travail.
      Le groupe ors est propriétaire d'ors.jar et pbf/ ; hermes-api ne
      doit pas y avoir accès en écriture (lecture seule pour pbf).
    - Setgid (2770 / 2750) : tout nouveau fichier ou sous-dossier hérite
      du groupe hermes-datasets, indépendamment du processus qui le crée.
    - ACL par défaut (rwX) : permissions déterministes sur les nouveaux
      fichiers, sans dépendre de l'umask du processus.
    - ACL de traversée (x sans r) sur /srv/hermes : indispensable pour
      que hermes-api puisse atteindre datasets/, logs/, pbf/ sans être
      membre du groupe ors et sans pouvoir lister le contenu de
      /srv/hermes.
    - X (majuscule) : droit d'exécution uniquement sur les répertoires,
      jamais sur les fichiers réguliers.

  Vérifications :
    sudo ls -ld /srv/hermes /srv/hermes/datasets /srv/hermes/pbf
    sudo getfacl /srv/hermes               # group:hermes-datasets:--x
    sudo getfacl /srv/hermes/datasets      # default:group:hermes-datasets:rwx
    sudo -u hermes-api test -r /srv/hermes/pbf/regions.json && echo OK

7.7 Durcissement systemd (v1.2, complété v1.3 et v1.4)

  Deux unités sont concernées : hermes-api.service et ors@.service
  (template). Les directives ci-dessous limitent le système de fichiers
  visible et inscriptible par chaque service.

7.7.1 hermes-api.service

  [Unit]
  Description=Hermes API Controller
  After=network.target
  Wants=network-online.target

  [Service]
  Type=simple
  User=hermes-api
  Group=hermes-api
  WorkingDirectory=/opt/hermes-api
  Environment="PYTHONDONTWRITEBYTECODE=1"
  Environment="HOME=/opt/hermes-api"
  ExecStart=/opt/hermes-api/venv/bin/uvicorn app.main:app \
            --host 127.0.0.1 --port 9000
  Restart=on-failure
  RestartSec=10

  # Durcissement
  ProtectSystem=strict
  ProtectHome=read-only
  PrivateTmp=yes
  ReadWritePaths=/srv/hermes/datasets /srv/hermes/logs /run/sudo /var/lib/sudo
  ProtectKernelTunables=yes
  ProtectKernelModules=yes
  ProtectControlGroups=yes
  RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
  RestrictNamespaces=yes
  LockPersonality=yes
  RestrictRealtime=yes
  SystemCallArchitectures=native

  [Install]
  WantedBy=multi-user.target

  Override (v1.4, phase 3) :
    /etc/systemd/system/hermes-api.service.d/override.conf
      [Service]
      ExecStart=
      ExecStart=/opt/hermes-api/venv/bin/uvicorn app.main:app \
                --host 10.15.58.131 --port 9000
    Le fichier principal conserve --host 127.0.0.1 ; l'override bascule
    l'écoute sur l'IP ZeroTier (T21). `ss -tlnp` confirme :
      LISTEN 10.15.58.131:9000 (uvicorn)
    Rollback : rm de l'override, systemctl daemon-reload,
    systemctl restart hermes-api.

  Notes (v1.3) :
    - ReadWritePaths inclut /run/sudo et /var/lib/sudo : sudo a besoin
      d'écrire ces répertoires pour fonctionner en service durci.
      Sans cela, les appels `sudo systemctl` échouent avec
      « unable to initialize policy plugin ».
    - Directives volontairement omises (et pourquoi) :
        * NoNewPrivileges=yes : incompatible avec sudo (bit setuid).
        * RestrictSUIDSGID=yes : même raison.
        * CapabilityBoundingSet= (vide) : même raison.
    - Impact : le périmètre d'écriture de hermes-api est limité à
      /srv/hermes/datasets, /srv/hermes/logs, /run/sudo, /var/lib/sudo.
      Une compromission ne permet pas d'écrire dans /etc, /usr, /opt,
      ni ailleurs.
    - Amélioration future possible : remplacer sudo par une règle polkit
      ciblant org.freedesktop.systemd1.manage-units sur les unités ors@*.
      Cela permettrait d'activer NoNewPrivileges=yes, RestrictSUIDSGID=yes
      et CapabilityBoundingSet= vide.

7.7.2 ors@.service (template)

  [Unit]
  Description=OpenRouteService (dataset %i)
  After=network.target

  [Service]
  Type=simple
  User=ors
  Group=ors
  WorkingDirectory=/srv/hermes/datasets/%i
  ExecStart=/usr/bin/java -Xmx3g -jar /srv/hermes/ors.jar \
            /srv/hermes/datasets/%i/ors-config.yml
  Restart=on-failure
  RestartSec=10

  # Durcissement
  NoNewPrivileges=yes
  ProtectSystem=strict
  ProtectHome=yes
  PrivateTmp=yes
  ReadWritePaths=/srv/hermes/datasets/%i/graphs \
                 /srv/hermes/datasets/%i/elevation_cache
  ProtectKernelTunables=yes
  ProtectKernelModules=yes
  ProtectControlGroups=yes
  RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
  RestrictNamespaces=yes
  LockPersonality=yes
  RestrictRealtime=yes
  RestrictSUIDSGID=yes
  SystemCallArchitectures=native
  CapabilityBoundingSet=

  [Install]
  WantedBy=multi-user.target

  Notes :
    - MemoryDenyWriteExecute laissé à no (défaut) — le JIT de la JVM
      a besoin de pages mémoire W+X.
    - ReadWritePaths : systemd crée les répertoires manquants, mais avec
      root:root. Il faut donc que hermes-api crée le dossier
      /srv/hermes/datasets/<id>/ avec graphs/ et elevation_cache/
      vides AVANT tout démarrage de ors@<id>, pour contrôler le
      propriétaire et le groupe.
    - Validation empirique (v1.3) : build complet test-paca en 707,885 s
      sous ce template (overhead ~10 s vs phase 1), routage identique
      bit à bit. Score systemd-analyze security : 3.7.
    - Test recommandé après application : build d'un dataset neuf
      (graphs/ vide), puis redémarrage simple (rechargement), puis
      une requête de routage avec elevation=true.

7.7.3 logrotate (v1.3)

  Fichier /etc/logrotate.d/hermes-api :

    /srv/hermes/logs/*.log {
        su hermes-api hermes-datasets
        weekly
        rotate 4
        compress
        delaycompress
        missingok
        notifempty
        create 0640 hermes-api hermes-datasets
    }

  Notes :
    - Directive `su` obligatoire : /srv/hermes/logs est en 2770 non-root,
      logrotate refuse par défaut (« insecure permissions ») et exige
      la directive `su` pour tourner sous un compte non-root.
    - Pas de bloc `postrotate` : le code Python ouvre et ferme le
      fichier de log à chaque écriture (append + close). Aucun reload
      du service n'est nécessaire après rotation.
    - Validation : sudo logrotate -d /etc/logrotate.d/hermes-api
      ne doit produire aucune ligne error: ou warning: (hors le message
      informatif de logrotate en mode debug).

================================================================================
8. VEILLE, RÉVEIL, DISPONIBILITÉ
================================================================================

8.1 Mode de veille

  Mode             : S3 (suspend to RAM)
  Consommation     : ~1,6 W en veille
  WoL              : fonctionnel sur eth0 uniquement (pas en S5)
  Réveil           : depuis la box FAI (déjà opérationnel)

8.2 Mise en veille automatique

  Mécanisme        : systemctl suspend déclenché après inactivité
  Délai            : à décider plus tard (section 10, décision D1)
  Détection        : à décider plus tard (section 10, décision D1)

8.3 Redémarrage après réveil

  ORS, le contrôleur et les autres services sont relancés par systemd.
  Temps de redémarrage attendu : quelques secondes pour le contrôleur,
  10 à 30 secondes pour ORS selon la taille du graphe chargé.
  Mesure réelle (provence-alpes-cote-dazur) : ~15 s après rename.

8.4 Contraintes connues

  - WoL ne fonctionne pas depuis S5 (extinction complète)
  - Le Bluetooth (clavier) ne fonctionne pas en S3
  - Un réveil depuis l'extérieur nécessite la box FAI ou un appareil
    du réseau ZeroTier toujours allumé

================================================================================
9. CONVENTIONS AVEC L'APP M1
================================================================================

9.1 URLs

  ORS              : http://10.15.58.131:8002/ors/v2/...
                     (port 8002 surchargé ; défaut ORS v9 = 8082)
  Contrôleur       : http://10.15.58.131:9000/api/v1/...
  Fallback         : aucune alternative à ce jour (fallback IP = mode
                     nominal). Voir D6 pour l'ajout éventuel d'un nom
                     DNS (http://hermes:9000/...).

  Rappel : l'IP ZeroTier de `hermes` (10.15.58.131) est stable tant que
  le nœud reste membre du réseau. Une réattribution manuelle serait
  possible mais non nécessaire en usage normal.

9.2 Cycle de vie d'un dataset ad hoc

  Voir 6.9 pour le détail (systemctl + polling de santé).

  En résumé :
    1. POST /api/v1/datasets avec bounding box ou liste de régions.
    2. Fusion osmium + création dossier + ors-config.yml + manifest +
       graphs/ vide, puis sudo /usr/bin/systemctl start ors@<id>.
    3. 202 Accepted + {id, status: "preparing"}.
    4. M1 interroge GET /api/v1/datasets/{id} jusqu'à status="ready"
       ou status="failed" (avec last_log_tail pour diagnostic).
    5. POST /api/v1/instances/{id}/start pour charger le dataset, puis
       utiliser ORS avec ce dataset.
    6. Dataset persistant jusqu'à DELETE /api/v1/datasets/{id}.

  Note REBUILD_GRAPHS : cette clé est spécifique au déploiement Docker.
  En mode ors.jar, la reconstruction est déclenchée par un dossier
  graphs/ vide. Si graphs/ contient des fichiers, ORS recharge le graphe.

9.3 Format des manifest.json

  Voir 5.8. Champs : id (slug), name (affichage), regions, created_at,
  status, size_bytes, ors_version, last_log_tail.

9.4 Post-traitement (communes, tunnels)

  Non défini à ce jour. Deux pistes documentées :
    - Reste côté M1 : l'app M1 reçoit les osmid d'ORS, croise avec ses
      propres données (PostGIS local ou Shapely).
    - Déporté sur hermes : un endpoint POST /api/v1/analyze reçoit une
      trace GPX, renvoie communes + tunnels.
  Décision et protocole à figer plus tard (section 10, décision D3).

================================================================================
10. DÉCISIONS DIFFÉRÉES
================================================================================

D1. Détection d'inactivité (délai + méthode)

  Options délai :
    - 20 min (comme dans le Doc 1)
    - 30 min (compromis raisonnable)
    - 1 h (économise l'énergie, pénalise les reprises)

  Options détection :
    - ActiveConnection sur le port 8002 (ORS seul)
    - ActiveConnection sur 8002 + 9000 (ORS + contrôleur)
    - Script personnalisé + timer systemd (vérifie connexions, logs,
      éventuellement requêtes récentes)

  Quand trancher : à la mise en place de la veille automatique (phase 4).

D2. Source d'élévation

  Options :
    - SRTM seul (défaut ORS, téléchargement automatique, ~700 Mo/région
      mesuré pour PACA)
    - Copernicus GLO-30 (30 m homogène, ~6 Go, meilleur en montagne,
      téléchargement manuel)
    - Hybride selon la région

  Décision actuelle : SRTM retenu pour l'instant (chaîne validée).
  Critère de bascule : comparaison SRTM vs Copernicus sur une trace de
  référence connue (col alpin avec altitudes IGN).

  Quand trancher : après validation complète de la chaîne ORS.

D3. Pipeline GPX (map-matching, communes, tunnels)

  Map-matching :
    - ORS /match (HMM local)
    - map-matching-2 (outil local séparé)
    - gpxpy + Overpass (artisanal)

  Communes :
    - PostGIS (ST_Intersection, robuste)
    - Shapely (Python pur, plus léger)
    - QGIS (manuel)

  Tunnels (croisement osmid ORS ↔ ways tunnel=yes) :
    - PostGIS (table des ways + jointure sur osmid)
    - Shapely (GeoJSON + croisement géométrique)
    - Script Python simple (dictionnaire osmid → booléen)

  Recommandation non figée : si PostGIS est retenu pour les communes,
  l'utiliser aussi pour les tunnels (une seule base, une seule sauvegarde).

  Quand trancher : au moment de développer le pipeline GPX côté M1.

D4. Statut PostGIS

  Options :
    - Installé et actif en permanence
    - Installé mais arrêté par défaut (démarré pour les traitements batch)
    - Non installé pour l'instant

  Impact RAM : ~1–2 Go en service, ~100–200 Mo au repos.

  Quand trancher : après D3.

D5. Technologie du contrôleur API

  ✅ RÉSOLUE le 4 novembre 2026.

  Choix : Python 3 + FastAPI + uvicorn.

  Justification détaillée en 6.6. Alternatives écartées : Flask,
  Node/Express.

D6. DNS ZeroTier sur Linux

  Statut (v1.4) : ⚠️ DIFFÉRÉE — fallback IP retenu pour l'instant (T22).

  Problème : le DNS managé ZeroTier n'est pas natif sur Linux. Le support
  officiel ne couvre que Windows, macOS, Android et iOS. Sur Linux, une
  brique supplémentaire est nécessaire pour résoudre un nom
  (http://hermes:9000/...) au lieu d'utiliser l'IP ZeroTier.

  Options (inchangées, pour mémoire) :
    - zeronsd (serveur DNS pour le réseau ZeroTier, officiel mais beta)
    - zerotier-systemd-manager (configure le DNS par interface via
      systemd-resolved ; nécessite systemd-networkd actif)
    - zerotier-resolved (script Python qui pousse les serveurs DNS
      configurés dans Central vers resolvectl)
    - Fallback IP ZeroTier directe (pas de DNS, mais adresse explicite)

  Décision actuelle : fallback IP directe. L'accès distant fonctionne
  en `http://10.15.58.131:8002` (ORS) et `http://10.15.58.131:9000`
  (contrôleur). Validé en phase 3, y compris en 4G via hotspot iPhone
  (avec « Maximize Compatibility »).

  Critère de réévaluation : si l'usage de l'IP dans les URLs devient
  contraignant pour l'app M1 ou pour les tests manuels, réévaluer
  zeronsd (piste la plus solide pour un serveur, malgré son statut beta)
  ou zerotier-systemd-manager.

  Quand trancher : en phase 4 ou 5, avec le recul de l'usage.

D7. Critère de rétention des .osm.pbf

  Politique retenue : hybride (conservés pour régions actives, supprimés
  pour les autres).
  Critère « région active » à définir :
    - Avoir un dataset préparé
    - Avoir été utilisée dans les N derniers jours (90 ? 180 ?)
    - Les deux

  Quand trancher : après quelques mois d'usage, en fonction de la taille
  réelle des régions conservées.

================================================================================
11. PLAN D'INSTALLATION
================================================================================

Phase 0 — Socle système ✅ RÉALISÉE
  [x] Compte de service ors
  [x] Propriété /srv/hermes/
  [x] mbpfan
  [x] Swap / swappiness
  [x] Clavier Bluetooth
  [x] Wrappers shutdown/poweroff/halt
  [x] secure_path
  [x] ~/notes/hermes.md (sous jmbaubet)

Phase 1 — Java et ORS ✅ RÉALISÉE
  [x] Installer Java 17 (openjdk-17-jre-headless) — 17.0.20.1
  [x] Télécharger ors.jar (v9.9.0)
  [x] Créer /srv/hermes/pbf/ et /srv/hermes/datasets/
  [x] Télécharger paca.osm.pbf (374 Mo)
  [x] Créer ors-config.yml (avec server.port: 8002)
  [x] Créer ors@paca.service
  [x] Préparer le dataset PACA (build 698 s, graphs/ 922 Mo)
  [x] Vérifier que graphs/ est peuplé (REBUILD_GRAPHS sans objet)
  [x] Tester une requête de routage (driving-car, cycling-road)
  [x] Vérifier l'altimétrie (elevation: true)
  [x] Health check (/ors/v2/health → {"status":"ready"})

Phase 2 — Contrôleur API ✅ RÉALISÉE (5 nov. 2026)
  [x] Choisir la technologie : FastAPI (D5 résolue)
  [x] Installer osmium-tool, acl, python3-venv
  [x] Créer le compte hermes-api
  [x] Créer le groupe hermes-datasets ; y ajouter ors et hermes-api
  [x] Ajouter hermes-api au groupe systemd-journal
  [x] Appliquer setgid + ACL par défaut sur /srv/hermes/datasets + logs
  [x] Ajouter ACL x sur /srv/hermes (traversée seule)
  [x] Appliquer permissions pbf/ (2750 + 640 hermes-datasets)
  [x] Règle sudoers restrictive (/usr/bin/systemctl)
  [x] Squelette FastAPI : GET /datasets, GET /datasets/{id}, GET /instances
  [x] Patch défensif PermissionError (list_datasets, get_dataset)
  [x] POST /datasets : fusion + création + systemctl start + polling
  [x] DELETE /datasets/{id} (arrêt service + suppression)
  [x] POST /instances/{id}/start et /stop
  [x] Durcissement hermes-api.service (+ /run/sudo, /var/lib/sudo)
  [x] Durcissement ors@.service (template)
  [x] Test build test-paca (707,885 s, status=ready)
  [x] Test routage post-build (ascent 2033.0, descent 1863.0)
  [x] Test DELETE test-paca (HTTP 204, dossier supprimé)
  [x] logrotate avec directive su (aucune erreur)
  [x] Rename paca → provence-alpes-cote-dazur
  [x] Bascule sur template durci (score 3.7, routage inchangé)
  [x] Bind 127.0.0.1 : fait. Bascule ZeroTier : réalisée en phase 3 (2.14 close)

Phase 3 — ZeroTier et accès distant ✅ RÉALISÉE (5 nov. 2026)
  [x] Installer ZeroTier sur hermes (v1.16.2, adresse c3576faa43)
  [x] Créer le réseau (08752e18b13fb847), autoriser hermes, Mac M1, PC Windows
  [x] Vérifier ping inter-appareils (LAN et 4G)
  [x] Accès ORS validé depuis les 3 appareils (http://10.15.58.131:8002)
  [x] Basculer le bind de hermes-api sur 10.15.58.131:9000 (override systemd)
  [x] Tester l'accès contrôleur depuis Mac M1 / PC Windows
  [x] Tester l'accès 4G via hotspot iPhone (« Maximize Compatibility »)
  [x] Documenter les URLs et identifiants dans ~/notes/hermes.md (v1.3)
  [ ] Brique DNS (D6) : différée, fallback IP retenu (T22)

Phase 4 — Veille et WoL ⏸️ À FAIRE
  [ ] Configurer systemctl suspend après inactivité (voir D1)
  [ ] Tester le réveil depuis la box FAI
  [ ] Vérifier le redémarrage automatique des services après réveil

Phase 5 — Tests de charge et validation ⏸️ À FAIRE
  [ ] Test mémoire au repos
  [ ] Test mémoire avec ORS chargé
  [ ] Test dataset ad hoc multi-régions (fusion PACA + Italie Nord)
  [ ] Test cycle complet depuis l'app M1

Phase 6 — Post-traitement (si décidé) ⏸️ À FAIRE
  [ ] Trancher D3 (pipeline GPX) et D4 (PostGIS)
  [ ] Implémenter le protocole avec l'app M1
  [ ] Tester sur une trace GPX réelle (PACA, ~140 km)

================================================================================
12. ANNEXES
================================================================================

A. Commandes utiles

  Démarrer ORS (exemple sur provence-alpes-cote-dazur) :
    sudo /usr/bin/systemctl start ors@provence-alpes-cote-dazur.service

  Arrêter ORS :
    sudo /usr/bin/systemctl stop ors@provence-alpes-cote-dazur.service

  Statut :
    systemctl status ors@provence-alpes-cote-dazur.service --no-pager

  Vérifier l'écoute :
    sudo ss -tlnp | grep 8002
    sudo ss -tlnp | grep 9000
    # attendu : 10.15.58.131:8002 et 10.15.58.131:9000

  Health check (local) :
    curl -s http://127.0.0.1:8002/ors/v2/health

  Health check (ZeroTier, depuis Mac M1 / PC Windows) :
    curl -s http://10.15.58.131:8002/ors/v2/health

  Routage de test (cycling-road, GeoJSON, avec altimétrie) :
    curl -s http://10.15.58.131:8002/ors/v2/directions/cycling-road/geojson \
         -H 'Content-Type: application/json' \
         -d '{"coordinates":[[5.42,43.61],[5.20,43.95]],"elevation":true}'

  Map-matching :
    curl -s http://10.15.58.131:8002/ors/v2/match/cycling-road \
         -H 'Content-Type: application/json' \
         -d '{"coordinates":[[5.42,43.61],[5.44,43.62]],"elevation":true}'

  Extraction des tunnels d'une région :
    osmium tags-filter /srv/hermes/pbf/provence-alpes-cote-dazur.osm.pbf \
         w/tunnel=yes -o /tmp/tunnels.osm.pbf

  Lister les datasets (scan disque) :
    ls -1 /srv/hermes/datasets/

  Logs d'une préparation :
    tail -n 100 /srv/hermes/logs/<dataset>.log

  ZeroTier :
    zerotier-cli info
    zerotier-cli listnetworks
    zerotier-cli peers
    sudo systemctl status zerotier-one
    sudo journalctl -u zerotier-one -n 50 --no-pager
    # Rejoindre un réseau :
    sudo zerotier-cli join <NETWORK_ID>
    # Quitter un réseau :
    sudo zerotier-cli leave <NETWORK_ID>

  Mémoire :
    free -h
    sudo du -sh /srv/hermes/datasets/provence-alpes-cote-dazur/graphs/ \
                /srv/hermes/datasets/provence-alpes-cote-dazur/elevation_cache/

  Permissions datasets :
    sudo groupadd --system hermes-datasets
    sudo usermod -aG hermes-datasets ors
    sudo usermod -aG hermes-datasets hermes-api
    sudo chgrp hermes-datasets /srv/hermes/datasets
    sudo chmod 2770 /srv/hermes/datasets
    sudo setfacl -m  g:hermes-datasets:rwX /srv/hermes/datasets
    sudo setfacl -d -m g:hermes-datasets:rwX /srv/hermes/datasets
    sudo setfacl -m g:hermes-datasets:x /srv/hermes

  Ajouter hermes-api au groupe systemd-journal :
    sudo usermod -aG systemd-journal hermes-api
    # redémarrer hermes-api.service pour prise en compte

  Vérifier les ACL :
    sudo getfacl /srv/hermes /srv/hermes/datasets /srv/hermes/pbf

  Vérifier le durcissement systemd :
    systemd-analyze security hermes-api.service
    systemd-analyze security ors@provence-alpes-cote-dazur.service

  Tester l'API (local) :
    curl -s http://127.0.0.1:9000/api/v1/datasets
    curl -s http://127.0.0.1:9000/api/v1/instances
    curl -s http://127.0.0.1:9000/api/v1/datasets/provence-alpes-cote-dazur

  Tester l'API (ZeroTier, depuis Mac M1 / PC Windows) :
    curl -s http://10.15.58.131:9000/api/v1/datasets
    curl -s http://10.15.58.131:9000/api/v1/instances
    curl -s http://10.15.58.131:9000/api/v1/datasets/provence-alpes-cote-dazur

  Override systemd (bind contrôleur) :
    sudo cat /etc/systemd/system/hermes-api.service.d/override.conf
    sudo SYSTEMD_EDITOR=vi systemctl edit hermes-api.service
    # Rollback : rm de l'override, daemon-reload, restart

  Logrotate (test) :
    sudo logrotate -d /etc/logrotate.d/hermes-api

B. Checklist de préparation d'un dataset régional

  [ ] Le .osm.pbf source est présent dans /srv/hermes/pbf/
      (640 hermes-datasets, propriétaire ors ou hermes-api)
  [ ] La clé correspondante existe dans regions.json
  [ ] L'instance ORS en cours est arrêtée
  [ ] graphs/ est vide (déclenche la reconstruction)
  [ ] Lancement, surveillance du log jusqu'à "Finished building" ou
      équivalent
  [ ] Redémarrage de l'instance
  [ ] Test de routage simple
  [ ] Test d'altimétrie (elevation: true)

C. Checklist de préparation d'un dataset ad hoc

  [ ] Bounding box ou liste de régions reçue via POST /api/v1/datasets
  [ ] Identification des régions intersectées (regions.json)
  [ ] Arrêt de l'instance ORS en cours
  [ ] Fusion Osmium des .osm.pbf concernés
  [ ] Création du dossier /srv/hermes/datasets/<id>/
      (hérite hermes-datasets grâce au setgid)
  [ ] Écriture du manifest.json (id, name, regions, status: preparing)
  [ ] graphs/ et elevation_cache/ vides (déclenchent la reconstruction)
  [ ] systemctl start ors@<id>
  [ ] Polling health jusqu'à ready
  [ ] Statut mis à jour à "ready" dans le manifest
  [ ] L'app M1 peut démarrer l'instance et router

D. Glossaire

  ORS       OpenRouteService, moteur de routage
  PBF       Protocolbuffer Binary Format, format OSM compressé
  Osmium    Outil CLI de manipulation des fichiers OSM
  ZeroTier  Réseau mesh privé (overlay WireGuard)
  WoL       Wake-on-LAN, réveil par magic packet
  S3        État de veille « suspend to RAM »
  S5        État d'extinction complète
  HMM       Hidden Markov Model, algorithme de map-matching
  MNT       Modèle Numérique de Terrain (élévation)
  SRTM      Shuttle Radar Topography Mission (source d'élévation)
  CH        Contraction Hierarchies (index de routage)
  LM        Landmarks (index de routage)
  ACL       Access Control List (permissions étendues POSIX)
  polkit    Framework d'autorisation système (alternative à sudo)

================================================================================
13. DÉCISIONS TECHNIQUES PRISES
================================================================================

T1. Port ORS = 8002
    server.port: 8002 dans ors-config.yml (défaut ORS v9 = 8082).

T2. REBUILD_GRAPHS sans objet en mode ors.jar
    Reconstruction déclenchée par un graphs/ vide, rechargement sinon.

T3. Contrat M1 ↔ ORS basé sur GeoJSON
    ORS produit <rte>/<rtept> et aucun <wpt> nommé. M1 appelle /geojson
    et construit elle-même le GPX final.

T4. Construction GPX côté M1
    <trk>/<trkseg>/<trkpt> générés depuis geometry.coordinates.

T5. Timestamps
    <time> dans <metadata> uniquement (ISO 8601 UTC). Aucun <time>
    dans les <trkpt>.

T6. Waypoints intermédiaires supportés
    coordinates accepte 2 à 50 points, routés dans l'ordre.

T7. instructions=true + geometry_simplify=false
    Conserve segments et steps (guidage optionnel), tous les points.

T8. ~/notes/hermes.md sous jmbaubet
    Chemin /home/jmbaubet/notes/hermes.md, 600, dossier 700.

T9. Technologie du contrôleur API = Python + FastAPI + uvicorn
    Déploiement sous /opt/hermes-api/ (code + venv).

T10. Préparation d'un dataset via systemctl start + polling santé
     Le contrôleur utilise `sudo /usr/bin/systemctl start ors@<id>`
     puis sonde /ors/v2/health. Compatible avec la règle sudoers ciblée,
     bénéficie de la supervision systemd.

T11. Accès aux logs via le groupe systemd-journal
     hermes-api est membre du groupe. Pas de `sudo journalctl` (évite
     le pager et l'évasion `!sh`). Périmètre : lecture de tous les
     journaux systemd (acceptable sur serveur mono-usage).

T12. Permissions datasets = groupe dédié hermes-datasets
     setgid (2770) sur /srv/hermes/datasets et /srv/hermes/logs,
     ACL par défaut g:hermes-datasets:rwX. ors et hermes-api membres.
     Aucun sudo sur les datasets.

T13. Durcissement systemd des services hermes
     ProtectSystem=strict + ReadWritePaths ciblés sur hermes-api.service
     et ors@.service. NoNewPrivileges et RestrictSUIDSGID omis sur
     hermes-api (incompatibles avec sudo). Piste future : polkit.

T14. Convention de nommage (v1.3)
     ID technique ASCII (slug, minuscules, tirets, sans accent ni
     apostrophe) pour dossier, unité systemd, clé regions.json, champ
     `id` du manifest. Nom d'affichage (accents, apostrophes) dans le
     champ `name` du manifest.

T15. ACL `g:hermes-datasets:x` sur /srv/hermes (v1.3)
     Traversée seule (pas de listage). Indispensable pour que
     hermes-api atteigne datasets/, logs/, pbf/ sans être membre du
     groupe ors.

T16. Permissions pbf/ (v1.3)
     chgrp hermes-datasets, chmod 2750 sur le dossier ; fichiers
     .osm.pbf et regions.json en 640 hermes-datasets. ORS et hermes-api
     y accèdent en lecture.

T17. Patch défensif contrôleur (v1.3)
     `list_datasets` et `get_dataset` attrapent PermissionError
     (retour [] ou HTTP 403) au lieu de laisser remonter une 500.

T18. logrotate avec directive `su hermes-api hermes-datasets` (v1.3)
     Obligatoire car /srv/hermes/logs est en 2770 (non-root). Bloc
     `postrotate` supprimé (le code Python ouvre/ferme le log à
     chaque écriture).

T19. Bascule paca sur le template durci (v1.3)
     Suppression de l'override /etc/systemd/system/ors@paca.service et
     bascule sur ors@.service (template durci). Validé empiriquement
     sur test-paca avant la bascule. Backup dans /root/hermes-paca-backup/.

T20. Chemin systemctl (v1.3)
     /usr/bin/systemctl (et non /bin/systemctl) partout. /bin est un
     symlink sur Ubuntu 24.04 et un écart de chemin ferait échouer la
     règle sudoers.

T21. Bind du contrôleur via override systemd (v1.4)
     Le fichier principal hermes-api.service conserve
     `--host 127.0.0.1` (valeur de développement). L'écoute sur l'IP
     ZeroTier (10.15.58.131) est obtenue par un override dans
     /etc/systemd/system/hermes-api.service.d/override.conf :
       [Service]
       ExecStart=
       ExecStart=/opt/hermes-api/venv/bin/uvicorn app.main:app \
                 --host 10.15.58.131 --port 9000
     Avantages : préserve la commande d'origine, rollback trivial
     (rm de l'override + daemon-reload + restart). Validé en phase 3
     (ss -tlnp → LISTEN 10.15.58.131:9000).

T22. Fallback IP retenu pour D6 (v1.4)
     Aucune brique DNS installée en phase 3. L'app M1 et les tests
     manuels utilisent l'IP ZeroTier directe de `hermes`
     (10.15.58.131). D6 reste ouverte ; réévaluation possible en
     phase 4 ou 5 si l'usage du nom devient contraignant. Options
     documentées : zeronsd (officiel mais beta), zerotier-systemd-manager
     (nécessite systemd-networkd), zerotier-resolved (script Python),
     fallback IP (état actuel).

================================================================================
FIN DU DOCUMENT
Version 1.4 — 5 novembre 2026
À ajuster après chaque phase d'installation selon les mesures réelles.
================================================================================