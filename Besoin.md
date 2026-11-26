# Architecture – Serveur de routage et d'analyse de traces GPX

## 1. Vue d'ensemble et principes directeurs

L'architecture repose sur un **unique serveur physique** (le Mac mini mid 2012 réinstallé sous Linux) qui concentre l'ensemble des traitements. Le Mac mini M1 reste strictement un **client** : il ne lance aucun service réseau et ne sera jamais exposé.

Trois principes guident la conception :

1. **Séparation build / run** : la construction des graphes Valhalla (coûteuse, trimestrielle) est une opération batch hors ligne. Le service de routage (interactif, à la demande) ne charge qu'un seul jeu de tuiles à la fois.
2. **Découpage spatial par `osmium`** : les fichiers `.osm.pbf` sources ne sont jamais donnés directement à Valhalla. Une extraction ciblée (disque de 100 km de rayon autour d'un point central, ou bounding box d'une trace) précède systématiquement la construction.
3. **Orchestration légère** : un script Python fait le lien entre la requête entrante (trace GPX ou point de départ/arrivée), la sélection du jeu de tuiles, le démarrage du service Valhalla et son arrêt.

```mermaid
flowchart TB
    subgraph Clients["Clients (jamais exposés)"]
        M1["Mac mini M1
        (préparation traces,\nQGIS, scripts batch)"]
        Partner["Partenaire de confiance\n(PC / mobile)"]
    end

    subgraph Overlay["Réseau overlay privé (WireGuard)"]
        TS["Tailscale / ZeroTier\n(pas d'exposition Internet)"]
    end

    subgraph Server["Mac mini 2011 – Linux (Ubuntu Server 22.04)"]
        ORCH["Script d'orchestration\n(zone detection → tile_dir → start/stop)"]
        VALH["Valhalla Service\n(port 8002, localhost uniquement)"]
        GRID["GridPin\n(géocodage inverse,\nlib Python, pas de démon)"]
        TILES[("Jeux de tuiles\n/tiles/<region>/")]
        PBF[("PBF sources\n/data/pbf/")]
    end

    M1 -->|requête| TS
    Partner -->|requête| TS
    TS --> ORCH
    ORCH -->|démarre avec tile_dir| VALH
    ORCH -->|arrête après inactivité| VALH
    ORCH --> GRID
    VALH --> TILES
    GRID --> TILES
    PBF -.->|osmium extract + build| TILES
```

---

## 2. Arborescence cible sur le serveur Linux

```text
/opt/valhalla-stack/
├── bin/
│   ├── valhalla_service          # binaire compilé depuis les sources
│   ├── valhalla_build_tiles
│   ├── valhalla_build_admins
│   └── osmium                    # /usr/bin/osmium (paquet système)
├── config/
│   ├── valhalla_base.json        # configuration modèle
│   └── regions.yaml              # registre des régions disponibles
├── orchestration/
│   ├── orchestrator.py           # script principal
│   ├── region_registry.py        # lecture/écriture de regions.yaml
│   └── requirements.txt
├── data/
│   ├── pbf/                      # fichiers .osm.pbf sources (trimestriels)
│   │   ├── france-latest.osm.pbf
│   │   ├── italy-nord.osm.pbf
│   │   └── switzerland-latest.osm.pbf
│   ├── elevation/                # tuiles SRTM pré-téléchargées et décompressées
│   │   └── srtm/
│   ├── extracts/                 # PBF découpés par osmium (temporaires)
│   │   └── zone_<hash>.osm.pbf
│   └── gridpin/                  # fichiers pays GridPin (.bin)
│       ├── france.bin
│       ├── italy.bin
│       └── spain.bin             # pas de Suisse disponible (voir §7)
├── tiles/                        # jeux de tuiles Valhalla prêts à l'emploi
│   ├── paca_100km/
│   ├── suisse_100km/
│   ├── nord_italie_100km/
│   └── ...
├── logs/
│   ├── valhalla.log
│   └── orchestrator.log
└── scripts/
    ├── build_region.sh           # extraction + build (à lancer manuellement)
    └── update_osm.sh             # téléchargement trimestriel des PBF
```

---

## 3. Bibliothèques et versions

