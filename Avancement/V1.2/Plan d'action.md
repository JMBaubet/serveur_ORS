# Plan d'installation, de configuration et de développement — Serveur `hermes`

> **Version** 1.2 — 4 novembre 2026
> **Objet** : plan d'action pour finaliser `hermes`. Phases 0 et 1 réalisées ;
> phase 2 cadrée (D5 tranchée, étapes détaillées).
> **Référence** : `hermes-reference.md` v1.2 — document de référence technique.
> **Périmètre** : installation d'ORS (fait), contrôleur API (en cours),
> accès distant, veille, tests.
> **Changements v1.2** : D5 tranchée (FastAPI). Phase 2 éclatée en 14 sous-étapes
> concrètes (prérequis osmium-tool, groupe `hermes-datasets`, ACL, groupe
> `systemd-journal`, sudoers corrigé sur `/usr/bin/systemctl`, squelette
> FastAPI, cycle `systemctl start` + polling santé, durcissement systemd,
> logrotate, bascule ZeroTier). Statuts mis à jour.
> **Changements v1.1** : mesures réelles phase 1, ajout `server.port: 8002`,
> reformulation de l'étape 1.7 (sans objet en mode `ors.jar`), section contrat
> M1 ↔ ORS, statuts mis à jour.

---

## Table des matières

