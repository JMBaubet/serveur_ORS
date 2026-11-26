# Check-list de démarrage – Serveur Valhalla sur Mac mini 2012

## Phase 0 – Décisions et préparation

- [x] Confirmer le modèle exact du Mac mini (doit être mi-2012 pour bénéficier du Thunderbolt).
- [x] Décider du support de stockage pour les tests :
  
      - [x] Rester sur le HDD interne d'origine (gratuit, lent pour le build)
      - [ ] Acheter un SSD interne SATA (meilleure perf, nécessite démontage)
      - [ ] Acheter un boîtier SSD Thunderbolt 1 (bonne perf, plus cher, pas de démontage)
- [x] Vérifier la RAM installée ( 8 Go )
- [x] Vérifier la connexion Ethernet (indispensable pour le WoL et la stabilité).
- [ ] Sauvegarder toutes les données existantes du Mac mini (il sera réinitialisé).
- [x] Créer une clé USB bootable Ubuntu Server 24.04.5 LTS (via `dd` ou Etcher).
- [ ] Lister les régions prioritaires à couvrir (ex. PACA 100 km, Suisse 100 km, Nord Italie 100 km).

## Phase 1 – Installation du système

- [x] Démarrer sur la clé USB Ubuntu Server.
- [x] Installer Ubuntu Server 24.04.05 LTS en effaçant le disque.
  
      - [ ] Partitionner manuellement si SSD dédié aux données (ex. `/` sur SSD système, `/opt/valhalla-stack` sur SSD données).
- [x] Configurer le réseau en Ethernet (IP fixe locale recommandée).
- [ ] Créer un utilisateur non-root avec sudo.
- [x] Mettre à jour le système : `sudo apt update && sudo apt upgrade -y`.
- [x] Activer SSH (pour administration à distance) : `sudo apt install openssh-server`.
- [ ] Configurer le fuseau horaire et la locale.
- [ ] Vérifier la détection du disque et l'espace disponible : `lsblk` et `df -h`.

## Phase 2 – Installation des outils de base

- [ ] Installer les outils système essentiels :
  
      ```
      sudo apt install -y git cmake build-essential pkg-config \
        htop iotop nvme-cli smartmontools \
        python3 python3-pip python3-venv \
        curl wget unzip
      ```
- [ ] Installer `osmium-tool` : `sudo apt install -y osmium-tool`.
- [ ] Vérifier la version d'`osmium` : `osmium --version`.
- [ ] Installer `util-linux` (pour `rtcwake`) : `sudo apt install -y util-linux`.
- [ ] Créer l'arborescence cible :
  
      ```
      sudo mkdir -p /opt/valhalla-stack/{bin,config,orchestration,data/{pbf,elevation/srtm,extracts,gridpin},tiles,logs,scripts}
      sudo chown -R $USER:$USER /opt/valhalla-stack
      ```

## Phase 3 – Compilation de Valhalla

- [ ] Cloner le dépôt avec sous-modules :
  
      ```
      cd /opt/valhalla-stack
      git clone --recurse-submodules https://github.com/valhalla/valhalla.git src
      ```
- [ ] Installer les dépendances via le script officiel :
  
      ```
      cd src && ./scripts/install-linux-deps.sh
      ```
- [ ] Configurer avec CMake (options recommandées) :
  
      ```
      cmake -B build -DCMAKE_BUILD_TYPE=Release \
        -DENABLE_TESTS=OFF \
        -DENABLE_BENCHMARKS=OFF \
        -DENABLE_PYTHON_BINDINGS=OFF
      ```
- [ ] Compiler : `make -C build -j4` (4 threads max sur Mac mini 2011).
- [ ] Installer : `sudo make -C build install`.
- [ ] Vérifier : `valhalla_build_tiles --help` et `valhalla_service --help`.
- [ ] (Optionnel) Déplacer les binaires dans `/opt/valhalla-stack/bin` si l'installation système pose problème.

## Phase 4 – Récupération des données sources

