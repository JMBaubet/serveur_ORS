# Plan d'installation, de configuration et de développement — Serveur `hermes`

> **Version** 1.1 — 4 novembre 2026
> **Objet** : plan d'action pour finaliser `hermes`. Phase 0 et phase 1 réalisées.
> **Référence** : `hermes-reference.md` v1.0 — document de référence technique.
> **Périmètre** : installation d'ORS (fait), contrôleur API, accès distant, veille, tests.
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

**Statut global** : ✅ Réalisé le 4 novembre 2026 (étapes 0.1 à 0.6).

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
IP ZeroTier (phase 3.4), techno du contrôleur (après D5).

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

### 1.9 Contrat M1 ↔ ORS (nouveau)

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

**Statut** : ⏸️ Non démarrée. **D5 à trancher** (technologie).

**Objectif** : l'app M1 peut piloter ORS et les datasets via une API HTTP.

### 2.1 Choisir la technologie (Décision D5)

**À trancher.** Options : Python/FastAPI (recommandé), Flask, Node/Express.

**Critères** : familiarité avec l'écosystème M1, validation auto (Pydantic),
async, doc OpenAPI.

### 2.2 Créer un compte de service pour le contrôleur

    sudo useradd --system --no-create-home --shell /usr/sbin/nologin hermes-api

### 2.3 Accorder au contrôleur les droits minimaux sur `systemctl`

Fichier `/etc/sudoers.d/hermes-api` :

    hermes-api ALL=(root) NOPASSWD: /bin/systemctl start ors@*, /bin/systemctl stop ors@*, /bin/systemctl status ors@*, /bin/systemctl restart ors@*

Vérification : `sudo visudo -c` + `sudo -u hermes-api sudo systemctl status ors@paca.service`.

### 2.4 Implémenter les routes

**Datasets** : `POST/GET/GET{id}/DELETE /api/v1/datasets`
**Instances** : `POST/{id}/start`, `POST/{id}/stop`, `GET /api/v1/instances`

Spécification détaillée : `hermes-reference.md` §6.3 et §6.4.

### 2.5 Créer le service systemd pour le contrôleur

`/etc/systemd/system/hermes-api.service` — voir plan v1.0 (inchangé).

### 2.6 Écoute sur l'interface ZeroTier uniquement

Le contrôleur doit écouter sur l'IP ZeroTier (et non `0.0.0.0`).

---

## Phase 3 — ZeroTier et accès distant

**Statut** : ⏸️ Non démarrée.

*(Étapes 3.1 à 3.8 inchangées par rapport à la v1.0. Voir `hermes-reference.md`
§3.3 pour la procédure.)*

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
| Compte de service `hermes-api` | 2.2 | ⏸️ À faire |
| Règle `sudoers` restrictive | 2.3 | ⏸️ À faire |
| Service `hermes-api.service` | 2.5 | ⏸️ À faire |
| Écoute sur interface ZeroTier | 2.6 + 3.6 | ⏸️ À faire |
| Brique DNS ZeroTier (D6) | 3.5 | ⏸️ À trancher |
| Détection d'inactivité (D1) | 4.1 | ⏸️ À trancher |
| Tests de charge mémoire | 5.1 + 5.2 | ⏸️ À faire |
| Test dataset ad hoc | 5.3 | ⏸️ À faire |
| Post-traitement (D3, D4) | 6 | ⏸️ À trancher |

---

*Plan v1.1 généré le 4 novembre 2026 — à ajuster après chaque phase.*