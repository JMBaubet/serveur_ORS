================================================================================
RÉFÉRENCE TECHNIQUE — SERVEUR `hermes`
Serveur OSM local, Mac mini 2012 — Ubuntu 24.04.5, ORS natif, sans Docker
Version 1.2 — 4 novembre 2026
================================================================================

Ce document est la référence unique pour l'installation et la configuration
du serveur `hermes`. Il consolide les décisions prises après comparaison de la
recommandation initiale (Doc 1) et du point d'avancement (Doc 2). Il remplace
les deux documents précédents sur les points qu'il couvre.

Changements v1.2 (par rapport à v1.1) :
  - D5 tranchée : Python 3 + FastAPI + uvicorn.
  - Phase 2, point 2 confirmé : préparation d'un dataset via
    `systemctl start ors@<id>` + polling de santé (compatible avec la règle
    sudoers existante).
  - Phase 2, point 3 tranché : `hermes-api` ajouté au groupe `systemd-journal`
    pour la lecture des logs sans sudo (pas de `sudo journalctl`).
  - Phase 2, point 5 tranché : groupe dédié `hermes-datasets`, setgid + ACL
    par défaut sur `/srv/hermes/datasets/`, durcissement systemd
    (`ProtectSystem=strict` + `ReadWritePaths` ciblés) sur `hermes-api.service`
    et `ors@.service`.
  - Nouvelles décisions techniques T9–T13.
  - Note sur polkit comme amélioration future (permettrait un durcissement
    plus strict de `hermes-api`).

Changements v1.1 : phase 1 réalisée (ORS v9.9.0, Java 17, graphe PACA construit),
port ORS = 8002, mesures réelles, contrat M1 ↔ ORS, décisions T1–T8.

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