Les versions ci-dessous sont celles à cibler pour un déploiement reproductible. Les numéros de version majeurs sont issus des dépôts officiels à la date de rédaction ; il est recommandé de vérifier les dernières correctifs mineurs avant installation.

| Composant                  | Version cible               | Rôle                                                     | Source d'installation                             |
| :------------------------- | :-------------------------- | :------------------------------------------------------- | :------------------------------------------------ |
| **Ubuntu Server**          | 24.04.5 LTS                 | OS hôte                                                  | ISO officielle                                    |
| **Valhalla**               | **3.8.3** (stable)          | Moteur de routage (build + service)                      | Compilation depuis `github.com/valhalla/valhalla` |
| **Osmium Tool**            | 1.16.0 (ou dernière stable) | Extraction PBF (`--bbox`, `--polygon`)                   | `apt install osmium-tool`                         |
| **GridPin**                | **0.5.x**                   | Géocodage inverse offline (FR, IT, ES disponibles)       | `pip install gridpin`                             |
| **Python**                 | 3.10+                       | Orchestration et post-traitement                         | `apt install python3`                             |
| **Tailscale**              | Dernière stable             | Overlay réseau sécurisé (alternative ZeroTier)           | Script officiel `tailscale.com/install.sh`        |
| **ZeroTier One**           | Dernière stable (1.14+)     | Alternative overlay réseau (L2, contrôleur auto-hébergé) | Dépôt ZeroTier                                    |
| **systemd**                | Fourni avec l'OS            | Timers, veille/réveil (`rtcwake`)                        | Système                                           |
| **`rtcwake`** (util-linux) | Fourni avec l'OS            | Programmation du réveil matériel                         | `apt install util-linux`                          |

### Dépendances de compilation Valhalla (Ubuntu 22.04)

```bash
sudo apt update && sudo apt install -y \
  build-essential cmake g++ pkg-config \
  libboost-all-dev libprotobuf-dev protobuf-compiler \
  libsqlite3-dev libspatialite-dev libgeos-dev libgeos++-dev \
  liblua5.3-dev libcurl4-openssl-dev libczmq-dev \
  libprime-server-dev libprotobuf-c-dev \
  zlib1g-dev libbz2-dev libexpat1-dev libssl-dev
```

---

## 4. Workflow complet de traitement

Le workflow se décompose en **quatre phases indépendantes**. Les phases 1 et 2 sont périodiques (trimestrielles), les phases 3 et 4 sont déclenchées à la demande.

### Phase 1 – Préparation trimestrielle des données OSM

```mermaid
flowchart LR
    A["Téléchargement\nPBF sources\n(Geofabrik)"] --> B["Vérification\nSHA-256 / signature"]
    B --> C["Stockage\n/data/pbf/"]
    C --> D["Pré-téléchargement\ntuiles SRTM\ndécompressées\n/data/elevation/"]
```

**Points clés** :
- Les PBF restent les fichiers sources complets (France, Italie nord, Suisse). Aucune modification manuelle.
- Les tuiles d'altitude **doivent être présentes avant toute construction** pour éviter que `valhalla_build_tiles` ne tente de les télécharger à la volée (source majeure d'allongement du temps de build et de pics mémoire).

### Phase 2 – Construction d'un jeu de tuiles régional (hors ligne, trimestriel)

C'est la phase la plus lourde. Elle est déclenchée manuellement ou via un timer `systemd` planifié, jamais pendant une session de routage.

```mermaid
flowchart TD
    A["Définition de la zone\n(point central + rayon 100 km\nOU bbox de la trace)"] --> B["Génération du polygone\n(GeoJSON / .poly)"]
    B --> C["osmium extract\n--polygon ou --bbox\n→ /data/extracts/zone_hash.osm.pbf"]
    C --> D["valhalla_build_tiles\nconfig avec tile_dir cible\net SRTM dans /data/elevation"]
    D --> E["Validation du jeu de tuiles\ntest de routage simple"]
    E --> F["Enregistrement dans\nregions.yaml\n(bounds, tile_dir, date, hash)"]
```

**Commande d'extraction type** (bounding box) :
```bash
osmium extract --bbox 5.0,43.0,7.5,44.5 \
  --strategy complete_ways \
  /data/pbf/france-latest.osm.pbf \
  -o /data/extracts/zone_paca_100km.osm.pbf \
  --overwrite
```