- [ ] Télécharger les fichiers `.osm.pbf` depuis Geofabrik :
  
      - [ ] France : `https://download.geofabrik.de/europe/france-latest.osm.pbf`
      - [ ] Suisse : `https://download.geofabrik.de/europe/switzerland-latest.osm.pbf`
      - [ ] Italie nord (ou Italie entière) : `https://download.geofabrik.de/europe/italy-latest.osm.pbf`
- [ ] Placer les fichiers dans `/opt/valhalla-stack/data/pbf/`.
- [ ] Vérifier les hash SHA-256 fournis par Geofabrik.
- [ ] Télécharger les tuiles SRTM et les décompresser dans `/opt/valhalla-stack/data/elevation/srtm/` :
  
      - Source : `https://s3.amazonaws.com/elevation-tiles-prod/skadi/` (ou via le script de build de Valhalla).
- [ ] Vérifier que les tuiles SRTM sont bien présentes AVANT tout build.

## Phase 5 – Première construction de tuiles (test)

- [ ] Définir une petite zone test (ex. 20 km autour de chez vous) pour valider la chaîne.
- [ ] Extraire la zone avec `osmium` :
  
      ```
      osmium extract --bbox LEFT,BOTTOM,RIGHT,TOP \
        --strategy complete_ways \
        /opt/valhalla-stack/data/pbf/france-latest.osm.pbf \
        -o /opt/valhalla-stack/data/extracts/zone_test.osm.pbf \
        --overwrite
      ```
- [ ] Créer un fichier de configuration Valhalla minimal (JSON) pointant vers :
  
      - [ ] `mjolnir.tile_dir` = `/opt/valhalla-stack/tiles/zone_test/`
      - [ ] `mjolnir.elevation` = `/opt/valhalla-stack/data/elevation/srtm`
      - [ ] `mjolnir.max_concurrent_reader_users` = 4 (ou moins)
- [ ] Lancer le build :
  
      ```
      valhalla_build_tiles -c config/valhalla_test.json \
        /opt/valhalla-stack/data/extracts/zone_test.osm.pbf
      ```
- [ ] Surveiller la mémoire pendant le build : `watch -n 2 free -h` (aucun swap).
- [ ] Vérifier que le répertoire `tiles/zone_test/` contient bien des fichiers `.gph`.
- [ ] Lancer le service : `valhalla_service config/valhalla_test.json 8002`.
- [ ] Tester une requête de routage simple via `curl` sur `localhost:8002/route`.
- [ ] Documenter le temps de build observé pour extrapoler sur les zones de 100 km.

## Phase 6 – Construction des tuiles de production

