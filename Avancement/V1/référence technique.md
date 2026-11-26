================================================================================
RÉFÉRENCE TECHNIQUE — SERVEUR `hermes`
Serveur OSM local, Mac mini 2012 — Ubuntu 24.04.5, ORS natif, sans Docker
Version 1.0 — 4 novembre 2026
================================================================================

Ce document est la référence unique pour l'installation et la configuration
du serveur `hermes`. Il consolide les décisions prises après comparaison de la
recommandation initiale (Doc 1)[[Serveur_OSM_local_MacMini2011_Recommandation ]]et du point d'avancement (Doc 2).[[Avancement]]. Il remplace
les deux documents précédents sur les points qu'il couvre.

Les décisions non tranchées à ce jour figurent en section 10 « Décisions
différées », avec pour chacune les options et leurs compromis. Elles ne
bloquent pas la phase d'installation.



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

2.3 Comptes

  Compte admin     : membre de sudo, accès SSH par clé
  Compte de service: dédié à ORS, sans sudo, sans accès SSH
  root             : verrouillé, connexion SSH bloquée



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
  Déploiement      : ors.jar + Java 17, natif, sans conteneur
  Alternative      : Valhalla — abandonné. Le choix d'ORS s'appuie sur son
                     altimétrie native (prioritaire), ses profils vélo
                     adaptés, et son endpoint /match pour le map-matching.

4.2 Profils activés

  driving-car      : automobile
  cycling-regular  : vélo générique (ville, promenade)
  cycling-road     : vélo de route (pneus fins, routes goudronnées)

  Note : cycling-regular et cycling-road partagent le même graphe vélo,
  donc le coût RAM supplémentaire est marginal par rapport à driving-car
  seul. Chacun ajoute en revanche du temps au premier REBUILD_GRAPHS.

4.3 Configuration mémoire

  -Xmx             : 3 Go par instance (plafond)
  Justification    : datasets régionaux contenus, 3 Go suffisent largement.
                     Laisse ~5 Go pour Ubuntu, le contrôleur et le cache.

  Une seule instance ORS active à la fois. Toute préparation de dataset
  (régional ou ad hoc) impose l'arrêt de l'instance en cours pour libérer
  la RAM.

4.4 Altimétrie

  Source par défaut : SRTM (téléchargement automatique par ORS au premier
                      REBUILD_GRAPHS, stockage dans elevation_cache/)
  Alternative       : Copernicus GLO-30 (~6 Go, précision homogène 30 m,
                      meilleur en montagne, téléchargement manuel)
  Décision          : à trancher plus tard (voir section 10, décision D2).
                      Démarrage avec SRTM pour valider la chaîne.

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
  Régions de départ : PACA, Nord-Ouest Italie, Suisse
                      (pour valider la chaîne sur des volumes contenus)
  Ajouts ultérieurs : possibles région par région, sans refonte
  Hors périmètre    : France entière, Espagne méditerranéenne, découpes
                      personnalisées — pourront être ajoutés plus tard

5.2 Arborescence

  /srv/hermes/
  ├── pbf/                              # .osm.pbf sources par région
  │   ├── paca.osm.pbf
  │   ├── italie-nord.osm.pbf
  │   └── suisse.osm.pbf
  ├── datasets/                         # un dossier par dataset
  │   ├── paca/                         # dataset régional permanent
  │   │   ├── ors-config.yml
  │   │   ├── manifest.json
  │   │   ├── graphs/
  │   │   ├── elevation_cache/
  │   │   └── source.osm.pbf            # lien ou copie du pbf source
  │   └── ds-20261104-paca-italie/      # dataset ad hoc persistant
  │       ├── ors-config.yml
  │       ├── manifest.json
  │       ├── graphs/
  │       ├── elevation_cache/
  │       └── source.osm.pbf            # fusion Osmium
  └── logs/                             # logs des préparations

5.3 Datasets régionaux

  Un dataset régional = un dossier dans /srv/hermes/datasets/ contenant
  un ors-config.yml, un graphe préparé et un cache d'élévation.
  Préparation : REBUILD_GRAPHS=True au premier lancement, puis False.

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

