# Serveur OSM local sur Mac mini 2011 — Recommandation d'architecture

> **Version** 1.0 — 4 novembre 2026
> **Périmètre** : analyse de traces GPX (communes traversées, tunnels, profil altimétrique), routage vélo de route + automobile, création de trajectoires, accès local et distant, partage restreint, serveur à la demande avec veille automatique.
> **Matériel** : Mac mini 2011, 12–16 Go RAM, SSD 512 Go, Ethernet.

---

## Table des matières

1. [Synthèse de la recommandation](#1-synthèse-de-la-recommandation)
2. [Contraintes du Mac mini 2011](#2-contraintes-du-mac-mini-2011)
3. [Choix du système d'exploitation](#3-choix-du-système-dexploitation)
4. [Architecture cible](#4-architecture-cible)
5. [Sources de données OSM](#5-sources-de-données-osm)
6. [Moteur de routage : comparaison et choix](#6-moteur-de-routage--comparaison-et-choix)
7. [Analyse des traces GPX](#7-analyse-des-traces-gpx)
8. [Géocodage d'adresses (optionnel)](#8-géocodage-dadresses-optionnel)
9. [Fond de carte](#9-fond-de-carte)
10. [Interface web](#10-interface-web)
11. [Accès distant et partage](#11-accès-distant-et-partage)
12. [Veille et réveil à la demande](#12-veille-et-réveil-à-la-demande)
13. [Budget RAM et disque](#13-budget-ram-et-disque)
14. [Plan de mise en œuvre](#14-plan-de-mise-en-œuvre)
15. [Annexe A — docker-compose de départ](#15-annexe-a--docker-compose-de-départ)
16. [Annexe B — exemples de requêtes API](#16-annexe-b--exemples-de-requêtes-api)

---

## 1. Synthèse de la recommandation

**Pile logicielle recommandée** : Debian 13 Server + Docker, **Valhalla** (routage vélo/auto, map-matching GPX, tunnels, altitude), **PostGIS** (communes traversées), interface web **MapLibre**, accès distant **Tailscale**, veille/réveil par **Wake-on-LAN piloté par un petit boîtier toujours allumé**.

| Besoin | Brique retenue | Rôle précis |
|---|---|---|
| Routage vélo de route + auto | **Valhalla** | 2 modèles de coût chargés simultanément, respect des interdictions vélo |
| Création de trajectoires | **Valhalla** (`route`) | Géométrie + instructions, < 1 s pour quelques dizaines de km |
| Analyse GPX — communes | **PostGIS** | Intersection géométrique avec les limites communales, < 1 s |
| Analyse GPX — tunnels | **Valhalla** (`trace_attributes`) | Map-matching + attribut `edge.tunnel` par tronçon |
| Profil altimétrique | **Valhalla** (`height`) | Tuiles MNT locales, pour routes calculées **et** GPX importés |
| Géocodage (optionnel) | **Photon** | 2 Go RAM au lieu de 4–8 Go pour Nominatim |
| Carte web | **MapLibre GL** + tuiles en ligne | Zéro disque supplémentaire |
| Accès distant / partage | **Tailscale** | VPN mesh gratuit (3 utilisateurs / 100 appareils), aucun port forwarding |
| Veille / réveil | **WoL via routeur OpenWrt ou Raspberry Pi** | Magic packet à la demande, suspend après ~20 min d'inactivité |

**Principe directeur** : un seul daemon de routage (Valhalla) couvre 4 besoins sur 6 ; PostGIS et une petite application web font le reste. Tout tourne dans des conteneurs Docker redémarrables en 10 secondes après le réveil.

---

## 2. Contraintes du Mac mini 2011

| Élément | Situation | Conséquence |
|---|---|---|
| CPU | Intel Core i5/i7 « Sandy Bridge » (64 bits) | Compatible amd64 : toutes les images Docker OSM fonctionnent |
| RAM | 12–16 Go (16 Go acceptés non officiellement) | Assez pour tout, sauf Nominatim complet sur la France entière |
| SSD | 512 Go | Très confortable : le projet complet tient dans ~40 Go |
| OS max | macOS 10.13 High Sierra (EOL) | Docker moderne indisponible, sécurité figée, outilchain OSM obsolète |
| Réseau | Ethernet gigabit + Wi-Fi Broadcom | **Privilégier l'Ethernet** (pilote `tg3`, et le Wake-on-LAN fonctionne) |
| Consommation | ~20 W en service, ~2 W suspendu | 24/7 ≈ 40–50 €/an ; veille active ≈ 5 €/an |

Le verrou principal est **l'OS** : High Sierra ne reçoit plus de mises à jour et ne peut pas exécuter Docker récent ni les versions actuelles de Valhalla/PostGIS sans contorsions. La solution est de remplacer l'OS, pas la machine.

---

## 3. Choix du système d'exploitation

Trois options ont été étudiées.

### Option A — Debian 13 Server « trixie » (recommandée)

Installer Debian seul, sans interface graphique, et tout piloter par SSH + Docker.

**Avantages**
- Outilchain OSM moderne et paquets récents (PostGIS 3, osmium, osm2pgsql) ; images Docker officielles `valhalla`, `postgis/postgis` utilisables telles quelles.
- L'installateur Debian 12+ **inclut les firmwares non-libres** (Wi-Fi Broadcom du mini installé d'office).
- RAM au repos ~0,5–1 Go : quasi tout le budget RAM reste pour les services.
- `systemctl suspend` fonctionne sur Mac mini 2011 ; le WOL est activable avec `ethtool -s <iface> wol g`.
- La vente/le revente possible : machine redevenue un serveur Linux générique.

**Inconvénients**
- Perte de macOS sur la machine (prévoir une sauvegarde des données avant).
- Quelques ajustements Apple : contrôle de ventilateur (`mbpfan`), démarrage via touche Option pour l'USB d'installation.

### Option B — Dual boot macOS / Linux

**Avantages** : macOS conservé pour d'autres usages.
**Inconvénients** : pas de serveur continu (la veille macOS interrompt les services), cloisonnement des données, complexité du gestionnaire de démarrage. Incohérent avec un serveur « à la demande » fiable.

### Option C — Hyperviseur (Proxmox / ESXi) avec VM Linux

**Avantages** : isolation, snapshots, macOS hôte possible sur ESXi historique.
**Inconvénients** : **–2 Go de RAM** de surcoût VM sur 12–16 Go, complexité notable, ESXi moderne ne supporte plus ce matériel. Réservé à un besoin de virtualisation qui n'existe pas ici.

> **Verdict** : **Option A**. Sur une machine de 13 ans dédiée à ce rôle, Debian 13 natif est le plus simple, le plus léger et le plus durable.

---

## 4. Architecture cible

```mermaid
flowchart TB
    subgraph CLIENTS["Clients — local &amp; distant"]
        U1["Navigateur web<br/>(UI MapLibre)"]
        U2["curl / scripts / QGIS"]
    end

    subgraph TS["Overlay Tailscale (WireGuard)"]
        TSN["Réseau mesh privé<br/>partage limité à 2–3 comptes de confiance"]
    end

    subgraph MAC["Mac mini 2011 — Debian 13 + Docker"]
        subgraph SVC["Services à la demande"]
            APP["App web :8080<br/>UI MapLibre + analyse GPX"]
            VH["valhalla_service :8002<br/>route · trace_attributes · height"]
            PG["PostGIS :5432<br/>limites de communes"]
            PH["Photon :2322 (optionnel)<br/>géocodage"]
        end
        subgraph DATA["Données sur le SSD 512 Go"]
            TAR["valhalla_tiles.tar (~4 Go)"]
            ELEV["Tuiles élévation (~3 Go)"]
            DB["PostgreSQL/PostGIS (~2 Go)"]
            PBF["Extraits .osm.pbf (~8–10 Go)"]
        end
    end

    RTR["Routeur OpenWrt ou Raspberry Pi<br/>(toujours allumé, ~5 W)"]

    U1 --> TSN
    U2 --> TSN
    TSN --> APP
    APP --> VH
    APP --> PG
    APP --> PH
    VH --> TAR
    VH --> ELEV
    PG --> DB
    TAR -. "construit une fois depuis" .-> PBF
    TSN --> RTR
    RTR -->|"magic packet WoL si suspendu"| MAC
```

Flux de préparation des données (exécuté une seule fois, ou à chaque mise à jour trimestrielle d'OSM) :

```mermaid
flowchart LR
    GF["Geofabrik<br/>extraits .osm.pbf"] --> VBT["valhalla_build_tiles"]
    GF --> O2P["osm2pgsql"]
    DEM["MNT SRTM / ETOPO"] --> VBE["valhalla_build_elevation"]
    VBT --> TAR["valhalla_tiles.tar"]
    VBE --> ELEV["Tuiles élévation"]
    O2P --> PG["PostGIS<br/>communes + réseau"]
    TAR --> VS["valhalla_service :8002"]
    ELEV --> VS
```

---

## 5. Sources de données OSM

Vous possédez déjà les `.osm.pbf` (France, Espagne méditerranéenne, nord de l'Italie, Suisse). Trois stratégies possibles :

| Stratégie | Poids disque PBF | Construction Valhalla | Quand choisir |
|---|---|---|---|
| **Pays entiers** (FR+ES+IT+CH) | ~14 Go | Longue (plusieurs heures pour la France), pics RAM 6–8 Go | Vous roulez partout, y compris hors zones côtières |
| **Extraits régionaux Geofabrik** (recommandé) | ~8–10 Go | Rapide (1–2 h au total) | Vos trajectoires (~140 km) restent dans vos 4 régions |
| **Découpe personnalisée** `osmium extract -p polygone.geojson` | ~5 Go | La plus rapide | Zone d'usage clairement bornée (littoral méditerranéen + axes) |

**Recommandation** : partir sur des **extraits régionaux** (un pbf par région ou une découpe personnalisée), et garder les pays entiers en archive. La France entière peut être ajoutée plus tard sans rien refaire : `valhalla_build_tiles` traite les pbf successivement et fusionne les tuiles.

Mises à jour : les extraits Geofabrik sont régénérés tous les 1–2 jours ; un cron mensuel ou trimestriel (téléchargement → rebuild → swap des tuiles) suffit largement pour du cyclotourisme.

---

## 6. Moteur de routage : comparaison et choix

Quatre moteurs open source éligibles :

| Critère | **Valhalla** | OSRM | GraphHopper | BRouter |
|---|---|---|---|---|
| Multi-profils simultanés (vélo + auto) | ✅ natif, 2 costings dans un daemon | ⚠️ 1 profil par instance (2 instances = 2× RAM) | ✅ mais Java, ~2–4 Go RAM | ⚠️ vélo excellent, auto secondaire |
| Vélo de route fin (type de vélo, surfaces, pentes) | ✅ `bicycle_type=Road`, `avoid_bad_surfaces`, `use_hills` | ⚠️ profil bike basique | ✅ bon mais moins paramétrable | ✅ très riche (communauté) |
| Respect routes interdites aux vélos | ✅ `bicycle=no`, `access=no/private`, autoroutes fermées sauf `bicycle=yes` | ✅ | ✅ | ✅ |
| Map-matching GPX | ✅ `trace_route` + **`trace_attributes`** (attributs par tronçon) | ✅ service `match`, attributs limités | ⚠️ via API payante ou flexible mode | ❌ |
| Détection tunnels (attribut par tronçon) | ✅ `edge.tunnel`, `edge.bridge` | ❌ | ❌ | ❌ |
| Altitude / profil altimétrique | ✅ natif (`height`), pentes intégrées au costing vélo | ❌ | ✅ (`elevation=true`) | ✅ mais hors API unifiée |
| Empreinte RAM en service | ~1,5–2 Go (2 profils) | ~1 Go/profil | ~2–4 Go | < 0,5 Go |
| Format de graphe | Tuiles compactes (~4 Go pour 4 régions) | Extrêmement rapide, gros en mémoire | PBF interne | Fichiers segments |

### Pourquoi Valhalla

1. **Un seul daemon couvre 4 besoins sur 6** : routage double profil, création de trajectoires, map-matching + attributs (tunnels !), altitude. Avec OSRM il faudrait 2 instances (vélo/auto) + un autre outil pour l'altitude + un autre pour les attributs tunnels.
2. **`trace_attributes` est exactement l'API de votre analyse GPX** : pour chaque tronçon d'une trace de 140 km, on récupère `way_id`, nom, classe de route, `tunnel`, `bridge`, `surface`, longueur, vitesse — filtrables en requête.
3. **L'altitude est un citoyen de première classe** : si les tuiles MNT sont fournies à la construction, les pentes influencent le coût vélo et l'action `height` renvoie un profil pour tout jeu de points (route calculée ou GPX importé).
4. **RAM maîtrisée** : les tuiles de graphe sont chargées à la demande et mises en cache — inadapté aux grosses plateformes, parfait pour un serveur domestique à la demande.

### Ce que Valhalla ne fait pas (et qui reste aux autres briques)

| Besoin | Brique | Pourquoi |
|---|---|---|
| Communes traversées | PostGIS | Valhalla n'embarque que les admins pays/état ; l'intersection avec les limites communales se fait en SQL spatial |
| Catalogue exhaustif des routes interdites aux vélos d'une zone | PostGIS / osmium | Valhalla les *évite* dans le routage ; les *lister* est une requête sur les tags OSM |
| Géocodage d'adresses | Photon (optionnel) | Pas de geocoder dans Valhalla |
| Fond de carte | MapLibre + tuiles | Les « tiles » Valhalla sont des tuiles de *graphe*, invisibles |

---

## 7. Analyse des traces GPX

Pipeline complet d'une trace importée (~140 km) :

```mermaid
sequenceDiagram
    autonumber
    participant U as Utilisateur
    participant A as App web (MapLibre)
    participant V as valhalla_service
    participant P as PostGIS

    U->>A: import du fichier GPX (~140 km)
    A->>V: POST /trace_route (points GPS)
    V-->>A: trace alignée sur le réseau routier
    A->>V: POST /trace_attributes (edge.tunnel, bridge, surface...)
    V-->>A: liste des tronçons + positions des tunnels
    A->>P: SELECT communes traversées (ST_Intersection)
    P-->>A: liste ordonnée des communes
    A->>V: POST /height (points ré-échantillonnés)
    V-->>A: profil altimétrique (D+ / D-)
    A-->>U: carte + communes + tunnels + profil
```

Détail par besoin :

### Communes traversées — PostGIS
- Import des **limites administratives communales** (GEOFLA/Admin Express côté France, équivalents pour ES/IT/CH) via `ogr2ogr` dans PostGIS.
- La géométrie alignée renvoyée par `trace_route` est découpée et intersectée avec les polygones : ~10–40 communes pour 140 km, réponse **< 1 s** avec un index GiST.
- Bonus : pourcentage de longueur par commune (utile pour les récaps de sortie).

### Tunnels — Valhalla `trace_attributes`
- Map-matching (`trace_route`) puis `trace_attributes` avec filtre : `edge.way_id`, `edge.names`, `edge.road_class`, `edge.tunnel`, `edge.bridge`, `edge.surface`, `edge.length`.
- L'attribut `tunnel` provient directement du tag OSM `tunnel=yes` ; la fiabilité dépend donc de la qualité OSM locale (excellente sur FR/CH, bonne sur littoral ES/IT).
- Restitution : tableau des tronçons tunnel + position exacte sur la carte (couleur spécifique dans l'UI).

### Profil altimétrique — Valhalla `height`
- `valhalla_build_elevation` télécharge localement les tuiles MNT (SRTM/ETOPO) de vos régions (~2–4 Go) : plus **aucun appel Internet** à l'usage.
- Deux usages : profil le long d'une route calculée (inclus dans la réponse `route` avec `"elevation": true`) ou re-échantillonnage d'un GPX existant (action `height` avec `range: true`).
- Permet aussi de **corriger** les altitudes bruitées d'un GPS : on ré-échantillonne les points du GPX sur le MNT.

### Routes interdites aux vélos
- **Dans le routage** : le costing `bicycle` de Valhalla exclut d'emblée `bicycle=no`, `access=no/private`, les autoroutes sauf `bicycle=yes/designated` — le moteur ne proposera jamais ces tronçons.
- **Pour cartographier/lister** ces interdictions dans vos régions : requête PostGIS/osmium sur les tags (`bicycle=no`, `bicycle=destination`, `motorroad=yes`, `highway=motorway` sans exception vélo), affichée comme calque dans l'UI.

---

## 8. Géocodage d'adresses (optionnel)

| Option | RAM | Qualité | Verdict |
|---|---|---|---|
| **Nominatim complet** | 4–8 Go + import de plusieurs heures | Excellente (adresses, POI) | Différée : monopolise la machine |
| **Photon** (index OSM pré-construit) | ~2 Go | Bonne pour villes/rues, recherche tolérante | **Recommandée si besoin réel** |
| Aucune | 0 | Saisie de coordonnées / import GPX | Suffisante pour démarrer |

Pour un usage centré GPX (traces existantes + quelques points de départ), commencer **sans** géocodage ; ajouter Photon (image Docker, index FR/ES/IT/CH ~2 Go disque) quand le besoin apparaît.

---

## 9. Fond de carte

| Option | Disque | Contrainte | Verdict |
|---|---|---|---|
| **Tuiles en ligne** (OSM standard, IGN pour le relief) | ~0 Go | Nécessite Internet ; pas d'usage intensif (fair-use) | **Par défaut** |
| **Tuiles vectorielles locales** (tilemaker → PMTiles) | +15–25 Go | Build à refaire à chaque mise à jour OSM | Si usage hors-ligne complet souhaité |
| Tuiles raster pré-générées | +30 Go et plus | Lourd, obsolète face au vectoriel | Écartée |

Vos régions sont bien couvertes par les tuiles standard ; le choix en ligne n'ajoute **aucun** disque ni RAM. Le passage ultérieur à tilemaker ne remet rien en cause (simple changement de source dans MapLibre).

---

## 10. Interface web

Une petite application web (Python/FastAPI ou Node/Express + MapLibre GL côté client) expose :

- **Import GPX** (glisser-déposer) → déclenche le pipeline de la section 7 ;
- **Carte** : trace colorée, communes surlignées, tunnels en pointillés, routes interdites vélo en calque optionnel ;
- **Création de trajectoire** : clic départ/arrivée + choix du profil (vélo de route / auto) → affichage + téléchargement GPX ;
- **Profil altimétrique** synchronisé avec la carte ;
- **Gestion des traces** : historique, partage d'une trace par lien (réservé aux comptes Tailscale).

Aucune authentification complexe n'est nécessaire : **l'app n'écoute que sur l'interface Tailscale** (`100.x.x.x`) — seuls les appareils du réseau mesh y accèdent, et le partage à des proches se limite à inviter leurs comptes Tailscale.

---

## 11. Accès distant et partage

| Option | Avantages | Inconvénients | Verdict |
|---|---|---|---|
| **Tailscale** (recommandé) | Gratuit (3 utilisateurs / 100 appareils), zéro configuration réseau, traversée NAT automatique, MagicDNS (`macmini`), listes de contrôle d'accès | Compte requis pour chaque invité, coordination via serveurs Tailscale | **Retenue** |
| **Headscale** (Tailscale auto-hébergé) | Indépendance totale | Un serveur toujours allumé nécessaire (le routeur OpenWrt peut l'héberger), maintenance en plus | Poursuite logique si méfiance vis-à-vis du service tiers |
| **WireGuard natif + redirection de port** | 100 % autonome | Nécessite IP publique/DDNS, échoue derrière CGNAT, gestion manuelle des clés des invités | Réserve aux connaisseurs |

**Partage aux proches** : invitation de leurs comptes (e-mail) sur votre réseau Tailscale, avec une ACL limitant leurs accès à l'app web uniquement (pas PostGIS, pas SSH). Révocation en un clic.

**Pendant les déplacements** : votre portable/tablette sous Tailscale retrouvent le serveur identiquement, où que vous soyez — c'est le même réseau privé, sans exposition publique d'aucun port.

---

## 12. Veille et réveil à la demande

Objectif : le serveur n'existe pas sur la facture d'électricité quand il ne sert pas.

```mermaid
sequenceDiagram
    autonumber
    participant U as Utilisateur distant
    participant R as Routeur OpenWrt / Raspberry Pi<br/>(toujours allumé, ~5 W)
    participant M as Mac mini (suspendu, ~2 W)

    U->>R: clic « Réveiller le serveur » (page web ou SSH)
    R->>M: magic packet Wake-on-LAN (UDP 9)
    M->>M: sortie de veille (~10 s)
    Note over M: Docker relance valhalla, PostGIS et l'app web
    U->>M: usage normal (routage, analyse GPX...)
    Note over M: 20 min sans requête → systemctl suspend
```

| Option | Coût énergie | Simplicité | Verdict |
|---|---|---|---|
| **Petit boîtier toujours allumé qui envoie le WoL** (routeur OpenWrt ou Raspberry Pi) | +5 W constants | Réveil en 10 s depuis partout via Tailscale (le boîtier est aussi sur le mesh) | **Recommandée** |
| Fonction WoL de la box FAI (Freebox/Livebox) | 0 W | Marche depuis l'app FAI mais uniquement depuis le réseau box, pas en mobilité | Complément utile |
| 24/7 permanent | ~20 W ≈ 40–50 €/an | Zéro friction | À préférer si le serveur est utilisé plusieurs fois par jour |

Mise en œuvre :
1. **WoL actif** sous Debian : `ethtool -s enp1s0 wol g` (persisté via une unité systemd ou NetworkManager) — le contrôleur Ethernet du Mac mini 2011 le supporte bien.
2. **Suspend automatique** : timer systemd qui vérifie les connexions récentes (journal de l'app web / `ss -tn state established`) et déclenche `systemctl suspend` après ~20 min d'inactivité. Paramétrable (30 min, 1 h…).
3. **Réveil** : page web sur le routeur/OpenWrt ou commande `wol` en SSH vers le boîtier ; Docker restart `unless-stopped` relance les services instantanément.
4. Le Mac mini suspendu reste joignable sur le mesh Tailscale uniquement pour le trafic WoL relayé par le boîtier (Tailscale détecte l'état offline).

---

## 13. Budget RAM et disque

### RAM (machine livrée avec 12–16 Go)

| Composant | En service | Notes |
|---|---|---|
| Debian 13 Server | 0,5–1 Go | Sans interface graphique |
| Valhalla (2 profils vélo+auto) | 1,5–2 Go | Tuiles de graphe chargées à la demande |
| PostGIS | 1–2 Go | Communes + réseau routier 4 régions |
| App web | 0,3–0,5 Go | FastAPI/Express + MapLibre servi statiquement |
| Photon (optionnel) | +2 Go | À activer seulement si géocodage utile |
| **Total service** | **~4–6 Go** | Confortable même avec 12 Go |
| Builds ponctuels (`valhalla_build_tiles`) | 6–8 Go temporaires | Lancer les builds un par un, services arrêtés |

### Disque (SSD 512 Go)

| Élément | Taille |
|---|---|
| Debian + Docker | 10–15 Go |
| Extraits `.osm.pbf` (source) | 8–14 Go |
| `valhalla_tiles.tar` | 3–5 Go |
| Tuiles élévation (MNT) | 2–4 Go |
| PostGIS (communes + admin + réseau) | 2–4 Go |
| Photon (optionnel) | 2–3 Go |
| Tuiles vectorielles tilemaker (optionnel) | 15–25 Go |
| **Total réaliste (tout compris)** | **~40–60 Go** |
| **Marge restante** | **> 400 Go** (archives pbf, sauvegardes GPX) |

---

## 14. Plan de mise en œuvre

| Phase | Contenu | Durée estimée |
|---|---|---|
| **0. Matériel** | RAM 16 Go si possible, SSD sain, Ethernet branché, sauvegarde des données macOS | 1 h |
| **1. OS** | Installation Debian 13 (clé USB), SSH, firmware, `mbpfan`, Docker Engine + Compose | 2–3 h |
| **2. Données** | Téléchargement extraits Geofabrik ; `valhalla_build_tiles` + `valhalla_build_elevation` (un par un) ; `osm2pgsql` communes/admin ; tests `curl` sur `:8002` | 2 h + 2–4 h de builds |
| **3. Services** | `docker-compose` (Valhalla, PostGIS, app) ; montée en configuration ; script suspend + WoL ; test complet du cycle veille/réveil | 2–3 h |
| **4. App web** | Import GPX, pipeline trace→communes→tunnels→profil, création de trajectoires, calque interdictions | Quelques jours de développement |
| **5. Accès distant** | Installation Tailscale sur serveur + appareils ; ACL pour les 2–3 proches ; test depuis 4G | 1–2 h |
| **6. Optionnels** | Photon (géocodage), tilemaker (carte hors-ligne), cron de mise à jour OSM | À la carte |

**Ordre volontaire** : tout fonctionne « en ligne de commande » dès la phase 3 ; l'app web (phase 4) n'est que l'habillage. Chaque phase est indépendamment testable et réversible.

---

## 15. Annexe A — docker-compose de départ

```yaml
services:
  valhalla:
    image: ghcr.io/valhalla/valhalla:latest
    container_name: valhalla
    ports:
      - "8002:8002"
    volumes:
      - ./valhalla/custom_files:/custom_files   # valhalla_tiles.tar + config
    restart: unless-stopped

  postgis:
    image: postgis/postgis:16-3.4
    container_name: postgis
    environment:
      POSTGRES_DB: gpx
      POSTGRES_USER: gpx
      POSTGRES_PASSWORD: change_me          # à personnaliser, jamais exposer hors Tailscale
    volumes:
      - pgdata:/var/lib/postgresql/data
    restart: unless-stopped

  app:
    build: ./app                             # votre petite app FastAPI/Express
    container_name: osmapp
    ports:
      - "8080:8080"
    depends_on:
      - valhalla
      - postgis
    restart: unless-stopped

volumes:
  pgdata:
```

Points de configuration Valhalla (dans `custom_files/valhalla.json`) : `mjolnir.tile_extract` pointant vers `valhalla_tiles.tar`, deux costings disponibles par défaut ; activer l'élévation via `additional_elevation` pour le profil altimétrique dans les réponses de route.

---

## 16. Annexe B — exemples de requêtes API

**Détection des tunnels le long d'un GPX** (`trace_attributes`, filtre volontairement minimal) :

```bash
curl -s http://localhost:8002/trace_attributes \
  -H 'Content-Type: application/json' \
  -d '{
    "shape": [{"lat": 43.61, "lon": 5.42}, {"lat": 43.62, "lon": 5.44}],
    "costing": "bicycle",
    "shape_format": "polyline6",
    "filters": {
      "action": "include",
      "attributes": [
        "edge.way_id", "edge.names", "edge.road_class",
        "edge.tunnel", "edge.bridge", "edge.surface",
        "edge.length", "edge.speed"
      ]
    }
  }'
```

**Profil altimétrique d'une trace** (re-échantillonnage local, sans Internet) :

```bash
curl -s http://localhost:8002/height \
  -H 'Content-Type: application/json' \
  -d '{
    "range": true,
    "shape": [{"lat": 43.61, "lon": 5.42}, {"lat": 43.65, "lon": 5.50}]
  }'
```

**Itinéraire vélo de route paramétré** :

```bash
curl -s http://localhost:8002/route \
  -H 'Content-Type: application/json' \
  -d '{
    "locations": [{"lat": 43.60, "lon": 5.42}, {"lat": 43.95, "lon": 5.20}],
    "costing": "bicycle",
    "costing_options": {
      "bicycle": {
        "bicycle_type": "Road",
        "use_hills": 0.5,
        "avoid_bad_surfaces": 0.8
      }
    }
  }'
```

**Communes traversées côté PostGIS** (principe) :

```sql
SELECT c.nom, ST_Length(ST_Intersection(t.geog::geometry, c.geom)::geography) / 1000 AS km
FROM communes c, (SELECT ST_MakeLine(geom ORDER BY idx) AS geom FROM trace_points WHERE trace_id = 42) t
WHERE ST_Intersects(t.geom, c.geom)
ORDER BY km DESC;
```

---

*Document généré le 4 novembre 2026 — recommandation initiale, à ajuster après la phase 1 selon les mesures réelles du matériel.*
