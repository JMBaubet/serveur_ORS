# Installation complète du serveur Hermes — V3.3

**Version 3.3 — 20 novembre 2026**

> **Objet.** Ce document décrit la réinstallation **from scratch** du serveur
> `hermes` sur un Mac mini mi-2012 (8 Go de RAM), puis sur la machine de
> développement, avec une séquence de scripts idempotents et une validation
> de bout en bout sur le dataset **Monaco**.
>
> **Ce que cette version corrige par rapport à `MINST V1.2`** :
> - le template `ors@.service` est fourni et installé (cause racine de
>   l'incident « `ors@Monaco.service` introuvable ») ;
> - les permissions de `/srv/hermes` sont traitées comme un invariant
>   (cause racine des erreurs 500 sur `/admin/`) ;
> - `Group=hermes-datasets` pour ORS, et non `Group=ors` ;
> - ORS n'écoute que sur `127.0.0.1:8002` ; l'API n'écoute que sur l'IP
>   Tailscale ;
> - les chemins `graphs/`, `elevation_cache/`, `logs/` sont créés avant
>   tout démarrage (évite l'échec systemd `226/NAMESPACE`) ;
> - `IDLE_GRACE_MINUTES` est lu dans `hermes.conf` (source unique) ;
> - le hook de reprise est un hook `systemd-sleep`, plus fiable qu'un
>   drop-in sur `systemd-suspend.service` ;
> - inventaire de paquets strictement serveur, sans desktop ;
> - SSH sans mot de passe dès le premier boot, puis durcissement contrôlé ;
> - **version 3.1** : ajout des payloads `.tar` (`/etc/hermes`,
>   `/srv/hermes`, `/opt/hermes-api`, éléments système), des scripts
>   `11_export_payloads.sh` / `12_restore_payloads.sh`, de la procédure
>   clé USB et de l'audit d'ordonnancement des scripts ;
> - **version 3.2** : corrections issues du retour d'installation 3.1.1 —
>   SSH au premier boot, montage USB, APT IPv4, `dkms`, alias SSH
>   LAN/VPN, VPN sur Ethernet, résultats attendus, `sudo visudo`,
>   `12_restore_payloads` en phase 4.5, pré-téléchargement Monaco via
>   l'IHM, HTTP 200 de `/aux/prepare`, restauration `/srv/hermes` opt-in ;
> - **version 3.3** : remplacement de ZeroTier par Tailscale, authenticité
>   du nœud via auth key, bind de l'API sur l'IP Tailscale, reprise
>   automatique après retour du courant et `fsck.repair=yes` ciblé ;
> - **correctif 3.3** : ajout de `AF_NETLINK` au sandbox `hermes-api`,
>   requis par `ip -br addr` dans le contrôle de disponibilité Tailscale.

---

## Table des matières

1. [Objet, périmètre et livrables](#1-objet-périmètre-et-livrables)
2. [Architecture cible](#2-architecture-cible)
3. [Matériel, système et hypothèses](#3-matériel-système-et-hypothèses)
4. [Inventaire des paquets — contexte serveur uniquement](#4-inventaire-des-paquets--contexte-serveur-uniquement)
5. [Séquencement des phases](#5-séquencement-des-phases)
6. [Phase 0 — Préparation et installation automatisée](#6-phase-0--préparation-et-installation-automatisée)
7. [Phase 1 — Base système](#7-phase-1--base-système)
8. [Phase 2 — SSH sans mot de passe](#8-phase-2--ssh-sans-mot-de-passe)
9. [Phase 3 — Réseau et Tailscale](#9-phase-3--réseau-et-tailscale)
10. [Phase 4 — Utilisateurs, groupes et permissions](#10-phase-4--utilisateurs-groupes-et-permissions)
11. [Phase 5 — Service de routage ORS](#11-phase-5--service-de-routage-ors)
12. [Phase 6 — Contrôleur hermes-api et IHM admin](#12-phase-6--contrôleur-hermes-api-et-ihm-admin)
13. [Phase 7 — Veille automatique et Wake-on-LAN](#13-phase-7--veille-automatique-et-wake-on-lan)
14. [Phase 8 — Datasets from scratch : Monaco](#14-phase-8--datasets-from-scratch--monaco)
15. [Phase 9 — Validation finale](#15-phase-9--validation-finale)
16. [Phase 10 — Sauvegarde et restauration](#16-phase-10--sauvegarde-et-restauration)
17. [Annexes](#17-annexes)

---

## 1. Objet, périmètre et livrables

### 1.1 Ce que le serveur héberge

Le serveur `hermes` regroupe trois fonctions :

1. **Routage ORS** — OpenRouteService 9.9.0, moteur de calcul d'itinéraires
   basé sur OpenStreetMap. Une instance ORS est démarrée **par dataset**
   via le template `ors@.service` (ex. `ors@Monaco.service`).
2. **API hermes-api** — contrôleur FastAPI (port 9000) qui expose :
   - un **niveau user**, sans token, pour les calculs et la lecture ;
   - un **niveau admin**, protégé par `X-Admin-Token`, pour le catalogue
     Geofabrik, le téléchargement des `osm.pbf` et la gestion des régions.
3. **IHM d'administration** — servie par la même application sur `/admin/`.
   Elle permet de télécharger les fichiers `osm.pbf` depuis Geofabrik,
   de suivre la progression et de gérer les régions.

### 1.2 Périmètre

| Inclus | Exclu |
|---|---|
| Installation d'Ubuntu Server 24.04.5 sur Mac mini 2012 | Installation d'un bureau graphique sur la production |
| Configuration réseau filaire, Wi-Fi de secours, Tailscale | Configuration de la box / du routeur |
| Réinstallation from scratch avec Tailscale | Migration en place d'une installation ZeroTier existante |
| Comptes de service, permissions, sudoers | Gestion des secrets hors du serveur |
| ORS, hermes-api, IHM admin, veille, WoL | Application cliente Mac M1 |
| Téléchargement et construction des datasets | Récupération d'un jeu de données existant |
| Validation sur Monaco, puis PACA | Modification des algorithmes métier |

> **Jeux de données.** Aucun dataset n'est fourni. Ils sont **reproduits
> from scratch** par l'API : téléchargement Geofabrik → `osmium merge` →
> graphe ORS → artefacts auxiliaires. Monaco sert de test de référence
> (PBF ~700 Ko, build ~15 s). PACA est le cas dimensionnant (PBF ~374 Mo,
> graphe ~922 Mo, cache SRTM ~704 Mo, build ~12 min).

### 1.3 Livrables du bundle

```
installation_v3/
├── INSTALLATION_HERMES_V3.3.md    ← ce document
├── hermes-api-contract.md          ← contrat API v1.11
├── hermes-api-evolutions.md        ← évolutions demandées par l’IHM
├── sequencement.md                 ← états datasets et séquences API
├── PROCEDURE_REPRISE_COUPURE.md   ← reprise et test après coupure
├── README.md                       ← démarrage rapide
├── config/
│   ├── hermes.env.example          ← paramètres de site (à copier)
│   ├── hermes.conf.template        ← configuration API/ORS/veille
│   ├── autoinstall.yaml.example    ← user-data de la clé USB
│   ├── netplan.yaml.example        ← exemple de configuration réseau
│   └── sshd_config.d/              ← durcissement SSH
├── payload/
│   ├── README.md                   ← mode d'emploi des payloads
│   ├── hermes-api-code.tar.gz      ← code applicatif propre (phase 6)
│   ├── opt-hermes-api.tar.gz       ← snapshot /opt/hermes-api (sans venv)
│   ├── etc-hermes.tar.gz           ← /etc/hermes (généré avec sudo)
│   ├── srv-hermes-config.tar.gz    ← /srv/hermes sans artefacts (sudo)
│   ├── system-extras.tar.gz        ← unités/sudoers/SSH/Netplan (sudo)
│   ├── ors-jar.tar.gz              ← /srv/hermes/ors.jar (sudo)
│   ├── map-matching-2.tar.gz       ← /opt/map-matching-2 (sudo)
│   └── requirements.txt            ← dépendances Python figées
└── scripts/
    ├── lib/common.sh
    ├── 00_preflight.sh
    ├── 00b_mount_cidata.sh          ← montage de la clé USB
    ├── 01_base_system.sh
    ├── 02_ssh_keyauth.sh
    ├── 02b_power_recovery.sh        ← reprise après coupure secteur
    ├── 03_network_tailscale.sh
    ├── 04_users_permissions.sh
    ├── 05_ors_service.sh
    ├── 06_hermes_api_admin.sh
    ├── 07_idle_wol.sh
    ├── 08_datasets_monaco.sh
    ├── 09_validation.sh
    ├── 10_backup.sh
    ├── 11_export_payloads.sh       ← à lancer sur le DÉVELOPPEMENT (sudo)
    └── 12_restore_payloads.sh      ← à lancer sur la PRODUCTION (sudo)
```

Tous les scripts sont **idempotents** : ils peuvent être rejoués sans
détruire l'existant. Ils refusent de s'exécuter sans `sudo` lorsque c'est
nécessaire, journalisent dans `/var/log/hermes/` et s'arrêtent au premier
échec.

> **Deux outils de transport, pas deux phases.** `11_export_payloads.sh`
> s'exécute sur le serveur de développement pour figer `/etc/hermes`,
> `/srv/hermes`, `/opt/hermes-api` et les éléments hors paquets.
> `12_restore_payloads.sh` s'exécute sur la production après la phase 4.
> Il ne restaure **pas** `/srv/hermes` par défaut : `--with-srv` est
> réservé à une reprise après sinistre, avec confirmation.
> Ils sont décrits en section 16.

### 1.4 Historique V3.2 et décisions V3.3

| # | Remarque 3.1.1 | Correction intégrée jusqu'en V3.3 |
|---|---|---|
| 1 | SSH sans mot de passe impossible au premier boot | §6.8.1 : `ssh-copy-id` ou dépôt console ; vérification `grep ssh-ed25519 autoinstall.yaml` |
| 2 | Monter la clé USB avant les scripts | §6.8.2 + `00b_mount_cidata.sh` |
| 3 | Erreurs APT IPv6 `2620:...` | `Acquire::ForceIPv4`, retries, `dpkg --configure -a` dans `common.sh`/`01` |
| 4 | `dkms status` absent | commande conditionnelle ; `dkms` installé avec Broadcom |
| 5 | `.ssh/config` Tailscale avant la phase 3 | alias `hermes-lan` puis `hermes` ; tunnel après phase 3 |
| 6 | Tailscale passe par le Wi-Fi | neutralisation de tous les Netplan, contrôle `ip route show default`, `STRICT_ETHERNET` |
| 7 | Résultats attendus manquants ; `visudo -c` sans sudo | §10.6 + Annexe G ; `sudo visudo -c` |
| 8 | `12_restore_payloads.sh` absent du déroulé | §10.7 Phase 4.5 |
| 9 | PBF Monaco téléchargé via l'IHM | §14.0 Phase 8.0 + `08 --skip-region` |
| 10 | `aux/prepare → 200` traité comme erreur | `08` accepte 200/202/409 et lit `status` |
| 11 | `/srv/hermes` restauré en from scratch | `12` ne restaure plus `/srv` par défaut ; `--with-srv` avec confirmation |
| 12 | ZeroTier imposait un contrôleur et un ID de réseau | Le transport privé est désormais Tailscale |
| 13 | API liée à une IP VPN codée en dur | `TAILSCALE_IP` est détectée et contrôlée en phase 3 |
| 14 | Coupure secteur bloquant possible sur fsck | Phase 2.5 : démarrage au retour du courant et `fsck.repair=yes` |

---

## 2. Architecture cible

### 2.1 Vue d'ensemble

```mermaid
flowchart LR
    subgraph Client["Poste client (Mac M1 ou LAN)"]
        APP["Application cliente"]
        BROWSER["Navigateur<br/>/admin/"]
        TUNNEL["Tunnel SSH<br/>localhost:9000"]
    end

    subgraph TS["Tailnet — 100.64.0.0/10"]
        TSIP["hermes<br/>100.118.62.10"]
    end

    subgraph SRV["Serveur hermes"]
        API["hermes-api<br/>FastAPI :9000<br/>écoute IP Tailscale"]
        ORS["ORS<br/>127.0.0.1:8002"]
        ADMIN["IHM admin<br/>/admin/"]
        DATA["/srv/hermes<br/>pbf, datasets,<br/>polygons, logs"]
    end

    GF["Geofabrik<br/>download.geofabrik.de"]

    APP --> TUNNEL
    BROWSER --> TUNNEL
    TUNNEL --> TSIP
    TSIP --> API
    APP -->|HTTPS/HTTP via tailnet| TSIP
    BROWSER -->|"port 9000 autorisé"| TSIP
    API --> ORS
    API --> DATA
    API --> ADMIN
    ADMIN -->|"X-Admin-Token"| API
    API -->|"téléchargement PBF"| GF
    ORS --> DATA
```

**Règles d'exposition** :

- Aucun port n'est exposé sur le LAN. L'API écoute **uniquement** sur l'IP
  Tailscale ; ORS écoute **uniquement** sur `127.0.0.1`.
- Tous les appareils du tailnet peuvent joindre directement
  `http://hermes:9000/admin/` ou `http://100.118.62.10:9000/admin/`.
- Un tunnel reste disponible pour éviter le bind direct côté client :
  `ssh -N -L 9000:100.118.62.10:9000 jmbaubet@hermes`.
- Tailscale fournit le transport privé ; SSH fournit l'authentification
  par clé et le tunnel optionnel.

### 2.2 Deux niveaux d'API

```mermaid
flowchart TB
    subgraph USER["Niveau user — sans token"]
        U1["GET /api/v1/ping"]
        U2["GET /api/v1/datasets"]
        U3["GET /api/v1/datasets/{id}"]
        U4["POST /api/v1/communes/detect"]
        U5["POST /api/v1/tunnels/detect"]
        U6["GET /api/v1/instances"]
    end

    subgraph ADMIN["Niveau admin — X-Admin-Token"]
        A1["GET /api/v1/geofabrik/regions"]
        A2["POST /api/v1/regions"]
        A3["PUT / DELETE /api/v1/regions/{id}"]
        A4["GET /api/v1/regions/downloads/{job}"]
        A5["POST /api/v1/regions/downloads/{job}/cancel"]
        A6["POST /api/v1/regions/downloads/{job}/resume"]
    end

    TOKEN["ADMIN_TOKEN<br/>/etc/hermes/hermes.conf<br/>64 caractères hex"] --> ADMIN
    USER --> API["hermes-api"]
    ADMIN --> API
```

> **Contrat réel du code livré.** Le token protège les routes de gestion
> des régions et du catalogue Geofabrik (`auth.py`). Les routes de calcul
> (`communes`, `tunnels`), de lecture des datasets et de gestion des
> instances sont accessibles sans token. La route
> `POST /datasets/{id}/aux/prepare` est également sans token dans le code
> actuel ; si l'installation doit être durcie, voir l'annexe D.3.

### 2.3 Arborescence des données

```mermaid
flowchart TB
    ROOT["/srv/hermes<br/>root:root 755"]
    PBF["pbf/<br/>monaco.osm.pbf<br/>regions.json<br/>.downloads/"]
    DS["datasets/<br/>Monaco/<br/>PACA/"]
    POLY["polygons/<br/>zones GeoJSON"]
    LOGS["logs/<br/>Monaco.log"]
    JAR["ors.jar<br/>ors:ors 750"]

    ROOT --> PBF
    ROOT --> DS
    ROOT --> POLY
    ROOT --> LOGS
    ROOT --> JAR

    subgraph DSONE["datasets/Monaco/"]
        MERGED["merged.osm.pbf"]
        CFG["ors-config.yml"]
        MAN["manifest.json"]
        GRAPH["graphs/"]
        ELEV["elevation_cache/"]
        DLOGS["logs/"]
        COM["communes.geojson"]
        TUN["tunnels-logiques.json"]
        MM["mm/"]
    end
```

---

## 3. Matériel, système et hypothèses

### 3.1 Machine de production

| Élément | Valeur | Remarque |
|---|---|---|
| Modèle | Mac mini mi-2012 | i5 2,5 GHz, 8 Go de RAM |
| Disque | SSD ≥ 128 Go (référence 512 Go) | GPT, sans LVM |
| Réseau | Ethernet `enp1s0f0` (ou `enp2s0`, `eno1`…) | IP statique, métrique 100 |
| Wi-Fi | Broadcom BCM4331 | **Optionnel** ; pilote propriétaire `wl` |
| Bluetooth | Partagé avec le contrôleur Broadcom | **Optionnel** ; clavier Apple |
| Firmware | UEFI, Secure Boot **désactivé** | Obligatoire pour `wl` non signé |
| Wake-on-LAN | Activé dans le firmware | « Wake for network access » |
| Alimentation | Secteur permanent | La veille S3 est utilisée, pas l'extinction |
| Système | Ubuntu Server 24.04.5 LTS | Noyau **GA 6.8** |

### 3.2 Machine de développement

La machine de bureau actuelle sert de **serveur de développement** :

- interface graphique et outil d'IA pour le développement ;
- mêmes services, mêmes chemins, mêmes scripts ;
- les paquets desktop (`ubuntu-desktop-minimal`, GNOME, etc.) sont
  **tolérés** sur cette machine mais **exclus** de la production ;
- les noms d'interfaces peuvent différer (`wls1`, `enp2s0`, etc.) : les
  scripts les détectent automatiquement.

### 3.3 Hypothèses à vérifier avant de commencer

| Hypothèse | Comment la vérifier |
|---|---|
| Ubuntu 24.04.5 | `lsb_release -d` |
| Noyau GA 6.8 | `uname -r` (doit commencer par `6.8`) |
| Secure Boot désactivé | `mokutil --sb-state` |
| Disque non LVM | `sudo pvs` → « No physical volume found » |
| Ethernet actif | `ip -br link show` |
| Accès Internet | `curl -I https://download.geofabrik.de` |
| Aucun service sur 8002/9000 | `ss -tlnp \| grep -E ':(8002\|9000)'` |

> **Point d'attention noyau.** Ubuntu 24.04.5 peut installer le noyau HWE
> 6.17. Le pilote `broadcom-sta-dkms` 23ubuntu1.1 est incompatible avec ce
> noyau. Si le Wi-Fi Broadcom est utilisé, rester sur `linux-generic`
> (GA 6.8) ou passer à `broadcom-sta-dkms` 23ubuntu1.2. Si le serveur est
> filaire uniquement, le HWE n'est pas un problème, mais la production
> reste plus légère et plus prévisible avec le noyau GA.

### 3.4 Différences entre développement et production

| Élément | Développement (bureau) | Production (Mac mini 2012) |
|---|---|---|
| Interface graphique | Autorisée | **Interdite** |
| Outil d'IA / IDE | Autorisé | Absent |
| Paquets desktop | Tolérés | Exclus |
| Noyau | GA ou HWE | **GA 6.8** |
| Wi-Fi Broadcom | Possible | `WITH_WIFI=0` recommandé |
| Bluetooth | Possible | `WITH_BLUETOOTH=0` recommandé |
| `mbpfan` | Inutile (non Apple) | `WITH_MBPFAN=1` |
| RAM | 11 Go (machine actuelle) | 8 Go |
| Rôle | Mise au point, tests | Service permanent |
| Chemins, services, scripts | Identiques | Identiques |

Les scripts détectent les interfaces et le matériel : le même bundle
s'applique aux deux machines, seules les variables de `hermes.env`
changent. La phase 2.5 refuse volontairement de modifier une machine qui
n'est pas un `Macmini6,1` ou `Macmini6,2`; sur le poste de développement,
l'utiliser avec `--dry-run` ou `--skip-poweron`.

---

## 4. Inventaire des paquets — contexte serveur uniquement

### 4.1 Principe

La production doit être **la plus légère possible**. On installe donc :

- Ubuntu Server **sans bureau** ;
- uniquement les paquets nécessaires aux services ;
- avec `--no-install-recommends` pour éviter les dépendances décoratives ;
- les paquets optionnels (Wi-Fi, Bluetooth, ventilateur) sont pilotés par
  des variables de `hermes.env`.

Le script `01_base_system.sh` applique cette liste et écrit l'inventaire
réel dans `/var/log/hermes/packages-manual.txt`.

### 4.2 Paquets obligatoires

| Paquet | Rôle | Phase | Justification |
|---|---|---|---|
| `openssh-server` | Accès distant | 0/1 | Administrer le serveur sans console |
| `curl` | Téléchargements, tests HTTP | 1 | ORS, Tailscale, API, Geofabrik |
| `wget` | Téléchargements de secours | 1 | Utile en diagnostic |
| `gnupg`, `ca-certificates`, `apt-transport-https`, `lsb-release` | Dépôts et TLS | 1 | Dépôt Tailscale, vérification HTTPS |
| `ethtool` | Wake-on-LAN | 7 | `ethtool --change <if> wol g` |
| `mokutil` | Diagnostic Secure Boot | 0/1 | Vérifier la compatibilité `wl` |
| `dmidecode`, `pciutils` | Identification matérielle | 1/3 | Détection Mac mini et carte Broadcom |
| `jq` | Lecture JSON | 1 | Scripts de validation et d'exploitation |
| `acl` | ACL POSIX | 1/4 | `setfacl` sur `/srv/hermes` |
| `python3`, `python3-venv`, `python3-pip` | Runtime API | 1/6 | FastAPI, uvicorn, shapely |
| `python3-yaml` | Validation Netplan | 1 | Contrôle syntaxique des YAML |
| `osmium-tool` | Traitement PBF | 1/8 | `merge`, `extract`, `tags-filter`, `export` |
| `openjdk-17-jre-headless` | Runtime ORS | 1/5 | ORS 9.9.0 exige Java 17 |
| `libfuse2t64` | AppImage map_matching_2 | 1/6 | FUSE pour le binaire `--prepare` |
| `tailscale` | Réseau privé et service `tailscaled` | 3 | Accès distant sans port LAN |
| `linux-generic` | Noyau GA 6.8 | 1 | Compatibilité Broadcom et stabilité |

### 4.3 Paquets optionnels

| Paquet | Variable | Quand l'installer | Coût |
|---|---|---|---|
| `mbpfan` | `WITH_MBPFAN=1` | Mac mini : contrôle du ventilateur | Faible |
| `broadcom-sta-dkms` + `linux-headers-$(uname -r)` | `WITH_WIFI=1` | Wi-Fi Broadcom utilisé | Moyen (DKMS) |
| `wpasupplicant` | `WITH_WIFI=1` | Wi-Fi Netplan | Faible |
| `bluez`, `bluetooth` | `WITH_BLUETOOTH=1` | Clavier Bluetooth Apple | Faible |
| `unattended-upgrades` | `WITH_UNATTENDED_UPGRADES=1` | Mises à jour de sécurité | Faible |
| `ufw` | manuel | Défense en profondeur | Faible |
| `fail2ban` | manuel | Protection SSH exposé | Faible |
| `smartmontools` | manuel | Surveillance du SSD | Faible |
| `lm-sensors` | manuel | Températures | Faible |

> **Recommandation production.** `WITH_WIFI=0`, `WITH_BLUETOOTH=0`,
> `WITH_MBPFAN=1`, `WITH_UNATTENDED_UPGRADES=1`. Le serveur filaire n'a
> pas besoin du pilote Broadcom ni de BlueZ ; cela supprime une
> compilation DKMS et une dépendance au noyau.
>
> **Clavier Bluetooth Apple.** Si un clavier Bluetooth est utilisé pour
> la console, la procédure de couplage (`bluetoothctl`, PIN à 6 chiffres,
> reconnexion après reprise S3) reste celle de `MINST V1.2` annexe B.
> Elle n'est pas dupliquée ici : elle est indépendante des services
> Hermes et ne concerne que le confort de la console.

### 4.4 Paquets et composants à ne pas installer

| Composant | Raison |
|---|---|
| `ubuntu-desktop-minimal`, `ubuntu-wallpapers`, `gnome-*`, `gdm3` | Bureau inutile sur un serveur |
| `firefox`, `thunderbird`, `libreoffice`, `ibus-*`, `hunspell-*`, `wfrench` | Applications de bureau |
| `linux-generic-hwe-24.04` | Incompatible avec `broadcom-sta-dkms` 23ubuntu1.1 |
| `lvm2`, `mdadm`, `multipath-tools` | Le partitionnement cible est GPT simple |
| `docker.io`, `containerd` | Non utilisés |
| `apache2`, `nginx` | FastAPI/uvicorn sert directement l'API et l'IHM |
| `postgresql`, `mysql-server` | Aucune base de données : l'état est dans des fichiers JSON |
| `nodejs`, `npm` | Aucun frontend à builder ; les templates sont servis tels quels |
| `snapd` | Optionnel : à purger après installation si aucun snap n'est utilisé |
| `zcode`, outils d'IA | Uniquement sur la machine de développement |

> **Attention.** Sur la machine de développement actuelle, `zcode`,
> `ubuntu-desktop-minimal`, les paquets GNOME et les snaps sont présents.
> Ce ne sont **pas** des prérequis des services. La production ne doit pas
> les recevoir.

### 4.5 Empreinte disque indicative

| Élément | Taille |
|---|---|
| Ubuntu Server minimal | ~2,0 à 2,8 Go |
| Paquets obligatoires | ~450 Mo |
| ORS `ors.jar` | ~87 Mo |
| `map_matching_2` AppImage | ~8 Mo |
| Dataset Monaco (graphe + cache + aux) | ~20 à 40 Mo |
| Dataset PACA (graphe + cache SRTM) | ~1,6 Go |
| PBF PACA source | ~374 Mo |
| Marge recommandée | ≥ 10 Go libres |

### 4.6 Vérifier l'inventaire après installation

```bash
# Paquets installés manuellement (hors dépendances automatiques)
apt-mark showmanual | sort

# Taille des répertoires de données
du -sh /srv/hermes/*

# Services réellement actifs
systemctl list-units --type=service --state=running --no-pager
```

---

## 5. Séquencement des phases

```mermaid
flowchart TD
    P0["Phase 0<br/>Préflight + autoinstall<br/>(00_preflight.sh)"]
    P1["Phase 1<br/>Base système<br/>(01_base_system.sh)"]
    P2["Phase 2<br/>SSH par clé<br/>(02_ssh_keyauth.sh)"]
    P25["Phase 2.5<br/>Reprise secteur<br/>(02b_power_recovery.sh)"]
    P3["Phase 3<br/>Réseau + Tailscale<br/>(03_network_tailscale.sh)"]
    P4["Phase 4<br/>Users + permissions<br/>(04_users_permissions.sh)"]
    P5["Phase 5<br/>ORS<br/>(05_ors_service.sh)"]
    P6["Phase 6<br/>hermes-api + admin<br/>(06_hermes_api_admin.sh)"]
    P7["Phase 7<br/>Veille + WoL<br/>(07_idle_wol.sh)"]
    P8["Phase 8<br/>Dataset Monaco<br/>(08_datasets_monaco.sh)"]
    P9["Phase 9<br/>Validation<br/>(09_validation.sh)"]
    P10["Phase 10<br/>Sauvegarde<br/>(10_backup.sh)"]

    P0 --> P1 --> P2 --> P25 --> P3 --> P4 --> P5 --> P6 --> P7 --> P8 --> P9 --> P10
```

| Phase | Script | root | Durée indicative | Idempotent | Dépend de |
|---|---|---|---|---|---|
| 0 | `00_preflight.sh` | non | 1 min | oui | — |
| 0 | `autoinstall.yaml` | — | 10–15 min | — | clé USB |
| 0.5 | `00b_mount_cidata.sh` | oui | < 1 min | oui | clé USB |
| 1 | `01_base_system.sh` | oui | 5–15 min | oui | phase 0 |
| 2 | `02_ssh_keyauth.sh` | oui | 1 min | oui | phase 1 |
| 2.5 | `02b_power_recovery.sh` | oui | < 1 min | oui | phase 2 |
| 3 | `03_network_tailscale.sh` | oui | 2–5 min | oui | phase 2.5 |
| 4 | `04_users_permissions.sh` | oui | < 1 min | oui | phase 3 |
| 4.5 | `12_restore_payloads.sh` | oui | < 1 min | oui | phase 4 (optionnel) |
| 5 | `05_ors_service.sh` | oui | 2–5 min | oui | phase 4 |
| 6 | `06_hermes_api_admin.sh` | oui | 3–8 min | oui | phase 5 |
| 7 | `07_idle_wol.sh` | oui | < 1 min | oui | phase 6 |
| 8.0 | IHM `/admin/` (téléchargement PBF) | — | 1–2 min | — | phase 6 |
| 8 | `08_datasets_monaco.sh` | oui | 2–5 min | oui | phase 7 |
| 9 | `09_validation.sh` | oui | 1–2 min | oui | phase 8 |
| 10 | `10_backup.sh` | oui | < 1 min | oui | phase 9 |

### 5.1 Règle d'ordonnancement

**Aucun script ne doit modifier, `chmod`er ou `chown`er un fichier créé par
un script d'une phase ultérieure.** Chaque script ne dépend que de la
phase courante et des phases précédentes.

Chaque phase vérifie ses prérequis au démarrage via `require_paths()` et
s'arrête avec un message explicite si une phase antérieure manque. Cela
évite les installations partielles où un script « réussit » en s'appuyant
sur un fichier qui n'existe pas encore.

### 5.2 Matrice des dépendances

| Script | Crée / modifie | Prérequis vérifiés | Rejouable |
|---|---|---|---|
| `00_preflight.sh` | Rapport de diagnostic uniquement | — | oui |
| `00b_mount_cidata.sh` | Montage `/mnt/cidata` | clé USB | oui |
| `01_base_system.sh` | `hermes.env`, **squelette `hermes.conf`**, sysctl, journald, paquets | Ubuntu 24.04 | oui |
| `02_ssh_keyauth.sh` | `authorized_keys`, drop-in SSH | `hermes.env` (01) | oui |
| `02b_power_recovery.sh` | registre LPC, `hermes-power-on.service`, GRUB `fsck.repair=yes` | `Macmini6,1`/`6,2`, GRUB, `hermes.env` | oui |
| `03_network_tailscale.sh` | Netplan, contrôle Ethernet, blacklist Wi-Fi, Tailscale, `TAILSCALE_IP` | `hermes.env` (01) | oui |
| `04_users_permissions.sh` | comptes, groupes, `/srv/hermes`, sudoers | `hermes.env` (01) | oui |
| `05_ors_service.sh` | `ors.jar`, template `ors@.service` | `hermes.conf` (01), `/srv/hermes`, comptes (04) | oui |
| `06_hermes_api_admin.sh` | `/opt/hermes-api`, venv, `map_matching_2`, complète `hermes.conf`, `hermes-api.service` | `hermes.conf` (01), 4 répertoires et comptes (04) | oui |
| `07_idle_wol.sh` | `wol.service`, wrappers, `secure_path`, unités idle, hook de reprise | `hermes.conf` (01/06), script idle (06) | oui |
| `08_datasets_monaco.sh` | Dataset via l'API (ou PBF existant avec `--skip-region`), logs | API (06), `hermes.conf` (01/06) | oui (statuts) |
| `09_validation.sh` | Rapport uniquement | tout l'existant | oui |
| `10_backup.sh` | Archives de sauvegarde | tout l'existant | oui |
| `11_export_payloads.sh` | Archives de transport (développement) | état du serveur de développement | oui |
| `12_restore_payloads.sh` | Restauration des archives (production), `/srv` **non** restauré par défaut | phase 4 recommandée | oui |

### 5.3 Résultat de l'audit d'ordonnancement

L'audit des `chmod`, `chown`, `install -m`, `tee` et `tar` de chaque script
confirme qu'**aucun script n'agit sur un fichier créé par un script
ultérieur**. Le seul cas de dépendance avant/arrière détecté était :

- `ors@.service` (phase 5) référence
  `EnvironmentFile=/etc/hermes/hermes.conf`, alors que ce fichier était
  créé en phase 6.

**Correction appliquée :** la phase 1 crée désormais le squelette
`/etc/hermes/hermes.conf` (`root:root 600`, `ADMIN_TOKEN` vide,
`API_HOST=127.0.0.1`). La phase 5 trouve donc son `EnvironmentFile`, et la
phase 6 se contente de compléter le token et l'IP Tailscale.

Les autres points vérifiés :

- la phase 7 modifie `hermes.conf`, créé en phase 1 puis complété en
  phase 6 — dépendance **arrière**, autorisée ;
- la phase 6 applique `chmod` sur `/opt/hermes-api`, qu'elle vient de
  créer — même phase ;
- la phase 10 sauvegarde des fichiers créés par les phases 1 à 7 —
  dépendance arrière ;
- la phase 8 ne crée pas de fichier système ; elle utilise l'API de la
  phase 6 ;
- la phase 9 est en lecture seule.

Détail des cibles `chmod`/`chown` :

| Script | Cibles | Créées par |
|---|---|---|
| 01 | `hermes.env`, `hermes.conf`, `99-hermes.conf` sysctl/journald | 01 |
| 02 | `.ssh`, `authorized_keys`, drop-in SSH | 02 (compte créé par autoinstall) |
| 03 | `99-hermes.yaml`, blacklist Broadcom | 03 |
| 04 | `/srv/hermes*`, sudoers, comptes/groupes | 04 |
| 05 | `ors.jar`, `ors@.service` | 05 ; comptes en 04 (arrière) |
| 06 | `/opt/hermes-api*`, `map_matching_2`, `hermes.conf`, unité API | 06 ; `hermes.conf` aussi 01 (arrière) |
| 07 | `wol.service`, wrappers, `secure_path`, unités idle, hook, `hermes.conf` | 07 ; script idle en 06, `hermes.conf` en 01/06 (arrière) |
| 08 | aucun `chmod`/`chown` | — |
| 09 | aucun `chmod`/`chown` | — |
| 10 | répertoire de sauvegarde | 10 |
| 11 | aucun `chmod`/`chown` (lecture) | — |
| 12 | chemins restaurés | 12 (même script) |

**Conclusion : aucun `chmod`/`chown` d'un script n ne vise un fichier créé
par un script n+1.**

---

## 6. Phase 0 — Préparation et installation automatisée

### 6.1 Vue d'ensemble

```mermaid
sequenceDiagram
    participant Mac as Mac M1
    participant USB as Clé USB CIDATA
    participant Srv as Mac mini
    participant SSH as sshd

    Mac->>Mac: ssh-keygen (clé ed25519)
    Mac->>Mac: openssl passwd -6 (hash admin)
    Mac->>Mac: Remplir autoinstall.yaml
    Mac->>USB: user-data + meta-data
    Mac->>Srv: Boot USB → autoinstall
    Srv->>Srv: Ubuntu Server 24.04.5
    Srv->>SSH: sshd démarre
    Srv->>Srv: Clé publique dans authorized_keys
    Mac->>SSH: ssh jmbaubet@192.168.1.210
    SSH-->>Mac: session sans mot de passe
```

### 6.2 Prérequis

- Mac M1 (ou poste Linux) avec accès administrateur ;
- clé USB ≥ 16 Go ;
- ISO `ubuntu-24.04.5-live-server-amd64.iso` (~3,8 Go) ;
- câble Ethernet ;
- accès au réseau cible et à Internet ;
- les valeurs du site : IP, passerelle, DNS, SSID/mot de passe Wi-Fi
  (si Wi-Fi), compte Tailscale et capacité à générer une auth key ;
- l'ancien nœud `hermes`, s'il existe encore, doit être supprimé ou
  renommé dans la console Tailscale avant le nouvel enregistrement.

### 6.3 Relever les interfaces et l'adresse MAC

Avant de rédiger `autoinstall.yaml`, démarrer la machine cible sur la clé
en mode **« Try or Install Ubuntu Server »** (sans `autoinstall`), puis
ouvrir un shell (`Alt+F2`).

```bash
ip -br link show
ip -br addr show
lspci -nn | grep -i -E 'network|wireless|ethernet'
cat /sys/class/net/*/address
```

Noter :

| Élément            | Valeur Mac mini                         | Valeur Imac 27"                          |
| ------------------ | --------------------------------------- | ---------------------------------------- |
| Interface Ethernet | `enp1s0f0 Broadcom BCM57766`            | `enp2s0 Broadcom BCM5764M`               |
| MAC Ethernet       | `68:5b:35:a8:5c:65` (nécessaire au WoL) | `3c:07:54:4b:ee:37` (nécessaire au WoL)  |
| Interface Wi-Fi    | `wlp2s0b1`                              | `wls1`                                   |
| MAC Wi-Fi          | `a8:86:dd:a5:8b:07`                     | `d8:30:62:59:e3:a7`                      |
| Carte Wi-Fi        | `BCM4331` (Broadcom )                   | `Qualcomm Atheros AR928X` (~~Broadcom~~) |
| Disque système     | `________________`                      | `________________`                       |
|                    |                                         |                                          |

> **Important.** L'adresse MAC Ethernet est indispensable pour le
> Wake-on-LAN. Elle ne se déduit pas de l'IP.

### 6.4 Générer la clé SSH et le hash du mot de passe

Sur le Mac :

```bash
# Clé SSH sans passphrase (ou avec passphrase, au choix)
ssh-keygen -t ed25519 -C "mac-hermes"
cat ~/.ssh/id_ed25519.pub

# Hash SHA-512 du mot de passe administrateur (prompt interactif)
openssl passwd -6
# Sortie : $6$<sel>$<hash>
```

> **Sécurité.** Ne jamais passer le mot de passe en argument
> (`openssl passwd -6 "secret"` apparaît dans l'historique). Utiliser le
> prompt interactif.

### 6.5 Remplir `autoinstall.yaml`

Copier `config/autoinstall.yaml.example` et remplacer :

| Placeholder | Valeur |
|---|---|
| `__ETH_IFACE__` | interface relevée en 6.3 |
| `__ETH_CIDR__` | ex. `192.168.1.210/24` |
| `__GATEWAY__` | ex. `192.168.1.254` |
| `__DNS1__`, `__DNS2__` | ex. `223.5.5.5`, `8.8.8.8` |
| `__HOSTNAME__` | `hermes` |
| `__ADMIN_USER__` | `jmbaubet` |
| `__HASH_ADMIN__` | hash généré en 6.4 |
| `__ADMIN_PUBKEY__` | contenu de `id_ed25519.pub` |

Points de contrôle :

- `ssh.authorized-keys` contient la clé publique → **SSH sans mot de passe
  dès le premier boot** ;
- `ssh.allow-pw: true` est conservé jusqu'à la phase 2 (filet de sécurité) ;
- `storage` est en GPT simple, sans LVM ;
- `packages` ne contient que `openssh-server`, `curl`, `ca-certificates` ;
  le reste est installé en phase 1 ;
- aucun paquet desktop n'est présent.

> **Conservation.** Le fichier rempli contient le hash du mot de passe et
> la clé publique SSH (jamais la clé privée). Le conserver hors ligne,
> dans un gestionnaire de secrets ou sur un support chiffré. Ne pas le
> committer en clair.

### 6.6 Préparer la clé USB

Sur macOS :

```bash
diskutil list
# Identifier la clé, par exemple /dev/disk4 (external, physical)
diskutil unmountDisk /dev/disk4
sudo dd if=~/Downloads/ubuntu-24.04.5-live-server-amd64.iso \
        of=/dev/rdisk4 bs=4m status=progress
sync
```

Créer la partition CIDATA (après rebranchement) :

```bash
diskutil list
diskutil unmountDisk /dev/disk4
sudo diskutil eraseVolume MS-DOS CIDATA /dev/disk4s4
```

Copier les fichiers :

```bash
cp autoinstall.yaml /Volumes/CIDATA/user-data
touch /Volumes/CIDATA/meta-data
diskutil unmountDisk /dev/disk4
```

> **Les noms sont obligatoires** : `user-data` et `meta-data` (pas
> `autoinstall.yaml` seul), label `CIDATA` en majuscules.

### 6.7 Lancer l'installation

1. Brancher la clé sur le Mac mini et booter dessus.
2. Une fois le bong entendu, rester appuyer sur la touche  **Option (⌥)** ou la touche **Alt** si vous utilisez un clavier PC 
3. Dans GRUB, sélectionner « Try or Install Ubuntu Server ».
4. Confirmer l'autoinstall 
5. L'installation se déroule sans question (15–20 min).
6. Au reboot, le serveur est accessible en SSH.

### 6.8 Vérifications au premier boot

Depuis le Mac :

```bash
ping -c 3 192.168.1.210
ssh jmbaubet@192.168.1.210 "hostname; id; swapon --show; ip -br addr show"
```

Attendu :

- `hostname` = `hermes` ;
- `jmbaubet` appartient à `sudo` ;
- swap ~8 Go ;
- IP Ethernet `192.168.1.210/24` ;
- connexion **sans mot de passe** grâce à la clé injectée.

#### 6.8.1 Si la clé SSH n'a pas été injectée

Si `ssh` demande encore un mot de passe, la clé n'est pas dans
`authorized_keys` (`autoinstall` non utilisé, placeholder non remplacé,
ou installation manuelle). Depuis le Mac, une seule fois avec le mot de
passe :

```bash
ssh-copy-id -i ~/.ssh/id_ed25519.pub jmbaubet@192.168.1.210
ssh -o PreferredAuthentications=publickey jmbaubet@192.168.1.210
# attendu : session ouverte SANS mot de passe
```

Depuis la console du serveur, si `ssh-copy-id` n'est pas possible :

```bash
mkdir -p ~/.ssh && chmod 700 ~/.ssh
echo "ssh-ed25519 AAAA... mac-hermes" >> ~/.ssh/authorized_keys
chmod 600 ~/.ssh/authorized_keys
```

Avant de graver la clé, vérifier que `autoinstall.yaml` contient bien la
clé publique :

```bash
grep 'ssh-ed25519' autoinstall.yaml
```

#### 6.8.2 Monter la clé USB et lancer le préflight

Le bundle est sur la clé USB. Monter la partition `CIDATA` et, si elle
existe, la partition de sauvegarde :

```bash
sudo mkdir -p /mnt/cidata
lsblk -o NAME,SIZE,FSTYPE,LABEL,MOUNTPOINT
sudo mount /dev/sdb4 /mnt/cidata
sudo mount /dev/sdb5 /mnt/cidata/backup
cd /mnt/cidata/backup/installation_v3
```

Automatiquement (détection du label `CIDATA`) :

```bash
sudo ./scripts/00b_mount_cidata.sh --backup-device /dev/sdb5
```

Puis :

```bash
cd scripts
sudo ./00_preflight.sh
```

Adapter `sdb4`/`sdb5` au résultat de `lsblk` : les numéros changent selon
la clé et le port USB.

> **Si SSH ne répond pas** : vérifier le câble, l'IP en console, puis
> `systemctl status ssh`. Le pare-feu Ubuntu n'est pas actif par défaut.

---

## 7. Phase 1 — Base système

### 7.1 Rôle du script

`01_base_system.sh` :

1. vérifie Ubuntu 24.04 et systemd ;
2. crée `/etc/hermes/hermes.env` à partir du modèle (puis s'arrête pour
   laisser l'administrateur l'adapter) ;
3. crée le **squelette** `/etc/hermes/hermes.conf` (`root:root 600`,
   `ADMIN_TOKEN` vide, `API_HOST=127.0.0.1`, `ORS_JAVA_XMX` renseigné) ;
4. configure APT en **IPv4 forcé** avec 3 tentatives
   (`/etc/apt/apt.conf.d/99force-ipv4`) ;
5. règle hostname, timezone, NTP, locale ;
6. exécute `apt update` et `apt full-upgrade` ;
7. installe la liste **serveur uniquement** (section 4.2) ;
8. contrôle le noyau GA et signale le HWE ;
9. installe les paquets optionnels selon `hermes.env` ;
10. applique `sysctl`, limite journald, désactive les services inutiles ;
11. écrit l'inventaire des paquets dans `/var/log/hermes/`.

> **Pourquoi le squelette dès la phase 1 ?** Le template `ors@.service`
> (phase 5) déclare `EnvironmentFile=/etc/hermes/hermes.conf`. En créant
> le fichier dès la phase 1, on supprime toute dépendance de la phase 5
> vers la phase 6. La phase 6 le complète ensuite (token, IP Tailscale).

### 7.2 Première exécution

```bash
sudo ./01_base_system.sh
# → crée /etc/hermes/hermes.env et s'arrête (code 2)
sudo vi /etc/hermes/hermes.env
```

Renseigner au minimum :

```bash
ADMIN_USER="jmbaubet"
ETH_IFACE="enp1s0f0"       # ou "auto"
ETH_CIDR="192.168.1.210/24"
GATEWAY="192.168.1.254"
DNS1="223.5.5.5"
DNS2="8.8.8.8"
WITH_WIFI="0"              # production filaire
TAILSCALE_HOSTNAME="hermes"
TAILSCALE_EXPECTED_IP="100.118.62.10"
API_PORT="9000"
ORS_JAVA_XMX="-Xmx3g"
IDLE_GRACE_MINUTES="15"
```

Puis relancer :

```bash
sudo ./01_base_system.sh
# → crée /etc/hermes/hermes.conf (squelette), installe les paquets,
#   règle le système
```

> **Erreur IPv6 fréquente au premier `apt-get`.** Si APT affiche
> `Connection failed [IP: 2620:...]`, il tente l'IPv6 alors que la route
> IPv6 est absente. La phase 1 écrit `/etc/apt/apt.conf.d/99force-ipv4`
> (`Acquire::ForceIPv4 "true"; Acquire::Retries "3";`) **avant** le
> premier `apt update`. Le script `common.sh` utilise aussi
> `-o Acquire::ForceIPv4=true -o Acquire::Retries=3`.
>
> Si l'erreur persiste :
> ```bash
> curl -4 -I https://archive.ubuntu.com/ubuntu/
> ip -6 route
> ```
> Voir aussi §C.9.

### 7.3 Vérifications

```bash
hostnamectl
timedatectl
java -version
osmium --version
python3 --version
jq --version
apt-mark showmanual | sort
```

### 7.4 Point d'attention : noyau et Wi-Fi

Si `linux-generic-hwe-24.04` est installé et que le Wi-Fi Broadcom est
utilisé :

```bash
# Vérifier le noyau en cours
uname -r   # 6.8.0-149-generic

# Revenir au noyau GA (ne supprime pas le HWE automatiquement)
sudo apt install linux-generic
# Redémarrer sur le noyau 6.8, puis vérifier
uname -r
dkms status
```

> Le script ne supprime pas le HWE : une suppression automatique pourrait
> retirer le noyau en cours d'exécution. La décision reste manuelle.

> **`dkms` n'est installé qu'avec le pilote Broadcom.** Si le Wi-Fi est
> désactivé, son absence est normale et ne doit pas être traitée comme
> une erreur :
>
> ```bash
> if command -v dkms >/dev/null; then dkms status; else echo "dkms absent : Wi-Fi non installé"; fi
> ```
>
> La phase 3 installe explicitement `dkms` avec `broadcom-sta-dkms`.


---

## 8. Phase 2 — SSH sans mot de passe

### 8.1 Objectif

- la clé publique de l'administrateur est dans
  `~/.ssh/authorized_keys` (déjà fait par autoinstall) ;
- `sshd` n'accepte plus que les clés ;
- l'accès root est interdit ;
- la session en cours n'est pas coupée.

### 8.2 Exécution

```bash
sudo ./02_ssh_keyauth.sh
```

Si la clé n'est pas encore présente :

```bash
sudo ./02_ssh_keyauth.sh --pubkey "ssh-ed25519 AAAA... mac-hermes"
```

Pour conserver temporairement les mots de passe (dépannage) :

```bash
sudo ./02_ssh_keyauth.sh --keep-password
```

### 8.3 Ce que le script écrit

`/etc/ssh/sshd_config.d/99-hermes-hardening.conf` :

```text
PermitRootLogin no
PubkeyAuthentication yes
PasswordAuthentication no
KbdInteractiveAuthentication no
AllowUsers jmbaubet
X11Forwarding no
MaxAuthTries 3
ClientAliveInterval 300
ClientAliveCountMax 3
```

Il vérifie `sshd -t`, recharge `ssh` et affiche la configuration
effective (`sshd -T`).

### 8.4 Test obligatoire avant de fermer la session

Depuis un **autre** terminal :

```bash
ssh -o PreferredAuthentications=publickey jmbaubet@192.168.1.210
```

Si la connexion échoue :

1. garder la session ouverte ;
2. remettre `PasswordAuthentication yes` dans le drop-in ;
3. `sudo systemctl reload ssh` ;
4. corriger `authorized_keys` (permissions `700` / `600`) ;
5. retester.

### 8.5 Alias et tunnel côté Mac

`~/.ssh/config` — **phase 2, réseau local** :

```text
Host hermes-lan
    HostName 192.168.1.210
    User jmbaubet
    IdentityFile ~/.ssh/id_ed25519
```

Test :

```bash
ssh hermes-lan "hostname"
# hermes
```

**Après la phase 3 seulement** (Tailscale configuré), ajouter l'alias
Tailscale et le tunnel :

```text
Host hermes
    HostName hermes
    User jmbaubet
    IdentityFile ~/.ssh/id_ed25519
    LocalForward 9000 100.118.62.10:9000
    ExitOnForwardFailure yes
    ServerAliveInterval 30
```

Puis :

```bash
ssh -N hermes &
curl -s http://localhost:9000/api/v1/ping
# attendu : {"status":"ok"}
```

> **Pourquoi deux alias ?** En phase 2, Tailscale n'existe pas encore :
> `hermes` via MagicDNS est injoignable. Utiliser `hermes-lan` jusqu'à la
> fin de la phase 3, puis `hermes` via le tailnet pour l'API et le tunnel.

### 8.6 Phase 2.5 — Reprise après coupure secteur

Cette phase est spécifique au Mac mini mi-2012. Elle active le retour
automatique après rétablissement du courant et évite un blocage sur une
invite fsck interactive.

```bash
sudo ./02b_power_recovery.sh --dry-run
sudo ./02b_power_recovery.sh
```

Le script vérifie le modèle `Macmini6,1` ou `Macmini6,2`, le contrôleur
LPC `00:1f.0` et la valeur du registre `0xa4.b`. Il n'écrit `08` que si
la valeur observée est `09`, puis installe `hermes-power-on.service`.

Il ajoute ensuite `fsck.repair=yes` à `GRUB_CMDLINE_LINUX_DEFAULT` en
conservant les autres options, sauvegarde `/etc/default/grub`, exécute
`update-grub` et vérifie `grub.cfg`.

> **Sémantique.** `fsck.repair=yes` répond oui lorsqu'un contrôle fsck
> est déclenché. Le script n'ajoute pas `fsck.mode=force`, qui imposerait
> un contrôle complet à chaque démarrage. Une sauvegarde récente reste
> obligatoire : une réparation automatique peut modifier ou supprimer
> des fichiers corrompus.

Vérifications :

```bash
sudo setpci -s 00:1f.0 0xa4.b          # attendu : 08
systemctl is-enabled hermes-power-on.service
grep GRUB_CMDLINE_LINUX_DEFAULT /etc/default/grub
grep -o 'fsck.repair=yes' /boot/grub/grub.cfg | head -n1
```

La procédure complète, y compris le test physique et le diagnostic après
une coupure, est dans `PROCEDURE_REPRISE_COUPURE.md`.

---

## 9. Phase 3 — Réseau et Tailscale

### 9.1 Rôle du script

`03_network_tailscale.sh` :

1. détecte ou valide l'interface filaire ;
2. installe le pilote Broadcom **uniquement si** `WITH_WIFI=1` ;
3. neutralise **tous** les fichiers Netplan sauf `99-hermes.yaml` ;
4. neutralise la configuration réseau de cloud-init ;
5. écrit `/etc/netplan/99-hermes.yaml` (mode 600) ;
6. applique Netplan après confirmation ;
7. vérifie que la route par défaut passe par l'Ethernet ;
8. installe Tailscale et connecte le nœud au tailnet ;
9. vérifie que le nœud porte l'adresse attendue et
   `TAILSCALE_HOSTNAME="hermes"` ;
10. enregistre `TAILSCALE_IP` dans `hermes.env` ;
11. installe `/usr/local/sbin/hermes-tailscale-ready`, utilisé comme
    `ExecStartPre` par l'API.

### 9.2 Choix de conception

| Choix | Raison |
|---|---|
| Un seul fichier `99-hermes.yaml` | Évite les doublons de routes |
| Tous les autres `*.yaml` déplacés en `.disabled` | Aucun fichier oublié (NetworkManager, cloud-init) ne peut imposer le Wi-Fi |
| `network: {config: disabled}` dans cloud-init | Neutralise la génération au reboot |
| Métriques 100 / 600 | Ethernet prioritaire, Wi-Fi de secours |
| Contrôle `ip route show default` | Le trafic WireGuard sous-jacent doit sortir par l'Ethernet |
| `STRICT_ETHERNET=1` | Rend bloquant le cas « route par défaut sur Wi-Fi » |
| `chmod 600` | Le mot de passe Wi-Fi est en clair |
| API sur IP Tailscale uniquement | Aucun port sur le LAN |
| `--accept-dns=false` côté serveur | Tailscale ne remplace pas les DNS Netplan ; MagicDNS reste disponible côté clients |
| Auth key ponctuelle non persistée | Évite de stocker une clé réutilisable sur le serveur |

### 9.3 Exécution

```bash
sudo ./03_network_tailscale.sh
# ou, pour une connexion non interactive avec une clé auth key ponctuelle :
sudo TAILSCALE_AUTHKEY=tskey-auth-... ./03_network_tailscale.sh
```

Le script demande confirmation avant `netplan apply`, car un changement
d'adresse peut couper SSH. Si l'adresse est déjà la bonne, l'application
est sans risque. Une fois la session authentifiée, la clé `TAILSCALE_AUTHKEY`
n'est ni écrite dans `hermes.env` ni recopiée dans les unités systemd.

### 9.4 Vérifications

```bash
ip -br addr show
ip route show default
# attendu : default via 192.168.1.254 dev enp1s0f0 metric 100
ping -c 2 192.168.1.254
getent hosts download.geofabrik.de
tailscale status
tailscale ip -4
ip -br addr show tailscale0
ip route show 100.64.0.0/10
```

Attendu :

- Ethernet avec l'IP cible ;
- route par défaut via la passerelle, **`dev enp1s0f0`**, métrique 100 —
  jamais `dev wl*` ;
- `tailscale status` affiche `hermes` et un backend actif ;
- `tailscale ip -4` retourne `100.118.62.10` ;
- `tailscale0` porte `100.118.62.10/32` ;
- la route `100.64.0.0/10` passe par `tailscale0` ;
- `TAILSCALE_IP` renseignée dans `/etc/hermes/hermes.env`.

### 9.5 Wi-Fi de secours (optionnel)

Pour activer :

```bash
WITH_WIFI="1"
WIFI_IFACE="auto"
WIFI_CIDR="192.168.1.211/24"
WIFI_SSID="..."
WIFI_PASS="..."
```

Puis relancer `03_network_tailscale.sh`. Le script :

- détecte la carte Broadcom (`lspci -nn | grep 14e4`) ;
- installe `broadcom-sta-dkms` et les headers du noyau ;
- écrit `/etc/modprobe.d/broadcom-wl.conf` (blacklist `b43`, `ssb`,
  `bcma`, `brcmfmac`, `brcmsmac`) ;
- recharge `wl` ;
- ajoute le bloc `wifis` à Netplan.

> **Secure Boot doit être désactivé** pour charger `wl` non signé. Si le
> module ne se charge pas, un redémarrage peut être nécessaire.

### 9.6 Tailscale

Le script télécharge le script officiel dans `/tmp`, affiche son SHA256,
puis l'exécute. Il évite le `curl | bash` direct.

```bash
curl -fsSL https://tailscale.com/install.sh -o /tmp/install-tailscale.sh
sha256sum /tmp/install-tailscale.sh
sudo bash /tmp/install-tailscale.sh
sudo systemctl enable --now tailscaled
sudo tailscale up --hostname=hermes --accept-dns=false
tailscale status
```

Pour une installation automatisée, générer une **auth key ponctuelle**
dans `Settings > Keys`, puis :

```bash
sudo TAILSCALE_AUTHKEY=tskey-auth-... ./03_network_tailscale.sh
```

Le nœud doit apparaître comme `hermes`. Si l'ancien nœud existe encore,
le supprimer ou le renommer dans la console Tailscale avant de réutiliser
ce nom. Désactiver ensuite l'expiration de la clé du serveur dans
`Machines > ... > Disable Key Expiry`.

> **Tailscale et réseau sous-jacent.** La route `100.64.0.0/10` est
> portée par `tailscale0`. Les paquets WireGuard sous-jacents doivent
> sortir par l'Ethernet, donc la route par défaut doit rester
> `dev enp1s0f0`. Vérifier après la phase 3 :
>
> ```bash
> ip route show default
> # attendu : default via 192.168.1.254 dev enp1s0f0 metric 100
> ip route show 100.64.0.0/10
> # attendu : 100.64.0.0/10 dev tailscale0
> ```
>
> La phase 3 neutralise tous les autres fichiers Netplan et contrôle la
> route. Pour rendre le cas bloquant en production :
>
> ```bash
> STRICT_ETHERNET="1"
> ```
>
> dans `/etc/hermes/hermes.env`. En production filaire, la recommandation
> reste `WITH_WIFI="0"`.

Le défaut de la V3.3 autorise tous les appareils du tailnet à joindre le
port 9000. Si des invités ou utilisateurs supplémentaires rejoignent le
tailnet, remplacer ce choix par une ACL Tailscale explicite. L'accès admin
à l'application reste protégé par `X-Admin-Token`.

---

## 10. Phase 4 — Utilisateurs, groupes et permissions

### 10.1 Modèle de permissions

```mermaid
flowchart TB
    ROOT["/srv/hermes<br/>root:root 755<br/>ACL g:hermes-datasets:x"]

    DS["datasets/<br/>hermes-api:hermes-datasets<br/>2770 setgid"]
    PBF["pbf/<br/>hermes-api:hermes-datasets<br/>2750 setgid"]
    POLY["polygons/<br/>hermes-api:hermes-datasets<br/>2770 setgid"]
    LOGS["logs/<br/>hermes-api:hermes-datasets<br/>2770 setgid"]
    JAR["ors.jar<br/>ors:ors 750"]

    ROOT --> DS
    ROOT --> PBF
    ROOT --> POLY
    ROOT --> LOGS
    ROOT --> JAR

    API["Processus hermes-api<br/>propriétaire des données"]
    ORSP["Processus ors<br/>groupe primaire hermes-datasets"]

    API --> DS
    API --> PBF
    API --> POLY
    API --> LOGS
    ORSP --> DS
    ORSP --> PBF
    ORSP --> LOGS
```

### 10.2 Pourquoi ces droits

- `hermes-api` crée les datasets, télécharge les PBF, écrit les
  `manifest.json`, `ors-config.yml`, `communes.geojson`, etc. Il est
  **propriétaire** des répertoires de données.
- `ors` lit les PBF et écrit dans `graphs/`, `elevation_cache/` et
  `logs/`. Il est membre du groupe `hermes-datasets`, et le template
  systemd utilise `Group=hermes-datasets`.
- `jmbaubet` n'est **pas** ajouté au groupe : l'administration se fait
  avec `sudo`. Cela évite qu'un compte interactif modifie les données.
- Le bit **setgid** (`2xxx`) garantit que les fichiers créés héritent du
  groupe `hermes-datasets`, même si le processus a un autre groupe
  primaire.
- Les ACL par défaut (`setfacl -d`) conservent ce comportement pour les
  fichiers futurs.
- `/srv/hermes` est en `755` + ACL `g:hermes-datasets:x` : le groupe peut
  **traverser** la racine sans la lister.

### 10.3 Cause racine de l'incident « 500 sur /admin/ »

Le 18/11/2026, l'arborescence avait été recréée avec :

```bash
sudo chown -R ors:ors /srv/hermes
sudo chmod 750 /srv/hermes /srv/hermes/pbf /srv/hermes/datasets /srv/hermes/logs
```

Conséquences :

- `hermes-api`, qui n'est pas dans le groupe `ors`, tombe dans `other`
  (`---`) et ne peut même pas traverser `/srv/hermes` ;
- `/api/v1/datasets`, `/api/v1/regions`, `/api/v1/polygons` renvoient 500
  (`PermissionError`) ;
- `cleanup_orphan_extracts` échoue au démarrage.

**La phase 4 est la correction définitive.** Ne jamais refaire un
`chown -R ors:ors /srv/hermes`.

### 10.4 Exécution

```bash
sudo ./04_users_permissions.sh
```

Le script :

- crée le groupe `hermes-datasets` ;
- crée `ors` et `hermes-api` en comptes système, `nologin`, sans home ;
- ajoute les deux au groupe `hermes-datasets` ;
- crée `/srv/hermes/{datasets,pbf,polygons,logs}` ;
- applique `chown`, `chmod` setgid et ACL ;
- écrit `/etc/sudoers.d/hermes-api` ;
- teste l'accès effectif avec `sudo -u`.

### 10.5 Sudoers minimal

```sudoers
Cmnd_Alias HERMES_ORS = /usr/bin/systemctl start ors@*, \
                        /usr/bin/systemctl stop ors@*
hermes-api ALL=(root) NOPASSWD: HERMES_ORS
```

Aucun autre droit root. `hermes-api` ne peut pas redémarrer un service
arbitraire, ni lire `/etc/shadow`.

### 10.6 Vérifications

```bash
getent group hermes-datasets
stat -c '%n %U:%G %a' /srv/hermes /srv/hermes/*
getfacl -p /srv/hermes /srv/hermes/datasets /srv/hermes/pbf
sudo -u hermes-api ls -la /srv/hermes/datasets /srv/hermes/pbf
sudo -u ors test -r /srv/hermes/pbf && echo "ors lit pbf"
sudo visudo -c
```

Résultats attendus :

```text
/srv/hermes root:root 755
/srv/hermes/datasets hermes-api:hermes-datasets 2770
/srv/hermes/pbf hermes-api:hermes-datasets 2750
/srv/hermes/polygons hermes-api:hermes-datasets 2770
/srv/hermes/logs hermes-api:hermes-datasets 2770
/etc/sudoers: parsed OK
/etc/sudoers.d/hermes-api: parsed OK
```

`sudo -u hermes-api ls ...` doit lister les répertoires **sans**
`Permission denied`. `sudo -u ors test -r` doit afficher `ors lit pbf`.

### 10.7 Phase 4.5 (optionnel) — Restaurer les payloads

Pour une migration depuis le serveur de développement, restaurer
maintenant les configurations et le code, **sans** `/srv/hermes` :

```bash
cd /mnt/cidata/backup/installation_v3/scripts
sudo ./12_restore_payloads.sh \
     --payload-dir /mnt/cidata/backup/installation_v3/payload
```

Par défaut, `12` restaure `/etc/hermes`, `/opt/hermes-api`, les unités
systemd, `sudoers`, le drop-in SSH, les hooks et les wrappers. Il **ne
restaure pas** `/srv/hermes` : la phase 4 vient de créer une structure
vide, et la phase 8 reconstruit les datasets.

Pour une reprise après sinistre uniquement, ajouter `--with-srv` (le
script demande une confirmation) :

```bash
sudo ./12_restore_payloads.sh --with-srv
```

Puis continuer avec la phase 5.

## 11. Phase 5 — Service de routage ORS

### 11.1 Rôle du script

`05_ors_service.sh` :

1. télécharge `ors.jar` 9.9.0 dans `/srv/hermes/ors.jar` ;
2. l'installe `ors:ors 750` ;
3. écrit le **template** `/etc/systemd/system/ors@.service` ;
4. recharge systemd et vérifie l'instanciation `ors@Monaco.service`.

### 11.2 Le template, pas une unité par dataset

L'incident du 18/11/2026 :

```text
Failed to start ors@Monaco.service: Unit ors@Monaco.service not found.
```

Cause : le fichier `/etc/systemd/system/ors@paca.service` existait, mais
le **template** `ors@.service` était absent. Systemd ne peut pas créer
`ors@<dataset>.service` sans template.

Le bundle installe donc :

```ini
[Unit]
Description=OpenRouteService (dataset %i)
After=network-online.target
Wants=network-online.target
StartLimitIntervalSec=300
StartLimitBurst=5

[Service]
Type=simple
User=ors
Group=hermes-datasets
WorkingDirectory=/srv/hermes/datasets/%i
EnvironmentFile=/etc/hermes/hermes.conf
ExecStart=/usr/bin/java $ORS_JAVA_XMX -jar /srv/hermes/ors.jar /srv/hermes/datasets/%i/ors-config.yml
Restart=on-failure
RestartSec=10
TimeoutStartSec=150
SuccessExitStatus=143

NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
ReadWritePaths=/srv/hermes/datasets/%i/graphs /srv/hermes/datasets/%i/elevation_cache /srv/hermes/datasets/%i/logs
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
```

Points critiques :

- `Group=hermes-datasets` : indispensable pour écrire dans
  `/srv/hermes/datasets/%i` (propriétaire `hermes-api:hermes-datasets`).
  `Group=ors` ne donne **pas** accès au groupe `hermes-datasets`, même si
  l'utilisateur `ors` en est membre (systemd ne reprend pas les groupes
  supplémentaires sans `SupplementaryGroups=`).
- `EnvironmentFile=/etc/hermes/hermes.conf` : fournit `ORS_JAVA_XMX`.
- `ReadWritePaths` : les trois sous-répertoires **doivent exister avant**
  le premier démarrage. Sinon, systemd échoue en `226/NAMESPACE`.
  L'API les crée (`graphs/`, `elevation_cache/`, `logs/`) avant
  `systemctl start`.
- `SuccessExitStatus=143` : SIGTERM (arrêt volontaire) n'est pas un échec.
- `CapabilityBoundingSet=` vide : aucune capacité Linux.

### 11.3 Mémoire

| RAM | `ORS_JAVA_XMX` | Usage |
|---|---|---|
| 4 Go | `-Xmx1500m` | Monaco, petits datasets |
| 8 Go | `-Xmx3g` | PACA, usage nominal |
| 16 Go | `-Xmx6g` | Plusieurs gros datasets |

Le Mac mini de production a 8 Go : `-Xmx3g` laisse ~5 Go au système, à
l'API, au cache disque et à `map_matching_2`.

### 11.4 Exécution

```bash
sudo ./05_ors_service.sh
```

### 11.5 Vérifications

```bash
systemctl cat ors@Monaco.service
systemd-analyze verify ors@.service
ls -l /srv/hermes/ors.jar
java -version
```

> Aucune instance n'est démarrée en phase 5 : un dataset doit d'abord
> être créé (phase 8).

---

## 12. Phase 6 — Contrôleur hermes-api et IHM admin

### 12.1 Rôle du script

`06_hermes_api_admin.sh` :

1. extrait le code applicatif dans `/opt/hermes-api` ;
2. crée le venv et installe `requirements.txt` ;
3. télécharge `map_matching_2` ;
4. complète `/etc/hermes/hermes.conf` (squelette de la phase 1) :
   IP Tailscale, port, `ORS_JAVA_XMX`, `IDLE_GRACE_MINUTES`, et génère
   `ADMIN_TOKEN` ;
5. installe `hermes-api.service` (écoute IP Tailscale) ;
6. valide les deux niveaux d'API et l'IHM `/admin/` ;
7. exécute les tests unitaires.

### 12.2 Code et dépendances

```bash
/opt/hermes-api/
├── app/
│   ├── main.py, config.py, auth.py
│   ├── datasets.py, downloader.py, region_jobs.py, regions_admin.py
│   ├── geofabrik.py, polygons.py, poly.py
│   ├── communes.py, tunnels.py, aux.py, systemd.py, models.py
│   ├── templates/ (IHM admin)
│   └── static/
├── scripts/
│   ├── hermes-idle-check.sh
│   ├── hermes-prepare-aux.sh
│   └── group_tunnels.py
├── tests/
├── requirements.txt
└── venv/
```

Les dépendances sont **figées** (`requirements.txt`) : `fastapi`,
`uvicorn[standard]`, `pydantic`, `httpx`, `shapely`, `numpy`, `jinja2`,
`pytest`, etc.

### 12.3 `hermes.conf`

```ini
DATASETS_DIR=/srv/hermes/datasets
PBF_DIR=/srv/hermes/pbf
LOGS_DIR=/srv/hermes/logs
POLYGONS_DIR=/srv/hermes/polygons

ORS_BASE_URL=http://127.0.0.1:8002/ors
ORS_PORT=8002
ORS_JAVA_XMX=-Xmx3g

API_HOST=100.118.62.10
API_PORT=9000
ADMIN_TOKEN=<64 caractères hex>

BUILD_TIMEOUT_S=2700
AUX_MM_PREPARE_TIMEOUT_S=1800
IDLE_GRACE_MINUTES=15
```

Permissions : `root:hermes-api 640`. Le service lit le fichier, mais
aucun autre compte ne le peut.

> **Valeurs réellement lues par le code.** `API_HOST`, `API_PORT`,
> `ADMIN_TOKEN`, `ORS_JAVA_XMX`, `BUILD_TIMEOUT_S`, les limites
> `MAX_DATASET_*`, les timeouts Geofabrik et `IDLE_GRACE_MINUTES` sont
> lus. Les chemins (`DATASETS_DIR`, etc.) et `ORS_PORT` sont figés dans
> `app/config.py` : les entrées correspondantes de `hermes.conf`
> documentent l'installation et doivent rester alignées, mais les
> modifier seules n'a pas d'effet. `AUX_MM_PREPARE_TIMEOUT_S` est une
> valeur cible documentaire ; le code utilise actuellement 1800 s en
> dur.

> **Génération du token** :
> `openssl rand -hex 32` → 32 octets = 256 bits. Ne jamais réutiliser un
> token entre deux installations. En cas de fuite :
> `sudo sed -i "s/^ADMIN_TOKEN=.*/ADMIN_TOKEN=$(openssl rand -hex 32)/" /etc/hermes/hermes.conf`
> puis `sudo systemctl restart hermes-api`.

### 12.4 Service systemd

```ini
[Unit]
Description=Hermes API Controller (FastAPI)
After=network-online.target tailscaled.service
Wants=network-online.target tailscaled.service

[Service]
Type=simple
User=hermes-api
Group=hermes-api
WorkingDirectory=/opt/hermes-api
EnvironmentFile=/etc/hermes/hermes.conf
Environment="PYTHONDONTWRITEBYTECODE=1"
Environment="HOME=/opt/hermes-api"
ExecStartPre=/usr/local/sbin/hermes-tailscale-ready
ExecStart=/opt/hermes-api/venv/bin/uvicorn app.main:app --host ${API_HOST} --port ${API_PORT}
Restart=on-failure
RestartSec=10

RuntimeDirectory=hermes-api
RuntimeDirectoryMode=0755

ProtectSystem=strict
ProtectHome=read-only
PrivateTmp=yes
ReadWritePaths=/srv/hermes/datasets /srv/hermes/logs /srv/hermes/pbf /srv/hermes/polygons
ReadWritePaths=-/run/sudo -/var/lib/sudo
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX AF_NETLINK
RestrictNamespaces=yes
LockPersonality=yes
RestrictRealtime=yes
SystemCallArchitectures=native
```

Points critiques :

- `ExecStartPre` attend que `tailscaled` fournisse son adresse, y compris
  après une coupure secteur ;
- `AF_NETLINK` est requis car `hermes-tailscale-ready` utilise
  `ip -br addr show tailscale0` pour vérifier que l'adresse Tailscale est
  réellement présente ; le retirer fait attendre 120 s puis échouer le
  service avec `status=1/FAILURE` ;
- `ExecStart` utilise `${API_HOST}` et `${API_PORT}` lus dans
  `hermes.conf` : un changement d'IP Tailscale se fait dans le fichier,
  puis `systemctl restart hermes-api`, sans réécrire l'unité ;
- **pas de `NoNewPrivileges`, `RestrictSUIDSGID` ni
  `CapabilityBoundingSet=`** : incompatibles avec `sudo`, utilisé pour
  démarrer/arrêter ORS ;
- `ReadWritePaths` inclut **les quatre** répertoires de données ; un
  chemin absent ferait échouer le service en `226/NAMESPACE` ;
- `-/run/sudo` et `-/var/lib/sudo` tolèrent l'absence au boot ;
- `RuntimeDirectory=hermes-api` crée `/run/hermes-api` (verrous
  `build.lock`, `aux-prepare.lock`, `download.lock`, `last-activity`) ;
- `HOME=/opt/hermes-api` : le compte `hermes-api` n'a pas de home.

### 12.5 IHM admin

L'IHM est servie par la même application :

- `GET /admin/` → page principale (datasets, régions, téléchargements) ;
- `GET /admin/regions` → gestion des régions ;
- `GET /admin/geofabrik` → catalogue Geofabrik.

Elle consomme les routes admin avec `X-Admin-Token`. Le token est saisi
dans l'IHM et conservé côté navigateur (stockage local), jamais dans le
HTML.

Accès :

```text
http://100.118.62.10:9000/admin/        (depuis le réseau Tailscale)
http://localhost:9000/admin/           (depuis le Mac, via tunnel SSH)
```

> **Dépendances CDN de l'IHM.** Les pages admin chargent Pico.css,
> Leaflet et Material Design Icons depuis jsDelivr/unpkg, et les
> drapeaux depuis flagcdn. Le navigateur du client doit donc avoir accès
> à Internet. Si le poste est isolé, héberger ces trois fichiers dans
> `app/static/` et remplacer les URLs dans les templates.

### 12.6 Validation

```bash
# user
curl -s http://100.118.62.10:9000/api/v1/ping
curl -s http://100.118.62.10:9000/api/v1/datasets

# admin sans token → 401
curl -s -o /dev/null -w '%{http_code}\n' \
  http://100.118.62.10:9000/api/v1/geofabrik/regions

# admin avec token → 200
TOKEN=$(sudo grep '^ADMIN_TOKEN=' /etc/hermes/hermes.conf | cut -d= -f2)
curl -s -H "X-Admin-Token: $TOKEN" \
  http://100.118.62.10:9000/api/v1/geofabrik/regions | jq '.regions | length'

# IHM
curl -s -o /dev/null -w '%{http_code}\n' http://100.118.62.10:9000/admin/
```

### 12.7 Tests unitaires

```bash
sudo -u hermes-api bash -c \
  'cd /opt/hermes-api && venv/bin/python -m pytest tests/ -q'
```

Attendu : tous les tests passent (le nombre exact dépend de la version
du code livré). Le script `06` s'arrête si un test échoue.

---

## 13. Phase 7 — Veille automatique et Wake-on-LAN

### 13.1 Principe

Le Mac mini ne doit pas être éteint : une extinction réelle ne peut être
annulée que par WoL, et le WoL ne fonctionne qu'en S3 sur ce matériel.
On utilise donc la **suspension RAM (S3)** et on protège les commandes
d'extinction.

```mermaid
stateDiagram-v2
    [*] --> Actif
    Actif --> Actif: requête API / SSH / build / aux / download
    Actif --> Inactif: aucun signal pendant N minutes
    Inactif --> Veille: timer 5 min + seuil atteint
    Veille --> Actif: WoL ou bouton
    Actif --> Actif: reprise → last-activity réinitialisé
```

### 13.2 Signaux d'activité

`hermes-idle-check.sh` vérifie quatre signaux :

1. `/run/hermes-api/build.lock` — construction ORS en cours ;
2. `/run/hermes-api/aux-prepare.lock` — `map_matching_2 --prepare` en cours ;
3. `/run/hermes-api/download.lock` — téléchargement Geofabrik en cours ;
4. sessions SSH (`who -s`) et connexions établies sur 8002/9000 (`ss`).

Chaque requête HTTP met à jour `/run/hermes-api/last-activity` via le
middleware FastAPI. Le fichier appartient à `hermes-api` ; le script de
veille, qui tourne en root, exécute un `chown hermes-api:hermes-api`
après toute création, sinon le middleware ne pourrait plus le mettre à
jour et la veille se déclencherait malgré l'activité.

### 13.3 Configuration

`IDLE_GRACE_MINUTES` est lu dans `/etc/hermes/hermes.conf`. Le fichier
`/etc/hermes/idle.conf` de l'ancienne version n'est plus la source de
vérité ; il est ignoré par le script actuel. Une seule valeur, un seul
fichier.

### 13.4 Wrappers d'extinction

`/usr/local/sbin/shutdown`, `poweroff`, `halt` :

```bash
#!/bin/bash
echo "Wrapper hermes : extinction désactivée. Utilisez 'sudo /bin/systemctl poweroff' pour une extinction réelle."
exec /bin/systemctl suspend
```

Le `secure_path` de sudo est configuré dans
`/etc/sudoers.d/00-hermes-secure-path` pour que `/usr/local/sbin` précède
`/usr/sbin`.

> **Limite.** `sudo /bin/systemctl poweroff` contourne volontairement les
> wrappers. C'est la commande d'extinction réelle. Ne la documenter que
> pour les opérations de maintenance planifiées.

### 13.5 Réveil

- `wol.service` exécute `ethtool --change <iface> wol g` au boot ;
- le firmware doit avoir « Wake for network access » activé ;
- le réveil se fait depuis une autre machine du LAN :

```bash
sudo apt install -y wakeonlan
wakeonlan <MAC_ETHERNET>
```

- après reprise, le hook `/usr/lib/systemd/system-sleep/50-hermes-resume`
  réinitialise `last-activity` pour éviter une suspension immédiate.

### 13.6 Exécution et vérification

```bash
sudo ./07_idle_wol.sh

systemctl list-timers hermes-idle.timer
sudo /opt/hermes-api/scripts/hermes-idle-check.sh --dry-run
ethtool enp1s0f0 | grep -i wake-on
```

Test du cycle :

```bash
sudo touch /run/hermes-api/aux-prepare.lock
sudo /opt/hermes-api/scripts/hermes-idle-check.sh --dry-run
# → Activité détectée (cause: aux-prepare-lock)

sudo /opt/hermes-api/scripts/hermes-idle-check.sh --dry-run --ignore-aux
# → Inactif depuis ...

sudo rm -f /run/hermes-api/aux-prepare.lock
```

---

## 14. Phase 8 — Datasets from scratch : Monaco

### 14.0 Phase 8.0 — Télécharger le PBF via l'IHM admin (recommandé)

Avant de créer le dataset, télécharger le PBF Monaco depuis l'IHM :

1. ouvrir `http://hermes:9000/admin/` (ou
   `http://100.118.62.10:9000/admin/` si MagicDNS est indisponible) ;
2. saisir le `X-Admin-Token` (voir `/etc/hermes/hermes.conf`) ;
3. onglet **Geofabrik** → filtrer le pays `Monaco` ;
4. ajouter la région `monaco` et attendre le statut `done` ;
5. vérifier :

```bash
sudo ls -lh /srv/hermes/pbf/monaco.osm.pbf
sudo jq 'has("monaco")' /srv/hermes/pbf/regions.json
# true
```

Le script `08` détecte alors la région déjà présente et saute le
téléchargement. Si `regions.json` n'est pas écrit (copie manuelle du
PBF), utiliser `--skip-region`.

### 14.1 Chaîne de fabrication

```mermaid
flowchart LR
    GF["Geofabrik<br/>europe/monaco"]
    REG["POST /api/v1/regions<br/>X-Admin-Token"]
    DL["Téléchargement<br/>reprise + MD5"]
    PBF["/srv/hermes/pbf/<br/>monaco.osm.pbf"]
    DS["POST /api/v1/datasets<br/>regions:[monaco]"]
    MERGE["osmium merge"]
    CFG["ors-config.yml"]
    BUILD["ORS build<br/>graphs/ + elevation_cache/"]
    READY["manifest ready"]
    AUX["POST /aux/prepare"]
    ART["communes.geojson<br/>tunnels-logiques.json<br/>mm/"]
    DET["/communes/detect<br/>/tunnels/detect"]

    GF --> REG --> DL --> PBF --> DS --> MERGE --> CFG --> BUILD --> READY
    READY --> AUX --> ART --> DET
```

### 14.2 Pourquoi Monaco

| Critère | Monaco | PACA |
|---|---|---|
| PBF | ~700 Ko | ~374 Mo |
| Build ORS | ~15 s | ~12 min |
| Graphe | quelques Mo | ~922 Mo |
| Cache SRTM | quasi nul | ~704 Mo |
| `mm/` | ~2 Mo | ~50 Mo |
| Usage | Test de référence | Cas dimensionnant |

Monaco permet de valider toute la chaîne sans mobiliser 2 Go de disque
et 12 minutes de CPU.

### 14.3 Exécution

```bash
sudo ./08_datasets_monaco.sh
```

Le script :

1. vérifie l'API ;
2. ajoute la région `monaco` (`geofabrik_id=europe/monaco`) si elle
   n'est pas déjà dans `regions.json` ;
3. suit le job de téléchargement ;
4. crée le dataset `Monaco` ;
5. attend `artifacts.ors.state = "ready"` (le dataset reste `state=building`
   pendant la phase aux) ;
6. lance `/aux/prepare` ;
7. attend `communes.state`, `tunnels.state` et `mm.state` à `ready` ;
8. teste `/communes/detect` et `/tunnels/detect` ;
9. vérifie `/api/v1/instances`.

Si le PBF a déjà été téléchargé via l'IHM (14.0), forcer l'étape :

```bash
sudo ./08_datasets_monaco.sh --skip-region
```

`--skip-region` vérifie la présence de
`/srv/hermes/pbf/monaco.osm.pbf` et saute l'appel `POST /regions`.

### 14.4 Variante manuelle (IHM)

1. Ouvrir `http://localhost:9000/admin/`.
2. Saisir le token admin.
3. Onglet Geofabrik → rechercher `Monaco` → ajouter la région.
4. Attendre la fin du téléchargement.
5. Depuis l'application cliente (ou `curl`, comme en 14.3), créer un
   dataset `Monaco` avec la région `monaco`.
6. Attendre `artifacts.ors.state = "ready"`
   (`GET /api/v1/datasets/Monaco`). Ne pas attendre `status=ready` à cette
   étape : les auxiliaires ne sont pas encore lancées.
7. Lancer la préparation aux (`POST /api/v1/datasets/Monaco/aux/prepare`).
8. Tester `communes/detect` et `tunnels/detect`.

### 14.5 Statuts

| Objet | Statuts | Signification |
|---|---|---|
| Job de téléchargement | `queued`, `downloading_pbf`, `verifying_pbf`, `downloading_poly`, `committing`, `done`, `failed`, `cancelled`, `interrupted` | `done` = PBF + `.poly` + `regions.json` écrits |
| Dataset | `initializing`, `building`, `ready`, dégradés, `unavailable` | `artifacts.ors.state=ready` = ORS prêt ; `state=ready` = dataset complet |
| Aux | `preparing`, puis `state` par artefact | `POST /aux/prepare` renvoie **200** ; `mm.state=ready` est obligatoire |

> **HTTP 200 sur `/aux/prepare` est normal.** L'API répond `200` avec
> `status: "preparing"` et lance la préparation en arrière-plan. Le script
> `08` accepte désormais `200`, `202` et `409` et lit le champ `status`.
> L'ancien message « Préparation aux impossible » au premier lancement
> était un faux négatif : la préparation continuait et le second passage
> la trouvait déjà en cours ou terminée.

### 14.5.1 Régénération de `communes.geojson`

`communes.geojson` est produit depuis les PBF Geofabrik complets conservés
dans `/srv/hermes/pbf/`. Le PBF `merged.osm.pbf` du dataset est découpé et
peut contenir des relations administratives incomplètes ; il n'est pas
utilisé pour cette étape.

`app/communes_extract` fusionne les régions nécessaires, exporte les
polygones administratifs, filtre `admin_level` 4/6/8, dédoublonne avec
`ref:INSEE` ou `(name, admin_level)`, puis rogne les géométries à la zone du
dataset. L'écriture est atomique et la génération échoue si une commune
surfacique intersectant la zone disparaît pendant la découpe.

Pour reprendre les datasets existants après ce correctif :

```bash
sudo -u hermes-api /opt/hermes-api/scripts/hermes-prepare-aux.sh \
    <dataset-id> --force --skip-mm
```

Les PBF régionaux ne sont pas supprimés par cette opération. Si l'un manque,
la génération échoue explicitement au lieu de retomber sur le PBF découpé.

### 14.6 En cas d'échec

```bash
# Journal du contrôleur
sudo journalctl -u hermes-api -n 100 --no-pager
cat /srv/hermes/logs/Monaco.log

# Journal ORS
sudo journalctl -u ors@Monaco.service -n 100 --no-pager

# Vérifier le template
systemctl cat ors@Monaco.service

# Vérifier les permissions
sudo -u hermes-api ls -la /srv/hermes/datasets/Monaco
```

Causes fréquentes :

| Symptôme | Cause | Correction |
|---|---|---|
| `Unit ors@Monaco.service not found` | template absent | `05_ors_service.sh` |
| `226/NAMESPACE` | `graphs/`, `elevation_cache/` ou `logs/` absent | laisser l'API les créer, ou `mkdir` + `chown` |
| `Permission denied` sur `/srv/hermes` | mauvais `chown`/ACL | `04_users_permissions.sh` |
| ORS `failed` immédiatement | `ors.jar` illisible par `ors` | `chown ors:ors`, `chmod 750` |
| `PBF manquant` | job non terminé / mauvais nom | vérifier `regions.json` et `pbf/` |
| `mm/` absent | `map_matching_2` ou FUSE | `libfuse2t64`, tester `--version` |

---

## 15. Phase 9 — Validation finale

### 15.1 Exécution

```bash
sudo ./09_validation.sh
```

Le script produit un rapport horodaté dans
`/var/log/hermes/validation-*.txt` et retourne un code non nul si un
contrôle critique échoue.

### 15.2 Contrôles

| Domaine | Contrôles |
|---|---|
| Système | Ubuntu 24.04, noyau, RAM, swap, LVM, NTP |
| Comptes | `ors`, `hermes-api`, groupe `hermes-datasets` |
| Permissions | 4 répertoires, écriture `hermes-api`, lecture `ors` |
| SSH | service actif, mot de passe désactivé, root interdit, clé active |
| Réseau | route par défaut, passerelle, DNS, Tailscale, IP ZT |
| Services | `hermes-api`, `hermes-idle.timer`, `wol.service`, template `ors@` |
| API | ping, `/admin/`, user 200, admin 401 sans token, 200 avec token |
| Exposition | API pas sur `0.0.0.0`, ORS sur `127.0.0.1` |
| Dataset | manifest, `ors-config.yml`, `graphs/`, `mm/` |
| Fonctionnel | `communes/detect`, `tunnels/detect` |
| Veille | timer, dry-run, WoL, wrappers, `secure_path` |
| Journal | absence d'erreurs récentes |

### 15.3 Lecture du résultat

```text
Réussis        : 42
Avertissements : 2
Échecs         : 0
Validation réussie.
```

Les avertissements sont acceptables (Geofabrik temporairement
injoignable, WoL non supporté par le firmware, etc.). Les échecs doivent
être corrigés avant de considérer l'installation terminée.

---

## 16. Phase 10 — Sauvegarde et restauration

> Cette phase remplace `Restauration.md` pour les nouvelles installations.
> Elle couvre la sauvegarde minimale, la restauration des configurations
> et la reconstruction des artefacts par l'API.

### 16.1 Ce qui est sauvegardé

| Chemin | Contenu | Reconstructible |
|---|---|---|
| `/etc/hermes/` | `hermes.conf` (token), `hermes.env` | Non |
| `/etc/netplan/99-hermes.yaml` | IP, Wi-Fi | Non |
| `/etc/systemd/system/ors@.service` | template ORS | Oui (bundle) |
| `/etc/systemd/system/hermes-api.service` | service API | Oui (bundle) |
| `/etc/systemd/system/hermes-idle.*`, `wol.service` | veille/WoL | Oui (bundle) |
| `/etc/ssh/sshd_config.d/99-hermes-hardening.conf` | durcissement | Oui (bundle) |
| `/etc/sudoers.d/hermes-api`, `00-hermes-secure-path` | droits | Oui (bundle) |
| `/opt/hermes-api/app`, `scripts`, `tests` | code | Oui (payload) |
| `/srv/hermes/datasets/*/ors-config.yml`, `manifest.json` | configuration dataset | Non |
| `/srv/hermes/ors.jar` | binaire ORS | Oui (téléchargement) |
| `graphs/`, `elevation_cache/`, `merged.osm.pbf`, `communes.geojson`, `tunnels-logiques.json`, `mm/`, `pbf/`, `venv/` | artefacts | **Non sauvegardés** (reconstructibles) |
| `/home/jmbaubet/notes/` | documentation | Non |

### 16.2 Exécution

```bash
sudo ./10_backup.sh
# → /home/jmbaubet/backups/hermes-<date>/

# Sur clé USB (partition CIDATA)
sudo ./10_backup.sh --dest /mnt/cidata/backup/hermes-$(date +%Y%m%d-%H%M%S)
sudo sync
sudo umount /mnt/cidata
```

Le script :

- crée des tarballs avec ACL et xattrs ;
- exclut les artefacts reconstructibles ;
- génère `SHA256SUMS` ;
- vérifie que chaque archive est lisible.

### 16.3 Restauration

Après réinstallation Ubuntu et phases 1 à 4 :

```bash
BACKUP=/mnt/cidata/backup/hermes-20261118-120000

sudo tar --acls --xattrs -xzf "$BACKUP/etc-hermes.tar.gz" -C /
sudo systemctl daemon-reload

sudo tar --acls --xattrs -xzf "$BACKUP/hermes-api-code.tar.gz" -C /
sudo chown -R root:hermes-api /opt/hermes-api
sudo -u hermes-api python3 -m venv /opt/hermes-api/venv
sudo -u hermes-api /opt/hermes-api/venv/bin/pip install -r /opt/hermes-api/requirements.txt

# Recréer les datasets via l'API (phase 8) : aucun graphe n'est sauvegardé.
sudo systemctl restart hermes-api.service
sudo ./09_validation.sh
```

> **Après toute restauration**, rejouer `04_users_permissions.sh` : les
> ACL et les propriétaires sont la cause racine des erreurs 500.

### 16.4 Payloads de transport

En plus de la sauvegarde `10_backup.sh`, le bundle peut contenir des
archives de l'état réel du serveur de développement, à transporter sur la
clé USB :

| Archive | Contenu | Générée par |
|---|---|---|
| `payload/etc-hermes.tar.gz` | `/etc/hermes` complet | `11_export_payloads.sh` (root) |
| `payload/srv-hermes-config.tar.gz` | `/srv/hermes` sans PBF, graphs, caches, `mm/`, logs | `11_export_payloads.sh` (root) |
| `payload/opt-hermes-api.tar.gz` | `/opt/hermes-api` sans `venv`, caches, `.bak` | `11_export_payloads.sh` ou bundle |
| `payload/system-extras.tar.gz` | unités systemd, sudoers, SSH, Netplan, sysctl, modprobe, modules-load, hooks, wrappers | `11_export_payloads.sh` (root) |
| `payload/ors-jar.tar.gz` | `/srv/hermes/ors.jar` | `11_export_payloads.sh` (root) |
| `payload/map-matching-2.tar.gz` | `/opt/map-matching-2` | `11_export_payloads.sh` (root) |
| `payload/hermes-api-code.tar.gz` | code propre pour la phase 6 | `11_export_payloads.sh` |
| `payload/requirements.txt` | dépendances Python figées | bundle |

> **Pourquoi `11` a besoin de `sudo`.** `/etc/hermes/hermes.conf` est en
> `root:hermes-api 640` et `/srv/hermes` en `ors:ors 750` : le compte
> `jmbaubet` ne peut pas les lire. L'archive `opt-hermes-api.tar.gz` est
> déjà présente dans le bundle ; les autres sont générées par `11`.

### 16.5 Générer les payloads sur le serveur de développement

```bash
cd /home/jmbaubet/notes/serveur_ORS/installation_v3/scripts
sudo ./11_export_payloads.sh
```

Le script :

1. crée les sept archives dans `payload/` ;
2. exclut les artefacts reconstructibles (`graphs/`, `elevation_cache/`,
   `merged.osm.pbf`, `communes.geojson`, `tunnels-logiques.json`, `mm/`,
   `pbf/*.osm.pbf`, `logs/`) ;
3. exclut `venv/`, les caches et les fichiers `.bak` de `/opt/hermes-api` ;
4. calcule `payload/SHA256SUMS` ;
5. vérifie que chaque archive est lisible et ne dépasse pas 4 Go
   (limite FAT32) ;
6. reconstruit `installation_v3.tar.gz` et son empreinte.

Options :

```bash
# Inclure tout /srv/hermes (peut dépasser 4 Go)
sudo ./11_export_payloads.sh --full-srv

# Ne pas reconstruire l'archive du bundle
sudo ./11_export_payloads.sh --no-repack
```

> **Secrets.** `etc-hermes.tar.gz` contient `ADMIN_TOKEN` ;
> `system-extras.tar.gz` contient `/etc/netplan` (mot de passe Wi-Fi en
> clair) et `/etc/sudoers.d`. Ne pas diffuser ces archives.

### 16.6 Copier sur la clé USB (macOS)

La partition `CIDATA` est en FAT32. Toujours copier les **tarballs**,
jamais un `cp -r` : FAT32 ne conserve ni permissions ni propriétaires.

```bash
diskutil list
# repérer la clé, par exemple /dev/disk4
mkdir -p /Volumes/CIDATA/hermes

cp -v /home/jmbaubet/notes/serveur_ORS/installation_v3.tar.gz \
      /Volumes/CIDATA/hermes/
cp -v /home/jmbaubet/notes/serveur_ORS/installation_v3/payload/*.tar.gz \
      /Volumes/CIDATA/hermes/

sync
diskutil unmountDisk /dev/disk4
```

Contraintes FAT32 :

| Contrainte | Conséquence |
|---|---|
| Fichier ≤ 4 Go | `--full-srv` peut dépasser ; utiliser exFAT/ext4 ou découper |
| Pas de permissions Unix | Toujours des tarballs, jamais `cp -r` |
| Pas de liens symboliques | Les tarballs les préservent en interne |

### 16.7 Installer les payloads sur la production

Après l'installation Ubuntu et la **phase 4** (comptes, groupes,
`/srv/hermes`) :

```bash
# 1. Identifier et monter la partition CIDATA
lsblk -o NAME,SIZE,FSTYPE,LABEL,MOUNTPOINT
sudo mkdir -p /mnt/cidata
sudo mount /dev/sdb4 /mnt/cidata          # adapter sdb4/sdc4

# 2. Extraire le bundle sur le serveur
sudo mkdir -p /root/hermes-bundle
sudo tar -xzf /mnt/cidata/hermes/installation_v3.tar.gz -C /root/hermes-bundle

# 3. Restaurer les payloads
cd /root/hermes-bundle/installation_v3/scripts
sudo ./12_restore_payloads.sh \
     --payload-dir /root/hermes-bundle/installation_v3/payload
```

Cette commande ne restaure **pas** `/srv/hermes` : la phase 4 a créé la
structure vide et la phase 8 reconstruit les datasets. Pour une reprise
après sinistre, ajouter `--with-srv` (confirmation interactive).

Puis dérouler la suite :

```bash
sudo ./05_ors_service.sh      # détecte ors.jar déjà restauré
sudo ./06_hermes_api_admin.sh # recrée le venv, complète hermes.conf
sudo ./07_idle_wol.sh
sudo ./08_datasets_monaco.sh  # reconstruit Monaco depuis Geofabrik
sudo ./09_validation.sh
```

### 16.8 Ce que `12_restore_payloads.sh` restaure — et ce qu'il ne touche pas

Par défaut, le script restaure :

- `/etc/hermes` (sauf `hermes.env`) ;
- `/opt/hermes-api` (code, sans `venv`) ;
- les unités systemd, `sudoers`, le drop-in SSH, `sysctl`, `modprobe`,
  `modules-load`, les hooks de veille et les wrappers ;
- `ors.jar` et `map_matching_2` s'ils sont présents.

Il **ne restaure pas** par défaut :

| Élément | Raison | Option |
|---|---|---|
| `/srv/hermes` | Une installation from scratch doit repartir d'une structure vide ; les datasets sont reconstruits en phase 8 | `--with-srv` (confirmation) |
| `/etc/hermes/hermes.env` | Contient les valeurs du site de développement | `--with-env` |
| `/etc/netplan` | La phase 3 configure le réseau de production | `--with-network` |
| `/etc/cloud/cloud.cfg.d/99-disable-network-config.cfg` | Idem | `--with-network` |
| `/etc/bluetooth/main.conf` | Spécifique au clavier de dev | `--with-bluetooth` |

> **`/srv/hermes` est opt-in.** Pour une installation from scratch, ne pas
> utiliser `--with-srv` : la phase 4 crée `/srv/hermes/{datasets,pbf,polygons,logs}`
> vide, et la phase 8 reconstruit les datasets. `--with-srv` est réservé à
> une **reprise après sinistre** ; le script demande alors une confirmation
> interactive.

Ne sont **pas** inclus volontairement dans `system-extras.tar.gz` :
`/etc/fstab` (UUID de disque), `/etc/hosts`, `/etc/ssh/sshd_config` et
`/etc/apt/sources.list` (standard Ubuntu). Seul le drop-in SSH
`99-hermes-hardening.conf` est transporté.

Les manifestes de datasets restaurés sans `graphs/` ni `merged.osm.pbf`
sont marqués `failed` : ils ne peuvent pas être `ready`, et un ancien
`preparing` bloquerait à tort tout nouveau build.

`hermes.conf` restauré contient le `ADMIN_TOKEN` du développement. Si la
production doit avoir un token distinct, le régénérer après la phase 6 :

```bash
sudo sed -i "s/^ADMIN_TOKEN=.*/ADMIN_TOKEN=$(openssl rand -hex 32)/" /etc/hermes/hermes.conf
sudo systemctl restart hermes-api
```

Le script sauvegarde l'état existant dans
`/var/backups/hermes-restore-<date>/` avant toute écriture
(`--no-backup` pour désactiver), puis rétablit les propriétaires et modes,
`visudo -c`, `sshd -t`, `netplan generate` (si réseau restauré) et
`systemctl daemon-reload`.

### 16.9 Ordre recommandé

```mermaid
flowchart TD
    A["Ubuntu Server installé"] --> B["Phases 1 à 4"]
    B --> C["Monter la clé CIDATA"]
    C --> D["12_restore_payloads.sh"]
    D --> E["05 ORS"]
    E --> F["06 API + venv + admin"]
    F --> G["07 veille + WoL"]
    G --> H["08 dataset Monaco"]
    H --> I["09 validation"]
```

> **Ne pas restaurer `hermes.env`, Netplan ni `/srv/hermes` depuis le
> développement.** La production a ses propres adresses, interfaces et
> réseau Tailscale. `12` protège ces éléments par défaut ; `--with-srv`
> n'est utilisé que pour une reprise après sinistre.

---

## 17. Annexes

### Annexe A — Contrat d'API

#### A.1 Routes user (sans token)

| Méthode | Route | Description |
|---|---|---|
| GET | `/api/v1/ping` | Keep-alive |
| GET | `/api/v1/datasets` | Liste des datasets |
| GET | `/api/v1/datasets/{id}` | Manifest d'un dataset |
| POST | `/api/v1/datasets` | Créer un dataset (build en arrière-plan) |
| DELETE | `/api/v1/datasets/{id}` | Supprimer un dataset |
| GET | `/api/v1/instances` | Instances ORS actives |
| POST | `/api/v1/instances/{id}/start` | Démarrer ORS |
| POST | `/api/v1/instances/{id}/stop` | Arrêter ORS |
| POST | `/api/v1/communes/detect` | Détection des communes |
| POST | `/api/v1/tunnels/detect` | Détection des tunnels |
| GET | `/api/v1/datasets/{id}/aux` | Statut des artefacts aux |
| POST | `/api/v1/datasets/{id}/aux/prepare` | Générer les artefacts aux |
| GET | `/api/v1/regions` | Index des régions |
| GET | `/api/v1/polygons` | Liste des zones |
| GET | `/api/v1/polygons/{id}` | Détail d'une zone |
| POST/PUT/DELETE | `/api/v1/polygons…` | Gestion des zones |

#### A.2 Routes admin (`X-Admin-Token`)

| Méthode | Route | Description |
|---|---|---|
| GET | `/api/v1/geofabrik/regions` | Catalogue Geofabrik enrichi |
| POST | `/api/v1/regions` | Ajouter/télécharger une région |
| PUT | `/api/v1/regions/{id}` | Mettre à jour une région |
| DELETE | `/api/v1/regions/{id}` | Supprimer une région |
| GET | `/api/v1/regions/downloads` | Lister les jobs |
| GET | `/api/v1/regions/downloads/{job}` | État d'un job |
| POST | `/api/v1/regions/downloads/{job}/cancel` | Annuler |
| POST | `/api/v1/regions/downloads/{job}/resume` | Reprendre |

#### A.3 Exemple admin

```bash
TOKEN=$(sudo grep '^ADMIN_TOKEN=' /etc/hermes/hermes.conf | cut -d= -f2)

# Catalogue
curl -s -H "X-Admin-Token: $TOKEN" \
  http://100.118.62.10:9000/api/v1/geofabrik/regions | jq '.regions | length'

# Ajouter Monaco
curl -s -X POST http://100.118.62.10:9000/api/v1/regions \
  -H "X-Admin-Token: $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"id":"monaco","geofabrik_id":"europe/monaco"}' | jq
```

### Annexe B — Matrice des permissions

| Chemin | Propriétaire | Groupe | Mode | ACL |
|---|---|---|---|---|
| `/srv/hermes` | `root` | `root` | 755 | `g:hermes-datasets:x` |
| `/srv/hermes/datasets` | `hermes-api` | `hermes-datasets` | 2770 | `g:rwX`, défaut `g:rwX` |
| `/srv/hermes/pbf` | `hermes-api` | `hermes-datasets` | 2750 | `g:rwX`, défaut `g:rwX` |
| `/srv/hermes/polygons` | `hermes-api` | `hermes-datasets` | 2770 | `g:rwX`, défaut `g:rwX` |
| `/srv/hermes/logs` | `hermes-api` | `hermes-datasets` | 2770 | `g:rwX`, défaut `g:rwX` |
| `/srv/hermes/ors.jar` | `ors` | `ors` | 750 | — |
| `/etc/hermes/hermes.conf` | `root` | `hermes-api` | 640 | — |
| `/etc/hermes/hermes.env` | `root` | `root` | 600 | — |
| `/etc/sudoers.d/hermes-api` | `root` | `root` | 440 | — |

### Annexe C — Dépannage

#### C.1 `ors@<dataset>.service not found`

```bash
ls -l /etc/systemd/system/ors@.service
systemctl cat ors@Monaco.service
sudo systemctl daemon-reload
```

Si le template est absent : `sudo ./05_ors_service.sh`.

#### C.2 Erreur 500 sur `/admin/` et `PermissionError`

```bash
sudo -u hermes-api ls -la /srv/hermes /srv/hermes/datasets
getfacl -p /srv/hermes
sudo ./04_users_permissions.sh
sudo systemctl restart hermes-api.service
```

Ne jamais faire `chown -R ors:ors /srv/hermes`.

#### C.3 `226/NAMESPACE` au démarrage de hermes-api

Un `ReadWritePaths` pointe vers un chemin absent. Vérifier :

```bash
ls -ld /srv/hermes/datasets /srv/hermes/pbf /srv/hermes/polygons /srv/hermes/logs
```

Créer le répertoire manquant, l'attribuer à `hermes-api:hermes-datasets`,
puis `systemctl restart hermes-api`.

#### C.4 ORS ne démarre pas

```bash
sudo journalctl -u ors@Monaco.service -n 100 --no-pager
ls -l /srv/hermes/ors.jar
sudo -u ors test -r /srv/hermes/ors.jar && echo OK
ls -ld /srv/hermes/datasets/Monaco/{graphs,elevation_cache,logs}
```

#### C.5 Tailscale sans IP

```bash
systemctl status tailscaled.service --no-pager
journalctl -u tailscaled.service -n 100 --no-pager
ip -br addr show tailscale0
tailscale status
```

Si le nœud n'apparaît pas connecté, vérifier qu'une auth key valide a été
utilisée et que l'ancien nœud `hermes` ne bloque pas le nom. Si une
adresse autre que `100.118.62.10` apparaît, corriger le nœud dans la
console Tailscale ou ajuster volontairement `TAILSCALE_EXPECTED_IP`.

#### C.6 WoL ne réveille pas

- vérifier `ethtool <iface> | grep Wake-on` → `g` ;
- vérifier le firmware « Wake for network access » ;
- le WoL fonctionne en S3, pas après une extinction complète ;
- tester depuis le même LAN (le broadcast ne traverse pas la box) ;
- vérifier la MAC utilisée (`cat /sys/class/net/<iface>/address`).

#### C.7 Perte d'accès SSH après durcissement

Si la clé ne fonctionne pas :

1. se connecter en console ;
2. `sudo sed -i 's/^PasswordAuthentication no/PasswordAuthentication yes/' /etc/ssh/sshd_config.d/99-hermes-hardening.conf`
3. `sudo systemctl reload ssh` ;
4. corriger `authorized_keys` ;
5. retester, puis remettre `no`.

#### C.8 SSH sans mot de passe au premier boot

Si `ssh` demande un mot de passe alors que la clé a été injectée :

```bash
ssh-copy-id -i ~/.ssh/id_ed25519.pub jmbaubet@192.168.1.210
ssh -o PreferredAuthentications=publickey jmbaubet@192.168.1.210
```

En console :

```bash
mkdir -p ~/.ssh && chmod 700 ~/.ssh
echo "ssh-ed25519 AAAA... mac-hermes" >> ~/.ssh/authorized_keys
chmod 600 ~/.ssh/authorized_keys
```

Vérifier que `autoinstall.yaml` contient la clé avant gravure :
`grep ssh-ed25519 autoinstall.yaml`.

#### C.9 APT échoue sur `Connection failed [IP: 2620:...]`

APT tente l'IPv6 sans route. Vérifier `/etc/apt/apt.conf.d/99force-ipv4` :

```text
Acquire::ForceIPv4 "true";
Acquire::Retries "3";
```

Puis :

```bash
sudo apt-get -o Acquire::ForceIPv4=true update
curl -4 -I https://archive.ubuntu.com/ubuntu/
```

#### C.10 `dkms: command not found`

`dkms` n'est installé qu'avec le pilote Broadcom. Si le Wi-Fi est
désactivé, c'est normal :

```bash
if command -v dkms >/dev/null; then dkms status; else echo "dkms absent : Wi-Fi non installé"; fi
```

Pour le Wi-Fi : `sudo apt install dkms broadcom-sta-dkms`.

#### C.11 Tailscale passe par le Wi-Fi

Vérifier la route par défaut :

```bash
ip route show default
# attendu : default via 192.168.1.254 dev enp1s0f0 metric 100
ip route show 100.64.0.0/10
# attendu : 100.64.0.0/10 dev tailscale0
```

Si la route par défaut passe par `wl*`, le trafic WireGuard sous-jacent
de Tailscale sortira par le Wi-Fi :

- vérifier que le câble Ethernet est branché et `ip -br link show enp1s0f0` est `UP` ;
- neutraliser les autres fichiers Netplan (`03` le fait) ;
- ou passer `WITH_WIFI="0"` ;
- en production, `STRICT_ETHERNET="1"` rend le cas bloquant.

#### C.12 `aux/prepare` renvoie 200 et le script échoue

L'API renvoie `200` avec `status: "preparing"`. Le script `08` V3.3
accepte `200`, `202` et `409`. Si tu utilises une ancienne version,
mettre à jour le script ou relancer : la préparation est déjà en cours.

#### C.13 Après une coupure secteur

Vérifier d'abord le redémarrage matériel et la réparation du disque :

```bash
sudo setpci -s 00:1f.0 0xa4.b
# 08
grep -o 'fsck.repair=yes' /proc/cmdline
journalctl -b -u hermes-power-on.service --no-pager
```

Si la machine démarre mais que l'API manque, contrôler l'ordre de
démarrage Tailscale :

```bash
systemctl status tailscaled.service hermes-api.service --no-pager
tailscale ip -4
journalctl -b -u tailscaled.service -u hermes-api.service -n 120 --no-pager
```

La procédure complète est dans `PROCEDURE_REPRISE_COUPURE.md`.

### Annexe D — Corrections intégrées par rapport à MINST V1.2

| # | V1.2 / état antérieur | V3.3 |
|---|---|---|
| 1 | `ors@paca.service` concret | Template `ors@.service` |
| 2 | `Group=ors` | `Group=hermes-datasets` |
| 3 | `graphs/`, `elevation_cache/`, `logs/` créés au hasard | Créés avant `systemctl start` |
| 4 | `/srv/hermes` parfois `ors:ors 750` | `root:root 755` + ACL + setgid |
| 5 | `idle.conf` source de vérité | `IDLE_GRACE_MINUTES` dans `hermes.conf` |
| 6 | Drop-in `systemd-suspend.service` | Hook `systemd-sleep` |
| 7 | `API_HOST` codé en dur | Généré depuis `TAILSCALE_IP` |
| 8 | `libfuse2` | `libfuse2t64` (Ubuntu 24.04) |
| 9 | `jq`, `acl`, `python3-yaml` implicites | Explicites |
| 10 | `map_matching_2` sans contrôle FUSE | Test `--version` |
| 11 | `regions.json` permissions non fixées | `640 hermes-api:hermes-datasets` |
| 12 | `cleanup_orphan_extracts` en échec | Corrigé par les ACL |
| 13 | ORS sur `0.0.0.0:8002` | `127.0.0.1:8002` |
| 14 | API parfois sur `0.0.0.0` | IP Tailscale uniquement |
| 15 | `ORS_JAVA_XMX` non transmis | `EnvironmentFile` + variable |
| 16 | `ReadWritePaths` incomplet | 4 chemins + préfixe `-` |
| 17 | `NoNewPrivileges` avec sudo | Retiré pour compatibilité sudo |
| 18 | `hermes-api` avec home | `--no-create-home`, `HOME=/opt/hermes-api` |
| 19 | `wol.service` interface codée en dur | Interface détectée |
| 20 | `secure_path` édité à la main | Drop-in sudoers dédié |
| 21 | token admin non généré | `openssl rand -hex 32` |
| 22 | UID/GID codés en dur | Détection via `getent` |
| 23 | SSH mot de passe uniquement | Clé injectée dès autoinstall |
| 24 | Paquets desktop non distingués | Liste serveur-only |
| 25 | Pas de script de validation | `09_validation.sh` |
| 26 | Pas de sauvegarde structurée | `10_backup.sh` |

#### D.3 Durcissement optionnel de `aux/prepare`

Le code livré laisse `POST /api/v1/datasets/{id}/aux/prepare` sans token.
Pour l'aligner sur le niveau admin, ajouter la dépendance :

```python
from fastapi import Depends
from .auth import require_admin

@app.post(
    "/api/v1/datasets/{dataset_id}/aux/prepare",
    response_model=AuxPrepareResponse,
    response_model_by_alias=True,
    dependencies=[Depends(require_admin)],
)
async def aux_prepare(dataset_id: str, req: AuxPrepareRequest):
    ...
```

Puis `sudo systemctl restart hermes-api`. L'appelant doit envoyer
`X-Admin-Token`. Ne pas appliquer ce changement sans vérifier que
l'application cliente envoie le token.

### Annexe E — Checklist de production

#### E.1 Avant l'installation

- [ ] Sauvegarde des données et notes existantes
- [ ] Clé USB préparée avec `autoinstall.yaml` rempli
- [ ] Clé SSH générée, clé publique disponible
- [ ] Hash du mot de passe généré
- [ ] Adresse MAC Ethernet relevée
- [ ] Compte Tailscale disponible et ancien nœud `hermes` supprimé/renommé
- [ ] Auth key Tailscale ponctuelle générée
- [ ] Secure Boot désactivé dans le firmware
- [ ] Wake-on-LAN activé dans le firmware
- [ ] Câble Ethernet branché

#### E.2 Après l'installation

- [ ] `hostname` = `hermes`
- [ ] SSH par clé fonctionne, mot de passe désactivé
- [ ] IP Ethernet statique, passerelle, DNS
- [ ] Tailscale connecté, `tailscale0` avec `100.118.62.10`
- [ ] `hermes-power-on.service` actif, registre LPC à `08`
- [ ] `fsck.repair=yes` actif après redémarrage
- [ ] `ors` et `hermes-api` existent, `nologin`
- [ ] `/srv/hermes` accessible à `hermes-api` et `ors`
- [ ] `ors@.service` s'instancie
- [ ] `ors.jar` lisible par `ors`
- [ ] `hermes-api` actif sur l'IP Tailscale
- [ ] `/admin/` répond 200
- [ ] admin sans token → 401, avec token → 200
- [ ] `hermes-idle.timer` actif
- [ ] WoL `g`
- [ ] Dataset Monaco `ready`
- [ ] `communes/detect` et `tunnels/detect` → 200
- [ ] `09_validation.sh` sans échec
- [ ] `10_backup.sh` exécuté

#### E.3 Après chaque mise à jour ou restauration

- [ ] Rejouer `04_users_permissions.sh`
- [ ] `systemctl daemon-reload`
- [ ] `09_validation.sh`
- [ ] `10_backup.sh`

### Annexe F — Limites connues

| Limite | Impact | Contournement |
|---|---|---|
| Une seule instance ORS à la fois (port 8002) | Un nouveau dataset arrête l'ancien (`stop_all_ors`) | Conception assumée : un dataset actif à la fois |
| `POST /aux/prepare` sans token | Un appelant user peut lancer une préparation lourde | Appliquer le durcissement D.3 |
| IHM admin dépendante de CDN | UI dégradée sans Internet côté navigateur | Héberger Pico/Leaflet/MDI dans `app/static/` |
| Chemins et `ORS_PORT` figés dans `app/config.py` | Modifier `hermes.conf` seul n'a pas d'effet | Garder les valeurs alignées ou patcher le code |
| `AUX_MM_PREPARE_TIMEOUT_S` non lu | Valeur fixe 1800 s | Patcher `aux.py` si un dataset plus gros l'exige |
| Graphes non sauvegardés | Reconstruction nécessaire après restauration | Relancer la phase 8 (Monaco) ou le dataset concerné |
| WoL uniquement en S3 | Pas de réveil après extinction complète | Ne pas éteindre ; utiliser les wrappers |
| `systemctl poweroff` contourne les wrappers | Extinction réelle possible | Réservé aux maintenances planifiées |
| Broadcom `wl` et noyau HWE | Wi-Fi indisponible après upgrade HWE | Rester GA 6.8 ou `broadcom-sta-dkms` 1.2 |
| API liée à l'IP Tailscale | API indisponible si Tailscale est down | Redémarrer `tailscaled`, puis `hermes-api` |
| IP Tailscale changeante | `API_HOST` obsolète | Mettre à jour `hermes.conf`, redémarrer l'API |

### Annexe G — Résultats attendus

#### G.1 Phase 1 — base système

| Commande | Résultat attendu |
|---|---|
| `hostnamectl` | `Static hostname: hermes` |
| `timedatectl` | `Time zone: Europe/Paris`, `System clock synchronized: yes` |
| `java -version` | `openjdk version "17.0.x"` |
| `osmium --version` | `osmium version 1.16.x` |
| `python3 --version` | `Python 3.12.x` |
| `jq --version` | `jq-1.7.x` |
| `apt-mark showmanual` | contient les paquets de §4.2, aucun paquet desktop |

#### G.2 Phase 2 — SSH

| Commande | Résultat attendu |
|---|---|
| `sudo sshd -T \| grep -E 'passwordauthentication\|permitrootlogin\|pubkeyauthentication'` | `passwordauthentication no`, `permitrootlogin no`, `pubkeyauthentication yes` |
| `ssh -o PreferredAuthentications=publickey jmbaubet@<LAN_IP>` | session ouverte **sans** mot de passe |
| `ssh hermes-lan "hostname"` | `hermes` |

#### G.2.5 Phase 2.5 — reprise électrique

| Commande | Résultat attendu |
|---|---|
| `dmidecode -s system-product-name` | `Macmini6,1` ou `Macmini6,2` |
| `sudo setpci -s 00:1f.0 0xa4.b` | `08` |
| `systemctl is-enabled hermes-power-on.service` | `enabled` |
| `grep '^GRUB_CMDLINE_LINUX_DEFAULT=' /etc/default/grub` | contient `fsck.repair=yes` |
| `grep -o 'fsck.repair=yes' /proc/cmdline` | `fsck.repair=yes` après redémarrage |

#### G.3 Phase 3 — réseau et Tailscale

| Commande | Résultat attendu |
|---|---|
| `ip -br addr show enp1s0f0` | `192.168.1.210/24` |
| `ip route show default` | `default via 192.168.1.254 dev enp1s0f0 metric 100` |
| `ip route show 100.64.0.0/10` | route via `tailscale0` |
| `tailscale ip -4` | `100.118.62.10` |
| `tailscale status` | `hermes` présent, backend actif |
| `systemctl is-active tailscaled` | `active` |

#### G.4 Phase 4 — permissions

| Commande | Résultat attendu |
|---|---|
| `stat -c '%n %U:%G %a' /srv/hermes ...` | `/srv/hermes root:root 755`, `datasets hermes-api:hermes-datasets 2770`, `pbf ... 2750` |
| `sudo -u hermes-api test -w /srv/hermes/datasets` | code retour `0`, aucune sortie |
| `sudo -u ors test -r /srv/hermes/pbf` | code retour `0` |
| `sudo -u ors test -r /srv/hermes/pbf && echo "ors lit pbf"` | `ors lit pbf` |
| `sudo visudo -c` | `/etc/sudoers: parsed OK`, `/etc/sudoers.d/hermes-api: parsed OK` |

#### G.5 Phase 5 — ORS

| Commande | Résultat attendu |
|---|---|
| `systemctl cat ors@Monaco.service` | template avec `Group=hermes-datasets`, `EnvironmentFile=/etc/hermes/hermes.conf`, `ExecStart=... ors.jar` |
| `ls -l /srv/hermes/ors.jar` | `-rwxr-x--- 1 ors ors ... ors.jar` |
| `systemd-analyze verify ors@.service` | aucune sortie (OK) |

#### G.6 Phase 6 — API et IHM

| Commande | Résultat attendu |
|---|---|
| `curl -s http://<TAILSCALE_IP>:9000/api/v1/ping` | `{"status":"ok"}` |
| `curl -o /dev/null -w '%{http_code}' .../admin/` | `200` |
| `curl .../api/v1/datasets` | `200` |
| `curl .../api/v1/geofabrik/regions` sans token | `401` |
| idem avec `X-Admin-Token` | `200` |
| `pytest tests/ -q` | `62 passed` |
| `systemctl is-active hermes-api` | `active` |

#### G.7 Phase 7 — veille et WoL

| Commande | Résultat attendu |
|---|---|
| `systemctl list-timers hermes-idle.timer` | prochaine exécution dans ≤ 5 min |
| `ethtool enp1s0f0 \| grep -i wake-on` | `Wake-on: g` |
| `hermes-idle-check.sh --dry-run` | `[DRY-RUN] ...` sans erreur |

#### G.8 Phase 8 — dataset Monaco

| Commande | Résultat attendu |
|---|---|
| `curl .../api/v1/datasets/Monaco` | `"state": "ready"` et `"artifacts":{"ors":{"state":"ready"}...}` |
| `curl .../api/v1/datasets/Monaco/aux` | `communes.state=ready`, `tunnels.state=ready`, `mm.state=ready`, `preparing=false` |
| `curl -X POST .../communes/detect` | `200`, `passages` non vide |
| `curl -X POST .../tunnels/detect` | `200` (liste éventuellement vide) |
| `curl http://127.0.0.1:8002/ors/v2/health` | `{"status":"ready"}` |

#### G.9 Phase 9 — validation

```text
Réussis        : <n>
Avertissements : <n>
Échecs         : 0
Validation réussie.
```

---

## Conclusion

Cette procédure remplace `MINST V1.2` et `Restauration.md` pour toute
nouvelle installation. Les deux incidents post-installation sont traités
à la racine :

1. **`ors@.service` absent** → le template est un livrable du bundle,
   installé et vérifié en phase 5 ;
2. **`/admin/` en erreur 500** → les permissions de `/srv/hermes` sont
   un invariant de la phase 4, avec setgid, ACL et tests d'accès
   effectifs.

La production Mac mini 2012 reste volontairement légère : Ubuntu Server
sans bureau, noyau GA, aucun paquet desktop, Wi-Fi et Bluetooth
désactivés par défaut, ORS et API liés à la boucle locale / Tailscale.
Monaco valide la chaîne complète ; PACA est le prochain palier de
dimensionnement.

---

*Fin du document — version 3.1.1, 19 novembre 2026.*