6.1 Rôle

  Petit service HTTP qui orchestre les datasets et les instances ORS.
  Il ne remplace pas ORS : il l'appelle en interne
  (http://127.0.0.1:8002) et exécute les commandes système (Osmium,
  Java, systemctl) que ORS ne sait pas faire.

6.2 Port et préfixe

  Port             : 9000
  Préfixe          : /api/v1
  Écoute           : interface ZeroTier uniquement (pas d'écoute publique)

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

  À décider plus tard (section 10, décision D5).
  Options documentées : FastAPI (Python), Flask (Python), Node/Express.

6.7 Logs

  Système          : journalctl (systemd)
  Préparations     : un fichier de log par préparation dans /srv/hermes/logs/,
                     avec rotation simple (logrotate)
  Consultation     : GET /api/v1/datasets/{id} renvoie la fin du log en cas
                     d'échec ; le champ last_log_tail peut être exposé sur
                     GET /api/v1/datasets.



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
  Compte admin     : sudo, SSH par clé
  Compte de service: sans sudo, sans SSH, dédié à ORS

7.5 Clavier

  Clavier sans fil Mac appairé via bluetoothctl
  (agent KeyboardDisplay, Paired/Bonded/Trusted = yes)
  Ne fonctionne pas en veille S3.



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
  Contrôleur       : http://hermes:9000/api/v1/...
  Fallback         : http://10.147.x.x:8002 et http://10.147.x.x:9000
                     (IP ZeroTier directe, si le DNS n'est pas disponible)

9.2 Cycle de vie d'un dataset ad hoc

  1. L'app M1 envoie POST /api/v1/datasets avec une bounding box
     (ou une liste de régions).
  2. Le contrôleur vérifie que l'instance ORS en cours est arrêtée,
     fusionne les .osm.pbf concernés via Osmium, prépare le graphe
     (REBUILD_GRAPHS=True), puis repasse en REBUILD_GRAPHS=False.
  3. Le contrôleur renvoie un identifiant (ex. ds-20261104-paca-italie)
     et un statut "preparing".
  4. L'app M1 interroge GET /api/v1/datasets/{id} jusqu'à status="ready"
     ou status="failed" (avec last_log_tail pour diagnostic).
  5. L'app M1 peut alors appeler POST /api/v1/instances/{id}/start
     pour charger le dataset, puis utiliser ORS avec ce dataset.
  6. Le dataset reste persistant jusqu'à DELETE /api/v1/datasets/{id}.

9.3 Format des manifest.json

  Chaque dataset contient un manifest.json minimal :
    {
      "id": "ds-20261104-paca-italie",
      "regions": ["paca", "italie-nord"],
      "created_at": "2026-11-04T14:32:00Z",
      "status": "ready",
      "size_bytes": 1234567890,
      "ors_version": "..."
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

  Quand trancher : à la mise en place de la veille automatique.

D2. Source d'élévation

  Options :
    - SRTM seul (défaut ORS, téléchargement automatique, ~1–2 Go/région)
    - Copernicus GLO-30 (30 m homogène, ~6 Go, meilleur en montagne,
      téléchargement manuel)
    - Hybride selon la région

  Critère de bascule : comparaison SRTM vs Copernicus sur une trace de
  référence connue (col alpin avec altitudes IGN).

  Quand trancher : après validation de la chaîne ORS sur PACA.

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

  Options :
    - Python + FastAPI (léger, validation automatique, async)
    - Python + Flask (plus simple, moins de fonctionnalités)
    - Node/Express (si vous préférez JavaScript)
    - Bash + mini-serveur HTTP (minimaliste, fragile)

  Critère : familiarité avec l'écosystème de l'app M1.

  Quand trancher : au démarrage du développement du contrôleur.

D6. DNS ZeroTier sur Linux

  Problème : le DNS managé ZeroTier n'est pas natif sur Linux.
  Options :
    - zeronsd (serveur DNS pour le réseau ZeroTier)
    - zerotier-systemd-manager (configure le DNS par interface via
      systemd-resolved)
    - zerotier-resolved (script Python qui pousse les serveurs DNS
      configurés dans Central vers resolvectl)
    - Fallback IP ZeroTier directe (pas de DNS, mais adresse explicite)

  Quand trancher : après la mise en place du réseau ZeroTier.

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

Les sections 1 à 3 sont déjà réalisées (système, réseau, ZeroTier à venir).
Les sections suivantes restent à exécuter.

Phase 1 — Java et ORS (déjà en cours)
  [ ] Installer Java 17 (openjdk-17-jre-headless)
  [ ] Télécharger ors.jar (dernière release stable)
  [ ] Créer /srv/hermes/pbf/ et /srv/hermes/datasets/
  [ ] Télécharger paca.osm.pbf depuis Geofabrik
  [ ] Préparer le dataset PACA avec REBUILD_GRAPHS=True
  [ ] Repasser REBUILD_GRAPHS=False
  [ ] Tester une requête de routage simple (driving-car, cycling-road)
  [ ] Vérifier l'altimétrie (elevation: true)

Phase 2 — Contrôleur API
  [ ] Choisir la technologie (voir D5)
  [ ] Implémenter les routes de la section 6.3 et 6.4
  [ ] Tester le scan disque sur GET /api/v1/datasets
  [ ] Tester POST /api/v1/datasets avec une fusion Osmium
  [ ] Vérifier l'arrêt/redémarrage de l'instance ORS

Phase 3 — ZeroTier et accès distant
  [ ] Installer ZeroTier sur hermes
  [ ] Créer le réseau, autoriser hermes et vos appareils
  [ ] Choisir et installer la brique DNS (voir D6)
  [ ] Tester l'accès depuis 4G (ORS et contrôleur)
  [ ] Documenter les URLs dans ~/notes/hermes.md

Phase 4 — Veille et WoL
  [ ] Configurer systemctl suspend après inactivité (voir D1)
  [ ] Tester le réveil depuis la box FAI
  [ ] Vérifier le redémarrage automatique des services après réveil

Phase 5 — Post-traitement (si décidé)
  [ ] Trancher D3 (pipeline GPX) et D4 (PostGIS)
  [ ] Implémenter le protocole avec l'app M1
  [ ] Tester sur une trace GPX réelle (PACA, ~140 km)



================================================================================
12. ANNEXES
================================================================================

A. Commandes utiles

  Démarrer ORS manuellement :
    java -Xmx3g -jar /srv/hermes/ors.jar \
         /srv/hermes/datasets/paca/ors-config.yml

  Vérifier le statut ORS :
    curl http://127.0.0.1:8002/ors/v2/health

  Tester un routage vélo de route :
    curl http://127.0.0.1:8002/ors/v2/directions/cycling-road/geojson \
         -H 'Content-Type: application/json' \
         -d '{"coordinates":[[5.42,43.61],[5.20,43.95]],"elevation":true}'

  Tester un map-matching :
    curl http://127.0.0.1:8002/ors/v2/match/cycling-road \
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

B. Checklist de préparation d'un dataset régional

  [ ] Le .osm.pbf source est présent dans /srv/hermes/pbf/
  [ ] L'instance ORS en cours est arrêtée (systemctl stop ors@<dataset>)
  [ ] ors-config.yml contient les 3 profils (driving-car, cycling-regular,
      cycling-road)
  [ ] ors-config.yml pointe vers le bon .osm.pbf
  [ ] REBUILD_GRAPHS=True
  [ ] Lancement, surveillance du log jusqu'à "Graphs built successfully"
  [ ] REBUILD_GRAPHS=False
  [ ] Redémarrage de l'instance
  [ ] Test de routage simple
  [ ] Test d'altimétrie (elevation: true)

C. Checklist de préparation d'un dataset ad hoc

  [ ] Bounding box reçue via POST /api/v1/datasets
  [ ] Identification des régions intersectées
  [ ] Arrêt de l'instance ORS en cours
  [ ] Fusion Osmium des .osm.pbf concernés
  [ ] Création du dossier /srv/hermes/datasets/ds-<date>-<regions>/
  [ ] Écriture du manifest.json
  [ ] Préparation REBUILD_GRAPHS=True
  [ ] Passage à REBUILD_GRAPHS=False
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



================================================================================
FIN DU DOCUMENT
Version 1.0 — 4 novembre 2026
À ajuster après chaque phase d'installation selon les mesures réelles.
================================================================================