**Configuration mémoire recommandée pour le build** :
Valhalla consomme environ **1 Go de RAM par thread de build actif**. Sur une machine à 16 Go, il faut limiter la concurrence à **4 threads maximum** pendant `valhalla_build_tiles` pour conserver une marge de sécurité et éviter le swap. Le paramètre se règle via `mjolnir.max_concurrent_reader_users` dans le fichier de configuration JSON.

**Estimation de temps** : pour une zone de ~31 400 km² (rayon de 100 km), comptez **30 minutes à 1 h 30** sur le Mac mini 2011, hors téléchargement d'altitude. L'extraction `osmium` préalable prend quelques minutes à un quart d'heure selon la taille du PBF source.

### Phase 3 – Requête de routage / analyse de trace (à la demande)

```mermaid
sequenceDiagram
    participant C as Client (M1 / Partenaire)
    participant O as Orchestrateur
    participant R as Registre regions.yaml
    participant V as Valhalla Service
    participant G as GridPin

    C->>O: Requête (GPX ou départ/arrivée)
    O->>O: Extraction de l'emprise\n(bbox de la trace ou points)
    O->>R: Vérification de couverture
    R-->>O: tile_dir correspondant\n(ou plusieurs candidats)
    alt Aucun tile_dir ne couvre la zone
        O-->>C: Erreur explicite\n("zone non couverte – build requis")
    else Couverture trouvée
        O->>V: Démarrage avec tile_dir ciblé\n(si pas déjà actif)
        O->>V: Requête de routage\n(profil bicycle/auto)\nOU trace_attributes
        V-->>O: Réponse (routes, altitude,\nattributs tunnel)
        O->>G: Géocodage inverse des waypoints\n(communes traversées)
        G-->>O: Noms de communes
        O->>O: Post-traitement\n(tunnels, profil altimétrique,\nrestrictions vélo)
        O-->>C: Résultat consolidé
        O->>V: Arrêt après inactivité\n(timeout configurable)
    end
```

**Détail du post-traitement** :
- **Tunnels** : la réponse de `trace_attributes` de Valhalla contient, pour chaque segment matché, un attribut booléen `tunnel`. Le script filtre les segments où `tunnel == true` et les restitue avec leurs coordonnées et le nom de la route.
- **Restrictions vélo** : lors d'une requête de routage avec `costing=bicycle`, Valhalla pénalise ou exclut les segments tagués `bicycle=no` / `highway=footway`. Pour un **rapport d'interdiction** sur une trace existante, le script extrait de `trace_attributes` les attributs d'accès et signale les segments où `bicycle_access` est restrictif.
- **Profil altimétrique** : directement fourni par Valhalla (dénivelé cumulé, pente par segment) grâce aux données SRTM intégrées lors du build.

### Phase 4 – Mise en veille et réveil

```mermaid
flowchart LR
    A["Timer systemd\nWakeSystem=true"] -->|réveil programmé| B["Serveur actif"]
    B --> C{"Requête reçue ?"}
    C -->|oui| D["Traitement\n(Phase 3)"]
    C -->|non, timeout| E["Arrêt Valhalla\n(si actif)"]
    E --> F["Veille système\nrtcwake programmé\npour le prochain créneau"]
    F --> A
```

- **Réveil programmé** : un timer `systemd` avec `WakeSystem=true` peut réveiller la machine à des créneaux définis (par exemple, tous les jours à 7h et à 19h). `rtcwake` est utilisé en complément pour les réveils ponctuels.
- **Réveil à la demande (WoL)** : si un réveil ponctuel hors créneaux est nécessaire, un petit appareil toujours allumé (Raspberry Pi) ou une box peut envoyer un paquet Wake-on-LAN. Le Mac mini 2011 doit être connecté en **Ethernet** pour que le WoL soit fiable.
- **Veille** : déclenchée par `systemctl suspend` après un timeout d'inactivité géré par l'orchestrateur (par exemple, 30 minutes sans requête).

---

## 5. Accès distant : Tailscale vs ZeroTier

Votre intuition concernant ZeroTier est **pertinente**, mais le choix dépend de ce que vous priorisez. Voici une comparaison factuelle.

### Tableau comparatif