- [ ] Pour chaque région cible (100 km de rayon autour d'un point) :
  
      - [ ] Générer le polygone (GeoJSON ou fichier `.poly`).
      - [ ] Extraire avec `osmium extract --polygon`.
      - [ ] Construire les tuiles avec `valhalla_build_tiles`.
      - [ ] Optionnellement, créer l'archive `.tar` des tuiles (recommandé pour le service HTTP).
      - [ ] Enregistrer les métadonnées (bounds, date, hash PBF) dans `config/regions.yaml`.
- [ ] Mesurer et noter les temps de build pour chaque région.

## Phase 7 – Orchestration et géocodage

- [ ] Installer GridPin dans un venv Python :
  
      ```
      python3 -m venv /opt/valhalla-stack/orchestration/venv
      source venv/bin/activate
      pip install gridpin
      ```
- [ ] Télécharger les fichiers pays GridPin (FR, IT, ES) dans `data/gridpin/`.
- [ ] Écrire le script `orchestrator.py` :
  
      - [ ] Parsing de la requête (GPX ou départ/arrivée).
      - [ ] Calcul de la bounding box.
      - [ ] Vérification de couverture via `regions.yaml`.
      - [ ] Démarrage/arrêt de `valhalla_service` avec le bon `tile_dir`.
      - [ ] Verrou fichier (`flock`) pour sérialiser les requêtes.
      - [ ] Appel à Valhalla (`/route` ou `/trace_attributes`).
      - [ ] Post-traitement : tunnels, profil altimétrique, restrictions vélo.
      - [ ] Géocodage inverse avec GridPin.
- [ ] Ajouter un timeout d'inactivité pour l'arrêt automatique de Valhalla.

## Phase 8 – Accès distant sécurisé

- [ ] Installer Tailscale sur le serveur : `curl -fsSL https://tailscale.com/install.sh | sh`.
- [ ] Se connecter au tailnet : `sudo tailscale up`.
- [ ] Vérifier l'IP Tailscale et le nom MagicDNS.
- [ ] Configurer les ACL dans la console Tailscale :
  
      - [ ] Accès autorisé uniquement au port de l'orchestrateur (ex. 8080).
      - [ ] Aucun accès SSH pour les partenaires.
- [ ] Inviter un partenaire test et valider l'accès via `http://<nom-magicdns>:8080/...`.
- [ ] Documenter la procédure d'invitation pour les futurs partenaires.

## Phase 9 – Veille et réveil

- [ ] Configurer le réveil programmé via `systemd timer` :
  
      - [ ] Créer `wake.timer` avec `WakeSystem=true`.
      - [ ] Créer `wake.service` associé.
- [ ] Tester le réveil programmé : `sudo systemctl start wake.timer` puis observer.
- [ ] Activer le WoL sur la carte Ethernet :
  
      - [ ] `sudo apt install ethtool`
      - [ ] `sudo ethtool -s eth0 wol g`
      - [ ] Rendre persistant (script au démarrage ou service systemd).
- [ ] Tester le WoL depuis un autre appareil du réseau local.
- [ ] Configurer l'arrêt automatique de Valhalla après inactivité (dans l'orchestrateur).
- [ ] Configurer la mise en veille système : `sudo systemctl suspend` (test manuel).

## Phase 10 – Validation fonctionnelle de bout en bout

- [ ] Tester le routage vélo entre deux points connus (comparer avec un itinéraire de référence).
- [ ] Tester le routage automobile entre deux points connus.
- [ ] Tester une trace GPX réelle (140 km) avec `trace_attributes`.
- [ ] Vérifier la détection des tunnels sur une trace connue.
- [ ] Vérifier le profil altimétrique (comparer avec un outil de référence).
- [ ] Vérifier les communes traversées (comparer avec un géocodage manuel).
- [ ] Vérifier le rapport de restrictions vélo sur une trace empruntant une route interdite.
- [ ] Tester le comportement quand la zone n'est pas couverte (message d'erreur clair).
- [ ] Tester le comportement avec deux requêtes simultanées (file d'attente).
- [ ] Tester le cycle complet : veille → réveil → première requête → arrêt.

## Phase 11 – Documentation et maintenance

- [ ] Documenter la procédure de mise à jour trimestrielle des PBF.
- [ ] Documenter la procédure de reconstruction des tuiles pour chaque région.
- [ ] Mettre en place une sauvegarde des fichiers `regions.yaml` et des configurations.
- [ ] Mettre en place une rotation des logs (`logrotate`).
- [ ] Documenter les temps de build observés pour chaque région.
- [ ] Prévoir un test de restauration (simuler une corruption de tuiles et reconstruire).

## Phase 12 – Points en suspens à trancher

- [ ] Solution de géocodage pour la Suisse (GridPin ne couvre pas la CH) :
  
      - [ ] Option A : base SQLite custom à partir des polygones `admin_level=8` via `osmium` + `ogr2ogr`.
      - [ ] Option B : couverture partielle (FR + IT uniquement) dans un premier temps.
- [ ] Choix définitif du stockage (HDD pour test, puis SSD interne ou Thunderbolt).
- [ ] Décision sur le mode de tuiles : `tile_dir` ou archive `.tar` (recommandé pour le service).
- [ ] Niveau de partage avec les partenaires : nombre d'utilisateurs, fréquence d'accès.