1. [Phase 0 — Finalisation du socle système](#phase-0--finalisation-du-socle-système)
2. [Phase 1 — Installation d'ORS sous le compte de service](#phase-1--installation-dors-sous-le-compte-de-service)
3. [Phase 2 — Développement du contrôleur API](#phase-2--développement-du-contrôleur-api)
4. [Phase 3 — ZeroTier et accès distant](#phase-3--zerotier-et-accès-distant)
5. [Phase 4 — Veille et réveil](#phase-4--veille-et-réveil)
6. [Phase 5 — Tests de charge et validation](#phase-5--tests-de-charge-et-validation)
7. [Phase 6 — Post-traitement (si décidé)](#phase-6--post-traitement-si-décidé)
8. [Récapitulatif des éléments sensibles](#récapitulatif-des-éléments-sensibles)

---

## Phase 0 — Finalisation du socle système

**Statut global** : ✅ Réalisé le 4 novembre 2026 (étapes 0.1 à 0.7).

### 0.1 Créer le compte de service dédié à ORS

✅ **Réalisé.** Compte `ors` créé (`--system --no-create-home --shell /usr/sbin/nologin`).
Vérifié indirectement : `/srv/hermes` est en `ors:ors`, le service tourne sous `User=ors`.

### 0.2 Attribuer la propriété des fichiers à `ors`

✅ **Réalisé.** `/srv/hermes`, `pbf/`, `datasets/`, `logs/` en `750 ors:ors`.

### 0.3 Installer `mbpfan`

✅ **Réalisé** (déclaré, non re-vérifié dans les échanges récents).

### 0.4 Vérifier le swap et `swappiness`

✅ **Réalisé** (déclaré). Swap 8 Go actif, `swappiness` ajusté.

### 0.5 Solidifier la connexion automatique du clavier Bluetooth

✅ **Réalisé** (déclaré). Clavier appairé, `bluetooth.service` activé.

### 0.6 Mettre en place la protection contre l'arrêt accidentel

✅ **Réalisé.** Wrappers `shutdown`, `poweroff`, `halt` installés dans `/usr/local/sbin/`,
`secure_path` ajusté dans `/etc/sudoers`.

**Rappel** : pour une extinction réelle, utiliser `sudo /bin/systemctl poweroff`
(chemin absolu, non intercepté).

### 0.7 Documenter les URLs et IP

✅ **Réalisé.** Fichier créé sous le compte **`jmbaubet`** :

- Chemin : `/home/jmbaubet/notes/hermes.md`
- Permissions : `600` (fichier), `700` (dossier `~/notes/`)
- Contenu : voir `hermes.md` v1.0 (réseau, ZeroTier, services, datasets,
  commandes, contrat M1 ↔ ORS, mesures réelles, décisions)

**Pourquoi `jmbaubet`** : les comptes `ors` et `hermes-api` n'ont pas de home
(`--no-create-home`). Seul le compte admin peut héberger ce fichier.

**Champs à compléter plus tard** : Network ID ZeroTier (phase 3.2),
IP ZeroTier (phase 3.4), techno du contrôleur (D5 résolue — voir 2.1).

---

## Phase 1 — Installation d'ORS sous le compte de service

**Statut global** : ✅ Réalisée le 4 novembre 2026.

**Objectif** : ORS fonctionnel, tournant sous le compte `ors`, pour la région PACA.

### 1.1 Installer Java 17

✅ **Réalisé.** `openjdk 17.0.20.1`, binaire à `/usr/bin/java`
(→ `/usr/lib/jvm/java-17-openjdk-amd64/bin/java`).

**Note** : Java 17 est le minimum requis par ORS v9.x. La v10 (Amalthea)
requiert Java 25 — non retenue.

### 1.2 Télécharger `ors.jar`

✅ **Réalisé.** **v9.9.0** (release du 29 avril 2026), 87 Mo,
`/srv/hermes/ors.jar`, `-rwxr-x--- ors:ors`.

**Note** : ne pas prendre la v10 (Java 25 requis). La branche 9.x est la
dernière compatible Java 17.

### 1.3 Télécharger un premier PBF (PACA)

✅ **Réalisé.** `paca.osm.pbf`, 374 Mo, `ors:ors`, dans `/srv/hermes/pbf/`.

### 1.4 Créer la configuration ORS

✅ **Réalisé** avec un **ajustement important** : ajout de `server.port: 8002`
(le défaut ORS v9 est **8082**).

Fichier `/srv/hermes/datasets/paca/ors-config.yml` (`640 ors:ors`) :

    server:
      port: 8002
    ors:
      engine:
        profile_default:
          build:
            source_file: /srv/hermes/pbf/paca.osm.pbf
        elevation:
          cache_path: /srv/hermes/datasets/paca/elevation_cache
        profiles:
          driving-car:
            enabled: true
          cycling-regular:
            enabled: true
          cycling-road:
            enabled: true

**Points d'attention** :
- `server.port: 8002` est au niveau **racine** (Spring Boot), pas sous `ors:`.
- Les chemins sont **absolus** (le service a `WorkingDirectory=/srv/hermes/datasets/paca`).
- `REBUILD_GRAPHS` **absent** : voir 1.7.

### 1.5 Créer le service systemd pour ORS

✅ **Réalisé.** `/etc/systemd/system/ors@paca.service`, `644 root:root`,
`enabled`, `%i` utilisé pour `WorkingDirectory` et `ExecStart`.

    [Unit]
    Description=OpenRouteService (dataset %i)
    After=network.target

    [Service]
    Type=simple
    User=ors
    Group=ors
    WorkingDirectory=/srv/hermes/datasets/%i
    ExecStart=/usr/bin/java -Xmx3g -jar /srv/hermes/ors.jar /srv/hermes/datasets/%i/ors-config.yml
    Restart=on-failure
    RestartSec=10

    [Install]
    WantedBy=multi-user.target

**Note v1.2** : l'unité sera enrichie en 2.12 des directives de durcissement
(`ProtectSystem`, `ReadWritePaths`, etc.).

### 1.6 Première préparation du graphe

✅ **Réalisé.** Durée **698 s (~11 min 38 s)**. Résultats mesurés :

| Mesure | Valeur |
|---|---|
| `graphs/` final | 922 Mo |
| `elevation_cache/` final (SRTM) | 704 Mo |
| Profil car | 234 Mo |
| Profil cycling-regular | 324 Mo |
| Profil cycling-road | 322 Mo |
| Total profils | 880 Mo |
| Tas Java après GC | 1,83 Go (sur `-Xmx3g`) |

Aucune erreur, aucun `OutOfMemory`.

### 1.7 Repasser `REBUILD_GRAPHS=False`

⚠️ **Sans objet en mode `ors.jar`.**

`REBUILD_GRAPHS` est une clé **spécifique au déploiement Docker**. En mode
`ors.jar` natif, la reconstruction est déclenchée par un dossier `graphs/`
**vide**. Si `graphs/` contient des fichiers, ORS recharge le graphe
(`Loading graph`) au lieu de le reconstruire (`Building graph`).

**Vérifié empiriquement** : après redémarrage (passage au port 8002), ORS a
rechargé le graphe en ~30–60 s au lieu de 11 min.

**Action** : rien à faire. La config actuelle est déjà en mode « normal ».
Ne pas chercher `REBUILD_GRAPHS` dans le YAML.

### 1.8 Validation

✅ **Réalisé.**

- `curl -s http://127.0.0.1:8002/ors/v2/health` → `{"status":"ready"}`
- Routage `cycling-road` avec `elevation: true` → réponse GeoJSON valide
  avec `ascent: 2033.0`, `descent: 1863.0`, coordonnées 3D.

### 1.9 Contrat M1 ↔ ORS

Le routage est fait **directement par M1 sur ORS**. Le contrôleur API
n'intervient pas dans le routage.

**Contrat figé** (détail complet dans `~/notes/hermes.md` section 6) :

    POST http://hermes:8002/ors/v2/directions/{profile}/geojson
    {
      "coordinates": [[lon,lat],...],   // 2 à 50 waypoints
      "elevation": true,
      "instructions": true,             // segments + steps conservés
      "geometry_simplify": false        // tous les points
    }

**Construction GPX côté M1** :
- ORS produit `<rte>/<rtept>` (route), pas `<trk>/<trkpt>` (trace).
- ORS n'émet aucun `<wpt>` nommé.
- M1 construit le GPX final : `<trk>/<trkseg>/<trkpt>`, `<wpt>` nommés,
  `<time>` dans `<metadata>` uniquement (aucun dans les `<trkpt>`).

---

## Phase 2 — Développement du contrôleur API

**Statut** : ⏸️ **En cours de cadrage → démarrage.** D5 tranchée (FastAPI).
Étapes détaillées ci-dessous ; détails techniques dans `hermes-reference.md` v1.2
§6, §7.6 et §7.7.

**Objectif** : l'app M1 peut piloter ORS et les datasets via une API HTTP.

### 2.1 Trancher D5 — Technologie du contrôleur

✅ **Décidé le 4 novembre 2026 : Python 3 + FastAPI + uvicorn.**

Justification : validation auto (Pydantic), doc OpenAPI auto (`/docs`),
async natif, cohérence avec l'écosystème Python de M1 (phase 6).
Alternatives écartées : Flask, Node/Express.

### 2.2 Installer le prérequis `osmium-tool`

⏸️ **À faire.** Nécessaire pour la fusion de `.osm.pbf` (datasets ad hoc).

    sudo apt install osmium-tool

Vérification : `osmium --version`.

### 2.3 Créer le compte de service `hermes-api`

⏸️ **À faire.**

    sudo useradd --system --no-create-home --shell /usr/sbin/nologin hermes-api

### 2.4 Créer le groupe `hermes-datasets` et y ajouter `ors` et `hermes-api`

⏸️ **À faire.** Voir `hermes-reference.md` §7.6.

    sudo groupadd --system hermes-datasets
    sudo usermod -aG hermes-datasets ors
    sudo usermod -aG hermes-datasets hermes-api

### 2.5 Ajouter `hermes-api` au groupe `systemd-journal`

⏸️ **À faire.** Permet la lecture des logs d'ORS **sans `sudo journalctl`**
(évite l'évasion shell via le pager).

    sudo usermod -aG systemd-journal hermes-api

Prise en compte au prochain démarrage de `hermes-api.service` (ou après
reconnexion). Vérification : `id hermes-api` doit lister `systemd-journal`.

### 2.6 Appliquer les permissions sur `/srv/hermes/datasets/`

⏸️ **À faire.** Setgid + ACL par défaut (indépendant de l'`umask`).

    sudo chgrp hermes-datasets /srv/hermes/datasets
    sudo chmod 2770 /srv/hermes/datasets
    sudo setfacl -d -m g:hermes-datasets:rwX /srv/hermes/datasets

Vérification : `getfacl /srv/hermes/datasets`.

**Note dataset PACA existant** : ses fichiers restent en `ors:ors` (ORS y a
accès en tant que propriétaire). Ne propager le groupe que si `hermes-api`
doit lire/supprimer `paca` via l'API (non nécessaire pour les datasets ad hoc,
qui sont créés *par* `hermes-api`).

### 2.7 Écrire la règle `sudoers` restrictive

⏸️ **À faire.** Fichier `/etc/sudoers.d/hermes-api` :

    hermes-api ALL=(root) NOPASSWD: /usr/bin/systemctl start ors@*, /usr/bin/systemctl stop ors@*, /usr/bin/systemctl status ors@*, /usr/bin/systemctl restart ors@*

**Correction v1.2** : chemin `/usr/bin/systemctl` (et non `/bin/systemctl`).
Sur Ubuntu 24.04, `/bin` est un symlink vers `/usr/bin` ; utiliser le chemin
résolu pour éviter tout écart entre la règle sudoers et l'appel FastAPI
(`subprocess.run(["/usr/bin/systemctl", ...])`).

Vérifications :
- `sudo visudo -c`
- `sudo -u hermes-api sudo /usr/bin/systemctl status ors@paca.service`
- `sudo -u hermes-api sudo /usr/bin/journalctl -u ors@paca.service -n 5`
  → **doit échouer** (le groupe `systemd-journal` couvre ce besoin sans sudo).

### 2.8 Squelette FastAPI — routes de lecture

⏸️ **À faire.** Code + venv sous `/opt/hermes-api/` (`root:root`, `755`).
Routes implémentées dans un premier temps :

- `GET /api/v1/datasets` — scan disque + lecture des `manifest.json`
- `GET /api/v1/datasets/{id}` — statut + `last_log_tail`
- `GET /api/v1/instances` — statut systemd des services `ors@*`

Test : `uvicorn app.main:app --host 127.0.0.1 --port 9000` en dev, curl local.

### 2.9 Implémenter `POST /api/v1/datasets` (cycle complet)

⏸️ **À faire.** Cœur de la phase 2. Cycle détaillé dans `hermes-reference.md`
§6.9 :

1. Arrêt de l'instance ORS courante (`sudo /usr/bin/systemctl stop ors@<courant>`).
2. Fusion `osmium merge` des `.osm.pbf` intersectés par la bounding box.
3. Création de `/srv/hermes/datasets/<id>/` avec :
   - `ors-config.yml` (port 8002, 3 profils, chemins absolus)
   - `graphs/` **vide** (déclenche la reconstruction)
   - `elevation_cache/` vide
   - `manifest.json` (`status: "preparing"`)
4. `sudo /usr/bin/systemctl start ors@<id>`.
5. Polling `GET http://127.0.0.1:8002/ors/v2/health` toutes les 5–10 s.
6. Succès → `status: "ready"`. Échec/timeout → `status: "failed"` +
   `last_log_tail` (lu via `journalctl -u ors@<id>` sans sudo, grâce à 2.5).
7. Réponse HTTP : `202 Accepted + {id, status: "preparing"}`.

**Timeout par défaut** : 30 min (marge ×2–×3 sur les 698 s mesurés pour PACA).

**Important** : créer les dossiers `graphs/` et `elevation_cache/` **avant**
le `systemctl start`, sinon systemd les crée en `root:root` (via
`ReadWritePaths`) et ORS ne peut pas y écrire.

### 2.10 Implémenter `DELETE /datasets/{id}` et les routes d'instances

⏸️ **À faire.**

- `DELETE /api/v1/datasets/{id}` — suppression fichiers + manifest
- `POST /api/v1/instances/{id}/start` — `sudo /usr/bin/systemctl start ors@<id>`
- `POST /api/v1/instances/{id}/stop` — `sudo /usr/bin/systemctl stop ors@<id>`

### 2.11 Durcir `hermes-api.service`

⏸️ **À faire.** Fichier `/etc/systemd/system/hermes-api.service`.
Directives principales (détail dans `hermes-reference.md` §7.7.1) :

- `ProtectSystem=strict`
- `ReadWritePaths=/srv/hermes/datasets /srv/hermes/logs`
- `ProtectHome=read-only`, `PrivateTmp=yes`, `RestrictAddressFamilies=…`
- **Ne pas** mettre `NoNewPrivileges=yes`, `RestrictSUIDSGID=yes`, ni
  `CapabilityBoundingSet=` vide : incompatibles avec `sudo`.

Vérification : `systemd-analyze security hermes-api.service`.

### 2.12 Durcir `ors@.service`

⏸️ **À faire.** Enrichir l'unité existante (voir `hermes-reference.md` §7.7.2) :
`NoNewPrivileges=yes`, `ProtectSystem=strict`,
`ReadWritePaths=/srv/hermes/datasets/%i/graphs /srv/hermes/datasets/%i/elevation_cache`,
etc.

**Test obligatoire après application** :
1. Build neuf (`graphs/` vide) → vérifier que la reconstruction aboutit.
2. Redémarrage simple (`graphs/` existant) → vérifier le rechargement.
3. Requête de routage avec `elevation: true`.

En cas de régression, retirer la directive concernée et documenter dans
`~/notes/hermes.md`.

### 2.13 Configurer `logrotate` pour `/srv/hermes/logs/`

⏸️ **À faire.** Fichier `/etc/logrotate.d/hermes-api` :

    /srv/hermes/logs/*.log {
        weekly
        rotate 4
        compress
        missingok
        notifempty
        create 0640 hermes-api hermes-datasets
    }

### 2.14 Écoute sur `127.0.0.1` puis bascule ZeroTier

⏸️ **En deux temps.**

1. **Maintenant** : `uvicorn --host 127.0.0.1 --port 9000` (dev local, curl).
2. **Après phase 3** : basculer `--host` sur l'IP ZeroTier de `hermes`
   (étape 3.6). Ne jamais écouter sur `0.0.0.0`.

---

## Phase 3 — ZeroTier et accès distant

**Statut** : ⏸️ Non démarrée.

*(Étapes 3.1 à 3.8 inchangées par rapport à la v1.1. Voir `hermes-reference.md`
v1.2 §3.3 et §10 D6.)*

**Nouveauté v1.2** : à l'issue de la phase 3, effectuer la bascule 2.14
(bind de `hermes-api` sur l'IP ZeroTier).

**Rappel** : D6 (brique DNS) à trancher après la mise en place du réseau.

---

## Phase 4 — Veille et réveil

**Statut** : ⏸️ Non démarrée.

*(Étapes 4.1 à 4.4 inchangées. D1 à trancher.)*

---

## Phase 5 — Tests de charge et validation

**Statut** : ⏸️ Non démarrée.

*(Étapes 5.1 à 5.4 inchangées.)*

---

## Phase 6 — Post-traitement (si décidé)

**Statut** : ⏸️ Non démarrée. D3 et D4 à trancher.

*(Étapes 6.1 à 6.3 inchangées.)*

---

## Récapitulatif des éléments sensibles

| Élément | Phase | Statut |
|---|---|---|
| Compte de service `ors` | 0.1 | ✅ Fait |
| Propriété des fichiers `/srv/hermes/` | 0.2 | ✅ Fait |
| `mbpfan` (ventilateur) | 0.3 | ✅ Fait |
| Swap / `swappiness` | 0.4 | ✅ Fait |
| Connexion auto clavier Bluetooth | 0.5 | ✅ Fait |
| Wrappers `shutdown`/`poweroff`/`halt` | 0.6 | ✅ Fait |
| `secure_path` dans `/etc/sudoers` | 0.6 | ✅ Fait |
| Documentation `~/notes/hermes.md` | 0.7 | ✅ Fait (champs ZeroTier à compléter) |
| Java 17 | 1.1 | ✅ Fait |
| `ors.jar` v9.9.0 | 1.2 | ✅ Fait |
| PBF PACA | 1.3 | ✅ Fait |
| `ors-config.yml` + `server.port: 8002` | 1.4 | ✅ Fait |
| Service `ors@paca.service` | 1.5 | ✅ Fait |
| Build du graphe (698 s) | 1.6 | ✅ Fait |
| `REBUILD_GRAPHS=False` | 1.7 | ⚠️ Sans objet (`ors.jar`) |
| Validation routage + altimétrie | 1.8 | ✅ Fait |
| Contrat M1 ↔ ORS (GeoJSON) | 1.9 | ✅ Figé |
| Choix techno contrôleur (D5 = FastAPI) | 2.1 | ✅ Fait |
| Prérequis `osmium-tool` | 2.2 | ⏸️ À faire |
| Compte de service `hermes-api` | 2.3 | ⏸️ À faire |
| Groupe `hermes-datasets` | 2.4 | ⏸️ À faire |
| `hermes-api` ∈ groupe `systemd-journal` | 2.5 | ⏸️ À faire |
| Permissions datasets (setgid + ACL) | 2.6 | ⏸️ À faire |
| Règle `sudoers` restrictive (`/usr/bin/systemctl`) | 2.7 | ⏸️ À faire |
| Squelette FastAPI — routes de lecture | 2.8 | ⏸️ À faire |
| `POST /datasets` (cycle complet) | 2.9 | ⏸️ À faire |
| `DELETE /datasets` + routes instances | 2.10 | ⏸️ À faire |
| Durcissement `hermes-api.service` | 2.11 | ⏸️ À faire |
| Durcissement `ors@.service` | 2.12 | ⏸️ À faire |
| `logrotate` sur `/srv/hermes/logs/` | 2.13 | ⏸️ À faire |
| Bascule bind ZeroTier (contrôleur) | 2.14 + 3.6 | ⏸️ Après phase 3 |
| Brique DNS ZeroTier (D6) | 3.5 | ⏸️ À trancher |
| Détection d'inactivité (D1) | 4.1 | ⏸️ À trancher |
| Tests de charge mémoire | 5.1 + 5.2 | ⏸️ À faire |
| Test dataset ad hoc | 5.3 | ⏸️ À faire |
| Post-traitement (D3, D4) | 6 | ⏸️ À trancher |

---

## Notes de suivi (v1.2)

- **Chemin `systemctl`** : utiliser `/usr/bin/systemctl` partout (règle
  sudoers + appels FastAPI). `/bin` est un symlink sur Ubuntu 24.04.
- **Ordre de création des dossiers datasets** : `graphs/` et
  `elevation_cache/` doivent être créés par `hermes-api` **avant** le
  `systemctl start`, pour contrôler propriétaire/groupe.
- **Pas de `sudo journalctl`** : la lecture des logs passe exclusivement par
  le groupe `systemd-journal`.
- **Amélioration future (polkit)** : remplacer `sudo systemctl` par une règle
  polkit ciblée permettrait d'activer `NoNewPrivileges=yes` et
  `CapabilityBoundingSet=` vide sur `hermes-api`. À évaluer en phase 5 ou
  ultérieurement.

---

*Plan v1.2 généré le 4 novembre 2026 — à ajuster après chaque phase.*