| Critère | **Tailscale** | **ZeroTier** |
| :--- | :--- | :--- |
| **Protocole** | WireGuard (L3, IP) | Protocole custom UDP (L2 Ethernet + L3) |
| **Modèle d'identité** | Basé sur l'identité (SSO, OAuth, utilisateurs, tags) | Basé sur des règles réseau (source/dest/ports), SSO sur offres payantes |
| **Contrôleur auto-hébergé** | Headscale (communautaire, moins poli) | **ZeroTier Controller officiel** |
| **Authentification d'un nouvel appareil** | Invitation nominative + approbation, expiration de clé possible | Network ID permanent : toute personne connaissant l'ID peut demander à joindre ; l'admin approuve sans détail sur le demandeur |
| **NAT traversal** | DERP relays (très fiable, relais distribués) | Serveurs "planet"/"moon" (fiable, quelques cas de relais moins stables) |
| **Performance** | Débits WireGuard (très rapides) | Solide mais généralement inférieur à WireGuard |
| **Configuration** | ~2 minutes, MagicDNS, ACL JSON versionnables | ~5 minutes, flexibilité L2 (broadcast, multicast, WoL over overlay) |
| **Offre gratuite** | 100 appareils, 3 utilisateurs | 25 appareils |
| **Point fort spécifique** | **Sécurité opérationnelle** : identité vérifiée avant tout accès réseau | **Auto-hébergement officiel** du plan de contrôle + comportement LAN (L2) |

### Recommandation pour votre cas

**Tailscale est le choix recommandé pour l'accès de partenaires de confiance**, pour trois raisons :

1. **Le modèle d'authentification est fondamentalement plus sûr pour un partage multi-utilisateurs.** Avec ZeroTier, le Network ID est un secret permanent qui ne peut pas être révoqué sans détruire le réseau entier. Si l'ID fuite, n'importe qui peut tenter de rejoindre et l'administrateur ne voit que des Device ID et des IP publiques, sans moyen d'identifier le demandeur. Tailscale impose une invitation nominative et une approbation, avec expiration de clé possible.
2. **La configuration des ACL est plus fine et plus lisible** pour restreindre ce que chaque partenaire peut faire (par exemple, un partenaire ne peut accéder qu'au port 8002 de l'orchestrateur, jamais au shell SSH).
3. **Les performances WireGuard sont supérieures** à celles du protocole custom de ZeroTier pour des transferts de fichiers ou des réponses de routage fréquentes.