2.2 Système d'exploitation

  OS               : Ubuntu 24.04.5 Server
  Interface        : aucune (pas d'environnement graphique)
  Partitionnement  : sans LVM
  Swap             : 8 Go, persisté via /etc/fstab
  Nom d'hôte       : hermes
  Java             : openjdk 17.0.20.1 (installé le 4 nov. 2026)
                     /usr/bin/java → /usr/lib/jvm/java-17-openjdk-amd64/bin/java

2.3 Comptes et groupes

  Compte admin     : jmbaubet, membre de sudo, accès SSH par clé
  Compte de service: ors (créé, phase 0), hermes-api (à créer, phase 2)
  root             : verrouillé, connexion SSH bloquée

  Groupes (v1.2) :
    ors                : groupe principal du compte ors
    hermes-api         : groupe principal du compte hermes-api
    hermes-datasets    : groupe partagé, membres ors + hermes-api,
                         propriétaire de /srv/hermes/datasets/ (setgid)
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

  Passerelle       : 192.168.1.254
  DNS              : 192.168.1.254 (primaire), 1.1.1.1 (secours)

  Pilote Wi-Fi     : firmware-b43-installer

3.2 Wake-on-LAN

  État             : fonctionnel sur eth0 (mode S3 uniquement, pas S5)
  Persistance      : service systemd wol.service, active ethtool -s eth0 wol g
  Réveil           : depuis la box FAI (déjà opérationnel)
  Limite           : le Bluetooth ne fonctionne pas en veille S3 et ne peut
                     pas réveiller hermes

3.3 Accès distant

  Solution retenue : ZeroTier seul
  Mode             : réseau privé, invitation manuelle des membres
  Authentification : aucune au niveau applicatif
                     (être membre du réseau ZeroTier suffit)
  Exposition       : aucune sur Internet
  Pas de Tailscale Funnel, pas de reverse proxy, pas d'ouverture de port

  Procédure d'invitation :
    1. Vous communiquez le Network ID ZeroTier à l'invité
    2. L'invité ajoute le réseau dans son client ZeroTier
    3. Vous autorisez son nœud dans le panneau ZeroTier Central
    4. Révocation : désautorisation du nœud dans le panneau

  Adressage :
    - Accès cible     : nom DNS ZeroTier (ex. http://hermes:9000/api/v1/...)
    - Accès de secours: IP ZeroTier directe (ex. http://10.147.x.x:9000/api/v1/...)

  Point de vigilance : le DNS managé ZeroTier n'est pas natif sur Linux.
  Une brique supplémentaire est nécessaire (voir section 10, décision D6).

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

  Mesures réelles (PACA, 4 nov. 2026) :
    - Tas Java après build          : 1,83 Go (sur -Xmx3g)
    - Répartition par profil        : car 234 Mo / cycling-regular 324 Mo
                                      / cycling-road 322 Mo (total 880 Mo)
    - Redémarrage (graphe existant) : ~30–60 s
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
  Régions de départ : PACA (fait), Nord-Ouest Italie, Suisse
                      (pour valider la chaîne sur des volumes contenus)
  Ajouts ultérieurs : possibles région par région, sans refonte
  Hors périmètre    : France entière, Espagne méditerranéenne, découpes
                      personnalisées — pourront être ajoutés plus tard

5.2 Arborescence

  /srv/hermes/
  ├── ors.jar                           # 87 Mo, ors:ors, 750
  ├── pbf/                              # .osm.pbf sources par région
  │   └── paca.osm.pbf                  # 374 Mo, ors:ors
  ├── datasets/                         # un dossier par dataset
  │   │                                 # chgrp hermes-datasets, 2770,
  │   │                                 # ACL par défaut (voir 7.6)
  │   └── paca/                         # dataset régional permanent
  │       ├── ors-config.yml            # 640 ors:ors
  │       ├── graphs/                   # 922 Mo (mesuré)
  │       ├── elevation_cache/          # 704 Mo (SRTM, mesuré)
  │       └── manifest.json             # à créer (phase 2)
  └── logs/                             # logs des préparations
                                        # RW pour hermes-api (voir 7.7)

5.3 Datasets régionaux

  Un dataset régional = un dossier dans /srv/hermes/datasets/ contenant
  un ors-config.yml, un graphe préparé et un cache d'élévation.
  Préparation : premier lancement avec graphs/ vide, puis redémarrages
  normaux (rechargement).

5.4 Datasets ad hoc

  Objectif         : traiter une trace traversant plusieurs régions en
                     fusionnant les .osm.pbf concernés en un dataset unique.
  Déclencheur      : auto depuis l'app M1 (à confirmer).
                     Les alternatives (script CLI, semi-auto) restent
                     documentées comme options de repli.
  Sélection        : bounding box définie par l'utilisateur via l'app M1.
  Cycle de vie     : persistant (conservé après traitement).
  Pendant la préparation : l'instance régionale en cours est arrêtée pour
                     libérer la RAM, puis redémarrée après.

5.5 Rétention des .osm.pbf sources

  Politique hybride :
    - Conservés pour les régions « actives » (dataset préparé ou utilisée
      dans les 90 derniers jours — critère à ajuster, décision D7)
    - Supprimés pour les autres (re-téléchargeables depuis Geofabrik)
  Un endpoint POST /pbf/cleanup (optionnel) pourra lister les candidats.

5.6 État persistant

  Pas de base d'état. Le contrôleur scanne /srv/hermes/datasets/ à chaque
  requête et lit un manifest.json par dataset pour les métadonnées
  (nom, régions fusionnées, date de préparation, statut, taille).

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
  dans le périmètre de la règle sudoers existante (2.3 du plan).

  Le cycle de préparation est détaillé en 6.9.

6.2 Port et préfixe

  Port contrôleur  : 9000
  Préfixe          : /api/v1
  Écoute           : interface ZeroTier uniquement (pas d'écoute publique)
                     En développement : 127.0.0.1 (bascule en phase 3)

  Port ORS         : 8002 (surchargé via server.port: 8002 dans
                     ors-config.yml ; défaut ORS v9 = 8082)
  Contexte ORS     : /ors
  URL ORS          : http://hermes:8002/ors/v2/...

6.3 Routes — gestion des datasets

  POST   /api/v1/datasets
         Reçoit une bounding box (ou une liste de régions), lance la fusion
         Osmium, prépare le graphe ORS, renvoie un identifiant de dataset.
         Réponse : 202 Accepted + {id, status: "preparing"}

  GET    /api/v1/datasets
         Liste les datasets préparés.
         Réponse : [{id, regions, created_at, size_bytes, status, last_log_tail}]

  GET    /api/v1/datasets/{id}
         Statut d'une préparation, avec la fin du log en cas d'échec.

  DELETE /api/v1/datasets/{id}
         Supprime un dataset persistant (fichiers + manifest).

6.4 Routes — gestion des instances ORS

  POST   /api/v1/instances/{id}/start
         Démarre l'instance ORS correspondant à un dataset.

  POST   /api/v1/instances/{id}/stop
         Arrête l'instance ORS (libère la RAM).

  GET    /api/v1/instances
         Liste les instances, leur statut, le dataset chargé.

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

  Déploiement prévu :
    - code + venv sous /opt/hermes-api/ (root:root, 755)
    - service systemd hermes-api.service (voir 7.7.1)
    - écoute 127.0.0.1:9000 en développement, bascule IP ZeroTier en
      phase 3 (étape 2.6)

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
                     avec rotation simple (logrotate).
                     hermes-api écrit ces fichiers (RW via ReadWritePaths).
  Consultation     : GET /api/v1/datasets/{id} renvoie la fin du log en cas
                     d'échec ; le champ last_log_tail peut être exposé sur
                     GET /api/v1/datasets.

6.8 Contrat M1 ↔ ORS

  Le routage est fait directement par l'app M1 sur ORS. Le contrôleur
  n'intervient pas dans le routage.

  Appel M1 → ORS :

    POST http://hermes:8002/ors/v2/directions/{profile}/geojson
    Content-Type: application/json

    {
      "coordinates": [[lon1,lat1],[lon2,lat2],...],   // 2 à 50 waypoints
      "elevation": true,
      "instructions": true,             // segments + steps conservés
      "geometry_simplify": false        // tous les points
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
  direct de java. Cela garantit la supervision et le confinement (voir 7.7.2).
  Cycle :

    1. Si une instance ORS est active, hermes-api l'arrête :
       sudo systemctl stop ors@<dataset-courant>

    2. hermes-api fusionne les .osm.pbf concernés via osmium merge
       (osmium-tool requis, à installer) et pointe ors-config.yml
       vers le PBF fusionné.

    3. hermes-api crée /srv/hermes/datasets/<id>/ avec :
         - ors-config.yml (server.port: 8002, 3 profils, chemins absolus)
         - graphs/ (vide → déclenche la reconstruction)
         - elevation_cache/ (vide)
         - manifest.json (status: "preparing")
       Les dossiers héritent du groupe hermes-datasets (setgid + ACL,
       voir 7.6) et ORS doit pouvoir y écrire (voir 7.7.2).

    4. hermes-api démarre le service :
       sudo systemctl start ors@<id>

    5. ORS construit le graphe ; hermes-api sonde
       GET http://127.0.0.1:8002/ors/v2/health toutes les 5 à 10 s
       jusqu'à {"status":"ready"}.

    6. Succès : status "ready" dans manifest.json.
       Échec (timeout, service sorti, log d'erreur) :
       status "failed" + last_log_tail dans manifest.json.

    7. L'instance reste active jusqu'à un stop explicite ou un autre
       POST /datasets (qui arrête l'instance courante).

  Timeout de build côté FastAPI : paramétrable, valeur par défaut 30 min
  (marge ×2–×3 sur les 698 s mesurés pour PACA).

  Détection d'échec : hermes-api lit journalctl -u ors@<id> via le groupe
  systemd-journal (voir 6.7), sans sudo.

  Prérequis : osmium-tool installé (apt install osmium-tool).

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
  ou en 127.0.0.1 pour les appels internes.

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
                     règle sudoers ciblée de 2.3, sans SSH)
  Groupes          : voir 2.3 (hermes-datasets, systemd-journal).

7.5 Clavier

  Clavier sans fil Mac appairé via bluetoothctl
  (agent KeyboardDisplay, Paired/Bonded/Trusted = yes)
  Ne fonctionne pas en veille S3.

7.6 Permissions sur /srv/hermes/datasets/ (v1.2, point 5)

  Problème : le contrôleur (hermes-api) doit créer les dossiers de datasets
  et y écrire (ors-config.yml, manifest.json, graphs/ vide avant build).
  Le service ORS (ors) doit lire ces mêmes fichiers et écrire dans
  graphs/ et elevation_cache/ à l'intérieur de son propre dataset.

  Principe : groupe dédié hermes-datasets, setgid, ACL par défaut, et
  isolation systemd. Aucun compte ne reçoit de droits sudo sur les
  datasets ; les droits se limitent au strict nécessaire.

  Mise en place :

    sudo groupadd --system hermes-datasets
    sudo usermod -aG hermes-datasets ors
    sudo usermod -aG hermes-datasets hermes-api
    sudo chgrp hermes-datasets /srv/hermes/datasets
    sudo chmod 2770 /srv/hermes/datasets
    sudo setfacl -d -m g:hermes-datasets:rwX /srv/hermes/datasets

  Justification :
    - Groupe dédié : limite le périmètre à /srv/hermes/datasets/. Le groupe
      ors est propriétaire d'ors.jar et pbf/ ; hermes-api ne doit pas y
      avoir accès.
    - Setgid (2770) : tout nouveau fichier ou sous-dossier dans datasets/
      hérite du groupe hermes-datasets, indépendamment du processus qui
      le crée.
    - ACL par défaut (rwX) : permissions déterministes sur les nouveaux
      fichiers, sans dépendre de l'umask du processus (hermes-api et ors
      peuvent avoir des umask différents).
    - X (majuscule) : droit d'exécution uniquement sur les répertoires,
      jamais sur les fichiers réguliers.

  Dataset existant (paca) : ses fichiers sont en ors:ors. Ils restent
  accessibles à ORS (propriétaire). Pour que hermes-api puisse aussi les
  lire/supprimer (GET/DELETE /datasets/paca), propager le groupe :

    sudo chgrp -R hermes-datasets /srv/hermes/datasets/paca
    sudo chmod -R g+rwX /srv/hermes/datasets/paca

  Alternative plus simple : ne pas toucher à paca tant que GET/DELETE
  ne s'appliquent qu'aux datasets ad hoc. hermes-api n'a besoin que
  d'écrire dans /srv/hermes/datasets/ (le parent) pour créer/supprimer
  de nouveaux datasets.

7.7 Durcissement systemd (v1.2, point 5)

  Deux unités sont concernées : hermes-api.service (nouveau) et
  ors@.service (modification de l'unité existante). Les directives
  ci-dessous limitent le système de fichiers visible et inscriptible
  par chaque service.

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
  ReadWritePaths=/srv/hermes/datasets /srv/hermes/logs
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

  Directives volontairement omises (et pourquoi) :
    - NoNewPrivileges=yes : incompatible avec sudo (le contrôleur
      utilise sudo systemctl via la règle sudoers). sudo repose sur le
      bit setuid, que NoNewPrivileges neutralise.
    - RestrictSUIDSGID=yes : même raison.
    - CapabilityBoundingSet= (vide) : même raison.

  Impact : le périmètre d'écriture de hermes-api est limité à
  /srv/hermes/datasets et /srv/hermes/logs. Une compromission ne permet
  pas d'écrire dans /etc, /usr, /opt, ni ailleurs.

  Amélioration future possible : remplacer sudo par une règle polkit
  ciblant org.freedesktop.systemd1.manage-units sur les unités ors@*.
  Cela permettrait d'activer NoNewPrivileges=yes, RestrictSUIDSGID=yes
  et CapabilityBoundingSet= vide, pour un durcissement maximal.

7.7.2 ors@.service (modification de l'unité existante)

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
    - MemoryDenyWriteExecute : laisser à no (défaut) — le JIT de la JVM
      a besoin de pages mémoire W+X.
    - ReadWritePaths : systemd crée les répertoires manquants, mais avec
      root:root. Il faut donc que hermes-api crée le dossier
      /srv/hermes/datasets/<id>/ (avec graphs/ et elevation_cache/
      vides) avant tout démarrage de ors@<id>, pour contrôler le
      propriétaire et le groupe.
    - ORS télécharge la SRTM au premier build ; PrivateTmp=yes suffit
      pour le répertoire temporaire de téléchargement.
    - Test recommandé après application : build d'un dataset neuf
      (graphs/ vide), puis redémarrage simple (rechargement), puis
      une requête de routage avec elevation=true.

  Avertissement : ces directives sont restrictives. Elles doivent être
  appliquées et testées unité par unité, en vérifiant qu'ORS démarre,
  construit et recharge correctement. En cas de régression, retirer la
  directive concernée et documenter dans ~/notes/hermes.md.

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
  Mesure réelle (PACA) : ~30–60 s.

8.4 Contraintes connues

  - WoL ne fonctionne pas depuis S5 (extinction complète)
  - Le Bluetooth (clavier) ne fonctionne pas en S3
  - Un réveil depuis l'extérieur nécessite la box FAI ou un appareil
    du réseau ZeroTier toujours allumé

================================================================================
9. CONVENTIONS AVEC L'APP M1
================================================================================

9.1 URLs

  ORS              : http://hermes:8002/ors/v2/...
                     (port 8002 surchargé ; défaut ORS v9 = 8082)
  Contrôleur       : http://hermes:9000/api/v1/...
  Fallback         : http://10.147.x.x:8002 et http://10.147.x.x:9000
                     (IP ZeroTier directe, si le DNS n'est pas disponible)

9.2 Cycle de vie d'un dataset ad hoc

  Voir 6.9 pour le détail (systemctl + polling de santé).

  En résumé :
    1. POST /api/v1/datasets avec bounding box ou liste de régions.
    2. Fusion osmium + création dossier + ors-config.yml + manifest +
       graphs/ vide, puis sudo systemctl start ors@<id>.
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

  Chaque dataset contient un manifest.json minimal :
    {
      "id": "ds-20261104-paca-italie",
      "regions": ["paca", "italie-nord"],
      "created_at": "2026-11-04T14:32:00Z",
      "status": "ready",
      "size_bytes": 1234567890,
      "ors_version": "9.9.0"
    }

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

  Problème : le DNS managé ZeroTier n'est pas natif sur Linux.
  Options :
    - zeronsd (serveur DNS pour le réseau ZeroTier)
    - zerotier-systemd-manager (configure le DNS par interface via
      systemd-resolved)
    - zerotier-resolved (script Python qui pousse les serveurs DNS
      configurés dans Central vers resolvectl)
    - Fallback IP ZeroTier directe (pas de DNS, mais adresse explicite)

  Quand trancher : après la mise en place du réseau ZeroTier (phase 3).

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
  [x] Vérifier que graphs/ est peuplé (1.7 reformulée : REBUILD_GRAPHS
      sans objet en mode ors.jar)
  [x] Tester une requête de routage (driving-car, cycling-road)
  [x] Vérifier l'altimétrie (elevation: true)
  [x] Health check (/ors/v2/health → {"status":"ready"})

Phase 2 — Contrôleur API ⏸️ EN COURS
  [x] Choisir la technologie : FastAPI (D5 résolue)
  [ ] Installer osmium-tool (prérequis)
  [ ] Créer le compte hermes-api
      (useradd --system --no-create-home --shell /usr/sbin/nologin)
  [ ] Créer le groupe hermes-datasets ; y ajouter ors et hermes-api
  [ ] Ajouter hermes-api au groupe systemd-journal
  [ ] Appliquer setgid + ACL par défaut sur /srv/hermes/datasets
      (voir 7.6)
  [ ] Règle sudoers restrictive (systemctl start/stop/status/restart ors@*)
      — chemin /usr/bin/systemctl (voir note ci-dessous)
  [ ] Squelette FastAPI : GET /datasets (scan disque), GET /datasets/{id}
  [ ] POST /datasets : fusion osmium + création dossier + ors-config.yml
      + manifest + graphs/ vide + systemctl start + polling santé (6.9)
  [ ] DELETE /datasets/{id}
  [ ] POST /instances/{id}/start et /stop, GET /instances
  [ ] Durcissement systemd : hermes-api.service (7.7.1)
  [ ] Durcissement systemd : ors@.service (7.7.2)
  [ ] Test build dataset neuf (graphs/ vide) via POST /datasets
  [ ] Test recharge (graphs/ existant) via systemctl restart
  [ ] logrotate pour /srv/hermes/logs/*.log
  [ ] Bind sur 127.0.0.1 puis bascule ZeroTier (phase 3, étape 2.6)

  Note chemin systemctl : sur Ubuntu 24.04, systemctl est à
  /usr/bin/systemctl (/bin → /usr/bin). La règle sudoers doit utiliser
  /usr/bin/systemctl pour correspondre exactement au chemin résolu, et
  FastAPI doit appeler subprocess.run(["/usr/bin/systemctl", ...]).
  Le plan v1.1 indiquait /bin/systemctl — à corriger.

Phase 3 — ZeroTier et accès distant ⏸️ À FAIRE
  [ ] Installer ZeroTier sur hermes
  [ ] Créer le réseau, autoriser hermes et vos appareils
  [ ] Choisir et installer la brique DNS (voir D6)
  [ ] Tester l'accès depuis 4G (ORS et contrôleur)
  [ ] Documenter les URLs dans ~/notes/hermes.md (Network ID, IP)
  [ ] Basculer le bind de hermes-api sur l'IP ZeroTier (2.6)

Phase 4 — Veille et WoL ⏸️ À FAIRE
  [ ] Configurer systemctl suspend après inactivité (voir D1)
  [ ] Tester le réveil depuis la box FAI
  [ ] Vérifier le redémarrage automatique des services après réveil

Phase 5 — Tests de charge et validation ⏸️ À FAIRE
  [ ] Test mémoire au repos
  [ ] Test mémoire avec ORS chargé
  [ ] Test dataset ad hoc (fusion PACA + Italie Nord)
  [ ] Test cycle complet depuis l'app M1

Phase 6 — Post-traitement (si décidé) ⏸️ À FAIRE
  [ ] Trancher D3 (pipeline GPX) et D4 (PostGIS)
  [ ] Implémenter le protocole avec l'app M1
  [ ] Tester sur une trace GPX réelle (PACA, ~140 km)

================================================================================
12. ANNEXES
================================================================================

A. Commandes utiles

  Démarrer ORS manuellement :
    sudo systemctl start ors@paca.service

  Arrêter ORS :
    sudo systemctl stop ors@paca.service

  Statut :
    systemctl status ors@paca.service --no-pager

  Vérifier l'écoute :
    sudo ss -tlnp | grep 8002

  Health check :
    curl -s http://127.0.0.1:8002/ors/v2/health

  Tester un routage vélo de route (GeoJSON) :
    curl -s http://127.0.0.1:8002/ors/v2/directions/cycling-road/geojson \
         -H 'Content-Type: application/json' \
         -d '{"coordinates":[[5.42,43.61],[5.20,43.95]],"elevation":true}'

  Tester un routage avec waypoints (GeoJSON) :
    curl -s http://127.0.0.1:8002/ors/v2/directions/cycling-road/geojson \
         -H 'Content-Type: application/json' \
         -d '{"coordinates":[[5.42,43.61],[5.30,43.80],[5.20,43.95]],
              "elevation":true,"instructions":true,"geometry_simplify":false}'

  Tester un map-matching :
    curl -s http://127.0.0.1:8002/ors/v2/match/cycling-road \
         -H 'Content-Type: application/json' \
         -d '{"coordinates":[[5.42,43.61],[5.44,43.62]],"elevation":true}'

  Extraire les tunnels d'une région :
    osmium tags-filter /srv/hermes/pbf/paca.osm.pbf \
         w/tunnel=yes -o /srv/hermes/datasets/paca/tunnels.osm.pbf

  Lister les datasets préparés (scan disque) :
    ls -1 /srv/hermes/datasets/

  Consulter les logs d'une préparation :
    tail -n 100 /srv/hermes/logs/<dataset>.log

  Vérifier l'état du réseau ZeroTier :
    zerotier-cli info
    zerotier-cli listnetworks

  Surveiller la mémoire :
    free -h
    sudo du -sh /srv/hermes/datasets/paca/graphs/ \
                /srv/hermes/datasets/paca/elevation_cache/

  (v1.2) Appliquer les permissions datasets :
    sudo groupadd --system hermes-datasets
    sudo usermod -aG hermes-datasets ors
    sudo usermod -aG hermes-datasets hermes-api
    sudo chgrp hermes-datasets /srv/hermes/datasets
    sudo chmod 2770 /srv/hermes/datasets
    sudo setfacl -d -m g:hermes-datasets:rwX /srv/hermes/datasets

  (v1.2) Ajouter hermes-api au groupe systemd-journal :
    sudo usermod -aG systemd-journal hermes-api
    # déconnexion/reconnexion de la session ou redémarrage du service
    # pour prise en compte

  (v1.2) Vérifier les ACL :
    getfacl /srv/hermes/datasets

  (v1.2) Vérifier le durcissement systemd :
    systemd-analyze security hermes-api.service
    systemd-analyze security ors@paca.service

B. Checklist de préparation d'un dataset régional

  [ ] Le .osm.pbf source est présent dans /srv/hermes/pbf/
  [ ] L'instance ORS en cours est arrêtée (systemctl stop ors@<dataset>)
  [ ] ors-config.yml contient server.port: 8002
  [ ] ors-config.yml contient les 3 profils (driving-car, cycling-regular,
      cycling-road)
  [ ] ors-config.yml pointe vers le bon .osm.pbf
  [ ] graphs/ est vide (déclenche la reconstruction)
  [ ] Lancement, surveillance du log jusqu'à "Graphs built successfully"
      ou équivalent
  [ ] Redémarrage de l'instance
  [ ] Test de routage simple
  [ ] Test d'altimétrie (elevation: true)

C. Checklist de préparation d'un dataset ad hoc

  [ ] Bounding box reçue via POST /api/v1/datasets
  [ ] Identification des régions intersectées
  [ ] Arrêt de l'instance ORS en cours
  [ ] Fusion Osmium des .osm.pbf concernés
  [ ] Création du dossier /srv/hermes/datasets/ds-<date>-<regions>/
      (hérite hermes-datasets grâce au setgid)
  [ ] Écriture du manifest.json
  [ ] graphs/ vide (déclenche la reconstruction)
  [ ] Build du graphe
  [ ] Statut mis à jour à "ready" dans le manifest
  [ ] L'app M1 peut démarrer l'instance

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
    Aligne ORS sur les URLs du plan et de M1.

T2. REBUILD_GRAPHS sans objet en mode ors.jar
    Clé spécifique au déploiement Docker. En natif, la reconstruction est
    déclenchée par un graphs/ vide. Si graphs/ contient des fichiers, ORS
    recharge le graphe.

T3. Contrat M1 ↔ ORS basé sur GeoJSON
    ORS produit <rte>/<rtept> (route) et aucun <wpt> nommé. M1 appelle
    /geojson et construit elle-même le GPX final.

T4. Construction GPX côté M1
    <trk>/<trkseg>/<trkpt> générés depuis geometry.coordinates.

T5. Timestamps
    <time> dans <metadata> uniquement (date de génération ISO 8601 UTC).
    Aucun <time> dans les <trkpt>.

T6. Waypoints intermédiaires supportés
    coordinates accepte 2 à 50 points, routés dans l'ordre.

T7. instructions=true + geometry_simplify=false
    Conserve segments et steps (guidage optionnel), tous les points de
    géométrie.

T8. ~/notes/hermes.md sous jmbaubet
    Chemin /home/jmbaubet/notes/hermes.md, 600, dossier 700.

T9. Technologie du contrôleur API = Python + FastAPI + uvicorn (v1.2)
    Résout D5. Déploiement sous /opt/hermes-api/ (code + venv).

T10. Préparation d'un dataset via systemctl start + polling santé (v1.2)
     Le contrôleur n'appelle pas java directement : il utilise
     `sudo systemctl start ors@<id>` puis sonde /ors/v2/health jusqu'à
     ready. Compatible avec la règle sudoers ciblée ; bénéficie de la
     supervision systemd (Restart, journald, isolation).

T11. Accès aux logs via le groupe systemd-journal (v1.2)
     hermes-api est membre du groupe systemd-journal. Pas de
     `sudo journalctl` (évite le pager et l'évasion `!sh`).
     Périmètre : lecture de tous les journaux systemd (acceptable sur
     serveur mono-usage).

T12. Permissions datasets = groupe dédié hermes-datasets (v1.2)
     setgid (2770) sur /srv/hermes/datasets/, ACL par défaut
     g:hermes-datasets:rwX. ors et hermes-api membres. Aucun sudo sur
     les datasets.

T13. Durcissement systemd des services hermes (v1.2)
     ProtectSystem=strict + ReadWritePaths ciblés sur hermes-api.service
     et ors@.service. Pour hermes-api, NoNewPrivileges et
     RestrictSUIDSGID omis (incompatibles avec sudo). Amélioration
     future : polkit pour permettre un durcissement maximal.

================================================================================
FIN DU DOCUMENT
Version 1.2 — 4 novembre 2026
À ajuster après chaque phase d'installation selon les mesures réelles.
================================================================================