**ZeroTier reste intéressant si** vous voulez héberger vous-même le contrôleur réseau sur le Mac mini 2011 (contrôleur officiel, pas de dépendance à un SaaS), ou si vous avez besoin de fonctionnalités L2 (Wake-on-LAN **à travers** l'overlay, découverte Bonjour). Pour un simple accès HTTP à un service de routage, ces besoins L2 ne se justifient pas.

### Procédure d'accès pour un partenaire (avec Tailscale)

1. **Côté serveur** : installer Tailscale sur le Mac mini 2011 et l'enrôler dans votre "tailnet" (réseau Tailscale privé). Noter son **nom MagicDNS** (par exemple `valhalla-server`) ou son IP Tailscale (`100.x.y.z`).
2. **Côté partenaire** : vous lui envoyez une **invitation à rejoindre votre tailnet** depuis la console d'administration Tailscale. Il installe le client Tailscale sur sa machine et accepte l'invitation.
3. **Configuration ACL** : dans la console Tailscale, créez une règle autorisant l'utilisateur du partenaire à atteindre uniquement le port `8002` de la machine `valhalla-server`. Aucun autre port n'est exposé.
4. **Utilisation** : le partenaire accède au service via `http://valhalla-server:8002/...` (ou l'IP Tailscale). Il n'a **aucune connaissance** de votre IP publique réelle, et le service n'est **jamais exposé sur Internet**.

---

## 6. Points d'attention

### 6.1 Mémoire et construction des tuiles

- **Ne jamais lancer `valhalla_build_tiles` avec tous les cœurs disponibles.** La consommation est d'environ 1 Go par thread actif. Sur 16 Go, plafonnez à 4 threads et vérifiez l'absence de swap avec `free -h` pendant le build.
- **Pré-télécharger et décompresser les tuiles SRTM** dans `/data/elevation/srtm/` avant le premier build. Sans cela, Valhalla tentera de les récupérer à la volée, ce qui allonge considérablement le temps et peut saturer la mémoire.
- **Surveiller le pic mémoire au démarrage de `valhalla_service`** : le memory-mapping est efficace, mais le chargement initial des tuiles d'une région de 31 400 km² peut momentanément consommer plusieurs Go.

### 6.2 Couverture géographique de GridPin

GridPin fournit des fichiers pays pour la **France, l'Italie et l'Espagne**. **La Suisse n'est pas listée.** Pour les communes suisses, deux options :
- Utiliser une extraction ciblée d'OSM avec un outil de géocodage inverse léger (par exemple, une base SQLite construite à partir des polygones `admin_level=8` suisses via `osmium` et `ogr2ogr`).
- Accepter une couverture partielle dans un premier temps et limiter le géocodage inverse aux communes françaises et italiennes.

### 6.3 Orchestration et concurrence

- Le script d'orchestration doit **sérialiser les requêtes** : Valhalla ne peut servir qu'un seul `tile_dir` à la fois. Si deux utilisateurs demandent des régions différentes simultanément, le second doit attendre la fin du traitement du premier (ou le script doit implémenter une file d'attente avec timeout).
- Prévoir un **verrou fichier** (`flock`) autour du démarrage/arrêt du service pour éviter les conditions de course entre requêtes.

### 6.4 Veille et réveil

- Le réveil programmé via `systemd timers` avec `WakeSystem=true` est fiable sur Linux, mais **le réveil à la demande hors créneaux nécessite un relais externe** (WoL via un appareil toujours allumé). Le Mac mini 2011 ne peut pas "s'auto-réveiller" sur une requête réseau entrante arbitraire.
- **Tester le WoL en Ethernet uniquement** : les modèles de 2011 ne supportent pas le WoL de manière fiable en Wi-Fi.
- Après un réveil, le service Valhalla n'est **pas automatiquement démarré** : c'est l'orchestrateur qui doit détecter la première requête et lancer le service avec le bon `tile_dir`.

### 6.5 Mises à jour et intégrité des données

- Les mises à jour trimestrielles des PBF **n'exigent aucune recompilation** de Valhalla. Il suffit de relancer la phase 2 (extraction + build) pour chaque région concernée.
- Conservez les **hash SHA-256** des PBF téléchargés et vérifiez-les avant chaque build pour détecter les corruptions de téléchargement.

### 6.6 Sécurité de l'accès distant

- **N'exposez jamais le port 8002 de Valhalla sur l'interface publique.** Le service doit écouter sur `127.0.0.1` uniquement, et l'orchestrateur (ou un reverse proxy local) est le seul point d'entrée, accessible via l'overlay Tailscale/ZeroTier.
- Activez l'**authentification à deux facteurs** sur le compte Tailscale/ZeroTier qui administre le réseau.
- Pour un partenaire, appliquez le **principe du moindre privilège** dans les ACL : accès uniquement au port de l'orchestrateur, pas de SSH, pas d'accès aux fichiers.

---

## 7. Résumé des décisions d'architecture

| Décision          | Choix retenu                                        | Justification                                                   |
| :---------------- | :-------------------------------------------------- | :-------------------------------------------------------------- |
| OS serveur        | Ubuntu Server 22.04 sur Mac mini mid 2012           | Léger, `munmap` performant, timers systemd, `rtcwake`           |
| Moteur de routage | Valhalla 3.8.3 (compilé)                            | Altitude, map matching, restrictions vélo natifs                |
| Découpage spatial | `osmium extract` avant build                        | Maîtrise de l'empreinte mémoire, flexibilité géographique       |
| Géocodage inverse | GridPin (FR, IT, ES)                                | Fichier pays memory-mappé, pas de serveur, pas de RAM excessive |
| Accès distant     | **Tailscale** (recommandé) / ZeroTier (alternative) | Sécurité identitaire, ACL fines, performances WireGuard         |
| Veille/réveil     | `systemd timers` + `rtcwake` + WoL Ethernet         | Planification flexible, réveil à la demande via relais          |
| Client lourd      | Mac mini M1 (jamais serveur)                        | Prépare les traces, post-traite les résultats, aucun démon      |